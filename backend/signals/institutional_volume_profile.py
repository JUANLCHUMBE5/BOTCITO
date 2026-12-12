"""Setup 3: Fixed Range Volume Profile (FRVP) & Point of Control (POC)."""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd

from backend.signals.institutional_tracker import InstitutionalSetup
from backend.signals.institutional_volume_models import (
    DIRECTION_BUY,
    DIRECTION_SELL,
    SETUP_VOLUME_PROFILE_POC,
    STATE_IDEA_INVALIDATED,
    STATE_TRIGGER_CONFIRMED,
    STATE_WAITING_RETEST,
    SwingTramo,
    VolumeProfileBin,
    VolumeProfileResult,
    _calculate_atr,
    _calculate_buffer,
    _format_ts,
    _normalize_df,
)

# ---------------------------------------------------------------------------
# SETUP 3: Fixed Range Volume Profile (FRVP) & Point of Control (POC)
# ---------------------------------------------------------------------------

def calculate_fixed_range_volume_profile(
    df: pd.DataFrame,
    start_idx: int | None = None,
    end_idx: int | None = None,
    num_bins: int = 50,
    value_area_pct: float = 0.70,
) -> VolumeProfileResult:
    """Discretize active swing range into price bins and compute volume distribution.

    Args:
        df: Candlestick DataFrame with columns [high, low, close, volume]
        start_idx: Starting index of the active swing (inclusive)
        end_idx: Ending index of the active swing (inclusive)
        num_bins: Number of price bins (default 50)
        value_area_pct: Fraction of volume for Value Area (default 0.70)

    Returns:
        VolumeProfileResult containing POC, VAH, VAL, and full profile.
    """
    if df is None or df.empty:
        return VolumeProfileResult(
            poc=0.0,
            vah=0.0,
            val=0.0,
            total_volume=0.0,
            swing_high=0.0,
            swing_low=0.0,
            profile=[],
            bins=[],
        )

    norm = _normalize_df(df)
    total_len = len(norm)

    s_idx = max(0, start_idx) if start_idx is not None else 0
    e_idx = min(total_len - 1, end_idx) if end_idx is not None else total_len - 1

    if s_idx > e_idx:
        s_idx, e_idx = e_idx, s_idx

    tramo = norm.iloc[s_idx : e_idx + 1]
    if tramo.empty:
        return VolumeProfileResult(
            poc=0.0,
            vah=0.0,
            val=0.0,
            total_volume=0.0,
            swing_high=0.0,
            swing_low=0.0,
            profile=[],
            bins=[],
        )

    p_low = float(tramo["low"].min())
    p_high = float(tramo["high"].max())

    if p_high <= p_low:
        # Flat price tramo edge-case
        single_price = p_high
        total_vol = float(tramo["volume"].sum()) if "volume" in tramo else 1.0
        single_bin = VolumeProfileBin(
            price=round(single_price, 6),
            volume=round(total_vol, 4),
            is_poc=True,
            in_value_area=True,
            lower_bound=round(single_price, 6),
            upper_bound=round(single_price, 6),
        )
        return VolumeProfileResult(
            poc=single_price,
            vah=single_price,
            val=single_price,
            total_volume=total_vol,
            swing_high=p_high,
            swing_low=p_low,
            profile=[single_bin.to_dict()],
            bins=[single_bin],
        )

    # Discretize price interval into K bins
    k = max(2, num_bins)
    delta_p = (p_high - p_low) / k
    bin_edges = np.array([p_low + j * delta_p for j in range(k + 1)])
    bin_centers = np.array([p_low + (j + 0.5) * delta_p for j in range(k)])

    accumulated_volumes = np.zeros(k, dtype=float)

    # Compute exact proportional volume distribution across overlapping price intervals
    for _, row in tramo.iterrows():
        c_high = float(row["high"])
        c_low = float(row["low"])
        c_close = float(row["close"])
        c_vol = float(row["volume"]) if "volume" in row and not np.isnan(row["volume"]) else 1.0
        if c_vol <= 0:
            c_vol = 1.0

        if c_high <= c_low:
            # Flat doji candle: assign volume to bin containing close
            bin_idx = int(np.clip((c_close - p_low) / delta_p, 0, k - 1))
            accumulated_volumes[bin_idx] += c_vol
        else:
            c_range = c_high - c_low
            # Intersect with all bins
            # Find candidate bin indices
            j_start = int(np.clip((c_low - p_low) / delta_p, 0, k - 1))
            j_end = int(np.clip((c_high - p_low) / delta_p, 0, k - 1))

            for j in range(j_start, j_end + 1):
                b_lower = bin_edges[j]
                b_upper = bin_edges[j + 1]
                overlap = max(0.0, min(c_high, b_upper) - max(c_low, b_lower))
                if overlap > 0:
                    accumulated_volumes[j] += c_vol * (overlap / c_range)

    # Determine POC (bin center with maximum accumulated volume)
    poc_idx = int(np.argmax(accumulated_volumes))
    poc_price = float(bin_centers[poc_idx])

    # Value Area calculation (70% total volume expansion from POC)
    total_vol = float(np.sum(accumulated_volumes))
    target_vol = total_vol * value_area_pct

    included_bins: set[int] = {poc_idx}
    current_vol = float(accumulated_volumes[poc_idx])

    up_idx = poc_idx + 1
    down_idx = poc_idx - 1

    while current_vol < target_vol and (up_idx < k or down_idx >= 0):
        vol_up = float(accumulated_volumes[up_idx]) if up_idx < k else -1.0
        vol_down = float(accumulated_volumes[down_idx]) if down_idx >= 0 else -1.0

        if vol_up >= vol_down and vol_up >= 0:
            current_vol += vol_up
            included_bins.add(up_idx)
            up_idx += 1
        elif vol_down >= 0:
            current_vol += vol_down
            included_bins.add(down_idx)
            down_idx -= 1
        else:
            break

    val_bin_idx = min(included_bins)
    vah_bin_idx = max(included_bins)

    val_price = float(bin_edges[val_bin_idx])
    vah_price = float(bin_edges[vah_bin_idx + 1])

    # Build structured profile
    profile_bins: list[VolumeProfileBin] = []
    profile_dicts: list[dict[str, Any]] = []

    for j in range(k):
        b = VolumeProfileBin(
            price=round(float(bin_centers[j]), 6),
            volume=round(float(accumulated_volumes[j]), 4),
            is_poc=(j == poc_idx),
            in_value_area=(j in included_bins),
            lower_bound=round(float(bin_edges[j]), 6),
            upper_bound=round(float(bin_edges[j + 1]), 6),
        )
        profile_bins.append(b)
        profile_dicts.append(b.to_dict())

    return VolumeProfileResult(
        poc=round(poc_price, 6),
        vah=round(vah_price, 6),
        val=round(val_price, 6),
        total_volume=round(total_vol, 4),
        swing_high=round(p_high, 6),
        swing_low=round(p_low, 6),
        profile=profile_dicts,
        bins=profile_bins,
    )


