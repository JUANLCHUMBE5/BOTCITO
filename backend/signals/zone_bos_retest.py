"""Modelo disciplinado: Zona Importante -> BOS en M5/M15 -> Retroceso (Flip) -> Entrada 1:3.

Reglas implementadas:
1. Identificar zonas importantes (PDH/PDL, swings H1/M15 y niveles psicológicos redondos).
2. Prohibido operar si M5 está en acumulación/indecisión al llegar a la zona.
3. Esperar ruptura de estructura (BOS) en M5 o M15, retroceso a la zona rota y vela de confirmación.
4. Stop Loss detrás de la zona y Take Profit 1:3.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from backend.signals.indicators import frame_atr as _shared_frame_atr
from backend.signals.setup_base import SignalSetup


@dataclass(frozen=True)
class ZoneBosRetestSetup(SignalSetup):
    zone_level: float = 0.0


def _round_levels(symbol: str, price: float) -> list[float]:
    if price <= 0:
        return []
    sym = symbol.upper()
    if "XAU" in sym:
        step = 25.0
    elif "JPY" in sym:
        step = 0.50
    elif price < 5.0:
        step = 0.0050
    else:
        step = max(1.0, round(price * 0.005, 0))
    base = round(price / step) * step
    return [round(base + k * step, 5) for k in (-2, -1, 0, 1, 2) if base + k * step > 0]


def _swing_pivots(df: pd.DataFrame | None, left: int = 2, right: int = 2, lookback: int = 45) -> list[float]:
    if df is None or len(df) < left + right + 3:
        return []
    tail = df.tail(lookback).reset_index(drop=True)
    highs = tail["high"].astype(float).to_numpy()
    lows = tail["low"].astype(float).to_numpy()
    levels: list[float] = []
    for i in range(left, len(tail) - right):
        if highs[i] >= highs[i - left : i + right + 1].max():
            levels.append(float(highs[i]))
        if lows[i] <= lows[i - left : i + right + 1].min():
            levels.append(float(lows[i]))
    return levels


def find_important_zones(
    h1: pd.DataFrame | None,
    m15: pd.DataFrame | None,
    context: dict[str, Any],
    symbol: str,
    price: float,
) -> list[float]:
    zones: list[float] = []
    for key in ("previous_day_high", "previous_day_low", "pdh", "pdl"):
        val = float(context.get(key, 0.0) or 0.0)
        if val > 0:
            zones.append(val)
    zones.extend(_swing_pivots(h1, left=2, right=2, lookback=40))
    zones.extend(_swing_pivots(m15, left=2, right=2, lookback=35))
    zones.extend(_round_levels(symbol, price))
    return sorted({round(z, 5) for z in zones if z > 0})


def _frame_atr(df: pd.DataFrame, period: int = 14) -> float:
    return _shared_frame_atr(df, period=period, fallback_to_range=True)


def is_m5_accumulating(m5: pd.DataFrame | None) -> tuple[bool, str]:
    """Detecta acumulación o indecisión en las últimas 5 velas M5."""
    if m5 is None or len(m5) < 6:
        return False, ""
    recent = m5.tail(5)
    opens = recent["open"].astype(float).to_numpy()
    closes = recent["close"].astype(float).to_numpy()
    highs = recent["high"].astype(float).to_numpy()
    lows = recent["low"].astype(float).to_numpy()

    atr_m5 = _frame_atr(m5)
    signs = [1 if c > o else (-1 if c < o else 0) for o, c in zip(opens, closes)]
    flips = sum(
        1 for a, b in zip(signs[:-1], signs[1:]) if a != 0 and b != 0 and a != b
    )
    bodies = np.abs(closes - opens)
    ranges = np.maximum(highs - lows, 1e-9)
    small_bodies = int(np.sum((bodies / ranges) < 0.40))
    total_span = float(highs.max() - lows.min())

    if flips >= 3 and small_bodies >= 2:
        return True, f"M5 en indecisión/acumulación ({flips} cambios de color en 5 velas)"
    if atr_m5 > 0 and total_span < atr_m5 * 1.6 and small_bodies >= 3:
        return True, "M5 en acumulación estrecha (rango comprimido con cuerpos débiles)"
    return False, ""


def _evaluate_tf_bos_retest(
    tf_df: pd.DataFrame,
    tf_label: str,
    zones: list[float],
    entry_price: float,
    minimum_stop: float,
    max_stop_distance: float,
    rr_target: float = 3.0,
    allowed_direction: str | None = None,
) -> ZoneBosRetestSetup | None:
    if tf_df is None or len(tf_df) < 12 or not zones:
        return None

    atr = _frame_atr(tf_df)
    if atr <= 0:
        return None

    tail = tf_df.tail(14).reset_index(drop=True)
    # Estructura previa (velas 0..len-6), impulso BOS (velas len-5..len-2), confirmación (última cerrada len-1)
    prior = tail.iloc[:-5]
    bos_window = tail.iloc[-5:-1]
    confirm = tail.iloc[-1]

    prior_high = float(prior["high"].max())
    prior_low = float(prior["low"].min())

    c_open = float(confirm["open"])
    c_close = float(confirm["close"])
    c_high = float(confirm["high"])
    c_low = float(confirm["low"])
    c_range = max(c_high - c_low, 1e-9)
    c_body = abs(c_close - c_open)
    c_body_ratio = c_body / c_range
    upper_wick_ratio = (c_high - max(c_open, c_close)) / c_range
    lower_wick_ratio = (min(c_open, c_close) - c_low) / c_range

    zone_tol = atr * 1.25
    retest_tol = max(atr * 0.70, entry_price * 0.0006)
    sl_buffer = max(atr * 0.35, entry_price * 0.00025)
    max_late_distance = max(atr * 1.8, retest_tol * 2.0)
    ema20 = float(tf_df["close"].astype(float).ewm(span=min(20, len(tf_df)), adjust=False).mean().iloc[-1])
    max_ema_ext = atr * 1.5

    # --- SHORT: zona importante arriba -> BOS bajista bajo prior_low -> retroceso a prior_low -> rechazo bajista ---
    nearest_res = min(
        (z for z in zones if abs(z - float(tail["high"].max())) <= zone_tol or abs(z - prior_low) <= zone_tol),
        key=lambda z: abs(z - entry_price),
        default=0.0,
    )
    bos_short = bool((bos_window["close"].astype(float) < prior_low).any())
    retest_short = (
        c_high >= prior_low - retest_tol
        and c_close <= prior_low + retest_tol * 0.5
    )
    confirm_short = (c_close < c_open and c_body_ratio >= 0.40) or (
        upper_wick_ratio >= 0.45 and c_close <= c_low + c_range * 0.40
    )
    if (
        (allowed_direction in (None, "SHORT"))
        and nearest_res > 0
        and bos_short
        and retest_short
        and confirm_short
        and entry_price < prior_low + retest_tol * 0.5
        and (prior_low - entry_price) <= max_late_distance
        and (ema20 - entry_price) <= max_ema_ext
    ):
        zone_top = max(float(bos_window["high"].max()), c_high, prior_low)
        stop = max(zone_top + sl_buffer, entry_price + minimum_stop)
        risk = stop - entry_price
        if risk > 0 and risk <= max_stop_distance + 1e-9:
            target = entry_price - rr_target * risk
            if target > 0:
                return ZoneBosRetestSetup(
                    valid=True,
                    direction="SHORT",
                    setup_name=f"zone_bos_retest_{tf_label}_short",
                    score=88.0 if tf_label == "m15" else 84.0,
                    stop_loss_price=stop,
                    take_profit_price=target,
                    zone_level=nearest_res,
                    reason=(
                        f"Zona {nearest_res:.4f} -> BOS bajista {tf_label.upper()} (< {prior_low:.4f}) "
                        f"-> retroceso + confirmación 1:{rr_target:g}"
                    ),
                )

    # --- LONG: zona importante abajo -> BOS alcista sobre prior_high -> retroceso a prior_high -> rechazo alcista ---
    nearest_sup = min(
        (z for z in zones if abs(z - float(tail["low"].min())) <= zone_tol or abs(z - prior_high) <= zone_tol),
        key=lambda z: abs(z - entry_price),
        default=0.0,
    )
    bos_long = bool((bos_window["close"].astype(float) > prior_high).any())
    retest_long = (
        c_low <= prior_high + retest_tol
        and c_close >= prior_high - retest_tol * 0.5
    )
    confirm_long = (c_close > c_open and c_body_ratio >= 0.40) or (
        lower_wick_ratio >= 0.45 and c_close >= c_high - c_range * 0.40
    )
    if (
        (allowed_direction in (None, "LONG"))
        and nearest_sup > 0
        and bos_long
        and retest_long
        and confirm_long
        and entry_price > prior_high - retest_tol * 0.5
        and (entry_price - prior_high) <= max_late_distance
        and (entry_price - ema20) <= max_ema_ext
    ):
        zone_bottom = min(float(bos_window["low"].min()), c_low, prior_high)
        stop = min(zone_bottom - sl_buffer, entry_price - minimum_stop)
        risk = entry_price - stop
        if stop > 0 and risk > 0 and risk <= max_stop_distance + 1e-9:
            target = entry_price + rr_target * risk
            return ZoneBosRetestSetup(
                valid=True,
                direction="LONG",
                setup_name=f"zone_bos_retest_{tf_label}_long",
                score=88.0 if tf_label == "m15" else 84.0,
                stop_loss_price=stop,
                take_profit_price=target,
                zone_level=nearest_sup,
                reason=(
                    f"Zona {nearest_sup:.4f} -> BOS alcista {tf_label.upper()} (> {prior_high:.4f}) "
                    f"-> retroceso + confirmación 1:{rr_target:g}"
                ),
            )

    return None


def _h1_ema20_bias(h1: pd.DataFrame | None) -> str | None:
    if h1 is None or len(h1) < 20:
        return None
    close = float(h1["close"].iloc[-1])
    ema20 = float(h1["ema_20"].iloc[-1]) if "ema_20" in h1.columns else float(h1["close"].astype(float).ewm(span=20, adjust=False).mean().iloc[-1])
    if close > ema20:
        return "LONG"
    if close < ema20:
        return "SHORT"
    return None


def detect_zone_bos_retest_setup(
    h1: pd.DataFrame | None,
    m15: pd.DataFrame | None,
    m5: pd.DataFrame | None,
    row: pd.Series,
    context: dict[str, Any],
    symbol: str,
    minimum_stop: float,
    max_stop_distance: float,
) -> ZoneBosRetestSetup:
    price = float(row.get("close", 0.0) or 0.0)
    if price <= 0:
        return ZoneBosRetestSetup(False, reason="Precio inválido para análisis de zona.")

    accumulating, accum_reason = is_m5_accumulating(m5)
    if accumulating:
        return ZoneBosRetestSetup(False, reason=accum_reason)

    zones = find_important_zones(h1, m15, context, symbol, price)
    if not zones:
        return ZoneBosRetestSetup(False, reason="Sin zonas importantes detectadas.")

    regime_str = str(context.get("market_regime", "") or "").upper()
    chop_regime = regime_str == "RANGING_CHOP"

    sym_upper = symbol.upper()
    rr_target = 2.0 if "BTC" in sym_upper else 3.0
    allowed_direction = _h1_ema20_bias(h1)

    for tf_label, tf_df in (("m15", m15), ("m5", m5)):
        setup = _evaluate_tf_bos_retest(
            tf_df,
            tf_label,
            zones,
            price,
            minimum_stop,
            max_stop_distance,
            rr_target=rr_target,
            allowed_direction=allowed_direction,
        )
        if setup is not None and setup.valid:
            return setup

    momentum = _detect_momentum_breakout(
        h1, m5, price, minimum_stop, max_stop_distance, chop_regime,
    )
    if momentum is not None:
        return momentum

    return ZoneBosRetestSetup(
        False,
        reason="Esperando llegada a zona importante + BOS + retroceso con confirmación en M5/M15.",
    )


def _detect_momentum_breakout(
    h1: pd.DataFrame | None,
    m5: pd.DataFrame | None,
    price: float,
    minimum_stop: float,
    max_stop_distance: float,
    chop_regime: bool,
) -> ZoneBosRetestSetup | None:
    """Entrada por impulso: vela M5 de cuerpo fuerte que rompe el extremo reciente
    en la dirección del sesgo H1. Pensada para no perder rupturas cuando el precio
    no devuelve a una zona con retroceso."""
    if m5 is None or len(m5) < 8:
        return None
    direction = _h1_ema20_bias(h1)
    if direction not in ("LONG", "SHORT"):
        return None

    tail = m5.tail(6)
    confirm = tail.iloc[-1]
    prior = tail.iloc[:-1]
    c_open = float(confirm["open"])
    c_close = float(confirm["close"])
    c_high = float(confirm["high"])
    c_low = float(confirm["low"])
    body = abs(c_close - c_open)
    atr = _frame_atr(m5)
    if atr <= 0 or body < atr * 0.8:
        return None

    prior_high = float(prior["high"].max())
    prior_low = float(prior["low"].min())
    if direction == "LONG":
        if not (c_close > c_open and c_close > prior_high):
            return None
    else:
        if not (c_close < c_open and c_close < prior_low):
            return None

    # Confirmación de volumen cuando la columna existe
    vol_col = None
    for candidate in ("volume", "tick_volume", "real_volume"):
        if candidate in m5.columns:
            vol_col = candidate
            break
    if vol_col is not None:
        avg_vol = float(m5[vol_col].tail(20).mean())
        cur_vol = float(confirm.get(vol_col, 0.0) or 0.0)
        if avg_vol > 0 and cur_vol < avg_vol * 1.05:
            return None

    # No perseguir el movimiento si ya quedó muy extendido del EMA20 M5
    ema20 = float(m5["close"].astype(float).ewm(span=min(20, len(m5)), adjust=False).mean().iloc[-1])
    max_extension = atr * (2.0 if chop_regime else 3.0)
    if direction == "LONG" and (price - ema20) > max_extension:
        return None
    if direction == "SHORT" and (ema20 - price) > max_extension:
        return None

    buffer = max(atr * 0.3, price * 0.0002)
    sign = 1 if direction == "LONG" else -1
    if direction == "LONG":
        stop = c_low - buffer
        if price - stop < minimum_stop:
            stop = price - minimum_stop
        risk = price - stop
        if risk <= 0 or risk > max_stop_distance + 1e-9:
            return None
        target = price + 2.2 * risk
    else:
        stop = c_high + buffer
        if stop - price < minimum_stop:
            stop = price + minimum_stop
        risk = stop - price
        if risk <= 0 or risk > max_stop_distance + 1e-9:
            return None
        target = price - 2.2 * risk
    if target <= 0:
        return None

    return ZoneBosRetestSetup(
        valid=True,
        direction=direction,
        setup_name=f"momentum_breakout_{direction.lower()}",
        score=74.0,
        stop_loss_price=stop,
        take_profit_price=target,
        reason=(
            f"Ruptura por impulso M5 en dirección H1 ({direction}): "
            f"cuerpo {body:.5f} >= 0.8*ATR, cierre fuera del rango previo."
        ),
    )
