"""Swing HTF: tendencia H4 alineada + gatillo H1 -> entrada con RR >= 3.

Reglas:
1. Sesgo H4 por EMA20/EMA50 con separación mínima (evita rango).
2. Gatillo H1: retroceso a EMA20 con recuperación (pullback-reclaim)
   o ruptura del swing high reciente (continuación BOS).
3. Stop Loss estructural detrás del swing H1 + buffer ATR.
4. Take Profit fijo a RR_TARGET (3.0) - busca operaciones de horas/días.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from backend.signals.indicators import ema as _ema, frame_atr as _frame_atr
from backend.signals.setup_base import SignalSetup


@dataclass(frozen=True)
class SwingHtfSetup(SignalSetup):
    pass


RR_TARGET = 3.0
MIN_H4_CANDLES = 40
MIN_H1_CANDLES = 40
PULLBACK_LOOKBACK = 6
SWING_LOOKBACK = 12



def _h4_bias(h4: pd.DataFrame) -> tuple[str, float]:
    """Retorna ('LONG'|'SHORT'|'', fuerza 0-1) según EMA20/EMA50 en H4."""
    if h4 is None or len(h4) < MIN_H4_CANDLES:
        return "", 0.0
    close = h4["close"].astype(float)
    ema20 = _ema(close, 20)
    ema50 = _ema(close, 50)
    last_close = float(close.iloc[-1])
    e20, e50 = float(ema20.iloc[-1]), float(ema50.iloc[-1])
    e50_prev = float(ema50.iloc[-4]) if len(ema50) >= 4 else e50
    atr_h4 = _frame_atr(h4)
    if atr_h4 <= 0:
        return "", 0.0

    sep = (e20 - e50) / atr_h4
    if sep > 0.5 and last_close > e50 and e50 > e50_prev:
        strength = min(1.0, abs(sep) / 2.0)
        return "LONG", strength
    if sep < -0.5 and last_close < e50 and e50 < e50_prev:
        strength = min(1.0, abs(sep) / 2.0)
        return "SHORT", strength
    return "", 0.0


def _recent_swing_levels(h1: pd.DataFrame) -> tuple[float, float]:
    """Máximo/mínimo de las últimas velas H1 excluyendo la última."""
    tail = h1.tail(SWING_LOOKBACK + 1)
    if len(tail) < 3:
        return 0.0, 0.0
    body = tail.iloc[:-1]
    return float(body["high"].max()), float(body["low"].min())


def detect_swing_htf_setup(
    h4: pd.DataFrame | None,
    h1: pd.DataFrame | None,
    m15: pd.DataFrame | None,
    row: pd.Series,
    context: dict,
    symbol: str,
    minimum_stop: float,
    max_stop_distance: float,
) -> SwingHtfSetup:
    """Detecta setups swing: tendencia H4 + gatillo H1, RR objetivo 3:1."""
    invalid = SwingHtfSetup(valid=False)
    if h1 is None or len(h1) < MIN_H1_CANDLES:
        return invalid
    if h4 is None or len(h4) < MIN_H4_CANDLES:
        return invalid

    direction, h4_strength = _h4_bias(h4)
    if not direction:
        return invalid

    h1_close = h1["close"].astype(float)
    h1_high = h1["high"].astype(float)
    h1_low = h1["low"].astype(float)
    ema20_h1 = _ema(h1_close, 20)
    atr_h1 = _frame_atr(h1)
    if atr_h1 <= 0:
        return invalid

    price = float(row["close"])
    last_h1_close = float(h1_close.iloc[-1])
    last_ema20 = float(ema20_h1.iloc[-1])
    swing_high, swing_low = _recent_swing_levels(h1)

    window = h1.tail(PULLBACK_LOOKBACK)
    window_low = float(window["low"].min())
    window_high = float(window["high"].max())

    trigger = ""
    if direction == "LONG":
        pulled_back = window_low <= last_ema20 * 1.0015
        reclaimed = last_h1_close > last_ema20
        bos = last_h1_close > swing_high and swing_high > 0
        if pulled_back and reclaimed:
            trigger = "pullback_reclaim"
        elif bos:
            trigger = "bos_continuation"
        else:
            return invalid
    else:
        pulled_back = window_high >= last_ema20 * 0.9985
        reclaimed = last_h1_close < last_ema20
        bos = last_h1_close < swing_low and swing_low > 0
        if pulled_back and reclaimed:
            trigger = "pullback_reclaim"
        elif bos:
            trigger = "bos_continuation"
        else:
            return invalid

    # Veto M15: no entrar si el TF intermedio contradice fuertemente
    m15_trend = str(context.get("trend_15m", "") or context.get("trend_15m_bias", "") or "")
    if direction == "LONG" and "BEAR" in m15_trend.upper():
        return invalid
    if direction == "SHORT" and "BULL" in m15_trend.upper():
        return invalid

    if direction == "LONG":
        struct_stop = min(window_low, swing_low) if swing_low > 0 else window_low
        stop = struct_stop - 0.3 * atr_h1
        stop = min(stop, price - max(minimum_stop, 1.2 * atr_h1))
        stop = max(stop, price - max_stop_distance)
        risk = price - stop
        if risk <= 0 or risk < minimum_stop:
            return invalid
        tp = price + RR_TARGET * risk
        setup_name = "swing_htf_long"
    else:
        struct_stop = max(window_high, swing_high) if swing_high > 0 else window_high
        stop = struct_stop + 0.3 * atr_h1
        stop = max(stop, price + max(minimum_stop, 1.2 * atr_h1))
        stop = min(stop, price + max_stop_distance)
        risk = stop - price
        if risk <= 0 or risk < minimum_stop:
            return invalid
        tp = price - RR_TARGET * risk
        setup_name = "swing_htf_short"

    if tp <= 0:
        return invalid

    score = 86.0 + 6.0 * h4_strength
    if trigger == "pullback_reclaim":
        score += 2.0
    reason = (
        f"Swing HTF {direction}: H4 {'alcista' if direction == 'LONG' else 'bajista'} "
        f"(fuerza {h4_strength:.2f}) + {trigger} en H1 | RR={RR_TARGET:.1f}"
    )
    return SwingHtfSetup(
        valid=True,
        direction=direction,
        setup_name=setup_name,
        score=round(score, 1),
        stop_loss_price=round(stop, 5),
        take_profit_price=round(tp, 5),
        reason=reason,
    )

