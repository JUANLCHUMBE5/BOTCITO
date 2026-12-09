from __future__ import annotations

from typing import Any
import pandas as pd

from backend.config.config import AppConfig
from backend.config.formatters import build_pnl_lines, build_status_lines
from backend.storage.models import Position
from backend.risk.risk import (
    calculate_position_metrics,
    cooldown_remaining_minutes,
    is_cooldown_active,
)
from backend.storage.storage import Storage


def build_market_snapshot_dict(
    symbol: str,
    row: pd.Series,
    position: Position | None,
    estimated_equity: float,
    note: str,
    market_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    market_context = market_context or {}
    return {
        "symbol": symbol,
        "price": float(row["close"]),
        "rsi": float(row.get("rsi_14", 50.0)),
        "macd": float(row.get("macd", 0.0)),
        "volume_ratio": float(row.get("volume_ratio", 1.0)),
        "atr_pct": float(row.get("atr_pct", 0.0)),
        "equity": estimated_equity,
        "status": note if position is None else "position_open",
        "position_qty": 0.0 if position is None else float(position.quantity),
        "position_entry": 0.0 if position is None else float(position.entry_price),
        "position_side": "" if position is None else position.side,
        "position_sl": 0.0 if position is None else float(position.stop_loss_price),
        "position_tp": 0.0 if position is None else float(position.take_profit_price),
        "market_regime": str(market_context.get("market_regime", "desconocido")),
        "risk_state": str(market_context.get("risk_state", "normal")),
        "trend_15m_aligned": str(bool(market_context.get("trend_15m_aligned", False))),
        "trend_15m_bearish": market_context.get("trend_15m_bearish"),
        "trend_1h_bearish": market_context.get("trend_1h_bearish"),
        "trend_1h_aligned": str(bool(market_context.get("trend_1h_aligned", False))),
        "zone_long_probability": float(market_context.get("zone_long_probability", 0.0)),
        "zone_short_probability": float(market_context.get("zone_short_probability", 0.0)),
        "zone_long_grade": int(market_context.get("zone_long_grade", 0)),
        "zone_short_grade": int(market_context.get("zone_short_grade", 0)),
        "next_long_liquidity": float(market_context.get("next_long_liquidity", 0.0)),
        "next_short_liquidity": float(market_context.get("next_short_liquidity", 0.0)),
        "session_direction": str(market_context.get("session_direction", "NEUTRAL")),
        "session_continuation_probability": float(market_context.get("session_continuation_probability", 50.0)),
        "whale_flow": market_context.get("whale_flow"),
    }


def get_trader_status_lines(
    app_config: AppConfig,
    account_name: str,
    symbol: str,
    snapshot: dict[str, Any],
    position: Position | None,
    contract_size: float,
    state: Any,
    controller: Any,
    trade_amount_usdt: float,
) -> list[str]:
    metrics = calculate_position_metrics(float(snapshot.get("price", 0.0)), position, contract_size)
    return build_status_lines(
        account_name=account_name,
        trading_mode=app_config.trading_mode,
        symbol=symbol,
        market_type=app_config.market_type,
        margin_mode=app_config.margin_mode,
        exchange_leverage=app_config.exchange_leverage,
        snapshot=snapshot,
        position=position,
        position_metrics=metrics,
        state_balance_usdt=state.paper_balance_usdt,
        state_xrp_balance=state.paper_xrp_balance,
        trade_amount_usdt=trade_amount_usdt,
        profile=controller.get_profile(),
        capital_fraction=controller.get_capital_fraction(),
        history_weight=controller.get_history_weight(),
        post_profit_active=is_cooldown_active(state.post_profit_cooldown_until),
        post_profit_remaining=cooldown_remaining_minutes(state.post_profit_cooldown_until),
        post_loss_active=is_cooldown_active(state.post_loss_cooldown_until),
        post_loss_remaining=cooldown_remaining_minutes(state.post_loss_cooldown_until),
        is_paused=controller.is_paused(),
        display_currency=app_config.display_currency,
        rate=app_config.quote_to_display_rate,
    )


def get_trader_pnl_lines(storage: Storage, account_name: str, app_config: AppConfig) -> list[str]:
    trades = storage.get_trades_today(account_name)
    return build_pnl_lines(
        account_name=account_name,
        trades=trades,
        display_currency=app_config.display_currency,
        rate=app_config.quote_to_display_rate,
    )
