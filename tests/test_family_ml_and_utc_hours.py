from __future__ import annotations

import json
import logging
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

from backend.config import load_config, validate_config
from backend.intelligence.ml_filter import (
    FEATURE_NAMES,
    EntryQualityModel,
    asset_family_for_symbol,
)
from backend.modules import MarketStrategyRegistry
from backend.modules.base.market_session import MarketSessionManager
from backend.modules.base.market_types import MarketCategory, MarketSessionState
from backend.modules.crypto.strategy import CryptoMarketStrategy
from backend.modules.indices.strategy import IndicesMarketStrategy
from backend.services.market_entries import evaluate_market_entry
from backend.signals.institutional_tracker import (
    STATE_TRIGGER_CONFIRMED,
    InstitutionalSetup,
    InstitutionalSetupTracker,
)
from scripts import train_entry_quality_model


class _FixedProbModel:
    """Picklable deterministic binary classifier for ML routing tests."""

    def __init__(self, prob: float) -> None:
        self.prob = float(prob)

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        n = len(X)
        return np.column_stack([np.full(n, 1.0 - self.prob), np.full(n, self.prob)])


def _sample_row(ts: str = "2026-10-01T14:30:00Z", close: float = 2650.0) -> pd.Series:
    return pd.Series(
        {
            "timestamp": pd.Timestamp(ts),
            "open": close - 1.0,
            "high": close + 2.0,
            "low": close - 2.0,
            "close": close,
            "atr_pct": 0.001,
            "rsi_14": 55.0,
        }
    )


def _dump_model_artifact(
    model_path: Path,
    prob: float,
    metadata: dict,
    *,
    report_path: Path | None = None,
    report_payload: dict | None = None,
) -> None:
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "model": _FixedProbModel(prob),
            "feature_names": FEATURE_NAMES,
            "metadata": metadata,
        },
        model_path,
    )
    if report_path is not None and report_payload is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")


@pytest.mark.parametrize(
    ("symbol", "expected_family"),
    [
        ("XAUUSDm", "gold"),
        ("XAGUSDm", "gold"),
        ("GOLD", "gold"),
        ("BTCUSDTm", "crypto"),
        ("ETHUSDm", "crypto"),
        ("SOLUSDm", "crypto"),
        ("XRP/USDT:USDT", "crypto"),
        ("USTECm", "indices"),
        ("US30m", "indices"),
        ("US500m", "indices"),
        ("SP500m", "indices"),
        ("USOILm", "energy"),
        ("UKOILm", "energy"),
        ("EURUSDm", "forex"),
        ("USDJPYm", "forex"),
        ("GBPUSDm", "forex"),
        ("GBPJPYm", "forex"),
        ("AUDUSDm", "forex"),
        ("EURJPYm", "forex"),
        ("USDCADm", "forex"),
        ("NVDAm", "general"),
        ("TSLAm", "general"),
    ],
)
def test_asset_family_for_symbol_maps_all_families(symbol: str, expected_family: str) -> None:
    assert asset_family_for_symbol(symbol) == expected_family


