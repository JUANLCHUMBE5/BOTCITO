from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import logging
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

import numpy as np
import pandas as pd
import pytest

from backend.config import load_config
from backend.controllers.web_server import ThreadingHTTPServer, WebDashboardServer
from backend.intelligence.rag_memory import RAGMemoryEngine
from backend.markets.energy.strategy import EnergyMarketStrategy
from backend.markets.forex.strategy import ForexMarketStrategy
from backend.markets.metals.strategy import GoldMarketStrategy
from backend.risk.risk import calculate_potential_loss
from backend.services.position_evaluator import evaluate_long_position
from backend.services.reconciliation import reconcile_exchange_position, restore_untracked_exchange_position
from backend.services.trader import AccountTrader
from backend.signals.indicators import add_indicators, calculate_adx
from backend.storage.models import Position


def test_adx_and_rsi_steady_rally_and_nonzero_index() -> None:
    n = 30
    close = np.linspace(100.0, 129.0, n)
    # Velas alcistas con mínimos crecientes más pronunciados que los máximos crecientes
    low = close - np.linspace(3.0, 0.2, n)
    high = close + 0.3
    open_ = close - 0.5
    df = pd.DataFrame(
        {
            "timestamp": pd.date_range("2026-10-01T15:00:00Z", periods=n, freq="min"),
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": 100.0,
        },
        index=pd.RangeIndex(start=50, stop=50 + n),
    )
    out = add_indicators(calculate_adx(df))
    assert out["plus_di"].iloc[-1] > out["minus_di"].iloc[-1]
    assert out["adx"].iloc[-1] > 20.0
    assert out["rsi_14"].iloc[-1] == pytest.approx(100.0)


def test_market_regime_neutral_h1_bearish_m15_is_rango_bajista(monkeypatch) -> None:
    monkeypatch.setattr(
        "backend.services.trader_context.build_dataframe",
        lambda raw: pd.DataFrame({"timestamp": [1, 2, 3], "open": 1.0, "high": 1.1, "low": 0.9, "close": 1.0, "volume": 1.0}),
    )
    monkeypatch.setattr("backend.services.trader_context.add_indicators", lambda df: df)
    monkeypatch.setattr("backend.services.trader_context.summarize_timeframe", lambda sig, tf: {})
    monkeypatch.setattr("backend.services.trader_context.build_daily_liquidity_context", lambda df: {})

    def fake_tf_ctx(_df, timeframe):
        if timeframe == "15m":
            return {"trend_15m_bearish": True}
        return {}

    monkeypatch.setattr("backend.services.trader_context.build_closed_timeframe_context", fake_tf_ctx)

    client = Mock()
    client.fetch_ohlcv.return_value = [[1, 1, 1, 1, 1, 1]] * 5
    trader = SimpleNamespace(
        symbol="USTECm",
        market_context_updated_at=None,
        market_context_cache={},
        _tf_context_cache={},
        timeframe_dataframes={},
        client=client,
        logger=logging.getLogger("test-regime"),
        app_config=SimpleNamespace(
            strategy=SimpleNamespace(max_distance_from_ema20_pct=0.01, min_atr_pct=0.0002)
        ),
    )
    ctx = AccountTrader._get_market_context(
        trader, pd.Series({"adx": 22.0, "distance_from_ema20_pct": 0.001, "bb_width_pct": 0.002})
    )
    assert ctx["market_regime"] == "rango_bajista"
    assert "MIXTO" not in ctx["market_regime"].upper()


