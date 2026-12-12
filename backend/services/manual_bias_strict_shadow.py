"""Servicio SHADOW/prospectivo para la variante estricta SMC `manual_bias_strict`.

Evalúa señales y las registra en `ProspectiveTraceStore` en modo `TraceMode.SHADOW`
sin enviar ni simular órdenes reales/demo y sin afectar la estrategia live `zone_bos_retest`.
"""

from __future__ import annotations

from datetime import datetime, timezone
import threading
from typing import Any, Mapping
import uuid

import pandas as pd

from backend.config.config_models import ManualBiasStrictShadowConfig
from backend.signals.manual_bias_strict import (
    ManualBiasSessionInfo,
    ManualBiasStrictSetup,
    classify_manual_bias_session,
    detect_manual_bias_strict_setup,
)
from backend.v3.prospective_trace import ProspectiveTraceStore, TraceMode


def _parse_bar_utc(raw_ts: Any) -> datetime:
    if isinstance(raw_ts, pd.Timestamp):
        dt = raw_ts.to_pydatetime()
    elif isinstance(raw_ts, datetime):
        dt = raw_ts
    elif raw_ts is not None and str(raw_ts).strip():
        raw = str(raw_ts).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
    else:
        dt = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class ManualBiasStrictShadowService:
    """Evaluador SHADOW prospectivo para `manual_bias_strict` (cero órdenes)."""

    ENGINE_NAME = "manual_bias_strict"

    def __init__(
        self,
        config: ManualBiasStrictShadowConfig,
        *,
        trace_store: ProspectiveTraceStore | None = None,
    ) -> None:
        if not config.shadow_only:
            raise ValueError("ManualBiasStrictShadowService solo puede operar con shadow_only=True")
        self.config = config
        self._trace_store = trace_store
        self._owns_store = trace_store is None
        self._lock = threading.RLock()
        self._approved_trades_by_day: dict[str, int] = {}
        self._approved_assets_by_day: dict[str, set[str]] = {}
        self._seen_bars: set[tuple[str, str]] = set()

    def _get_store(self) -> ProspectiveTraceStore:
        if self._trace_store is None:
            self._trace_store = ProspectiveTraceStore(db_path=self.config.trace_db_path)
            self._owns_store = True
        return self._trace_store

    def close(self) -> None:
        with self._lock:
            if self._trace_store is not None and self._owns_store:
                self._trace_store.close()
                self._trace_store = None

    @staticmethod
    def _check_usd_news_veto(
        symbol: str,
        bar_dt: datetime,
        macro_calendar: Any = None,
        news_service: Any = None,
    ) -> tuple[bool, str]:
        if macro_calendar is not None and getattr(macro_calendar, "enabled", False):
            blocked_sym, msg_sym = macro_calendar.is_news_blocked(symbol, current_time=bar_dt)
            if blocked_sym:
                return True, msg_sym or "usd_macro_calendar_veto"
            blocked_usd, msg_usd = macro_calendar.is_news_blocked("USD", current_time=bar_dt)
            if blocked_usd:
                return True, msg_usd or "usd_macro_calendar_veto"

        if news_service is not None and getattr(getattr(news_service, "config", None), "enabled", False):
            snap = news_service.get_snapshot()
            if snap is not None and getattr(snap, "should_block_buy", False):
                return True, str(getattr(snap, "reason", "") or "news_service_veto")

        return False, ""

    def evaluate_bar(
        self,
        *,
        symbol: str,
        closed_frame: pd.DataFrame,
        signal_row: pd.Series,
        market_context: Mapping[str, Any] | None = None,
        macro_calendar: Any = None,
        news_service: Any = None,
        account_id: str = "shadow_manual_bias_strict",
    ) -> dict[str, Any] | None:
        """Evalúa una barra cerrada y registra la decisión en `ProspectiveTraceStore` (SHADOW)."""
        if not self.config.enabled:
            return None
        if self.config.allowed_symbols and symbol not in self.config.allowed_symbols:
            return None

        bar_dt = _parse_bar_utc(signal_row.get("timestamp"))
        bar_ts_utc = bar_dt.isoformat()

        with self._lock:
            bar_key = (symbol, bar_ts_utc)
            if bar_key in self._seen_bars:
                return None
            self._seen_bars.add(bar_key)

            session_info: ManualBiasSessionInfo = classify_manual_bias_session(bar_dt)
            ny_date = session_info.ny_date

            conditions: dict[str, Any] = {
                "session_window": session_info.session_window,
                "session_allowed": session_info.allowed,
                "preferred_window": session_info.preferred_window,
                "ny_time": session_info.ny_time,
                "news_veto": False,
                "daily_limit_ok": True,
                "sweep_detected": False,
                "ob_detected": False,
                "ob_invalidated": False,
                "retest_confirmed": False,
            }

            rejection_reason = ""
            setup: ManualBiasStrictSetup | None = None
            diagnostics: dict[str, Any] = {}

            if not session_info.allowed:
                rejection_reason = session_info.reason
            else:
                news_blocked, news_msg = self._check_usd_news_veto(
                    symbol, bar_dt, macro_calendar=macro_calendar, news_service=news_service
                )
                conditions["news_veto"] = news_blocked
                if news_blocked:
                    rejection_reason = f"usd_news_veto: {news_msg}"
                else:
                    day_assets = self._approved_assets_by_day.get(ny_date, set())
                    day_trades = self._approved_trades_by_day.get(ny_date, 0)
                    if symbol not in day_assets and len(day_assets) >= self.config.max_assets_per_day:
                        conditions["daily_limit_ok"] = False
                        rejection_reason = "daily_asset_limit_reached"
                    elif day_trades >= self.config.max_trades_per_day:
                        conditions["daily_limit_ok"] = False
                        rejection_reason = "daily_trade_limit_reached"
                    else:
                        setup, diagnostics = detect_manual_bias_strict_setup(
                            closed_frame,
                            market_context,
                            min_displacement_atr_ratio=self.config.min_displacement_atr_ratio,
                            max_ob_age_bars=self.config.max_ob_age_bars,
                            retest_tolerance_atr=self.config.retest_tolerance_atr,
                            rr_target=self.config.rr_target,
                        )
                        conditions["sweep_detected"] = bool(diagnostics.get("sweep_detected", False))
                        conditions["ob_detected"] = bool(diagnostics.get("ob_detected", False))
                        conditions["ob_invalidated"] = bool(diagnostics.get("ob_invalidated", False))
                        conditions["retest_confirmed"] = bool(diagnostics.get("retest_confirmed", False))
                        if setup is None:
                            rejection_reason = str(diagnostics.get("failure_reason") or "no_strict_setup")

            approved = setup is not None and not rejection_reason
            if approved and setup is not None:
                self._approved_trades_by_day[ny_date] = self._approved_trades_by_day.get(ny_date, 0) + 1
                self._approved_assets_by_day.setdefault(ny_date, set()).add(symbol)

            fallback_dir = (
                str(diagnostics.get("candidate_direction") or "")
                or ("LONG" if float(signal_row.get("close", 0.0)) >= float(signal_row.get("open", 0.0)) else "SHORT")
            )
            direction = setup.direction if setup is not None else fallback_dir
            score = (85.0 if session_info.preferred_window else 75.0) if approved else 0.0

            decision_id: str | None = None
            if approved or self.config.record_rejections:
                store = self._get_store()
                dec_dt = max(datetime.now(timezone.utc), bar_dt)
                decision_id = f"mbs_{uuid.uuid4().hex[:16]}"
                meta: dict[str, Any] = {
                    "shadow_only": True,
                    "order_sent": False,
                    "ny_date": ny_date,
                    "ny_time": session_info.ny_time,
                    "session_window": session_info.session_window,
                    "preferred_window": session_info.preferred_window,
                    "conditions_evaluated": conditions,
                    "setup_direction_resolved": setup is not None,
                }
                if setup is not None:
                    meta.update(
                        {
                            "sweep_source": setup.sweep_source,
                            "sweep_level": setup.sweep_level,
                            "sweep_price": setup.sweep_price,
                            "ob_low": setup.ob_low,
                            "ob_high": setup.ob_high,
                            "rr_ratio": setup.rr_ratio,
                            "reason": setup.reason,
                        }
                    )

                store.record_decision(
                    decision_id=decision_id,
                    account_id=account_id,
                    mode=TraceMode.SHADOW,
                    symbol=symbol,
                    engine=self.ENGINE_NAME,
                    direction=direction,
                    bar_timestamp_utc=bar_ts_utc,
                    decision_timestamp_utc=dec_dt.isoformat(),
                    approved=approved,
                    regime=str((market_context or {}).get("market_regime", "")),
                    session=session_info.session_window,
                    rejection_reason=rejection_reason,
                    entry_price_ref=setup.entry_price if setup else 0.0,
                    stop_loss_price=setup.stop_loss_price if setup else 0.0,
                    take_profit_price=setup.take_profit_price if setup else 0.0,
                    volume_lots=0.0,
                    risk_usd=0.0,
                    score=score,
                    execution_mode="SHADOW",
                    metadata=meta,
                )

            return {
                "shadow_only": True,
                "order_sent": False,
                "engine": self.ENGINE_NAME,
                "symbol": symbol,
                "approved": approved,
                "rejection_reason": rejection_reason,
                "decision_id": decision_id,
                "direction": direction,
                "session": session_info.session_window,
                "preferred_window": session_info.preferred_window,
                "setup": setup,
                "conditions_evaluated": conditions,
            }


_SHARED_SHADOW_LOCK = threading.Lock()
_SHARED_SHADOW_SERVICE: ManualBiasStrictShadowService | None = None


def get_shared_manual_bias_shadow(
    config: ManualBiasStrictShadowConfig,
) -> ManualBiasStrictShadowService:
    """Retorna la instancia compartida del servicio SHADOW `manual_bias_strict`."""
    global _SHARED_SHADOW_SERVICE
    with _SHARED_SHADOW_LOCK:
        if _SHARED_SHADOW_SERVICE is None or _SHARED_SHADOW_SERVICE.config != config:
            if _SHARED_SHADOW_SERVICE is not None:
                _SHARED_SHADOW_SERVICE.close()
            _SHARED_SHADOW_SERVICE = ManualBiasStrictShadowService(config)
        return _SHARED_SHADOW_SERVICE
