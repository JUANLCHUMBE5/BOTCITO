"""Thread-safe non-blocking bridge connecting live Demo workers to UnifiedV3System."""
from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo

import pandas as pd

from backend.risk.adaptive_capital import CapitalState, SymbolSpec
from backend.risk.risk import calculate_position_metrics, calculate_potential_loss
from backend.storage.models import Position
from backend.v3.contracts import MarketSnapshot, PortfolioState, PositionState, TradingSignal
from backend.v3.signal_generator import generate_independent_v3_signals
from backend.v3.unified_system import UnifiedCycleResult, UnifiedV3System

logger = logging.getLogger("botxrp.v3.live_bridge")

_LIMA_TZ = ZoneInfo("America/Lima")


def default_v3_demo_flag_config() -> dict[str, Any]:
    """Return the authorized Demo Feature Flags config (Champion ACTIVE, V3 Shadow/Log-Only, Real DISABLED)."""
    return {
        "trading_mode": "demo",
        "real_trading_authorized": False,
        "auto_promotion_enabled": False,
        "components": {
            "champion_zbr": "ACTIVE",
            "market_intelligence": "ACTIVE",
            "monitoring_dashboard": "ACTIVE",
            "adaptive_router": "SHADOW",
            "trend_following": "SHADOW",
            "momentum_breakout": "SHADOW",
            "trend_reversal": "SHADOW",
            "scalping": "SHADOW",
            "smc_ict": "SHADOW",
            "adaptive_capital_manager": "SHADOW",
            "portfolio_profit_p7": "LOG_ONLY",
            "rag_experience": "LOG_ONLY",
            "knowledge_base": "PASSIVE",
            "ml_filter": "LOG_ONLY",
            "continuous_learning": "OFFLINE",
            "capital_scaling": "SIMULATION",
            "real_trading": "DISABLED",
        },
    }


