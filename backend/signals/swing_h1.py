"""Swing H1: tendencia H1 alineada + gatillo M15 -> holds de 1-3 horas, RR >= 2.5.

Versión rápida del swing HTF: no exige sesgo H4 (que tarda días en formar),
usa EMA20/EMA50 en H1 para el sesgo y M15 para el timing de entrada.
Apunta a capturar movimientos de ~1-3 horas con stop estructural H1.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from backend.signals.indicators import ema as _ema, frame_atr as _frame_atr
from backend.signals.setup_base import SignalSetup


@dataclass(frozen=True)
class SwingH1Setup(SignalSetup):
    pass


RR_TARGET = 2.5
MIN_H1_CANDLES = 40
MIN_M15_CANDLES = 30
PULLBACK_LOOKBACK_H1 = 5
TRIGGER_LOOKBACK_M15 = 8



def _h1_bias(h1: pd.DataFrame) -> tuple[str, float]:
    """Sesgo H1 por EMA20/EMA50 con separación mínima y pendiente."""
    if h1 is None or len(h1) < MIN_H1_CANDLES:
        return "", 0.0
    close = h1["close"].astype(float)
    ema20 = _ema(close, 20)
    ema50 = _ema(close, 50)
    last_close = float(close.iloc[-1])
    e20, e50 = float(ema20.iloc[-1]), float(ema50.iloc[-1])
    e50_prev = float(ema50.iloc[-4]) if len(ema50) >= 4 else e50
    atr_h1 = _frame_atr(h1)
    if atr_h1 <= 0:
        return "", 0.0

    sep = (e20 - e50) / atr_h1
    if sep > 0.4 and last_close > e50 and e50 > e50_prev:
        return "LONG", min(1.0, abs(sep) / 1.5)
    if sep < -0.4 and last_close < e50 and e50 < e50_prev:
        return "SHORT", min(1.0, abs(sep) / 1.5)
    return "", 0.0


def detect_swing_h1_setup(
    h1: pd.DataFrame | None,
    m15: pd.DataFrame | None,
    m5: pd.DataFrame | None,
    row: pd.Series,
    context: dict,
    symbol: str,
    minimum_stop: float,
    max_stop_distance: float,
) -> SwingH1Setup:
    """Detecta swings de 1-3h: tendencia H1 + gatillo M15, RR objetivo 2.5."""
    invalid = SwingH1Setup(valid=False)
    if h1 is None or len(h1) < MIN_H1_CANDLES:
        return invalid
    if m15 is None or len(m15) < MIN_M15_CANDLES:
        return invalid

    direction, h1_strength = _h1_bias(h1)
    if not direction:
        return invalid

    h1_close = h1["close"].astype(float)
    ema20_h1 = _ema(h1_close, 20)
    atr_h1 = _frame_atr(h1)
    if atr_h1 <= 0:
        return invalid

    m15_close = m15["close"].astype(float)
    m15_high = m15["high"].astype(float)
    m15_low = m15["low"].astype(float)
    last_m15_close = float(m15_close.iloc[-1])
    last_m15_open = float(m15["open"].astype(float).iloc[-1])
    last_ema20 = float(ema20_h1.iloc[-1])
    price = float(row["close"])

    # Gatillo M15: retroceso del precio hacia la EMA20 H1 con vela de
    # recuperación (reclaim), o vela M15 de expansión a favor.
    window_h1 = h1.tail(PULLBACK_LOOKBACK_H1)
    ema20_zone = last_ema20
    pulled_to_ema = (
        float(window_h1["low"].min()) <= ema20_zone * 1.002
        if direction == "LONG"
        else float(window_h1["high"].max()) >= ema20_zone * 0.998
    )
    m15_reclaim = (
        last_m15_close > last_m15_open and last_m15_close > float(m15_close.iloc[-2])
        if direction == "LONG"
        else last_m15_close < last_m15_open and last_m15_close < float(m15_close.iloc[-2])
    )
    m15_expansion = (
        abs(last_m15_close - last_m15_open) >= 0.8 * _frame_atr(m15)
        and (last_m15_close > last_m15_open) == (direction == "LONG")
    )

    if not (pulled_to_ema and m15_reclaim) and not m15_expansion:
        return invalid

    # Veto M5: no entrar si el TF menor contradice con fuerza
    if m5 is not None and len(m5) >= 20:
        m5_close = m5["close"].astype(float)
        m5_slope = float(m5_close.iloc[-1]) - float(m5_close.iloc[-5])
        if direction == "LONG" and m5_slope < -1.5 * _frame_atr(m5) * 0.5:
            return invalid
        if direction == "SHORT" and m5_slope > 1.5 * _frame_atr(m5) * 0.5:
            return invalid

    # Niveles estructurales H1 para el stop
    tail_h1 = h1.tail(TRIGGER_LOOKBACK_M15)
    swing_high = float(tail_h1["high"].max())
    swing_low = float(tail_h1["low"].min())

    if direction == "LONG":
        struct_stop = min(float(window_h1["low"].min()), swing_low)
        stop = struct_stop - 0.3 * atr_h1
        stop = min(stop, price - max(minimum_stop, 1.0 * atr_h1))
        stop = max(stop, price - max_stop_distance)
        risk = price - stop
        if risk <= 0 or risk < minimum_stop:
            return invalid
        tp = price + RR_TARGET * risk
        setup_name = "swing_h1_long"
    else:
        struct_stop = max(float(window_h1["high"].max()), swing_high)
        stop = struct_stop + 0.3 * atr_h1
        stop = max(stop, price + max(minimum_stop, 1.0 * atr_h1))
        stop = min(stop, price + max_stop_distance)
        risk = stop - price
        if risk <= 0 or risk < minimum_stop:
            return invalid
        tp = price - RR_TARGET * risk
        setup_name = "swing_h1_short"

    if tp <= 0:
        return invalid

    score = 78.0 + 8.0 * h1_strength
    if m15_expansion and not (pulled_to_ema and m15_reclaim):
        score += 2.0
    reason = (
        f"Swing H1 {direction}: EMA20/50 H1 alineadas (fuerza {h1_strength:.2f}) "
        f"+ gatillo M15 | RR={RR_TARGET:.1f}"
    )
    return SwingH1Setup(
        valid=True,
        direction=direction,
        setup_name=setup_name,
        score=round(score, 1),
        stop_loss_price=round(stop, 5),
        take_profit_price=round(tp, 5),
        reason=reason,
    )
