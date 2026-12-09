from __future__ import annotations

from backend.execution.exchange_client import IPC_ERROR_CODES
from backend.risk.risk import calculate_position_metrics, calculate_potential_loss, get_exposure_keys
from backend.storage.models import Position
from backend.storage.storage import Storage


def test_p0_trades_position_id_and_consolidation(tmp_path) -> None:
    store = Storage(tmp_path / "p0.db")
    store.save_trade("acc", "USTECm", "OPEN_LONG", 0.10, 27000.0, "zone_bos", "demo", order_id="9001", position_id="9001", parent_ticket="9001", deal_id="9001", pnl=0.0)
    store.save_trade("acc", "USTECm", "CLOSE_LONG", 0.05, 27100.0, "partial_tp_ladder_1", "demo", order_id="9002", position_id="9001", parent_ticket="9001", deal_id="9002", pnl=10.0)
    store.save_trade("acc", "USTECm", "CLOSE_LONG", 0.05, 27300.0, "mt5_take_profit", "demo", order_id="9003", position_id="9001", parent_ticket="9001", deal_id="9003", pnl=30.0)

    rows = [
        {"id": 1, "symbol": "USTECm", "side": "CLOSE_LONG", "position_id": "9001", "parent_ticket": "9001", "reason": "partial_tp_ladder_1", "pnl": 10.0},
        {"id": 2, "symbol": "USTECm", "side": "CLOSE_LONG", "position_id": "9001", "parent_ticket": "9001", "reason": "mt5_take_profit", "pnl": 30.0},
    ]
    consolidated = Storage.consolidate_partial_trades(rows)
    assert len(consolidated) == 1
    assert consolidated[0]["pnl"] == 40.0
    assert consolidated[0]["legs"] == 2


def test_p0_corrupted_outlier_quarantine() -> None:
    assert Storage.is_corrupted_trade_outlier(-4433.54, risk_usd=20.0) is True
    assert Storage.is_corrupted_trade_outlier(-150.0, risk_usd=20.0) is True
    assert Storage.is_corrupted_trade_outlier(-24.5, risk_usd=25.0) is False


def test_p0_eur_exposure_and_jpy_cross_fallback() -> None:
    keys_eurusd = dict(get_exposure_keys("EURUSDm", "SHORT"))
    keys_eurjpy = dict(get_exposure_keys("EURJPYm", "SHORT"))
    assert keys_eurusd.get("EUR_EXPOSURE") == "SHORT"
    assert keys_eurjpy.get("EUR_EXPOSURE") == "SHORT"

    # EURJPYm with dynamic jpy_usd_rate=155.0 uses dynamic rate instead of static 150.0 or 174.0
    loss = calculate_potential_loss(174.0, 173.5, 100_000.0, 0.01, symbol="EURJPYm", jpy_usd_rate=155.0)
    assert abs(loss - (0.5 * 100_000.0 * 0.01 / 155.0)) < 1e-6

    pos = Position("acc", "EURJPYm", 0.01, 0.01, 174.0, 0.01 * 100_000 * 174.0, 174.5, 172.5, "demo", side="SHORT")
    _, _, _, pnl_usd, _ = calculate_position_metrics(173.5, pos, 100_000.0, jpy_usd_rate=155.0)
    assert abs(pnl_usd - (0.5 * 100_000.0 * 0.01 / 155.0)) < 1e-6


def test_p0_ipc_error_codes_includes_auth_failed() -> None:
    assert -6 in IPC_ERROR_CODES


def test_p0_eurjpy_execute_entry_uses_tick_and_jpy_rate() -> None:
    import logging
    from types import SimpleNamespace
    from unittest.mock import Mock
    import pandas as pd
    from backend.config import load_config
    from backend.execution.execution import OrderExecutor
    from backend.risk.risk import AccountRuntime

    cfg = load_config("config/settings.json")
    acc = cfg.accounts[0]
    client = Mock()
    client.get_symbol_spec.return_value = {
        "tick_value": 0.0,
        "tick_size": 0.0,
        "volume_min": 0.01,
        "volume_max": 10.0,
        "volume_step": 0.01,
    }
    client.get_contract_size.return_value = 100_000.0
    client.get_last_price.return_value = 155.0
    client.normalize_amount.side_effect = lambda _s, amt: round(amt, 2)
    client.calculate_margin.return_value = 1.0
    storage = Mock()
    notifier = Mock()
    risk_strategy = Mock()
    risk_strategy.calculate_stop_loss_pct.return_value = 0.002
    executor = OrderExecutor(
        cfg, acc, "EURJPYm", "demo", client, risk_strategy,
        storage, notifier, logging.getLogger("test-eurjpy"),
    )

    state = AccountRuntime.from_balance(500.0).state
    decision = SimpleNamespace(
        signal="SHORT", score=85.0, confidence=0.8,
        stop_loss_price=174.10, take_profit_price=173.10, reason="test_eurjpy"
    )
    plan = executor.execute_entry("SHORT", decision, 173.80, 100_000.0, pd.Series({"close": 173.80}), {}, state, 0.01, preview_only=True)
    assert plan is not None
    assert plan["quantity_lots"] >= 0.01
    assert plan["risk_usd"] > 0.0
