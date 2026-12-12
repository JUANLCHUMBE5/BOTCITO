from __future__ import annotations

from datetime import datetime, timezone

from backend.config.config import StrategyConfig
from backend.storage.models import Position


class MomentumStrategy:
    def __init__(self, config: StrategyConfig) -> None:
        self.config = config

    def select_leverage(self, decision_score: float) -> float:
        capped_max = min(self.config.leverage_max, self.config.leverage_cap)
        capped_mid = min(self.config.leverage_mid, capped_max)
        capped_min = min(self.config.leverage_min, capped_mid)

        if decision_score >= self.config.leverage_high_score:
            return max(1.0, capped_max)
        if decision_score >= self.config.leverage_mid_score:
            return max(1.0, capped_mid)
        return max(1.0, capped_min)

    def estimate_liquidation_price(self, entry_price: float, leverage: float) -> float:
        if leverage <= 1.0:
            return 0.0
        liquidation_factor = max(
            0.0,
            1 - (1 / leverage) + self.config.maintenance_margin_pct,
        )
        return entry_price * liquidation_factor

    def estimate_short_liquidation_price(self, entry_price: float, leverage: float) -> float:
        if leverage <= 1.0:
            return 0.0
        liquidation_factor = max(1.0, 1 + (1 / leverage) - self.config.maintenance_margin_pct)
        return entry_price * liquidation_factor

    def build_position(
        self,
        account_name: str,
        symbol: str,
        quantity: float,
        entry_price: float,
        cost_usdt: float,
        leverage: float,
        margin_used_usdt: float,
        mode: str,
        row,
        side: str = "LONG",
        order_id: str | None = None,
        market_regime: str = "normal",
    ) -> Position:
        stop_loss_pct = self.calculate_stop_loss_pct(symbol, row, market_regime)
        take_profit_pct = self.config.value_for_symbol(symbol, "take_profit_pct", self.config.take_profit_pct)
        tp_price = (
            entry_price * (1 + take_profit_pct)
            if side == "LONG" and take_profit_pct > 0
            else (entry_price * (1 - take_profit_pct) if take_profit_pct > 0 else 0.0)
        )
        now_iso = datetime.now(timezone.utc).isoformat()
        return Position(
            account_name=account_name,
            symbol=symbol,
            quantity=quantity,
            initial_quantity=quantity,
            entry_price=entry_price,
            cost_usdt=cost_usdt,
            stop_loss_price=entry_price * (1 - stop_loss_pct) if side == "LONG" else entry_price * (1 + stop_loss_pct),
            take_profit_price=tp_price,
            mode=mode,
            side=side,
            leverage=leverage,
            margin_used_usdt=margin_used_usdt,
            liquidation_price=self.estimate_liquidation_price(entry_price, leverage) if side == "LONG" else self.estimate_short_liquidation_price(entry_price, leverage),
            highest_price=entry_price,
            trailing_stop_price=0.0,
            opened_at=now_iso,
            last_funding_at=None,
            entry_order_id=order_id,
        )

    def calculate_stop_loss_pct(self, symbol: str, row, market_regime: str = "normal") -> float:
        fixed_override = self.config.value_for_symbol(symbol, "fixed_stop_loss_pct", 0.0)
        if fixed_override > 0:
            return fixed_override

        atr_pct = max(float(row["atr_pct"]), 0.0001)
        stop_loss_pct = max(self.config.stop_loss_pct, atr_pct * self.config.atr_stop_loss_multiplier)
        regime_sl_factor = {
            "compresion": 0.8,
            "sobreextendido": 0.7,
            "tendencia_alcista": 1.2,
            "bajista": 1.2,
            "rango_constructivo": 1.0,
            "mixto": 0.9,
        }.get(market_regime, 1.0)
        return stop_loss_pct * regime_sl_factor

    def evaluate_position(self, position: Position, row, jpy_usd_rate: float = 0.0) -> dict[str, float | str | bool]:
        from backend.services.position_evaluator import evaluate_long_position, evaluate_short_position

        if position.side == "SHORT":
            return evaluate_short_position(position, row, self.config, jpy_usd_rate=jpy_usd_rate)
        return evaluate_long_position(position, row, self.config, jpy_usd_rate=jpy_usd_rate)
