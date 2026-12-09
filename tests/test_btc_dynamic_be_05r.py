from __future__ import annotations

import pandas as pd
from backend.config import load_config
from backend.risk.strategy import MomentumStrategy
from backend.services.position_evaluator import evaluate_long_position
from backend.storage.models import Position


def test_btc_breakeven_requires_05r_dynamic_distance() -> None:
    cfg = load_config().strategy
    pos = Position(
        account_name="demo",
        symbol="BTCUSDTm",
        side="LONG",
        quantity=0.01,
        initial_quantity=0.01,
        mode="demo",
        entry_price=46503.88,
        stop_loss_price=46235.50,  # initial_sl_dist = 268.38 -> 0.5R = 134.19 (46638.07)
        take_profit_price=47171.90,
        cost_usdt=465.0388,
        opened_at="2026-12-07T00:13:33+00:00",
    )
    # +$8.44 move (like 797569065) must NOT trigger BE (< 0.5R = +134.19)
    row_early = pd.Series({"close": 46512.32, "bid": 46512.32, "ask": 46518.0, "atr_14": 20.0, "spread_price": 5.68})
    evaluate_long_position(pos, row_early, cfg)
    assert pos.breakeven_armed is False
    assert pos.stop_loss_price == 46235.50

    # >= 1.1R (+300.00 -> 46803.88) triggers BE and locks >= +0.25R
    row_one_r = pd.Series({"close": 46803.88, "bid": 46803.88, "ask": 46809.0, "atr_14": 20.0, "spread_price": 5.68})
    evaluate_long_position(pos, row_one_r, cfg)
    assert pos.breakeven_armed is True
    assert pos.stop_loss_price >= pos.entry_price + 0.25 * 268.38 - 1e-6
