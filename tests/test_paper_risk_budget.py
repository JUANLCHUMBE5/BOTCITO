import pytest

from backend.config import load_config, validate_config
from backend.execution.execution import calculate_entry_risk_budget


def test_symbol_paper_cap_can_exceed_account_fraction_but_is_daily_capped():
    budget = calculate_entry_risk_budget(
        free_balance=35.98,
        capital_fraction=0.01,
        account_trade_cap=10.0,
        daily_loss_limit=30.0,
        daily_realized_pnl=-1.03,
        paper_symbol_risk_cap=30.0,
        paper_mode=True,
    )
    assert budget == 28.97


def test_paper_cap_does_not_apply_to_other_symbols_or_real_mode():
    kwargs = dict(
        free_balance=35.98,
        capital_fraction=0.01,
        account_trade_cap=10.0,
        daily_loss_limit=30.0,
        daily_realized_pnl=0.0,
    )
    assert calculate_entry_risk_budget(
        **kwargs, paper_symbol_risk_cap=30.0, paper_mode=False
    ) == pytest.approx(0.3598)
    assert calculate_entry_risk_budget(
        **kwargs, paper_symbol_risk_cap=0.0, paper_mode=True
    ) == pytest.approx(0.3598)


def test_paper_symbol_cap_never_exceeds_remaining_daily_loss_limit():
    budget = calculate_entry_risk_budget(
        free_balance=35.98,
        capital_fraction=0.01,
        account_trade_cap=10.0,
        daily_loss_limit=30.0,
        daily_realized_pnl=-28.0,
        paper_symbol_risk_cap=30.0,
        paper_mode=True,
    )
    assert budget == 2.0


def test_paper_risk_cap_rejects_real_mode_configuration():
    config = load_config()
    config.trading_mode = "real"
    config.strategy.symbol_overrides.setdefault("XAUUSDm", {})[
        "paper_max_trade_risk_usd"
    ] = 30.0
    config.whale_flow.paper_only = False
    config.ml_filter.paper_only = False

    with pytest.raises(ValueError, match="paper_max_trade_risk_usd.*solo puede usarse en modo paper"):
        validate_config(config)


def test_demo_mt5_mode_accepts_test_only_filters_without_paper_sizing_override():
    config = load_config()
    config.trading_mode = "demo"

    validate_config(config)
