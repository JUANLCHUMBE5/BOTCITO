import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

from backend.intelligence.ml_filter import FEATURE_NAMES, EntryQualityModel
from backend.intelligence.rag_memory import RAGMemoryEngine
from backend.markets.crypto.strategy import CryptoMarketStrategy
from backend.markets.metals.strategy import GoldMarketStrategy
from backend.markets.indices.strategy import IndicesMarketStrategy
from backend.services.market_entries import evaluate_candle_quality
from backend.signals.indicators import add_indicators


def _bars(sign, rsi, body):
    close = 2000 + sign * np.r_[np.arange(24) * 0.3, 12.0]
    opens = close - sign * np.r_[np.full(24, 0.4), body]
    return pd.DataFrame({
        "timestamp": pd.date_range(end="2026-10-01T15:00:00Z", periods=25, freq="min"),
        "close": close, "open": opens,
        "high": np.maximum(opens, close) + 0.8,
        "low": np.minimum(opens, close) - 0.8,
        "atr_14": 5.0, "rsi_14": rsi, "volume_ma_20": 100.0,
        "volume": [100.0] * 24 + [150.0],
        "ema_20": 2000 + sign * 2.0, "ema_50": 2000,
    })


@pytest.mark.parametrize("strategy", [GoldMarketStrategy, IndicesMarketStrategy])
@pytest.mark.parametrize("body", [0.0, 1.0])
def test_weak_candle_blocks_otherwise_valid_breakout(strategy, body):
    context = {"trend_1h_aligned": True, "trend_15m_aligned": True}
    strong = _bars(1, 55, 6)
    weak = _bars(1, 55, body)
    assert strategy().analyze_market(strong.iloc[-1], strong, context).action == "LONG"
    assert strategy().analyze_market(weak.iloc[-1], weak, context).action == "HOLD"


@pytest.mark.parametrize(("strategy", "sign", "rsi", "setup"), [
    (GoldMarketStrategy, 1, 80, "gold_early_impulse_long"),
    (GoldMarketStrategy, -1, 20, "gold_early_impulse_short"),
    (IndicesMarketStrategy, 1, 80, "nasdaq_impulse_breakout_long"),
    (IndicesMarketStrategy, -1, 20, "nasdaq_impulse_breakout_short"),
    (CryptoMarketStrategy, -1, 20, "btc_impulse_breakout_short"),
    (CryptoMarketStrategy, -1, 10, "btc_impulse_breakout_short"),
])
def test_displacement_can_pass_extreme_rsi(strategy, sign, rsi, setup):
    frame = _bars(sign, rsi, 6)
    trend = "aligned" if sign > 0 else "bearish"
    context = {f"trend_1h_{trend}": True, f"trend_15m_{trend}": True}
    result = strategy().analyze_market(frame.iloc[-1], frame, context)
    assert (result.action, result.setup_name) == ("LONG" if sign > 0 else "SHORT", setup)


@pytest.mark.parametrize(("sign", "direction"), [(1, "bullish"), (-1, "bearish")])
def test_indicator_columns_flag_displacement(sign, direction):
    bars = _bars(sign, 55, 6)
    bars.loc[:23, "high"] += 0.4
    bars.loc[:23, "low"] -= 0.4
    frame = add_indicators(bars)
    row = frame.iloc[-1]
    assert row["body_to_range_ratio"] == pytest.approx(6 / 7.6)
    assert row["body_atr"] == pytest.approx(6 / row["atr_14"])
    assert row["range_atr"] == pytest.approx(7.6 / row["atr_14"])
    assert row["dist_from_ema20_atr"] == pytest.approx(abs(row["close"] - row["ema_20"]) / row["atr_14"])
    assert not row["is_weak_candle"]
    assert row[f"is_{direction}_displacement"]
    assert frame.iloc[-2]["is_weak_candle"]


def test_pinbar_quality_gate():
    pinbar = pd.Series({"open": 100, "close": 100.2, "high": 100.3, "low": 99, "atr_14": 1})
    assert not evaluate_candle_quality(pinbar, "gold_ema_pullback_long")
    assert evaluate_candle_quality(pinbar, "gold_hammer_pinbar_long")
    pinbar["atr_14"] = 2
    assert not evaluate_candle_quality(pinbar, "gold_hammer_pinbar_long")


def test_rag_matches_mixed_widths_using_shared_prefix(tmp_path):
    engine = RAGMemoryEngine(tmp_path / "memory.json", min_samples=2)
    legacy = np.linspace(1, 2, 59).tolist()
    query = legacy + [-100.0] * 10
    for vector in (legacy, legacy, query, legacy[:49]):
        engine.record_trade_outcome("EURUSDm", "LONG", "", vector, 1.0)
    insight = engine.query_similarity("EURUSDm", "LONG", query)
    assert insight.samples_found == 3


class _FixedProbabilityModel:
    def predict_proba(self, features):
        return np.array([[0.45, 0.55]])


def test_ml_zero_override_uses_trained_threshold(tmp_path):
    path = tmp_path / "model.joblib"
    joblib.dump({
        "model": _FixedProbabilityModel(), "feature_names": FEATURE_NAMES,
        "metadata": {"version": 3, "threshold": 0.57, "approved_for_filter": True},
    }, path)
    model = EntryQualityModel(True, path, minimum_probability=0.0)
    result = model.evaluate(_bars(1, 55, 6).iloc[-1], {}, "EURUSDm", "LONG")
    assert result.available
    assert result.threshold == pytest.approx(0.57)
    assert not result.approved
