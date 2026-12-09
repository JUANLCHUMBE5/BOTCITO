from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import logging
import threading
import time
from typing import Any
from zoneinfo import ZoneInfo
import pandas as pd

from backend.config.config import AccountConfig, AppConfig
from backend.config.config import uses_mt5_orders
from backend.intelligence.ai_filter import SignalDecision
from backend.execution.exchange_client import ExchangeClient
from backend.signals.experiment import choose_experiment_signal, detect_experiment_signals
from backend.execution.execution import OrderExecutor
from backend.signals.indicators import add_indicators, build_dataframe
from backend.services.notifier import TelegramNotifier
from backend.services.news_service import NewsService
from backend.services.macro_calendar import MacroCalendarService
from backend.v3.crypto_intelligence import CryptoIntelligenceEngine, ExnessCFDSnapshot
from backend.v3.news_intelligence import RealTimeNewsEngine
from backend.v3.weekend_intelligence import WeekendIntelligenceMode
from backend.services.structure_exit import evaluate_structure_exit
from backend.services.whale_flow import BinanceSpotFlowMonitor, broker_activity_proxy
from backend.services.entry_policy import (
    daily_entry_rejection,
    entry_score_allowed,
    market_entry_rejection,
    market_friction_allowed,
    profit_lock_floor,
)
from backend.services.market_entries import evaluate_market_entry, meets_entry_geometry, minimum_entry_stop
from backend.services.reconciliation import reconcile_exchange_position, restore_untracked_exchange_position
from backend.services.trader_reporting import (
    build_market_snapshot_dict,
    get_trader_pnl_lines,
    get_trader_status_lines,
)
from backend.risk.risk import (
    AccountRuntime,
    AccountState,
    calculate_position_metrics,
    circuit_breaker_reached,
    cooldown_remaining_minutes,
    get_exposure_keys,
    is_cooldown_active,
    is_position_protected,
    roll_daily_context,
)
from backend.storage.models import Position
from backend.intelligence.ml_filter import (
    EntryQualityModel,
    allow_paper_btc_impulse_ml_override,
    build_feature_frame,
)
from backend.intelligence.rag_memory import RAGMemoryEngine, RAGMemoryInsight
from backend.intelligence.automatic_llm import AutomaticLLM, review_context
from backend.intelligence.loss_learning import LossPatternGuard
from backend.risk.setup_circuit_breaker import SetupCircuitBreaker
from backend.storage.storage import Storage
from backend.controllers.bot_controller import BotController
from backend.risk.signal_coordinator import PortfolioSignalCoordinator
from backend.signals.confluence import fuse_experiment_signals
from backend.signals.timeframes import (
    aggregate_closed_25m,
    build_closed_timeframe_context,
    summarize_timeframe,
    build_daily_liquidity_context,
)
from backend.risk.strategy import MomentumStrategy
from backend.risk.grid_strategy import AdaptiveGridStrategy
from backend.signals.zones import build_session_context, build_zone_context
from backend.modules import MarketStrategyRegistry
from backend.modules.base.market_types import MarketCategory
from backend.signals.institutional_tracker import (
    InstitutionalSetupTracker,
    STATE_TRIGGER_CONFIRMED,
    STATE_WAITING_RETEST,
)
from backend.application.worker_supervisor import TradingWorkerSupervisor


def build_confirmation_event_key(
    symbol: str,
    direction: str,
    market_context: dict[str, Any],
) -> str:
    """Identifica la oportunidad HTF que autoriza una entrada.

    Una confirmacion H4/H1 puede seguir visible durante muchas velas M1.  Sin
    esta identidad, cada nueva reaccion M1 vuelve a autorizar exactamente la
    misma tesis y el bot termina sobreoperando un evento ya consumido.
    """
    bullish = direction.upper() == "LONG"
    suffix = "bullish" if bullish else "bearish"
    events: list[str] = []

    for prefix in ("15m", "1h", "4h"):
        if market_context.get(f"sfp_{prefix}_{suffix}", False):
            timestamp = str(market_context.get(f"closed_timestamp_{prefix}", ""))
            events.append(f"sfp_{prefix}:{timestamp}")

    if bullish and market_context.get("pdl_sweep_bullish", False):
        events.append(f"pdl:{market_context.get('daily_live_timestamp', '')}")
    elif not bullish and market_context.get("pdh_sweep_bearish", False):
        events.append(f"pdh:{market_context.get('daily_live_timestamp', '')}")

    if market_context.get(f"breaker_15m_{suffix}", False):
        timestamp = str(market_context.get("closed_timestamp_15m", ""))
        events.append(f"bos_15m:{timestamp}")

    if not events:
        return ""
    return f"{symbol}:{direction.upper()}:{'|'.join(events)}"


def split_live_and_closed_frame(
    frame: pd.DataFrame,
) -> tuple[pd.Series, pd.DataFrame, pd.Series]:
    """Separa la vela MT5 en formación de las velas utilizables para señales."""
    if len(frame) < 3:
        raise ValueError("se requieren al menos tres velas")
    live_row = frame.iloc[-1]
    closed_frame = frame.iloc[:-1].copy()
    return live_row, closed_frame, closed_frame.iloc[-1]


def _parse_pos_time(val: Any) -> datetime | None:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _rag_consensus(
    insight: RAGMemoryInsight,
    ml_available: bool,
    ml_probability: float | None,
    ml_threshold: float | None,
) -> tuple[float, bool]:
    strong_ml = (
        ml_available and ml_probability is not None and ml_threshold is not None
        and ml_probability >= ml_threshold + 0.12
    )
    delta = insight.confidence_delta
    if strong_ml and delta < 0:
        return delta * 0.5, not insight.same_symbol_chronic_trap
    return delta, False