def find_active_swing_tramo(
    df: pd.DataFrame,
    lookback: int = 60,
    min_swing_bars: int = 3,
) -> SwingTramo | None:
    """Identify the active swing impulse (dominant high-to-low or low-to-high).

    Args:
        df: Candlestick DataFrame
        lookback: Number of past candles to analyze
        min_swing_bars: Minimum bars required between swing extrema

    Returns:
        SwingTramo with direction, start/end indices, and extreme prices.
    """
    if df is None or len(df) < min_swing_bars + 2:
        return None

    norm = _normalize_df(df)
    n = len(norm)
    window_start = max(0, n - lookback)
    window = norm.iloc[window_start:]

    # Locate absolute high and low within the lookback window
    high_pos = int(window["high"].to_numpy().argmax())
    low_pos = int(window["low"].to_numpy().argmin())

    abs_high_idx = window_start + high_pos
    abs_low_idx = window_start + low_pos

    if abs_high_idx == abs_low_idx:
        return None

    swing_high = float(norm["high"].iloc[abs_high_idx])
    swing_low = float(norm["low"].iloc[abs_low_idx])

    if abs_low_idx < abs_high_idx:
        # Bullish swing: price expanded upwards from low to high
        direction = DIRECTION_BUY
        start_idx = abs_low_idx
        end_idx = abs_high_idx
    else:
        # Bearish swing: price expanded downwards from high to low
        direction = DIRECTION_SELL
        start_idx = abs_high_idx
        end_idx = abs_low_idx

    start_time = norm["timestamp"].iloc[start_idx] if "timestamp" in norm else None
    end_time = norm["timestamp"].iloc[end_idx] if "timestamp" in norm else None

    return SwingTramo(
        direction=direction,
        start_idx=start_idx,
        end_idx=end_idx,
        swing_high=swing_high,
        swing_low=swing_low,
        start_time=start_time,
        end_time=end_time,
    )