def _to_utc_z(ts_val: Any) -> str:
    if ts_val is None:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(ts_val, datetime):
        dt = ts_val if ts_val.tzinfo else ts_val.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    raw = str(ts_val).strip()
    if not raw:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class V3LiveBridge:
    """Connects live Trader workers to UnifiedV3System asynchronously without ever sending orders or modifying positions."""

    def __init__(
        self,
        *,
        telemetry_path: str | Path = "data/v3_live_telemetry.json",
        p7_log_path: str | Path = "data/v3_p7_observer.jsonl",
        p7_state_path: str | Path = "data/v3_p7_state.json",
        persist_min_interval_seconds: float = 15.0,
    ) -> None:
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="v3-shadow")
        self.telemetry_path = Path(telemetry_path)
        self._persist_min_interval_seconds = max(0.0, float(persist_min_interval_seconds))
        self._last_persist_monotonic: float = 0.0
        self.system = UnifiedV3System.from_config(
            default_v3_demo_flag_config(),
            p7_log_path=str(p7_log_path),
            p7_state_path=str(p7_state_path),
        )
        self._cycles_total: int = 0
        self._cycles_by_symbol: dict[str, int] = {}
        self._signals_detected_by_engine: dict[str, int] = {}
        self._rejections_by_reason: dict[str, int] = {}
        self._p7_decisions_count: int = 0
        self._p7_last_decision: dict[str, Any] = {}
        self._rag_queries_count: int = 0
        self._ml_evaluations_count: int = 0
        self._errors_count: int = 0
        self._last_errors: list[dict[str, str]] = []
        self._total_latency_ms: float = 0.0
        self._last_cycle_utc: str = ""
        self._last_symbol: str = ""
        self._last_shadow_lab: dict[str, Any] = {}
        self._last_champion_status: dict[str, Any] = {}
        self._last_correlation_summary: dict[str, Any] = {}
        self._last_excursion_summary: dict[str, Any] = {}
        self._last_drawdown_pct: float = 0.0
        self._peak_equity_usd: float = 0.0
        self._persist_telemetry(force=True)

    def enqueue_bar_cycle(
        self,
        *,
        symbol: str,
        closed_frame: pd.DataFrame,
        signal_row: pd.Series,
        market_context: Mapping[str, Any],
        balance_usd: float,
        equity_usd: float,
        open_positions: Sequence[Any],
        symbol_spec_raw: Mapping[str, Any] | None = None,
        extra_signals: Sequence[TradingSignal] = (),
        rag_would_veto: bool = False,
        ml_prob: float | None = None,
        timeframe: str = "M5",
        symbol_prices: Mapping[str, float] | None = None,
        symbol_specs_by_symbol: Mapping[str, Mapping[str, Any]] | None = None,
        jpy_usd_rate: float = 0.0,
    ) -> Future[UnifiedCycleResult | None] | None:
        """Submit a V3.0 cycle asynchronously so Trader._step() never blocks on V3 execution."""
        try:
            frame_copy = closed_frame.copy()
            row_copy = signal_row.copy()
            ctx_copy = dict(market_context)
            pos_copy = list(open_positions)
            spec_copy = dict(symbol_spec_raw or {})
            extra_copy = tuple(extra_signals)
            prices_copy = dict(symbol_prices or {})
            specs_map_copy = {k: dict(v) for k, v in (symbol_specs_by_symbol or {}).items()}
            return self._executor.submit(
                self.on_bar_cycle,
                symbol=symbol,
                closed_frame=frame_copy,
                signal_row=row_copy,
                market_context=ctx_copy,
                balance_usd=balance_usd,
                equity_usd=equity_usd,
                open_positions=pos_copy,
                symbol_spec_raw=spec_copy,
                extra_signals=extra_copy,
                rag_would_veto=rag_would_veto,
                ml_prob=ml_prob,
                timeframe=timeframe,
                symbol_prices=prices_copy,
                symbol_specs_by_symbol=specs_map_copy,
                jpy_usd_rate=jpy_usd_rate,
            )
        except Exception as exc:
            logger.warning("V3.0 LiveBridge enqueue error (%s): %s", symbol, exc)
            return None

    def on_bar_cycle(
        self,
        *,
        symbol: str,
        closed_frame: pd.DataFrame,
        signal_row: pd.Series,
        market_context: Mapping[str, Any],
        balance_usd: float,
        equity_usd: float,
        open_positions: Sequence[Any],
        symbol_spec_raw: Mapping[str, Any] | None = None,
        extra_signals: Sequence[TradingSignal] = (),
        rag_would_veto: bool = False,
        ml_prob: float | None = None,
        timeframe: str = "M5",
        symbol_prices: Mapping[str, float] | None = None,
        symbol_specs_by_symbol: Mapping[str, Mapping[str, Any]] | None = None,
        jpy_usd_rate: float = 0.0,
    ) -> UnifiedCycleResult | None:
        """Run one non-blocking V3.0 cycle on a live closed bar and persist read-only telemetry."""
        t0 = time.perf_counter()
        try:
            bar_ts_utc = _to_utc_z(signal_row.get("timestamp"))
            now_lima = datetime.now(_LIMA_TZ)
            close_price = float(signal_row.get("close", 0.0) or 0.0)
            h1_ema20 = float(market_context.get("h1_ema20", close_price) or close_price)
            h1_ema50 = float(market_context.get("h1_ema50", h1_ema20) or h1_ema20)
            h1_adx = float(market_context.get("h1_adx", 22.0) or 22.0)
            h1_atr = float(market_context.get("h1_atr", max(close_price * 0.002, 0.001)) or 0.001)
            atr7 = float(market_context.get("atr7", h1_atr) or h1_atr)
            atr50 = float(market_context.get("atr50", h1_atr) or h1_atr)
            raw_spread = market_context.get("micro_spread_pct")
            if raw_spread is None:
                raw_spread = market_context.get("spread_pct")
            spread_pct = float(raw_spread if raw_spread is not None else 0.0004)
            spread_median = float(market_context.get("spread_median_pct", 0.0004) or 0.0004)
            regime_raw = str(market_context.get("regime", "") or "")

            snapshot = MarketSnapshot(
                symbol=symbol,
                hour_lima=now_lima.hour,
                h1_adx=h1_adx,
                h1_ema20=h1_ema20,
                h1_ema50=h1_ema50,
                h1_close=close_price,
                h1_atr=h1_atr,
                atr7=atr7,
                atr50=atr50,
                spread_pct=spread_pct,
                spread_median_pct=spread_median,
                bar_timestamp_utc=bar_ts_utc,
                extra={"regime_hint": regime_raw, "timeframe": timeframe},
            )

            spec_dict = dict(symbol_spec_raw or {})
            spec = SymbolSpec(
                symbol=symbol,
                contract_size=float(spec_dict.get("contract_size", 100.0) or 100.0),
                tick_value=float(spec_dict.get("tick_value", 1.0) or 1.0),
                tick_size=float(spec_dict.get("tick_size", 0.01) or 0.01),
                volume_min=float(spec_dict.get("volume_min", 0.01) or 0.01),
                volume_step=float(spec_dict.get("volume_step", 0.01) or 0.01),
                volume_max=float(spec_dict.get("volume_max", 0.04) or 0.04),
            )

            pos_states: list[PositionState] = []
            floating_usd = 0.0
            total_peak_usd = 0.0
            prices_map = dict(symbol_prices or {})
            specs_map = {k: dict(v) for k, v in (symbol_specs_by_symbol or {}).items()}
            for idx, p in enumerate(open_positions):
                p_get = p.get if isinstance(p, Mapping) else (lambda k, d=None, _p=p: getattr(_p, k, d))
                p_sym = str(p_get("symbol", symbol) or symbol)
                p_side = str(p_get("side", "LONG") or "LONG").upper()
                p_qty = float(p_get("quantity", 0.01) or 0.01)
                p_init_qty = float(p_get("initial_quantity", p_qty) or p_qty)
                p_entry = float(p_get("entry_price", close_price) or close_price)
                p_sl = float(p_get("stop_loss_price", 0.0) or 0.0)
                p_init_sl = float(p_get("initial_stop_loss_price", p_sl) or p_sl)
                p_curr = float(p_get("current_price", 0.0) or 0.0)
                if p_curr <= 0.0:
                    p_curr = float(prices_map.get(p_sym, 0.0) or 0.0)
                if p_curr <= 0.0:
                    p_curr = close_price if p_sym == symbol else p_entry

                p_spec = specs_map.get(p_sym) or (spec_dict if p_sym == symbol else {})
                p_tv = float(p_spec.get("tick_value", 0.0) or 0.0)
                p_ts = float(p_spec.get("tick_size", 0.0) or 0.0)
                p_cs = float(p_spec.get("contract_size", 0.0) or 0.0)

                raw_pnl = p_get("unrealized_pnl_usd", None)
                if raw_pnl is not None:
                    pnl = float(raw_pnl)
                elif isinstance(p, Position):
                    pnl = round(
                        float(
                            calculate_position_metrics(
                                p_curr,
                                p,
                                p_cs or 1.0,
                                tick_value=p_tv,
                                tick_size=p_ts,
                                jpy_usd_rate=jpy_usd_rate,
                            )[3]
                        ),
                        4,
                    )
                elif p_tv > 0 and p_ts > 0:
                    sign = 1.0 if p_side == "LONG" else -1.0
                    pnl = round(sign * ((p_curr - p_entry) / p_ts) * p_tv * p_qty, 4)
                else:
                    diff = (p_curr - p_entry) if p_side == "LONG" else (p_entry - p_curr)
                    raw_val = diff * p_qty * (p_cs or 1.0)
                    if "JPY" in p_sym.upper() and (jpy_usd_rate > 0 or p_curr > 0):
                        raw_val = raw_val / (jpy_usd_rate if jpy_usd_rate > 0 else p_curr)
                    pnl = round(raw_val, 4)

                raw_risk = p_get("initial_risk_usd", None)
                if raw_risk is not None and float(raw_risk) > 0:
                    init_risk = float(raw_risk)
                elif p_init_sl > 0 and p_entry > 0:
                    try:
                        init_risk = round(
                            float(
                                calculate_potential_loss(
                                    p_entry,
                                    p_init_sl,
                                    p_cs or 1.0,
                                    p_init_qty,
                                    symbol=p_sym,
                                    tick_value=p_tv,
                                    tick_size=p_ts,
                                    jpy_usd_rate=jpy_usd_rate,
                                )
                            ),
                            4,
                        )
                    except Exception as exc:
                        init_risk = 0.0
                        self._errors_count += 1
                        self._last_errors.append({"component": "risk_valuation", "error": f"{p_sym}: {exc}"[:180]})
                else:
                    init_risk = 0.0

                pos_id = str(
                    p_get("ticket", None)
                    or p_get("entry_order_id", None)
                    or p_get("position_id", None)
                    or p_get("id", None)
                    or f"{p_sym}-{p_side}-{idx}"
                )
                floating_usd += pnl
                peak_pnl = float(p_get("favorable_peak_pnl_usd", max(pnl, 0.0)) or 0.0)
                total_peak_usd += peak_pnl
                pos_states.append(
                    PositionState(
                        position_id=pos_id,
                        symbol=p_sym,
                        side=p_side,
                        quantity=p_qty,
                        entry_price=p_entry,
                        current_price=p_curr,
                        stop_loss_price=p_sl,
                        unrealized_pnl_usd=pnl,
                        breakeven_armed=bool(p_get("breakeven_armed", False)),
                        favorable_peak_pnl_usd=peak_pnl,
                        initial_risk_usd=init_risk,
                    )
                )

            portfolio = PortfolioState(
                equity_usd=float(equity_usd or balance_usd or 100.0),
                realized_session_pnl_usd=float(market_context.get("realized_session_pnl_usd", 0.0) or 0.0),
                unrealized_floating_pnl_usd=floating_usd,
                open_positions=tuple(pos_states),
            )

            tf_key = str(timeframe or "M5").upper()
            frame_v3 = closed_frame.copy()
            if "volume" not in frame_v3.columns:
                if "tick_volume" in frame_v3.columns:
                    frame_v3["volume"] = frame_v3["tick_volume"]
                else:
                    frame_v3["volume"] = 0.0
            frames = {tf_key: frame_v3}
            independent_signals = generate_independent_v3_signals(snapshot, frames, bar_ts_utc)
            all_signals = list(independent_signals) + list(extra_signals)

            with self._lock:
                res = self.system.run_cycle(
                    snapshot,
                    all_signals,
                    portfolio,
                    entry_price=close_price,
                    spec=spec,
                    capital_state=CapitalState(equity=portfolio.equity_usd),
                    frames=frames,
                    rag_would_veto=rag_would_veto,
                    ml_prob=ml_prob,
                )
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                self._cycles_total += 1
                self._cycles_by_symbol[symbol] = self._cycles_by_symbol.get(symbol, 0) + 1
                self._total_latency_ms += elapsed_ms
                self._last_cycle_utc = bar_ts_utc
                self._last_symbol = symbol
                self._peak_equity_usd = max(self._peak_equity_usd, portfolio.equity_usd)
                if self._peak_equity_usd > 0:
                    self._last_drawdown_pct = max(
                        0.0,
                        round((self._peak_equity_usd - portfolio.equity_usd) / self._peak_equity_usd * 100.0, 4),
                    )
                for sig in all_signals:
                    eng_name = sig.engine.value if hasattr(sig.engine, "value") else str(sig.engine)
                    self._signals_detected_by_engine[eng_name] = (
                        self._signals_detected_by_engine.get(eng_name, 0) + 1
                    )
                if res.router_decision and not res.router_decision.approved and res.router_decision.rejection_reason:
                    reason = res.router_decision.rejection_reason
                    self._rejections_by_reason[reason] = self._rejections_by_reason.get(reason, 0) + 1
                if res.profit_protection is not None:
                    pp = res.profit_protection
                    self._p7_decisions_count += 1
                    actions_list = [
                        a.action_type.value if hasattr(a.action_type, "value") else str(a.action_type)
                        for a in pp.actions
                    ]
                    self._p7_last_decision = {
                        "actions": actions_list or ["HOLD"],
                        "net_session_profit_usd": pp.net_session_profit_usd,
                        "trailing_floor_usd": pp.trailing_floor_usd,
                        "drawdown_from_peak_pct": pp.drawdown_from_peak_pct,
                        "unprotected_floating_usd": pp.unprotected_floating_usd,
                        "block_new_entries": pp.block_new_entries,
                        "apply_modifications": pp.apply_modifications,
                    }
                for evt in res.learning_events:
                    if evt.source_component == "rag_experience":
                        self._rag_queries_count += 1
                        if ml_prob is not None:
                            self._ml_evaluations_count += 1
                if res.system_errors:
                    self._errors_count += len(res.system_errors)
                    for err in res.system_errors[-5:]:
                        self._last_errors.append({"component": err.component, "error": err.message[:180]})
                    self._last_errors = self._last_errors[-20:]
                self._last_champion_status = {
                    "symbol": symbol,
                    "approved": res.champion_decision.approved,
                    "rejection_reason": res.champion_decision.rejection_reason,
                    "regime": res.champion_decision.regime.value
                    if hasattr(res.champion_decision.regime, "value")
                    else str(res.champion_decision.regime),
                }
                self._last_excursion_summary = {
                    "total_favorable_peak_usd": round(total_peak_usd, 4),
                    "open_positions": len(pos_states),
                }
                self._last_correlation_summary = {
                    "open_symbols": sorted({p.symbol for p in pos_states}),
                    "cluster_count": len(pos_states),
                }
                if res.shadow_lab_snapshot is not None:
                    self._last_shadow_lab = self.system.shadow_lab.summary()
                self._persist_telemetry(force=bool(res.system_errors))

                log_fn = logger.info if (self._cycles_total == 1 or self._cycles_total % 20 == 0) else logger.debug
                log_fn(
                    "V3.0 Telemetry Cycle | symbol=%s | signals=%d | cycles=%d | p7=%s | orders_v3=%d | latency_ms=%.2f",
                    symbol,
                    len(all_signals),
                    self._cycles_total,
                    ",".join(self._p7_last_decision.get("actions", ["NONE"])),
                    res.orders_sent_by_v3,
                    elapsed_ms,
                )
                return res
        except Exception as exc:
            with self._lock:
                self._errors_count += 1
                self._last_errors.append({"component": "live_bridge", "error": str(exc)[:180]})
                self._last_errors = self._last_errors[-20:]
                self._persist_telemetry(force=True)
            logger.warning("V3.0 LiveBridge non-blocking error (%s): %s", symbol, exc)
            return None

    def snapshot(self) -> dict[str, Any]:
        """Return a sanitized read-only snapshot of V3.0 live telemetry."""
        avg_lat = self._total_latency_ms / self._cycles_total if self._cycles_total > 0 else 0.0
        shadow_summary = self._last_shadow_lab or self.system.shadow_lab.summary()
        return {
            "initialized": True,
            "active": self._cycles_total > 0,
            "trading_mode": self.system.flags.trading_mode,
            "config_hash": self.system.flags.config_hash,
            "feature_flags": {k: v.value for k, v in self.system.flags.components.items()},
            "orders_sent_by_v3": self.system.orders_sent_by_v3,
            "positions_modified_by_v3": self.system.positions_modified_by_v3,
            "cycles_total": self._cycles_total,
            "cycles_by_symbol": dict(self._cycles_by_symbol),
            "last_cycle_utc": self._last_cycle_utc,
            "last_symbol": self._last_symbol,
            "avg_latency_ms": round(avg_lat, 3),
            "champion_status": dict(self._last_champion_status),
            "strategies": {
                "trend_following": self.system.flags.get_mode("trend_following").value,
                "momentum_breakout": self.system.flags.get_mode("momentum_breakout").value,
                "trend_reversal": self.system.flags.get_mode("trend_reversal").value,
                "scalping": self.system.flags.get_mode("scalping").value,
                "smc_ict": self.system.flags.get_mode("smc_ict").value,
                "adaptive_router": self.system.flags.get_mode("adaptive_router").value,
            },
            "signals_detected_by_engine": dict(self._signals_detected_by_engine),
            "rejections_by_reason": dict(self._rejections_by_reason),
            "virtual_accounts": shadow_summary.get("models", {}).get("V3_Unified_System", {}).get("accounts", {}),
            "shadow_lab_models": shadow_summary.get("models", {}),
            "p7_decisions_count": self._p7_decisions_count,
            "p7_last_decision": dict(self._p7_last_decision),
            "excursion": dict(self._last_excursion_summary),
            "correlations": dict(self._last_correlation_summary),
            "drawdown_pct": self._last_drawdown_pct,
            "rag_ml": {
                "rag_mode": self.system.flags.get_mode("rag_experience").value,
                "ml_mode": self.system.flags.get_mode("ml_filter").value,
                "rag_queries_count": self._rag_queries_count,
                "ml_evaluations_count": self._ml_evaluations_count,
                "order_authority": False,
            },
            "errors_count": self._errors_count,
            "recent_errors": list(self._last_errors),
        }

    def _persist_telemetry(self, *, force: bool = False) -> None:
        try:
            now_mono = time.monotonic()
            if (
                not force
                and self._cycles_total > 2
                and self._persist_min_interval_seconds > 0.0
                and (now_mono - self._last_persist_monotonic) < self._persist_min_interval_seconds
            ):
                return
            self.telemetry_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.telemetry_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.snapshot(), separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, self.telemetry_path)
            self._last_persist_monotonic = now_mono
        except Exception as exc:
            logger.debug("Unable to persist V3 telemetry: %s", exc)


_SHARED_BRIDGE_LOCK = threading.Lock()
_SHARED_BRIDGE: V3LiveBridge | None = None


def get_shared_v3_bridge() -> V3LiveBridge:
    """Return process-wide shared V3LiveBridge instance."""
    global _SHARED_BRIDGE
    with _SHARED_BRIDGE_LOCK:
        if _SHARED_BRIDGE is None:
            _SHARED_BRIDGE = V3LiveBridge()
        return _SHARED_BRIDGE
