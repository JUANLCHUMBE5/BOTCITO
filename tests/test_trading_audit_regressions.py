from __future__ import annotations

from dataclasses import replace
import json
import logging
from pathlib import Path
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.config import load_config
from backend.controllers.bot_controller import BotController
from backend.controllers.fastapi_server import FastAPIControlServer, create_control_app
from backend.controllers.dashboard_queries import DashboardQueries
from backend.execution import exchange_client
from backend.execution import exchange_market_data, exchange_orders
from backend.execution.execution import OrderExecutor
from backend.intelligence.automatic_llm import review_context
from backend.ml.features.feature_pipeline import MLFeaturePipeline
from backend.markets.forex.strategy import ForexMarketStrategy
from backend.markets.indices.strategy import IndicesMarketStrategy
from backend.risk.risk import AccountRuntime
from backend.risk.strategy import MomentumStrategy
from backend.services import market_entries
from backend.services.trader import AccountTrader
from backend.storage.models import Position
from backend.services.entry_policy import daily_entry_rejection, market_entry_rejection
from backend.services.reconciliation import reconcile_exchange_position, restore_untracked_exchange_position
from backend.signals.institutional_tracker import (
    InstitutionalSetup, InstitutionalSetupTracker, STATE_EXPIRED, STATE_WAITING_RETEST,
    STATE_TRIGGER_CONFIRMED,
)


@pytest.fixture
def config():
    cfg = load_config("config/settings.json")
    cfg.strategy_mode = "hybrid_auto"
    return cfg


@pytest.fixture
def fake_mt5(monkeypatch, config):
    api = SimpleNamespace(
        ORDER_TYPE_BUY=0, ORDER_TYPE_SELL=1, POSITION_TYPE_BUY=0, POSITION_TYPE_SELL=1,
        TRADE_ACTION_DEAL=1, ORDER_TIME_GTC=0, ORDER_FILLING_IOC=1, ORDER_FILLING_FOK=0,
        ORDER_FILLING_RETURN=2, TRADE_RETCODE_DONE=10009, TRADE_RETCODE_DONE_PARTIAL=10010,
        TIMEFRAME_M5=5,
        symbol_info_tick=lambda _: SimpleNamespace(ask=150.01, bid=150.0, time_msc=int(time.time() * 1000)),
        symbol_info=lambda _: SimpleNamespace(digits=3, point=0.001, trade_stops_level=10, filling_mode=3),
        positions_get=Mock(),
        order_send=Mock(),
        last_error=lambda: (-10001, "IPC send failed"),
        symbol_select=Mock(return_value=True),
        copy_rates_from_pos=Mock(),
        shutdown=Mock(),
    )
    monkeypatch.setattr(exchange_client, "mt5", api)
    monkeypatch.setattr(exchange_market_data, "mt5", api)
    monkeypatch.setattr(exchange_orders, "mt5", api)
    client = object.__new__(exchange_client.ExchangeClient)
    client.app_config = replace(config, trading_mode="demo")
    client.logger = logging.getLogger("test-mt5")
    client.is_ready = True
    client._lock = threading.RLock()
    client.verify_mt5_account = lambda: (True, "")
    return api, client


def test_partial_fill_is_not_retransmitted(fake_mt5):
    api, client = fake_mt5
    api.order_send.return_value = SimpleNamespace(retcode=10010, order=101, volume=0.01, price=150.01)
    result = client.create_market_buy("USDJPYm", 0.02, {"sl": 149.86, "tp": 150.31})
    assert result["volume"] == 0.01
    assert result["position_id"] == "101"
    assert api.order_send.call_count == 1
    assert api.order_send.call_args.args[0]["sl"] == 149.86


def test_order_is_never_sent_without_protection(fake_mt5):
    api, client = fake_mt5
    with pytest.raises(ValueError, match="SL"):
        client.create_market_buy("USDJPYm", 0.01, {"sl": 149.999})
    api.order_send.assert_not_called()
    api.order_send.return_value = SimpleNamespace(retcode=10016, comment="Invalid stops")
    with pytest.raises(RuntimeError, match="10016"):
        client.create_market_buy("USDJPYm", 0.01, {"sl": 149.85})
    assert api.order_send.call_count == 1


