from dataclasses import replace
from datetime import datetime, timedelta, timezone
import logging
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

from backend.config import load_config
from backend.markets.base.market_types import MarketCategory
from backend.markets.crypto.strategy import CryptoMarketStrategy
from backend.markets.metals.strategy import GoldMarketStrategy
from backend.services import market_entries
from backend.services.position_evaluator import evaluate_long_position
from backend.storage.models import Position
from backend.storage.storage import Storage


@pytest.mark.parametrize("side,sign,extreme_rsi,threshold,reason", [
    ("LONG", -1, 34, 35, "crypto_structural_breakdown_cut_long"),
    ("SHORT", 1, 66, 65, "crypto_structural_breakup_cut_short"),
])
def test_crypto_exit_requires_age_and_closed_m1_confirmation(side, sign, extreme_rsi, threshold, reason):
    strategy = CryptoMarketStrategy()
    position = SimpleNamespace(side=side, entry_price=100)
    candle = pd.Series({"close": 100 + sign, "ema_20": 100 + sign, "ema_50": 100, "rsi_14": extreme_rsi})
    now = datetime.now(timezone.utc)
    position.opened_at = (now - timedelta(seconds=170)).isoformat()
    assert not strategy.evaluate_exit(position, 100 + sign, candle, {})[0]

    position.opened_at = (now - timedelta(seconds=180)).isoformat()
    assert strategy.evaluate_exit(position, 100 - sign, candle, {}) == (False, "", 0.0)
    assert not strategy.evaluate_exit(position, 100 + sign, None, {})[0]
    for indicator in ("close", "ema_20", "rsi_14"):
        unconfirmed = candle.copy()
        unconfirmed[indicator] = threshold if indicator == "rsi_14" else 100
        assert not strategy.evaluate_exit(position, 100 + sign, unconfirmed, {})[0]


@pytest.mark.parametrize("category,symbol,institutional_risk,smc_risk,spread_pct,expected", [
    (MarketCategory.GOLD, "XAUUSDm", 9, 3, 0, "smc_fvg_fib_long"),
    (MarketCategory.CRYPTO, "BTCUSDTm", 13, 2, 0, "modular"),
    (MarketCategory.CRYPTO, "BTCUSDTm", 13, 3, 0.004, "modular"),
    (MarketCategory.CRYPTO, "BTCUSDTm", 13, 3, 0, "smc_fvg_fib_long"),
])
def test_entry_geometry_can_fall_back(category, symbol, institutional_risk, smc_risk, spread_pct, expected, monkeypatch):
    strategy = Mock(symbol=symbol, category=category, config=None)
    strategy.get_session_info.return_value.is_tradable = True
    strategy.get_risk_parameters.return_value.min_stop_distance_points = 2
    strategy.analyze_market.return_value = SimpleNamespace(
        action="LONG", setup_name="modular", reasons=[], score=80, stop_loss_price=995, take_profit_price=1010,
    )
    tracker = Mock()
    tracker.get_triggered_setups.return_value = [SimpleNamespace(
        is_long=True, stop_loss_price=1000 - institutional_risk, take_profit_price=1030,
        risk_reward_ratio=2.5, created_at=0, setup_type="test", setup_id="test", invalidation_price=None,
    )]
    smc = SimpleNamespace(valid=True, direction="LONG", stop_loss_price=1000 - smc_risk,
                          take_profit_price=1010, reason="test")
    monkeypatch.setattr(market_entries, "detect_smc_fvg_fib_setup", lambda *args, **kwargs: smc)
    row = pd.Series({"close": 1000, "open": 998, "high": 1001, "low": 998, "atr_14": 3})
    action, setup, _ = market_entries.evaluate_market_entry(
        strategy, tracker, pd.DataFrame([row]), row, {"micro_spread_pct": spread_pct}, {}, None,
        logging.getLogger(__name__),
    )
    assert (action, setup) == ("LONG", expected)


@pytest.mark.parametrize("symbol,price,minimum", [
    ("XAUUSDm", 2000, 2.0), ("xagusdm", 30, 0.10), ("Silver", 30, 0.10),
])
def test_gold_module_uses_symbol_specific_stop_floor(symbol, price, minimum):
    strategy = GoldMarketStrategy(symbol)
    row = pd.Series({
        "timestamp": pd.Timestamp("2026-10-01T15:00:00Z"), "close": price, "open": price - 0.02,
        "ema_20": price - 0.01, "ema_50": price - 0.02, "atr_14": 0.03, "rsi_14": 55,
        "low": price - 0.02, "high": price + 0.01,
    })
    analysis = strategy.analyze_market(row, pd.DataFrame([row] * 25), {}, None)
    assert analysis.action == "LONG"
    assert price - analysis.stop_loss_price == pytest.approx(minimum)


@pytest.fixture
def evaluator_config():
    return replace(load_config("config/settings.json").strategy, symbol_overrides={})


def test_partial_tp_uses_percentage_with_one_atr_floor(evaluator_config):
    config = replace(
        evaluator_config, take_profit_ladder=[{"target_pct": 0.0015, "close_ratio": 0.5}],
        breakeven_trigger_pct=0.01, trailing_activation_pct=0.01, profit_lock_activation_usd=100,
    )
    position = Position("test", "US30m", 0.02, 0.02, 40000, 800, 39700, 41000, "demo")
    assert not evaluate_long_position(position, pd.Series({"close": 40060, "atr_14": 70}), config)["should_close"]
    result = evaluate_long_position(position, pd.Series({"close": 40060, "atr_14": 30}), config)
    assert result["reason"] == "partial_tp_ladder_1"
    assert result["quantity"] == pytest.approx(0.01)


@pytest.mark.parametrize("symbol", ["US30m", "USTECm", "US500m", "BTCUSDTm", "ETHUSDm", "SOLUSDm"])
def test_profit_lock_gives_indices_and_crypto_more_room(symbol, evaluator_config):
    config = replace(
        evaluator_config, take_profit_ladder=[], breakeven_trigger_pct=0.1, trailing_activation_pct=0.1,
        profit_lock_activation_usd=0.1, profit_lock_floor_usd=0.01,
    )
    position = Position("test", symbol, 0.02, 0.02, 100, 100, 90, 120, "demo", highest_price=101.8)
    result = evaluate_long_position(position, pd.Series({"close": 100.95, "atr_14": 1}), config)
    assert not result["should_close"]
    assert position.stop_loss_price == pytest.approx(100.9)


def test_initial_stop_survives_stop_update(tmp_path):
    store = Storage(tmp_path / "positions.db")
    position = Position("test", "US30m", 0.02, 0.02, 40000, 800, 39700, 41000, "demo",
                        entry_order_id="test", initial_stop_loss_price=39700)
    store.upsert_position(position)
    position = store.get_open_position("test", "US30m", "test")
    position.stop_loss_price = 40010
    store.upsert_position(position)
    reloaded = store.get_open_position("test", "US30m", "test")
    assert reloaded.initial_stop_loss_price == 39700
    assert reloaded.stop_loss_price == 40010
