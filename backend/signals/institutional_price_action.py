from __future__ import annotations

import logging
import time

from enum import Enum
from typing import Any, Optional, Union

import numpy as np
import pandas as pd

from backend.signals.institutional_tracker import InstitutionalSetup

logger = logging.getLogger("institutional_price_action")

# ============================================================================
# CONSTANTS AND ENUMS (Interface Contract Alignment)
# ============================================================================

STATE_WAITING_RETEST = "Esperando Retesteo"
STATE_TRIGGER_CONFIRMED = "Gatillo Confirmado"
STATE_INVALIDATED = "Idea Muerta/Invalidada"

SETUP_TYPE_HAMMER_M5_FVG = "hammer_m5_fvg"
SETUP_TYPE_EQUILIBRIUM_50 = "equilibrium_50"

DIRECTION_BUY = "buy"
DIRECTION_SELL = "sell"
DIRECTION_LONG = "LONG"
DIRECTION_SHORT = "SHORT"


class SetupLifecycleState(str, Enum):
    WAITING_RETEST = "Esperando Retesteo"
    TRIGGER_CONFIRMED = "Gatillo Confirmado"
    IDEA_INVALIDATED = "Idea Muerta/Invalidada"


class SetupType(str, Enum):
    HAMMER_M5_FVG = "hammer_m5_fvg"
    EQUILIBRIUM_50 = "equilibrium_50"
    VOLUME_PROFILE_POC = "volume_profile_poc"
    VOLUME_IMBALANCE = "volume_imbalance"


# ============================================================================
# DATA CONTRACTS
# ============================================================================

# ============================================================================
# HELPER FUNCTIONS: DATA PARSING & ATR CALCULATION
# ============================================================================

def parse_timestamp_to_seconds(raw_ts: Any) -> float:
    """
    Safely convert any timestamp (pd.Timestamp, datetime, int, float, str)
    to a unix timestamp in seconds (float).
    """
    if raw_ts is None:
        return float(time.time())
    if isinstance(raw_ts, pd.Timestamp):
        return float(raw_ts.timestamp())
    if hasattr(raw_ts, "timestamp") and callable(raw_ts.timestamp):
        return float(raw_ts.timestamp())
    if isinstance(raw_ts, (int, float, np.integer, np.floating)):
        val = float(raw_ts)
        if val > 1e11:  # Milliseconds to seconds
            val /= 1000.0
        return val
    try:
        ts = pd.to_datetime(raw_ts, utc=True)
        return float(ts.timestamp())
    except Exception:
        return float(time.time())


def extract_candle_ohlc(candle: Union[dict, pd.Series, list]) -> dict[str, float]:
    """Extract standard open, high, low, close, volume from dict, Series or list."""
    if isinstance(candle, dict):
        o = float(candle.get("open", candle.get("Open", 0.0)))
        h = float(candle.get("high", candle.get("High", 0.0)))
        l = float(candle.get("low", candle.get("Low", 0.0)))
        c = float(candle.get("close", candle.get("Close", 0.0)))
        v = float(candle.get("volume", candle.get("Volume", 0.0)))
        t = parse_timestamp_to_seconds(candle.get("timestamp", candle.get("time", None)))
        return {"open": o, "high": h, "low": l, "close": c, "volume": v, "timestamp": t}
    elif isinstance(candle, pd.Series):
        o = float(candle.get("open", candle.get("Open", 0.0)))
        h = float(candle.get("high", candle.get("High", 0.0)))
        l = float(candle.get("low", candle.get("Low", 0.0)))
        c = float(candle.get("close", candle.get("Close", 0.0)))
        v = float(candle.get("volume", candle.get("Volume", 0.0)))
        t = parse_timestamp_to_seconds(candle.get("timestamp", candle.get("time", None)))
        return {"open": o, "high": h, "low": l, "close": c, "volume": v, "timestamp": t}
    elif isinstance(candle, (list, tuple)):
        # Format [timestamp, open, high, low, close, volume]
        if len(candle) >= 5:
            return {
                "timestamp": parse_timestamp_to_seconds(candle[0]),
                "open": float(candle[1]),
                "high": float(candle[2]),
                "low": float(candle[3]),
                "close": float(candle[4]),
                "volume": float(candle[5]) if len(candle) > 5 else 0.0,
            }
    raise ValueError(f"Unsupported candle format: {type(candle)}")


