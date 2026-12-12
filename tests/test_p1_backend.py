from concurrent.futures import ThreadPoolExecutor
from threading import Lock
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

from backend.config.config import load_config
from backend.controllers.web_server import WebDashboardHandler
from backend.execution.execution import OrderExecutor
from backend.risk.risk import AccountRuntime
from backend.services import trader, trader_evaluation
from backend.services.reconciliation import reconcile_exchange_position
from backend.services.trader import AccountTrader, _RecentKeys
from backend.storage import storage_connection
from backend.storage.models import Position


def test_settings_enable_only_shadow():
    cfg = load_config("config/settings.json")
    assert cfg.trading_mode == "demo"
    assert cfg.manual_bias_strict_shadow.enabled is True
    assert cfg.manual_bias_strict_shadow.shadow_only is True


def test_recent_keys_only_evict_oldest():
    keys = _RecentKeys(2)
    for key in ("a", "b", "b", "c"):
        keys.add(key)
    assert len(keys) == 2 and "a" not in keys
    assert "b" in keys and "c" in keys
    keys.clear()
    assert not keys


def test_pool_created_once(monkeypatch):
    store = storage_connection.StorageConnectionMixin()
    store._pg_pool = None
    store.db_config = Mock()

    def create(**kwargs):
        time.sleep(0.02)
        return object()

    factory = Mock(side_effect=create)
    monkeypatch.setattr(storage_connection, "ThreadedConnectionPool", factory)
    with ThreadPoolExecutor(8) as pool:
        pools = list(pool.map(lambda _: store._get_pg_pool(), range(8)))
    factory.assert_called_once()
    assert all(item is pools[0] for item in pools)


@pytest.mark.parametrize("path", ["status", "trades?limit=1", "audit", "setups/active", "monitoring"])
def test_get_requires_bearer(path):
    handler = object.__new__(WebDashboardHandler)
    handler.path = "/api/" + path
    handler.app_config = SimpleNamespace(web=SimpleNamespace(access_token="test"))
    handler.queries = Mock()
    handler._send_json = Mock()
    handler.headers = {}
    handler.do_GET()
    handler._send_json.assert_called_once_with({"error": "No autorizado"}, 401)
    assert not handler.queries.mock_calls
    handler.path = "/api/status"
    handler.headers = {"Authorization": "Bearer test"}
    handler.do_GET()
    handler.queries.status.assert_called_once()


@pytest.fixture
def executor():
    cfg = load_config("config/settings.json")
    client = Mock()
    client.get_contract_size.return_value = 1
    return OrderExecutor(cfg, Mock(), "TEST", "demo", client, Mock(), Mock(), None, Mock())


@pytest.fixture
def position():
    return Position("demo", "TEST", 4, 5, 100, 400, 102, 110, "demo",
                    initial_stop_loss_price=95, entry_order_id="42", realized_pnl=3,
                    margin_used_usdt=40, favorable_peak_pnl_usd=12)


def test_external_partial_books_only_confirmed_delta_once(executor, position):
    state = AccountRuntime.from_balance(100).state
    state.daily_realized_pnl = 1
    lookup = executor.client.get_position_close_summary
    lookup.side_effect = [None, {"id": "99", "price": 104, "pnl": 11}]
    args = (position, {"contracts": 2}, "demo", 105, executor.storage, state, executor, Mock())
    reconcile_exchange_position(*args)
    executor.storage.save_trade.assert_not_called()
    assert position.quantity == 4
    reconcile_exchange_position(*args)
    reconcile_exchange_position(*args)
    lookup.assert_called_with("42", 3)
    executor.storage.save_trade.assert_called_once()
    trade = executor.storage.save_trade.call_args.kwargs
    assert (trade["quantity"], trade["price"], trade["pnl"], trade["deal_id"]) == (2, 104, 8, "99")
    assert (position.realized_pnl, state.daily_realized_pnl) == (11, 9)
    assert (position.quantity, position.cost_usdt, position.margin_used_usdt) == (2, 200, 20)
    assert position.favorable_peak_pnl_usd == 6
    executor.client.create_market_sell.assert_not_called()
    executor.client.create_market_buy.assert_not_called()


def test_confirmed_close_needs_no_history_delay(monkeypatch, executor, position):
    executor.client.get_symbol_spec.return_value = {}
    executor.client.normalize_amount.return_value = 1
    executor.client.create_market_sell.return_value = {"id": "1", "volume": 1, "price": 102, "pnl": 2}
    delay = Mock()
    monkeypatch.setattr(time, "sleep", delay)
    executor.close_position_quantity(position, 102, 1, "test", AccountRuntime.from_balance(100).state)
    delay.assert_not_called()


