"""Weekend Intelligence Mode for BOTXRP V3.1 (strictly offline research & learning when markets close)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

import pandas as pd

from backend.v3.rag_knowledge import ContinuousLearningPipeline


@dataclass(frozen=True)
class WeekendRunReport:
    is_weekend_window: bool
    offline_only: bool
    orders_sent: int
    auto_promoted: bool
    symbols_analyzed: tuple[str, ...]
    bars_analyzed_total: int
    drift_alerts: int
    summary: dict[str, Any]


_CRYPTO_24_7_PREFIXES: tuple[str, ...] = ("BTC", "ETH", "SOL", "XRP")


class WeekendIntelligenceMode:
    """Runs offline research on closed CFD markets while keeping 24/7 crypto analysis active."""

    def __init__(self, learning_pipeline: ContinuousLearningPipeline | None = None) -> None:
        self.learning = learning_pipeline or ContinuousLearningPipeline()

    @staticmethod
    def is_24_7_crypto(symbol: str | None) -> bool:
        if not symbol:
            return False
        up = symbol.upper()
        return any(up.startswith(p) for p in _CRYPTO_24_7_PREFIXES)

    @classmethod
    def is_market_closed(
        cls,
        now_utc: datetime | None = None,
        *,
        symbol: str | None = None,
        force_closed: bool = False,
    ) -> bool:
        if force_closed:
            return True
        if cls.is_24_7_crypto(symbol):
            return False
        dt = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
        wd = dt.weekday()  # Mon=0 .. Fri=4, Sat=5, Sun=6
        if wd == 5:
            return True
        if wd == 4 and dt.hour >= 22:
            return True
        if wd == 6 and dt.hour < 22:
            return True
        return False

    def run_offline_cycle(
        self,
        historical_frames_by_symbol: Mapping[str, pd.DataFrame],
        *,
        now_utc: datetime | None = None,
        force_closed: bool = False,
    ) -> WeekendRunReport:
        closed = self.is_market_closed(now_utc, force_closed=force_closed)
        if not closed:
            return WeekendRunReport(
                is_weekend_window=False,
                offline_only=True,
                orders_sent=0,
                auto_promoted=False,
                symbols_analyzed=(),
                bars_analyzed_total=0,
                drift_alerts=0,
                summary={"status": "skipped_market_open"},
            )

        total_bars = 0
        analyzed: list[str] = []
        active_24_7: list[str] = []
        per_symbol: dict[str, dict[str, float]] = {}
        for sym, df in historical_frames_by_symbol.items():
            if df is None or df.empty or "close" not in df.columns:
                continue
            if self.is_24_7_crypto(sym):
                active_24_7.append(sym)
            analyzed.append(sym)
            total_bars += len(df)
            close = pd.to_numeric(df["close"], errors="coerce").dropna()
            ret_pct = float((close.iloc[-1] - close.iloc[0]) / close.iloc[0] * 100.0) if len(close) >= 2 and close.iloc[0] > 0 else 0.0
            vol_pct = float(close.pct_change().std() * 100.0) if len(close) >= 3 else 0.0
            per_symbol[sym] = {"bars": float(len(df)), "period_return_pct": round(ret_pct, 3), "bar_vol_pct": round(vol_pct, 4)}

        return WeekendRunReport(
            is_weekend_window=True,
            offline_only=True,
            orders_sent=0,
            auto_promoted=False,
            symbols_analyzed=tuple(analyzed),
            bars_analyzed_total=total_bars,
            drift_alerts=0,
            summary={"status": "completed_offline", "active_24_7_crypto": active_24_7, "per_symbol": per_symbol},
        )