def test_entry_quality_model_routes_to_family_and_falls_back_to_global(tmp_path: Path) -> None:
    global_path = tmp_path / "entry_quality.joblib"
    global_report = tmp_path / "entry_quality_report.json"
    gold_path = tmp_path / "entry_quality_gold.joblib"
    gold_report = tmp_path / "entry_quality_gold_report.json"

    _dump_model_artifact(
        global_path,
        prob=0.80,
        metadata={
            "approved_for_filter": True,
            "threshold": 0.50,
            "source_ranges": {"BTCUSDTm": {"samples": 1000}},
        },
        report_path=global_report,
        report_payload={
            "approved_for_filter": True,
            "threshold": 0.50,
            "source_ranges": {"BTCUSDTm": {"samples": 1000}},
        },
    )
    # Put minimal metadata in joblib and let companion _report.json supply routing metadata.
    _dump_model_artifact(
        gold_path,
        prob=0.35,
        metadata={},
        report_path=gold_report,
        report_payload={
            "approved_for_filter": True,
            "threshold": 0.55,
            "asset_family": "gold",
            "source_ranges": {"XAUUSDm": {"samples": 1000}},
        },
    )

    eq = EntryQualityModel(enabled=True, model_path=global_path, report_path=global_report)
    row = _sample_row()
    ctx = {"trend_1h_aligned": True}

    gold_decision = eq.evaluate(row, ctx, "XAUUSDm", "LONG", "pullback_rejection")
    assert gold_decision.available is True
    assert gold_decision.approved is False
    assert gold_decision.probability == pytest.approx(0.35)
    assert gold_decision.threshold == pytest.approx(0.55)
    assert eq.resolved_model_path("XAUUSDm") == gold_path

    # Same asset family (XAG -> gold) uses the gold family model cleanly.
    silver_decision = eq.evaluate(row, ctx, "XAGUSDm", "LONG", "pullback_rejection")
    assert silver_decision.available is True
    assert silver_decision.probability == pytest.approx(0.35)

    # Family without its own artifact (crypto) falls back to the global model.
    btc_decision = eq.evaluate(row, ctx, "BTCUSDTm", "LONG", "breakout")
    assert btc_decision.available is True
    assert btc_decision.approved is True
    assert btc_decision.probability == pytest.approx(0.80)
    assert eq.resolved_model_path("BTCUSDTm") == global_path

    # Symbol-bound initialization loads family model directly.
    gold_bound = EntryQualityModel(
        enabled=True,
        model_path=global_path,
        report_path=global_report,
        symbol="XAUUSDm",
    )
    assert gold_bound.active_model_path == gold_path
    assert gold_bound.metadata["asset_family"] == "gold"


def test_entry_quality_model_works_without_global_or_with_corrupt_family(tmp_path: Path) -> None:
    global_path = tmp_path / "entry_quality.joblib"
    gold_path = tmp_path / "entry_quality_gold.joblib"
    _dump_model_artifact(
        gold_path,
        prob=0.72,
        metadata={
            "approved_for_filter": True,
            "threshold": 0.60,
            "asset_family": "gold",
            "source_ranges": {"XAUUSDm": {"samples": 500}},
        },
    )

    # Global model absent: gold still evaluates via family artifact; crypto fails open.
    eq = EntryQualityModel(enabled=True, model_path=global_path, fail_open=True)
    row = _sample_row()
    gold_decision = eq.evaluate(row, {}, "XAUUSDm", "LONG", "breakout")
    assert gold_decision.available is True
    assert gold_decision.approved is True
    assert gold_decision.probability == pytest.approx(0.72)

    btc_decision = eq.evaluate(row, {}, "BTCUSDTm", "LONG", "breakout")
    assert btc_decision.available is False
    assert btc_decision.approved is True

    # Corrupt family artifact falls back cleanly to global model when global exists.
    _dump_model_artifact(
        global_path,
        prob=0.68,
        metadata={
            "approved_for_filter": True,
            "threshold": 0.55,
            "source_ranges": {"BTCUSDTm": {"samples": 500}},
        },
    )
    crypto_path = tmp_path / "entry_quality_crypto.joblib"
    crypto_path.write_text("not a joblib artifact", encoding="utf-8")

    eq2 = EntryQualityModel(enabled=True, model_path=global_path, fail_open=True)
    btc_fallback = eq2.evaluate(row, {}, "BTCUSDTm", "LONG", "breakout")
    assert btc_fallback.available is True
    assert btc_fallback.probability == pytest.approx(0.68)
    assert eq2.resolved_model_path("BTCUSDTm") == global_path


