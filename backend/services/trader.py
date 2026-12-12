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
from backend.execution.exchange_client import ExchangeClient
from backend.execution.execution import OrderExecutor
from backend.signals.indicators import add_indicators, build_dataframe
from backend.services.notifier import TelegramNotifier
from backend.services.news_service import NewsService
from backend.services.macro_calendar import MacroCalendarService
from backend.v3.crypto_intelligence import CryptoIntelligenceEngine
from backend.v3.news_intelligence import RealTimeNewsEngine
from backend.v3.weekend_intelligence import WeekendIntelligenceMode
from backend.services.whale_flow import BinanceSpotFlowMonitor, broker_activity_proxy
from backend.services.trader_reporting import (
    build_market_snapshot_dict,
    get_trader_pnl_lines,
    get_trader_status_lines,
)
from backend.risk.risk import (
    AccountRuntime,
    calculate_position_metrics,
    circuit_breaker_reached,
    roll_daily_context,
)
from backend.storage.models import Position
from backend.intelligence.ml_filter import EntryQualityModel
from backend.intelligence.rag_memory import RAGMemoryEngine
from backend.intelligence.automatic_llm import AutomaticLLM
from backend.intelligence.loss_learning import LossPatternGuard
from backend.risk.setup_circuit_breaker import SetupCircuitBreaker
from backend.storage.storage import Storage
from backend.controllers.bot_controller import BotController
from backend.risk.signal_coordinator import PortfolioSignalCoordinator
from backend.risk.strategy import MomentumStrategy
from backend.risk.grid_strategy import AdaptiveGridStrategy
from backend.signals.zones import build_session_context, build_zone_context
from backend.markets import MarketStrategyRegistry
from backend.signals.institutional_tracker import (
    InstitutionalSetupTracker,
    STATE_TRIGGER_CONFIRMED,
    STATE_WAITING_RETEST,
)
from backend.application.worker_supervisor import TradingWorkerSupervisor
from backend.services.trader_context import MarketContextMixin
from backend.services.trader_helpers import (
    build_confirmation_event_key,
    rag_consensus as _rag_consensus,
    split_live_and_closed_frame,
)
from backend.services.trader_evaluation import SignalExecutionMixin
from backend.services.trader_positions import PositionManagementMixin
from backend.services.trader_state import StateRestoreMixin


class _RecentKeys:
    """FIFO deduplication window per trader, including restored confirmations."""

    def __init__(self, limit: int = 4096) -> None:
        self._keys: dict[str, None] = {}
        self._limit = limit

    def add(self, key: str) -> None:
        self._keys[key] = None
        if len(self._keys) > self._limit:
            del self._keys[next(iter(self._keys))]

    def clear(self) -> None:
        self._keys.clear()

    def __contains__(self, key: str) -> bool:
        return key in self._keys

    def __len__(self) -> int:
        return len(self._keys)