def test_order_close_uses_only_the_requested_ticket(fake_mt5):
    api, client = fake_mt5
    api.positions_get.return_value = [
        SimpleNamespace(ticket=11, type=1, symbol="USDJPYm", volume=0.01),
        SimpleNamespace(ticket=22, type=1, symbol="USDJPYm", volume=0.02),
    ]
    api.order_send.return_value = SimpleNamespace(retcode=10009, order=101, volume=0.02, price=150.01)
    assert client.create_market_buy("USDJPYm", 0.02, {"reduceOnly": True, "position": "22"})["position_id"] == "22"
    api.positions_get.assert_called_once_with(ticket=22)
    assert api.order_send.call_args.args[0]["position"] == 22


def test_mt5_partial_cannot_close_a_smaller_broker_position(fake_mt5):
    api, client = fake_mt5
    api.positions_get.return_value = [
        SimpleNamespace(ticket=22, type=1, symbol="USDJPYm", volume=0.02),
    ]
    with pytest.raises(ValueError, match="cierre parcial"):
        client.create_market_buy(
            "USDJPYm", 0.02, {"reduceOnly": True, "position": "22", "partial_tp": True},
        )
    api.order_send.assert_not_called()


@pytest.mark.parametrize("side", ["LONG", "SHORT"])
@pytest.mark.parametrize("outcome", ["filled", "below_min_close", "below_min_remainder", "rejected", "zero_fill", "stop_deferred"])
def test_trader_partial_tp_commits_only_after_fill(config, monkeypatch, side, outcome):
    monkeypatch.setattr("backend.execution.execution_dispatch.time.sleep", lambda _: None)
    strategy_config = replace(
        config.strategy, symbol_overrides={}, take_profit_ladder=[{"target_pct": 0.01, "close_ratio": 0.5}],
        take_profit_pct=0, breakeven_trigger_pct=0.01, profit_lock_activation_usd=100.0,
    )
    config = replace(config, trading_mode="demo", strategy=strategy_config)
    sign = 1 if side == "LONG" else -1
    price = 100 + sign * 2
    initial_sl = 100 - sign
    position = Position("test", "TEST", 0.04, 0.04, 100, 4, initial_sl, 0, "demo", side=side, entry_order_id="22")
    strategy = Mock()
    strategy.evaluate_position = lambda pos, row, **kw: MomentumStrategy.evaluate_position(
        SimpleNamespace(config=strategy_config), pos, row,
    )
    broker = Mock()
    broker.fetch_ticker.return_value = {"bid": price, "ask": price}
    broker.get_contract_size.return_value = 1
    broker.get_symbol_spec.return_value = {"volume_min": 0.03 if outcome.startswith("below_min") else 0.01}
    broker.normalize_amount.side_effect = lambda symbol, volume: volume
    if outcome == "below_min_remainder":
        position.quantity = 0.06
        strategy_config.take_profit_ladder[0]["close_ratio"] = 0.67
    order = broker.create_market_sell if side == "LONG" else broker.create_market_buy
    other_order = broker.create_market_buy if side == "LONG" else broker.create_market_sell
    storage = Mock()
    if outcome == "stop_deferred":
        broker.modify_position_stops.side_effect = [False, True]

    def send_order(symbol, quantity, *, params):
        assert position.ladder_step == 0
        assert not position.breakeven_armed
        assert position.stop_loss_price == initial_sl
        storage.upsert_position.assert_not_called()
        broker.modify_position_stops.assert_not_called()
        if outcome == "rejected":
            raise RuntimeError("MT5 rejected the close")
        return {"id": "23", "volume": 0 if outcome == "zero_fill" else quantity, "price": price, "pnl": 0.1}

    order.side_effect = send_order
    runtime = AccountRuntime.from_balance(100)
    trader = SimpleNamespace(
        app_config=config, client=broker, storage=storage, runtime=runtime, state=runtime.state,
        strategy=strategy, symbol="TEST", logger=logging.getLogger("test-partial"),
        automatic_llm=SimpleNamespace(enabled=False), setup_tracker=Mock(),
        executor=OrderExecutor(config, config.accounts[0], "TEST", "test", broker, strategy, storage, None, logging.getLogger("test-partial")),
    )
    trader.setup_tracker.check_position_invalidation.return_value = (False, "")
    row = pd.Series({"close": price})

    AccountTrader._manage_open_position(trader, position, row)

    other_order.assert_not_called()
    storage.close_position.assert_not_called()
    if outcome not in {"filled", "stop_deferred"}:
        if outcome.startswith("below_min"):
            order.assert_not_called()
        else:
            order.assert_called_once()
        assert position.ladder_step == 0
        assert not position.breakeven_armed
        assert position.stop_loss_price == initial_sl
        storage.upsert_position.assert_not_called()
        storage.save_trade.assert_not_called()
        broker.modify_position_stops.assert_not_called()
        return

    order.assert_called_once_with("TEST", 0.02, params={"reduceOnly": True, "position": "22", "partial_tp": True})
    assert position.quantity == pytest.approx(0.02)
    assert position.ladder_step == 1
    storage.upsert_position.assert_called_once_with(position)
    reason = "short_partial_tp_ladder_1" if side == "SHORT" else "partial_tp_ladder_1"
    assert storage.save_trade.call_args.kwargs["reason"] == reason
    if outcome == "stop_deferred":
        assert not position.breakeven_armed
        assert position.stop_loss_price == initial_sl
        AccountTrader._manage_open_position(trader, position, row)
        order.assert_called_once()
        assert broker.modify_position_stops.call_count == 2
    else:
        broker.modify_position_stops.assert_called_once()
    assert position.breakeven_armed
    assert sign * (position.stop_loss_price - position.entry_price) >= 0
    broker.modify_position_stops.assert_called_with("22", "TEST", position.stop_loss_price, 0)


