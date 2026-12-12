import logging
from threading import Lock
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

from backend.config import load_config
from backend.execution.execution import OrderExecutor
from backend.intelligence.ai_filter import SignalDecision
from backend.markets.metals.strategy import GoldMarketStrategy
from backend.markets.indices.strategy import IndicesMarketStrategy
from backend.risk.risk import AccountRuntime, AccountState
from backend.risk.strategy import MomentumStrategy
from backend.services import market_entries, trader
from backend.services import trader_evaluation, trader_signal_pipeline


@pytest.mark.parametrize("symbol,entry,stop_distance,pct", [
    ("US30m", 40_000, 15, 0.004),
    ("XAUUSDm", 3_000, 0.56, 0.002),
])
@pytest.mark.parametrize("direction,sign", [("LONG", 1), ("SHORT", -1)])
def test_execution_stop_floor_and_target(symbol, entry, stop_distance, pct, direction, sign):
    config = load_config()
    config.trading_mode = "demo"
    config.strategy.symbol_overrides[symbol] = {
        "fixed_stop_loss_pct": pct, "trade_volume_lots": 0.01, "max_initial_loss_usd": 0.0,
    }
    client = Mock()
    client.get_contract_size.return_value = 1
    client.get_symbol_spec.return_value = {"volume_min": 0.01}
    client.normalize_amount.side_effect = lambda symbol, amount: amount
    client.calculate_margin.return_value = 1
    strategy = MomentumStrategy(config.strategy)
    executor = OrderExecutor(config, config.accounts[0], symbol, "test", client, strategy, Mock(), None,
                             logging.getLogger(__name__))
    decision = SimpleNamespace(stop_loss_price=entry - sign * stop_distance,
                               take_profit_price=entry + sign * 2 * stop_distance)

    plan = executor.execute_entry(direction, decision, entry, 5000, {}, {}, AccountState(5000), 0.1,
                                  preview_only=True)

    assert plan["stop_loss_price"] == pytest.approx(entry * (1 - sign * pct))
    assert plan["take_profit_price"] == pytest.approx(entry * (1 + sign * 2 * pct))

    config.strategy.symbol_overrides[symbol].update(
        max_initial_loss_usd=entry * pct * 0.005, demo_fixed_lot_enabled=True,
    )
    client.fetch_ticker.return_value = {"bid": entry, "ask": entry}
    assert executor.execute_entry(
        direction, decision, entry, 100, {}, {}, AccountState(100), 0.1, preview_only=True,
    ) is None


def test_indices_minimum_and_gold_smc_cap(monkeypatch):
    assert market_entries.minimum_entry_stop(IndicesMarketStrategy("US30m"), 40_000, 0) == 60
    config = load_config()
    config.strategy_mode = "hybrid_auto"
    config.strategy.symbol_overrides["XAUUSDm"] = {"fixed_stop_loss_pct": 0.002}
    strategy = GoldMarketStrategy("XAUUSDm", config)
    row = pd.Series({"close": 3000, "timestamp": pd.Timestamp("2026-10-01T15:00:00Z")})
    detector = Mock(return_value=SimpleNamespace(
        valid=True, direction="LONG", stop_loss_price=2994, take_profit_price=3012, reason="test",
    ))
    monkeypatch.setattr(market_entries, "detect_smc_fvg_fib_setup", detector)

    direction, setup, decision = market_entries.evaluate_market_entry(
        strategy, Mock(get_triggered_setups=Mock(return_value=[])), pd.DataFrame([row]), row,
        {}, {}, None, logging.getLogger(__name__),
    )

    assert detector.call_args.kwargs["max_stop_distance"] == 24
    assert (direction, setup, decision.stop_loss_price) == ("LONG", "smc_fvg_fib_long", 2994)


def test_trader_blocks_buy_when_same_symbol_has_open_sell(monkeypatch):
    config = load_config()
    config.experiment.enabled = False
    config.strategy.max_simultaneous_positions = 2
    config.strategy.symbol_overrides["XAUUSDm"] = {"execution_enabled": True}
    config.news.enabled = False
    runtime = AccountRuntime.from_balance(100)
    worker = Mock(
        app_config=config, symbol="XAUUSDm", runtime=runtime, state=runtime.state,
        executed_signal_keys=set(), directional_cooldown_until={}, snapshot_lock=Lock(),
        executor=Mock(execution_retry_after=0), last_audit_key="",
    )
    worker.controller.is_paused.return_value = False
    worker.entry_quality_model.evaluate.return_value = SimpleNamespace(
        available=False, approved=True, probability=None, threshold=None,
    )
    worker.rag_memory.query_similarity.return_value = SimpleNamespace(
        available=False, samples_found=0, confidence_delta=0, reason="",
    )
    worker.setup_circuit_breaker.is_blocked.return_value = (False, "")
    worker.client.validate_symbol_market.return_value = (True, "")
    worker.client.fetch_ticker.return_value = {"bid": 3000, "ask": 3000}
    worker.client.get_account_info.return_value = {"balance": 100}
    worker.storage.get_paper_daily_stats.return_value = {"entries": 0, "realized_pnl": 0}
    worker.macro_calendar.is_news_blocked.return_value = (False, "")
    worker.loss_pattern_guard.evaluate.return_value.blocked = False
    worker.session_stats.adjustment.return_value = {
        "score_bonus": 0.0, "risk_factor": 1.0, "samples": 0, "win_rate": 0.0,
    }
    worker._symbol_daily_loss_breached = Mock(return_value=False)
    worker._weekend_close_imminent = Mock(return_value=False)
    worker._open_positions.return_value = [SimpleNamespace(side="SHORT")]
    monkeypatch.setattr(trader_signal_pipeline, "evaluate_market_entry", Mock(return_value=(
        "LONG", "gold_modular", SignalDecision(True, 99, "test", "buy"),
    )))
    monkeypatch.setattr(trader_evaluation, "build_closed_timeframe_context", Mock(return_value=None))
    row = pd.Series({"close": 3000, "volume_ratio": 1, "atr_pct": 0.002, "rsi_14": 55, "macd": 0})

    for stage in (
        "_begin_signal_evaluation", "_detect_entry_signal", "_score_entry_signal",
        "_apply_entry_gates", "_prepare_entry_plan", "_reserve_portfolio_capacity",
        "_publish_signal_snapshot", "_apply_counter_trend_filters",
        "_execute_approved_entry", "_audit_signal_evaluation",
    ):
        setattr(worker, stage, getattr(trader.AccountTrader, stage).__get__(worker))

    trader.AccountTrader._evaluate_signals(worker, pd.DataFrame([row]), row, {})

    worker._open_positions.assert_called_once_with("XAUUSDm")
    worker.executor.execute_entry.assert_not_called()
    assert worker.latest_ai_decision["rejection_reason"] == (
        "auto-hedging bloqueado: ya existe posición SHORT abierta en XAUUSDm"
    )
