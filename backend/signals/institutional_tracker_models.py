"""Institutional Setup Tracker & State Machine Coordinator (MÓDULO 3).

Manages thread-safe lifecycle tracking of Smart Money Institutional Setups:
- Setup 1: H1 Hammer / Long Wick with M5 Microstructure (Sweep + BOS + FVG)
- Setup 2: H1 Institutional Candle 50% Equilibrium
- Setup 3: Fixed Range Volume Profile & Point of Control (POC)
- Setup 4: M15 Volume Imbalance (Body Gap)

States:
- "Esperando Retesteo" (WAITING_RETEST)
- "Gatillo Confirmado" (TRIGGER_CONFIRMED)
- "Idea Muerta/Invalidada" (IDEA_INVALIDATED)
- "IN_TRADE"
- "EXPIRED"
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
import logging
from numbers import Real
import threading
import time
from typing import Any, Optional, Union

import pandas as pd

logger = logging.getLogger("institutional_tracker")

# ============================================================================
# CONSTANTS AND LIFECYCLE STATES
# ============================================================================

STATE_WAITING_RETEST = "Esperando Retesteo"
STATE_TRIGGER_CONFIRMED = "Gatillo Confirmado"
STATE_INVALIDATED = "Idea Muerta/Invalidada"
STATE_IN_TRADE = "IN_TRADE"
STATE_EXPIRED = "EXPIRED"

SETUP_TYPE_HAMMER_M5_FVG = "hammer_m5_fvg"
SETUP_TYPE_EQUILIBRIUM_50 = "equilibrium_50"
SETUP_TYPE_VOLUME_PROFILE_POC = "volume_profile_poc"
SETUP_TYPE_VOLUME_IMBALANCE = "volume_imbalance"

DIRECTION_BUY = "buy"
DIRECTION_SELL = "sell"
DIRECTION_LONG = "LONG"
DIRECTION_SHORT = "SHORT"


class SetupLifecycleState(str, Enum):
    WAITING_RETEST = STATE_WAITING_RETEST
    TRIGGER_CONFIRMED = STATE_TRIGGER_CONFIRMED
    IDEA_INVALIDATED = STATE_INVALIDATED
    IN_TRADE = STATE_IN_TRADE
    EXPIRED = STATE_EXPIRED


class SetupType(str, Enum):
    HAMMER_M5_FVG = SETUP_TYPE_HAMMER_M5_FVG
    EQUILIBRIUM_50 = SETUP_TYPE_EQUILIBRIUM_50
    VOLUME_PROFILE_POC = SETUP_TYPE_VOLUME_PROFILE_POC
    VOLUME_IMBALANCE = SETUP_TYPE_VOLUME_IMBALANCE


# ============================================================================
# DATA CONTRACT
# ============================================================================

@dataclass
class InstitutionalSetup:
    """Standardized institutional setup data contract matching PROJECT.md."""
    setup_id: str
    setup_type: str
    symbol: str
    direction: str                     # "buy" / "sell" or "LONG" / "SHORT"
    state: str                         # One of the 5 states
    timeframe_origin: str              # "1h", "15m", "5m"
    created_at: float                  # Epoch seconds
    key_level: float                   # 50% line or POC price
    entry_price: float                 # Entry trigger price
    stop_loss_price: float             # Exact wick-based Stop Loss
    take_profit_price: float           # Projected Take Profit (minimum 2:1)

    # Visual overlay metadata
    zone_high: Optional[float] = None
    zone_low: Optional[float] = None
    zone_color: Optional[str] = None
    volume_profile: Optional[list[dict[str, Any]]] = None

    # Structural levels and audit trail
    anchor_high: Optional[float] = None
    anchor_low: Optional[float] = None
    anchor_open: Optional[float] = None
    anchor_close: Optional[float] = None
    level_50: Optional[float] = None
    poc_price: Optional[float] = None
    fvg_top: Optional[float] = None
    fvg_bottom: Optional[float] = None
    imbalance_top: Optional[float] = None
    imbalance_bottom: Optional[float] = None
    sweep_price: Optional[float] = None
    bos_price: Optional[float] = None
    invalidation_price: Optional[float] = None
    invalidation_rule: Optional[str] = None
    reasons: list[str] = field(default_factory=list)
    bars_active: int = 0
    last_counted_bar: tuple[str, pd.Timestamp] | None = None
    max_ttl_bars: int = 36
    updated_at: float = field(default_factory=time.time)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_long(self) -> bool:
        return str(self.direction).lower() in ("buy", "long")

    @property
    def is_short(self) -> bool:
        return str(self.direction).lower() in ("sell", "short")

    @property
    def is_waiting_retest(self) -> bool:
        return self.state == STATE_WAITING_RETEST

    @property
    def is_trigger_confirmed(self) -> bool:
        return self.state == STATE_TRIGGER_CONFIRMED

    @property
    def is_invalidated(self) -> bool:
        return self.state == STATE_INVALIDATED

    @property
    def is_in_trade(self) -> bool:
        return self.state == STATE_IN_TRADE

    @property
    def is_expired(self) -> bool:
        return self.state == STATE_EXPIRED

    @property
    def is_active(self) -> bool:
        return self.state in (STATE_WAITING_RETEST, STATE_TRIGGER_CONFIRMED, STATE_IN_TRADE)

    @property
    def risk_reward_ratio(self) -> float:
        risk = abs(self.entry_price - self.stop_loss_price)
        if risk <= 1e-9:
            return 0.0
        reward = abs(self.take_profit_price - self.entry_price)
        return round(reward / risk, 2)

    def to_dict(self) -> dict[str, Any]:
        """Serialize setup to JSON dictionary matching web API and frontend contracts."""
        data = asdict(self)
        data.pop("last_counted_bar", None)
        data["id"] = self.setup_id
        data["is_long"] = self.is_long
        data["is_short"] = self.is_short
        data["risk_reward_ratio"] = self.risk_reward_ratio
        data["state_label"] = self.state
        data["state_code"] = (
            "WAITING_RETEST" if self.is_waiting_retest
            else "TRIGGER_CONFIRMED" if self.is_trigger_confirmed
            else "IN_TRADE" if self.is_in_trade
            else "EXPIRED" if self.is_expired
            else "IDEA_INVALIDATED"
        )

        code_map = {
            SETUP_TYPE_HAMMER_M5_FVG: "SETUP_1_HAMMER_M5_FVG",
            SETUP_TYPE_EQUILIBRIUM_50: "SETUP_2_INSTITUTIONAL_50_H1",
            SETUP_TYPE_VOLUME_PROFILE_POC: "SETUP_3_POC_VOLUME_PROFILE",
            SETUP_TYPE_VOLUME_IMBALANCE: "SETUP_4_VOLUME_IMBALANCE_M15",
        }
        data["setup_code"] = self.setup_type
        data["name"] = self.setup_type
        data["display_name"] = {
            SETUP_TYPE_HAMMER_M5_FVG: "Martillo H1 + Micro M5 FVG",
            SETUP_TYPE_EQUILIBRIUM_50: "50% Vela Institucional H1",
            SETUP_TYPE_VOLUME_PROFILE_POC: "Perfil de Volumen & POC",
            SETUP_TYPE_VOLUME_IMBALANCE: "Volume Imbalance M15",
        }.get(self.setup_type, f"Setup {self.setup_type}")
        data["timeframe"] = (
            "H1" if "h1" in (self.timeframe_origin or "").lower()
            else "M15" if "15" in (self.timeframe_origin or "")
            else "M5" if "5" in (self.timeframe_origin or "")
            else "M5"
        )
        data["created_at_ms"] = int(self.created_at * 1000)

        # Levels nested dictionary for frontend and schema validation
        data["levels"] = {
            "fvg_top": self.fvg_top,
            "fvg_bottom": self.fvg_bottom,
            "level_50": self.level_50,
            "poc_price": self.poc_price,
            "zone_high": self.zone_high,
            "zone_low": self.zone_low,
            "stop_loss_price": self.stop_loss_price,
            "take_profit_price": self.take_profit_price,
            "entry_price": self.entry_price,
            # Aliases for convenience
            "stop_loss": self.stop_loss_price,
            "take_profit": self.take_profit_price,
            "eq_50": self.level_50 or self.key_level,
            "sweep_price": self.sweep_price,
            "bos_price": self.bos_price,
            "h1_high": self.anchor_high,
            "h1_low": self.anchor_low,
            "vi_top": self.imbalance_top or (self.zone_high if self.setup_type == SETUP_TYPE_VOLUME_IMBALANCE else None),
            "vi_bottom": self.imbalance_bottom or (self.zone_low if self.setup_type == SETUP_TYPE_VOLUME_IMBALANCE else None),
        }

        # Structured visual objects if applicable
        if self.setup_type in (SETUP_TYPE_HAMMER_M5_FVG, SETUP_TYPE_VOLUME_IMBALANCE):
            top = self.fvg_top or self.imbalance_top or self.zone_high
            bot = self.fvg_bottom or self.imbalance_bottom or self.zone_low
            if top and bot:
                data["zone"] = {
                    "id": self.setup_id,
                    "type": "FVG" if self.setup_type == SETUP_TYPE_HAMMER_M5_FVG else "VOLUME_IMBALANCE",
                    "top": float(top),
                    "bottom": float(bot),
                    "direction": "LONG" if self.is_long else "SHORT",
                    "label": "FVG M5" if self.setup_type == SETUP_TYPE_HAMMER_M5_FVG else "VI M15",
                    "active": self.is_active,
                    "state": self.state,
                }

        if self.setup_type == SETUP_TYPE_EQUILIBRIUM_50 and (self.level_50 or self.key_level):
            data["eq50Line"] = {
                "price": float(self.level_50 or self.key_level),
                "h1High": float(self.anchor_high or 0.0),
                "h1Low": float(self.anchor_low or 0.0),
                "direction": "LONG" if self.is_long else "SHORT",
                "active": self.is_active,
                "label": "50% H1 Eq",
            }

        if self.setup_type == SETUP_TYPE_VOLUME_PROFILE_POC and (self.poc_price or self.key_level):
            bins_data = []
            if self.volume_profile:
                for b in self.volume_profile:
                    bins_data.append({
                        "price_low": float(b.get("price_low", b.get("lower_bound", 0.0))),
                        "price_high": float(b.get("price_high", b.get("upper_bound", 0.0))),
                        "volume": float(b.get("volume", 0.0)),
                        "relative_ratio": float(b.get("relative_ratio", 0.0)),
                        "is_poc": bool(b.get("is_poc", False)),
                    })
            data["pocProfile"] = {
                "pocPrice": float(self.poc_price or self.key_level),
                "rangeHigh": float(self.anchor_high or self.zone_high or 0.0),
                "rangeLow": float(self.anchor_low or self.zone_low or 0.0),
                "bins": bins_data,
                "active": self.is_active,
                "label": "POC",
            }

        return data


# ============================================================================
# CANDLE PARSING HELPER
# ============================================================================

def _extract_candle(candle: Union[dict, pd.Series, list]) -> dict[str, float]:
    """Uniformly extracts open, high, low, close from dict, Series, or list."""
    if isinstance(candle, dict):
        o = float(candle.get("open", candle.get("Open", 0.0)))
        h = float(candle.get("high", candle.get("High", 0.0)))
        l = float(candle.get("low", candle.get("Low", 0.0)))
        c = float(candle.get("close", candle.get("Close", 0.0)))
        return {"open": o, "high": h, "low": l, "close": c}
    elif isinstance(candle, pd.Series):
        o = float(candle.get("open", candle.get("Open", 0.0)))
        h = float(candle.get("high", candle.get("High", 0.0)))
        l = float(candle.get("low", candle.get("Low", 0.0)))
        c = float(candle.get("close", candle.get("Close", 0.0)))
        return {"open": o, "high": h, "low": l, "close": c}
    elif isinstance(candle, (list, tuple)) and len(candle) >= 5:
        # [timestamp, open, high, low, close, ...]
        return {
            "open": float(candle[1]),
            "high": float(candle[2]),
            "low": float(candle[3]),
            "close": float(candle[4]),
        }
    return {"open": 0.0, "high": 0.0, "low": 0.0, "close": 0.0}

__all__ = [
    "STATE_WAITING_RETEST",
    "STATE_TRIGGER_CONFIRMED",
    "STATE_INVALIDATED",
    "STATE_IN_TRADE",
    "STATE_EXPIRED",
    "SETUP_TYPE_HAMMER_M5_FVG",
    "SETUP_TYPE_EQUILIBRIUM_50",
    "SETUP_TYPE_VOLUME_PROFILE_POC",
    "SETUP_TYPE_VOLUME_IMBALANCE",
    "DIRECTION_BUY",
    "DIRECTION_SELL",
    "DIRECTION_LONG",
    "DIRECTION_SHORT",
    "SetupLifecycleState",
    "SetupType",
    "InstitutionalSetup",
    "_extract_candle",
]
