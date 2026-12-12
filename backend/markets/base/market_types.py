from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class MarketCategory(str, Enum):
    GOLD = "gold"
    FOREX = "forex"
    CRYPTO = "crypto"
    INDICES = "indices"
    EQUITIES = "equities"
    ENERGY = "energy"
    GENERAL = "general"


class MarketSessionState(str, Enum):
    OPEN_ACTIVE = "open_active"          # Mercado abierto con volumen y volatilidad adecuada
    OPEN_SLOW = "open_slow"              # Mercado abierto pero en horario de baja liquidez
    ROLLOVER_PAUSE = "rollover_pause"    # En receso / cambio de día interbancario (spread alto)
    CLOSED = "closed"                    # Mercado cerrado (fin de semana o fuera de horario)


@dataclass
class MarketSessionInfo:
    category: MarketCategory
    symbol: str
    state: MarketSessionState
    is_tradable: bool
    current_session: str
    reason: str
    spread_multiplier_tolerance: float = 1.0


@dataclass
class MarketAnalysisResult:
    symbol: str
    category: MarketCategory
    timestamp: datetime
    session_info: MarketSessionInfo
    action: str  # "LONG", "SHORT", "HOLD"
    score: float
    confidence: float
    setup_name: str
    stop_loss_price: float | None = None
    take_profit_price: float | None = None
    entry_price: float | None = None
    reasons: list[str] = field(default_factory=list)
    indicators_snapshot: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class MarketRiskParameters:
    symbol: str
    category: MarketCategory
    min_stop_distance_points: float
    fixed_stop_loss_pct: float
    trailing_activation_pct: float
    trailing_distance_pct: float
    breakeven_trigger_pct: float
    max_unprotected_hold_minutes: int
    loss_cooldown_minutes: float
    profit_lock_activation_usd: float
    profit_lock_floor_usd: float
    trade_volume_lots: float
    max_spread_pct: float
    leverage: float
