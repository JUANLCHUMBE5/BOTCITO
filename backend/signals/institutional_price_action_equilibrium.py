"""Setup 2: H1 Institutional Candle 50% Equilibrium with M5 Trigger."""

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

__all__ = [
    "is_h1_institutional_candle",
    "detect_setup_2_equilibrium_50",
    "update_setup_2_state",
]
