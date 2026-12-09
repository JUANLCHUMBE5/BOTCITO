"""Institutional Volume and Imbalance Setups Engine (MÓDULO 2).

Implements Smart Money Concepts (SMC) volume-based trading setups:
- Setup 3: Fixed Range Volume Profile (FRVP) & Point of Control (POC) with
  body bounce confirmation trigger and opposite-side invalidation.
- Setup 4: M15 Volume Imbalance (Body Gap) with active band definition,
  retest trigger in trend direction, and opposite-side invalidation.

Complies strictly with PROJECT.md architecture, ORIGINAL_REQUEST.md,
and explorer survey specifications.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any
import numpy as np
import pandas as pd

from backend.signals.institutional_tracker import InstitutionalSetup

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

STATE_WAITING_RETEST: str = "Esperando Retesteo"
STATE_TRIGGER_CONFIRMED: str = "Gatillo Confirmado"
STATE_IDEA_INVALIDATED: str = "Idea Muerta/Invalidada"

SETUP_VOLUME_PROFILE_POC: str = "volume_profile_poc"
SETUP_VOLUME_IMBALANCE: str = "volume_imbalance"

DIRECTION_BUY: str = "buy"
DIRECTION_SELL: str = "sell"


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------

@dataclass
class VolumeProfileBin:
    """Individual price bin in a Volume Profile."""
    price: float
    volume: float
    is_poc: bool
    in_value_area: bool
    lower_bound: float
    upper_bound: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "price": self.price,
            "volume": self.volume,
            "is_poc": self.is_poc,
            "in_value_area": self.in_value_area,
            "lower_bound": self.lower_bound,
            "upper_bound": self.upper_bound,
        }


@dataclass
class VolumeProfileResult:
    """Complete result of a Fixed Range Volume Profile calculation."""
    poc: float
    vah: float
    val: float
    total_volume: float
    swing_high: float
    swing_low: float
    profile: list[dict[str, Any]]
    bins: list[VolumeProfileBin]

    def to_dict(self) -> dict[str, Any]:
        return {
            "poc": self.poc,
            "vah": self.vah,
            "val": self.val,
            "total_volume": self.total_volume,
            "swing_high": self.swing_high,
            "swing_low": self.swing_low,
            "profile": self.profile,
        }


@dataclass
class SwingTramo:
    """Identified active swing tramo for volume profile calculation."""
    direction: str  # "buy" or "sell"
    start_idx: int
    end_idx: int
    swing_high: float
    swing_low: float
    start_time: Any = None
    end_time: Any = None


# ---------------------------------------------------------------------------
# Internal Utilities
# ---------------------------------------------------------------------------

def _normalize_df(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize dataframe columns to lowercase."""
    if df.empty:
        return df
    df = df.copy()
    rename_map = {c: str(c).lower() for c in df.columns}
    df.rename(columns=rename_map, inplace=True)
    return df


def _calculate_atr(df: pd.DataFrame, period: int = 14) -> float:
    """Compute current ATR using standard True Range."""
    if df is None or len(df) < 2:
        return 0.0
    norm = _normalize_df(df)
    high = norm["high"].astype(float)
    low = norm["low"].astype(float)
    close = norm["close"].astype(float)

    prev_close = close.shift(1)
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    effective_period = min(period, len(tr))
    atr_val = tr.tail(effective_period).mean()
    return float(atr_val) if not np.isnan(atr_val) else 0.0


def _calculate_buffer(price: float, atr: float, spread: float = 0.0) -> float:
    """Calculate millimetric SL buffer."""
    buffer = max(spread, 0.08 * atr)
    if buffer <= 0.0:
        buffer = max(price * 0.0003, 0.0001)
    return float(buffer)


def _format_ts(ts: Any, fallback: Any) -> str:
    """Format a timestamp or index into a deterministic identifier component."""
    if ts is None:
        return str(fallback)
    if hasattr(ts, "timestamp"):
        try:
            return str(int(ts.timestamp()))
        except Exception:
            pass
    if isinstance(ts, (int, float)) and not np.isnan(ts):
        return str(int(ts))
    return str(ts).replace(" ", "T").replace(":", "-").replace(".", "_")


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


# ---------------------------------------------------------------------------
# SETUP 4: M15 Volume Imbalance (Body Gap)
# ---------------------------------------------------------------------------

