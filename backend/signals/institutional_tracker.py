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


# ============================================================================
# THREAD-SAFE INSTITUTIONAL SETUP TRACKER
# ============================================================================

class InstitutionalSetupTracker:
    """Thread-safe coordinator managing institutional setup lifecycle across iterations."""

    def __init__(self, symbol: str = "XRP/USDT", max_history: int = 100) -> None:
        self.symbol = symbol
        self._lock = threading.RLock()
        self._setups: dict[str, InstitutionalSetup] = {}
        self._active_position_setup_id: str | None = None
        self._max_history = max_history

    def register_setup(self, raw_setup: Any) -> InstitutionalSetup:
        """Registers or updates a setup in the tracker with thread-safe deduplication."""
        with self._lock:
            setup = self._normalize_setup(raw_setup)
            if not setup:
                raise ValueError("Setup inválido o no convertible a InstitutionalSetup")

            known = self._setups.get(setup.setup_id)
            if known is not None and not known.is_active:
                return known

            # Check for existing duplicate active setup (same type, direction, close key_level)
            existing_id = self._find_duplicate_setup_id(setup)
            if existing_id:
                existing = self._setups[existing_id]
                # If existing is already triggered or in trade, preserve that state
                if existing.is_in_trade:
                    return existing
                if setup.is_trigger_confirmed and not existing.is_trigger_confirmed:
                    existing.state = STATE_TRIGGER_CONFIRMED
                    existing.entry_price = setup.entry_price
                    existing.stop_loss_price = setup.stop_loss_price
                    existing.take_profit_price = setup.take_profit_price
                    existing.reasons.extend(setup.reasons)
                elif setup.is_invalidated and not existing.is_invalidated:
                    existing.state = STATE_INVALIDATED
                    existing.reasons.extend(setup.reasons)
                # Update visual levels
                if setup.key_level:
                    existing.key_level = setup.key_level
                if setup.zone_high:
                    existing.zone_high = setup.zone_high
                if setup.zone_low:
                    existing.zone_low = setup.zone_low
                if setup.volume_profile:
                    existing.volume_profile = setup.volume_profile
                existing.updated_at = time.time()
                return existing

            # Register as new setup
            self._setups[setup.setup_id] = setup
            self._prune_history_if_needed()
            return setup

    def evaluate_incoming_setups(self, detected_setups: list[Any]) -> list[InstitutionalSetup]:
        """Ingests setups detected by price action and volume modules."""
        registered: list[InstitutionalSetup] = []
        with self._lock:
            for item in detected_setups:
                try:
                    s = self.register_setup(item)
                    registered.append(s)
                except Exception as exc:
                    logger.debug("Error registering incoming setup: %s", exc)
        return registered

    def update_with_candle(
        self,
        candle: Union[dict, pd.Series, list],
        timeframe: str = "5m",
    ) -> list[InstitutionalSetup]:
        """Evaluates active setups against incoming market candle, triggering or invalidating."""
        ohlc = _extract_candle(candle)
        raw_time = candle[0] if isinstance(candle, (list, tuple)) and candle else None
        if isinstance(candle, (dict, pd.Series)):
            raw_time = candle.get("timestamp", candle.get("time"))
        if isinstance(raw_time, Real):
            unit = "ms" if abs(raw_time) >= 1e11 else "s"
            bar_time = pd.to_datetime(raw_time, unit=unit, utc=True, errors="coerce")
        else:
            bar_time = pd.to_datetime(raw_time, utc=True, errors="coerce") if raw_time is not None else None
        o, h, l, c = ohlc["open"], ohlc["high"], ohlc["low"], ohlc["close"]
        if c <= 0:
            return self.get_active_setups()

        updated_setups: list[InstitutionalSetup] = []
        with self._lock:
            for setup in list(self._setups.values()):
                if not setup.is_active:
                    continue

                setup.updated_at = time.time()

                # If already in trade, monitor dynamic invalidation
                if setup.is_in_trade:
                    invalidated, inv_reason = self._check_in_trade_invalidation(setup, o, h, l, c)
                    if invalidated:
                        setup.state = STATE_INVALIDATED
                        setup.reasons.append(f"Invalidación en posición: {inv_reason}")
                        updated_setups.append(setup)
                    continue

                # If trigger confirmed but not yet in trade: check for invalidation if price reverses before execution
                if setup.is_trigger_confirmed:
                    invalidated, inv_reason = self._check_in_trade_invalidation(setup, o, h, l, c)
                    if invalidated:
                        setup.state = STATE_INVALIDATED
                        setup.reasons.append(f"Invalidación tras gatillo antes de ejecución: {inv_reason}")
                        updated_setups.append(setup)
                    continue

                # Waiting retest setup lifecycle update
                if setup.is_waiting_retest:
                    previous = setup.last_counted_bar
                    if bar_time is not None and not pd.isna(bar_time) and (
                        previous is None or (timeframe == previous[0] and bar_time > previous[1])
                    ):
                        setup.last_counted_bar = (timeframe, bar_time)
                        setup.bars_active += 1
                    if setup.bars_active >= setup.max_ttl_bars:
                        setup.state = STATE_EXPIRED
                        setup.reasons.append(f"Expirado tras {setup.bars_active} barras sin retesteo")
                        updated_setups.append(setup)
                        continue

                    # Evaluate trigger or invalidation based on setup type
                    if setup.setup_type == SETUP_TYPE_HAMMER_M5_FVG:
                        self._evaluate_setup_1_candle(setup, o, h, l, c)
                    elif setup.setup_type == SETUP_TYPE_EQUILIBRIUM_50:
                        self._evaluate_setup_2_candle(setup, o, h, l, c)
                    elif setup.setup_type == SETUP_TYPE_VOLUME_PROFILE_POC:
                        self._evaluate_setup_3_candle(setup, o, h, l, c)
                    elif setup.setup_type == SETUP_TYPE_VOLUME_IMBALANCE:
                        self._evaluate_setup_4_candle(setup, o, h, l, c)

                    updated_setups.append(setup)

        return updated_setups

    def get_active_setups(self) -> list[InstitutionalSetup]:
        """Returns all setups in WAITING_RETEST, TRIGGER_CONFIRMED, or IN_TRADE."""
        with self._lock:
            return [s for s in self._setups.values() if s.is_active]

    def get_triggered_setups(self) -> list[InstitutionalSetup]:
        """Returns setups that have confirmed their trigger and are ready to execute."""
        with self._lock:
            return [s for s in self._setups.values() if s.is_trigger_confirmed]

    def get_best_trigger_setup(self) -> InstitutionalSetup | None:
        """Returns the highest priority triggered setup for execution."""
        with self._lock:
            triggered = self.get_triggered_setups()
            if not triggered:
                return None
            # Sort by highest risk/reward ratio, then most recent
            triggered.sort(key=lambda s: (s.risk_reward_ratio, s.created_at), reverse=True)
            return triggered[0]

    def mark_in_trade(self, setup_id: str) -> bool:
        """Marks a setup as currently open in a trading position."""
        with self._lock:
            if setup_id in self._setups:
                setup = self._setups[setup_id]
                setup.state = STATE_IN_TRADE
                setup.updated_at = time.time()
                self._active_position_setup_id = setup_id
                return True
            return False

    def mark_invalidated(self, setup_id: str, reason: str = "") -> bool:
        """Marks a setup as invalidated."""
        with self._lock:
            if setup_id in self._setups:
                setup = self._setups[setup_id]
                setup.state = STATE_INVALIDATED
                setup.updated_at = time.time()
                if reason:
                    setup.reasons.append(reason)
                if self._active_position_setup_id == setup_id:
                    self._active_position_setup_id = None
                return True
            return False

    def mark_closed(self, setup_id: str, outcome: str = "CLOSED") -> bool:
        """Cleans up setup state upon position closure."""
        with self._lock:
            if setup_id in self._setups:
                setup = self._setups[setup_id]
                setup.state = outcome
                setup.updated_at = time.time()
                if self._active_position_setup_id == setup_id:
                    self._active_position_setup_id = None
                return True
            return False

    def check_position_invalidation(
        self,
        position: Any,
        current_price: float,
        candle: Union[dict, pd.Series, list, None] = None,
    ) -> tuple[bool, str]:
        """Checks if an open position is tied to an institutional setup and whether invalidation triggered."""
        with self._lock:
            setup_id = getattr(position, "institutional_setup_id", None)
            if not setup_id and hasattr(position, "entry_order_id"):
                order_id = str(position.entry_order_id or "")
                if "inst:" in order_id:
                    setup_id = order_id.split("inst:", 1)[1]
                elif "paper-experiment:inst_" in order_id:
                    setup_id = order_id.split("paper-experiment:", 1)[1]

            if not setup_id or setup_id not in self._setups:
                # Direct price check if invalidation_price exists on position
                inv_price = getattr(position, "invalidation_price", None)
                if inv_price and float(inv_price) > 0:
                    inv_price = float(inv_price)
                    if position.side == "LONG" and current_price < inv_price:
                        return True, f"Precio {current_price:.5f} cruzó precio de invalidación {inv_price:.5f}"
                    elif position.side == "SHORT" and current_price > inv_price:
                        return True, f"Precio {current_price:.5f} cruzó precio de invalidación {inv_price:.5f}"
                return False, ""

            setup = self._setups[setup_id]
            # Asegurar coincidencia direccional estricta (un setup SHORT jamás debe invalidar una posición LONG)
            expected_side = "LONG" if setup.direction.upper() in {"BUY", "LONG"} else "SHORT"
            if getattr(position, "side", "").upper() != expected_side:
                return False, ""

            if setup.is_invalidated:
                return True, f"Setup institucional {setup.setup_id} marcado como invalidado"

            # Strict closed-bar discipline: all setup invalidations (50% line breach, POC adverse close,
            # FVG breakdown, body gap breach) are candle close criteria.
            # If candle is None or marked live, skip candle-close checks to avoid premature tick exits.
            if candle is None:
                return False, ""

            is_live = False
            if isinstance(candle, (dict, pd.Series)):
                is_live = bool(candle.get("is_live", False))
            if is_live:
                return False, ""

            # Check candle conditions on closed bar (evaluates strict body close invalidation rules)
            ohlc = _extract_candle(candle)
            invalidated, reason = self._check_in_trade_invalidation(
                setup, ohlc["open"], ohlc["high"], ohlc["low"], ohlc["close"]
            )
            if invalidated:
                setup.state = STATE_INVALIDATED
                setup.reasons.append(f"Invalidación dinámica: {reason}")
                return True, reason

            return False, ""

    def get_active_levels(self) -> dict[str, Any]:
        """Returns structured active reference levels for the symbol."""
        with self._lock:
            active = self.get_active_setups()
            level_50: float | None = None
            poc: float | None = None
            fvg_bounds: dict[str, float] | None = None
            vi_bounds: dict[str, float] | None = None
            vp_profile: list[dict[str, Any]] | None = None

            for s in reversed(active):
                if s.setup_type == SETUP_TYPE_EQUILIBRIUM_50 and s.level_50:
                    level_50 = s.level_50
                elif s.setup_type == SETUP_TYPE_VOLUME_PROFILE_POC and s.poc_price:
                    poc = s.poc_price
                    if s.volume_profile:
                        vp_profile = s.volume_profile
                elif s.setup_type == SETUP_TYPE_HAMMER_M5_FVG and s.zone_high and s.zone_low:
                    fvg_bounds = {"high": s.zone_high, "low": s.zone_low}
                elif s.setup_type == SETUP_TYPE_VOLUME_IMBALANCE and s.zone_high and s.zone_low:
                    vi_bounds = {"high": s.zone_high, "low": s.zone_low}

            return {
                "symbol": self.symbol,
                "level_50": level_50,
                "poc": poc,
                "fvg_bounds": fvg_bounds,
                "volume_imbalance_bounds": vi_bounds,
                "volume_profile": vp_profile,
                "active_count": len(active),
            }

    def get_active_setups_snapshot(self) -> list[dict[str, Any]]:
        """Returns list of serialized dictionaries of active setups for Web API & Frontend."""
        with self._lock:
            now = time.time()
            snapshots: list[dict[str, Any]] = []
            for s in self._setups.values():
                # Include active setups, and recently invalidated setups (within 10 minutes) for UI feedback
                if s.is_active or (s.is_invalidated and now - s.updated_at < 600):
                    snapshots.append(s.to_dict())
            return snapshots

    def get_summary(self) -> dict[str, Any]:
        """Returns status count summary."""
        with self._lock:
            counts: dict[str, int] = {
                STATE_WAITING_RETEST: 0,
                STATE_TRIGGER_CONFIRMED: 0,
                STATE_INVALIDATED: 0,
                STATE_IN_TRADE: 0,
                STATE_EXPIRED: 0,
            }
            for s in self._setups.values():
                counts[s.state] = counts.get(s.state, 0) + 1
            return {
                "symbol": self.symbol,
                "total_tracked": len(self._setups),
                "counts": counts,
                "active_count": sum(1 for s in self._setups.values() if s.is_active),
            }

    # ========================================================================
    # INTERNAL EVALUATION HELPERS
    # ========================================================================

    def _evaluate_setup_1_candle(
        self, setup: InstitutionalSetup, o: float, h: float, l: float, c: float
    ) -> None:
        """Setup 1: Hammer + M5 FVG."""
        fvg_top = setup.fvg_top or setup.zone_high or setup.key_level
        fvg_bot = setup.fvg_bottom or setup.zone_low or setup.key_level
        sweep_price = setup.sweep_price or setup.stop_loss_price

        if setup.is_long:
            # Invalidation: M5 body closes below FVG bottom or breaks sweep low
            if c < fvg_bot or l < sweep_price:
                setup.state = STATE_INVALIDATED
                setup.reasons.append(f"Invalidado: Cierre M5 {c:.5f} perforó fondo FVG {fvg_bot:.5f}")
                return
            # Trigger: price touches FVG top and holds
            if l <= fvg_top and c >= fvg_bot and c > o:
                setup.state = STATE_TRIGGER_CONFIRMED
                setup.entry_price = round(c, 6)
                setup.reasons.append(f"Gatillo Confirmado: Retesteo FVG {fvg_top:.5f} y vela alcista en {c:.5f}")
        else:
            # SHORT
            if c > fvg_top or h > sweep_price:
                setup.state = STATE_INVALIDATED
                setup.reasons.append(f"Invalidado: Cierre M5 {c:.5f} perforó techo FVG {fvg_top:.5f}")
                return
            if h >= fvg_bot and c <= fvg_top and c < o:
                setup.state = STATE_TRIGGER_CONFIRMED
                setup.entry_price = round(c, 6)
                setup.reasons.append(f"Gatillo Confirmado: Retesteo FVG {fvg_bot:.5f} y vela bajista en {c:.5f}")

    def _evaluate_setup_2_candle(
        self, setup: InstitutionalSetup, o: float, h: float, l: float, c: float
    ) -> None:
        """Setup 2: 50% Equilibrium."""
        level_50 = setup.level_50 or setup.key_level
        anchor_low = setup.anchor_low or setup.stop_loss_price
        anchor_high = setup.anchor_high or setup.stop_loss_price

        if setup.is_long:
            # Invalidation: M5 body closes below 50% line or wick breaks anchor low
            if c < level_50:
                setup.state = STATE_INVALIDATED
                setup.reasons.append(f"Invalidado: Cierre M5 {c:.5f} con cuerpo bajo el 50% ({level_50:.5f})")
                return
            if anchor_low and l < anchor_low:
                setup.state = STATE_INVALIDATED
                setup.reasons.append(f"Invalidado: Mínimo M5 {l:.5f} quebró mecha ancla H1 {anchor_low:.5f}")
                return
            # Trigger: Touched 50% line and closed green above 50% line
            if l <= level_50 and c > level_50 and c > o:
                setup.state = STATE_TRIGGER_CONFIRMED
                setup.entry_price = round(c, 6)
                setup.reasons.append(f"Gatillo Confirmado: Toque 50% ({l:.5f}) y cierre alcista en {c:.5f}")
        else:
            # SHORT
            if c > level_50:
                setup.state = STATE_INVALIDATED
                setup.reasons.append(f"Invalidado: Cierre M5 {c:.5f} con cuerpo sobre el 50% ({level_50:.5f})")
                return
            if anchor_high and h > anchor_high:
                setup.state = STATE_INVALIDATED
                setup.reasons.append(f"Invalidado: Máximo M5 {h:.5f} quebró mecha ancla H1 {anchor_high:.5f}")
                return
            # Trigger: Touched 50% line and closed red below 50% line
            if h >= level_50 and c < level_50 and c < o:
                setup.state = STATE_TRIGGER_CONFIRMED
                setup.entry_price = round(c, 6)
                setup.reasons.append(f"Gatillo Confirmado: Toque 50% ({h:.5f}) y cierre bajista en {c:.5f}")

    def _evaluate_setup_3_candle(
        self, setup: InstitutionalSetup, o: float, h: float, l: float, c: float
    ) -> None:
        """Setup 3: Volume Profile POC."""
        poc = setup.poc_price or setup.key_level

        if setup.is_long:
            # Invalidation: candle closes on adverse side of POC (below POC)
            if c < poc:
                setup.state = STATE_INVALIDATED
                setup.reasons.append(f"Invalidado: Cierre bajo POC ({c:.5f} < {poc:.5f})")
                return
            # Trigger: tested POC and bounced with green body close above POC
            if l <= poc * 1.0005 and c > poc and c > o:
                setup.state = STATE_TRIGGER_CONFIRMED
                setup.entry_price = round(c, 6)
                setup.reasons.append(f"Gatillo Confirmado: Rebote en POC {poc:.5f} con cierre alcista en {c:.5f}")
        else:
            # SHORT
            if c > poc:
                setup.state = STATE_INVALIDATED
                setup.reasons.append(f"Invalidado: Cierre sobre POC ({c:.5f} > {poc:.5f})")
                return
            if h >= poc * 0.9995 and c < poc and c < o:
                setup.state = STATE_TRIGGER_CONFIRMED
                setup.entry_price = round(c, 6)
                setup.reasons.append(f"Gatillo Confirmado: Rebote en POC {poc:.5f} con cierre bajista en {c:.5f}")

    def _evaluate_setup_4_candle(
        self, setup: InstitutionalSetup, o: float, h: float, l: float, c: float
    ) -> None:
        """Setup 4: Volume Imbalance M15."""
        band_top = setup.imbalance_top or setup.zone_high or setup.key_level
        band_bot = setup.imbalance_bottom or setup.zone_low or setup.key_level

        if setup.is_long:
            # Invalidation: closes with body below band bottom
            if c < band_bot:
                setup.state = STATE_INVALIDATED
                setup.reasons.append(f"Invalidado: Cierre M15 {c:.5f} bajo base de desbalance {band_bot:.5f}")
                return
            # Trigger: tested band and closed green outside band in original trend
            if l <= band_top and c > band_top and c > o:
                setup.state = STATE_TRIGGER_CONFIRMED
                setup.entry_price = round(c, 6)
                setup.reasons.append(f"Gatillo Confirmado: Retesteo {band_top:.5f} y cierre alcista en {c:.5f}")
        else:
            # SHORT
            if c > band_top:
                setup.state = STATE_INVALIDATED
                setup.reasons.append(f"Invalidado: Cierre M15 {c:.5f} sobre techo de desbalance {band_top:.5f}")
                return
            if h >= band_bot and c < band_bot and c < o:
                setup.state = STATE_TRIGGER_CONFIRMED
                setup.entry_price = round(c, 6)
                setup.reasons.append(f"Gatillo Confirmado: Retesteo {band_bot:.5f} y cierre bajista en {c:.5f}")

    def _check_in_trade_invalidation(
        self, setup: InstitutionalSetup, o: float, h: float, l: float, c: float
    ) -> tuple[bool, str]:
        """Evaluates whether an active trade should be closed protectively due to setup invalidation."""
        if setup.setup_type == SETUP_TYPE_EQUILIBRIUM_50:
            level = setup.level_50 or setup.key_level
            if setup.is_long and c < level:
                return True, f"Cierre M5 ({c:.5f}) por debajo de línea 50% ({level:.5f})"
            elif setup.is_short and c > level:
                return True, f"Cierre M5 ({c:.5f}) por encima de línea 50% ({level:.5f})"
        elif setup.setup_type == SETUP_TYPE_VOLUME_PROFILE_POC:
            poc = setup.poc_price or setup.key_level
            if setup.is_long and c < poc:
                return True, f"Cierre ({c:.5f}) por debajo del POC ({poc:.5f})"
            elif setup.is_short and c > poc:
                return True, f"Cierre ({c:.5f}) por encima del POC ({poc:.5f})"
        elif setup.setup_type == SETUP_TYPE_HAMMER_M5_FVG:
            fvg_bot = setup.fvg_bottom or setup.zone_low or setup.key_level
            fvg_top = setup.fvg_top or setup.zone_high or setup.key_level
            if setup.is_long and c < fvg_bot:
                return True, f"Cierre M5 ({c:.5f}) perforó fondo FVG ({fvg_bot:.5f})"
            elif setup.is_short and c > fvg_top:
                return True, f"Cierre M5 ({c:.5f}) perforó techo FVG ({fvg_top:.5f})"
        elif setup.setup_type == SETUP_TYPE_VOLUME_IMBALANCE:
            band_bot = setup.imbalance_bottom or setup.zone_low or setup.key_level
            band_top = setup.imbalance_top or setup.zone_high or setup.key_level
            if setup.is_long and c < band_bot:
                return True, f"Cierre M15 ({c:.5f}) atravesó borde inferior del desbalance ({band_bot:.5f})"
            elif setup.is_short and c > band_top:
                return True, f"Cierre M15 ({c:.5f}) atravesó borde superior del desbalance ({band_top:.5f})"
        return False, ""

    def _normalize_setup(self, raw_setup: Any) -> InstitutionalSetup | None:
        """Converts raw setup instance from any module to our InstitutionalSetup."""
        if isinstance(raw_setup, InstitutionalSetup):
            return raw_setup
        if hasattr(raw_setup, "setup_id") and hasattr(raw_setup, "setup_type"):
            return InstitutionalSetup(
                setup_id=str(raw_setup.setup_id),
                setup_type=str(raw_setup.setup_type),
                symbol=str(getattr(raw_setup, "symbol", self.symbol)),
                direction=str(getattr(raw_setup, "direction", "buy")),
                state=str(getattr(raw_setup, "state", STATE_WAITING_RETEST)),
                timeframe_origin=str(getattr(raw_setup, "timeframe_origin", "1h")),
                created_at=float(getattr(raw_setup, "created_at", time.time())),
                key_level=float(getattr(raw_setup, "key_level", 0.0) or 0.0),
                entry_price=float(getattr(raw_setup, "entry_price", 0.0) or 0.0),
                stop_loss_price=float(getattr(raw_setup, "stop_loss_price", 0.0) or 0.0),
                take_profit_price=float(getattr(raw_setup, "take_profit_price", 0.0) or 0.0),
                zone_high=getattr(raw_setup, "zone_high", None),
                zone_low=getattr(raw_setup, "zone_low", None),
                zone_color=getattr(raw_setup, "zone_color", None),
                volume_profile=getattr(raw_setup, "volume_profile", None),
                anchor_high=getattr(raw_setup, "anchor_high", None),
                anchor_low=getattr(raw_setup, "anchor_low", None),
                anchor_open=getattr(raw_setup, "anchor_open", None),
                anchor_close=getattr(raw_setup, "anchor_close", None),
                level_50=getattr(raw_setup, "level_50", None),
                poc_price=getattr(raw_setup, "poc_price", None),
                fvg_top=getattr(raw_setup, "fvg_top", None),
                fvg_bottom=getattr(raw_setup, "fvg_bottom", None),
                imbalance_top=getattr(raw_setup, "imbalance_top", None),
                imbalance_bottom=getattr(raw_setup, "imbalance_bottom", None),
                sweep_price=getattr(raw_setup, "sweep_price", None),
                bos_price=getattr(raw_setup, "bos_price", None),
                invalidation_price=getattr(raw_setup, "invalidation_price", None),
                invalidation_rule=getattr(raw_setup, "invalidation_rule", None),
                reasons=list(getattr(raw_setup, "reasons", []) or []),
                bars_active=int(getattr(raw_setup, "bars_active", 0) or 0),
                max_ttl_bars=int(getattr(raw_setup, "max_ttl_bars", 36) or 36),
                updated_at=time.time(),
                metadata=dict(getattr(raw_setup, "metadata", {}) or {}),
            )
        return None

    def _find_duplicate_setup_id(self, setup: InstitutionalSetup) -> str | None:
        """Finds if an equivalent active setup is already tracked."""
        for existing_id, existing in self._setups.items():
            if not existing.is_active:
                continue
            if existing.setup_type == setup.setup_type and existing.direction == setup.direction:
                # Same anchor or key level within 0.1% tolerance
                if existing.key_level > 0 and setup.key_level > 0:
                    diff = abs(existing.key_level - setup.key_level) / existing.key_level
                    if diff < 0.001 and abs(existing.created_at - setup.created_at) < 60:
                        return existing_id
        return None

    def _prune_history_if_needed(self) -> None:
        """Keeps tracked setups within reasonable memory bounds."""
        if len(self._setups) <= self._max_history:
            return
        # Prune oldest non-active setups
        non_active = [s for s in self._setups.values() if not s.is_active]
        non_active.sort(key=lambda s: s.created_at)
        to_remove = len(self._setups) - self._max_history
        for s in non_active[:to_remove]:
            self._setups.pop(s.setup_id, None)
