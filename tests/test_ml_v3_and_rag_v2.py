import json

import joblib
import numpy as np
import pandas as pd
import pytest

from backend.intelligence.ml_filter import FEATURE_NAMES, EntryQualityModel, build_feature_frame
from backend.intelligence.rag_memory import RAGMemoryEngine
from backend.services.trader import _rag_consensus


def _bars():
    close = pd.Series(np.arange(100.0, 132.0))
    return pd.DataFrame({
        "timestamp": pd.date_range("2026-01-01", periods=len(close), freq="min", tz="UTC"),
        "open": close - 0.5, "close": close, "high": close + 0.25, "low": close - 1,
        "atr_pct": 0.01,
    })


def test_v3_features_are_causal_and_exclude_current_donchian_bar():
    bars = _bars()
    columns = FEATURE_NAMES[69:]
    assert len(FEATURE_NAMES) == 75
    for direction, sign in (("LONG", 1), ("SHORT", -1)):
        features = build_feature_frame(bars, pd.DataFrame(index=bars.index), "ETHUSDm", direction)
        prefix = bars.iloc[:24]
        prefix_features = build_feature_frame(prefix, pd.DataFrame(index=prefix.index), "ETHUSDm", direction)
        pd.testing.assert_frame_equal(features.loc[:23, columns], prefix_features[columns])
        last = features.iloc[-1]
        assert last["kaufman_efficiency_ratio_10"] == pytest.approx(1)
        assert last["directional_consecutive_impulse_bars"] == sign
        assert last["directional_mean_reversion_zscore_20"] == pytest.approx(
            sign * 9.5 / bars["close"].tail(20).std()
        )
        assert last["directional_donchian_breakout_prox_20"] == pytest.approx(
            0.75 / 1.31 if sign > 0 else -10
        )


class _ArtifactModel:
    def __init__(self, columns):
        self.columns = columns

    def predict_proba(self, features):
        assert list(features.columns) == self.columns
        assert len(features) == 1
        if len(self.columns) == 75:
            assert features["kaufman_efficiency_ratio_10"].iloc[0] == pytest.approx(1)
        return np.array([[0.2, 0.8]])


@pytest.mark.parametrize(("version", "width"), [(1, 59), (2, 69), (3, 75)])
def test_model_loads_all_feature_widths_and_uses_closed_history(tmp_path, version, width):
    columns = FEATURE_NAMES[:width][::-1]
    path = tmp_path / "model.joblib"
    joblib.dump({
        "model": _ArtifactModel(columns), "feature_names": columns,
        "metadata": {"version": version, "approved_for_filter": True},
    }, path)
    bars = _bars()
    result = EntryQualityModel(True, path).evaluate(bars.iloc[-1], {}, "ETHUSDm", "LONG", history=bars)
    assert result.available and result.approved
    assert result.probability == pytest.approx(0.8)


def test_rag_isolates_asset_families_even_for_legacy_entries(tmp_path):
    path = tmp_path / "memory.json"
    vec = [1, 2, 3]
    path.write_text(json.dumps({"version": 1, "entries": [
        {"symbol": "ETHUSDm", "direction": "LONG", "features": vec, "pnl_usd": -2, "won": False}
    ]}), encoding="utf-8")
    memory = RAGMemoryEngine(path, min_samples=1)
    assert memory.query_similarity("ETHUSDm", "LONG", vec).samples_found == 1
    assert memory.query_similarity("US500m", "LONG", vec).samples_found == 0


def test_rag_weights_clipped_r_multiples_and_shrinks_win_rate(tmp_path):
    path = tmp_path / "memory.json"
    memory = RAGMemoryEngine(path, min_samples=2)
    vec = [1, 2, 3]
    memory.record_trade_outcome("ETHUSDm", "LONG", "", vec, 30, risk_usd=2, session="US", regime="trend")
    memory.record_trade_outcome("BTCUSDm", "LONG", "", vec, -10, risk_usd=1, session="Asia", regime="range")
    memory = RAGMemoryEngine(path, min_samples=2)
    insight = memory.query_similarity("ETHUSDm", "LONG", vec, session="US", regime="trend")
    win_weight, loss_weight = 1.35 * 1.20 * 1.20, 0.65 * 0.85 * 0.80
    total = win_weight + loss_weight
    n_eff = total**2 / (win_weight**2 + loss_weight**2)
    assert insight.average_pnl_r == pytest.approx((5 * win_weight - 3 * loss_weight) / total)
    assert insight.effective_samples == pytest.approx(n_eff)
    assert insight.win_rate == pytest.approx((n_eff * win_weight / total + 1) / (n_eff + 2))


def test_consensus_protects_strong_ml_unless_the_symbol_has_its_own_chronic_trap(tmp_path):
    memory = RAGMemoryEngine(tmp_path / "memory.json", min_samples=3)
    vec = [1, 2, 3]
    for _ in range(3):
        memory.record_trade_outcome("BTCUSDm", "LONG", "", vec, -2, risk_usd=1)
    peer = memory.query_similarity("ETHUSDm", "LONG", vec)
    local = memory.query_similarity("BTCUSDm", "LONG", vec)
    assert "RAG ALERTA TRAMPA (CRÓNICA)" in local.reason
    assert _rag_consensus(peer, True, 0.72, 0.60) == (-10, True)
    assert _rag_consensus(local, True, 0.72, 0.60) == (-10, False)
    assert _rag_consensus(peer, True, 0.71, 0.60) == (-20, False)
    assert _rag_consensus(peer, False, 0.90, 0.60) == (-20, False)
