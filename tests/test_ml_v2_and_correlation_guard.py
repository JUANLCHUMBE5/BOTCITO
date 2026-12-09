from types import SimpleNamespace

import joblib
import numpy as np
import pandas as pd
import pytest

from backend.intelligence.ml_filter import FEATURE_NAMES, EntryQualityModel, build_feature_frame
from backend.risk.risk import AccountRuntime, get_exposure_keys
from backend.signals.indicators import add_indicators
from scripts.train_entry_quality_model import _barrier_labels, _purged_cv_splits, _sample_uniqueness_weights


class ColumnCheckingModel:
    def __init__(self, columns):
        self.columns = columns

    def predict_proba(self, features):
        assert list(features.columns) == self.columns
        return np.array([[0.2, 0.8]])


@pytest.mark.parametrize(("version", "width"), [(1, 59), (2, 69)])
def test_loads_both_ml_versions_in_artifact_column_order(tmp_path, version, width):
    columns = FEATURE_NAMES[:width][::-1]
    path = tmp_path / "model.joblib"
    joblib.dump({
        "model": ColumnCheckingModel(columns),
        "feature_names": columns,
        "metadata": {"version": version, "approved_for_filter": True},
    }, path)
    decision = EntryQualityModel(True, path).evaluate(pd.Series(dtype=float), {}, "BTCUSDTm", "LONG")
    assert decision.available and decision.approved
    assert decision.probability == pytest.approx(0.8)


def test_ml_v2_features_are_causal_and_accept_partial_frames():
    raw = pd.DataFrame({
        "timestamp": pd.date_range("2026-01-01", periods=50, freq="min", tz="UTC"),
        "open": 100 + np.arange(50) * 0.1,
        "volume": 100 + np.arange(50) ** 2,
    })
    raw["close"] = raw["open"] + 0.5
    raw["low"] = raw["open"] - 1.0
    raw["high"] = raw["open"] + 1.0 + np.arange(50) * 0.05
    columns = FEATURE_NAMES[59:]

    def features(data, side):
        return build_feature_frame(add_indicators(data), pd.DataFrame(index=data.index), "USTECm", side)[columns]

    full = features(raw, "LONG")
    for prefix in (10, 23, 37):
        pd.testing.assert_frame_equal(features(raw.iloc[:prefix], "LONG"), full.iloc[:prefix])
    short = features(raw, "SHORT")
    assert full["body_to_range_ratio"].iloc[0] == pytest.approx(0.25)
    assert short["directional_clv"].iloc[0] == pytest.approx(-0.5)
    np.testing.assert_allclose(full["favorable_wick_rejection_ratio"], short["adverse_wick_rejection_ratio"])
    partial = pd.DataFrame(index=[0])
    assert (build_feature_frame(partial, partial, "USTECm", "LONG")[columns] == 0).all().all()


def test_vertical_barrier_uniqueness_and_purged_splits():
    bars = pd.DataFrame({"open": [100] * 6, "high": [101] * 6, "low": [99] * 6,
                         "close": [100, 100, 101, 99, 100, 100]})
    labels, valid, returns, offsets = _barrier_labels(bars, "LONG", 0.02, 0.04, 2)
    np.testing.assert_array_equal(valid, [True, True, True, True, False, False])
    np.testing.assert_array_equal(labels[:4], [1, 0, 0, 0])
    np.testing.assert_allclose(returns[:4], [0.5, -0.5, 0, 0])
    np.testing.assert_array_equal(offsets[:4], [2, 2, 2, 2])
    np.testing.assert_allclose(_sample_uniqueness_weights([0, 1], [2, 1], 3), [2 / 3, 1 / 2])

    times = pd.date_range("2026-01-01", periods=20, freq="min")
    folds = list(_purged_cv_splits(times, np.ones(20, dtype=int), n_splits=5, embargo_bars=2))
    assert len(folds) == 5
    for train, test in folds:
        assert ((train + 1 < test.min()) | (train > test.max() + 3)).all()


def _reserve(runtime, positions, symbol, cap):
    return runtime.reserve_portfolio_entry(
        len(positions), 8, 90, 70, False, 72, False, False,
        symbol=symbol, side="LONG", bucket_cap=cap, portfolio_positions=positions,
    )


def test_correlation_bucket_counts_pending_and_frees_capacity_at_breakeven():
    runtime = AccountRuntime.from_balance(1000)
    first = SimpleNamespace(symbol="USTECm", side="LONG", breakeven_armed=False,
                            entry_price=100, stop_loss_price=99)
    assert _reserve(runtime, [first], "NVDAm", 2)[0]
    assert not _reserve(runtime, [first], "US30m", 2)[0]
    runtime.release_entry(exposure_keys=get_exposure_keys("NVDAm", "LONG"))
    second = SimpleNamespace(**vars(first) | {"symbol": "NVDAm"})
    assert not _reserve(runtime, [first, second], "US30m", 2)[0]
    first.stop_loss_price = first.entry_price
    assert _reserve(runtime, [first, second], "US30m", 2)[0]
    runtime.release_entry(exposure_keys=get_exposure_keys("US30m", "LONG"))
    assert runtime.pending_entries == 0
    assert runtime.pending_bucket_entries == {}


def test_high_vol_cap_one_and_inverse_usd_exposure():
    runtime = AccountRuntime.from_balance(1000)
    assert _reserve(runtime, [], "USDJPYm", 1)[0]
    assert ("JPY_CARRY", "LONG") in runtime.pending_bucket_entries
    assert ("USD_EXPOSURE", "SHORT") in runtime.pending_bucket_entries
    assert not _reserve(runtime, [], "EURJPYm", 1)[0]
    assert _reserve(runtime, [], "EURUSDm", 1)[0]
    runtime.release_entry(exposure_keys=get_exposure_keys("USDJPYm", "LONG"))
    assert not _reserve(runtime, [], "EURJPYm", 1)[0]
    assert _reserve(runtime, [], "GBPJPYm", 1)[0]