def detect_volume_profile_poc_setup(
    df: pd.DataFrame,
    symbol: str = "XRP/USDT",
    trigger_df: pd.DataFrame | None = None,
    lookback: int = 60,
    num_bins: int = 50,
    spread: float = 0.0,
    atr_value: float | None = None,
    start_idx: int | None = None,
    end_idx: int | None = None,
    direction: str | None = None,
) -> InstitutionalSetup | None:
    """Detect Setup 3 (Fixed Range Volume Profile & Point of Control POC).

    Rules:
    - Identifies active swing tramo (or uses specified start_idx/end_idx).
    - Computes Fixed Range Volume Profile and detects POC.
    - Initial state: 'Esperando Retesteo'. Passive touch entry is strictly forbidden.
    - Retest Trigger: Candle tests POC and closes with body bouncing off POC
      in trade direction (close > POC and close > open for LONG;
      close < POC and close < open for SHORT). -> 'Gatillo Confirmado'.
    - Invalidation: Candle body closes on opposite side of POC -> 'Idea Muerta/Invalidada'.
    - SL placed behind trigger candle wick, TP placed at active swing extreme.

    Args:
        df: Base timeframe dataframe (e.g. M15 or M5) containing swing
        symbol: Market symbol
        trigger_df: Optional trigger dataframe (e.g. M5) for retest evaluation
        lookback: Swing search lookback
        num_bins: Bins for Volume Profile
        spread: Market spread for buffer
        atr_value: Optional ATR value override
        start_idx: Explicit swing start index
        end_idx: Explicit swing end index
        direction: Optional explicit direction override ('buy' or 'sell')

    Returns:
        InstitutionalSetup instance or None if no valid swing exists.
    """
    if df is None or len(df) < 5:
        return None

    norm = _normalize_df(df)

    # 1. Identify active swing tramo
    if start_idx is not None and end_idx is not None:
        s_idx = min(start_idx, end_idx)
        e_idx = max(start_idx, end_idx)
        sub = norm.iloc[s_idx : e_idx + 1]
        p_low = float(sub["low"].min())
        p_high = float(sub["high"].max())

        if direction is not None:
            swing_dir = direction.lower()
        else:
            pos_high = int(sub["high"].to_numpy().argmax())
            pos_low = int(sub["low"].to_numpy().argmin())
            if pos_low < pos_high:
                swing_dir = DIRECTION_BUY
            else:
                swing_dir = DIRECTION_SELL

        start_time = norm["timestamp"].iloc[s_idx] if "timestamp" in norm else None
        end_time = norm["timestamp"].iloc[e_idx] if "timestamp" in norm else None

        swing = SwingTramo(
            direction=swing_dir,
            start_idx=s_idx,
            end_idx=e_idx,
            swing_high=p_high,
            swing_low=p_low,
            start_time=start_time,
            end_time=end_time,
        )
    else:
        swing = find_active_swing_tramo(norm, lookback=lookback)
        if swing is not None and direction is not None:
            swing.direction = direction.lower()

    if swing is None:
        return None

    # 2. Compute Fixed Range Volume Profile over the swing tramo
    vp = calculate_fixed_range_volume_profile(
        norm,
        start_idx=swing.start_idx,
        end_idx=swing.end_idx,
        num_bins=num_bins,
    )

    poc = vp.poc
    vah = vp.vah
    val = vp.val
    direction = swing.direction
    swing_high = vp.swing_high
    swing_low = vp.swing_low

    atr = atr_value if atr_value is not None and atr_value > 0 else _calculate_atr(norm)
    buffer = _calculate_buffer(poc, atr, spread)

    # 3. Determine testing/trigger candles after swing completion
    subsequent_candles: list[pd.Series] = []
    if trigger_df is not None and not trigger_df.empty:
        t_norm = _normalize_df(trigger_df)
        if "timestamp" in norm and "timestamp" in t_norm and swing.end_time is not None:
            subsequent_df = t_norm[t_norm["timestamp"] >= swing.end_time]
            subsequent_candles = [subsequent_df.iloc[i] for i in range(len(subsequent_df))]
        else:
            subsequent_candles = [t_norm.iloc[i] for i in range(len(t_norm))]
    else:
        # Evaluate candles occurring strictly after the swing end index
        if swing.end_idx < len(norm) - 1:
            for i in range(swing.end_idx + 1, len(norm)):
                subsequent_candles.append(norm.iloc[i])

    state = STATE_WAITING_RETEST
    entry_price = poc
    key_level = poc

    # Default SL/TP for "Esperando Retesteo" state
    if direction == DIRECTION_BUY:
        stop_loss = round(swing_low - buffer, 6)
        take_profit = round(swing_high, 6)
    else:
        stop_loss = round(swing_high + buffer, 6)
        take_profit = round(swing_low, 6)

    touch_tolerance = max(0.0001, 0.05 * atr)
    trigger_candle_wick: float | None = None
    trigger_timestamp: Any = None

    # 4. Sequentially process subsequent candles (passive touch forbidden!)
    for candle in subsequent_candles:
        c_open = float(candle["open"])
        c_high = float(candle["high"])
        c_low = float(candle["low"])
        c_close = float(candle["close"])

        if direction == DIRECTION_BUY:
            # Touch / Retest of POC
            touched = c_low <= (poc + touch_tolerance)

            # Invalidation: candle body closes on adverse (opposite) side of POC
            if c_close < poc:
                state = STATE_IDEA_INVALIDATED
                break

            # Trigger check: touched POC and closed with bullish body bouncing above POC
            # (close > POC and close > open)
            if touched and c_close > poc and c_close > c_open:
                state = STATE_TRIGGER_CONFIRMED
                entry_price = c_close
                trigger_candle_wick = c_low
                stop_loss = round(trigger_candle_wick - buffer, 6)
                # Take profit at active swing extreme
                take_profit = round(swing_high, 6)
                trigger_timestamp = candle.get("timestamp", None)
                # Once confirmed, keep trigger state unless later invalidated
                break

        else:  # DIRECTION_SELL
            # Touch / Retest of POC
            touched = c_high >= (poc - touch_tolerance)

            # Invalidation: candle body closes on adverse (opposite) side of POC
            if c_close > poc:
                state = STATE_IDEA_INVALIDATED
                break

            # Trigger check: touched POC and closed with bearish body bouncing below POC
            # (close < POC and close < open)
            if touched and c_close < poc and c_close < c_open:
                state = STATE_TRIGGER_CONFIRMED
                entry_price = c_close
                trigger_candle_wick = c_high
                stop_loss = round(trigger_candle_wick + buffer, 6)
                # Take profit at active swing extreme
                take_profit = round(swing_low, 6)
                trigger_timestamp = candle.get("timestamp", None)
                break

    # Guard: ensure Stop Loss is on the protective side of entry and RR >= 2.0
    risk = abs(entry_price - stop_loss)
    min_target = max(2.0 * risk, buffer * 3)
    if direction == DIRECTION_BUY:
        if stop_loss >= entry_price:
            stop_loss = round(entry_price - buffer, 6)
            risk = abs(entry_price - stop_loss)
            min_target = max(2.0 * risk, buffer * 3)
        take_profit = round(max(take_profit, entry_price + min_target), 6)
    else:
        if stop_loss <= entry_price:
            stop_loss = round(entry_price + buffer, 6)
            risk = abs(entry_price - stop_loss)
            min_target = max(2.0 * risk, buffer * 3)
        take_profit = round(min(take_profit, entry_price - min_target), 6)

    start_anchor = _format_ts(swing.start_time, swing.start_idx)
    end_anchor = _format_ts(swing.end_time, swing.end_idx)
    poc_anchor = f"{poc:.4f}".replace(".", "_")
    setup_id = f"setup_3_poc_{direction}_{symbol.replace('/', '_')}_{start_anchor}_{end_anchor}_{poc_anchor}"

    created_at = time.time()
    if swing.end_time is not None:
        if hasattr(swing.end_time, "timestamp"):
            try:
                created_at = float(swing.end_time.timestamp())
            except Exception:
                pass
        elif isinstance(swing.end_time, (int, float)) and not np.isnan(swing.end_time):
            created_at = float(swing.end_time)

    return InstitutionalSetup(
        setup_id=setup_id,
        setup_type=SETUP_VOLUME_PROFILE_POC,
        symbol=symbol,
        direction=direction,
        state=state,
        timeframe_origin="15m",
        created_at=created_at,
        key_level=poc,
        entry_price=entry_price,
        stop_loss_price=stop_loss,
        take_profit_price=take_profit,
        zone_high=vah,
        zone_low=val,
        zone_color="rgba(59, 130, 246, 0.25)",
        volume_profile=vp.profile,
        poc_price=poc,
        anchor_high=swing_high,
        anchor_low=swing_low,
        metadata={
            "poc": poc,
            "vah": vah,
            "val": val,
            "total_volume": vp.total_volume,
            "swing_high": swing_high,
            "swing_low": swing_low,
            "swing_start_idx": swing.start_idx,
            "swing_end_idx": swing.end_idx,
            "trigger_candle_wick": trigger_candle_wick,
            "trigger_timestamp": str(trigger_timestamp) if trigger_timestamp else None,
            "subsequent_candles_count": len(subsequent_candles),
        },
    )


__all__ = [
    "calculate_fixed_range_volume_profile",
    "find_active_swing_tramo",
    "detect_volume_profile_poc_setup",
]
