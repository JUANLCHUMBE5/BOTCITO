"""BOTXRP v3.0 Unified Market, Liquidity, Opportunity & Position Intelligence.

All components enforce strict causality:
- Incomplete/unclosed candles (``is_closed == False`` or trailing bar when
  ``drop_last_incomplete=True``) are excluded before any indicator, pivot,
  BOS/CHoCH, or liquidity level is computed.
- Swing pivots with right-confirmation ``right_bars`` are only visible at
  ``index <= current_bar - right_bars``.
- Continuous market analysis is explicitly decoupled from continuous trading.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence
import uuid

import numpy as np
import pandas as pd

from backend.signals.adaptive_router import (
    ENGINE_EXIT_PROFILES,
    EngineId,
    ExitProfile,
    MarketRegime,
)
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


@dataclass(frozen=True)
class LiquidityLevels:
    pdh: float | None
    pdl: float | None
    pwh: float | None
    pwl: float | None
    asia_high: float | None
    asia_low: float | None
    london_high: float | None
    london_low: float | None
    ny_high: float | None
    ny_low: float | None
    equal_highs: tuple[float, ...]
    equal_lows: tuple[float, ...]


@dataclass(frozen=True)
class LiquiditySweepEvent:
    direction: str  # BULLISH (swept low) | BEARISH (swept high)
    level_name: str
    level_price: float
    wick_extreme: float
    close_price: float
    choch_confirmed: bool
    timestamp: str


@dataclass(frozen=True)
class OrderBlockZone:
    direction: str  # BULLISH | BEARISH
    low: float
    high: float
    timestamp: str


@dataclass(frozen=True)
class FairValueGap:
    direction: str  # BULLISH | BEARISH
    bottom: float
    top: float
    timestamp: str


@dataclass(frozen=True)
class LiquidityAnalysisResult:
    timestamp: str
    volume_source: str  # TICK_VOLUME_CFD | CENTRALIZED_EXCHANGE
    is_tick_volume_proxy: bool
    volume_confidence_weight: float
    levels: LiquidityLevels
    sweeps: tuple[LiquiditySweepEvent, ...]
    order_blocks: tuple[OrderBlockZone, ...]
    fvgs: tuple[FairValueGap, ...]


class LiquidityIntelligenceEngine:
    """Causal liquidity, sweep+CHoCH, OB/FVG and volume-source-aware engine."""

    SESSION_WINDOWS_UTC: dict[str, tuple[int, int]] = {
        "ASIA": (0, 8),
        "LONDON": (7, 16),
        "NY": (13, 22),
    }

    def __init__(
        self,
        *,
        volume_source: str = "TICK_VOLUME_CFD",
        equal_level_atr_mult: float = 0.15,
    ) -> None:
        normalized = volume_source.upper()
        if normalized not in {"TICK_VOLUME_CFD", "CENTRALIZED_EXCHANGE"}:
            raise ValueError(f"Unsupported volume_source: {volume_source}")
        self.volume_source = normalized
        self.is_tick_volume_proxy = normalized == "TICK_VOLUME_CFD"
        # CFD tick volume measures price-change frequency, not executed size.
        self.volume_confidence_weight = 0.55 if self.is_tick_volume_proxy else 1.0
        self.equal_level_atr_mult = equal_level_atr_mult

    def _compute_session_hl(
        self, df: pd.DataFrame, start_hour: int, end_hour: int, current_date: Any
    ) -> tuple[float | None, float | None]:
        ts = df["timestamp"]
        same_day = df[(ts.dt.date == current_date) & (ts.dt.hour >= start_hour) & (ts.dt.hour < end_hour)]
        if same_day.empty:
            prev_days = df[(ts.dt.date < current_date) & (ts.dt.hour >= start_hour) & (ts.dt.hour < end_hour)]
            if prev_days.empty:
                return None, None
            last_day = prev_days["timestamp"].dt.date.max()
            same_day = prev_days[prev_days["timestamp"].dt.date == last_day]
        return float(same_day["high"].max()), float(same_day["low"].min())

    def analyze(
        self,
        frame: pd.DataFrame,
        *,
        drop_last_incomplete: bool = False,
    ) -> LiquidityAnalysisResult | None:
        closed = filter_closed_candles(frame, drop_last_incomplete=drop_last_incomplete)
        if len(closed) < 5 or "timestamp" not in closed.columns:
            return None

        df = _ensure_indicators(closed)
        curr = df.iloc[-1]
        curr_ts = curr["timestamp"]
        curr_date = curr_ts.date()
        curr_iso = curr_ts.isocalendar()
        atr = max(float(curr.get("atr_14", 0.0)), float(curr["close"]) * 0.0005)

        # Previous Day High/Low (strictly completed prior UTC day)
        prev_day_df = df[df["timestamp"].dt.date < curr_date]
        if not prev_day_df.empty:
            last_completed_day = prev_day_df["timestamp"].dt.date.max()
            pday = prev_day_df[prev_day_df["timestamp"].dt.date == last_completed_day]
            pdh: float | None = float(pday["high"].max())
            pdl: float | None = float(pday["low"].min())
        else:
            pdh, pdl = None, None

        # Previous Week High/Low (strictly completed prior ISO week)
        iso_year = df["timestamp"].dt.isocalendar().year
        iso_week = df["timestamp"].dt.isocalendar().week
        prev_week_df = df[(iso_year < curr_iso.year) | ((iso_year == curr_iso.year) & (iso_week < curr_iso.week))]
        if not prev_week_df.empty:
            pw_iso = prev_week_df["timestamp"].dt.isocalendar()
            last_yw = (pw_iso.year.max(), pw_iso[pw_iso.year == pw_iso.year.max()].week.max())
            pweek = prev_week_df[(pw_iso.year == last_yw[0]) & (pw_iso.week == last_yw[1])]
            pwh: float | None = float(pweek["high"].max())
            pwl: float | None = float(pweek["low"].min())
        else:
            pwh, pwl = None, None

        asia_h, asia_l = self._compute_session_hl(df, *self.SESSION_WINDOWS_UTC["ASIA"], curr_date)
        london_h, london_l = self._compute_session_hl(df, *self.SESSION_WINDOWS_UTC["LONDON"], curr_date)
        ny_h, ny_l = self._compute_session_hl(df, *self.SESSION_WINDOWS_UTC["NY"], curr_date)

        # Causal Equal Highs / Equal Lows from confirmed swings
        sh, sl = _causal_swings(df, left_bars=2, right_bars=2)
        tol = atr * self.equal_level_atr_mult
        eq_highs: list[float] = []
        for idx in range(len(sh) - 1):
            p1, p2 = sh[idx][1], sh[idx + 1][1]
            if abs(p1 - p2) <= tol:
                eq_highs.append(round((p1 + p2) / 2.0, 6))
        eq_lows: list[float] = []
        for idx in range(len(sl) - 1):
            p1, p2 = sl[idx][1], sl[idx + 1][1]
            if abs(p1 - p2) <= tol:
                eq_lows.append(round((p1 + p2) / 2.0, 6))

        levels = LiquidityLevels(
            pdh=pdh,
            pdl=pdl,
            pwh=pwh,
            pwl=pwl,
            asia_high=asia_h,
            asia_low=asia_l,
            london_high=london_h,
            london_low=london_l,
            ny_high=ny_h,
            ny_low=ny_l,
            equal_highs=tuple(eq_highs[-5:]),
            equal_lows=tuple(eq_lows[-5:]),
        )

        # Sweep + CHoCH detection on the latest closed candle
        sweeps: list[LiquiditySweepEvent] = []
        prior_high = float(df["high"].iloc[-6:-1].max()) if len(df) >= 6 else float(curr["high"])
        prior_low = float(df["low"].iloc[-6:-1].min()) if len(df) >= 6 else float(curr["low"])
        c_high, c_low, c_close = float(curr["high"]), float(curr["low"]), float(curr["close"])

        high_targets: list[tuple[str, float]] = []
        low_targets: list[tuple[str, float]] = []
        for name, val in (("PDH", pdh), ("PWH", pwh), ("ASIA_H", asia_h), ("LONDON_H", london_h), ("NY_H", ny_h)):
            if val is not None:
                high_targets.append((name, val))
        for name, val in (("PDL", pdl), ("PWL", pwl), ("ASIA_L", asia_l), ("LONDON_L", london_l), ("NY_L", ny_l)):
            if val is not None:
                low_targets.append((name, val))
        for eqh in levels.equal_highs:
            high_targets.append(("EQH", eqh))
        for eql in levels.equal_lows:
            low_targets.append(("EQL", eql))

        for name, lvl in high_targets:
            if c_high > lvl and c_close < lvl:
                sweeps.append(
                    LiquiditySweepEvent(
                        direction="BEARISH",
                        level_name=name,
                        level_price=lvl,
                        wick_extreme=c_high,
                        close_price=c_close,
                        choch_confirmed=c_close < prior_low,
                        timestamp=str(curr_ts),
                    )
                )
        for name, lvl in low_targets:
            if c_low < lvl and c_close > lvl:
                sweeps.append(
                    LiquiditySweepEvent(
                        direction="BULLISH",
                        level_name=name,
                        level_price=lvl,
                        wick_extreme=c_low,
                        close_price=c_close,
                        choch_confirmed=c_close > prior_high,
                        timestamp=str(curr_ts),
                    )
                )

        # Causal Order Blocks & FVGs across last 20 closed bars
        obs: list[OrderBlockZone] = []
        fvgs: list[FairValueGap] = []
        scan_start = max(2, len(df) - 20)
        for i in range(scan_start, len(df)):
            b0, b1, b2 = df.iloc[i - 2], df.iloc[i - 1], df.iloc[i]
            # Bullish FVG: b0.high < b2.low
            if float(b0["high"]) < float(b2["low"]):
                fvgs.append(
                    FairValueGap(
                        direction="BULLISH",
                        bottom=float(b0["high"]),
                        top=float(b2["low"]),
                        timestamp=str(b2["timestamp"]),
                    )
                )
            # Bearish FVG: b0.low > b2.high
            if float(b0["low"]) > float(b2["high"]):
                fvgs.append(
                    FairValueGap(
                        direction="BEARISH",
                        bottom=float(b2["high"]),
                        top=float(b0["low"]),
                        timestamp=str(b2["timestamp"]),
                    )
                )
            # Order Block: opposing candle immediately before displacement
            b1_disp = abs(float(b1["close"]) - float(b1["open"])) >= atr * 0.8
            if b1_disp and float(b1["close"]) > float(b1["open"]) and float(b0["close"]) < float(b0["open"]):
                obs.append(
                    OrderBlockZone(
                        direction="BULLISH",
                        low=float(b0["low"]),
                        high=float(b0["high"]),
                        timestamp=str(b0["timestamp"]),
                    )
                )
            elif b1_disp and float(b1["close"]) < float(b1["open"]) and float(b0["close"]) > float(b0["open"]):
                obs.append(
                    OrderBlockZone(
                        direction="BEARISH",
                        low=float(b0["low"]),
                        high=float(b0["high"]),
                        timestamp=str(b0["timestamp"]),
                    )
                )

        return LiquidityAnalysisResult(
            timestamp=str(curr_ts),
            volume_source=self.volume_source,
            is_tick_volume_proxy=self.is_tick_volume_proxy,
            volume_confidence_weight=self.volume_confidence_weight,
            levels=levels,
            sweeps=tuple(sweeps),
            order_blocks=tuple(obs[-5:]),
            fvgs=tuple(fvgs[-5:]),
        )


# ============================================================================
# 3. CONTINUOUS MARKET INTELLIGENCE
# ============================================================================


@dataclass(frozen=True)
class MarketIntelligenceSnapshot:
    symbol: str
    timeframe: str
    timestamp: str
    analysis_active: bool
    analysis_mode: str  # CONTINUOUS_OBSERVATION
    trading_allowed: bool
    abstention_reason: str
    trend_direction: str
    structure_sequence: str
    momentum_state: str
    volatility_regime: str  # COMPRESSION | EXPANSION | NORMAL
    market_regime: str
    spread: float
    spread_to_atr_ratio: float
    session: str  # ASIA | LONDON | NEW_YORK | OFF_HOURS
    mtf_alignment_score: float
    liquidity: LiquidityAnalysisResult | None = None


class ContinuousMarketIntelligence:
    """Event/candle-close continuous market observer.

    Explicitly separates continuous market analysis (``analysis_active=True``)
    from continuous trading (``trading_allowed`` gated by regime, spread, and session).
    """

    def __init__(
        self,
        *,
        mtf_analyzer: MultiTimeframeAnalyzer | None = None,
        liquidity_engine: LiquidityIntelligenceEngine | None = None,
        max_spread_atr_ratio: float = 0.25,
    ) -> None:
        self.mtf_analyzer = mtf_analyzer or MultiTimeframeAnalyzer()
        self.liquidity_engine = liquidity_engine or LiquidityIntelligenceEngine()
        self.max_spread_atr_ratio = max_spread_atr_ratio
        self._last_processed_ts: dict[str, str] = {}

    @staticmethod
    def _classify_session(ts: pd.Timestamp) -> str:
        hour = int(ts.hour)
        if 13 <= hour < 22:
            return "NEW_YORK"
        if 7 <= hour < 16:
            return "LONDON"
        if 0 <= hour < 8:
            return "ASIA"
        return "OFF_HOURS"

    def on_candle_close(
        self,
        symbol: str,
        frames: Mapping[str, pd.DataFrame],
        *,
        primary_tf: str = "M5",
        spread: float = 0.0,
        incomplete_timeframes: Sequence[str] = (),
        blocked_sessions: Sequence[str] = (),
        force: bool = False,
    ) -> MarketIntelligenceSnapshot | None:
        """Process a closed-candle event; returns None if already processed for this bar."""
        primary_frame = frames.get(primary_tf)
        closed_primary = filter_closed_candles(
            primary_frame, drop_last_incomplete=(primary_tf in incomplete_timeframes)
        )
        if len(closed_primary) < 5:
            return None

        df = _ensure_indicators(closed_primary)
        last_row = df.iloc[-1]
        ts = pd.to_datetime(last_row["timestamp"], utc=True)
        ts_key = f"{symbol}:{primary_tf}"
        ts_str = str(ts)

        if not force and self._last_processed_ts.get(ts_key) == ts_str:
            return None
        self._last_processed_ts[ts_key] = ts_str

        mtf = self.mtf_analyzer.analyze(frames, incomplete_timeframes=incomplete_timeframes)
        liq = self.liquidity_engine.analyze(
            closed_primary, drop_last_incomplete=False
        )

        atr = max(float(last_row.get("atr_14", 0.0)), 1e-9)
        atr_ratio = float(last_row.get("atr_ratio_20", 1.0))
        bb_width = float(last_row.get("bb_width_pct", 0.0))
        if atr_ratio <= 0.75 or (0.0 < bb_width < 0.008):
            vol_regime = "COMPRESSION"
        elif atr_ratio >= 1.35:
            vol_regime = "EXPANSION"
        else:
            vol_regime = "NORMAL"

        macd_hist = float(last_row.get("macd_hist", 0.0))
        prev_hist = float(df.iloc[-2].get("macd_hist", 0.0))
        if abs(macd_hist) > abs(prev_hist) and macd_hist != 0:
            momentum_state = "ACCELERATING"
        elif abs(macd_hist) < abs(prev_hist):
            momentum_state = "DECELERATING"
        else:
            momentum_state = "NEUTRAL"

        spread_ratio = float(spread) / atr if atr > 0 else 0.0
        session = self._classify_session(ts)
        primary_state = mtf.base_timeframes.get(primary_tf) or mtf.optional_timeframes.get(primary_tf)
        trend_dir = primary_state.trend_direction if primary_state else mtf.htf_bias
        struct_seq = primary_state.structure_sequence if primary_state else "MIXED"
        raw_regime = str(last_row.get("market_regime", "RANGING_NO_TRADE"))

        trading_allowed = True
        abstention_reason = ""
        if spread_ratio > self.max_spread_atr_ratio:
            trading_allowed = False
            abstention_reason = f"spread_to_atr_exceeded:{spread_ratio:.3f}"
        elif session in set(blocked_sessions):
            trading_allowed = False
            abstention_reason = f"session_blocked:{session}"
        elif raw_regime == "RANGING_NO_TRADE" and vol_regime == "COMPRESSION":
            trading_allowed = False
            abstention_reason = "compression_no_trade"

        return MarketIntelligenceSnapshot(
            symbol=symbol,
            timeframe=primary_tf,
            timestamp=ts_str,
            analysis_active=True,
            analysis_mode="CONTINUOUS_OBSERVATION",
            trading_allowed=trading_allowed,
            abstention_reason=abstention_reason,
            trend_direction=trend_dir,
            structure_sequence=struct_seq,
            momentum_state=momentum_state,
            volatility_regime=vol_regime,
            market_regime=raw_regime,
            spread=float(spread),
            spread_to_atr_ratio=round(spread_ratio, 6),
            session=session,
            mtf_alignment_score=mtf.alignment_score,
            liquidity=liq,
        )


# ============================================================================
# 4. OPPORTUNITY INTELLIGENCE ENGINE
# ============================================================================


@dataclass
class OpportunityRecord:
    opportunity_id: str
    timestamp: str
    symbol: str
    timeframe: str
    engine_id: str
    direction: str  # LONG | SHORT
    entry_price: float
    stop_loss: float
    take_profit: float
    status: str = "DETECTED"  # DETECTED | ACCEPTED | REJECTED
    decision_latency_ms: float = 0.0
    reason: str = ""
    mfe_r: float = 0.0
    mae_r: float = 0.0
    counterfactual_hit: str = "OPEN"  # OPEN | TP | SL | EXPIRED
    counterfactual_outcome_r: float | None = None
    bars_tracked: int = 0


class OpportunityIntelligenceEngine:
    """Tracks detected, accepted, and rejected opportunities with MFE/MAE & counterfactuals."""

    def __init__(self, *, max_tracking_bars: int = 48) -> None:
        self.max_tracking_bars = max_tracking_bars
        self._records: dict[str, OpportunityRecord] = {}

    def record_detected(
        self,
        *,
        timestamp: str,
        symbol: str,
        timeframe: str,
        engine_id: str,
        direction: str,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        opportunity_id: str | None = None,
    ) -> OpportunityRecord:
        opp_id = opportunity_id or str(uuid.uuid4())
        rec = OpportunityRecord(
            opportunity_id=opp_id,
            timestamp=timestamp,
            symbol=symbol,
            timeframe=timeframe,
            engine_id=engine_id,
            direction=direction.upper(),
            entry_price=float(entry_price),
            stop_loss=float(stop_loss),
            take_profit=float(take_profit),
        )
        self._records[opp_id] = rec
        return rec

    def mark_accepted(self, opportunity_id: str, latency_ms: float, reason: str = "accepted") -> OpportunityRecord:
        rec = self._records[opportunity_id]
        rec.status = "ACCEPTED"
        rec.decision_latency_ms = float(latency_ms)
        rec.reason = reason
        return rec

    def mark_rejected(self, opportunity_id: str, latency_ms: float, reason: str) -> OpportunityRecord:
        rec = self._records[opportunity_id]
        rec.status = "REJECTED"
        rec.decision_latency_ms = float(latency_ms)
        rec.reason = reason
        return rec

    def update_excursions(
        self,
        opportunity_id: str,
        high: float,
        low: float,
        close: float,
    ) -> OpportunityRecord:
        """Update MFE/MAE in R-multiples and resolve counterfactual TP/SL outcome."""
        rec = self._records[opportunity_id]
        if rec.counterfactual_hit in {"TP", "SL", "EXPIRED"}:
            return rec

        risk = abs(rec.entry_price - rec.stop_loss)
        if risk <= 1e-9:
            return rec

        rec.bars_tracked += 1
        if rec.direction == "LONG":
            fav_r = (float(high) - rec.entry_price) / risk
            adv_r = (rec.entry_price - float(low)) / risk
            hit_sl = float(low) <= rec.stop_loss
            hit_tp = float(high) >= rec.take_profit
            tp_r = (rec.take_profit - rec.entry_price) / risk
            close_r = (float(close) - rec.entry_price) / risk
        else:
            fav_r = (rec.entry_price - float(low)) / risk
            adv_r = (float(high) - rec.entry_price) / risk
            hit_sl = float(high) >= rec.stop_loss
            hit_tp = float(low) <= rec.take_profit
            tp_r = (rec.entry_price - rec.take_profit) / risk
            close_r = (rec.entry_price - float(close)) / risk

        rec.mfe_r = round(max(rec.mfe_r, fav_r), 4)
        rec.mae_r = round(max(rec.mae_r, adv_r), 4)

        # Conservative tie-break: if both hit in same bar, SL wins.
        if hit_sl:
            rec.counterfactual_hit = "SL"
            rec.counterfactual_outcome_r = -1.0
        elif hit_tp:
            rec.counterfactual_hit = "TP"
            rec.counterfactual_outcome_r = round(tp_r, 4)
        elif rec.bars_tracked >= self.max_tracking_bars:
            rec.counterfactual_hit = "EXPIRED"
            rec.counterfactual_outcome_r = round(close_r, 4)

        return rec

    def get(self, opportunity_id: str) -> OpportunityRecord | None:
        return self._records.get(opportunity_id)

    def summary(self) -> dict[str, Any]:
        records = list(self._records.values())
        total = len(records)
        accepted = [r for r in records if r.status == "ACCEPTED"]
        rejected = [r for r in records if r.status == "REJECTED"]
        resolved_rej = [r for r in rejected if r.counterfactual_outcome_r is not None]
        resolved_acc = [r for r in accepted if r.counterfactual_outcome_r is not None]
        return {
            "total_detected": total,
            "accepted_count": len(accepted),
            "rejected_count": len(rejected),
            "acceptance_rate": round(len(accepted) / total, 4) if total else 0.0,
            "avg_latency_ms": round(
                sum(r.decision_latency_ms for r in records) / total, 3
            ) if total else 0.0,
            "accepted_avg_mfe_r": round(
                sum(r.mfe_r for r in accepted) / len(accepted), 4
            ) if accepted else 0.0,
            "rejected_counterfactual_expectancy_r": round(
                sum(r.counterfactual_outcome_r or 0.0 for r in resolved_rej) / len(resolved_rej), 4
            ) if resolved_rej else 0.0,
            "accepted_expectancy_r": round(
                sum(r.counterfactual_outcome_r or 0.0 for r in resolved_acc) / len(resolved_acc), 4
            ) if resolved_acc else 0.0,
            "records": [asdict(r) for r in records],
        }


# ============================================================================
# 5. ADAPTIVE POSITION MANAGER
# ============================================================================


@dataclass
class ManagedPositionState:
    position_id: str
    symbol: str
    side: str  # LONG | SHORT
    engine_id: EngineId
    entry_price: float
    initial_stop_loss: float
    current_stop_loss: float
    take_profit: float
    trailing_mode: str = "ATR"  # ATR | CHANDELIER | STRUCTURAL_M15 | STRUCTURAL_H1
    be_armed: bool = False
    partial_taken: bool = False
    runner_active: bool = False
    remaining_size_fraction: float = 1.0
    highest_high: float = 0.0
    lowest_low: float = float("inf")
    bars_open: int = 0
    closed: bool = False
    exit_reason: str = ""
    realized_r: float = 0.0

    def __post_init__(self) -> None:
        if self.highest_high == 0.0:
            self.highest_high = self.entry_price
        if self.lowest_low == float("inf"):
            self.lowest_low = self.entry_price


@dataclass(frozen=True)
class OvernightDecision:
    action: str  # HOLD_OVERNIGHT | TIGHTEN_TO_BE | CLOSE_BEFORE_ROLLOVER
    reason: str
    is_protected: bool


class AdaptivePositionManager:
    """Manages and compares adaptive exits: structural SL, R-based BE, trailing, partial+runner, overnight."""

    def __init__(
        self,
        *,
        partial_close_fraction: float = 0.5,
        chandelier_atr_mult: float = 2.5,
        be_buffer_r: float = 0.05,
    ) -> None:
        self.partial_close_fraction = partial_close_fraction
        self.chandelier_atr_mult = chandelier_atr_mult
        self.be_buffer_r = be_buffer_r

    @staticmethod
    def get_exit_profile(engine_id: EngineId) -> ExitProfile:
        return ENGINE_EXIT_PROFILES[engine_id]

    @staticmethod
    def compute_structural_sl(
        side: str,
        entry_price: float,
        swing_level: float,
        atr: float,
        *,
        buffer_atr_mult: float = 0.25,
    ) -> float:
        buffer = max(0.0, atr * buffer_atr_mult)
        if side.upper() == "LONG":
            return min(entry_price * 0.999, swing_level - buffer)
        return max(entry_price * 1.001, swing_level + buffer)

    @staticmethod
    def compute_adaptive_tp(
        side: str,
        entry_price: float,
        stop_loss: float,
        engine_id: EngineId,
        *,
        volatility_regime: str = "NORMAL",
    ) -> float:
        profile = ENGINE_EXIT_PROFILES[engine_id]
        risk = abs(entry_price - stop_loss)
        mult = profile.tp_rr
        if volatility_regime == "EXPANSION":
            mult *= 1.15
        elif volatility_regime == "COMPRESSION":
            mult *= 0.85
        return entry_price + risk * mult if side.upper() == "LONG" else entry_price - risk * mult

    def step_position(
        self,
        pos: ManagedPositionState,
        *,
        high: float,
        low: float,
        close: float,
        atr: float,
        structural_m15_level: float | None = None,
        structural_h1_level: float | None = None,
    ) -> ManagedPositionState:
        """Advance position management by one closed bar."""
        if pos.closed:
            return pos

        profile = self.get_exit_profile(pos.engine_id)
        risk = max(abs(pos.entry_price - pos.initial_stop_loss), 1e-9)
        pos.bars_open += 1
        pos.highest_high = max(pos.highest_high, float(high))
        pos.lowest_low = min(pos.lowest_low, float(low))

        is_long = pos.side.upper() == "LONG"

        # 1. Check stop-loss or take-profit hit on this bar (SL checked first conservatively)
        if is_long and float(low) <= pos.current_stop_loss:
            r_exit = (pos.current_stop_loss - pos.entry_price) / risk
            pos.realized_r += round(r_exit * pos.remaining_size_fraction, 4)
            pos.remaining_size_fraction = 0.0
            pos.closed = True
            pos.exit_reason = "STOP_LOSS_OR_TRAIL"
            return pos
        if not is_long and float(high) >= pos.current_stop_loss:
            r_exit = (pos.entry_price - pos.current_stop_loss) / risk
            pos.realized_r += round(r_exit * pos.remaining_size_fraction, 4)
            pos.remaining_size_fraction = 0.0
            pos.closed = True
            pos.exit_reason = "STOP_LOSS_OR_TRAIL"
            return pos

        if is_long and float(high) >= pos.take_profit:
            r_tp = (pos.take_profit - pos.entry_price) / risk
            pos.realized_r += round(r_tp * pos.remaining_size_fraction, 4)
            pos.remaining_size_fraction = 0.0
            pos.closed = True
            pos.exit_reason = "TAKE_PROFIT"
            return pos
        if not is_long and float(low) <= pos.take_profit:
            r_tp = (pos.entry_price - pos.take_profit) / risk
            pos.realized_r += round(r_tp * pos.remaining_size_fraction, 4)
            pos.remaining_size_fraction = 0.0
            pos.closed = True
            pos.exit_reason = "TAKE_PROFIT"
            return pos

        current_r = (
            (pos.highest_high - pos.entry_price) / risk
            if is_long
            else (pos.entry_price - pos.lowest_low) / risk
        )

        # 2. R-based Breakeven
        if not pos.be_armed and profile.be_trigger_r > 0 and current_r >= profile.be_trigger_r:
            be_price = (
                pos.entry_price + risk * self.be_buffer_r
                if is_long
                else pos.entry_price - risk * self.be_buffer_r
            )
            if (is_long and be_price > pos.current_stop_loss) or (
                not is_long and be_price < pos.current_stop_loss
            ):
                pos.current_stop_loss = be_price
            pos.be_armed = True

        # 3. Partial + Runner
        if not pos.partial_taken and profile.partial_r > 0 and current_r >= profile.partial_r:
            closed_frac = min(self.partial_close_fraction, pos.remaining_size_fraction)
            pos.realized_r += round(profile.partial_r * closed_frac, 4)
            pos.remaining_size_fraction = round(pos.remaining_size_fraction - closed_frac, 4)
            pos.partial_taken = True
            pos.runner_active = pos.remaining_size_fraction > 0

        # 4. Trailing Stop (ATR, Chandelier, Structural M15/H1)
        if pos.be_armed or pos.runner_active:
            candidate_sl: float | None = None
            mode = pos.trailing_mode.upper()
            if mode == "ATR" and profile.trail_atr_mult > 0 and atr > 0:
                candidate_sl = (
                    float(close) - atr * profile.trail_atr_mult
                    if is_long
                    else float(close) + atr * profile.trail_atr_mult
                )
            elif mode == "CHANDELIER" and atr > 0:
                mult = profile.trail_atr_mult or self.chandelier_atr_mult
                candidate_sl = (
                    pos.highest_high - atr * mult
                    if is_long
                    else pos.lowest_low + atr * mult
                )
            elif mode == "STRUCTURAL_M15" and structural_m15_level is not None:
                candidate_sl = structural_m15_level
            elif mode == "STRUCTURAL_H1" and structural_h1_level is not None:
                candidate_sl = structural_h1_level

            if candidate_sl is not None:
                if is_long and candidate_sl > pos.current_stop_loss and candidate_sl < float(close):
                    pos.current_stop_loss = candidate_sl
                elif not is_long and candidate_sl < pos.current_stop_loss and candidate_sl > float(close):
                    pos.current_stop_loss = candidate_sl

        return pos

    def evaluate_overnight_continuity(
        self,
        pos: ManagedPositionState,
        *,
        htf_bias: str,
        current_utc_hour: int,
        rollover_hours_utc: Sequence[int] = (21, 22),
        swap_cost_r: float = 0.05,
        gap_risk_high: bool = False,
    ) -> OvernightDecision:
        """Decide whether to hold overnight, tighten to BE, or close before rollover."""
        is_protected = pos.be_armed or (
            pos.side.upper() == "LONG" and pos.current_stop_loss >= pos.entry_price
        ) or (
            pos.side.upper() == "SHORT" and pos.current_stop_loss <= pos.entry_price
        )
        aligned_htf = (
            (pos.side.upper() == "LONG" and htf_bias == "BULLISH")
            or (pos.side.upper() == "SHORT" and htf_bias == "BEARISH")
        )
        in_rollover = current_utc_hour in set(rollover_hours_utc)

        if pos.engine_id == EngineId.SCALPING and in_rollover:
            return OvernightDecision("CLOSE_BEFORE_ROLLOVER", "scalping_no_overnight", is_protected)
        if gap_risk_high and not is_protected:
            return OvernightDecision("CLOSE_BEFORE_ROLLOVER", "unprotected_high_gap_risk", is_protected)
        if swap_cost_r > 0.25 and not aligned_htf:
            return OvernightDecision("CLOSE_BEFORE_ROLLOVER", "high_swap_misaligned_htf", is_protected)
        if in_rollover and not is_protected and aligned_htf:
            return OvernightDecision("TIGHTEN_TO_BE", "rollover_aligned_tighten_protection", is_protected)
        if is_protected and aligned_htf:
            return OvernightDecision("HOLD_OVERNIGHT", "protected_htf_aligned", is_protected)
        return OvernightDecision("CLOSE_BEFORE_ROLLOVER", "default_unprotected_rollover", is_protected)

    def compare_exit_policies(
        self,
        *,
        symbol: str,
        side: str,
        engine_id: EngineId,
        entry_price: float,
        initial_stop_loss: float,
        take_profit: float,
        bars: pd.DataFrame,
        trailing_modes: Sequence[str] = ("ATR", "CHANDELIER", "STRUCTURAL_M15", "STRUCTURAL_H1"),
    ) -> dict[str, dict[str, Any]]:
        """Replay closed bars across multiple trailing modes to compare realized R."""
        closed = filter_closed_candles(bars)
        df = _ensure_indicators(closed)
        results: dict[str, dict[str, Any]] = {}

        for mode in trailing_modes:
            pos = ManagedPositionState(
                position_id=f"cmp-{mode}",
                symbol=symbol,
                side=side,
                engine_id=engine_id,
                entry_price=entry_price,
                initial_stop_loss=initial_stop_loss,
                current_stop_loss=initial_stop_loss,
                take_profit=take_profit,
                trailing_mode=mode,
            )
            for idx in range(len(df)):
                row = df.iloc[idx]
                struct_lvl = float(df["low"].iloc[max(0, idx - 5) : idx + 1].min()) if side.upper() == "LONG" else float(df["high"].iloc[max(0, idx - 5) : idx + 1].max())
                self.step_position(
                    pos,
                    high=float(row["high"]),
                    low=float(row["low"]),
                    close=float(row["close"]),
                    atr=float(row.get("atr_14", 0.0)),
                    structural_m15_level=struct_lvl,
                    structural_h1_level=struct_lvl,
                )
                if pos.closed:
                    break
            results[mode] = {
                "realized_r": round(pos.realized_r, 4),
                "closed": pos.closed,
                "exit_reason": pos.exit_reason,
                "be_armed": pos.be_armed,
                "partial_taken": pos.partial_taken,
                "bars_open": pos.bars_open,
            }
        return results
