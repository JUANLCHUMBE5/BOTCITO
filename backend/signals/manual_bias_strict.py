"""Variante estricta SMC 'manual_bias_strict' para evaluación SHADOW/prospectiva.

Reutiliza primitivas existentes (`MarketSessionManager.get_est_time`, `frame_atr`,
contexto diario PDH/PDL) y define de forma determinista y sin look-ahead:
1. Sesiones en hora `America/New_York` (con soporte automático DST):
   - Londres estricto: 01:00 <= NY < 05:00
   - Nueva York estricto: 07:00 <= NY < 12:00 (preferencia 08:30 <= NY <= 10:30)
   - Sin nuevas entradas >= 12:00 NY ni en fin de semana.
2. Barrido de liquidez (Liquidity Sweep) + recuperación sobre PDH/PDL o
   máximo/mínimo causal de sesión (calculado solo con velas cerradas previas).
3. Order Block (última vela contraria previa al desplazamiento) con ruptura
   direccional del extremo del OB y desplazamiento >= `min_displacement_atr_ratio * ATR`.
4. Vigencia del OB (sin invalidación por cierre más allá del extremo protector)
   y retest en la vela cerrada actual (`frame.iloc[-1]`) con confirmación direccional.
5. Geometría informativa (SL detrás del sweep/OB, TP a `rr_target` >= 2R) para
   trazabilidad prospectiva; no ejecuta órdenes ni altera sizing/riesgo live.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping
from zoneinfo import ZoneInfo

import pandas as pd

from backend.markets.base.market_session import MarketSessionManager
from backend.signals.indicators import frame_atr

_NY_TZ = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class ManualBiasSessionInfo:
    ny_time: str
    ny_date: str
    session_window: str
    allowed: bool
    preferred_window: bool
    reason: str


@dataclass(frozen=True)
class ManualBiasStrictSetup:
    direction: str
    sweep_source: str
    sweep_level: float
    sweep_price: float
    ob_low: float
    ob_high: float
    ob_bar_index: int
    displacement_bar_index: int
    entry_price: float
    stop_loss_price: float
    take_profit_price: float
    rr_ratio: float
    atr: float
    reason: str


def classify_manual_bias_session(dt_utc: datetime) -> ManualBiasSessionInfo:
    """Clasifica si `dt_utc` cae en ventana operativa estricta de `America/New_York`."""
    ny_dt = MarketSessionManager.get_est_time(dt_utc)
    ny_date = ny_dt.date().isoformat()
    ny_time = ny_dt.strftime("%Y-%m-%d %H:%M:%S %Z")
    weekday = ny_dt.weekday()  # 0=Lun .. 4=Vie, 5=Sab, 6=Dom
    time_float = ny_dt.hour + ny_dt.minute / 60.0 + ny_dt.second / 3600.0

    # Fin de semana tradicional (Viernes >= 17:00 NY, Sábado, Domingo < 17:00 NY)
    if (weekday == 4 and time_float >= 17.0) or weekday == 5 or (weekday == 6 and time_float < 17.0):
        return ManualBiasSessionInfo(
            ny_time=ny_time,
            ny_date=ny_date,
            session_window="WEEKEND_CLOSED",
            allowed=False,
            preferred_window=False,
            reason="weekend_closed",
        )

    if 1.0 <= time_float < 5.0:
        return ManualBiasSessionInfo(
            ny_time=ny_time,
            ny_date=ny_date,
            session_window="LONDON_STRICT",
            allowed=True,
            preferred_window=False,
            reason="london_strict_window",
        )

    if 7.0 <= time_float < 12.0:
        preferred = 8.5 <= time_float <= 10.5
        return ManualBiasSessionInfo(
            ny_time=ny_time,
            ny_date=ny_date,
            session_window="NY_STRICT",
            allowed=True,
            preferred_window=preferred,
            reason="ny_preferred_window" if preferred else "ny_strict_window",
        )

    if time_float >= 12.0:
        return ManualBiasSessionInfo(
            ny_time=ny_time,
            ny_date=ny_date,
            session_window="AFTER_NY_CUTOFF",
            allowed=False,
            preferred_window=False,
            reason="after_ny_12_00_cutoff",
        )

    return ManualBiasSessionInfo(
        ny_time=ny_time,
        ny_date=ny_date,
        session_window="OUTSIDE_STRICT_SESSION",
        allowed=False,
        preferred_window=False,
        reason="outside_strict_session",
    )


def compute_session_extremes(
    frame: pd.DataFrame,
    sweep_idx: int,
    ny_date: str,
) -> tuple[float, float]:
    """Calcula `(session_high, session_low)` causalmente usando solo barras < `sweep_idx`."""
    if frame is None or sweep_idx <= 2 or len(frame) <= sweep_idx:
        return 0.0, 0.0

    prior = frame.iloc[:sweep_idx]
    if "timestamp" in prior.columns:
        ts_series = pd.to_datetime(prior["timestamp"], utc=True, errors="coerce")
        valid_mask = ts_series.notna()
        if valid_mask.any():
            ny_dates = ts_series.loc[valid_mask].dt.tz_convert(_NY_TZ).dt.date.astype(str)
            same_day = prior.loc[ny_dates.index[ny_dates == ny_date]]
            if len(same_day) >= 3:
                return float(same_day["high"].astype(float).max()), float(same_day["low"].astype(float).min())

    fallback = prior.tail(24)
    if len(fallback) < 3:
        return 0.0, 0.0
    return float(fallback["high"].astype(float).max()), float(fallback["low"].astype(float).min())


def _extract_ny_date(row: pd.Series) -> str:
    ts = pd.to_datetime(row.get("timestamp"), utc=True, errors="coerce")
    if pd.notna(ts):
        return ts.tz_convert(_NY_TZ).date().isoformat()
    return datetime.now(timezone.utc).astimezone(_NY_TZ).date().isoformat()


def _detect_direction_for_sweep(
    frame: pd.DataFrame,
    *,
    sweep_idx: int,
    direction: str,
    level_source: str,
    level_price: float,
    atr: float,
    min_displacement_atr_ratio: float,
    retest_tolerance_atr: float,
    rr_target: float,
) -> tuple[ManualBiasStrictSetup | None, str]:
    """Evalúa OB + desplazamiento + no invalidación + retest para una vela de barrido."""
    curr = frame.iloc[-1]
    curr_open = float(curr["open"])
    curr_high = float(curr["high"])
    curr_low = float(curr["low"])
    curr_close = float(curr["close"])
    curr_idx = len(frame) - 1

    # 1. Buscar Order Block (última vela contraria cerca del sweep)
    ob_idx: int | None = None
    search_start = max(0, sweep_idx - 2)
    for idx in range(sweep_idx, search_start - 1, -1):
        bar = frame.iloc[idx]
        bar_open = float(bar["open"])
        bar_close = float(bar["close"])
        if direction == "LONG" and bar_close < bar_open:
            ob_idx = idx
            break
        if direction == "SHORT" and bar_close > bar_open:
            ob_idx = idx
            break

    if ob_idx is None:
        return None, "no_order_block"

    ob_bar = frame.iloc[ob_idx]
    ob_low = float(ob_bar["low"])
    ob_high = float(ob_bar["high"])

    # 2. Desplazamiento direccional posterior al OB (en barras cerradas previas a curr)
    disp_idx: int | None = None
    min_disp_body = atr * min_displacement_atr_ratio
    for idx in range(ob_idx + 1, curr_idx):
        bar = frame.iloc[idx]
        bar_open = float(bar["open"])
        bar_close = float(bar["close"])
        if direction == "LONG":
            if bar_close > ob_high and (bar_close - bar_open) >= min_disp_body:
                disp_idx = idx
                break
        else:
            if bar_close < ob_low and (bar_open - bar_close) >= min_disp_body:
                disp_idx = idx
                break

    if disp_idx is None:
        return None, "no_order_block"

    # 3. Vigencia del OB: ninguna barra intermedia entre desplazamiento y retest invalida el extremo
    for idx in range(disp_idx + 1, curr_idx):
        bar_close = float(frame.iloc[idx]["close"])
        if direction == "LONG" and bar_close < ob_low:
            return None, "ob_invalidated"
        if direction == "SHORT" and bar_close > ob_high:
            return None, "ob_invalidated"

    # 4. Retest en el OB y confirmación en la vela cerrada actual
    tol = atr * retest_tolerance_atr
    ob_mid = (ob_low + ob_high) * 0.5
    lower_wick = min(curr_open, curr_close) - curr_low
    upper_wick = curr_high - max(curr_open, curr_close)

    if direction == "LONG":
        touched_ob = curr_low <= ob_high + tol and curr_low >= ob_low - tol and curr_close > ob_low
        confirmed = curr_close > curr_open or (curr_close >= ob_mid and lower_wick > upper_wick)
        if not (touched_ob and confirmed):
            return None, "no_ob_retest"
        sweep_price = float(frame.iloc[sweep_idx]["low"])
        sl_buffer = max(atr * 0.10, curr_close * 0.0001)
        sl_price = min(sweep_price, ob_low) - sl_buffer
        risk = curr_close - sl_price
        if risk <= 0:
            return None, "no_ob_retest"
        tp_price = curr_close + rr_target * risk
    else:
        touched_ob = curr_high >= ob_low - tol and curr_high <= ob_high + tol and curr_close < ob_high
        confirmed = curr_close < curr_open or (curr_close <= ob_mid and upper_wick > lower_wick)
        if not (touched_ob and confirmed):
            return None, "no_ob_retest"
        sweep_price = float(frame.iloc[sweep_idx]["high"])
        sl_buffer = max(atr * 0.10, curr_close * 0.0001)
        sl_price = max(sweep_price, ob_high) + sl_buffer
        risk = sl_price - curr_close
        if risk <= 0:
            return None, "no_ob_retest"
        tp_price = curr_close - rr_target * risk

    return (
        ManualBiasStrictSetup(
            direction=direction,
            sweep_source=level_source,
            sweep_level=round(level_price, 6),
            sweep_price=round(sweep_price, 6),
            ob_low=round(ob_low, 6),
            ob_high=round(ob_high, 6),
            ob_bar_index=ob_idx,
            displacement_bar_index=disp_idx,
            entry_price=round(curr_close, 6),
            stop_loss_price=round(sl_price, 6),
            take_profit_price=round(tp_price, 6),
            rr_ratio=round(rr_target, 2),
            atr=round(atr, 6),
            reason=(
                f"sweep_{level_source}({level_price:.5f})+ob[{ob_low:.5f},{ob_high:.5f}]+retest"
            ),
        ),
        "",
    )


def detect_manual_bias_strict_setup(
    frame: pd.DataFrame,
    market_context: Mapping[str, Any] | None = None,
    *,
    min_displacement_atr_ratio: float = 0.45,
    max_ob_age_bars: int = 20,
    retest_tolerance_atr: float = 0.15,
    rr_target: float = 2.0,
) -> tuple[ManualBiasStrictSetup | None, dict[str, Any]]:
    """Detecta un setup estricto SMC (sweep PDH/PDL o session H/L + OB + retest)."""
    diagnostics: dict[str, Any] = {
        "sweep_detected": False,
        "ob_detected": False,
        "ob_invalidated": False,
        "retest_confirmed": False,
        "failure_reason": "insufficient_bars",
        "candidate_direction": "",
    }
    if frame is None or len(frame) < 6:
        return None, diagnostics

    ctx = market_context or {}
    pdh = float(ctx.get("pdh") or ctx.get("previous_day_high") or 0.0)
    pdl = float(ctx.get("pdl") or ctx.get("previous_day_low") or 0.0)
    ctx_session_high = float(ctx.get("session_high") or 0.0)
    ctx_session_low = float(ctx.get("session_low") or 0.0)
    ny_date = _extract_ny_date(frame.iloc[-1])

    atr = frame_atr(frame, period=14, fallback_to_range=True)
    if atr <= 0:
        close_ref = abs(float(frame.iloc[-1]["close"]))
        atr = max(close_ref * 0.001, 1e-6)

    curr_idx = len(frame) - 1
    earliest_idx = max(3, curr_idx - max_ob_age_bars)

    best_failure = "no_liquidity_sweep"
    failure_rank = {
        "no_liquidity_sweep": 0,
        "no_order_block": 1,
        "ob_invalidated": 2,
        "no_ob_retest": 3,
    }
    candidate_direction = ""

    for sweep_idx in range(curr_idx - 1, earliest_idx - 1, -1):
        bar = frame.iloc[sweep_idx]
        bar_low = float(bar["low"])
        bar_high = float(bar["high"])
        bar_close = float(bar["close"])

        sess_high, sess_low = (
            (ctx_session_high, ctx_session_low)
            if (ctx_session_high > 0 and ctx_session_low > 0)
            else compute_session_extremes(frame, sweep_idx, ny_date)
        )

        sweep_candidates: list[tuple[str, str, float]] = []
        if pdl > 0 and bar_low < pdl and bar_close > pdl:
            sweep_candidates.append(("LONG", "PDL", pdl))
        elif sess_low > 0 and bar_low < sess_low and bar_close > sess_low:
            sweep_candidates.append(("LONG", "SESSION_LOW", sess_low))

        if pdh > 0 and bar_high > pdh and bar_close < pdh:
            sweep_candidates.append(("SHORT", "PDH", pdh))
        elif sess_high > 0 and bar_high > sess_high and bar_close < sess_high:
            sweep_candidates.append(("SHORT", "SESSION_HIGH", sess_high))

        for direction, source, level_price in sweep_candidates:
            diagnostics["sweep_detected"] = True
            if not candidate_direction:
                candidate_direction = direction
            setup, fail_reason = _detect_direction_for_sweep(
                frame,
                sweep_idx=sweep_idx,
                direction=direction,
                level_source=source,
                level_price=level_price,
                atr=atr,
                min_displacement_atr_ratio=min_displacement_atr_ratio,
                retest_tolerance_atr=retest_tolerance_atr,
                rr_target=rr_target,
            )
            if setup is not None:
                diagnostics["ob_detected"] = True
                diagnostics["ob_invalidated"] = False
                diagnostics["retest_confirmed"] = True
                diagnostics["failure_reason"] = ""
                diagnostics["candidate_direction"] = setup.direction
                return setup, diagnostics

            if failure_rank.get(fail_reason, 0) >= failure_rank.get(best_failure, 0):
                best_failure = fail_reason
                candidate_direction = direction

    diagnostics["ob_detected"] = best_failure in {"ob_invalidated", "no_ob_retest"}
    diagnostics["ob_invalidated"] = best_failure == "ob_invalidated"
    diagnostics["failure_reason"] = best_failure
    diagnostics["candidate_direction"] = candidate_direction
    return None, diagnostics