def test_gold_strategy_passes_full_closed_df_including_bounce_candle() -> None:
    strategy = GoldMarketStrategy()
    # 20 velas: últimas 3 previas rojas, pero la vela señal (iloc[-1]) revierte alcista
    closes = [3500.0 - i * 0.4 for i in range(19)] + [3498.5]
    opens = [3500.3 - i * 0.4 for i in range(19)] + [3493.0]
    frame = pd.DataFrame({
        "timestamp": pd.date_range("2026-10-01T15:00:00Z", periods=20, freq="min"),
        "open": opens,
        "high": np.maximum(opens, closes) + 0.5,
        "low": np.minimum(opens, closes) - 0.5,
        "close": closes,
        "atr_14": 3.0,
        "ema_20": 3495.0,
        "ema_50": 3490.0,
        "rsi_14": 55.0,
        "adx": 24.0,
        "volume": [100.0] * 19 + [200.0],
        "volume_ma_20": 100.0,
    })
    seen_last_closes: list[float] = []

    def spy_m1(live_candle, history_df, atr, direction):
        seen_last_closes.append(float(history_df["close"].iloc[-1]))
        return True, ""

    strategy._check_m1_momentum_confirmation = spy_m1  # type: ignore[method-assign]
    strategy.analyze_market(frame.iloc[-1], frame, {"trend_1h_aligned": True, "trend_15m_aligned": True})
    assert seen_last_closes, "Debe evaluar el filtro M1 sobre los candidatos"
    assert all(val == pytest.approx(3498.5) for val in seen_last_closes)


def test_energy_strategy_evaluates_short_when_htf_neutral_and_rsi_in_overlap() -> None:
    strategy = EnergyMarketStrategy()
    # Consolidación válida sin breakout alcista, con breakout bajista y RSI=48 (zona de solape 42..58)
    closes = [70.0, 70.3, 69.8, 70.2, 69.9] * 4 + [70.0, 70.1, 70.0, 69.9, 69.3]
    opens = [c + 0.05 for c in closes[:-1]] + [69.9]
    highs = [70.35] * 24 + [69.95]
    lows = [69.75] * 24 + [69.25]
    frame = pd.DataFrame({
        "timestamp": pd.date_range("2026-10-01T15:00:00Z", periods=25, freq="min"),
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "atr_14": 0.30,
        "ema_20": np.linspace(70.1, 69.8, 25),
        "ema_50": 70.0,
        "rsi_14": 48.0,
        "volume": [100.0] * 24 + [200.0],
        "volume_ma_20": 100.0,
    })
    result = strategy.analyze_market(frame.iloc[-1], frame, {})
    assert result.action == "SHORT"
    assert result.setup_name == "oil_range_breakout_short"


def test_forex_exit_honors_180s_grace_period() -> None:
    strategy = ForexMarketStrategy()
    now = datetime(2026, 10, 1, 15, 5, 0, tzinfo=timezone.utc)
    candle = pd.Series({"timestamp": now, "close": 1.10})
    ctx = {"trend_1h_aligned": True, "trend_15m_aligned": True}

    recent_pos = SimpleNamespace(side="SHORT", opened_at=(now - timedelta(seconds=60)).isoformat())
    assert strategy.evaluate_exit(recent_pos, 1.10, candle, ctx) == (False, "", 0.0)

    mature_pos = SimpleNamespace(side="SHORT", opened_at=(now - timedelta(seconds=240)).isoformat())
    should_close, reason, _ = strategy.evaluate_exit(mature_pos, 1.10, candle, ctx)
    assert (should_close, reason) == (False, "")


def test_position_evaluator_prioritizes_tp_and_sl_over_partial_ladder() -> None:
    cfg = replace(
        load_config("config/settings.json").strategy,
        symbol_overrides={},
        take_profit_ladder=[{"target_pct": 0.001, "close_ratio": 0.5}],
        breakeven_trigger_pct=0.01,
        trailing_activation_pct=0.02,
        trailing_distance_pct=0.01,
        profit_lock_activation_usd=100.0,
        profit_lock_floor_usd=50.0,
    )
    pos = Position(
        account_name="demo",
        symbol="EURUSDm",
        quantity=0.04,
        initial_quantity=0.04,
        entry_price=1.1000,
        cost_usdt=4.4,
        stop_loss_price=1.0950,
        take_profit_price=1.1020,
        mode="demo",
        side="LONG",
        ladder_step=0,
    )
    row = pd.Series({"close": 1.1025, "atr_14": 0.0005})
    res = evaluate_long_position(pos, row, cfg)
    assert res["should_close"] and res["reason"] == "take_profit_target"


