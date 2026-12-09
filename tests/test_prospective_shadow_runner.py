from __future__ import annotations

import pytest

from backend.risk.adaptive_capital import CapitalState, SymbolSpec
from backend.services.prospective_shadow_runner import ProspectiveShadowConfig, ProspectiveShadowRunner
from backend.signals.adaptive_router import EngineId, EngineSignal, MarketSnapshot, PortfolioState


def test_prospective_shadow_runner_enforces_freeze_and_zero_orders() -> None:
    runner = ProspectiveShadowRunner(ProspectiveShadowConfig(freeze_timestamp_utc="2026-12-04T18:55:00Z"))
    spec = SymbolSpec("USTECm", contract_size=1.0, tick_value=0.01, tick_size=0.01, volume_min=0.05, volume_max=10.0, volume_step=0.01)
    snap_post = MarketSnapshot(
        symbol="USTECm",
        hour_lima=9,
        h1_adx=28.0,
        h1_ema20=27100.0,
        h1_ema50=27000.0,
        h1_close=27120.0,
        h1_atr=80.0,
        atr7=20.0,
        atr50=20.0,
        spread_pct=0.00004,
        spread_median_pct=0.00004,
        bar_timestamp_utc="2026-12-04T19:00:00Z",
    )
    sigs = [
        EngineSignal(EngineId.TREND_FOLLOWING, "LONG", sl_distance=30.0, score=85.0, as_of_utc="2026-12-04T19:00:00Z"),
        EngineSignal(EngineId.INTRADAY_ZBR, "LONG", sl_distance=30.0, score=75.0, as_of_utc="2026-12-04T19:00:00Z"),
    ]
    out = runner.evaluate_bar(
        snap_post,
        sigs,
        PortfolioState(equity_usd=500.0),
        entry_price=27120.0,
        spec=spec,
        capital_state=CapitalState(equity=500.0),
        rag_would_veto=True,
        ml_prob=0.41,
    )
    assert len(out) == 6
    assert all(v["shadow_only"] is True and v["order_sent"] is False for v in out.values())
    assert out["V21_Calibrated_NoRAG"]["approved"] is True
    assert out["V21_Calibrated_NoRAG"]["rag_observed_only"] is True

    # Small account $50 abstains on USTECm volume_min=0.05 without raising 0.04 cap
    runner_50 = ProspectiveShadowRunner(ProspectiveShadowConfig(freeze_timestamp_utc="2026-12-04T18:55:00Z"))
    out_50 = runner_50.evaluate_bar(
        snap_post,
        sigs,
        PortfolioState(equity_usd=50.0, max_risk_pct_per_trade=0.02),
        entry_price=27120.0,
        spec=spec,
        capital_state=CapitalState(equity=50.0),
    )
    assert out_50["V21_Calibrated_NoRAG"]["approved"] is False

    # Pre-freeze data must be rejected
    snap_pre = MarketSnapshot(
        symbol="USTECm", hour_lima=9, h1_adx=28.0, h1_ema20=27100.0, h1_ema50=27000.0,
        h1_close=27120.0, h1_atr=80.0, atr7=20.0, atr50=20.0, spread_pct=0.00004,
        bar_timestamp_utc="2026-11-30T23:59:00Z",
    )
    with pytest.raises(ValueError, match="congelación"):
        runner.evaluate_bar(snap_pre, sigs, PortfolioState(), entry_price=27120.0, spec=spec, capital_state=CapitalState(equity=500.0))