def test_ipc_failure_cannot_look_like_no_positions_and_reconnects(fake_mt5):
    api, client = fake_mt5
    api.positions_get.return_value = None
    with pytest.raises(RuntimeError, match="-10001"):
        client.fetch_positions(["USDJPYm"])
    assert not client.is_ready

    def reconnect():
        client.is_ready = True

    client._connect = Mock(side_effect=reconnect)
    api.positions_get.return_value = ()
    assert client.fetch_positions(["USDJPYm"]) == []
    api.shutdown.assert_called_once()
    client._connect.assert_called_once()


def test_missing_position_requires_broker_close_history(config):
    client = Mock()
    client.get_account_leverage.return_value = 200
    client.get_contract_size.return_value = 100_000
    position = restore_untracked_exchange_position(
        "USDJPYm", "test", "demo",
        {"id": "22", "side": "SHORT", "contracts": 0.01, "entryPrice": 150, "tp": 149},
        client, Mock(), pd.Series({"close": 150}), logging.getLogger("test"),
    )
    assert position.stop_loss_price == 151.5
    assert position.take_profit_price == 149
    executor = Mock(client=client)
    client.get_position_close_summary.return_value = None
    state = AccountRuntime.from_balance(3).state
    result = reconcile_exchange_position(position, None, "demo", 149, Mock(), state, executor, logging.getLogger("test"))
    assert result is position
    executor.close_position_quantity.assert_not_called()


@pytest.mark.parametrize("mode, risk_sized, lot_cap, expected_lots", [
    ("demo", False, 0.01, 0.04),
    ("demo", True, 0.005, 0.04),
    ("live", True, 0.01, 0.04),
])
def test_jpy_preview_uses_converted_lot_risk(config, mode, risk_sized, lot_cap, expected_lots):
    config = replace(config, trading_mode=mode, mt5=replace(config.mt5, demo_risk_sized_lots=risk_sized))
    broker = Mock()
    broker.get_contract_size.return_value = 100_000
    broker.get_symbol_spec.return_value = {"volume_min": 0.01}
    broker.normalize_amount.side_effect = lambda symbol, value: int(value * 100 + 1e-9) / 100
    broker.calculate_margin.return_value = 1.0
    broker.fetch_ticker.return_value = {"bid": 150.0, "ask": 150.01}
    risk_strategy = Mock()
    risk_strategy.calculate_stop_loss_pct.return_value = 0.001
    account = replace(config.accounts[0], trade_amount_usdt=2)
    config.strategy.symbol_overrides["USDJPYm"]["trade_volume_lots"] = lot_cap
    config.strategy.symbol_overrides["USDJPYm"]["min_trade_volume_lots"] = 0.01
    config.strategy.symbol_overrides["USDJPYm"]["max_risk_per_trade_pct"] = 0.06
    config.strategy.symbol_overrides["USDJPYm"]["max_initial_loss_usd"] = 0.0
    config.strategy.symbol_overrides["USDJPYm"]["demo_fixed_lot_enabled"] = False
    executor = OrderExecutor(config, account, "USDJPYm", "test", broker, risk_strategy, Mock(), None, logging.getLogger("test"))
    decision = SimpleNamespace(stop_loss_price=149.85, take_profit_price=150.30)
    state = AccountRuntime.from_balance(100).state
    plan = executor.execute_entry("LONG", decision, 150, 200, pd.Series({"close": 150}), {}, state, 0.02, preview_only=True)
    assert plan["quantity_lots"] == expected_lots
    assert plan["risk_usd"] == pytest.approx(expected_lots * 100)
    broker.create_market_buy.assert_not_called()


