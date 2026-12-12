from __future__ import annotations

import logging
import signal
import sys
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd

from backend.config import load_config
from backend.config.config import AccountConfig
from backend.execution.execution_entry import EntryExecutionMixin
from backend.risk.risk import AccountState
import main as main_module


class _DummyExecutor(EntryExecutionMixin):
    def __init__(self, *, client, prospective_trace_store=None, prospective_trace_db_path=None):
        self.app_config = load_config()
        self.app_config.trading_mode = "paper"
        self.account = AccountConfig(name="test_acc", paper_balance_usdt=1000.0, trade_amount_usdt=50.0)
        self.symbol = "XRPUSDT"
        self.account_name = "test_acc"
        self.client = client
        self.strategy = SimpleNamespace(
            calculate_stop_loss_pct=lambda symbol, row, regime: 0.01,
        )
        self.storage = MagicMock()
        self.notifier = None
        self.logger = logging.getLogger("test_p1_entry_and_shutdown")
        self.execution_retry_after = 0.0
        self.execution_retry_reason = ""
        self.last_execution_error = ""
        if prospective_trace_store is not None:
            self.prospective_trace_store = prospective_trace_store
        if prospective_trace_db_path is not None:
            self.prospective_trace_db_path = prospective_trace_db_path


def _make_client(*, calc_profit_fn=None):
    client = SimpleNamespace(
        get_contract_size=lambda symbol: 1.0,
        get_symbol_spec=lambda symbol: {
            "volume_min": 0.01,
            "volume_max": 100.0,
            "volume_step": 0.01,
            "tick_value": 0.01,
            "tick_size": 0.01,
        },
        normalize_amount=lambda symbol, qty: round(qty, 2),
        fetch_ticker=lambda symbol: {"bid": 2.0, "ask": 2.001},
        calculate_margin=lambda symbol, direction, qty, price: qty * price * 0.1,
    )
    if calc_profit_fn is not None:
        client.calculate_order_profit = calc_profit_fn
    return client


def test_execute_entry_emits_no_fixed_lot_logs(caplog):
    client = _make_client()
    executor = _DummyExecutor(client=client)
    executor.app_config.mt5.paper_fixed_lot_enabled = True
    executor.app_config.mt5.trade_volume_lots = 0.05
    state = AccountState(paper_balance_usdt=1000.0, wallet_total_usdt=1000.0)
    row = pd.Series({"bid": 2.0, "ask": 2.001})
    decision = SimpleNamespace(
        score=85.0,
        confidence="high",
        strategy_name="zone_bos",
        reason="test",
        stop_loss_price=1.98,
        take_profit_price=2.05,
    )

    with caplog.at_level(logging.INFO):
        plan = executor.execute_entry(
            direction="LONG",
            decision=decision,
            entry_price=2.0,
            leverage=10.0,
            row=row,
            market_context={"market_regime": "TREND_MODERATE"},
            state=state,
            capital_fraction=0.1,
            preview_only=True,
        )

    assert plan is not None
    assert not any("FixedLot" in rec.getMessage() for rec in caplog.records)


def test_calculate_mt5_order_profit_prefers_exchange_client_and_falls_back(monkeypatch):
    client_with_method = _make_client(calc_profit_fn=lambda symbol, direction, qty, entry, sl: -4.25)
    exec_delegated = _DummyExecutor(client=client_with_method)
    pnl, exc = exec_delegated._calculate_mt5_order_profit("LONG", 0.1, 2.0, 1.95)
    assert exc is None
    assert pnl == -4.25

    fake_mt5 = SimpleNamespace(
        ORDER_TYPE_BUY=0,
        ORDER_TYPE_SELL=1,
        order_calc_profit=MagicMock(return_value=-3.5),
    )
    monkeypatch.setitem(sys.modules, "MetaTrader5", fake_mt5)
    exec_fallback = _DummyExecutor(client=_make_client())
    pnl_fb, exc_fb = exec_fallback._calculate_mt5_order_profit("SHORT", 0.2, 2.0, 2.05)
    assert exc_fb is None
    assert pnl_fb == -3.5
    fake_mt5.order_calc_profit.assert_called_once_with(1, "XRPUSDT", 0.2, 2.0, 2.05)


def test_prospective_trace_store_injection_and_lazy_reuse(tmp_path):
    injected = MagicMock()
    exec_injected = _DummyExecutor(client=_make_client(), prospective_trace_store=injected)
    assert exec_injected._get_prospective_trace_store() is injected
    exec_injected.close_prospective_trace_store()
    injected.close.assert_not_called()

    db_file = tmp_path / "trace.db"
    exec_lazy = _DummyExecutor(client=_make_client(), prospective_trace_db_path=str(db_file))
    store_first = exec_lazy._get_prospective_trace_store()
    store_second = exec_lazy._get_prospective_trace_store()
    assert store_first is store_second
    assert db_file.exists()
    exec_lazy.close_prospective_trace_store()
    assert getattr(exec_lazy, "_prospective_trace_store", None) is None


def test_stop_handler_only_sets_event_and_records_signal():
    stop_event = threading.Event()
    received_signal = [None]
    handler = main_module._create_stop_handler(stop_event, received_signal)

    handler(signal.SIGINT, None)

    assert stop_event.is_set()
    assert received_signal[0] == signal.SIGINT


def test_shutdown_runtime_stops_servers_joins_threads_and_releases_lock(monkeypatch):
    stop_event = threading.Event()
    controller = MagicMock()
    dashboard = MagicMock()
    dashboard.stop.side_effect = RuntimeError("dashboard stop failure")
    fastapi_server = MagicMock()
    trader_a = MagicMock()
    trader_a.is_alive.return_value = True
    trader_b = MagicMock()
    trader_b.is_alive.return_value = False
    news_advisor = MagicMock()
    news_advisor.enabled = True
    news_advisor.is_alive.return_value = True

    released = []
    monkeypatch.setattr(main_module, "_release_single_instance_lock", lambda handle: released.append(handle))

    main_module._shutdown_runtime(
        stop_event=stop_event,
        controller=controller,
        dashboard=dashboard,
        fastapi_server=fastapi_server,
        traders=[trader_a, trader_b],
        news_advisor=news_advisor,
        instance_lock="lock_handle",
        received_signal=[signal.SIGTERM],
    )

    assert stop_event.is_set()
    controller.pause.assert_called_once_with()
    dashboard.stop.assert_called_once_with()
    fastapi_server.stop.assert_called_once_with()
    trader_a.join.assert_called_once_with(timeout=10.0)
    trader_b.join.assert_not_called()
    news_advisor.join.assert_called_once_with(timeout=5.0)
    assert released == ["lock_handle"]