def test_rag_uses_original_stop(position):
    bot = Mock(symbol="TEST")
    bot.account.name = "demo"
    bot.app_config.strategy.value_for_symbol.return_value = 0
    position.entry_order_id = None
    bot.storage.get_recent_trades.return_value = [
        dict(account_name="demo", symbol="TEST", side="LONG",
             context_json='{"signal_fusion":{"feature_vector":[1]}}')
    ]
    AccountTrader._record_trade_outcome(bot, position, 5, "test")
    assert bot.rag_memory.record_trade_outcome.call_args.kwargs["trade_metrics"]["initial_sl"] == 95


def test_entry_settles_after_unlock(monkeypatch):
    bot = Mock()
    bot.app_config.trading_mode = "demo"
    bot.runtime.lock = Lock()
    bot.snapshot_lock = Lock()
    bot.latest_ai_decision = {}
    bot.controller.is_paused.return_value = False
    monkeypatch.setattr(trader_evaluation, "daily_entry_rejection", lambda *_: None)
    waits = []
    monkeypatch.setattr(time, "sleep", lambda delay: waits.append((delay, bot.runtime.lock.locked())))
    AccountTrader._execute_approved_entry(bot, Mock(approved=True))
    assert waits == [(0.5, False)]


@pytest.fixture
def cycle_bot(monkeypatch):
    bot = Mock(symbol="TEST", balance_synced_at=None, last_force_close_generation=0)
    bot.runtime = AccountRuntime.from_balance(100)
    bot.runtime.lock = Lock()
    bot.state = bot.runtime.state
    bot.snapshot_lock = Lock()
    bot.app_config = load_config("config/settings.json")
    bot.app_config.whale_flow.enabled = False
    bot.app_config.manual_bias_strict_shadow.enabled = False
    bot._open_positions.return_value = []
    bot._restore_untracked_exchange_positions.return_value = []
    bot.controller.get_force_close_generation.return_value = 0
    bot.client.get_global_open_position_count.return_value = 10
    bot.client.get_symbol_spec.side_effect = RuntimeError("bridge failure")
    bot._sync_wallet_balances = AccountTrader._sync_wallet_balances.__get__(bot)
    calls = []

    def fetch(payload):
        calls.append(bot.runtime.lock.locked())
        return payload

    bot.client.fetch_balance.side_effect = lambda: fetch({"USDT": {"total": 123}})
    bot.client.fetch_positions.side_effect = lambda _: fetch([])
    frame = pd.DataFrame(dict(timestamp=pd.date_range("2026-01-01", periods=3, tz="UTC"),
                              open=1, high=1, low=1, close=1, volume=1))
    monkeypatch.setattr(trader, "build_dataframe", lambda _: frame)
    monkeypatch.setattr(trader, "add_indicators", lambda x: x)
    for name in ("build_session_context", "build_zone_context", "roll_daily_context"):
        monkeypatch.setattr(trader, name, Mock(return_value={}))
    return bot, calls


def test_cycle_fetches_unlocked_and_logs_bridge_error(cycle_bot):
    bot, calls = cycle_bot
    AccountTrader._run_once(bot)
    assert calls == [False, False]
    assert bot.state.wallet_total_usdt == 123
    bot.logger.exception.assert_called_once_with("Error en v3.live_bridge para %s", "TEST")
    bot._save_snapshot.assert_called_once()


@pytest.mark.parametrize("trigger", ["circuit_breaker", "new_breaker", "manual_force_close"])
def test_delayed_close_waits_unlocked_and_books_once(monkeypatch, cycle_bot, executor, position, trigger):
    bot, _ = cycle_bot
    bot.executor = executor
    bot.runtime.lock = AccountRuntime.from_balance(100).lock
    bot._open_positions.return_value = [position]
    bot._reconcile_exchange_position.return_value = position
    bot.state.circuit_breaker_triggered = trigger == "circuit_breaker"
    if trigger == "new_breaker":
        bot._check_circuit_breaker.side_effect = lambda _: setattr(bot.state, "circuit_breaker_triggered", True)
    if trigger == "manual_force_close":
        bot.controller.get_force_close_generation.return_value = 1
    executor.client.get_symbol_spec.return_value = {}
    executor.client.normalize_amount.return_value = 4
    executor.client.create_market_sell.return_value = {"id": "99", "volume": 1, "price": 102, "pnl": None}

    def available():
        if not bot.runtime.lock.acquire(blocking=False):
            return False
        bot.runtime.lock.release()
        return True

    events = []
    with ThreadPoolExecutor(1) as probe:
        def observe(step):
            events.append((step, probe.submit(available).result(timeout=2)))

        monkeypatch.setattr(time, "sleep", observe)
        executor.client.get_position_realized_pnl.side_effect = lambda _: observe("history") or 5
        executor.storage.save_trade.side_effect = lambda **_: observe("save")
        AccountTrader._run_once(bot)

    assert events == [(0.5, True), ("history", True), ("save", False)]
    executor.client.create_market_sell.assert_called_once()
    executor.storage.save_trade.assert_called_once()
    assert executor.storage.save_trade.call_args.kwargs["pnl"] == 2
    assert (position.quantity, position.realized_pnl, bot.state.daily_realized_pnl) == (3, 5, 2)
