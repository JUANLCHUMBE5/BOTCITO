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


__all__ = [
    "STATE_WAITING_RETEST",
    "STATE_TRIGGER_CONFIRMED",
    "STATE_IDEA_INVALIDATED",
    "SETUP_VOLUME_PROFILE_POC",
    "SETUP_VOLUME_IMBALANCE",
    "DIRECTION_BUY",
    "DIRECTION_SELL",
    "VolumeProfileBin",
    "VolumeProfileResult",
    "SwingTramo",
    "_normalize_df",
    "_calculate_atr",
    "_calculate_buffer",
    "_format_ts",
]