def test_reconciliation_propagates_mt5_reason_and_clears_losing_trailing() -> None:
    client = Mock()
    client.get_account_leverage.return_value = 200
    client.get_contract_size.return_value = 100_000
    pos = restore_untracked_exchange_position(
        "EURUSDm",
        "test",
        "demo",
        {"id": "55", "side": "LONG", "contracts": 0.02, "entryPrice": 1.1000, "sl": 1.0950, "tp": 1.1100},
        client,
        Mock(),
        pd.Series({"close": 1.1000}),
        logging.getLogger("test-recon"),
    )
    assert pos.trailing_stop_price == 0.0

    executor = Mock(client=client)
    client.get_position_close_summary.return_value = {
        "id": "99",
        "price": 1.0950,
        "pnl": -1.0,
        "close_reason": "mt5_stop_loss",
        "deal_reason": 4,
    }
    state = SimpleNamespace()
    reconcile_exchange_position(pos, None, "demo", 1.0950, Mock(), state, executor, logging.getLogger("test-recon"))
    assert executor.close_position_quantity.call_args.args[3] == "mt5_stop_loss"


def test_calculate_potential_loss_uses_tick_value_for_jpy_crosses() -> None:
    # GBPJPY ~ 195 vs USDJPY ~ 150: tick_value=0.6667 por 0.001 tick en 1 lote (~666.7 USD por 1.0 JPY)
    loss_with_ticks = calculate_potential_loss(
        entry_price=195.0,
        stop_loss_price=194.7,  # 0.30 JPY
        contract_size=100_000.0,
        quantity=0.05,
        symbol="GBPJPYm",
        tick_value=0.6666666667,
        tick_size=0.001,
    )
    assert loss_with_ticks == pytest.approx(10.0, rel=1e-4)


def test_rag_memory_defaults_match_69d_vectors(tmp_path) -> None:
    engine = RAGMemoryEngine(storage_path=tmp_path / "rag.json")
    assert engine.similarity_threshold == pytest.approx(0.42)
    assert engine.min_samples == 4

    rng = np.random.default_rng(7)
    base = rng.normal(0.0, 1.0, 69)
    # Mezcla de trades ganadores cerca de `base` y perdedores en otro régimen para z-score realista
    for _ in range(6):
        vec = base + rng.normal(0.0, 0.25, 69)
        engine.record_trade_outcome(
            symbol="EURUSDm",
            direction="LONG",
            setup="test_setup",
            feature_vector=vec.tolist(),
            pnl_usd=2.0,
            risk_usd=1.0,
        )
    for _ in range(4):
        vec = -base + rng.normal(0.0, 0.25, 69)
        engine.record_trade_outcome(
            symbol="EURUSDm",
            direction="LONG",
            setup="other_setup",
            feature_vector=vec.tolist(),
            pnl_usd=-1.0,
            risk_usd=1.0,
        )
    insight = engine.query_similarity("EURUSDm", "LONG", base.tolist())
    assert insight.samples_found >= 4
    assert insight.confidence_delta > 0.0


def test_single_instance_mutex_and_exclusive_port() -> None:
    import main as launcher

    config = load_config("config/settings.json")

    mutex_name = f"Local\\XRPTradingBot_Test_{uuid.uuid4().hex}"
    handle = launcher._acquire_single_instance_lock(mutex_name)
    try:
        with pytest.raises(RuntimeError, match="otra instancia"):
            launcher._acquire_single_instance_lock(mutex_name)
    finally:
        launcher._release_single_instance_lock(handle)

    assert ThreadingHTTPServer.allow_reuse_address is False
    config.web.enabled = True
    config.web.host = "127.0.0.1"
    config.web.port = 0
    first = WebDashboardServer(config, Mock(), Mock(), [])
    first.start()
    try:
        bound_port = first._server.server_address[1]
        config.web.port = bound_port
        second = WebDashboardServer(config, Mock(), Mock(), [])
        with pytest.raises(OSError):
            second.start()
    finally:
        first.stop()
