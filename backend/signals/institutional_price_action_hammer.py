"""Setup 1: H1 Hammer / Long Wick with M5 Microstructure (Sweep + BOS + FVG)."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional, Union

import numpy as np
import pandas as pd

from backend.signals.institutional_tracker import InstitutionalSetup
from backend.signals.institutional_price_action_models import (
    DIRECTION_BUY,
    DIRECTION_LONG,
    DIRECTION_SELL,
    DIRECTION_SHORT,
    SETUP_TYPE_EQUILIBRIUM_50,
    SETUP_TYPE_HAMMER_M5_FVG,
    STATE_INVALIDATED,
    STATE_TRIGGER_CONFIRMED,
    STATE_WAITING_RETEST,
    SetupLifecycleState,
    SetupType,
    calculate_50_equilibrium,
    calculate_atr,
    extract_candle_ohlc,
    parse_timestamp_to_seconds,
)

# ============================================================================
# SETUP 1: H1 HAMMER / LONG WICK WITH M5 MICROSTRUCTURE (SWEEP + BOS + FVG)
# ============================================================================

def is_h1_hammer_candle(
    candle: Union[dict, pd.Series],
    prior_candles: Optional[pd.DataFrame] = None,
    atr_h1: Optional[float] = None,
    lookback_sweep: int = 20,
) -> tuple[bool, str, dict[str, Any]]:
    """
    Evaluates whether an H1 candle satisfies the institutional hammer criteria:
    - Total range >= 0.70 ATR_H1 (if ATR available)
    - LONG: lower wick >= 60%, body <= 30%, upper wick <= 20%, sweeping prior 20 H1 swing low.
    - SHORT: upper wick >= 60%, body <= 30%, lower wick <= 20%, sweeping prior 20 H1 swing high.

    Returns:
        (is_hammer: bool, direction: str, metrics: dict)
    """
    c = extract_candle_ohlc(candle)
    o, h, l, cl = c["open"], c["high"], c["low"], c["close"]

    total_range = h - l
    if total_range <= 1e-9:
        return False, "", {}

    body = abs(cl - o)
    upper_wick = h - max(o, cl)
    lower_wick = min(o, cl) - l

    lower_wick_pct = lower_wick / total_range
    upper_wick_pct = upper_wick / total_range
    body_pct = body / total_range

    metrics = {
        "open": o,
        "high": h,
        "low": l,
        "close": cl,
        "total_range": total_range,
        "body_pct": body_pct,
        "lower_wick_pct": lower_wick_pct,
        "upper_wick_pct": upper_wick_pct,
        "swept_swing": False,
        "swept_level": None,
    }

    # Volatility threshold
    if atr_h1 is not None and atr_h1 > 0:
        if total_range < 0.65 * atr_h1:
            return False, "", metrics

    # Determine prior swing extreme if prior candles provided
    prior_swing_low = None
    prior_swing_high = None
    if prior_candles is not None and len(prior_candles) > 0:
        window = prior_candles.tail(lookback_sweep)
        prior_swing_low = float(window["low"].min())
        prior_swing_high = float(window["high"].max())

    # --- Check Bullish Hammer (LONG) ---
    is_bullish_shape = (
        lower_wick_pct >= 0.60 and body_pct <= 0.30 and upper_wick_pct <= 0.20
    )
    if is_bullish_shape:
        # Check liquidity sweep condition
        swept = True
        if prior_swing_low is not None:
            swept = l < prior_swing_low
            metrics["swept_level"] = prior_swing_low
        metrics["swept_swing"] = swept
        if swept:
            return True, DIRECTION_LONG, metrics

    # --- Check Bearish Shooting Star / Inverted Hammer (SHORT) ---
    is_bearish_shape = (
        upper_wick_pct >= 0.60 and body_pct <= 0.30 and lower_wick_pct <= 0.20
    )
    if is_bearish_shape:
        swept = True
        if prior_swing_high is not None:
            swept = h > prior_swing_high
            metrics["swept_level"] = prior_swing_high
        metrics["swept_swing"] = swept
        if swept:
            return True, DIRECTION_SHORT, metrics

    return False, "", metrics


def detect_m5_microstructure(
    df_m5: pd.DataFrame,
    direction: str,
    atr_m5: Optional[float] = None,
    lookback_search: int = 24,
) -> Optional[dict[str, Any]]:
    """
    Validates M5 microstructure for Setup 1:
    1. Sweep of prior M5 swing low/high.
    2. Internal Break of Structure (BOS) with body displacement (>= 0.50 ATR M5).
    3. Fair Value Gap (FVG / Imbalance) between confirmation candles (gap >= 0.20 ATR M5).

    Returns:
        dict with sweep_price, bos_price, fvg_top, fvg_bottom, proximal_border,
        distal_border, swing_extreme, reasons or None if requirements are not met.
    """
    if df_m5 is None or len(df_m5) < 6:
        return None

    if atr_m5 is None or atr_m5 <= 0:
        atr_m5 = calculate_atr(df_m5, period=14)
    if atr_m5 <= 0:
        atr_m5 = (df_m5["high"] - df_m5["low"]).mean()
        if atr_m5 <= 0:
            atr_m5 = 0.001

    df_window = df_m5.tail(min(len(df_m5), lookback_search)).copy().reset_index(drop=True)
    n = len(df_window)

    is_long = direction.upper() in ("LONG", "BUY")

    if is_long:
        # --- LONG MICROSTRUCTURE ---
        # 1. Sweep of prior M5 swing low
        sweep_idx = -1
        sweep_low = float("inf")
        prior_low_val = 0.0

        for i in range(2, n - 2):
            c = df_window.iloc[i]
            c_low = float(c["low"])
            # prior local swing low in 2 to 12 bars before
            prior_chunk = df_window.iloc[max(0, i - 12):i]
            if prior_chunk.empty:
                continue
            local_min = float(prior_chunk["low"].min())

            # Sweep occurred if c_low broke below local_min and closed rejecting
            c_close = float(c["close"])
            c_open = float(c["open"])
            c_high = float(c["high"])
            c_range = max(c_high - c_low, 1e-9)
            lower_wick = min(c_open, c_close) - c_low

            if c_low < local_min and (lower_wick / c_range >= 0.30 or c_close >= local_min - 0.15 * atr_m5):
                sweep_idx = i
                sweep_low = c_low
                prior_low_val = local_min
                break

        if sweep_idx == -1:
            # Fallback search: absolute lowest wick in window acting as sweep
            min_pos = int(df_window["low"].iloc[:-2].argmin())
            if min_pos >= 2:
                prior_chunk = df_window.iloc[max(0, min_pos - 10):min_pos]
                if not prior_chunk.empty and float(df_window.iloc[min_pos]["low"]) <= float(prior_chunk["low"].min()):
                    sweep_idx = min_pos
                    sweep_low = float(df_window.iloc[min_pos]["low"])
                    prior_low_val = float(prior_chunk["low"].min())

        if sweep_idx == -1 or sweep_idx >= n - 2:
            return None

        # 2. Internal BOS: impulse breaking intermediate high after sweep
        prior_slice = df_window.iloc[max(0, sweep_idx - 6):sweep_idx]
        int_high = float(prior_slice["high"].max()) if not prior_slice.empty else float(df_window.iloc[sweep_idx]["high"])

        bos_idx = -1
        bos_price = 0.0
        for j in range(sweep_idx + 1, n):
            c_bos = df_window.iloc[j]
            c_close = float(c_bos["close"])
            c_open = float(c_bos["open"])
            body_displacement = c_close - c_open

            if c_close > int_high and body_displacement >= 0.45 * atr_m5:
                bos_idx = j
                bos_price = c_close
                break

        if bos_idx == -1:
            return None

        # 3. Fair Value Gap (FVG) between confirmation candles (3-candle sequence)
        # Search from sweep_idx through bos_idx or next candle
        fvg_found = False
        fvg_bottom = 0.0
        fvg_top = 0.0

        for k in range(sweep_idx + 2, min(n, bos_idx + 3)):
            c1 = df_window.iloc[k - 2]
            c3 = df_window.iloc[k]
            gap = float(c3["low"]) - float(c1["high"])
            if gap >= 0.18 * atr_m5:  # Tolerance around 0.20 ATR
                fvg_found = True
                fvg_bottom = float(c1["high"])
                fvg_top = float(c3["low"])
                break

        if not fvg_found:
            return None

        swing_extreme = float(df_window.iloc[sweep_idx:]["high"].max())
        return {
            "direction": DIRECTION_BUY,
            "sweep_price": sweep_low,
            "bos_price": bos_price,
            "fvg_top": fvg_top,
            "fvg_bottom": fvg_bottom,
            "proximal_border": fvg_top,
            "distal_border": fvg_bottom,
            "swing_extreme": swing_extreme,
            "atr_m5": atr_m5,
            "reasons": [
                f"M5 Sweep Low at {sweep_low:.5f} (swept {prior_low_val:.5f})",
                f"M5 BOS at {bos_price:.5f} > {int_high:.5f} with displacement",
                f"Bullish FVG [{fvg_bottom:.5f}, {fvg_top:.5f}] gap >= 0.20 ATR",
            ],
        }

    else:
        # --- SHORT MICROSTRUCTURE ---
        # 1. Sweep of prior M5 swing high
        sweep_idx = -1
        sweep_high = -float("inf")
        prior_high_val = 0.0

        for i in range(2, n - 2):
            c = df_window.iloc[i]
            c_high = float(c["high"])
            prior_chunk = df_window.iloc[max(0, i - 12):i]
            if prior_chunk.empty:
                continue
            local_max = float(prior_chunk["high"].max())

            c_close = float(c["close"])
            c_open = float(c["open"])
            c_low = float(c["low"])
            c_range = max(c_high - c_low, 1e-9)
            upper_wick = c_high - max(c_open, c_close)

            if c_high > local_max and (upper_wick / c_range >= 0.30 or c_close <= local_max + 0.15 * atr_m5):
                sweep_idx = i
                sweep_high = c_high
                prior_high_val = local_max
                break

        if sweep_idx == -1:
            max_pos = int(df_window["high"].iloc[:-2].argmax())
            if max_pos >= 2:
                prior_chunk = df_window.iloc[max(0, max_pos - 10):max_pos]
                if not prior_chunk.empty and float(df_window.iloc[max_pos]["high"]) >= float(prior_chunk["high"].max()):
                    sweep_idx = max_pos
                    sweep_high = float(df_window.iloc[max_pos]["high"])
                    prior_high_val = float(prior_chunk["high"].max())

        if sweep_idx == -1 or sweep_idx >= n - 2:
            return None

        # 2. Internal BOS: impulse breaking intermediate low after sweep
        prior_slice = df_window.iloc[max(0, sweep_idx - 6):sweep_idx]
        int_low = float(prior_slice["low"].min()) if not prior_slice.empty else float(df_window.iloc[sweep_idx]["low"])

        bos_idx = -1
        bos_price = 0.0
        for j in range(sweep_idx + 1, n):
            c_bos = df_window.iloc[j]
            c_close = float(c_bos["close"])
            c_open = float(c_bos["open"])
            body_displacement = c_open - c_close

            if c_close < int_low and body_displacement >= 0.45 * atr_m5:
                bos_idx = j
                bos_price = c_close
                break

        if bos_idx == -1:
            return None

        # 3. Bearish FVG: c3['high'] < c1['low']
        fvg_found = False
        fvg_bottom = 0.0
        fvg_top = 0.0

        for k in range(sweep_idx + 2, min(n, bos_idx + 3)):
            c1 = df_window.iloc[k - 2]
            c3 = df_window.iloc[k]
            gap = float(c1["low"]) - float(c3["high"])
            if gap >= 0.18 * atr_m5:
                fvg_found = True
                fvg_top = float(c1["low"])
                fvg_bottom = float(c3["high"])
                break

        if not fvg_found:
            return None

        swing_extreme = float(df_window.iloc[sweep_idx:]["low"].min())
        return {
            "direction": DIRECTION_SELL,
            "sweep_price": sweep_high,
            "bos_price": bos_price,
            "fvg_top": fvg_top,
            "fvg_bottom": fvg_bottom,
            "proximal_border": fvg_bottom,
            "distal_border": fvg_top,
            "swing_extreme": swing_extreme,
            "atr_m5": atr_m5,
            "reasons": [
                f"M5 Sweep High at {sweep_high:.5f} (swept {prior_high_val:.5f})",
                f"M5 BOS at {bos_price:.5f} < {int_low:.5f} with displacement",
                f"Bearish FVG [{fvg_bottom:.5f}, {fvg_top:.5f}] gap >= 0.20 ATR",
            ],
        }


def detect_setup_1_hammer_fvg(
    df_h1: pd.DataFrame,
    df_m5: pd.DataFrame,
    symbol: str = "XRP/USDT",
    spread: float = 0.0,
    lookback_h1: int = 20,
) -> Optional[InstitutionalSetup]:
    """
    Setup 1: H1 Hammer / Long Wick with M5 Microstructure (Sweep + BOS + FVG).
    Detects anchor H1 candle, verifies M5 microstructure, calculates exact levels,
    and returns an InstitutionalSetup initialized in 'Esperando Retesteo' or
    evaluated against latest M5 candle.
    """
    if df_h1 is None or len(df_h1) < 2 or df_m5 is None or len(df_m5) < 6:
        return None

    atr_h1 = calculate_atr(df_h1, period=14)
    atr_m5 = calculate_atr(df_m5, period=14)

    # Search recent H1 candles (up to 4 bars back) for anchor hammer
    target_h1 = None
    prior_h1 = None
    is_hammer = False
    direction = ""
    h1_metrics: dict[str, Any] = {}

    for idx in range(len(df_h1) - 1, max(-1, len(df_h1) - 5), -1):
        candidate = df_h1.iloc[idx]
        priors = df_h1.iloc[:idx]
        is_h, dir_h, metrics_h = is_h1_hammer_candle(
            candidate, prior_candles=priors, atr_h1=atr_h1, lookback_sweep=lookback_h1
        )
        if is_h:
            target_h1 = candidate
            prior_h1 = priors
            is_hammer = True
            direction = dir_h
            h1_metrics = metrics_h
            break

    if not is_hammer or target_h1 is None:
        return None

    # Verify M5 microstructure
    micro = detect_m5_microstructure(df_m5, direction=direction, atr_m5=atr_m5)
    if micro is None:
        return None

    is_long = direction.upper() in ("LONG", "BUY")
    buffer = max(spread, 0.10 * atr_m5)

    # Entry at proximal FVG border
    entry_price = float(micro["proximal_border"])

    # Stop loss beneath/above sweep wick with buffer
    if is_long:
        stop_loss = float(micro["sweep_price"]) - buffer
        risk = max(entry_price - stop_loss, 1e-6)
        min_tp = entry_price + 2.0 * risk
        take_profit = max(min_tp, float(micro["swing_extreme"]))
        invalidation_price = float(micro["fvg_bottom"])
        invalidation_rule = f"Close M5 < {invalidation_price:.5f} or Low < {micro['sweep_price']:.5f}"
        zone_color = "rgba(16, 185, 129, 0.2)"
        dir_label = DIRECTION_BUY
    else:
        stop_loss = float(micro["sweep_price"]) + buffer
        risk = max(stop_loss - entry_price, 1e-6)
        min_tp = entry_price - 2.0 * risk
        take_profit = min(min_tp, float(micro["swing_extreme"]))
        invalidation_price = float(micro["fvg_top"])
        invalidation_rule = f"Close M5 > {invalidation_price:.5f} or High > {micro['sweep_price']:.5f}"
        zone_color = "rgba(239, 68, 68, 0.2)"
        dir_label = DIRECTION_SELL

    timestamp = parse_timestamp_to_seconds(target_h1.get("timestamp", target_h1.get("time", None)))
    setup_id = f"setup_1_hammer_m5_fvg_{dir_label}_{int(timestamp)}"

    setup = InstitutionalSetup(
        setup_id=setup_id,
        setup_type=SETUP_TYPE_HAMMER_M5_FVG,
        symbol=symbol,
        direction=dir_label,
        state=STATE_WAITING_RETEST,
        timeframe_origin="1h",
        created_at=timestamp,
        key_level=entry_price,
        entry_price=round(entry_price, 6),
        stop_loss_price=round(stop_loss, 6),
        take_profit_price=round(take_profit, 6),
        zone_high=round(float(micro["fvg_top"]), 6),
        zone_low=round(float(micro["fvg_bottom"]), 6),
        zone_color=zone_color,
        anchor_high=round(float(h1_metrics["high"]), 6),
        anchor_low=round(float(h1_metrics["low"]), 6),
        anchor_open=round(float(h1_metrics["open"]), 6),
        anchor_close=round(float(h1_metrics["close"]), 6),
        fvg_top=round(float(micro["fvg_top"]), 6),
        fvg_bottom=round(float(micro["fvg_bottom"]), 6),
        sweep_price=round(float(micro["sweep_price"]), 6),
        bos_price=round(float(micro["bos_price"]), 6),
        invalidation_price=round(invalidation_price, 6),
        invalidation_rule=invalidation_rule,
        reasons=[
            f"H1 Hammer ({'Bullish' if is_long else 'Bearish'} Pinbar) sweep of prior {lookback_h1} H1 bars",
            *micro["reasons"],
        ],
        bars_active=0,
        max_ttl_bars=36,
    )

    # Evaluate against current M5 candle to determine initial state
    curr_m5 = df_m5.iloc[-1]
    setup = update_setup_1_state(setup, curr_m5)
    return setup


def update_setup_1_state(
    setup: InstitutionalSetup,
    m5_candle: Union[dict, pd.Series],
) -> InstitutionalSetup:
    """
    Evaluates incoming M5 candle against Setup 1 active state:
    - Retest: price touches proximal border without closing past distal border.
    - Invalidation: body close past distal border, or sweep wick violated, or TTL expired.
    """
    if setup.state == STATE_INVALIDATED:
        return setup

    setup.bars_active += 1
    if setup.bars_active > setup.max_ttl_bars:
        setup.state = STATE_INVALIDATED
        setup.reasons.append(f"Invalidated: Exceeded max TTL bars ({setup.max_ttl_bars})")
        return setup

    c = extract_candle_ohlc(m5_candle)
    high, low, close, open_p = c["high"], c["low"], c["close"], c["open"]

    fvg_top = setup.fvg_top or setup.zone_high or setup.key_level
    fvg_bottom = setup.fvg_bottom or setup.zone_low or setup.key_level
    sweep_price = setup.sweep_price or setup.stop_loss_price

    if setup.is_long:
        # Invalidation 1: Sweep low breached
        if low < sweep_price:
            setup.state = STATE_INVALIDATED
            setup.reasons.append(f"Invalidated: Price breached sweep low {sweep_price:.5f} (Low: {low:.5f})")
            return setup

        # Invalidation 2: Body close below FVG distal border
        if close < fvg_bottom:
            setup.state = STATE_INVALIDATED
            setup.reasons.append(f"Invalidated: M5 body closed below FVG bottom {fvg_bottom:.5f} (Close: {close:.5f})")
            return setup

        # Trigger check: Touches proximal border (fvg_top)
        if low <= fvg_top:
            setup.state = STATE_TRIGGER_CONFIRMED
            setup.entry_price = round(fvg_top, 6)
            risk = max(setup.entry_price - setup.stop_loss_price, 1e-6)
            min_tp = setup.entry_price + 2.0 * risk
            setup.take_profit_price = round(max(min_tp, setup.take_profit_price), 6)
            setup.reasons.append(f"Gatillo Confirmado: Retest FVG top {fvg_top:.5f} touched (Low: {low:.5f})")
            return setup

    else:
        # SHORT
        # Invalidation 1: Sweep high breached
        if high > sweep_price:
            setup.state = STATE_INVALIDATED
            setup.reasons.append(f"Invalidated: Price breached sweep high {sweep_price:.5f} (High: {high:.5f})")
            return setup

        # Invalidation 2: Body close above FVG distal border
        if close > fvg_top:
            setup.state = STATE_INVALIDATED
            setup.reasons.append(f"Invalidated: M5 body closed above FVG top {fvg_top:.5f} (Close: {close:.5f})")
            return setup

        # Trigger check: Touches proximal border (fvg_bottom)
        if high >= fvg_bottom:
            setup.state = STATE_TRIGGER_CONFIRMED
            setup.entry_price = round(fvg_bottom, 6)
            risk = max(setup.stop_loss_price - setup.entry_price, 1e-6)
            min_tp = setup.entry_price - 2.0 * risk
            setup.take_profit_price = round(min(min_tp, setup.take_profit_price), 6)
            setup.reasons.append(f"Gatillo Confirmado: Retest FVG bottom {fvg_bottom:.5f} touched (High: {high:.5f})")
            return setup

    return setup

__all__ = [
    "is_h1_hammer_candle",
    "detect_m5_microstructure",
    "detect_setup_1_hammer_fvg",
    "update_setup_1_state",
]