def test_tracker_counts_distinct_m5_bars_and_keeps_expiration():
    tracker = InstitutionalSetupTracker("EURUSDm")
    setup = InstitutionalSetup(
        "case", "test", "EURUSDm", "LONG", STATE_WAITING_RETEST, "5m", 1,
        1.15, 1.15, 1.14, 1.18, max_ttl_bars=3,
    )
    tracker.register_setup(setup)
    start = pd.Timestamp("2026-10-02T15:00:00Z")
    bar = {"timestamp": start, "open": 1.15, "high": 1.16, "low": 1.149, "close": 1.15}
    for _ in range(36):
        tracker.update_with_candle(bar)
    assert setup.bars_active == 1
    assert setup.state == STATE_WAITING_RETEST
    for mins in (5, 10):
        tracker.update_with_candle({**bar, "timestamp": start + pd.Timedelta(minutes=mins)})
    assert setup.state == STATE_EXPIRED
    rescan = replace(setup, state=STATE_WAITING_RETEST, bars_active=0)
    assert tracker.register_setup(rescan).state == STATE_EXPIRED
    json.dumps(setup.to_dict())


@pytest.mark.parametrize("symbol", ["EURUSDm", "USDJPYm", "BTCUSDTm", "USOILm", "USTECm", "XAUUSDm"])
def test_institutional_signal_routes_to_tradable_symbols(symbol, monkeypatch, config):
    from backend.markets import MarketStrategyRegistry

    strategy = MarketStrategyRegistry.get_strategy(symbol, config)
    tracker = InstitutionalSetupTracker(symbol)
    price, stop, target = (20_000, 19_840, 20_320) if symbol == "USTECm" else (300, 298, 304)
    setup = InstitutionalSetup(
        "case", "volume_profile_poc", symbol, "LONG", STATE_TRIGGER_CONFIRMED, "5m",
        1, price, price, stop, target,
    )
    tracker.register_setup(setup)
    row = pd.Series({"timestamp": pd.Timestamp("2026-10-01T15:00:00Z"), "close": price})
    direction, name, decision = market_entries.evaluate_market_entry(
        strategy, tracker, pd.DataFrame([row]), row, {}, {}, None, logging.getLogger("test"),
    )
    assert direction == "LONG"
    assert name == "inst_volume_profile_poc_long"
    assert decision.stop_loss_price == stop


def test_indices_breakout_uses_previous_bars_and_forex_uses_position_side(config):
    timestamp = pd.Timestamp("2026-10-01T15:00:00Z")
    frame = pd.DataFrame({
        "timestamp": pd.date_range(end=timestamp, periods=25, freq="min"),
        "open": [99.5] * 25, "high": [100.0] * 24 + [102.0], "low": [99.0] * 25,
        "close": [99.5] * 24 + [101.0], "ema_20": 99.0, "ema_50": 100.0,
        "rsi_14": 55.0,
    })
    result = IndicesMarketStrategy("USTECm", config).analyze_market(
        frame.iloc[-1], frame, {"trend_1h_aligned": True},
    )
    assert result.action == "LONG"
    assert "orb_breakout" in result.setup_name
    closes = ForexMarketStrategy().evaluate_exit(
        SimpleNamespace(side="SHORT"), 1.15, frame.iloc[-1],
        {"trend_1h_aligned": True, "trend_15m_aligned": True},
    )
    assert closes == (False, "", 0.0)


