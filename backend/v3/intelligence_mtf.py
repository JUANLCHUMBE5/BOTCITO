"""Analizador multi-timeframe (MTF) de inteligencia de mercado v3."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

import numpy as np
import pandas as pd

from backend.signals.indicators import add_indicators


BASE_TIMEFRAMES: tuple[str, ...] = ("H4", "H1", "M15", "M5")
OPTIONAL_TIMEFRAMES: tuple[str, ...] = ("D1", "H2", "M30", "M3", "M1")
ALL_SUPPORTED_TIMEFRAMES: tuple[str, ...] = BASE_TIMEFRAMES + OPTIONAL_TIMEFRAMES


def filter_closed_candles(
    frame: pd.DataFrame | None,
    *,
    drop_last_incomplete: bool = False,
) -> pd.DataFrame:
    """Return a chronologically sorted copy containing only closed candles.

    If an ``is_closed`` column exists, rows where ``is_closed`` is False are
    removed. If ``drop_last_incomplete`` is True, the final bar is also
    dropped to prevent look-ahead leakage from an active forming candle.
    """
    if frame is None or frame.empty:
        return pd.DataFrame()

    df = frame.copy()
    if "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, errors="coerce")
        df = df.dropna(subset=["timestamp"]).sort_values("timestamp").drop_duplicates("timestamp")

    if "is_closed" in df.columns:
        df = df[df["is_closed"].astype(bool)]

    if drop_last_incomplete and len(df) > 0:
        df = df.iloc[:-1]

    return df.reset_index(drop=True)


def _ensure_indicators(frame: pd.DataFrame) -> pd.DataFrame:
    """Compute indicators via ``backend.signals.indicators.add_indicators`` if missing."""
    required = {"ema_20", "ema_50", "atr_14", "rsi_14", "adx", "macd_hist"}
    if required.issubset(frame.columns):
        return frame
    return add_indicators(frame)


def _causal_swings(
    df: pd.DataFrame,
    left_bars: int = 2,
    right_bars: int = 2,
) -> tuple[list[tuple[int, float]], list[tuple[int, float]]]:
    """Identify confirmed swing highs and swing lows causally.

    A pivot at index ``i`` is only confirmed once ``i + right_bars`` has closed,
    so the scan stops at ``len(df) - right_bars``.
    """
    highs: list[tuple[int, float]] = []
    lows: list[tuple[int, float]] = []
    n = len(df)
    if n < left_bars + right_bars + 1:
        return highs, lows

    high_vals = df["high"].to_numpy(dtype=float)
    low_vals = df["low"].to_numpy(dtype=float)
    for i in range(left_bars, n - right_bars):
        window_h = high_vals[i - left_bars : i + right_bars + 1]
        window_l = low_vals[i - left_bars : i + right_bars + 1]
        if high_vals[i] >= float(np.max(window_h)) and np.sum(window_h == high_vals[i]) == 1:
            highs.append((i, float(high_vals[i])))
        if low_vals[i] <= float(np.min(window_l)) and np.sum(window_l == low_vals[i]) == 1:
            lows.append((i, float(low_vals[i])))
    return highs, lows


# ============================================================================
# 1. MULTI-TIMEFRAME ANALYZER
# ============================================================================


@dataclass(frozen=True)
class TimeframeState:
    timeframe: str
    closed_timestamp: str
    bar_count: int
    close: float
    ema_20: float
    ema_50: float
    adx: float
    atr: float
    rsi: float
    trend_direction: str  # BULLISH | BEARISH | NEUTRAL
    structure_sequence: str  # HH_HL | LH_LL | MIXED
    bos_bullish: bool
    bos_bearish: bool
    choch_bullish: bool
    choch_bearish: bool
    last_swing_high: float | None
    last_swing_low: float | None


@dataclass(frozen=True)
class MTFAnalysisResult:
    timestamp: str
    base_timeframes: dict[str, TimeframeState]
    optional_timeframes: dict[str, TimeframeState]
    htf_bias: str  # BULLISH | BEARISH | NEUTRAL
    ltf_trigger: str  # BULLISH | BEARISH | NONE
    alignment_score: float


class MultiTimeframeAnalyzer:
    """Causal multi-timeframe engine for base H4/H1/M15/M5 + optional D1/H2/M30/M3/M1."""

    def __init__(
        self,
        *,
        left_bars: int = 2,
        right_bars: int = 2,
        adx_trend_threshold: float = 19.0,
    ) -> None:
        self.left_bars = left_bars
        self.right_bars = right_bars
        self.adx_trend_threshold = adx_trend_threshold

    def analyze_timeframe(
        self,
        timeframe: str,
        frame: pd.DataFrame,
        *,
        drop_last_incomplete: bool = False,
    ) -> TimeframeState | None:
        closed = filter_closed_candles(frame, drop_last_incomplete=drop_last_incomplete)
        if len(closed) < 5:
            return None

        df = _ensure_indicators(closed)
        row = df.iloc[-1]
        close = float(row["close"])
        ema_20 = float(row["ema_20"])
        ema_50 = float(row["ema_50"])
        adx = float(row.get("adx", 0.0))
        atr = float(row.get("atr_14", 0.0))
        rsi = float(row.get("rsi_14", 50.0))

        if close > ema_20 > ema_50 and adx >= self.adx_trend_threshold:
            trend = "BULLISH"
        elif close < ema_20 < ema_50 and adx >= self.adx_trend_threshold:
            trend = "BEARISH"
        else:
            trend = "NEUTRAL"

        swing_highs, swing_lows = _causal_swings(df, self.left_bars, self.right_bars)
        last_sh = swing_highs[-1][1] if swing_highs else float(df["high"].iloc[:-1].max())
        last_sl = swing_lows[-1][1] if swing_lows else float(df["low"].iloc[:-1].min())

        structure_seq = "MIXED"
        if len(swing_highs) >= 2 and len(swing_lows) >= 2:
            hh = swing_highs[-1][1] > swing_highs[-2][1]
            hl = swing_lows[-1][1] > swing_lows[-2][1]
            lh = swing_highs[-1][1] < swing_highs[-2][1]
            ll = swing_lows[-1][1] < swing_lows[-2][1]
            if hh and hl:
                structure_seq = "HH_HL"
            elif lh and ll:
                structure_seq = "LH_LL"

        bos_bull = close > last_sh and structure_seq != "LH_LL"
        bos_bear = close < last_sl and structure_seq != "HH_HL"
        choch_bull = close > last_sh and structure_seq == "LH_LL"
        choch_bear = close < last_sl and structure_seq == "HH_HL"

        ts_str = str(row["timestamp"]) if "timestamp" in df.columns else ""
        return TimeframeState(
            timeframe=timeframe,
            closed_timestamp=ts_str,
            bar_count=len(df),
            close=close,
            ema_20=ema_20,
            ema_50=ema_50,
            adx=adx,
            atr=atr,
            rsi=rsi,
            trend_direction=trend,
            structure_sequence=structure_seq,
            bos_bullish=bool(bos_bull),
            bos_bearish=bool(bos_bear),
            choch_bullish=bool(choch_bull),
            choch_bearish=bool(choch_bear),
            last_swing_high=last_sh,
            last_swing_low=last_sl,
        )

    def analyze(
        self,
        frames: Mapping[str, pd.DataFrame],
        *,
        incomplete_timeframes: Sequence[str] = (),
    ) -> MTFAnalysisResult:
        base_states: dict[str, TimeframeState] = {}
        opt_states: dict[str, TimeframeState] = {}
        incomplete_set = {tf.upper() for tf in incomplete_timeframes}

        for tf in BASE_TIMEFRAMES:
            if tf in frames and frames[tf] is not None:
                state = self.analyze_timeframe(
                    tf, frames[tf], drop_last_incomplete=(tf in incomplete_set)
                )
                if state is not None:
                    base_states[tf] = state

        for tf in OPTIONAL_TIMEFRAMES:
            if tf in frames and frames[tf] is not None:
                state = self.analyze_timeframe(
                    tf, frames[tf], drop_last_incomplete=(tf in incomplete_set)
                )
                if state is not None:
                    opt_states[tf] = state

        htf_votes = [
            base_states[tf].trend_direction
            for tf in ("H4", "H1")
            if tf in base_states and base_states[tf].trend_direction != "NEUTRAL"
        ]
        if htf_votes and all(v == "BULLISH" for v in htf_votes):
            htf_bias = "BULLISH"
        elif htf_votes and all(v == "BEARISH" for v in htf_votes):
            htf_bias = "BEARISH"
        else:
            htf_bias = "NEUTRAL"

        ltf_trigger = "NONE"
        for tf in ("M5", "M15"):
            st = base_states.get(tf)
            if st is None:
                continue
            if st.bos_bullish or st.choch_bullish:
                ltf_trigger = "BULLISH"
                break
            if st.bos_bearish or st.choch_bearish:
                ltf_trigger = "BEARISH"
                break

        aligned_count = 0
        total_base = max(1, len(base_states))
        if htf_bias != "NEUTRAL":
            aligned_count = sum(1 for st in base_states.values() if st.trend_direction == htf_bias)
        alignment_score = round(aligned_count / total_base, 4)

        latest_ts = ""
        for tf in ("M5", "M15", "H1", "H4"):
            if tf in base_states:
                latest_ts = base_states[tf].closed_timestamp
                break

        return MTFAnalysisResult(
            timestamp=latest_ts,
            base_timeframes=base_states,
            optional_timeframes=opt_states,
            htf_bias=htf_bias,
            ltf_trigger=ltf_trigger,
            alignment_score=alignment_score,
        )


# ============================================================================
# 2. LIQUIDITY INTELLIGENCE ENGINE
# ============================================================================

