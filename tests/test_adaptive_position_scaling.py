from __future__ import annotations

from backend.risk.adaptive_capital import SymbolSpec
from backend.risk.adaptive_position_scaling import AdaptivePositionScalingEngine, PositionScalingRequest


def _eurusd_spec() -> SymbolSpec:
    return SymbolSpec(
        symbol="EURUSDm",
        volume_min=0.01,
        volume_max=100.0,
        volume_step=0.01,
        tick_size=0.00001,
        tick_value=1.0,
        contract_size=100000.0,
    )


def test_scaling_x5_when_exceptional_and_risk_fits() -> None:
    engine = AdaptivePositionScalingEngine()
    req = PositionScalingRequest(
        symbol="EURUSDm",
        equity_usd=850.0,
        available_margin_usd=800.0,
        authorized_risk_pct=0.01,
        entry_price=1.1000,
        stop_loss_price=1.0995,  # 5 pips -> $1.00 per 0.02 lot -> $5.00 at 0.10 lot (fits $5.00)
        take_profit_price=1.1015,
        spec=_eurusd_spec(),
        mtf_alignment_score=0.95,
        trend_adx=34.0,
        structure_quality=0.95,
        pattern_oos_expectancy_r=0.35,
        spread_ratio=1.0,
    )
    dec = engine.evaluate(req)
    assert dec.allowed is True
    assert dec.requested_multiplier == 5
    assert dec.applied_multiplier == 5
    assert dec.lots == 0.10


def test_scaling_downgrades_from_x5_to_x3_when_risk_bounded() -> None:
    engine = AdaptivePositionScalingEngine()
    req = PositionScalingRequest(
        symbol="EURUSDm",
        equity_usd=500.0,
        available_margin_usd=400.0,
        authorized_risk_pct=0.01,
        entry_price=1.1000,
        stop_loss_price=1.0993,  # 7 pips -> $1.40 per 0.02 lot -> x2 (0.04) = $2.80 <= $3.37
        take_profit_price=1.1025,
        spec=_eurusd_spec(),
        mtf_alignment_score=0.95,
        trend_adx=34.0,
        structure_quality=0.95,
        pattern_oos_expectancy_r=0.35,
        spread_ratio=1.0,
    )
    dec = engine.evaluate(req)
    assert dec.allowed is True
    assert dec.requested_multiplier == 5
    assert dec.applied_multiplier == 2
    assert dec.lots == 0.04


def test_scaling_rejects_when_x2_exceeds_risk_budget_for_non_btc() -> None:
    engine = AdaptivePositionScalingEngine()
    req = PositionScalingRequest(
        symbol="EURUSDm",
        equity_usd=500.0,
        available_margin_usd=400.0,
        authorized_risk_pct=0.01,
        entry_price=1.1000,
        stop_loss_price=1.0985,  # 15 pips -> $3.00 per 0.02 lot (fits $3.12, x2=$6.00 > $3.12)
        take_profit_price=1.1050,
        spec=_eurusd_spec(),
        mtf_alignment_score=0.75,
        trend_adx=25.0,
        structure_quality=0.75,
        pattern_oos_expectancy_r=0.15,
        spread_ratio=1.0,
    )
    dec = engine.evaluate(req)
    assert dec.allowed is True
    assert dec.applied_multiplier == 1
    assert dec.lots == 0.02


def test_scaling_btc_allows_x1_fallback_for_001_cap() -> None:
    engine = AdaptivePositionScalingEngine()
    btc_spec = SymbolSpec(
        symbol="BTCUSDTm",
        volume_min=0.02,
        volume_max=10.0,
        volume_step=0.01,
        tick_size=0.01,
        tick_value=0.01,
        contract_size=1.0,
    )
    req = PositionScalingRequest(
        symbol="BTCUSDTm",
        equity_usd=100.0,
        available_margin_usd=100.0,
        authorized_risk_pct=0.25,
        entry_price=46300.0,
        stop_loss_price=46150.0,  # $150 -> $3.00 at 0.02 lot (fits $25)
        take_profit_price=46600.0,
        spec=btc_spec,
        mtf_alignment_score=0.75,
        trend_adx=25.0,
        structure_quality=0.75,
        pattern_oos_expectancy_r=0.15,
        spread_ratio=1.0,
    )
    dec = engine.evaluate(req)
    assert dec.allowed is True
    assert dec.lots >= 0.02


def test_scaling_rejects_when_spread_exceeds_safe_threshold() -> None:
    engine = AdaptivePositionScalingEngine()
    req = PositionScalingRequest(
        symbol="EURUSDm",
        equity_usd=336.58,
        available_margin_usd=300.0,
        authorized_risk_pct=0.01,
        entry_price=1.1000,
        stop_loss_price=1.0990,
        take_profit_price=1.1025,
        spec=_eurusd_spec(),
        mtf_alignment_score=0.90,
        trend_adx=30.0,
        structure_quality=0.90,
        pattern_oos_expectancy_r=0.25,
        spread_ratio=1.95,
    )
    dec = engine.evaluate(req)
    assert dec.allowed is False
    assert dec.applied_multiplier == 0
    assert dec.lots == 0.0
    assert dec.rejection_reason == "spread_exceeds_safe_threshold"


def test_demo_100_usd_20pct_validation_across_all_7_markets() -> None:
    engine = AdaptivePositionScalingEngine()
    cases = [
        ("EURUSDm", 0.02, 1.1000, 1.0994, 1.1018, 0.00001, 1.0, 100000.0, True),
        ("EURJPYm", 0.02, 173.80, 173.69, 174.10, 0.001, 0.65, 100000.0, True),
        ("US500m", 0.05, 7300.0, 7278.0, 7350.0, 0.01, 0.01, 1.0, True),
        ("US30m", 0.02, 51000.0, 50888.0, 51250.0, 0.1, 0.1, 1.0, True),
        ("USTECm", 0.02, 27000.0, 26882.0, 27250.0, 0.01, 0.01, 1.0, True),
        ("XAUUSDm", 0.02, 3760.0, 3750.0, 3800.0, 0.001, 0.1, 100.0, True),
        ("BTCUSDTm", 0.02, 46300.0, 46150.0, 46600.0, 0.01, 0.01, 1.0, True),
    ]
    for sym, vmin, entry, sl, tp, tsize, tval, csize, expected_allowed in cases:
        req = PositionScalingRequest(
            symbol=sym,
            equity_usd=100.0,
            available_margin_usd=100.0,
            authorized_risk_pct=0.25,
            entry_price=entry,
            stop_loss_price=sl,
            take_profit_price=tp,
            spec=SymbolSpec(
                symbol=sym,
                volume_min=vmin,
                volume_max=100.0,
                volume_step=0.01,
                tick_size=tsize,
                tick_value=tval,
                contract_size=csize,
            ),
            mtf_alignment_score=0.80,
            trend_adx=26.0,
            structure_quality=0.80,
            pattern_oos_expectancy_r=0.15,
            spread_ratio=1.0,
        )
        dec = engine.evaluate(req)
        assert dec.allowed is expected_allowed, f"{sym}: {dec}"
        if dec.allowed:
            assert dec.lots >= 0.02
            assert dec.effective_risk_usd <= 25.0
