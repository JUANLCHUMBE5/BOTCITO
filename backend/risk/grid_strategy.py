from __future__ import annotations

from dataclasses import dataclass, field
import logging
import time
from typing import Any, Sequence

from backend.config.config import GridConfig, AppConfig
from backend.storage.models import Position


@dataclass
class GridLevel:
    level_index: int
    price: float
    side: str  # "LONG" (buy lower) o "SHORT" (sell higher)
    active: bool = True
    filled: bool = False
    open_order_id: str | None = None
    filled_price: float | None = None


@dataclass
class GridState:
    symbol: str
    center_price: float
    lower_bound: float
    upper_bound: float
    spacing: float
    levels: list[GridLevel] = field(default_factory=list)
    in_range: bool = True
    last_rebuild_time: float = 0.0
    range_quality: float = 60.0
    total_grid_trades: int = 0
    realized_grid_pnl: float = 0.0


class AdaptiveGridStrategy:
    """
    Estrategia de Grilla Inteligente Adaptativa.
    Calcula niveles dinámicos alrededor del precio central basado en ATR y Bandas de Bollinger.
    Compra en niveles inferiores del rango y vende en niveles superiores, con micro-TPs y
    protección de salida en caso de ruptura del rango lateral.
    """

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.grid_config: GridConfig = getattr(config, "grid", GridConfig())
        self.logger = logging.getLogger("AdaptiveGridStrategy")
        self._grid_states: dict[str, GridState] = {}

    def get_or_create_grid_state(
        self,
        symbol: str,
        current_price: float,
        atr: float,
        b_upper: float,
        b_lower: float,
        regime: str,
    ) -> GridState:
        now = time.time()
        state = self._grid_states.get(symbol)

        # Recalibrar si no existe, o si pasaron más de 30 min, o si el precio escapó del rango
        needs_rebuild = (
            state is None
            or (now - state.last_rebuild_time > 1800)
            or (current_price > state.upper_bound * 1.01 or current_price < state.lower_bound * 0.99)
        )

        if needs_rebuild:
            state = self.build_grid(symbol, current_price, atr, b_upper, b_lower, regime)
            self._grid_states[symbol] = state

        return state

    def build_grid(
        self,
        symbol: str,
        current_price: float,
        atr: float,
        b_upper: float,
        b_lower: float,
        regime: str,
    ) -> GridState:
        half_range = max(atr * self.grid_config.grid_range_atr_multiplier, current_price * 0.005)
        if b_upper > b_lower and b_upper > 0:
            upper_bound = max(b_upper, current_price + half_range * 0.5)
            lower_bound = min(b_lower, current_price - half_range * 0.5)
        else:
            upper_bound = current_price + half_range
            lower_bound = current_price - half_range

        center_price = (upper_bound + lower_bound) / 2.0
        total_span = max(upper_bound - lower_bound, current_price * 0.002)
        num_levels = max(3, min(15, self.grid_config.grid_levels))
        spacing = total_span / (num_levels + 1)

        levels: list[GridLevel] = []
        for i in range(1, num_levels + 1):
            lvl_price = lower_bound + i * spacing
            side = "LONG" if lvl_price < center_price else "SHORT"
            levels.append(GridLevel(level_index=i, price=round(lvl_price, 6), side=side))

        is_range_regime = regime in {"rango", "rango_constructivo", "mixto", "lateral"}
        range_quality = 70.0 if is_range_regime else 35.0

        state = GridState(
            symbol=symbol,
            center_price=center_price,
            lower_bound=lower_bound,
            upper_bound=upper_bound,
            spacing=spacing,
            levels=levels,
            in_range=is_range_regime,
            last_rebuild_time=time.time(),
            range_quality=range_quality,
        )
        self.logger.info(
            "Grilla construida para %s: Centro=%.5f | Rango=[%.5f, %.5f] | Spacing=%.5f (%d niveles)",
            symbol, center_price, lower_bound, upper_bound, spacing, len(levels)
        )
        return state

    def evaluate_entry(
        self,
        symbol: str,
        current_price: float,
        row: Any,
        open_positions: Sequence[Position],
    ) -> tuple[bool, str, float, float, str]:
        """
        Evalúa si el precio actual activa una orden de grilla.
        Retorna: (should_enter, side, sl_price, tp_price, reason)
        """
        atr = float(getattr(row, "atr", 0.0) or current_price * 0.002)
        b_upper = float(getattr(row, "bb_upper", 0.0) or 0.0)
        b_lower = float(getattr(row, "bb_lower", 0.0) or 0.0)
        regime = str(getattr(row, "market_regime", "rango"))

        state = self.get_or_create_grid_state(symbol, current_price, atr, b_upper, b_lower, regime)

        # Si el mercado está en tendencia fuerte y no es rango, no añadir grilla
        if regime in {"alcista_fuerte", "bajista_fuerte", "expansion_volatil"} and state.range_quality < self.grid_config.min_range_quality:
            return False, "NONE", 0.0, 0.0, "regime_not_range"

        symbol_positions = [p for p in open_positions if p.symbol == symbol]
        if len(symbol_positions) >= self.grid_config.grid_max_open_levels:
            return False, "NONE", 0.0, 0.0, "max_grid_levels_reached"

        tolerance = state.spacing * 0.45
        for lvl in state.levels:
            if abs(current_price - lvl.price) <= tolerance:
                already_occupied = any(abs(p.entry_price - lvl.price) <= tolerance for p in symbol_positions)
                if not already_occupied:
                    side = lvl.side
                    tp_distance = max(state.spacing * 0.8, current_price * self.grid_config.grid_take_profit_pct)
                    sl_distance = max(state.spacing * 2.5, current_price * self.grid_config.grid_stop_loss_pct)

                    if side == "LONG":
                        tp_price = current_price + tp_distance
                        sl_price = state.lower_bound - (sl_distance * 0.5)
                    else:
                        tp_price = current_price - tp_distance
                        sl_price = state.upper_bound + (sl_distance * 0.5)

                    reason = f"grid_level_{lvl.level_index}_{side.lower()}"
                    return True, side, round(sl_price, 6), round(tp_price, 6), reason

        return False, "NONE", 0.0, 0.0, "no_grid_level_hit"

    def evaluate_exit(self, position: Position, current_price: float) -> dict[str, Any]:
        """
        Evalúa si la posición de grilla debe cerrarse por Take Profit de nivel o Stop de ruptura de rango.
        """
        side = position.side

        # 1. Take Profit
        if side == "LONG" and position.take_profit_price and current_price >= position.take_profit_price:
            return {"close": True, "reason": "grid_take_profit", "close_ratio": 1.0}
        if side == "SHORT" and position.take_profit_price and current_price <= position.take_profit_price:
            return {"close": True, "reason": "grid_take_profit", "close_ratio": 1.0}

        # 2. Stop Loss por ruptura de rango
        if side == "LONG" and position.stop_loss_price and current_price <= position.stop_loss_price:
            return {"close": True, "reason": "grid_range_breakout_stop", "close_ratio": 1.0}
        if side == "SHORT" and position.stop_loss_price and current_price >= position.stop_loss_price:
            return {"close": True, "reason": "grid_range_breakout_stop", "close_ratio": 1.0}

        return {"close": False, "reason": "hold", "close_ratio": 0.0}
