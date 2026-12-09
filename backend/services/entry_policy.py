from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from backend.config.config import StrategyConfig


def entry_score_allowed(score: float, minimum_score: float, experiment_active: bool) -> bool:
    return experiment_active or score >= minimum_score


def market_friction_allowed(value: float, maximum: float, experiment_active: bool) -> bool:
    return experiment_active or value <= maximum


def profit_lock_floor(strategy: StrategyConfig, stats: Mapping[str, Any]) -> float:
    peak = float(stats.get("peak_realized_pnl", 0.0))
    if strategy.daily_profit_lock_activation_usd > 0 and peak >= strategy.daily_profit_lock_activation_usd:
        return peak * strategy.daily_profit_lock_retain_ratio
    return 0.0


def daily_entry_rejection(strategy: StrategyConfig, stats: Mapping[str, Any]) -> str:
    entries = int(stats["entries"])
    realized = float(stats["realized_pnl"])
    if 0 < strategy.max_daily_entries <= entries:
        return f"límite diario de entradas alcanzado ({entries}/{strategy.max_daily_entries})"
    if 0 < strategy.daily_profit_target_usd <= realized:
        return f"objetivo diario alcanzado ({realized:.2f} USD)"
    floor = profit_lock_floor(strategy, stats)
    if floor > 0 and realized <= floor:
        peak = float(stats.get("peak_realized_pnl", 0.0))
        return f"seguro de ganancia diaria activo: pico {peak:.2f}, piso {floor:.2f}, actual {realized:.2f} USD"
    return ""


def market_entry_rejection(
    strategy: StrategyConfig,
    *,
    market_ok: bool,
    market_reason: str,
    spread: float,
    slippage: float,
    experiment_active: bool,
    macro_status: Callable[[], tuple[bool, str]],
    news_reason: str = "",
) -> str:
    if not market_ok:
        return market_reason
    if not experiment_active:
        blocked, reason = macro_status()
        if blocked:
            return reason
        if news_reason:
            return news_reason
    if not market_friction_allowed(spread, strategy.spread_limit_pct, experiment_active):
        return f"spread alto ({spread:.4f})"
    if not market_friction_allowed(slippage, strategy.slippage_limit_pct, experiment_active):
        return f"slippage alto ({slippage:.4f})"
    return ""