def _write_synthetic_m1_csv(path: Path, base_price: float, bars: int = 2400, seed: int = 7) -> None:
    rng = np.random.default_rng(seed)
    timestamps = pd.date_range("2026-09-01T00:00:00Z", periods=bars, freq="min")
    t = np.arange(bars, dtype=float)
    # Alternating trend waves plus noise so candidate setups occur across all splits.
    wave = 0.0025 * np.sin(2 * np.pi * t / 45.0) + rng.normal(0.0, 0.0007, bars)
    close = base_price * np.exp(np.cumsum(wave))
    open_p = np.roll(close, 1)
    open_p[0] = close[0]
    spread = np.abs(rng.normal(0.0005, 0.0003, bars))
    high = np.maximum(open_p, close) * (1.0 + spread)
    low = np.minimum(open_p, close) * (1.0 - spread)
    volume = rng.uniform(50.0, 250.0, bars)
    df = pd.DataFrame(
        {
            "timestamp": timestamps.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "open": open_p,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, compression="gzip")


def test_train_entry_quality_model_by_family_generates_family_artifacts(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    processed_dir = tmp_path / "processed"
    models_dir = tmp_path / "models"
    _write_synthetic_m1_csv(raw_dir / "XAUUSDm_M1.csv.gz", base_price=2650.0, bars=2400, seed=11)
    _write_synthetic_m1_csv(raw_dir / "BTCUSDTm_M1.csv.gz", base_price=65000.0, bars=2400, seed=22)

    settings = json.loads(Path("config/settings.json").read_text(encoding="utf-8"))
    settings["symbols"] = ["XAUUSDm", "BTCUSDTm", "USTECm"]
    settings["strategy"]["symbol_overrides"] = {}
    config_path = tmp_path / "settings.json"
    config_path.write_text(json.dumps(settings), encoding="utf-8")

    global_out = models_dir / "entry_quality.joblib"
    global_rep = models_dir / "entry_quality_report.json"

    train_entry_quality_model.main(
        [
            "--config",
            str(config_path),
            "--input",
            str(raw_dir),
            "--extended-input",
            "",
            "--output",
            str(global_out),
            "--report",
            str(global_rep),
            "--processed",
            str(processed_dir),
            "--by-family",
        ]
    )

    assert not global_out.exists()
    assert not (models_dir / "entry_quality_indices.joblib").exists()

    gold_out = models_dir / "entry_quality_gold.joblib"
    gold_rep = models_dir / "entry_quality_gold_report.json"
    crypto_out = models_dir / "entry_quality_crypto.joblib"
    crypto_rep = models_dir / "entry_quality_crypto_report.json"
    assert gold_out.is_file()
    assert gold_rep.is_file()
    assert crypto_out.is_file()
    assert crypto_rep.is_file()

    gold_meta = json.loads(gold_rep.read_text(encoding="utf-8"))
    crypto_meta = json.loads(crypto_rep.read_text(encoding="utf-8"))
    assert gold_meta["asset_family"] == "gold"
    assert list(gold_meta["source_ranges"]) == ["XAUUSDm"]
    assert crypto_meta["asset_family"] == "crypto"
    assert list(crypto_meta["source_ranges"]) == ["BTCUSDTm"]

    loaded_gold = joblib.load(gold_out)
    assert list(loaded_gold["feature_names"]) == FEATURE_NAMES


def test_config_validates_blocked_and_allowed_utc_hours() -> None:
    cfg = load_config("config/settings.json")
    validate_config(cfg)
    assert isinstance(cfg.strategy.blocked_utc_hours_for_symbol("XAUUSDm"), list)
    assert cfg.strategy.allowed_utc_hours_for_symbol("XAUUSDm") == []

    cfg.strategy.symbol_overrides["XAUUSDm"]["blocked_utc_hours"] = [0, 1, 2, 3]
    validate_config(cfg)
    assert cfg.strategy.blocked_utc_hours_for_symbol("XAUUSDm") == [0, 1, 2, 3]

    cfg.strategy.symbol_overrides["XAUUSDm"]["allowed_utc_hours"] = [13, 14, 15]
    validate_config(cfg)
    assert cfg.strategy.allowed_utc_hours_for_symbol("XAUUSDm") == [13, 14, 15]

    for bad_value in ([24], [-1], ["0"], [True], "0,1"):
        cfg.strategy.symbol_overrides["XAUUSDm"]["blocked_utc_hours"] = bad_value
        with pytest.raises(ValueError):
            validate_config(cfg)


def test_blocked_utc_hours_gates_entries_without_force_closing_positions() -> None:
    MarketStrategyRegistry.clear()
    try:
        cfg = load_config("config/settings.json")
        cfg.strategy_mode = "hybrid_auto"
        cfg.strategy.symbol_overrides["XAUUSDm"]["blocked_utc_hours"] = [0, 1, 2, 3]
        gold_strategy = MarketStrategyRegistry.get_strategy("XAUUSDm", cfg)

        # Thursday 01:30 UTC (Lima 20:30): blocked for new entries on XAUUSDm.
        blocked_dt = pd.Timestamp("2026-10-01T01:30:00Z").to_pydatetime()
        blocked_session = gold_strategy.get_session_info(blocked_dt)
        assert blocked_session.is_tradable is False
        assert blocked_session.current_session == "BLOCKED_UTC_HOUR"
        assert blocked_session.state not in (
            MarketSessionState.CLOSED,
            MarketSessionState.ROLLOVER_PAUSE,
        )

        tracker = InstitutionalSetupTracker("XAUUSDm")
        tracker.register_setup(
            InstitutionalSetup(
                "case",
                "volume_profile_poc",
                "XAUUSDm",
                "LONG",
                STATE_TRIGGER_CONFIRMED,
                "5m",
                1,
                2650.0,
                2650.0,
                2644.0,
                2662.0,
            )
        )
        blocked_row = _sample_row("2026-10-01T01:30:00Z", close=2650.0)
        action, setup, decision = evaluate_market_entry(
            gold_strategy,
            tracker,
            pd.DataFrame([blocked_row]),
            blocked_row,
            {},
            {},
            None,
            logging.getLogger("test-blocked-utc"),
        )
        assert action == "HOLD"
        assert setup == ""
        assert decision.approved is False
        assert decision.confidence == "session_veto"

        # Thursday 14:30 UTC: outside blocked hours, confirmed setup executes normally.
        open_row = _sample_row("2026-10-01T14:30:00Z", close=2650.0)
        action_open, setup_open, decision_open = evaluate_market_entry(
            gold_strategy,
            tracker,
            pd.DataFrame([open_row]),
            open_row,
            {},
            {},
            None,
            logging.getLogger("test-open-utc"),
        )
        assert action_open == "LONG"
        assert setup_open == "inst_volume_profile_poc_long"
        assert decision_open.approved is True

        # Indices: blocked UTC hour prevents entries, but evaluate_exit does NOT close an open trade.
        cfg.strategy.symbol_overrides["USTECm"]["blocked_utc_hours"] = [13]
        idx_strategy = IndicesMarketStrategy("USTECm", cfg)
        idx_blocked_row = _sample_row("2026-10-01T13:15:00Z", close=20000.0)
        idx_tracker = InstitutionalSetupTracker("USTECm")
        idx_action, _, idx_dec = evaluate_market_entry(
            idx_strategy,
            idx_tracker,
            pd.DataFrame([idx_blocked_row]),
            idx_blocked_row,
            {},
            {},
            None,
            logging.getLogger("test-idx-blocked"),
        )
        assert idx_action == "HOLD"
        assert idx_dec.confidence == "session_veto"
        should_close, close_reason, _ = idx_strategy.evaluate_exit(
            None, 20000.0, idx_blocked_row, {}
        )
        assert should_close is False
        assert close_reason == ""

        # Crypto: analyze_market honors blocked_utc_hours cleanly.
        cfg.strategy.symbol_overrides["BTCUSDTm"]["blocked_utc_hours"] = [4]
        crypto_strategy = CryptoMarketStrategy("BTCUSDTm", cfg)
        crypto_res = crypto_strategy.analyze_market(
            _sample_row("2026-10-01T04:10:00Z", close=65000.0),
            pd.DataFrame([_sample_row("2026-10-01T04:09:00Z", close=65000.0)] * 25),
            {},
        )
        assert crypto_res.action == "HOLD"
        assert crypto_res.setup_name == "session_veto"

        # allowed_utc_hours direct session manager check.
        outside_allowed = MarketSessionManager.evaluate_session(
            "XAUUSDm",
            MarketCategory.GOLD,
            pd.Timestamp("2026-10-01T12:00:00Z").to_pydatetime(),
            allowed_utc_hours=[13, 14],
        )
        assert outside_allowed.is_tradable is False
        assert outside_allowed.current_session == "OUTSIDE_ALLOWED_UTC_HOURS"
    finally:
        MarketStrategyRegistry.clear()
