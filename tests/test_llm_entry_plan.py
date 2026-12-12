from types import SimpleNamespace
from unittest.mock import Mock
import logging
import math

import pytest

from backend.config import load_config
from backend.execution.execution import OrderExecutor
from backend.risk.risk import AccountState


def executor():
    config = load_config()
    config.trading_mode = "demo"
    config.mt5.demo_risk_sized_lots = False
    config.accounts[0].trade_amount_usdt = 10.0
    config.strategy.symbol_overrides["XAUUSDm"] = {
        "trade_volume_lots": 0.02, "max_initial_loss_usd": 0.0,
        "min_trade_volume_lots": 0.01, "max_risk_per_trade_pct": 0.06,
        "open_fee_rate": 0.0, "take_profit_pct": 0.0,
    }
    client = Mock()
    client.get_contract_size.return_value = 100.0
    client.get_symbol_spec.return_value = {"volume_min": 0.01}
    client.normalize_amount.side_effect = lambda symbol, amount: math.floor(amount * 100) / 100
    client.calculate_margin.return_value = 2.0
    strategy = Mock()
    strategy.calculate_stop_loss_pct.return_value = 0.01
    obj = OrderExecutor(config, config.accounts[0], "XAUUSDm", "test",
        client, strategy, Mock(), Mock(), logging.getLogger("test"))
    return obj


def invoke(obj, decision=None, **kwargs):
    return obj.execute_entry("LONG", decision or SimpleNamespace(stop_loss_price=99, take_profit_price=102),
        100, 100, {}, {}, AccountState(35.98), 2.5, **kwargs)


def test_preview_has_actual_size_and_risk_without_order_or_storage_writes():
    obj = executor()
    plan = invoke(obj, preview_only=True)
    assert plan["quantity_lots"] == 0.04
    assert plan["stop_loss_price"] == 99
    assert plan["take_profit_price"] == 102
    assert plan["risk_usd"] == pytest.approx(4)
    assert plan["margin_usd"] == 2
    obj.client.create_market_buy.assert_not_called()
    obj.storage.upsert_position.assert_not_called()
    obj.strategy.build_position.assert_not_called()


def test_no_fixed_tp_is_explicit_trailing_policy():
    plan = invoke(executor(), SimpleNamespace(stop_loss_price=99, take_profit_price=0), preview_only=True)
    assert plan["take_profit_price"] == 0
    assert plan["exit_policy"] == "stop_and_trailing_no_fixed_tp"


def test_changed_plan_blocks_before_broker_order():
    obj = executor()
    plan = invoke(obj, preview_only=True)
    plan["quantity_lots"] = 0.01
    assert invoke(obj, reviewed_plan=plan) is None
    obj.client.create_market_buy.assert_not_called()


def test_reviewed_plan_matches_broker_and_persisted_stops(monkeypatch):
    from backend.storage.models import Position
    monkeypatch.setattr("backend.execution.execution_dispatch.time.sleep", lambda _: None)
    monkeypatch.setattr("MetaTrader5.order_calc_profit", lambda *args: -2.0)
    obj = executor()
    obj.app_config.telegram.notify_buys = False
    obj.client.validate_symbol_market.return_value = (True, "ok")
    obj.client.create_market_buy.return_value = {"id": "test-only", "price": 100, "volume": 0.02}
    obj.strategy.build_position.return_value = Position("test", "XAUUSDm", 0.02, 0.02,
        100, 200, 98, 0, "demo", entry_order_id="test-only")
    decision = SimpleNamespace(stop_loss_price=99, take_profit_price=102, score=80,
        confidence="test", reason="test")
    plan = invoke(obj, decision, preview_only=True)
    position = invoke(obj, decision, reviewed_plan=plan)
    assert position.stop_loss_price == plan["stop_loss_price"]
    assert position.initial_stop_loss_price == position.stop_loss_price
    assert position.take_profit_price == plan["take_profit_price"]
    params = obj.client.create_market_buy.call_args.kwargs["params"]
    assert params["sl"] == position.stop_loss_price
    assert params["tp"] == position.take_profit_price
    assert obj.client.modify_position_stops.call_args.args[-2:] == (99, 102)


def test_invalid_stop_falls_back_to_floor_and_insufficient_margin_blocks_preview():
    obj = executor()
    plan = invoke(obj, SimpleNamespace(stop_loss_price=101, take_profit_price=102), preview_only=True)
    assert plan["stop_loss_price"] == 99
    obj.client.calculate_margin.return_value = 10000
    assert invoke(obj, preview_only=True) is None