def detect_all_m15_volume_imbalances(
    df: pd.DataFrame,
    symbol: str = "XRP/USDT",
    lookback: int = 50,
    spread: float = 0.0,
    atr_value: float | None = None,
) -> list[InstitutionalSetup]:
    """Scan M15 DataFrame for all valid Volume Imbalances and evaluate their states.

    Identifies consecutive M15 candles where bodies do not touch:
    - Bullish gap: O(c2) > C(c1), band between C(c1) and O(c2)
    - Bearish gap: O(c2) < C(c1), band between O(c2) and C(c1)
    - Filter: gap_size >= 0.10 * ATR_14 (M15)
    - Initial state: 'Esperando Retesteo'
    - Retest trigger: candle tests the band and closes outside in original trend direction
    - Invalidation: candle closes with body through the opposite side of the band
    - SL placed behind opening body of the gap, TP at impulse extreme.

    Args:
        df: M15 candlestick DataFrame
        symbol: Market symbol
        lookback: Number of M15 candles to search
        spread: Market spread for buffer
        atr_value: Optional ATR override

    Returns:
        List of InstitutionalSetup instances.
    """
    if df is None or len(df) < 2:
        return []

    norm = _normalize_df(df)
    n = len(norm)
    start_pos = max(1, n - lookback)

    atr = atr_value if atr_value is not None and atr_value > 0 else _calculate_atr(norm)
    min_gap_size = 0.10 * atr if atr > 0 else 0.0001

    results: list[InstitutionalSetup] = []

    for i in range(start_pos, n):
        c1 = norm.iloc[i - 1]
        c2 = norm.iloc[i]

        c1_close = float(c1["close"])
        c1_open = float(c1["open"])
        c2_open = float(c2["open"])
        c2_close = float(c2["close"])

        # Check for body gap (even if wicks cross)
        is_bullish_gap = c2_open > c1_close
        is_bearish_gap = c2_open < c1_close

        if not is_bullish_gap and not is_bearish_gap:
            continue

        gap_size = abs(c2_open - c1_close)
        if gap_size < min_gap_size:
            continue

        # Define active band between C1 and O2
        if is_bullish_gap:
            direction = DIRECTION_BUY
            band_bottom = c1_close
            band_top = c2_open
            color = "rgba(16, 185, 129, 0.25)"
            opening_body = min(c1_open, c1_close)
        else:
            direction = DIRECTION_SELL
            band_bottom = c2_open
            band_top = c1_close
            color = "rgba(239, 68, 68, 0.25)"
            opening_body = max(c1_open, c1_close)

        key_level = (band_top + band_bottom) / 2.0
        buffer = _calculate_buffer(key_level, atr, spread)

        # Track impulse extreme formed after the gap
        impulse_extreme = float(c2["high"]) if direction == DIRECTION_BUY else float(c2["low"])

        state = STATE_WAITING_RETEST
        entry_price = band_top if direction == DIRECTION_BUY else band_bottom

        if direction == DIRECTION_BUY:
            stop_loss = round(opening_body - buffer, 6)
            take_profit = round(impulse_extreme, 6)
        else:
            stop_loss = round(opening_body + buffer, 6)
            take_profit = round(impulse_extreme, 6)

        trigger_idx: int | None = None
        invalidation_idx: int | None = None

        # Evaluate subsequent candles (k > i)
        for k in range(i + 1, n):
            ck = norm.iloc[k]
            ck_open = float(ck["open"])
            ck_high = float(ck["high"])
            ck_low = float(ck["low"])
            ck_close = float(ck["close"])

            # Update impulse extreme
            if direction == DIRECTION_BUY:
                if ck_high > impulse_extreme:
                    impulse_extreme = ck_high
            else:
                if ck_low < impulse_extreme:
                    impulse_extreme = ck_low

            # Check Invalidation: candle closes with body through the opposite side of band
            if direction == DIRECTION_BUY:
                if ck_close < band_bottom:
                    state = STATE_IDEA_INVALIDATED
                    invalidation_idx = k
                    break
            else:
                if ck_close > band_top:
                    state = STATE_IDEA_INVALIDATED
                    invalidation_idx = k
                    break

            # Check Retest Trigger:
            # Candle tests the band and closes outside in original trend direction
            if direction == DIRECTION_BUY:
                tested = ck_low <= band_top
                closed_outside = ck_close > band_top and ck_close > ck_open
                if tested and closed_outside:
                    state = STATE_TRIGGER_CONFIRMED
                    entry_price = ck_close
                    stop_loss = round(opening_body - buffer, 6)
                    take_profit = round(
                        max(impulse_extreme, entry_price + 2.0 * abs(entry_price - stop_loss)),
                        6,
                    )
                    trigger_idx = k
                    break
            else:
                tested = ck_high >= band_bottom
                closed_outside = ck_close < band_bottom and ck_close < ck_open
                if tested and closed_outside:
                    state = STATE_TRIGGER_CONFIRMED
                    entry_price = ck_close
                    stop_loss = round(opening_body + buffer, 6)
                    take_profit = round(
                        min(impulse_extreme, entry_price - 2.0 * abs(entry_price - stop_loss)),
                        6,
                    )
                    trigger_idx = k
                    break

        # Ensure protective SL distance
        if direction == DIRECTION_BUY:
            if stop_loss >= entry_price:
                stop_loss = round(entry_price - buffer, 6)
            if take_profit <= entry_price:
                take_profit = round(entry_price + max(2.0 * abs(entry_price - stop_loss), buffer * 3), 6)
        else:
            if stop_loss <= entry_price:
                stop_loss = round(entry_price + buffer, 6)
            if take_profit >= entry_price:
                take_profit = round(entry_price - max(2.0 * abs(entry_price - stop_loss), buffer * 3), 6)

        c1_anchor = _format_ts(c1.get("timestamp", None), i - 1)
        c2_anchor = _format_ts(c2.get("timestamp", None), i)
        bot_anchor = f"{band_bottom:.4f}".replace(".", "_")
        top_anchor = f"{band_top:.4f}".replace(".", "_")
        setup_id = f"setup_4_vi_{direction}_{symbol.replace('/', '_')}_{c1_anchor}_{c2_anchor}_{bot_anchor}_{top_anchor}"

        created_at = time.time()
        c2_ts = c2.get("timestamp", None)
        if c2_ts is not None:
            if hasattr(c2_ts, "timestamp"):
                try:
                    created_at = float(c2_ts.timestamp())
                except Exception:
                    pass
            elif isinstance(c2_ts, (int, float)) and not np.isnan(c2_ts):
                created_at = float(c2_ts)

        setup = InstitutionalSetup(
            setup_id=setup_id,
            setup_type=SETUP_VOLUME_IMBALANCE,
            symbol=symbol,
            direction=direction,
            state=state,
            timeframe_origin="15m",
            created_at=created_at,
            key_level=round(key_level, 6),
            entry_price=round(entry_price, 6),
            stop_loss_price=round(stop_loss, 6),
            take_profit_price=round(take_profit, 6),
            zone_high=round(band_top, 6),
            zone_low=round(band_bottom, 6),
            zone_color=color,
            imbalance_top=round(band_top, 6),
            imbalance_bottom=round(band_bottom, 6),
            metadata={
                "c1_idx": i - 1,
                "c2_idx": i,
                "c1_close": c1_close,
                "c2_open": c2_open,
                "gap_size": round(gap_size, 6),
                "band_top": round(band_top, 6),
                "band_bottom": round(band_bottom, 6),
                "opening_body": round(opening_body, 6),
                "impulse_extreme": round(impulse_extreme, 6),
                "trigger_idx": trigger_idx,
                "invalidation_idx": invalidation_idx,
                "subsequent_bars": n - 1 - i,
            },
        )
        results.append(setup)

    return results


