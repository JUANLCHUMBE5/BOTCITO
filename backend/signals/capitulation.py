"""Capitulación / Momentum Breakout: ruptura de estructura M15 con expansión.

Captura movimientos violentos (crashes y rampas) que los detectores de
pullback no toman porque nunca hay retroceso a zona:

1. Ruptura de estructura M15: cierre más allá del swing de las últimas ~20 velas.
2. Vela de expansión: cuerpo/rango >= 1.2-1.5x ATR según contexto.
3. Volumen >= 1.6x-2.2x promedio (si la columna existe).
4. Anti-persecución: no entrar si el precio ya se extendió >1.5 ATR del nivel roto.
5. Contra-tendencia HTF permitida SOLO con confirmación estricta (volumen >=2.2x).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from backend.signals.indicators import frame_atr as _frame_atr
from backend.signals.setup_base import SignalSetup


@dataclass(frozen=True)
class CapitulationSetup(SignalSetup):
    pass


STRUCTURE_LOOKBACK = 20
MIN_M15_CANDLES = 30
RR_TARGET = 2.0



def _volume_ratio(df: pd.DataFrame) -> float:
    for col in ("volume", "tick_volume", "real_volume"):
        if col in df.columns:
            vals = df[col].astype(float)
            avg = float(vals.tail(20).mean())
            cur = float(vals.iloc[-1])
            if avg > 0:
                return cur / avg
    return 1.0


def _htf_against(direction: str, context: dict) -> bool:
    t4h = str(context.get("trend_4h", "") or "").upper()
    t1h = str(context.get("trend_1h", "") or "").upper()
    b4h = bool(context.get("trend_4h_bearish")) or "BEAR" in t4h
    b1h = bool(context.get("trend_1h_bearish")) or "BEAR" in t1h
    u4h = bool(context.get("trend_4h_aligned")) or "BULL" in t4h
    u1h = bool(context.get("trend_1h_aligned")) or "BULL" in t1h
    if direction == "SHORT":
        return (u4h and u1h) or (u4h and not b4h and not b1h)
    return (b4h and b1h) or (b4h and not u4h and not u1h)


def _evaluate_side(
    direction: str,
    m15: pd.DataFrame,
    row: pd.Series,
    context: dict,
    price: float,
    minimum_stop: float,
    max_stop_distance: float,
) -> CapitulationSetup | None:
    sign = 1 if direction == "LONG" else -1
    tail = m15.tail(STRUCTURE_LOOKBACK + 1)
    if len(tail) < STRUCTURE_LOOKBACK:
        return None
    prior = tail.iloc[:-1]
    last = tail.iloc[-1]
    # Estructura previa al impulso: excluir las últimas 3 velas (momentum en curso)
    struct = prior.iloc[:-3] if len(prior) > 4 else prior
    swing_level = float(struct["high"].max()) if direction == "LONG" else float(struct["low"].min())
    last_close = float(last["close"])

    broke = last_close > swing_level if direction == "LONG" else last_close < swing_level
    if not broke or swing_level <= 0:
        return None

    atr = _frame_atr(m15)
    if atr <= 0:
        return None
    o, c, h, l = (float(last[k]) for k in ("open", "close", "high", "low"))
    body = abs(c - o)
    candle_range = h - l
    vol_ratio = _volume_ratio(m15)
    against_htf = _htf_against(direction, context)

    # Confirmaciones escalonadas: contra-tendencia exige más evidencia
    min_body_atr = 1.5 if against_htf else 1.2
    min_range_atr = 2.0 if against_htf else 1.6
    min_vol = 2.2 if against_htf else 1.6
    if body < atr * min_body_atr or candle_range < atr * min_range_atr:
        return None
    if vol_ratio < min_vol:
        return None

    # Anti-persecución: el nivel roto no debe quedar atrás
    extension = sign * (price - swing_level)
    max_level_ext = max(atr * 3.0, candle_range * 2.5)
    if extension > max_level_ext or extension < -atr * 0.5:
        return None
    # No entrar si ya extendido vs EMA20 M15 (la vela de señal grande
    # permite proporcionalmente más extensión: es el propio impulso).
    ema20 = float(m15["close"].astype(float).ewm(span=20, adjust=False).mean().iloc[-1])
    max_ext = max(atr * 3.0, candle_range * 2.0)
    if direction == "LONG" and (price - ema20) > max_ext:
        return None
    if direction == "SHORT" and (ema20 - price) > max_ext:
        return None

    extreme = l if direction == "LONG" else h
    buffer = max(atr * 0.3, price * 0.0002)
    stop = extreme - sign * buffer
    risk = sign * (price - stop)
    if risk < minimum_stop:
        stop = price - sign * minimum_stop
        risk = minimum_stop
    if risk <= 0 or risk > max_stop_distance + 1e-9:
        return None
    tp = price + sign * RR_TARGET * risk
    if tp <= 0:
        return None

    score = 84.0 + min(6.0, vol_ratio) + (2.0 if not against_htf else 0.0)
    tag = "capitulation" if against_htf else "momentum_breakout"
    reason = (
        f"{tag.upper()} {direction}: ruptura estructura M15 + cuerpo {body/atr:.1f}xATR "
        f"+ vol {vol_ratio:.1f}x | {'contra-HTF' if against_htf else 'a favor HTF'} | RR={RR_TARGET:.1f}"
    )
    return CapitulationSetup(
        valid=True,
        direction=direction,
        setup_name=f"{tag}_{direction.lower()}",
        score=round(min(score, 92.0), 1),
        stop_loss_price=round(stop, 5),
        take_profit_price=round(tp, 5),
        reason=reason,
    )


def detect_capitulation_setup(
    m15: pd.DataFrame | None,
    h1: pd.DataFrame | None,
    m5: pd.DataFrame | None,
    row: pd.Series,
    context: dict,
    symbol: str,
    minimum_stop: float,
    max_stop_distance: float,
) -> CapitulationSetup:
    """Detecta rupturas de estructura M15 con expansión de vela y volumen."""
    invalid = CapitulationSetup(valid=False)
    if m15 is None or len(m15) < MIN_M15_CANDLES:
        return invalid
    price = float(row["close"])

    long_setup = _evaluate_side(
        "LONG", m15, row, context, price, minimum_stop, max_stop_distance
    )
    short_setup = _evaluate_side(
        "SHORT", m15, row, context, price, minimum_stop, max_stop_distance
    )
    candidates = [s for s in (long_setup, short_setup) if s is not None]
    if not candidates:
        return invalid
    return max(candidates, key=lambda s: s.score)
