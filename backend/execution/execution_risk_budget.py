"""Cálculo del presupuesto de riesgo por entrada (compartido PAPER/real)."""

from __future__ import annotations


def calculate_entry_risk_budget(
    *,
    free_balance: float,
    capital_fraction: float,
    account_trade_cap: float,
    daily_loss_limit: float,
    daily_realized_pnl: float,
    paper_symbol_risk_cap: float = 0.0,
    paper_mode: bool = False,
) -> float:
    """Resolve entry risk budget, permitting a symbol-scoped PAPER cap only."""
    free_balance = max(0.0, float(free_balance))
    if paper_mode and paper_symbol_risk_cap > 0:
        # This explicit PAPER cap overrides account and percentage sizing only for
        # the configured symbol; free balance and the remaining daily limit still bind.
        risk_budget = min(free_balance, float(paper_symbol_risk_cap))
    else:
        risk_budget = free_balance * float(capital_fraction)
        if account_trade_cap > 0:
            risk_budget = min(risk_budget, float(account_trade_cap))

    if daily_loss_limit > 0:
        remaining_daily_risk = max(0.0, float(daily_loss_limit) + float(daily_realized_pnl))
        risk_budget = min(risk_budget, remaining_daily_risk)
    return max(0.0, risk_budget)

__all__ = ["calculate_entry_risk_budget"]
