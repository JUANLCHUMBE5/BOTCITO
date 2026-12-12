from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pandas as pd
import pytest

import watchdog
from backend.services.position_evaluator import _apply_small_profit_protection
from backend.services.trader_positions import PositionManagementMixin
from backend.storage.models import Position
from backend.v3 import prospective_trace


def test_trace_close_uses_entry_order_and_observed_excursions(monkeypatch, tmp_path):
    position = Position("test", "XRP", 1, 1, 100, 100, 90, 110, "demo", entry_order_id="42")
    trader = MagicMock(symbol="XRP")
    trader.account.name = "test"
    strategy = trader.app_config.strategy
    strategy.value_for_symbol.return_value = 0
    trader.storage.get_recent_trades.return_value = [{
        "account_name": "test", "symbol": "XRP", "side": "LONG", "order_id": "42",
        "context_json": '{"signal_fusion":{"feature_vector":[1]}}',
    }]
    for price in (97, 102):
        _apply_small_profit_protection(position, pd.Series({"close": price}), strategy, 102)
    monkeypatch.chdir(tmp_path)
    Path("data").mkdir()
    db = Path("data/prospective_trace.db")
    store = prospective_trace.ProspectiveTraceStore(db)
    try:
        decision = store.record_decision(
            account_id="test", mode="demo", symbol="XRP", engine="test", direction="LONG",
            bar_timestamp_utc="2025-01-01T12:00:00Z", approved=True, volume_lots=1, risk_usd=10,
        )
        store.link_order(decision.decision_id, "42")
        store.link_deal(order_id="42", deal_id="in", entry_type="IN", volume=1, price=100)
        store.link_position(position_id="42", deal_id="in")
        position.quantity = 0
        PositionManagementMixin._record_trade_outcome(trader, position, 1, "exit")
        outcome = store.get_by_position_id("42").outcome
        assert (outcome.closed_volume, outcome.mfe_usd, outcome.mae_usd) == (1, 2, -3)
    finally:
        store.close()


@pytest.mark.parametrize("mode,exchange,count", [
    ("real", "exness", 2), ("real", "other", 2), ("demo", "exness", 0),
])
def test_startup_alert(monkeypatch, mode, exchange, count):
    import main

    config = Mock(exchange=exchange, trading_mode=mode, symbols=["XRP"],
                  accounts=[SimpleNamespace(name=name) for name in ("A", "B")])
    notifier = Mock()
    monkeypatch.setattr(main, "load_config", Mock(return_value=config))
    monkeypatch.setattr(main, "validate_config", Mock())
    monkeypatch.setattr(main, "setup_logging", Mock())
    monkeypatch.setattr(main, "TelegramNotifier", Mock(return_value=notifier))
    monkeypatch.setattr(main, "Storage", Mock(side_effect=RuntimeError("stop test")))
    with pytest.raises(RuntimeError, match="stop test"):
        main.main()
    assert notifier.send_security_alert.call_count == count


@pytest.fixture
def supervisor(monkeypatch):
    notify = Mock()
    spawn = Mock()
    monkeypatch.setattr(watchdog, "send_telegram", notify)
    monkeypatch.setattr(watchdog.subprocess, "Popen", spawn)
    monkeypatch.setattr(watchdog.time, "sleep", Mock())
    monkeypatch.setattr(watchdog, "health_url", lambda: "http://localhost:8081/health/live")
    monkeypatch.setattr(watchdog.requests, "get", Mock(side_effect=watchdog.requests.Timeout))
    return notify, spawn


def test_watchdog_no_duplicate_on_http_failure(monkeypatch, supervisor):
    notify, spawn = supervisor
    monkeypatch.setattr(watchdog, "mutex_exists", lambda: True)
    assert not watchdog.check_bot()
    spawn.assert_not_called()
    notify.assert_called_once()
    monkeypatch.setattr(watchdog, "health_url", lambda: None)
    assert watchdog.check_bot()
    spawn.assert_not_called()


@pytest.mark.parametrize("code", [0, 1, None])
def test_watchdog_verifies_child_and_http(monkeypatch, supervisor, code):
    notify, spawn = supervisor
    monkeypatch.setattr(watchdog, "mutex_exists", Mock(side_effect=[False, True]))
    response = Mock(status_code=200)
    response.json.return_value = {"status": "ok"}
    watchdog.requests.get.side_effect = [watchdog.requests.Timeout, response]
    spawn.return_value.poll.return_value = code
    spawn.return_value.returncode = code
    assert watchdog.check_bot() is (code is None)
    spawn.assert_called_once()
    notify.assert_called_once()
    assert ("reinici" in notify.call_args.args[0]) is (code is None)
    assert watchdog.requests.get.call_count == (2 if code is None else 1)


def test_watchdog_backoff_and_reset(monkeypatch, supervisor):
    monkeypatch.setattr(watchdog, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(watchdog, "check_bot", Mock(side_effect=[False] * 7 + [True]))
    with pytest.raises(StopIteration):
        watchdog.main()
    assert [c.args[0] for c in watchdog.time.sleep.call_args_list] == [60, 120, 240, 480, 900, 900, 900, 60]


def test_retired_trainer(tmp_path, monkeypatch):
    import runpy

    script = Path("scripts/train_ml_model.py").resolve()
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match="scripts/train_entry_quality_model.py"):
        runpy.run_path(str(script), run_name="__main__")
    assert not list(tmp_path.iterdir())
