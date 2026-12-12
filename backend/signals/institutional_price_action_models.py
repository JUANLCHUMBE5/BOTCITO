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

__all__ = [
    "STATE_WAITING_RETEST",
    "STATE_TRIGGER_CONFIRMED",
    "STATE_INVALIDATED",
    "SETUP_TYPE_HAMMER_M5_FVG",
    "SETUP_TYPE_EQUILIBRIUM_50",
    "DIRECTION_BUY",
    "DIRECTION_SELL",
    "DIRECTION_LONG",
    "DIRECTION_SHORT",
    "SetupLifecycleState",
    "SetupType",
    "parse_timestamp_to_seconds",
    "extract_candle_ohlc",
    "calculate_atr",
    "calculate_50_equilibrium",
]