def test_llm_receives_the_actual_trends_and_ml_uses_shared_features():
    data = {"trend_5m_aligned": True, "trend_15m_bearish": True, "trend_1h_aligned": False}
    row = {"close": 150, "timestamp": "2026-10-01T15:00:00Z"}
    context = review_context("USDJPYm", row, data, "LONG")["context"]
    assert context == {
        "trend_5m_direction": "BULLISH", "trend_15m_direction": "BEARISH", "trend_1h_direction": "NEUTRAL",
    }
    features = MLFeaturePipeline().extract_features("USDJPYm", "LONG", "test", data, row)
    assert list(features) == MLFeaturePipeline().feature_names


def test_dashboard_queries_and_fastapi_startup(config, monkeypatch):
    controller = BotController(initially_paused=True)
    storage = Mock()
    storage.get_valid_trades_today.return_value = []
    queries = DashboardQueries(config, storage, [], controller)
    assert queries.status()["paused"]
    assert queries.market("UNKNOWN") is None
    assert queries.candles("UNKNOWN", "5m")["candles"] == []
    app = create_control_app(config, controller, storage, [])
    assert TestClient(app).get("/health/live").json() == {"status": "ok"}

    thread = Mock()
    monkeypatch.setattr("backend.controllers.fastapi_server.threading.Thread", thread)
    server = FastAPIControlServer(config, controller, storage, [])
    config.web.api_enabled = False
    server.start()
    thread.assert_not_called()
    config.web.api_enabled = True
    server.start()
    assert server._server.config.host == config.web.host
    assert server._server.config.port == config.web.api_port
    thread.return_value.start.assert_called_once()


def test_entry_policy_enforces_all_daily_and_market_stops(config):
    strategy = replace(
        config.strategy, max_daily_entries=2, daily_profit_target_usd=10,
        daily_profit_lock_activation_usd=5, daily_profit_lock_retain_ratio=0.8,
        spread_limit_pct=0.001, slippage_limit_pct=0.002,
    )
    assert daily_entry_rejection(strategy, {"entries": 2, "realized_pnl": 0}).startswith("límite diario")
    assert daily_entry_rejection(strategy, {"entries": 1, "realized_pnl": 10}).startswith("objetivo diario")
    assert daily_entry_rejection(
        strategy, {"entries": 1, "realized_pnl": 3, "peak_realized_pnl": 5},
    ).startswith("seguro de ganancia")
    conditions = dict(market_ok=True, market_reason="", spread=0.0, slippage=0.0,
                      experiment_active=False, macro_status=lambda: (False, ""))
    assert market_entry_rejection(strategy, **{**conditions, "spread": 0.01}).startswith("spread")
    assert market_entry_rejection(strategy, **{**conditions, "slippage": 0.01}).startswith("slippage")
    assert market_entry_rejection(strategy, **{**conditions, "macro_status": lambda: (True, "macro")}) == "macro"
    assert market_entry_rejection(strategy, **{**conditions, "news_reason": "noticia"}) == "noticia"


def test_main_composes_shared_workers_without_touching_a_terminal(config, monkeypatch):
    import main as launcher

    config.web.enabled = True
    config.strategy_mode = "conservative"
    monkeypatch.setattr(launcher, "load_config", lambda _: config)
    monkeypatch.setattr(launcher, "validate_config", Mock())
    monkeypatch.setattr(launcher, "setup_logging", Mock())
    monkeypatch.setattr(launcher.signal, "signal", Mock())
    for dependency in ("Storage", "ExchangeClient", "RAGMemoryEngine", "MacroCalendarService",
                       "TelegramNotifier", "FastAPIControlServer", "WebDashboardServer", "AccountTrader"):
        monkeypatch.setattr(launcher, dependency, Mock())
    launcher.main()
    workers = launcher.AccountTrader.call_args_list
    expected_symbols = [
        s for s in config.symbols
        if config.strategy.bool_for_symbol(s, "execution_enabled", True)
        or config.strategy.bool_for_symbol(s, "analysis_enabled", False)
    ]
    assert len(workers) == len(config.accounts) * len(expected_symbols)
    for dep in ("runtime", "client", "signal_coordinator", "macro_calendar", "rag_memory"):
        assert workers[0].kwargs[dep] is workers[1].kwargs[dep]
    controller = workers[0].args[-1]
    assert controller.get_strategy_mode() == "conservative"
    assert controller.get_profile() == "conservador"
    assert controller.get_capital_fraction() == config.demo_capital_fraction
    assert launcher.WebDashboardServer.call_args.args[1] is launcher.Storage.return_value
    assert launcher.WebDashboardServer.call_args.args[2] is controller


