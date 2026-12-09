"""Unit tests for BOTXRP V3.0 common contracts and feature flags."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import pytest

from backend.risk.adaptive_capital import AdaptiveCapitalManager, CapitalState, SymbolSpec
from backend.risk.portfolio_profit import GlobalProfitTrailingEngine, PortfolioProfitSupervisor
from backend.signals.adaptive_router import AdaptiveStrategyRouter, EngineId, MarketRegime
from backend.v3 import (
    ComponentMode,
    ExecutionDecision,
    FeatureFlagError,
    LearningEvent,
    MarketContext,
    MarketSnapshot,
    PortfolioState,
    PositionState,
    ProfitProtectionDecision,
    RiskDecision,
    ShadowResult,
    StrategyDecision,
    TradingSignal,
    V3FeatureFlags,
)


def test_contracts_are_frozen_and_instantiate_cleanly():
    snap = MarketSnapshot(
        symbol="XAUUSDm",
        hour_lima=8,
        h1_adx=28.0,
        h1_ema20=2655.0,
        h1_ema50=2640.0,
        h1_close=2660.0,
        h1_atr=12.0,
        atr7=11.0,
        atr50=10.0,
        spread_pct=0.0004,
        spread_median_pct=0.0004,
    )
    ctx = MarketContext(symbol="XAUUSDm", regime=MarketRegime.TREND_STRONG, hour_lima=8)
    sig = TradingSignal(
        signal_id="sig-1",
        symbol="XAUUSDm",
        engine=EngineId.INTRADAY_ZBR,
        direction="LONG",
        sl_distance=10.0,
        score=82.0,
    )
    exec_dec = ExecutionDecision(
        executed=False,
        symbol="XAUUSDm",
        side="BUY",
        volume=0.01,
        mode="SHADOW",
        dry_run=True,
    )
    learn_evt = LearningEvent(
        event_id="evt-1",
        event_type="SIGNAL_EVALUATED",
        symbol="XAUUSDm",
        engine="intraday_zbr",
        source_component="rag_experience",
        features={"adx": 28.0},
    )
    shadow_res = ShadowResult(
        component="adaptive_router",
        symbol="XAUUSDm",
        signal_id="sig-1",
        would_execute=True,
        decision_summary="approved in shadow",
        config_hash="abc123",
    )

    assert snap.symbol == "XAUUSDm"
    assert ctx.regime == MarketRegime.TREND_STRONG
    assert sig.score == 82.0
    assert exec_dec.dry_run is True
    assert learn_evt.to_dict()["event_id"] == "evt-1"
    assert shadow_res.to_dict()["would_execute"] is True

    with pytest.raises(FrozenInstanceError):
        snap.symbol = "EURUSDm"  # type: ignore[misc]


def test_contracts_interoperate_with_router_acm_and_p7():
    snap = MarketSnapshot(
        symbol="XAUUSDm",
        hour_lima=8,
        h1_adx=30.0,
        h1_ema20=2655.0,
        h1_ema50=2640.0,
        h1_close=2662.0,
        h1_atr=12.0,
        atr7=11.0,
        atr50=10.0,
        spread_pct=0.0003,
        spread_median_pct=0.0003,
        bar_timestamp_utc="2026-12-04T13:00:00+00:00",
    )
    sig = TradingSignal(
        signal_id="sig-zbr-1",
        symbol="XAUUSDm",
        engine=EngineId.INTRADAY_ZBR,
        direction="LONG",
        sl_distance=10.0,
        score=85.0,
        zone_id="z1",
        as_of_utc="2026-12-04T13:00:00+00:00",
    )
    pos = PositionState(
        position_id="pos-1",
        symbol="EURJPYm",
        side="LONG",
        quantity=0.01,
        entry_price=160.0,
        current_price=160.8,
        stop_loss_price=160.1,
        unrealized_pnl_usd=52.0,
        breakeven_armed=True,
        favorable_peak_pnl_usd=55.0,
    )
    portfolio = PortfolioState(
        equity_usd=500.0,
        max_risk_pct_per_trade=0.03,
        open_positions=(pos,),
        realized_session_pnl_usd=10.0,
        unrealized_floating_pnl_usd=52.0,
    )

    # 1. AdaptiveStrategyRouter compatibility
    router = AdaptiveStrategyRouter()
    router_decision = router.route(
        snap.to_router_snapshot(),
        [sig.to_engine_signal()],
        portfolio.to_router_portfolio_state(),
        entry_price=2662.0,
    )
    strategy_decision = StrategyDecision.from_router_decision(router_decision, shadow_only=True)
    assert strategy_decision.approved is True
    assert strategy_decision.selected_engine == EngineId.INTRADAY_ZBR
    assert strategy_decision.shadow_only is True

    # 2. AdaptiveCapitalManager compatibility
    acm = AdaptiveCapitalManager()
    spec = SymbolSpec(
        symbol="EURUSDm",
        contract_size=100_000.0,
        tick_value=1.0,
        tick_size=0.00001,
        volume_min=0.01,
        volume_max=100.0,
        volume_step=0.01,
        margin_per_lot_usd=200.0,
    )
    cap_state = CapitalState(equity=250.0)
    sizing = acm.compute_position_size(
        state=cap_state,
        spec=spec,
        entry_price=1.1000,
        stop_loss_price=1.0980,
        setup_score=85.0,
        strategy="intraday_zbr",
    )
    risk_decision = RiskDecision.from_sizing_decision(sizing, symbol="EURUSDm", shadow_only=True)
    assert risk_decision.allowed is True
    assert risk_decision.lots >= 0.01
    assert risk_decision.shadow_only is True

    # 3. PortfolioProfitSupervisor (P7) compatibility
    supervisor = PortfolioProfitSupervisor(
        engine=GlobalProfitTrailingEngine(session_id="v3-test")
    )
    evaluation = supervisor.evaluate(
        positions=[pos.to_portfolio_snapshot()],
        realized_session_pnl_usd=portfolio.realized_session_pnl_usd,
    )
    p7_decision = ProfitProtectionDecision.from_portfolio_evaluation(
        evaluation, mode="LOG_ONLY", apply_modifications=False
    )
    assert p7_decision.session_id == "v3-test"
    assert p7_decision.net_session_profit_usd == pytest.approx(62.0)
    assert p7_decision.apply_modifications is False


def test_v3_initial_proposed_feature_flags_and_runtime_guards():
    flags = V3FeatureFlags()

    assert flags.version == "3.0.0"
    assert flags.trading_mode == "demo"
    assert flags.auto_promotion_enabled is False
    assert len(flags.config_hash) == 64

    expected_modes = {
        "champion_zbr": ComponentMode.ACTIVE,
        "market_intelligence": ComponentMode.ACTIVE,
        "monitoring_dashboard": ComponentMode.ACTIVE,
        "adaptive_router": ComponentMode.SHADOW,
        "trend_following": ComponentMode.SHADOW,
        "momentum_breakout": ComponentMode.SHADOW,
        "trend_reversal": ComponentMode.SHADOW,
        "scalping": ComponentMode.SHADOW,
        "smc_ict": ComponentMode.SHADOW,
        "adaptive_capital_manager": ComponentMode.SHADOW,
        "portfolio_profit_p7": ComponentMode.LOG_ONLY,
        "rag_experience": ComponentMode.PASSIVE,
        "knowledge_base": ComponentMode.PASSIVE,
        "ml_filter": ComponentMode.PASSIVE,
        "continuous_learning": ComponentMode.OFFLINE,
        "capital_scaling": ComponentMode.SIMULATION,
        "real_trading": ComponentMode.DISABLED,
    }
    for comp, mode in expected_modes.items():
        assert flags.get_mode(comp) == mode

    # Active trading champion
    assert flags.is_active("champion_zbr") is True
    assert flags.can_execute_orders("champion_zbr") is True
    assert flags.can_modify_positions("champion_zbr") is True

    # Active non-trading intelligence & dashboard
    assert flags.is_active("market_intelligence") is True
    assert flags.can_execute_orders("market_intelligence") is False
    assert flags.can_modify_positions("market_intelligence") is False
    assert flags.is_active("monitoring_dashboard") is True
    assert flags.can_execute_orders("monitoring_dashboard") is False

    # Shadow / Log-Only / Passive / Offline / Simulation / Disabled cannot execute or modify
    for comp in (
        "adaptive_router",
        "trend_following",
        "momentum_breakout",
        "trend_reversal",
        "scalping",
        "smc_ict",
        "adaptive_capital_manager",
        "portfolio_profit_p7",
        "rag_experience",
        "knowledge_base",
        "ml_filter",
        "continuous_learning",
        "capital_scaling",
        "real_trading",
    ):
        assert flags.is_active(comp) is False
        assert flags.can_execute_orders(comp) is False
        assert flags.can_modify_positions(comp) is False


def test_feature_flags_security_invariants_and_audit_trail():
    flags = V3FeatureFlags()
    initial_hash = flags.config_hash

    # Auto-promotion is permanently fixed to False
    with pytest.raises(FeatureFlagError):
        V3FeatureFlags(auto_promotion_enabled=True)

    # Real trading cannot be enabled in demo or without explicit authorization
    with pytest.raises(FeatureFlagError):
        flags.set_mode("real_trading", ComponentMode.ACTIVE, actor="test", reason="unauthorized")
    assert flags.get_mode("real_trading") == ComponentMode.DISABLED

    with pytest.raises(FeatureFlagError):
        V3FeatureFlags(trading_mode="real", real_trading_authorized=False)

    # Valid transition updates config_hash and writes audit_log
    event = flags.set_mode(
        "portfolio_profit_p7",
        ComponentMode.ACTIVE,
        actor="human_operator",
        reason="48h log-only validation passed",
    )
    assert event.old_mode == ComponentMode.LOG_ONLY
    assert event.new_mode == ComponentMode.ACTIVE
    assert event.config_hash_before == initial_hash
    assert event.config_hash_after == flags.config_hash
    assert event.config_hash_after != initial_hash
    assert len(flags.audit_log) == 1
    assert flags.can_modify_positions("portfolio_profit_p7") is True
    assert flags.can_execute_orders("portfolio_profit_p7") is False


def test_feature_flags_fail_safe_on_invalid_config():
    bad_payload = {
        "version": "3.0.0",
        "trading_mode": "real",
        "auto_promotion_enabled": True,
        "components": {"unknown_comp": "ACTIVE"},
    }
    flags = V3FeatureFlags.from_dict(bad_payload, fail_safe=True)
    assert flags.fallback_used is True
    assert len(flags.validation_errors) == 1
    assert flags.trading_mode == "demo"
    assert flags.auto_promotion_enabled is False
    assert flags.get_mode("real_trading") == ComponentMode.DISABLED
    assert flags.get_mode("champion_zbr") == ComponentMode.ACTIVE

    with pytest.raises(FeatureFlagError):
        V3FeatureFlags.from_dict(bad_payload, fail_safe=False)