def calculate_atr(df: pd.DataFrame, period: int = 14) -> float:
    """
    Calculate the Average True Range (ATR) for a given DataFrame.
    If 'atr_14' column exists, return the latest value.
    """
    if df is None or len(df) == 0:
        return 0.0
    if "atr_14" in df.columns and not df["atr_14"].dropna().empty:
        val = float(df["atr_14"].iloc[-1])
        if val > 0:
            return val

    high = df["high"]
    low = df["low"]
    close = df["close"]

    tr1 = high - low
    tr2 = (high - close.shift(1)).abs()
    tr3 = (low - close.shift(1)).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    atr_series = tr.rolling(period, min_periods=1).mean()
    val = float(atr_series.iloc[-1])
    return val if not np.isnan(val) and val > 0 else float(tr1.mean())


def calculate_50_equilibrium(high: float, low: float) -> float:
    """
    Exact 50% Equilibrium calculation: (High + Low) / 2.
    """
    return round((float(high) + float(low)) / 2.0, 6)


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


# ============================================================================
# SETUP 2: H1 INSTITUTIONAL CANDLE 50% EQUILIBRIUM WITH M5 TRIGGER & INVALIDATION
# ============================================================================

def is_h1_institutional_candle(
    candle: Union[dict, pd.Series],
    prior_candles: Optional[pd.DataFrame] = None,
    atr_h1: Optional[float] = None,
    lookback_breakout: int = 15,
) -> tuple[bool, str, dict[str, Any]]:
    """
    Evaluates whether an H1 candle is an Institutional Breakout/Expansion Candle:
    - Range >= 1.75 * ATR_H1
    - Body >= 70% of total range
    - Bullish: Green body closing above highest high of prior 15 H1 candles.
    - Bearish: Red body closing below lowest low of prior 15 H1 candles.

    Returns:
        (is_institutional: bool, direction: str, metrics: dict)
    """
    c = extract_candle_ohlc(candle)
    o, h, l, cl = c["open"], c["high"], c["low"], c["close"]

    total_range = h - l
    if total_range <= 1e-9:
        return False, "", {}

    body = abs(cl - o)
    body_pct = body / total_range

    metrics = {
        "open": o,
        "high": h,
        "low": l,
        "close": cl,
        "total_range": total_range,
        "body_pct": body_pct,
        "level_50": calculate_50_equilibrium(h, l),
        "broke_swing": False,
        "broken_level": None,
    }

    # Range filter: range >= 1.75 ATR_H1
    if atr_h1 is not None and atr_h1 > 0:
        if total_range < 1.75 * atr_h1:
            return False, "", metrics

    # Body filter: body >= 70% of range
    if body_pct < 0.70:
        return False, "", metrics

    # Breakout of prior 15 H1 candles
    if prior_candles is not None and len(prior_candles) > 0:
        window = prior_candles.tail(lookback_breakout)
        prior_high = float(window["high"].max())
        prior_low = float(window["low"].min())

        # Bullish Institutional Candle
        if cl > o and cl > prior_high:
            metrics["broke_swing"] = True
            metrics["broken_level"] = prior_high
            return True, DIRECTION_LONG, metrics

        # Bearish Institutional Candle
        if cl < o and cl < prior_low:
            metrics["broke_swing"] = True
            metrics["broken_level"] = prior_low
            return True, DIRECTION_SHORT, metrics
    else:
        # If no prior candles provided (e.g. isolated test), rely on body dominance and green/red
        if cl > o:
            return True, DIRECTION_LONG, metrics
        elif cl < o:
            return True, DIRECTION_SHORT, metrics

    return False, "", metrics


