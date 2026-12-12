"""Motor de inteligencia de liquidez v3 (niveles, sweeps, order blocks, FVG)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

from backend.v3.intelligence_mtf import (
    _causal_swings,
    _ensure_indicators,
    filter_closed_candles,
)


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