class AccountTrader(SignalExecutionMixin, MarketContextMixin, PositionManagementMixin, StateRestoreMixin, threading.Thread):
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
        from backend.risk.session_stats import get_session_tracker

        self.session_stats = get_session_tracker()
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
            market_strategy=self.market_strategy,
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
        self._tf_context_cache: dict[str, tuple[datetime, dict[str, Any], Any, pd.DataFrame | None, Any]] = {}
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
        self.executed_signal_keys = _RecentKeys()
        self.consumed_confirmation_keys = _RecentKeys()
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

        _tail = frame.tail(80)
        _ema20 = _tail["ema_20"] if "ema_20" in _tail.columns else _tail["close"]
        _ema50 = _tail["ema_50"] if "ema_50" in _tail.columns else _tail["close"]
        _rsi = _tail["rsi_14"] if "rsi_14" in _tail.columns else pd.Series(50.0, index=_tail.index)
        recent_bars = [
            {
                "time": int(ts.timestamp()),
                "open": float(o),
                "high": float(h),
                "low": float(l),
                "close": float(c),
                "volume": float(v),
                "ema20": float(e20) if pd.notna(e20) else float(c),
                "ema50": float(e50) if pd.notna(e50) else float(c),
                "rsi": float(r) if pd.notna(r) else 50.0,
            }
            for ts, o, h, l, c, v, e20, e50, r in zip(
                _tail["timestamp"], _tail["open"], _tail["high"], _tail["low"],
                _tail["close"], _tail["volume"], _ema20, _ema50, _rsi,
            )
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

        synced = self._sync_wallet_balances(close_price, force=bool(open_positions))
        with self.runtime.lock:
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
                self.executor.close_position_quantity(
                    p, close_price, p.quantity, "circuit_breaker", self.state,
                    account_lock=self.runtime.lock,
                )
            open_positions = self._open_positions(self.symbol)
            position = open_positions[0] if open_positions else None
            self._update_snapshot(live_row, None, estimated_equity, "circuit_breaker", market_context)
            return

        with self.runtime.lock:
            self._check_circuit_breaker(estimated_equity)
        if self.state.circuit_breaker_triggered:
            for p in open_positions:
                self.executor.close_position_quantity(
                    p,
                    close_price,
                    p.quantity,
                    "circuit_breaker",
                    self.state,
                    account_lock=self.runtime.lock,
                )
            open_positions = self._open_positions(self.symbol)
            position = open_positions[0] if open_positions else None
            self._update_snapshot(live_row, None, estimated_equity, "circuit_breaker", market_context)
            self._save_snapshot(live_row, None, estimated_equity, "circuit_breaker")
            return

        force_close_generation = self.controller.get_force_close_generation()
        if force_close_generation > self.last_force_close_generation:
            self.last_force_close_generation = force_close_generation
            for p in open_positions:
                self.executor.close_position_quantity(
                    p, close_price, p.quantity, "manual_force_close", self.state,
                    account_lock=self.runtime.lock,
                )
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
        floating_total = sum(
            float(v) for v in getattr(self.runtime, "symbol_unrealized_pnl", {}).values()
        )
        equity_est = float(getattr(self.state, "wallet_total_usdt", 0.0) or 0.0) + floating_total
        floating_block = False
        dd_limit_pct = float(getattr(self.app_config.strategy, "max_floating_drawdown_pct", 0.0) or 0.0)
        if (
            dd_limit_pct > 0
            and equity_est > 0
            and floating_total < 0
            and abs(floating_total) >= equity_est * dd_limit_pct
        ):
            floating_block = True
            self.logger.warning(
                "🛑 Freno por flotante: PnL flotante %.2f USD >= %.0f%% del equity estimado %.2f USD; se pausan nuevas entradas",
                floating_total,
                dd_limit_pct * 100.0,
                equity_est,
            )
        if global_open_count < max_portfolio and allow_symbol_entry and not floating_block:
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
            self.logger.exception("Error en v3.live_bridge para %s", self.symbol)

        mb_cfg = getattr(self.app_config, "manual_bias_strict_shadow", None)
        if mb_cfg is not None and mb_cfg.enabled:
            try:
                from backend.services.manual_bias_strict_shadow import get_shared_manual_bias_shadow

                get_shared_manual_bias_shadow(mb_cfg).evaluate_bar(
                    symbol=self.symbol,
                    closed_frame=closed_frame,
                    signal_row=signal_row,
                    market_context=market_context,
                    macro_calendar=self.macro_calendar,
                    news_service=self.news_service,
                    account_id=self.account.name,
                )
            except Exception:
                self.logger.exception("Error en manual_bias_strict_shadow para %s", self.symbol)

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
            equity = max(0.0, float(balance_payload.get("equity", total_usdt)))
            active = [dict(p) for p in positions_payload if p.get("symbol") == self.symbol]
            with self.runtime.lock:
                # A slower symbol must not overwrite a newer account snapshot.
                if now >= getattr(self.runtime, "_wallet_requested_at", now):
                    self.state.paper_balance_usdt = max(0.0, free_usdt)
                    self.state.wallet_total_usdt = max(0.0, total_usdt)
                    self.runtime._wallet_requested_at = now
                self.latest_broker_equity = equity
                self.latest_exchange_position = dict(active[0]) if active else None
                self.latest_exchange_positions = active
        except Exception as exc:
            raise RuntimeError(f"Error sincronizando balance y posiciones de {self.symbol}") from exc
        self.balance_synced_at = now
        return True

    def _check_circuit_breaker(self, estimated_equity: float) -> None:
        if circuit_breaker_reached(
            self.state.daily_start_equity,
            estimated_equity,
            self.app_config.strategy.circuit_breaker_daily_loss_pct,
            self.app_config.strategy.circuit_breaker_daily_loss_usd,
        ):
            self.state.circuit_breaker_triggered = True
            self.storage.set_circuit_breaker_state(self.account.name, True, self._trading_day().isoformat())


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
