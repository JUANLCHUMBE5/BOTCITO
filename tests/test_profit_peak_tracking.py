from datetime import datetime, timezone
from types import SimpleNamespace

import pandas as pd

from backend.services.position_evaluator import _apply_small_profit_protection
from backend.storage.models import Position


def test_small_peak_improvements_update_peak_without_resetting_stagnation_clock():
    old_peak_at = "2026-10-09T10:00:00+00:00"
    position = Position(
        account_name="demo",
        symbol="BTCUSDm",
        quantity=0.1,
        initial_quantity=0.1,
        entry_price=10.0,
        cost_usdt=100.0,
        stop_loss_price=9.0,
        take_profit_price=12.0,
        mode="demo",
        favorable_peak_pnl_usd=0.50,
        favorable_peak_at=old_peak_at,
    )
    config = SimpleNamespace(
        profit_peak_improvement_usd=0.20,
        profit_lock_activation_usd=100.0,
        value_for_symbol=lambda _symbol, key, default: {
            "profit_peak_improvement_usd": 0.20,
            "profit_lock_activation_usd": 100.0,
        }.get(key, default),
    )

    _apply_small_profit_protection(
        position,
        pd.Series({"close": 10.065, "atr_pct": 0.01}),
        config,
        favorable_price=10.065,
    )

    assert round(position.favorable_peak_pnl_usd, 2) == 0.65
    assert position.favorable_peak_at == old_peak_at