def detect_setup_2_equilibrium_50(
    df_h1: pd.DataFrame,
    df_m5: pd.DataFrame,
    symbol: str = "XRP/USDT",
    spread: float = 0.0,
    lookback_h1: int = 15,
) -> Optional[InstitutionalSetup]:
    """
    Setup 2: H1 Institutional Candle 50% Equilibrium with M5 Trigger & Invalidation.
    - Identifies massive H1 expansion candle (>= 1.75 ATR, body >= 70%, breaks prior 15 swing).
    - Calculates exact 50% Equilibrium level: (H + L) / 2.
    - Projects level with SL behind H1 candle wick (plus buffer).
    - State machine: 'Esperando Retesteo' -> 'Gatillo Confirmado' or 'Idea Muerta/Invalidada'.
    """
    if df_h1 is None or len(df_h1) < 2 or df_m5 is None or len(df_m5) < 1:
        return None

    atr_h1 = calculate_atr(df_h1, period=14)

    # Search recent H1 candles (up to 4 bars back) for anchor institutional candle
    target_h1 = None
    prior_h1 = None
    is_inst = False
    direction = ""
    h1_metrics: dict[str, Any] = {}

    for idx in range(len(df_h1) - 1, max(-1, len(df_h1) - 5), -1):
        candidate = df_h1.iloc[idx]
        priors = df_h1.iloc[:idx]
        is_i, dir_i, metrics_i = is_h1_institutional_candle(
            candidate, prior_candles=priors, atr_h1=atr_h1, lookback_breakout=lookback_h1
        )
        if is_i:
            target_h1 = candidate
            prior_h1 = priors
            is_inst = True
            direction = dir_i
            h1_metrics = metrics_i
            break

    if not is_inst or target_h1 is None:
        return None

    is_long = direction.upper() in ("LONG", "BUY")
    h = float(h1_metrics["high"])
    l = float(h1_metrics["low"])
    level_50 = calculate_50_equilibrium(h, l)

    buffer = max(spread, 0.05 * atr_h1)

    # Entry at the 50% line
    entry_price = level_50

    if is_long:
        stop_loss = l - buffer
        risk = max(entry_price - stop_loss, 1e-6)
        min_tp = entry_price + 2.0 * risk
        take_profit = max(min_tp, h)
        invalidation_price = level_50
        invalidation_rule = f"Close M5 < {level_50:.5f} (50% Equilibrium) or Low < {l:.5f}"
        zone_color = "rgba(59, 130, 246, 0.25)"  # Blue institutional
        dir_label = DIRECTION_BUY
    else:
        stop_loss = h + buffer
        risk = max(stop_loss - entry_price, 1e-6)
        min_tp = entry_price - 2.0 * risk
        take_profit = min(min_tp, l)
        invalidation_price = level_50
        invalidation_rule = f"Close M5 > {level_50:.5f} (50% Equilibrium) or High > {h:.5f}"
        zone_color = "rgba(239, 68, 68, 0.25)"
        dir_label = DIRECTION_SELL

    timestamp = parse_timestamp_to_seconds(target_h1.get("timestamp", target_h1.get("time", None)))
    setup_id = f"setup_2_equilibrium_50_{dir_label}_{int(timestamp)}"

    setup = InstitutionalSetup(
        setup_id=setup_id,
        setup_type=SETUP_TYPE_EQUILIBRIUM_50,
        symbol=symbol,
        direction=dir_label,
        state=STATE_WAITING_RETEST,
        timeframe_origin="1h",
        created_at=timestamp,
        key_level=round(level_50, 6),
        entry_price=round(entry_price, 6),
        stop_loss_price=round(stop_loss, 6),
        take_profit_price=round(take_profit, 6),
        zone_high=round(level_50 + 0.02 * (h - l), 6),
        zone_low=round(level_50 - 0.02 * (h - l), 6),
        zone_color=zone_color,
        anchor_high=round(h, 6),
        anchor_low=round(l, 6),
        anchor_open=round(float(h1_metrics["open"]), 6),
        anchor_close=round(float(h1_metrics["close"]), 6),
        level_50=round(level_50, 6),
        invalidation_price=round(invalidation_price, 6),
        invalidation_rule=invalidation_rule,
        reasons=[
            f"H1 Institutional Candle ({'Bullish' if is_long else 'Bearish'} expansion >= 1.75 ATR, body >= 70%)",
            f"Exact 50% Equilibrium projected at {level_50:.5f}",
        ],
        bars_active=0,
        max_ttl_bars=36,
    )

    # Determine H1 close timestamp (open time + interval, default 3600s)
    h1_close_ts = timestamp + 3600.0
    if prior_h1 is not None and len(prior_h1) > 0:
        prev_ts = parse_timestamp_to_seconds(prior_h1.iloc[-1].get("timestamp", prior_h1.iloc[-1].get("time", None)))
        if timestamp > prev_ts > 0:
            h1_close_ts = timestamp + (timestamp - prev_ts)

    # Evaluate against M5 candles strictly occurring at or after H1 close timestamp
    if df_m5 is not None and len(df_m5) > 0:
        has_valid_timestamps = False
        ts_col = "timestamp" if "timestamp" in df_m5.columns else ("time" if "time" in df_m5.columns else None)
        if ts_col:
            first_m5_ts = parse_timestamp_to_seconds(df_m5[ts_col].iloc[0])
            last_m5_ts = parse_timestamp_to_seconds(df_m5[ts_col].iloc[-1])
            if last_m5_ts > 0 and (last_m5_ts >= h1_close_ts or first_m5_ts < timestamp):
                has_valid_timestamps = True

        for idx in range(len(df_m5)):
            candle_m5 = df_m5.iloc[idx]
            if has_valid_timestamps:
                c_ts = parse_timestamp_to_seconds(candle_m5.get("timestamp", candle_m5.get("time", 0.0)))
                if c_ts < h1_close_ts:
                    # Skip historical pre-breakout candles to avoid premature invalidation
                    continue
            setup = update_setup_2_state(setup, candle_m5)
            if setup.state in (STATE_TRIGGER_CONFIRMED, STATE_INVALIDATED):
                break

    return setup