def detect_m15_volume_imbalance_setup(
    df: pd.DataFrame,
    symbol: str = "XRP/USDT",
    lookback: int = 50,
    spread: float = 0.0,
    atr_value: float | None = None,
    gap_idx: int | None = None,
) -> InstitutionalSetup | None:
    """Detect the most active/relevant M15 Volume Imbalance setup.

    Prioritizes:
    1. Exact gap at gap_idx if provided
    2. Latest TRIGGER_CONFIRMED setup
    3. Latest WAITING_RETEST setup
    4. Latest detected setup

    Args:
        df: M15 candlestick DataFrame
        symbol: Market symbol
        lookback: Candlestick search lookback
        spread: Market spread
        atr_value: Optional ATR override
        gap_idx: Optional candle index (c2_idx) to target a specific gap

    Returns:
        InstitutionalSetup or None if no valid imbalance found.
    """
    all_setups = detect_all_m15_volume_imbalances(
        df=df,
        symbol=symbol,
        lookback=lookback,
        spread=spread,
        atr_value=atr_value,
    )

    if not all_setups:
        return None

    if gap_idx is not None:
        for s in all_setups:
            if s.metadata and s.metadata.get("c2_idx") == gap_idx:
                return s
        return None

    # Priority 1: Trigger confirmed setups (most recent first)
    triggered = [s for s in reversed(all_setups) if s.is_trigger_confirmed]
    if triggered:
        return triggered[0]

    # Priority 2: Waiting retest setups (most recent first)
    waiting = [s for s in reversed(all_setups) if s.is_waiting_retest]
    if waiting:
        return waiting[0]

    # Fallback: Most recent setup even if invalidated
    return all_setups[-1]


# ---------------------------------------------------------------------------
# High-Level Evaluator for Integration Pipeline
# ---------------------------------------------------------------------------

def evaluate_volume_setups(
    m15_df: pd.DataFrame,
    m5_df: pd.DataFrame | None = None,
    symbol: str = "XRP/USDT",
    spread: float = 0.0,
) -> list[InstitutionalSetup]:
    """Unified entry-point for Module 2: evaluates both Setup 3 and Setup 4.

    Args:
        m15_df: M15 candlestick DataFrame (required)
        m5_df: M5 candlestick DataFrame (optional, used as trigger_df for Setup 3)
        symbol: Market symbol
        spread: Market spread

    Returns:
        List of active or notable InstitutionalSetup instances.
    """
    setups: list[InstitutionalSetup] = []

    # Evaluate Setup 3: Volume Profile & POC
    try:
        poc_setup = detect_volume_profile_poc_setup(
            df=m15_df,
            symbol=symbol,
            trigger_df=m5_df,
            lookback=60,
            num_bins=50,
            spread=spread,
        )
        if poc_setup is not None:
            setups.append(poc_setup)
    except Exception:
        pass

    # Evaluate Setup 4: M15 Volume Imbalance
    try:
        vi_setup = detect_m15_volume_imbalance_setup(
            df=m15_df,
            symbol=symbol,
            lookback=50,
            spread=spread,
        )
        if vi_setup is not None:
            setups.append(vi_setup)
    except Exception:
        pass

    return setups
