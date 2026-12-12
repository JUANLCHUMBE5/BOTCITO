from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pandas as pd
import pytest

from backend.config import load_config
from backend.intelligence.ml_filter import (
    FEATURE_NAMES,
    EntryQualityModel,
    canonical_setup_name,
)
from backend.markets.base.market_types import MarketCategory, MarketSessionInfo, MarketSessionState
from backend.markets.forex.risk_profile import ForexRiskProfile
from backend.markets.forex.strategy import ForexMarketStrategy


def _open_session(symbol: str) -> MarketSessionInfo:
    return MarketSessionInfo(
        category=MarketCategory.FOREX,
        symbol=symbol,
        state=MarketSessionState.OPEN_ACTIVE,
        is_tradable=True,
        current_session="LONDON_NY_OVERLAP",
        reason="Test open session",
    )


@pytest.mark.parametrize(
    ("raw_setup", "expected"),
    [
        ("forex_htf_trend_pullback_long", "pullback_rejection"),
        ("smc_fvg_fib_short", "pullback_rejection"),
        ("inst_volume_profile_poc_long", "pullback_rejection"),
        ("inst_equilibrium_50_short", "pullback_rejection"),
        ("oil_trend_long", "trend_continuation"),
        ("btc_trend_short", "trend_continuation"),
        ("orb_breakout_long", "breakout"),
        ("inst_volume_imbalance_short", "breakout"),
        ("forex_liquidity_sweep_long", "swing_reversal"),
        ("inst_hammer_m5_fvg_long", "swing_reversal"),
    ],
)
def test_canonical_setup_name_maps_active_setups(raw_setup: str, expected: str):
    assert canonical_setup_name(raw_setup) == expected


def test_forex_risk_profile_keeps_tight_15_pip_floor_when_atr_is_calm():
    sl = ForexRiskProfile.calculate_stop_loss("USDJPYm", 150.000, "LONG", atr=0.050)
    assert sl == pytest.approx(149.850, abs=1e-3)


def test_forex_strategy_rejects_low_adx_and_fires_clean_pullback_and_sweep():
    cfg = load_config("config/settings.json")
    strat = ForexMarketStrategy("USDJPYm", cfg)
    ts = pd.date_range("2026-10-01T13:00:00Z", periods=30, freq="min")
    base = pd.DataFrame({
        "timestamp": ts,
        "open": [150.00] * 30,
        "high": [150.03] * 30,
        "low": [149.98] * 30,
        "close": [150.01] * 30,
        "ema_20": [150.00] * 30,
        "ema_50": [149.90] * 30,
        "ema_200": [149.80] * 30,
        "atr_14": [0.04] * 30,
        "rsi_14": [54.0] * 30,
        "adx": [12.0] * 30,
        "momentum_1": [0.0001] * 30,
        "momentum_3": [0.0002] * 30,
        "momentum_5": [0.0003] * 30,
    })
    ctx = {"trend_1h_aligned": True, "trend_15m_aligned": True}

    with patch.object(strat, "get_session_info", return_value=_open_session("USDJPYm")):
        # Low ADX chop must stay HOLD
        res_chop = strat.analyze_market(base.iloc[-1], base, ctx)
        assert res_chop.action == "HOLD"

        # Clean pullback touching EMA20 + strong bullish candle + ADX >= 15
        pb = base.copy()
        pb["adx"] = 22.0
        pb.loc[pb.index[-1], "open"] = 150.00
        pb.loc[pb.index[-1], "low"] = 149.99
        pb.loc[pb.index[-1], "close"] = 150.03
        pb.loc[pb.index[-1], "high"] = 150.035
        res_pb = strat.analyze_market(pb.iloc[-1], pb, ctx)
        assert res_pb.action == "LONG"
        assert res_pb.setup_name == "forex_htf_trend_pullback_long"

        # Liquidity sweep of prior 20-bar low with pinbar rejection
        sw = base.copy()
        sw["adx"] = 22.0
        sw.loc[sw.index[-1], "open"] = 150.00
        sw.loc[sw.index[-1], "low"] = 149.92
        sw.loc[sw.index[-1], "close"] = 150.01
        sw.loc[sw.index[-1], "high"] = 150.015
        sw.loc[sw.index[-1], "is_bullish_pinbar"] = True
        res_sw = strat.analyze_market(sw.iloc[-1], sw, ctx)
        assert res_sw.action == "LONG"
        assert res_sw.setup_name == "forex_liquidity_sweep_long"


def test_retrained_entry_quality_model_loads_and_matches_schema():
    model_path = Path("data/models/entry_quality.joblib")
    if not model_path.is_file():
        pytest.skip("Model artifact not present")
    model = EntryQualityModel(enabled=True, model_path=model_path)
    assert model.model is not None
    assert "EURUSDm" in (model.metadata.get("source_ranges") or {})
    assert "EURJPYm" in (model.metadata.get("source_ranges") or {})
    assert len(FEATURE_NAMES) == 75
    row = pd.Series({"close": 150.0, "open": 149.99, "high": 150.02, "low": 149.98, "atr_pct": 0.001, "rsi_14": 55.0})
    decision = model.evaluate(row, {"trend_1h_aligned": True}, "EURJPYm", "LONG", "forex_htf_trend_pullback_long")
    # La aprobación del artefacto es data-driven: si el gate de validación lo
    # deja en modo auditoría, evaluate() debe abstenerse de forma segura.
    if not bool(model.metadata.get("approved_for_filter", False)):
        assert decision.available is False
        assert decision.approved is True  # fail-open: no bloquea entradas
        return
    assert decision.available is True
    assert decision.probability is not None and 0.0 <= decision.probability <= 1.0
    assert decision.approved == (decision.probability >= decision.threshold)