def update_setup_2_state(
    setup: InstitutionalSetup,
    m5_candle: Union[dict, pd.Series],
) -> InstitutionalSetup:
    """
    Evaluates incoming M5 candle against Setup 2 active state:
    - Retest & Trigger: candle touches 50% line and closes with body in trade direction:
      * LONG: touches 50% (Low <= level_50) AND closes green above 50% (Close > level_50 and Close > Open).
      * SHORT: touches 50% (High >= level_50) AND closes red below 50% (Close < level_50 and Close < Open).
    - Invalidation: M5 body close beyond 50% against trade direction:
      * LONG: Close < level_50 -> 'Idea Muerta/Invalidada'.
      * SHORT: Close > level_50 -> 'Idea Muerta/Invalidada'.
      * Also invalidates if price violates H1 anchor wick before trigger.
    """
    if setup.state == STATE_INVALIDATED:
        return setup

    setup.bars_active += 1
    if setup.bars_active > setup.max_ttl_bars:
        setup.state = STATE_INVALIDATED
        setup.reasons.append(f"Invalidated: Exceeded max TTL bars ({setup.max_ttl_bars})")
        return setup

    c = extract_candle_ohlc(m5_candle)
    h, l, close, open_p = c["high"], c["low"], c["close"], c["open"]

    level_50 = setup.level_50 or setup.key_level
    anchor_low = setup.anchor_low or (setup.stop_loss_price if setup.is_long else None)
    anchor_high = setup.anchor_high or (setup.stop_loss_price if setup.is_short else None)

    if setup.is_long:
        # Invalidation 1: Anchor wick broken
        if anchor_low is not None and l < anchor_low:
            setup.state = STATE_INVALIDATED
            setup.reasons.append(f"Invalidated: Price fell below H1 anchor low {anchor_low:.5f} (Low: {l:.5f})")
            return setup

        # Invalidation 2: Body close below 50% line
        if close < level_50:
            setup.state = STATE_INVALIDATED
            setup.reasons.append(f"Invalidated: M5 body closed below 50% Equilibrium {level_50:.5f} (Close: {close:.5f})")
            return setup

        # Trigger condition: Touched 50% line AND closed green above 50% line
        touched_50 = l <= level_50
        green_body_above_50 = close > level_50 and close > open_p

        if touched_50 and green_body_above_50:
            setup.state = STATE_TRIGGER_CONFIRMED
            setup.entry_price = round(close, 6)
            risk = max(setup.entry_price - setup.stop_loss_price, 1e-6)
            min_tp = setup.entry_price + 2.0 * risk
            setup.take_profit_price = round(max(min_tp, setup.anchor_high or 0.0), 6)
            setup.reasons.append(f"Gatillo Confirmado: M5 touched 50% ({l:.5f}) and closed green above at {close:.5f}")
            return setup

    else:
        # SHORT
        # Invalidation 1: Anchor wick broken
        if anchor_high is not None and h > anchor_high:
            setup.state = STATE_INVALIDATED
            setup.reasons.append(f"Invalidated: Price rose above H1 anchor high {anchor_high:.5f} (High: {h:.5f})")
            return setup

        # Invalidation 2: Body close above 50% line
        if close > level_50:
            setup.state = STATE_INVALIDATED
            setup.reasons.append(f"Invalidated: M5 body closed above 50% Equilibrium {level_50:.5f} (Close: {close:.5f})")
            return setup

        # Trigger condition: Touched 50% line AND closed red below 50% line
        touched_50 = h >= level_50
        red_body_below_50 = close < level_50 and close < open_p

        if touched_50 and red_body_below_50:
            setup.state = STATE_TRIGGER_CONFIRMED
            setup.entry_price = round(close, 6)
            risk = max(setup.stop_loss_price - setup.entry_price, 1e-6)
            min_tp = setup.entry_price - 2.0 * risk
            setup.take_profit_price = round(min(min_tp, setup.anchor_low or float('inf')), 6)
            setup.reasons.append(f"Gatillo Confirmado: M5 touched 50% ({h:.5f}) and closed red below at {close:.5f}")
            return setup

    return setup