class AccountTrader(threading.Thread):
    def __init__(
        self,
        app_config: AppConfig,
        account: AccountConfig,
        symbol: str,
        storage: Storage,
        notifier: TelegramNotifier,
        stop_event: threading.Event,
        controller: BotController,
        client: ExchangeClient | None = None,
        runtime: AccountRuntime | None = None,
        news_service: NewsService | None = None,
        macro_calendar: MacroCalendarService | None = None,
        signal_coordinator: PortfolioSignalCoordinator | None = None,
        rag_memory: RAGMemoryEngine | None = None,
    ) -> None:
        super().__init__(daemon=True, name=f"bot-{account.name}-{symbol.replace('/', '_')}")
        self.symbol = symbol
        self.app_config = app_config
        self.account = account
        self.storage = storage
        self.notifier = notifier
        self.stop_event = stop_event
        self.controller = controller
        self.logger = logging.getLogger(f"{account.name}-{symbol}")
        self.client = client or ExchangeClient(app_config, account)
        self.strategy = MomentumStrategy(app_config.strategy)
        self.grid_strategy = AdaptiveGridStrategy(app_config)
        self.market_strategy = MarketStrategyRegistry.get_strategy(symbol, app_config)
        self.rag_memory = rag_memory or RAGMemoryEngine()
        self.setup_circuit_breaker = SetupCircuitBreaker()
        if self.rag_memory.memory:
            for item in self.rag_memory.memory:
                if item.symbol != self.symbol:
                    continue
                trade_dt = None
                if getattr(item, "timestamp", None):
                    try:
                        trade_dt = datetime.fromisoformat(str(item.timestamp))
                        if trade_dt.tzinfo is None:
                            trade_dt = trade_dt.replace(tzinfo=timezone.utc)
                    except Exception:
                        trade_dt = None
                self.setup_circuit_breaker.record_outcome(
                    symbol=item.symbol,
                    setup=item.setup,
                    direction=item.direction,
                    won=item.won,
                    pnl_usd=item.pnl_usd,
                    timestamp=trade_dt,
                    log_activation=False,
                )
        self.executor = OrderExecutor(
            app_config=app_config,
            account=account,
            symbol=symbol,
            account_name=account.name,
            client=self.client,
            strategy=self.strategy,
            storage=storage,
            notifier=notifier,
            logger=self.logger,
            trade_outcome_callback=self._record_trade_outcome,
        )
        self.runtime = runtime or AccountRuntime.from_balance(account.paper_balance_usdt)
        self.state = self.runtime.state
        self.news_service = news_service or NewsService(app_config.news)
        self.market_news_advisor = None
        self.macro_calendar = macro_calendar or MacroCalendarService(
            enabled=getattr(app_config.news, "macro_shield_enabled", True),
            pre_news_minutes=getattr(app_config.news, "macro_pre_news_minutes", 15),
            post_news_minutes=getattr(app_config.news, "macro_post_news_minutes", 15),
        )
        self.crypto_intelligence = CryptoIntelligenceEngine()
        self.weekend_intelligence = WeekendIntelligenceMode()
        self.real_time_news_engine = RealTimeNewsEngine()
        self.signal_coordinator = signal_coordinator
        self.last_force_close_generation = controller.get_force_close_generation()
        self.directional_cooldown_until: dict[str, datetime] = {}
        self.market_context_cache: dict[str, Any] = {}
        self.market_context_updated_at: datetime | None = None
        self.timeframe_dataframes: dict[str, pd.DataFrame] = {}
        self.setup_tracker = InstitutionalSetupTracker(symbol=self.symbol)
        self.balance_synced_at: datetime | None = None
        self.latest_broker_equity = float(account.paper_balance_usdt)
        self.snapshot_lock = threading.Lock()
        self.latest_snapshot: dict[str, Any] = {}
        self.latest_ai_decision: dict[str, Any] = {}
        self.automatic_llm = AutomaticLLM(
            enabled=app_config.llm_auto_enabled and app_config.trading_mode == "demo",
            provider=app_config.llm_auto_provider,
        )
        self.latest_candles: list[dict[str, Any]] = []
        self.latest_exchange_position: dict[str, Any] | None = None
        self.experiment_rotation_index = 0
        self.signal_candle_key: str | None = None
        self.executed_signal_keys: set[str] = set()
        self.consumed_confirmation_keys: set[str] = set()
        self.last_audit_key: str | None = None
        feed_symbol = app_config.whale_flow.symbol_map.get(symbol)
        self.whale_flow_monitor = (
            BinanceSpotFlowMonitor(
                symbol=feed_symbol,
                config=app_config.whale_flow,
                stop_event=stop_event,
                logger=self.logger,
            )
            if app_config.whale_flow.enabled
            and (not app_config.whale_flow.paper_only or app_config.trading_mode in ("paper", "demo"))
            and feed_symbol
            else None
        )
        self.entry_quality_model = EntryQualityModel(
            enabled=app_config.ml_filter.enabled and (
                not app_config.ml_filter.paper_only or app_config.trading_mode == "paper"
            ),
            model_path=app_config.ml_filter.model_path,
            minimum_probability=app_config.ml_filter.minimum_probability,
            fail_open=app_config.ml_filter.fail_open,
            report_path=app_config.ml_filter.report_path,
            symbol=symbol,
        )
        self.loss_pattern_guard = LossPatternGuard(app_config.loss_learning.policy_path, app_config.loss_learning.enabled, app_config.loss_learning.paper_only)
        self._restore_state_from_storage()
        self._restore_consumed_confirmation_keys()

    def _restore_consumed_confirmation_keys(self) -> None:
        """Conserva la deduplicacion aun cuando el proceso se reinicia."""
        if not hasattr(self.storage, "get_recent_trades"):
            return
        try:
            trades = self.storage.get_recent_trades(limit=500)
        except Exception:
            self.logger.debug("No se pudieron restaurar eventos HTF consumidos")
            return
        for trade in trades:
            if trade.get("account_name") != self.account.name:
                continue
            if trade.get("symbol") != self.symbol:
                continue
            if str(trade.get("side") or "").startswith("CLOSE_"):
                continue
            try:
                context = json.loads(str(trade.get("context_json") or "{}"))
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            fusion = context.get("signal_fusion") or {}
            key = str(fusion.get("confirmation_event_key") or "")
            if key:
                self.consumed_confirmation_keys.add(key)

    def _record_trade_outcome(
        self,
        position: Position,
        total_pnl: float,
        close_reason: str,
    ) -> None:
        """Alimenta RAG sólo con entradas trazables y desenlaces confiables."""
        if close_reason == "exchange_desync_closed":
            self.logger.warning(
                "RAG omitido para %s: cierre externo sin PnL realizado verificado.",
                self.symbol,
            )
            return
        max_initial_loss = float(
            self.app_config.strategy.value_for_symbol(
                self.symbol,
                "max_initial_loss_usd",
                0.0,
            )
        )
        if max_initial_loss > 0 and abs(float(total_pnl)) > max(10.0, max_initial_loss * 10.0):
            self.logger.warning(
                "RAG omitido para %s: PnL %.2f fuera del rango confiable.",
                self.symbol,
                total_pnl,
            )
            return

        entry_trade: dict[str, Any] | None = None
        for trade in self.storage.get_recent_trades(limit=500):
            if trade.get("account_name") != self.account.name or trade.get("symbol") != self.symbol:
                continue
            if str(trade.get("side") or "").upper() not in {"LONG", "SHORT"}:
                continue
            if position.entry_order_id and str(trade.get("order_id", "")) == str(position.entry_order_id):
                entry_trade = trade
                break
            if entry_trade is None:
                entry_trade = trade
        if entry_trade is None:
            return
        try:
            context = json.loads(str(entry_trade.get("context_json") or "{}"))
        except (TypeError, ValueError, json.JSONDecodeError):
            return
        fusion = context.get("signal_fusion") or {}
        feature_vector = fusion.get("feature_vector") or []
        if not isinstance(feature_vector, list) or not feature_vector:
            return
        setup_name = str(fusion.get("primary_setup") or context.get("experiment_setup") or "unknown")
        if position.side == "SHORT" and setup_name.endswith("_long"):
            setup_name = setup_name[:-5] + "_short"
        elif position.side == "LONG" and setup_name.endswith("_short"):
            setup_name = setup_name[:-6] + "_long"

        trade_metrics: dict[str, Any] = {
            "net_pnl_usd": float(total_pnl),
            "close_reason": str(close_reason or ""),
            "entry_price": float(getattr(position, "entry_price", 0.0) or 0.0),
            "initial_sl": float(getattr(position, "stop_loss_price", 0.0) or 0.0),
            "initial_tp": float(getattr(position, "take_profit_price", 0.0) or 0.0),
            "break_even_activated": bool(getattr(position, "breakeven_armed", False)),
            "trailing_activated": bool(getattr(position, "trailing_stop_price", 0.0) or 0.0),
        }
        if context.get("atr") is not None:
            trade_metrics["entry_atr"] = float(context["atr"])
        opened_at = getattr(position, "opened_at", None)
        if isinstance(opened_at, datetime):
            trade_metrics["duration_minutes"] = round(
                max(0.0, (datetime.now(timezone.utc) - opened_at).total_seconds() / 60.0),
                2,
            )

        self.rag_memory.record_trade_outcome(
            symbol=self.symbol,
            direction=position.side,
            setup=setup_name,
            feature_vector=feature_vector,
            pnl_usd=float(total_pnl),
            timestamp=datetime.now(timezone.utc).isoformat(),
            risk_usd=float(context.get("risk_usd", context.get("potential_loss")) or 0.0),
            session=str(fusion.get("session") or ""),
            regime=str(fusion.get("regime") or ""),
            trade_metrics=trade_metrics,
        )
        _trace_store = None
        try:
            _pos_id = str(getattr(position, "ticket", "") or getattr(position, "id", "") or "").strip()
            if _pos_id:
                from backend.v3.prospective_trace import ProspectiveTraceStore

                _trace_store = ProspectiveTraceStore(db_path="data/prospective_trace.db")
                if _trace_store.get_by_position_id(_pos_id) is not None:
                    _cl_price = float(getattr(position, "close_price", 0.0) or getattr(position, "entry_price", 1.0) or 1.0)
                    _cl_vol = float(getattr(position, "quantity", 0.0) or 0.01)
                    _trace_store.record_close(
                        position_id=_pos_id,
                        close_deal_id=f"close-{_pos_id}",
                        close_price=_cl_price if _cl_price > 0 else 1.0,
                        closed_volume=_cl_vol if _cl_vol > 0 else 0.01,
                        close_reason=str(trade_metrics.get("close_reason") or "CLOSED"),
                        gross_pnl_usd=float(total_pnl),
                        mfe_usd=trade_metrics.get("mfe_usd"),
                        mae_usd=trade_metrics.get("mae_usd"),
                    )
        except Exception as _exc:
            self.logger.warning("ProspectiveTraceStore record_close error (%s): %s", self.symbol, _exc)
        finally:
            if _trace_store is not None:
                try:
                    _trace_store.close()
                except Exception:
                    pass
        self.setup_circuit_breaker.record_outcome(
            symbol=self.symbol,
            setup=setup_name,
            direction=position.side,
            won=float(total_pnl) > 0.0,
            pnl_usd=float(total_pnl),
        )
        if float(total_pnl) < 0.0:
            # Cooldown direccional anti-ametralladora de 90 segundos para no reentrar en la misma dirección
            self.directional_cooldown_until[position.side.upper()] = datetime.now(timezone.utc) + timedelta(seconds=90)
            self.logger.warning(
                "🛡️ Cooldown direccional activado en %s para %s por 90s tras Stop Loss (PnL: %.2f USD)",
                self.symbol,
                position.side.upper(),
                float(total_pnl),
            )

    def _trading_day(self) -> date:
        try:
            local_tz = ZoneInfo(self.app_config.analysis_timezone)
        except Exception:
            local_tz = timezone.utc
        return datetime.now(timezone.utc).astimezone(local_tz).date()

    def _open_positions(self, symbol: str | None = None) -> list[Position]:
        positions = (
            self.storage.get_open_positions_for_symbol(self.account.name, symbol)
            if symbol is not None else self.storage.get_open_positions(self.account.name)
        )
        return [position for position in positions if position.mode == self.app_config.trading_mode]

    def _restore_state_from_storage(self) -> None:
        with self.runtime.lock:
            if self.runtime.restored:
                return
            self._restore_shared_state_from_storage()
            self.runtime.restored = True

    def _restore_shared_state_from_storage(self) -> None:
        self._restore_symbol_reentry_blocks()
        snapshot = self.storage.get_latest_account_snapshot(self.account.name)
        positions = self._open_positions()

        if self.app_config.trading_mode == "paper":
            # PAPER no permanece protegido mientras el proceso está apagado. No
            # reconstruir posiciones antiguas contra precios actuales ni inventar PnL.
            for position in positions:
                self.storage.close_position(
                    self.account.name,
                    position.symbol,
                    position.entry_order_id,
                    mode=position.mode,
                )
                self.logger.warning(
                    "Posición PAPER antigua cerrada administrativamente al iniciar: %s (%s); sin PnL sintético.",
                    position.symbol,
                    position.entry_order_id,
                )
            positions = []
            ledger = self.storage.get_paper_account_ledger(self.account.name)
            daily_stats = self.storage.get_paper_daily_stats(self.account.name)
            wallet_total = round(
                max(
                    0.0,
                    self.account.paper_balance_usdt
                    + float(ledger["close_pnl"])
                    - float(ledger["entry_fees"])
                    + float(ledger.get("balance_adjustments", 0.0)),
                ),
                2,
            )
            reserved = sum(
                p.margin_used_usdt if p.margin_used_usdt > 0 else p.cost_usdt
                for p in positions
            )
            self.state.wallet_total_usdt = wallet_total
            self.state.paper_balance_usdt = max(0.0, wallet_total - reserved)
            self.state.paper_xrp_balance = sum(
                p.quantity if p.side == "LONG" else -p.quantity for p in positions
            )
            self.state.daily_realized_pnl = float(daily_stats["realized_pnl"])
            self.state.daily_start_equity = round(
                max(0.0, wallet_total - self.state.daily_realized_pnl), 2
            )
            self.state.current_day = self._trading_day()
            cb_state = self.storage.get_circuit_breaker_state(self.account.name)
            self.state.circuit_breaker_triggered = bool(
                cb_state
                and cb_state["triggered"]
                and cb_state["triggered_date"] == self._trading_day().isoformat()
            )
            return

        snapshot_is_current = False
        if snapshot is not None and str(snapshot.get("mode", "")) == self.app_config.trading_mode:
            try:
                created_at = datetime.fromisoformat(str(snapshot["created_at"]).replace("Z", "+00:00"))
                if created_at.tzinfo is None:
                    created_at = created_at.replace(tzinfo=timezone.utc)
                local_tz = ZoneInfo(self.app_config.analysis_timezone)
                snapshot_is_current = created_at.astimezone(local_tz).date() == self._trading_day()
            except (KeyError, TypeError, ValueError):
                snapshot_is_current = False

        if snapshot_is_current:
            self.state.paper_balance_usdt = float(snapshot["paper_balance_usdt"])
            self.state.paper_xrp_balance = float(snapshot["paper_xrp_balance"])
            self.state.daily_start_equity = float(snapshot["estimated_equity"])
            self.state.wallet_total_usdt = float(snapshot["estimated_equity"])

        today_key = self._trading_day().isoformat()
        cb_state = self.storage.get_circuit_breaker_state(self.account.name)
        if (
            self.app_config.strategy.circuit_breaker_daily_loss_pct > 0
            and cb_state
            and cb_state["triggered"]
            and cb_state["triggered_date"] == today_key
        ):
            self.state.circuit_breaker_triggered = True
            self.state.current_day = self._trading_day()
        else:
            self.state.circuit_breaker_triggered = False

        if not positions:
            return

        reconstructed_fee = sum(
            p.cost_usdt
            * self.app_config.strategy.value_for_symbol(
                p.symbol,
                "open_fee_rate",
                self.app_config.strategy.open_fee_rate,
            )
            for p in positions
        )
        reserved = sum(
            p.margin_used_usdt if p.margin_used_usdt > 0 else p.cost_usdt
            for p in positions
        )
        reconstructed_free = max(0.0, self.account.paper_balance_usdt - reserved - reconstructed_fee)
        self.state.wallet_total_usdt = max(
            self.state.wallet_total_usdt,
            reconstructed_free + reserved,
        )
        if abs(self.state.paper_xrp_balance) <= 1e-12:
            self.state.paper_xrp_balance = sum(
                p.quantity if p.side == "LONG" else -p.quantity for p in positions
            )
        if not snapshot_is_current or not bool(snapshot.get("open_position")):
            self.state.paper_balance_usdt = reconstructed_free

    def _restore_symbol_reentry_blocks(self) -> None:
        now_utc = datetime.now(timezone.utc)
        for symbol in self.app_config.symbols:
            latest_close = self.storage.get_latest_close_trade(self.account.name, symbol, mode=self.app_config.trading_mode)
            if not latest_close or not latest_close.get("created_at"):
                continue
            cooldown_key = (
                "loss_reentry_cooldown_minutes"
                if float(latest_close.get("pnl") or 0.0) < 0
                else "reentry_cooldown_minutes"
            )
            default_cd = (
                getattr(self.app_config.strategy, "loss_reentry_cooldown_minutes", 5.0)
                if cooldown_key == "loss_reentry_cooldown_minutes"
                else getattr(self.app_config.strategy, "reentry_cooldown_minutes", 2.0)
            )
            cooldown_minutes = self.app_config.strategy.value_for_symbol(
                symbol,
                cooldown_key,
                default_cd or 5.0,
            )
            if cooldown_minutes <= 0:
                continue
            try:
                closed_at = datetime.fromisoformat(
                    str(latest_close["created_at"]).replace("Z", "+00:00")
                )
                if closed_at.tzinfo is None:
                    assumed_tz = (
                        ZoneInfo(self.app_config.analysis_timezone)
                        if self.storage.is_postgres
                        else timezone.utc
                    )
                    closed_at = closed_at.replace(tzinfo=assumed_tz)
                blocked_until = closed_at.astimezone(timezone.utc) + timedelta(
                    minutes=cooldown_minutes
                )
            except (TypeError, ValueError):
                continue
            if blocked_until > now_utc:
                self.state.symbol_block_until[symbol] = blocked_until

    def run(self) -> None:
        self.logger.info("Iniciando worker para %s en %s", self.account.name, self.symbol)
        supervisor = TradingWorkerSupervisor(
            logger=self.logger,
            controller=self.controller,
            stop_requested=self.stop_event.is_set,
            poll_interval_seconds=self.app_config.poll_interval_seconds,
        )
        supervisor.run(
            initialize=self._initialize_market,
            cycle=self._run_once,
            worker_name=f"{self.account.name}:{self.symbol}",
        )

    def _initialize_market(self) -> None:
        """Connect the market adapter; lifecycle/retry belongs to the supervisor."""
        self.client.load_markets()
        self.client.configure_derivatives(self.symbol)
        if self.whale_flow_monitor is not None:
            self.whale_flow_monitor.start()

    def _run_once(self) -> None:
        raw_ohlcv = self.client.fetch_ohlcv(
            self.symbol,
            self.app_config.timeframe,
            limit=220,
            include_current=True,
        )
        if not raw_ohlcv:
            return

        frame = add_indicators(build_dataframe(raw_ohlcv))
        if len(frame) < 3:
            return
        live_row, closed_frame, signal_row = split_live_and_closed_frame(frame)

        recent_bars = [
            {
                "time": int(r["timestamp"].timestamp()),
                "open": float(r["open"]),
                "high": float(r["high"]),
                "low": float(r["low"]),
                "close": float(r["close"]),
                "volume": float(r["volume"]),
                "ema20": float(r.get("ema_20", r["close"])),
                "ema50": float(r.get("ema_50", r["close"])),
                "rsi": float(r.get("rsi_14", 50.0)),
            }
            for _, r in frame.tail(80).iterrows()
        ]
        with self.snapshot_lock:
            self.latest_candles = recent_bars

        market_context = self._get_market_context(signal_row)
        market_context.update(build_session_context(closed_frame, signal_row, timezone_str=self.app_config.analysis_timezone))
        market_context.update(build_zone_context(
            closed_frame, signal_row, low_probability_threshold=self.app_config.low_probability_zone_threshold,
        ))
        if self.app_config.whale_flow.enabled:
            broker_proxy = broker_activity_proxy(
                self.symbol,
                signal_row,
                market_context,
            )
            if self.whale_flow_monitor is not None:
                flow_snapshot = self.whale_flow_monitor.snapshot()
                flow_snapshot["broker_proxy"] = broker_proxy
                market_context["whale_flow"] = flow_snapshot
            else:
                market_context["whale_flow"] = broker_proxy
        self.storage.save_price(self.account.name, self.symbol, live_row)

        open_positions = self._open_positions(self.symbol)
        position = open_positions[0] if open_positions else None
        close_price = float(live_row["close"])
        contract_size = self.client.get_contract_size(self.symbol)

        with self.runtime.lock:
            synced = self._sync_wallet_balances(close_price, force=bool(open_positions))
            if synced:
                updated_positions = []
                for p in open_positions:
                    rec = self._reconcile_exchange_position(p, close_price)
                    if rec is not None:
                        updated_positions.append(rec)
                restored_all = self._restore_untracked_exchange_positions(live_row, updated_positions)
                updated_positions.extend(restored_all)
                open_positions = updated_positions
                position = open_positions[0] if open_positions else None

            if uses_mt5_orders(self.app_config.trading_mode):
                estimated_equity = self.latest_broker_equity
            else:
                self.runtime.symbol_unrealized_pnl[self.symbol] = sum(
                    calculate_position_metrics(close_price, item, contract_size)[3]
                    for item in open_positions
                )
                estimated_equity = max(
                    0.0, self.state.wallet_total_usdt + sum(self.runtime.symbol_unrealized_pnl.values()),
                )
            roll_daily_context(self.state, self._trading_day(), estimated_equity)

        if self.state.circuit_breaker_triggered:
            for p in open_positions:
                with self.runtime.lock:
                    self.executor.close_position_quantity(p, close_price, p.quantity, "circuit_breaker", self.state)
            open_positions = self._open_positions(self.symbol)
            position = open_positions[0] if open_positions else None
            self._update_snapshot(live_row, None, estimated_equity, "circuit_breaker", market_context)
            return

        with self.runtime.lock:
            self._check_circuit_breaker(estimated_equity)
        if self.state.circuit_breaker_triggered:
            for p in open_positions:
                with self.runtime.lock:
                    self.executor.close_position_quantity(
                        p,
                        close_price,
                        p.quantity,
                        "circuit_breaker",
                        self.state,
                    )
            open_positions = self._open_positions(self.symbol)
            position = open_positions[0] if open_positions else None
            self._update_snapshot(live_row, None, estimated_equity, "circuit_breaker", market_context)
            self._save_snapshot(live_row, None, estimated_equity, "circuit_breaker")
            return

        force_close_generation = self.controller.get_force_close_generation()
        if force_close_generation > self.last_force_close_generation:
            self.last_force_close_generation = force_close_generation
            with self.runtime.lock:
                for p in open_positions:
                    self.executor.close_position_quantity(p, close_price, p.quantity, "manual_force_close", self.state)
            self._update_snapshot(live_row, None, estimated_equity, "manual_force_close", market_context)
            return

        if open_positions:
            for p in open_positions:
                self._manage_open_position(p, live_row, closed_frame, market_context)
            # Re-consultar inmediatamente después del bucle de gestión para refrescar estado tras cierres (TP/SL/trailing)
            open_positions = self._open_positions(self.symbol)
            position = open_positions[0] if open_positions else None
            if open_positions:
                self._update_snapshot(live_row, position, estimated_equity, "in_trade", market_context)

        # Control de posiciones por activo: Permite hasta 3 simultáneas si no están en pérdida crítica
        allow_symbol_entry = False
        if len(open_positions) == 0:
            allow_symbol_entry = True
        elif len(open_positions) < 3:
            spec = self.client.get_symbol_spec(self.symbol) or {}
            tv = float(spec.get("tick_value", 0.0) or 0.0)
            ts = float(spec.get("tick_size", 0.0) or 0.0)
            jpy_usd_rate = 0.0
            if "JPY" in self.symbol.upper() and (tv <= 0.0 or ts <= 0.0) and hasattr(self.client, "get_last_price"):
                jpy_usd_rate = float(self.client.get_last_price("USDJPYm") or 0.0)
            allow_symbol_entry = all(
                p.breakeven_armed
                or (p.stop_loss_price >= p.entry_price if p.side == "LONG" else 0 < p.stop_loss_price <= p.entry_price)
                or calculate_position_metrics(
                    close_price, p, contract_size, tick_value=tv, tick_size=ts, jpy_usd_rate=jpy_usd_rate
                )[3] >= -0.50
                for p in open_positions
            )

        portfolio_positions = self._open_positions()
        global_open_count = len(portfolio_positions)
        if uses_mt5_orders(self.app_config.trading_mode):
            global_open_count = max(
                global_open_count,
                self.client.get_global_open_position_count(),
            )
        max_portfolio = min(self.app_config.strategy.max_simultaneous_positions, 8) if self.app_config.strategy.max_simultaneous_positions > 0 else 8
        if global_open_count < max_portfolio and allow_symbol_entry:
            self._evaluate_signals(closed_frame, signal_row, market_context)
            # Refrescar posiciones tras posible nueva entrada
            open_positions = self._open_positions(self.symbol)
            position = open_positions[0] if open_positions else None

        try:
            from backend.v3.live_bridge import get_shared_v3_bridge

            v3_spec = self.client.get_symbol_spec(self.symbol) if hasattr(self.client, "get_symbol_spec") else {}
            v3_tf = str(getattr(self.app_config, "timeframe", "M5") or "M5")
            v3_positions = self._open_positions()
            v3_prices: dict[str, float] = {self.symbol: close_price}
            v3_specs_by_symbol: dict[str, dict[str, Any]] = {self.symbol: dict(v3_spec or {})}
            v3_jpy_rate = 0.0
            for _p in v3_positions:
                _sym = str(getattr(_p, "symbol", "") or "")
                if _sym and _sym not in v3_prices and hasattr(self.client, "get_last_price"):
                    _lp = float(self.client.get_last_price(_sym) or 0.0)
                    if _lp > 0:
                        v3_prices[_sym] = _lp
                if _sym and _sym not in v3_specs_by_symbol and hasattr(self.client, "get_symbol_spec"):
                    v3_specs_by_symbol[_sym] = dict(self.client.get_symbol_spec(_sym) or {})
                if _sym and "JPY" in _sym.upper() and v3_jpy_rate <= 0 and hasattr(self.client, "get_last_price"):
                    v3_jpy_rate = float(self.client.get_last_price("USDJPYm") or 0.0)
            get_shared_v3_bridge().enqueue_bar_cycle(
                symbol=self.symbol,
                closed_frame=closed_frame,
                signal_row=signal_row,
                market_context=market_context,
                balance_usd=float(getattr(self.state, "balance_usd", 0.0) or estimated_equity),
                equity_usd=float(estimated_equity),
                open_positions=v3_positions,
                symbol_spec_raw=v3_spec or {},
                timeframe=v3_tf,
                symbol_prices=v3_prices,
                symbol_specs_by_symbol=v3_specs_by_symbol,
                jpy_usd_rate=v3_jpy_rate,
            )
        except Exception:
            pass

        if not open_positions:
            self._update_snapshot(live_row, None, estimated_equity, "scanning", market_context)

        self._save_snapshot(live_row, position, estimated_equity, "cycle_ok")

    def _sync_wallet_balances(self, close_price: float, force: bool = False) -> bool:
        now = datetime.now(timezone.utc)
        if not force and self.balance_synced_at and now - self.balance_synced_at < timedelta(seconds=15):
            return False
        if self.app_config.trading_mode not in {"live", "real", "demo"}:
            self.balance_synced_at = now
            return True

        try:
            balance_payload = self.client.fetch_balance()
            positions_payload = self.client.fetch_positions([self.symbol])
            free_usdt = float(balance_payload.get("USDT", {}).get("free", 0.0))
            total_usdt = float(balance_payload.get("USDT", {}).get("total", free_usdt))
            self.state.paper_balance_usdt = max(0.0, free_usdt)
            self.state.wallet_total_usdt = max(0.0, total_usdt)
            self.latest_broker_equity = max(0.0, float(balance_payload.get("equity", total_usdt)))
            active = [p for p in positions_payload if p.get("symbol") == self.symbol]
            self.latest_exchange_position = dict(active[0]) if active else None
            self.latest_exchange_positions = [dict(p) for p in active]
        except Exception as exc:
            raise RuntimeError(f"Error sincronizando balance y posiciones de {self.symbol}") from exc
        self.balance_synced_at = now
        return True

    def _restore_untracked_exchange_position(
        self,
        row: pd.Series,
        exchange_position: dict[str, Any] | None = None,
    ) -> Position | None:
        target_pos = (
            exchange_position
            if exchange_position is not None
            else getattr(self, "latest_exchange_position", None)
        )
        return restore_untracked_exchange_position(
            symbol=self.symbol,
            account_name=self.account.name,
            trading_mode=self.app_config.trading_mode,
            exchange_position=target_pos,
            client=self.client,
            storage=self.storage,
            row=row,
            logger=self.logger,
        )

    def _restore_untracked_exchange_positions(
        self,
        row: pd.Series,
        tracked_positions: list[Position] | None = None,
    ) -> list[Position]:
        tracked = tracked_positions or []
        tracked_order_ids = {str(p.entry_order_id) for p in tracked if p.entry_order_id}
        restored_positions: list[Position] = []
        exchange_positions = getattr(self, "latest_exchange_positions", [])
        for ex_pos in exchange_positions:
            pos_id = str(ex_pos.get("id", ""))
            if not pos_id or pos_id not in tracked_order_ids:
                restored = self._restore_untracked_exchange_position(row, exchange_position=ex_pos)
                if restored:
                    restored_positions.append(restored)
                    if restored.entry_order_id:
                        tracked_order_ids.add(str(restored.entry_order_id))
        return restored_positions

    def _reconcile_exchange_position(
        self,
        position: Position,
        current_price: float,
    ) -> Position | None:
        matching_exchange = None
        exchange_positions = getattr(self, "latest_exchange_positions", [])
        if position.entry_order_id:
            for p in exchange_positions:
                if str(p.get("id")) == str(position.entry_order_id):
                    matching_exchange = p
                    break
        return reconcile_exchange_position(
            position=position,
            exchange_position=matching_exchange,
            trading_mode=self.app_config.trading_mode,
            close_price=current_price,
            storage=self.storage,
            state=self.state,
            executor=self.executor,
            logger=self.logger,
        )

    def _check_circuit_breaker(self, estimated_equity: float) -> None:
        if circuit_breaker_reached(
            self.state.daily_start_equity,
            estimated_equity,
            self.app_config.strategy.circuit_breaker_daily_loss_pct,
            self.app_config.strategy.circuit_breaker_daily_loss_usd,
        ):
            self.state.circuit_breaker_triggered = True
            self.storage.set_circuit_breaker_state(self.account.name, True, self._trading_day().isoformat())

    def _get_market_context(self, row: pd.Series) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        # REDUCIDO de 20s a 5s para reducir lag en tendencias HTF
        if self.market_context_updated_at and now - self.market_context_updated_at < timedelta(seconds=5) and self.market_context_cache:
            return dict(self.market_context_cache)

        context: dict[str, Any] = {}
        timeframe_analysis = []
        for timeframe in ("5m", "15m", "20m", "30m", "1h", "2h", "3h", "4h"):
            try:
                raw = self.client.fetch_ohlcv(
                    self.symbol,
                    timeframe,
                    limit=605 if timeframe == "5m" else 120,
                    include_current=False,
                )
                if raw:
                    df = add_indicators(build_dataframe(raw))
                    if len(df) < 3:
                        continue
                    self.timeframe_dataframes[timeframe] = df
                    signals = build_closed_timeframe_context(df, timeframe)
                    context.update(signals)
                    timeframe_analysis.append(summarize_timeframe(signals, timeframe))
                    if timeframe == "5m":
                        bars_25m = aggregate_closed_25m(df)
                        if len(bars_25m) >= 50:
                            signals_25m = build_closed_timeframe_context(add_indicators(bars_25m), "25m")
                            context.update(signals_25m)
                            timeframe_analysis.append(summarize_timeframe(signals_25m, "25m"))
            except Exception:
                self.logger.debug("No se pudo construir contexto %s para %s", timeframe, self.symbol)

        context["timeframe_analysis"] = timeframe_analysis
        try:
            raw_daily = self.client.fetch_ohlcv(
                self.symbol,
                "1d",
                limit=5,
                include_current=True,
            )
            if raw_daily:
                daily_df = build_dataframe(raw_daily)
                self.timeframe_dataframes["1d"] = daily_df
                context.update(build_daily_liquidity_context(daily_df))
        except Exception:
            self.logger.debug("No se pudo calcular PDH/PDL para %s", self.symbol)

        t1h = bool(context.get("trend_1h_aligned", False))
        t15m = bool(context.get("trend_15m_aligned", False))
        b1h = bool(context.get("trend_1h_bearish", False))
        b15m = bool(context.get("trend_15m_bearish", False))

        adx_val = float(row.get("adx", row.get("adx_14", 20.0)))
        s1h_bull = bool(context.get("structure_1h_bullish", False))
        s1h_bear = bool(context.get("structure_1h_bearish", False))

        # Clasificación estricta de régimen de mercado:
        if (t1h and t15m) or (t1h and s1h_bull and not b15m):
            market_regime = "STRONG_TREND_BULLISH" if adx_val >= 20.0 else "tendencia_alcista"
            htf_bias = "BULLISH"
        elif (b1h and b15m) or (b1h and s1h_bear and not t15m):
            market_regime = "STRONG_TREND_BEARISH" if adx_val >= 20.0 else "bajista"
            htf_bias = "BEARISH"
        elif adx_val < 18.0 or (t1h and b15m) or (b1h and t15m):
            market_regime = "RANGING_CHOP"
            htf_bias = "NEUTRAL"
        else:
            market_regime = (
                "rango_constructivo"
                if (t1h or t15m)
                else ("rango_bajista" if (b1h or b15m) else "mixto")
            )
            htf_bias = "SIDEWAYS"

        context["trend_15m"] = "BULLISH" if t15m else ("BEARISH" if b15m else "SIDEWAYS")
        context["trend_1h"] = "BULLISH" if t1h else ("BEARISH" if b1h else "SIDEWAYS")
        context["trend_15m_aligned"] = t15m
        context["trend_15m_bearish"] = b15m
        context["trend_1h_aligned"] = t1h
        context["trend_1h_bearish"] = b1h
        context["trend_htf_bias"] = htf_bias
        context["market_regime"] = market_regime
        distance = abs(float(row.get("distance_from_ema20_pct", 0.0)))
        bb_width = float(row.get("bb_width_pct", 0.0))
        if distance > self.app_config.strategy.max_distance_from_ema20_pct:
            context["risk_state"] = "sobreextendido"
        elif 0 < bb_width < self.app_config.strategy.min_atr_pct * 4:
            context["risk_state"] = "compresion"
        else:
            context["risk_state"] = str(context["market_regime"])

        spread_pct = 1.0
        try:
            ticker = self.client.fetch_ticker(self.symbol)
            bid = float(ticker.get("bid") or 0.0)
            ask = float(ticker.get("ask") or 0.0)
            spread_pct = (ask - bid) / ask if ask > 0 and bid > 0 else 1.0
        except Exception as exc:
            self.logger.debug("Ticker no disponible para %s: %s", self.symbol, exc)
        context["micro_spread_pct"] = spread_pct
        ref_spread = float(getattr(self.app_config.strategy, "spread_limit_pct", 0.0015) or 0.0015)
        context["spread_ratio"] = (spread_pct / ref_spread) if (spread_pct < 1.0 and ref_spread > 0) else 999.0

        try:
            book = self.client.fetch_order_book(self.symbol, limit=20)
            bids = book.get("bids") or []
            asks = book.get("asks") or []
            bid_volume = sum(float(level[1]) for level in bids)
            ask_volume = sum(float(level[1]) for level in asks)
            total_volume = bid_volume + ask_volume
            context["order_book_imbalance"] = (
                (bid_volume - ask_volume) / total_volume if total_volume > 0 else 0.0
            )
            context["micro_liquidity_ok"] = bool(
                bids
                and asks
                and spread_pct <= self.app_config.strategy.spread_limit_pct
            )
        except Exception as exc:
            self.logger.debug("Libro de órdenes no disponible para %s: %s", self.symbol, exc)
            context["order_book_imbalance"] = 0.0
            context["micro_liquidity_ok"] = False
        self.market_context_cache = dict(context)
        self.market_context_updated_at = now
        return context

    def _evaluate_signals(self, frame: pd.DataFrame, row: pd.Series, market_context: dict[str, Any]) -> None:
        cooldown_active = (
            is_cooldown_active(self.state.post_profit_cooldown_until)
            or is_cooldown_active(self.state.post_loss_cooldown_until)
        )
        bypass_cooldown = bool(
            self.app_config.experiment.enabled
            and self.app_config.experiment.bypass_cooldowns
        )
        if self.controller.is_paused() or (cooldown_active and not bypass_cooldown):
            return

        candle_key = str(row.get("timestamp", ""))
        if candle_key != self.signal_candle_key:
            self.signal_candle_key = candle_key
            self.executed_signal_keys.clear()

        utc_hour = datetime.now(timezone.utc).hour
        historical_context = (
            self.storage.get_hourly_history_context(utc_hour)
            if "XRP" in self.symbol.upper()
            else {"avg_hourly_return": 0.0, "positive_hour_ratio": 0.5}
        )

        entry_setup = ""
        signal_key = ""
        confluence_groups: list[str] = []
        confluence_confirmations: list[str] = []
        candidate_setups: list[str] = []
        ml_probability: float | None = None
        ml_threshold: float | None = None
        ml_available = False
        ml_approved = True
        experiment_direction = ""
        confirmation_event_key = ""
        experiment_decision: SignalDecision | None = None
        experiment_active = bool(
            self.app_config.experiment.enabled
            and self.app_config.experiment.bypass_entry_filters
        )
        if experiment_active:
            candidates = detect_experiment_signals(
                frame,
                row,
                market_context,
                self.app_config.experiment.enabled_setups,
            )
            candidates = [
                candidate
                for candidate in candidates
                if f"{candle_key}:{candidate.setup}:{candidate.direction}"
                not in self.executed_signal_keys
            ]
            if self.app_config.experiment.confluence_enabled:
                selected = fuse_experiment_signals(
                    candidates,
                    row,
                    market_context,
                    rotation_index=self.experiment_rotation_index,
                    minimum_confirmation_groups=self.app_config.experiment.minimum_confirmation_groups,
                    minimum_body_atr_ratio=self.app_config.experiment.minimum_body_atr_ratio,
                    breakout_penetration_atr_ratio=self.app_config.experiment.breakout_penetration_atr_ratio,
                    minimum_volume_ratio=self.app_config.experiment.minimum_volume_ratio,
                    exceptional_body_atr_ratio=self.app_config.strategy.value_for_symbol(
                        self.symbol, "exceptional_m1_body_atr_ratio", 1.20
                    ),
                    exceptional_volume_ratio=self.app_config.strategy.value_for_symbol(
                        self.symbol, "exceptional_m1_volume_ratio", 1.10
                    ),
                    exceptional_requires_both_higher_timeframes=self.app_config.strategy.bool_for_symbol(
                        self.symbol, "exceptional_m1_requires_both_higher_timeframes", False
                    ),
                    require_htf_ltf_confirmation=(
                        self.app_config.experiment.require_htf_ltf_confirmation
                    ),
                )
            else:
                selected = choose_experiment_signal(candidates, self.experiment_rotation_index)
            if selected is None:
                return
            self.experiment_rotation_index += 1
            entry_setup = selected.setup
            confluence_groups = list(getattr(selected, "confirmation_groups", ()))
            confluence_confirmations = list(getattr(selected, "confirmations", ()))
            candidate_setups = list(getattr(selected, "candidate_setups", (entry_setup,)))
            confluence_approved = bool(getattr(selected, "approved", True))
            ml_result = self.entry_quality_model.evaluate(
                row,
                market_context,
                self.symbol,
                selected.direction,
                selected.setup,
                history=frame,
            )
            ml_available = ml_result.available
            ml_approved = ml_result.approved
            ml_probability = ml_result.probability
            ml_threshold = ml_result.threshold
            combined_reason = selected.reason
            if ml_available:
                combined_reason = f"{combined_reason}; {ml_result.reason}"
            decision = SignalDecision(
                approved=confluence_approved,
                score=selected.score,
                confidence=(
                    "experimental_confluence_ml"
                    if ml_available
                    else "experimental_confluence"
                    if self.app_config.experiment.confluence_enabled
                    else "experimental"
                ),
                reason=f"experiment:{selected.setup}; {combined_reason}",
            )
            experiment_direction = selected.direction.upper()
            if self.app_config.experiment.require_htf_ltf_confirmation:
                confirmation_event_key = build_confirmation_event_key(
                    self.symbol,
                    experiment_direction,
                    market_context,
                )
            experiment_decision = decision
            rejected = SignalDecision(False, 0.0, "experimental", "dirección no seleccionada")
            should_long = confluence_approved and experiment_direction == "LONG"
            should_short = confluence_approved and experiment_direction == "SHORT"
            signal_key = f"{candle_key}:{selected.setup}:{selected.direction}"
            long_decision = decision if experiment_direction == "LONG" else rejected
            short_decision = decision if experiment_direction == "SHORT" else rejected
        else:
            strategy_mode = self.controller.get_strategy_mode()
            use_grid = (
                strategy_mode == "adaptive_grid"
                or (
                    strategy_mode == "hybrid_auto"
                    and market_context.get("market_regime") in {"rango", "rango_constructivo", "mixto", "lateral"}
                )
            )
            if use_grid:
                session = self.market_strategy.get_session_info(self.market_strategy.candle_time(row))
                if not session.is_tradable:
                    should_long, long_decision = False, SignalDecision(False, 0.0, "session_veto", session.reason)
                    should_short, short_decision = False, SignalDecision(False, 0.0, "session_veto", session.reason)
                else:
                    portfolio_positions = self._open_positions()
                    grid_enter, grid_side, grid_sl, grid_tp, grid_reason = self.grid_strategy.evaluate_entry(
                        self.symbol,
                        float(row["close"]),
                        row,
                        portfolio_positions,
                    )
                    if grid_enter:
                        should_long = grid_side == "LONG"
                        should_short = grid_side == "SHORT"
                        grid_dec = SignalDecision(
                            approved=True,
                            score=82.0,
                            confidence="adaptive_grid",
                            reason=f"grid:{grid_reason}",
                        )
                        entry_setup = grid_reason
                        long_decision = grid_dec if should_long else SignalDecision(False, 0.0, "grid", "no long")
                        short_decision = grid_dec if should_short else SignalDecision(False, 0.0, "grid", "no short")
                    else:
                        should_long, long_decision = False, SignalDecision(False, 0.0, "grid", "no grid trigger")
                        should_short, short_decision = False, SignalDecision(False, 0.0, "grid", "no grid trigger")
            else:
                routed_mode = strategy_mode
                try:
                    regime_str = str(market_context.get("market_regime", "normal") or "normal")
                    regime_up = regime_str.upper()
                    t4h = bool(market_context.get("trend_4h_aligned") or market_context.get("trend_4h") == "BULLISH")
                    t1h = bool(market_context.get("trend_1h_aligned") or market_context.get("trend_1h") == "BULLISH")
                    t5m = bool(market_context.get("trend_5m_aligned") or market_context.get("trend_5m") == "BULLISH")
                    b4h = bool(market_context.get("trend_4h_bearish") or market_context.get("trend_4h") == "BEARISH")
                    b1h = bool(market_context.get("trend_1h_bearish") or market_context.get("trend_1h") == "BEARISH")
                    b5m = bool(market_context.get("trend_5m_bearish") or market_context.get("trend_5m") == "BEARISH")
                    aligned_early_turn = (t4h and t1h and t5m) or (b4h and b1h and b5m)
                    if str(strategy_mode).lower() == "zone_bos_retest" and (
                        any(k in regime_up for k in ("TREND", "TENDENCIA", "BAJISTA"))
                        or (regime_up == "RANGING_CHOP" and aligned_early_turn)
                    ):
                        routed_mode = "modular"
                    market_context["routed_strategy_mode"] = routed_mode
                except Exception:
                    routed_mode = strategy_mode
                action, entry_setup, market_decision = evaluate_market_entry(
                    self.market_strategy, self.setup_tracker, frame, row, market_context,
                    self.timeframe_dataframes, self.state, self.logger,
                    strategy_mode=routed_mode,
                )
                should_long = action == "LONG"
                should_short = action == "SHORT"
                hold = SignalDecision(False, 0.0, market_decision.confidence, market_decision.reason)
                long_decision = market_decision if should_long else hold
                short_decision = market_decision if should_short else hold

                if strategy_mode == "conservative":
                    if long_decision.score < 80.0:
                        should_long = False
                    if short_decision.score < 80.0:
                        should_short = False

        market_ok, market_reason = self.client.validate_symbol_market(self.symbol)
        ticker = self.client.fetch_ticker(self.symbol) if market_ok else {}
        bid = float(ticker.get("bid") or row["close"])
        ask = float(ticker.get("ask") or row["close"])
        spread_pct = max(0.0, (ask - bid) / ask) if ask else 0.0

        if experiment_active:
            direction = experiment_direction
            approved = bool(confluence_approved)
            assert experiment_decision is not None
            decision = experiment_decision
        else:
            if should_short and not should_long:
                direction = "SHORT"
                approved = True
                decision = short_decision
            elif should_long and not should_short:
                direction = "LONG"
                approved = True
                decision = long_decision
            elif should_long and should_short:
                if short_decision.score >= long_decision.score:
                    direction = "SHORT"
                    approved = True
                    decision = short_decision
                else:
                    direction = "LONG"
                    approved = True
                    decision = long_decision
            else:
                direction = "LONG" if long_decision.score >= short_decision.score else "SHORT"
                approved = False
                decision = long_decision if direction == "LONG" else short_decision

        # Sincronización estricta: asegurar que el setup corresponda a la dirección elegida
        if direction == "SHORT" and entry_setup.endswith("_long"):
            entry_setup = entry_setup[:-5] + "_short"
        elif direction == "LONG" and entry_setup.endswith("_short"):
            entry_setup = entry_setup[:-6] + "_long"

        if not experiment_active:
            signal_key = f"{candle_key}:normal:{direction}"
        rejection = ""
        feat_list: list[float] = []
        ml_veto_overridden = False
        rag_samples = 0
        rag_confidence_delta = 0.0
        rag_reason = ""
        rag_score_before: float | None = None
        rag_session = ""
        rag_regime = str(market_context.get("market_regime") or "")
        if approved:
            # 1. Machine Learning Inference
            ml_res = self.entry_quality_model.evaluate(
                row,
                market_context,
                self.symbol,
                direction,
                entry_setup,
                history=frame,
            )
            ml_available = ml_res.available
            ml_approved = ml_res.approved
            ml_probability = ml_res.probability
            ml_threshold = ml_res.threshold
            if ml_res.available and not ml_res.approved:
                ml_veto_overridden = True
                self.logger.info(
                    "ML informativo (%s): %s (sin veto operativo)",
                    self.symbol,
                    ml_res.reason,
                )

        if approved:
            # The persisted RAG vectors use the 69-column schema.
            row_frame = pd.DataFrame([row.to_dict()])
            context_frame = pd.DataFrame([market_context], index=row_frame.index)
            features = build_feature_frame(row_frame, context_frame, self.symbol, direction, entry_setup)
            feat_list = features.iloc[0, :69].tolist()
            rag_session = self.market_strategy.get_session_info(
                self.market_strategy.candle_time(row)
            ).current_session
            # 3. Memoria Adaptativa RAG
            rag_insight = self.rag_memory.query_similarity(
                self.symbol,
                direction,
                feat_list,
                setup=entry_setup,
                session=rag_session,
                regime=rag_regime,
            )
            rag_samples = rag_insight.samples_found
            rag_confidence_delta = rag_insight.confidence_delta
            rag_reason = rag_insight.reason
            if (
                rag_insight.available
                and rag_insight.samples_found >= self.rag_memory.min_samples
            ):
                rag_confidence_delta, protect_score = _rag_consensus(
                    rag_insight, ml_available, ml_probability, ml_threshold
                )
                if protect_score:
                    rag_score_before = decision.score
                decision.score = max(0.0, min(100.0, decision.score + rag_confidence_delta))
                if (
                    not protect_score
                    and decision.score < self.app_config.strategy.min_entry_score
                    and not experiment_active
                ):
                    approved = False
                    rejection = f"Score insuficiente tras RAG ({decision.score:.1f} < {self.app_config.strategy.min_entry_score}): {rag_insight.reason}"
                    self.logger.warning("🚫 Entrada %s vetada por RAG: %s", self.symbol, rejection)
                elif rag_insight.confidence_delta >= 6.0:
                    self.logger.info("⭐ Entrada %s fortalecida por RAG: %s (+%.1f pts)", self.symbol, rag_insight.reason, rag_insight.confidence_delta)

            # 4. Disyuntor Dinámico de Setups (SetupCircuitBreaker)
            if approved:
                scb_blocked, scb_reason = self.setup_circuit_breaker.is_blocked(
                    self.symbol, entry_setup, direction
                )
                if scb_blocked:
                    if self.app_config.experiment.enabled and self.app_config.experiment.bypass_cooldowns:
                        self.logger.info("⚡ SetupCircuitBreaker ignorado por bypass_cooldowns para %s | %s", self.symbol, entry_setup)
                    else:
                        approved = False
                        rejection = f"disyuntor activo por racha de pérdidas: {scb_reason}"
                        self.logger.warning(
                            "🛡️ SetupCircuitBreaker vetando %s | %s | %s: %s",
                            self.symbol,
                            entry_setup,
                            direction,
                            scb_reason,
                        )

        entry_price = ask if direction == "LONG" and ask > 0 else bid if bid > 0 else float(row["close"])
        slippage_pct = abs(entry_price - float(row["close"])) / max(float(row["close"]), 1e-9)
        leverage = (
            self.client.get_account_leverage()
            if self.app_config.exchange == "exness"
            else self.strategy.select_leverage(decision.score)
        )
        rejection = rejection or ""
        slot_reserved = False
        sizing_preview: dict[str, float] = {}
        daily_stats = self.storage.get_paper_daily_stats(self.account.name, mode=self.app_config.trading_mode)
        daily_peak_profit = float(daily_stats.get("peak_realized_pnl", 0.0))
        daily_profit_floor = profit_lock_floor(self.app_config.strategy, daily_stats)
        news_snapshot = (
            self.news_service.get_snapshot()
            if self.app_config.news.enabled and (
                self.app_config.news.provider == "us_official_rss"
                or ("XRP" in self.symbol.upper() and self.app_config.news.block_on_negative_news)
            )
            else None
        )
        blocked_until = self.state.symbol_block_until.get(self.symbol)
        dir_blocked_until = self.directional_cooldown_until.get(direction)
        execution_retry_remaining = max(
            0.0, float(getattr(self.executor, "execution_retry_after", 0.0)) - time.monotonic()
        )
        execution_retry_reason = str(getattr(self.executor, "execution_retry_reason", ""))
        strategy = self.app_config.strategy
        target_score = float(strategy.value_for_symbol(self.symbol, "min_entry_score", strategy.min_entry_score))
        eligibility_score = decision.score if rag_score_before is None else rag_score_before
        if self.controller.get_profile() == "conservador":
            target_score = max(80.0, target_score)
        if approved and execution_retry_remaining > 0:
            rejection = execution_retry_reason or (
                f"Reintento de orden suspendido ({execution_retry_remaining:.0f}s restantes)"
            )
        elif (
            approved
            and dir_blocked_until
            and datetime.now(timezone.utc) < dir_blocked_until
            and not bypass_cooldown
        ):
            remaining_s = (dir_blocked_until - datetime.now(timezone.utc)).total_seconds()
            rejection = f"cooldown direccional activo para {direction} tras pérdida ({remaining_s:.0f}s restantes para estabilización de mercado)"
        elif (
            approved
            and confirmation_event_key
            and confirmation_event_key in self.consumed_confirmation_keys
        ):
            rejection = "evento HTF ya consumido; esperando una confirmacion macro nueva"
        elif (
            approved
            and blocked_until
            and datetime.now(timezone.utc) < blocked_until
            and not bypass_cooldown
        ):
            rejection = f"cooldown activo tras cierre hasta {blocked_until.strftime('%H:%M:%S')}"
        elif approved and signal_key in self.executed_signal_keys:
            rejection = "señal ya ejecutada en esta vela"
        elif approved and not self.app_config.strategy.execution_enabled_for_symbol(self.symbol):
            rejection = "instrumento configurado sólo para análisis"
        elif approved and not entry_score_allowed(eligibility_score, target_score, experiment_active):
            rejection = f"score insuficiente ({eligibility_score:.0f}/{target_score:.0f})"
        elif approved and not experiment_active and market_context.get(
            f"zone_{direction.lower()}_low_probability_block", False,
        ):
            rejection = "zona activa con probabilidad inferior al umbral configurado"
        elif approved and entry_setup.startswith(("inst_", "smc_fvg_fib_")) and not meets_entry_geometry(
            direction, entry_price, decision.stop_loss_price, decision.take_profit_price,
            minimum_entry_stop(self.market_strategy, entry_price, max(0.0, ask - bid)),
        ):
            rejection = "la cotización ejecutable ya no cumple el stop mínimo o el objetivo 2:1"
        elif approved:
            rejection = daily_entry_rejection(strategy, daily_stats) or market_entry_rejection(
                strategy, market_ok=market_ok, market_reason=market_reason,
                spread=spread_pct, slippage=slippage_pct, experiment_active=experiment_active,
                macro_status=lambda: self.macro_calendar.is_news_blocked(self.symbol),
                news_reason=news_snapshot.reason if (
                    direction == "LONG" and news_snapshot is not None and news_snapshot.should_block_buy
                ) else "",
            )
        if (
            approved
            and not rejection
            and experiment_active
            and self.app_config.experiment.bypass_monetary_risk
        ):
            capacity_ok, capacity_reason, sizing_preview = self.executor.preview_fixed_lot_capacity(
                direction,
                entry_price,
                self.state,
            )
            if not capacity_ok:
                rejection = capacity_reason
        if approved and not rejection:
            loss_guard = self.loss_pattern_guard.evaluate(self.symbol, entry_setup, direction, self.app_config.trading_mode)
            if loss_guard.blocked:
                rejection = loss_guard.reason

        if approved and not rejection:
            symbol_open_positions = self._open_positions(self.symbol)

            # Regla de Capital Micro: Si el balance de la cuenta es menor a $60 USD, solo 1 posición por símbolo
            account_balance = float(getattr(self.runtime.state, "paper_balance_usdt", 100.0))
            if hasattr(self.client, "get_account_info"):
                try:
                    acc_info = self.client.get_account_info()
                    if acc_info and "balance" in acc_info:
                        account_balance = float(acc_info["balance"])
                except Exception:
                    pass

            max_symbol_positions = 1 if account_balance < 60.0 else min(self.app_config.strategy.max_simultaneous_positions, 2)

            if len(symbol_open_positions) >= max_symbol_positions:
                rejection = f"límite de posiciones para {self.symbol} alcanzado ({len(symbol_open_positions)}/{max_symbol_positions})"
            elif symbol_open_positions:
                opposite_side = [p for p in symbol_open_positions if p.side != direction]
                if opposite_side:
                    rejection = f"auto-hedging bloqueado: ya existe posición {opposite_side[0].side} abierta en {self.symbol}"
                else:
                    same_side = symbol_open_positions
                    # Permitir piramidar SOLO si las posiciones previas están completamente blindadas en Break-Even
                    is_protected = lambda p: p.breakeven_armed or (
                        p.stop_loss_price >= p.entry_price if p.side == "LONG" else 0 < p.stop_loss_price <= p.entry_price
                    )
                    if not all(is_protected(p) for p in same_side):
                        rejection = f"posiciones previas en {self.symbol} deben tener Stop Loss en Break-Even antes de agregar otra"
                    else:
                        # Espaciado prudente de 180 segundos (3 minutos)
                        now_utc = datetime.now(timezone.utc)
                        for p in same_side:
                            dt = _parse_pos_time(p.opened_at)
                            if dt and (now_utc - dt).total_seconds() < 180.0:
                                elapsed = (now_utc - dt).total_seconds()
                                rejection = f"espaciado mínimo entre entradas en {self.symbol} ({elapsed:.0f}s < 180s)"
                                break

        reviewed_entry_plan = None
        if approved and not rejection:
            sizing_preview = self.executor.execute_entry(
                direction, decision, entry_price, leverage, row, market_context,
                self.state, self.controller.get_capital_fraction(), preview_only=True,
            )
            if sizing_preview is None:
                sizing_preview = {}
                rejection = f"Plan no viable: {self.executor.last_execution_error}"
        if approved and not rejection and self.automatic_llm.enabled:
            llm_context = review_context(
                self.symbol, row, market_context, direction, entry_setup, entry_plan=sizing_preview,
                spread_fraction=float(spread_pct), slippage_fraction=float(slippage_pct),
            )
            llm_context["signal_reason"] = str(decision.reason)[:300]
            llm_review = self.automatic_llm.evaluate(
                "entry", f"{candle_key}|{direction}|{entry_setup}", llm_context, float(entry_price)
            )
            if llm_review.get("action") != "ALLOW":
                rejection = f"LLM automático: {llm_review['reason']}"
            else:
                reviewed_entry_plan = llm_review["entry_plan"]

        # Reserve only after every per-symbol, sizing, and plan guard has passed.
        # The portfolio checks must also run before global ranking so an entry that
        # cannot pass break-even/capacity rules never consumes a ranking winner.
        exposure_keys = []
        if approved and not rejection:
            bucket_cap = None
            if strategy.correlation_guard_enabled:
                atr_average = float(row.get("atr_14_sma20", 0.0) or 0.0)
                atr_ratio = (
                    float(row.get("atr_14", 0.0)) / atr_average
                    if atr_average > 0 else float(row.get("atr_ratio_20", 1.0))
                )
                high_vol_stress = (
                    market_context.get("risk_state") == "sobreextendido"
                    or (strategy.spread_limit_pct > 0 and spread_pct >= 0.75 * strategy.spread_limit_pct)
                    or atr_ratio >= strategy.high_vol_atr_ratio_threshold
                )
                bucket_cap = (
                    strategy.high_vol_max_unprotected_per_bucket if high_vol_stress
                    else strategy.max_unprotected_per_bucket
                )
                exposure_keys = get_exposure_keys(self.symbol, direction)
            with self.runtime.lock:
                portfolio_positions = self._open_positions()
                open_positions_count = len(portfolio_positions)
                if uses_mt5_orders(self.app_config.trading_mode):
                    open_positions_count = max(
                        open_positions_count,
                        self.client.get_global_open_position_count(),
                    )
                base_max = min(self.app_config.strategy.max_simultaneous_positions, 8) if self.app_config.strategy.max_simultaneous_positions > 0 else 4
                maximum = base_max
                if open_positions_count >= maximum:
                    rejection = f"techo global de posiciones alcanzado ({open_positions_count}/{maximum})"
                else:
                    existing_positions_protected = bool(portfolio_positions) and all(
                        is_position_protected(position)
                        for position in portfolio_positions
                    )
                    daily_loss_cap = float(self.app_config.strategy.circuit_breaker_daily_loss_usd)
                    open_risk_usd = 0.0
                    for pos in portfolio_positions:
                        if pos.breakeven_armed or pos.stop_loss_price <= 0:
                            continue
                        adverse_dist = (
                            max(0.0, pos.entry_price - pos.stop_loss_price)
                            if pos.side == "LONG"
                            else max(0.0, pos.stop_loss_price - pos.entry_price)
                        )
                        if adverse_dist <= 0:
                            continue
                        c_size = (
                            pos.cost_usdt / (pos.entry_price * max(pos.quantity, 1e-12))
                            if pos.entry_price > 0 and pos.quantity > 0
                            else 0.0
                        )
                        pos_risk = adverse_dist * pos.quantity * c_size
                        if "JPY" in pos.symbol.upper() and pos.entry_price > 0:
                            pos_risk /= pos.entry_price
                        open_risk_usd += pos_risk
                    new_trade_risk = float(sizing_preview.get("risk_usd", 0.0) or 0.0)
                    remaining_daily_cap = max(0.0, daily_loss_cap + float(daily_stats.get("realized_pnl", 0.0) or 0.0))
                    if daily_loss_cap > 0 and (open_risk_usd + new_trade_risk) > remaining_daily_cap + 1e-6:
                        slot_reserved = False
                        rejection = (
                            f"riesgo abierto total ({open_risk_usd + new_trade_risk:.2f} USD) "
                            f"supera límite diario restante ({remaining_daily_cap:.2f} USD)"
                        )
                    else:
                        slot_reserved, portfolio_rejection = self.runtime.reserve_portfolio_entry(
                            open_positions=open_positions_count,
                            maximum=maximum,
                            score=eligibility_score,
                            second_min_score=self.app_config.strategy.value_for_symbol(
                                self.symbol,
                                "second_position_min_score",
                                self.app_config.strategy.second_position_min_score,
                            ),
                            second_requires_protected=self.app_config.strategy.bool_for_symbol(
                                self.symbol,
                                "second_position_requires_protected",
                                self.app_config.strategy.second_position_requires_protected,
                            ),
                            third_min_score=self.app_config.strategy.third_position_min_score,
                            third_requires_protected=self.app_config.strategy.third_position_requires_protected,
                            existing_positions_protected=existing_positions_protected,
                            symbol=self.symbol,
                            side=direction,
                            bucket_cap=bucket_cap,
                            portfolio_positions=portfolio_positions,
                        )
                        if not slot_reserved:
                            rejection = portfolio_rejection

        if (
            approved and not rejection and slot_reserved
            and self.signal_coordinator is not None
            and self.app_config.strategy.execution_enabled_for_symbol(self.symbol)
        ):
            try:
                selected, winner = self.signal_coordinator.submit(
                    account_name=self.account.name,
                    candle_key=candle_key,
                    symbol=self.symbol,
                    score=decision.score + self.app_config.strategy.value_for_symbol(
                        self.symbol, "portfolio_priority_bonus", 0.0
                    ),
                    eligible=True,
                )
            except Exception:
                self.runtime.release_entry(exposure_keys=exposure_keys)
                slot_reserved = False
                rejection = "ranking global: coordinador no disponible"
                self.logger.exception("No se pudo completar el ranking global de %s", self.symbol)
            else:
                if not selected:
                    self.runtime.release_entry(exposure_keys=exposure_keys)
                    slot_reserved = False
                    rejection = (
                        f"ranking global: señal superior en {winner}"
                        if winner
                        else "ranking global: ninguna señal elegible"
                    )
        approved = bool(approved and not rejection and slot_reserved)
        try:
            audit_reason = rejection or f"{direction}: {decision.reason}"
            if ml_veto_overridden:
                audit_reason += (
                    f"; ML advisory {float(ml_probability or 0.0):.1%} no veto "
                    f"(impulse BTC PAPER score {decision.score:.0f})"
                )
            effective_rejection_reason = (
                "" if approved else (rejection or decision.reason)
            )
            timeframe_analysis = list(market_context.get("timeframe_analysis", []))
            base_timeframe = self.app_config.timeframe
            base_context = build_closed_timeframe_context(frame, base_timeframe)
            if base_context and all(item["timeframe"] != base_timeframe for item in timeframe_analysis):
                timeframe_analysis.insert(0, summarize_timeframe(base_context, base_timeframe))

            with self.snapshot_lock:
                self.latest_ai_decision = {
                    "symbol": self.symbol,
                    "direction": direction if approved or decision.score > 0 else None,
                    "signal_state": "APPROVED" if approved else "NO_SIGNAL" if decision.score == 0 else "FILTERED",
                    "score": decision.score,
                    "confidence": decision.confidence,
                    "approved": approved,
                    "experiment_mode": experiment_active,
                    "experiment_setup": entry_setup,
                    "candidate_setups": candidate_setups,
                    "confluence_groups": confluence_groups,
                    "confluence_confirmations": confluence_confirmations,
                    "confluence_count": len(confluence_groups),
                    "ml_available": ml_available,
                    "ml_approved": ml_approved,
                    "ml_probability": ml_probability,
                    "ml_threshold": ml_threshold,
                    "rag_samples": rag_samples,
                    "rag_confidence_delta": rag_confidence_delta,
                    "rag_reason": rag_reason,
                    "long_score": long_decision.score,
                    "short_score": short_decision.score,
                    "reasons": decision.reason.split(", ") if decision.reason else [],
                    "market_regime": market_context.get("market_regime", "normal"),
                    "trend_15m": market_context.get("trend_15m_aligned", False),
                    "trend_1h": market_context.get("trend_1h_aligned", False),
                    "zone_long_prob": market_context.get("zone_long_probability", 0.0),
                    "zone_short_prob": market_context.get("zone_short_probability", 0.0),
                    "zone_long_grade": market_context.get("zone_long_grade", 0),
                    "zone_short_grade": market_context.get("zone_short_grade", 0),
                    "evaluated_at": datetime.now(timezone.utc).isoformat(),
                    "execution_enabled": self.app_config.strategy.execution_enabled_for_symbol(self.symbol),
                    "daily_entries": int(daily_stats["entries"]),
                    "daily_entry_limit": self.app_config.strategy.max_daily_entries,
                    "daily_realized_pnl": round(float(daily_stats["realized_pnl"]), 2),
                    "daily_peak_profit": round(daily_peak_profit, 2),
                    "daily_profit_lock_floor": round(daily_profit_floor, 2),
                    "rejection_reason": effective_rejection_reason,
                    "timeframe_analysis": timeframe_analysis,
                    "sizing_preview": sizing_preview,
                    "portfolio_rank_score": decision.score + self.app_config.strategy.value_for_symbol(
                        self.symbol, "portfolio_priority_bonus", 0.0
                    ),
                }
        except Exception:
            if slot_reserved:
                self.runtime.release_entry(exposure_keys=exposure_keys)
            raise

        if approved and not experiment_active:
            tf_trends = {
                str(item.get("timeframe", "")).upper(): str(item.get("trend") or item.get("bias") or "")
                for item in (timeframe_analysis or [])
                if isinstance(item, dict)
            }
            h1_trend = tf_trends.get("H1", tf_trends.get("1H", ""))
            m5_trend = tf_trends.get("M5", tf_trends.get("5M", ""))
            is_counter_m5 = (direction == "LONG" and m5_trend == "Bajista") or (
                direction == "SHORT" and m5_trend == "Alcista"
            )
            if is_counter_m5:
                approved = False
                effective_rejection_reason = "m5_en_contra_sin_giro_confirmado"
                with self.snapshot_lock:
                    if isinstance(self.latest_ai_decision, dict):
                        self.latest_ai_decision.update({
                            "approved": False,
                            "signal_state": "FILTERED",
                            "rejection_reason": effective_rejection_reason,
                        })
                if slot_reserved:
                    self.runtime.release_entry(exposure_keys=exposure_keys)
                    slot_reserved = False
            is_counter_h1 = approved and ((direction == "LONG" and h1_trend == "Bajista") or (
                direction == "SHORT" and h1_trend == "Alcista"
            ))
            if is_counter_h1:
                spread_ratio_ct = float(market_context.get("spread_ratio", 1.0) or 1.0)
                if direction == "LONG":
                    has_extra_struct = any(
                        bool(market_context.get(k))
                        for k in ("choch_detected", "liquidity_sweep", "m5_bos_long", "bos_15m_bullish", "sfp_bullish", "pdl_sweep_bullish")
                    ) or (bool(market_context.get("bos_detected")) and bool(market_context.get("retest_detected")))
                else:
                    has_extra_struct = any(
                        bool(market_context.get(k))
                        for k in ("choch_detected", "liquidity_sweep", "m5_bos_short", "bos_15m_bearish", "sfp_bearish", "pdh_sweep_bearish")
                    ) or (bool(market_context.get("bos_detected")) and bool(market_context.get("retest_detected")))
                if spread_ratio_ct > 1.5 or not has_extra_struct:
                    approved = False
                    effective_rejection_reason = (
                        "contra_h1_spread_elevado" if spread_ratio_ct > 1.5 else "contra_h1_sin_confirmacion_estructural_extra"
                    )
                    with self.snapshot_lock:
                        if isinstance(self.latest_ai_decision, dict):
                            self.latest_ai_decision.update({
                                "approved": False,
                                "signal_state": "FILTERED",
                                "rejection_reason": effective_rejection_reason,
                            })
                    if slot_reserved:
                        self.runtime.release_entry(exposure_keys=exposure_keys)
                        slot_reserved = False

        if approved:
            try:
                with self.runtime.lock:
                    final_daily_rejection = daily_entry_rejection(
                        strategy, self.storage.get_paper_daily_stats(self.account.name, mode=self.app_config.trading_mode),
                    )
                    if final_daily_rejection:
                        self.executor.last_execution_error = final_daily_rejection
                        position = None
                    elif self.controller.is_paused():
                        self.executor.last_execution_error = "operación pausada antes de enviar la orden"
                        position = None
                    else:
                        position = self.executor.execute_entry(
                            direction,
                            decision,
                            entry_price,
                            leverage,
                            row,
                            market_context,
                            self.state,
                            self.controller.get_capital_fraction(),
                            entry_setup=entry_setup,
                            reviewed_plan=reviewed_entry_plan,
                            entry_metadata={
                                "primary_setup": entry_setup,
                                "candidate_setups": candidate_setups,
                                "confirmation_groups": confluence_groups,
                                "confirmations": confluence_confirmations,
                                "ml_probability": ml_probability,
                                "ml_threshold": ml_threshold,
                                "ml_approved": ml_approved,
                                "ml_veto_overridden": ml_veto_overridden,
                                "confirmation_event_key": confirmation_event_key,
                                "feature_vector": feat_list,
                                "session": rag_session,
                                "regime": rag_regime,
                            },
                        )
                if position is None:
                    rejection = self.executor.last_execution_error or "plan rechazado antes de confirmar el envío"
                    status = (
                        "EXECUTION_UNCONFIRMED"
                        if self.executor.execution_retry_after == float("inf") else "EXECUTION_REJECTED"
                    )
                    if status == "EXECUTION_UNCONFIRMED":
                        self.controller.pause()
                    audit_reason = f"{status} {direction} {entry_setup}: {rejection}"
                    approved = False
                    with self.snapshot_lock:
                        self.latest_ai_decision.update({
                            "approved": False,
                            "signal_state": status,
                            "rejection_reason": rejection,
                        })
                    self.logger.warning("%s %s", self.symbol, audit_reason)
                else:
                    audit_reason = f"EXECUTED {direction} {entry_setup}: ticket {position.entry_order_id}"
                    with self.snapshot_lock:
                        self.latest_ai_decision["signal_state"] = "EXECUTED"
                    inst_id = getattr(decision, "institutional_setup_id", None)
                    if inst_id:
                        self.setup_tracker.mark_in_trade(inst_id)
                    if signal_key:
                        self.executed_signal_keys.add(signal_key)
                    if confirmation_event_key:
                        self.consumed_confirmation_keys.add(confirmation_event_key)
            finally:
                self.runtime.release_entry(exposure_keys=exposure_keys)

        audit_key = "|".join(
            (candle_key, direction, entry_setup, str(approved), audit_reason)
        )
        intel_ctx = self._evaluate_intelligence_context(
            entry_price=float(entry_price or 0.0),
            market_context=market_context,
            approved=approved,
        )
        if not isinstance(intel_ctx, dict):
            intel_ctx = {}
        self._log_strategic_evaluation(
            candle_key=str(candle_key),
            session=str(rag_session or "NOT_EVALUATED"),
            timeframe_analysis=timeframe_analysis,
            regime=str(market_context.get("market_regime", "NOT_EVALUATED")),
            strategy_name=str(entry_setup or "NOT_EVALUATED"),
            direction=direction,
            approved=approved,
            score=float(decision.score),
            threshold=float(target_score),
            market_context=market_context,
            entry_price=float(entry_price or 0.0),
            sl_price=float(getattr(decision, "stop_loss_price", 0.0) or 0.0),
            tp_price=float(getattr(decision, "take_profit_price", 0.0) or 0.0),
            sizing_preview=sizing_preview,
            rejection_reason=str(rejection or effective_rejection_reason or "NONE"),
            execution_enabled=bool(self.app_config.strategy.execution_enabled_for_symbol(self.symbol)),
            order_status=(
                f"ORDER_SENT(ticket={getattr(position, 'entry_order_id', getattr(position, 'ticket', 'OK'))})"
                if approved and "position" in locals() and position is not None
                else (
                    str(status)
                    if "status" in locals() and status
                    else ("FILTERED" if not approved else "NO_ORDER")
                )
            ),
            crypto_intel=intel_ctx.get("crypto_intel", "N/A"),
            weekend_intel=intel_ctx.get("weekend_intel", "N/A"),
            news_intel=intel_ctx.get("news_intel", "N/A"),
        )
        if audit_key != self.last_audit_key:
            self.storage.save_audit_event(
                account_name=self.account.name,
                symbol=self.symbol,
                approved=approved,
                decision_score=decision.score,
                confidence=decision.confidence,
                leverage=leverage,
                spread_pct=spread_pct,
                slippage_pct=slippage_pct,
                close_price=float(row["close"]),
                volume_ratio=float(row["volume_ratio"]),
                atr_pct=float(row["atr_pct"]),
                rsi=float(row["rsi_14"]),
                macd=float(row["macd"]),
                historical_return=historical_context.get("avg_hourly_return", 0.0),
                historical_positive_ratio=historical_context.get("positive_hour_ratio", 0.0),
                reason=audit_reason,
            )
            self.last_audit_key = audit_key

    def _manage_open_position(
        self, position: Position, row: pd.Series,
        closed_frame: pd.DataFrame | None = None,
        market_context: dict[str, Any] | None = None,
    ) -> None:
        management_row = row.copy()
        if self.automatic_llm.enabled:
            self.automatic_llm.evaluate(
                "exit", str(position.entry_order_id),
                review_context(self.symbol, row, market_context or {}, position.side, position=position),
                float(row["close"]),
            )
        try:
            ticker = self.client.fetch_ticker(position.symbol)
            bid = float(ticker.get("bid") or row["close"])
            ask = float(ticker.get("ask") or row["close"])
            management_row["spread_price"] = max(0.0, ask - bid)
            management_row["close"] = bid if position.side == "LONG" else ask
        except Exception as exc:
            self.logger.warning("No se pudo obtener tick para gestionar %s: %s", position.symbol, exc)
            management_row["spread_price"] = 0.0

        # 0. Invalidation check for institutional positions before full SL is hit
        closed_candle = closed_frame.iloc[-1] if (closed_frame is not None and not closed_frame.empty) else None
        is_invalidated, inv_reason = self.setup_tracker.check_position_invalidation(
            position,
            float(management_row["close"]),
            candle=closed_candle,
        )
        if is_invalidated:
            self.logger.info("Cierre protector institucional en %s: %s", self.symbol, inv_reason)
            with self.runtime.lock:
                self.executor.close_position_quantity(
                    position,
                    float(management_row["close"]),
                    position.quantity,
                    f"institutional_invalidation:{inv_reason}",
                    self.state,
                )
            setup_id = getattr(position, "institutional_setup_id", None)
            if setup_id:
                self.setup_tracker.mark_invalidated(setup_id, inv_reason)
            return

        entry_reason = getattr(position, "entry_reason", "")
        if entry_reason and "grid" in str(entry_reason):
            grid_exit = self.grid_strategy.evaluate_exit(position, float(management_row["close"]))
            if grid_exit["close"]:
                with self.runtime.lock:
                    self.executor.close_position_quantity(
                        position,
                        float(management_row["close"]),
                        position.quantity,
                        grid_exit["reason"],
                        self.state,
                    )
                return

        if hasattr(self, "market_strategy") and self.market_strategy:
            should_close_mkt, mkt_reason, mkt_price = self.market_strategy.evaluate_exit(
                position,
                float(management_row["close"]),
                closed_candle if self.market_strategy.category == MarketCategory.CRYPTO else management_row,
                dict(self.market_context_cache),
            )
            if should_close_mkt:
                with self.runtime.lock:
                    self.executor.close_position_quantity(
                        position,
                        float(mkt_price or management_row["close"]),
                        position.quantity,
                        mkt_reason,
                        self.state,
                    )
                return

        previous_sl = position.stop_loss_price
        previous_tp = position.take_profit_price
        previous_trailing = position.trailing_stop_price
        previous_breakeven = position.breakeven_armed
        previous_profit_lock = position.profit_lock_armed
        evaluation = self.strategy.evaluate_position(position, management_row)
        if (
            not evaluation["should_close"]
            and self.app_config.strategy.value_for_symbol(self.symbol, "structure_exit_enabled", 0.0)
            and self.app_config.timeframe == "1m"
            and closed_frame is not None
        ):
            structure_review = evaluate_structure_exit(position, closed_frame, market_context or {})
            review_key = (position.entry_order_id, str(closed_frame.iloc[-1]["timestamp"])) if not closed_frame.empty else None
            if review_key != getattr(self, "_last_structure_review_key", None):
                self.logger.info("Gestión estructural %s %s: %s", self.symbol, position.side, structure_review["detail"])
                self._last_structure_review_key = review_key
            if structure_review["should_close"]:
                evaluation = structure_review
        if not evaluation["should_close"] and (
            position.stop_loss_price != previous_sl
            or position.take_profit_price != previous_tp
        ):
            try:
                updated = self.client.modify_position_stops(
                    position.entry_order_id,
                    position.symbol,
                    position.stop_loss_price,
                    position.take_profit_price,
                )
                if updated is False:
                    raise RuntimeError("MT5 aplazó la actualización de SL/TP")
                if position.breakeven_armed and not previous_breakeven and getattr(self, "notifier", None) is not None:
                    try:
                        self.notifier.send_lines(
                            f"🛡️ Break-Even activado | {self.symbol} ({position.side})",
                            f"SL={position.stop_loss_price:.5f} | Ticket={position.entry_order_id}",
                        )
                    except Exception as notify_exc:
                        self.logger.warning("Error notificando Break-Even para %s: %s", self.symbol, notify_exc)
            except Exception as exc:
                position.stop_loss_price = previous_sl
                position.take_profit_price = previous_tp
                position.trailing_stop_price = previous_trailing
                position.breakeven_armed = previous_breakeven
                position.profit_lock_armed = previous_profit_lock
                self.logger.warning("Aviso SL/TP en MT5 para %s: %s", self.symbol, exc)
        partial_breakeven_price = evaluation.get("partial_breakeven_price")
        if partial_breakeven_price is None:
            self.storage.upsert_position(position)
        if evaluation["should_close"]:
            close_options = (
                {"partial_breakeven_price": float(partial_breakeven_price)}
                if partial_breakeven_price is not None else {}
            )
            with self.runtime.lock:
                self.executor.close_position_quantity(
                    position, float(management_row["close"]), float(evaluation["quantity"]),
                    str(evaluation["reason"]), self.state, **close_options,
                )
            if getattr(self, "notifier", None) is not None:
                close_kind = "Cierre total" if position.quantity <= 1e-12 else "Cierre parcial"
                try:
                    self.notifier.send_lines(
                        f"📌 {close_kind} | {self.symbol} ({position.side})",
                        f"Qty={float(evaluation['quantity']):.2f} | Motivo={evaluation['reason']} | Ticket={position.entry_order_id}",
                    )
                except Exception as notify_exc:
                    self.logger.warning("Error notificando cierre para %s: %s", self.symbol, notify_exc)
            setup_id = getattr(position, "institutional_setup_id", None)
            if setup_id and position.quantity <= 1e-12:
                self.setup_tracker.mark_closed(setup_id, outcome=str(evaluation["reason"]))

    def _update_snapshot(self, row: pd.Series, position: Position | None, estimated_equity: float, note: str, market_context: dict[str, Any] | None = None) -> None:
        with self.snapshot_lock:
            self.latest_snapshot = build_market_snapshot_dict(
                symbol=self.symbol,
                row=row,
                position=position,
                estimated_equity=estimated_equity,
                note=note,
                market_context=market_context,
            )
            open_pos = self._open_positions(self.symbol)
            self.latest_snapshot["open_positions_count"] = len(open_pos)
            self.latest_snapshot["institutional_setups"] = self.setup_tracker.get_active_setups_snapshot()
            self.latest_snapshot["institutional_levels"] = self.setup_tracker.get_active_levels()
            self.latest_snapshot["institutional_summary"] = self.setup_tracker.get_summary()

    def _save_snapshot(self, row: pd.Series, position: Position | None, estimated_equity: float, note: str) -> None:
        self.storage.save_account_snapshot(
            account_name=self.account.name,
            mode=self.app_config.trading_mode,
            symbol=self.symbol,
            close_price=float(row["close"]),
            paper_balance_usdt=self.state.paper_balance_usdt,
            paper_xrp_balance=self.state.paper_xrp_balance,
            estimated_equity=estimated_equity,
            open_position=position is not None,
            note=note,
        )

    def _evaluate_intelligence_context(
        self,
        *,
        entry_price: float,
        market_context: dict,
        approved: bool,
    ) -> dict[str, str]:
        """Evaluates Crypto, Weekend, and RealTimeNews intelligence as informative context only."""
        now_utc = datetime.now(timezone.utc)
        is_crypto = WeekendIntelligenceMode.is_24_7_crypto(self.symbol)
        is_closed = WeekendIntelligenceMode.is_market_closed(now_utc=now_utc, symbol=self.symbol)
        weekend_intel = f"crypto_24_7={is_crypto},market_closed={is_closed},influenced=False"

        news_impact = "NONE"
        news_sentiment = 0.0
        news_events_count = 0
        try:
            raw_items = market_context.get("news_items") or []
            classified = self.real_time_news_engine.ingest_news_items(
                raw_items,
                technical_confirmed=bool(approved),
            )
            news_events_count = len(classified)
            if classified:
                news_impact = str(classified[0].impact_level)
                news_sentiment = float(classified[0].sentiment_score)
        except Exception as exc:
            self.logger.debug("RealTimeNewsEngine advisory skipped for %s: %s", self.symbol, exc)
        news_intel = f"impact={news_impact},events={news_events_count},influenced=False"

        crypto_intel = "N/A"
        if is_crypto:
            try:
                bid = float(market_context.get("bid") or entry_price or 0.0)
                ask = float(market_context.get("ask") or entry_price or 0.0)
                spread_usd = max(0.0, ask - bid) if (ask > 0 and bid > 0) else 0.0
                cfd_snap = ExnessCFDSnapshot(
                    symbol=self.symbol,
                    bid=bid,
                    ask=ask,
                    spread_usd=spread_usd,
                    volume_min=0.01,
                    contract_size=1.0,
                )
                report = self.crypto_intelligence.analyze(
                    cfd=cfd_snap,
                    frames=self.timeframe_dataframes,
                    external=None,
                    as_of_utc=now_utc.isoformat(),
                    news_impact_level=news_impact,
                    news_sentiment=news_sentiment,
                )
                crypto_intel = (
                    f"bias={report.structure_bias},move={report.move_pct:.2f}%,"
                    f"cand={report.candidate_strategy},influenced=False"
                )
            except Exception as exc:
                self.logger.debug("CryptoIntelligenceEngine advisory skipped for %s: %s", self.symbol, exc)
                crypto_intel = "ERROR,influenced=False"

        return {
            "crypto_intel": crypto_intel,
            "weekend_intel": weekend_intel,
            "news_intel": news_intel,
        }

    def _log_strategic_evaluation(
        self,
        *,
        candle_key: str,
        session: str,
        timeframe_analysis: list[dict],
        regime: str,
        strategy_name: str,
        direction: str,
        approved: bool,
        score: float,
        threshold: float,
        market_context: dict,
        entry_price: float,
        sl_price: float,
        tp_price: float,
        sizing_preview: dict | None,
        rejection_reason: str,
        execution_enabled: bool,
        order_status: str,
        crypto_intel: str = "N/A",
        weekend_intel: str = "N/A",
        news_intel: str = "N/A",
    ) -> None:
        signal_label = direction if (approved or score > 0) else "HOLD"
        dedup_key = (
            candle_key,
            signal_label,
            regime,
            strategy_name,
            rejection_reason,
            order_status,
        )
        if getattr(self, "_last_strategic_log_key", None) == dedup_key:
            return
        self._last_strategic_log_key = dedup_key

        tf_map: dict[str, str] = {}
        for item in timeframe_analysis:
            tf = str(item.get("timeframe", "")).upper()
            if tf:
                tf_map[tf] = str(item.get("trend") or item.get("bias") or "NOT_EVALUATED")

        bos = market_context.get("bos_detected", market_context.get("bos", "NOT_EVALUATED"))
        ob = market_context.get("order_block", market_context.get("ob_detected", "NOT_EVALUATED"))
        fvg = market_context.get("fvg_detected", market_context.get("fvg", "NOT_EVALUATED"))
        retest = market_context.get("retest_detected", market_context.get("retest", "NOT_EVALUATED"))
        momentum = market_context.get("momentum", market_context.get("rsi", "NOT_EVALUATED"))
        trend_strength = market_context.get("trend_strength", market_context.get("adx", "NOT_EVALUATED"))

        sl_dist = abs(entry_price - sl_price) if (entry_price > 0 and sl_price > 0) else 0.0
        tp_dist = abs(tp_price - entry_price) if (entry_price > 0 and tp_price > 0) else 0.0
        rr_str = f"{(tp_dist / sl_dist):.2f}" if sl_dist > 0 and tp_dist > 0 else "NOT_EVALUATED"

        sp = sizing_preview if isinstance(sizing_preview, dict) else {}
        base_lot = sp.get("base_lot", sp.get("min_lot", "NOT_EVALUATED"))
        req_mult = sp.get("requested_multiplier", sp.get("multiplier", "NOT_EVALUATED"))
        auth_mult = sp.get("authorized_multiplier", sp.get("multiplier", "NOT_EVALUATED"))
        final_lot = sp.get("lot_size", sp.get("volume", "NOT_EVALUATED"))
        risk_usd = sp.get("risk_usd", sp.get("estimated_loss_usd", "NOT_EVALUATED"))
        risk_pct = sp.get("risk_pct", "NOT_EVALUATED")

        self.logger.info(
            "STRATEGIC_EVAL | ts=%s | symbol=%s | session=%s | H4=%s | H1=%s | M15=%s | M5=%s | "
            "regime=%s | strategy=%s | signal=%s | score=%.1f/%.1f | BOS=%s | OB=%s | FVG=%s | retest=%s | "
            "momentum=%s | trend_str=%s | SL=%.5f | TP=%.5f | RR=%s | base_lot=%s | req_mult=%s | "
            "auth_mult=%s | final_lot=%s | risk_usd=%s | risk_pct=%s | reason=%s | demo_exec=%s | order=%s | "
            "crypto_intel=%s | weekend_intel=%s | news_intel=%s",
            datetime.now(timezone.utc).isoformat(),
            self.symbol,
            session,
            tf_map.get("H4", tf_map.get("4H", "NOT_EVALUATED")),
            tf_map.get("H1", tf_map.get("1H", "NOT_EVALUATED")),
            tf_map.get("M15", tf_map.get("15M", "NOT_EVALUATED")),
            tf_map.get("M5", tf_map.get("5M", "NOT_EVALUATED")),
            regime,
            strategy_name,
            signal_label,
            score,
            threshold,
            bos,
            ob,
            fvg,
            retest,
            momentum,
            trend_strength,
            sl_price,
            tp_price,
            rr_str,
            base_lot,
            req_mult,
            auth_mult,
            final_lot,
            risk_usd,
            risk_pct,
            rejection_reason,
            "ENABLED" if execution_enabled else "ANALYSIS_ONLY",
            order_status,
            crypto_intel,
            weekend_intel,
            news_intel,
        )

    def build_status_lines(self) -> list[str]:
        with self.snapshot_lock:
            snapshot = dict(self.latest_snapshot)
        open_positions = self._open_positions(self.symbol)
        position = open_positions[0] if open_positions else None
        contract_size = self.client.get_contract_size(self.symbol)
        lines = get_trader_status_lines(
            app_config=self.app_config,
            account_name=self.account.name,
            symbol=self.symbol,
            snapshot=snapshot,
            position=position,
            contract_size=contract_size,
            state=self.state,
            controller=self.controller,
            trade_amount_usdt=self.account.trade_amount_usdt,
        )
        if len(open_positions) > 1:
            lines.append(f"  Posiciones abiertas adicionales ({len(open_positions)} en total para {self.symbol}):")
            for idx, p in enumerate(open_positions[1:], start=2):
                p_metrics = calculate_position_metrics(float(snapshot.get("price", 0.0)), p, contract_size)
                unrealized = p_metrics[3]
                lines.append(
                    f"    #{idx} [{p.side}] {p.quantity} lots @ {p.entry_price:.5f} | "
                    f"SL: {p.stop_loss_price:.5f} | TP: {p.take_profit_price:.5f} | "
                    f"PnL: {unrealized:+.2f} USD | Ticket: {p.entry_order_id}"
                )
        summary = self.setup_tracker.get_summary()
        if summary.get("active_count", 0) > 0:
            counts = summary.get("counts", {})
            lines.append(
                f"Setups Institucionales: {summary['active_count']} activos "
                f"({counts.get(STATE_TRIGGER_CONFIRMED, 0)} confirmados, "
                f"{counts.get(STATE_WAITING_RETEST, 0)} esperando retesteo)"
            )
        return lines

    def build_pnl_lines(self) -> list[str]:
        return get_trader_pnl_lines(self.storage, self.account.name, self.app_config)