@pytest.mark.parametrize("symbol", ["EURUSDm", "USDJPYm", "XAUUSDm", "USOILm", "BTCUSDTm"])
def test_market_entries_with_recorded_prices(symbol, config):
    from backend.markets import MarketStrategyRegistry
    from backend.signals.indicators import add_indicators

    raw_path = Path("data/training/raw") / f"{symbol}_M1.csv.gz"
    if not raw_path.is_file():
        pytest.skip("Local recorded prices were not exported in this checkout")
    raw = pd.read_csv(raw_path, parse_dates=["timestamp"]).tail(5500).set_index("timestamp")
    fields = dict(open="first", high="max", low="min", close="last", volume="sum")
    candles = {
        label: add_indicators(
            raw.resample(rule, label="right", closed="left").agg(fields).dropna().reset_index()
        )
        for label, rule in (("5m", "5min"), ("15m", "15min"), ("1h", "1h"))
    }
    strategy = MarketStrategyRegistry.get_strategy(symbol, config)
    tracker = InstitutionalSetupTracker(symbol)
    frame = candles["5m"]
    for index in range(len(frame) - 12, len(frame)):
        row = frame.iloc[index]
        available = {key: table[table.timestamp <= row.timestamp] for key, table in candles.items()}
        action, setup, decision = market_entries.evaluate_market_entry(
            strategy, tracker, frame.iloc[:index + 1], row, {}, available, None, logging.getLogger("replay"),
        )
        assert action in {"LONG", "SHORT", "HOLD"}
        if action != "HOLD" and setup.startswith(("smc_fvg_fib_", "inst_")):
            assert market_entries.meets_entry_geometry(
                action, row.close, decision.stop_loss_price, decision.take_profit_price,
            )


def test_institutional_metadata_survives_reload(config, tmp_path):
    from backend.storage.storage import Storage

    storage = Storage(tmp_path / "test.db")
    client = Mock()
    client.get_account_leverage.return_value = 200
    client.get_contract_size.return_value = 100_000
    position = restore_untracked_exchange_position(
        "USDJPYm", "test", "demo", {"id": "21", "side": "LONG", "contracts": 0.01, "entryPrice": 150},
        client, storage, pd.Series({"close": 150}), logging.getLogger("test"),
    )
    position.setup_name = "inst_volume_profile_poc_long"
    position.institutional_setup_id = "setup-21"
    position.invalidation_price = 149.67
    storage.upsert_position(position)
    restored = storage.get_open_position("test", "USDJPYm", "21")
    assert restored.setup_name == position.setup_name
    assert restored.institutional_setup_id == "setup-21"
    assert restored.invalidation_price == 149.67


def test_paper_and_demo_can_keep_the_same_ticket_separately(tmp_path):
    from backend.storage.models import Position
    from backend.storage.storage import Storage

    storage = Storage(tmp_path / "modes.db")
    demo = Position("account", "USDJPYm", 0.01, 0.01, 150, 150000, 149.85, 150.30,
                    "demo", entry_order_id="123")
    paper = replace(demo, mode="paper")
    storage.upsert_position(demo)
    storage.upsert_position(paper)
    storage.close_position("account", "USDJPYm", "123", mode="paper")
    assert [p.mode for p in storage.get_open_positions("account")] == ["demo"]


def test_unconfirmed_order_is_not_retried_with_another_filling_policy(fake_mt5):
    api, client = fake_mt5
    api.order_send.return_value = None
    with pytest.raises(exchange_client.UnconfirmedOrderError):
        client.create_market_buy("USDJPYm", 0.01, {"sl": 149.85})
    assert api.order_send.call_count == 1
