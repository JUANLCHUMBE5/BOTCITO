"""Setup 4: M15 Volume Imbalance (Body Gap) + high-level evaluator."""

from __future__ import annotations

import time

import numpy as np
import pandas as pd

from backend.signals.institutional_tracker import InstitutionalSetup
from backend.signals.institutional_volume_models import (
    DIRECTION_BUY,
    DIRECTION_SELL,
    SETUP_VOLUME_IMBALANCE,
    STATE_IDEA_INVALIDATED,
    STATE_TRIGGER_CONFIRMED,
    STATE_WAITING_RETEST,
    _calculate_atr,
    _calculate_buffer,
    _format_ts,
    _normalize_df,
)
from backend.signals.institutional_volume_profile import detect_volume_profile_poc_setup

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

__all__ = [
    "detect_all_m15_volume_imbalances",
    "detect_m15_volume_imbalance_setup",
    "evaluate_volume_setups",
]