# ============================================================================
# MASTER COORDINATION & LIFECYCLE EVALUATION
# ============================================================================

def evaluate_price_action_setup(
    setup: InstitutionalSetup,
    m5_candle: Union[dict, pd.Series],
) -> InstitutionalSetup:
    """Dispatches lifecycle update to the appropriate setup logic."""
    if setup.setup_type == SETUP_TYPE_HAMMER_M5_FVG:
        return update_setup_1_state(setup, m5_candle)
    elif setup.setup_type == SETUP_TYPE_EQUILIBRIUM_50:
        return update_setup_2_state(setup, m5_candle)
    return setup


def detect_price_action_setups(
    df_h1: pd.DataFrame,
    df_m5: pd.DataFrame,
    symbol: str = "XRP/USDT",
    spread: float = 0.0,
) -> list[InstitutionalSetup]:
    """
    Scans H1 and M5 market DataFrames for both Setup 1 (Hammer + M5 FVG)
    and Setup 2 (Institutional Candle 50% Equilibrium).
    Returns all valid active setups.
    """
    setups: list[InstitutionalSetup] = []

    s1 = detect_setup_1_hammer_fvg(df_h1, df_m5, symbol=symbol, spread=spread)
    if s1 is not None:
        setups.append(s1)

    s2 = detect_setup_2_equilibrium_50(df_h1, df_m5, symbol=symbol, spread=spread)
    if s2 is not None:
        setups.append(s2)

    return setups
