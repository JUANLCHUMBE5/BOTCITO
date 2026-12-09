"""Integration tests for ComparativeShadowRunner (A: Baseline vs B: Candidate) + ProspectiveTraceStore."""

from __future__ import annotations

from pathlib import Path
import pytest

from backend.services.comparative_shadow_v31 import (
    CandidateShadowConfig,
    ComparativeShadowRunner,
    ShadowMarketEvent,
)
from backend.v3.prospective_trace import ProspectiveTraceStore


def test_candidate_config_json_safety_invariants() -> None:
    cfg = CandidateShadowConfig.from_json()
    assert cfg.shadow_only is True
    assert cfg.execute_orders is False
    assert cfg.real_trading_enabled is False
    assert cfg.v31c_enabled is False
    assert cfg.v31d_enabled is False
    assert cfg.btc_shadow_only is True
    assert cfg.rag_authority_enabled is False
    assert cfg.ml_authority_enabled is False
    assert cfg.trailing_m15_symbols == ("USTECm", "EURUSDm")
    assert "US500m" in cfg.trailing_m15_excluded


def test_runner_rejects_unsafe_execution_flags(tmp_path: Path) -> None:
    store = ProspectiveTraceStore(db_path=str(tmp_path / "trace.db"))
    with pytest.raises(ValueError):
        ComparativeShadowRunner(
            config=CandidateShadowConfig(shadow_only=False, trace_db_path=str(tmp_path / "trace.db")),
            trace_store=store,
        )
    with pytest.raises(ValueError):
        ComparativeShadowRunner(
            config=CandidateShadowConfig(execute_orders=True, trace_db_path=str(tmp_path / "trace.db")),
            trace_store=store,
        )


def test_comparative_shadow_wires_prospective_trace_and_trailing_rules(tmp_path: Path) -> None:
    store = ProspectiveTraceStore(db_path=str(tmp_path / "shadow_trace.db"))
    cfg = CandidateShadowConfig(trace_db_path=str(tmp_path / "shadow_trace.db"))
    runner = ComparativeShadowRunner(config=cfg, trace_store=store)

    assert runner.uses_structural_trailing_m15("USTECm") is True
    assert runner.uses_structural_trailing_m15("EURUSDm") is True
    assert runner.uses_structural_trailing_m15("US500m") is False
    assert runner.uses_structural_trailing_m15("XAUUSDm") is False

    ev_ustec = ShadowMarketEvent(
        symbol="USTECm",
        engine="Trend_Following",
        direction="LONG",
        bar_timestamp_utc="2026-12-06T01:00:00Z",
        decision_timestamp_utc="2026-12-06T01:00:05Z",
        entry_price=21500.0,
        stop_loss_price=21450.0,
        base_tp_price=21575.0,
        base_volume_lots=0.10,
        equity_usd=500.0,
    )
    res_ustec = runner.evaluate_event(ev_ustec)
    assert res_ustec["baseline_a"]["trailing_m15"] is False
    assert res_ustec["candidate_b"]["trailing_m15"] is True
    assert 2.0 <= res_ustec["candidate_b"]["rr_ratio"] <= 4.0

    rec_a = store.get_by_decision_id(res_ustec["baseline_a"]["decision_id"])
    rec_b = store.get_by_decision_id(res_ustec["candidate_b"]["decision_id"])
    assert rec_a is not None and rec_a.account_id == "shadow_baseline_a"
    assert rec_b is not None and rec_b.account_id == "shadow_candidate_b"

    ev_us500 = ShadowMarketEvent(
        symbol="US500m",
        engine="Zone_BOS_Retest",
        direction="SHORT",
        bar_timestamp_utc="2026-12-06T01:05:00Z",
        decision_timestamp_utc="2026-12-06T01:05:05Z",
        entry_price=6050.0,
        stop_loss_price=6070.0,
        base_tp_price=6020.0,
        base_volume_lots=0.10,
        equity_usd=500.0,
    )
    res_us500 = runner.evaluate_event(ev_us500)
    assert res_us500["candidate_b"]["trailing_m15"] is False


def test_virtual_position_close_updates_trace_and_metrics(tmp_path: Path) -> None:
    store = ProspectiveTraceStore(db_path=str(tmp_path / "shadow_close.db"))
    cfg = CandidateShadowConfig(trace_db_path=str(tmp_path / "shadow_close.db"))
    runner = ComparativeShadowRunner(config=cfg, trace_store=store, initial_equity_usd=1000.0)

    ev = ShadowMarketEvent(
        symbol="USTECm",
        engine="Trend_Following",
        direction="LONG",
        bar_timestamp_utc="2026-12-06T01:00:00Z",
        decision_timestamp_utc="2026-12-06T01:00:05Z",
        entry_price=21500.0,
        stop_loss_price=21450.0,
        base_tp_price=21575.0,
        base_volume_lots=0.10,
        equity_usd=1000.0,
    )
    res = runner.evaluate_event(ev)
    assert len(runner.open_positions) == 2

    closed = runner.check_virtual_positions(
        symbol="USTECm",
        bar_high=21750.0,
        bar_low=21510.0,
        close_timestamp_utc="2026-12-06T01:15:00Z",
    )
    assert len(closed) == 2
    assert len(runner.open_positions) == 0
    assert runner.metrics["baseline_a"].closed_trades == 1
    assert runner.metrics["candidate_b"].closed_trades == 1

    rec_b = store.get_by_decision_id(res["candidate_b"]["decision_id"])
    assert rec_b is not None and rec_b.status.value == "OUTCOME_FINALIZED"


def test_market_freshness_and_btc_metric_isolation(tmp_path: Path) -> None:
    assert ComparativeShadowRunner.is_market_open_and_fresh(1000.0, 900.0, 1050.0) is True
    assert ComparativeShadowRunner.is_market_open_and_fresh(800.0, 900.0, 1050.0) is False  # stale tick
    assert ComparativeShadowRunner.is_market_open_and_fresh(1000.0, 100.0, 2500.0) is False  # stale bar

    store = ProspectiveTraceStore(db_path=str(tmp_path / "shadow_btc.db"))
    cfg = CandidateShadowConfig(trace_db_path=str(tmp_path / "shadow_btc.db"))
    runner = ComparativeShadowRunner(config=cfg, trace_store=store, initial_equity_usd=500.0)

    ev_btc = ShadowMarketEvent(
        symbol="BTCUSDTm",
        engine="Trend_Following",
        direction="LONG",
        bar_timestamp_utc="2026-12-06T01:00:00Z",
        decision_timestamp_utc="2026-12-06T01:00:05Z",
        entry_price=95000.0,
        stop_loss_price=94500.0,
        base_tp_price=95750.0,
        base_volume_lots=0.01,
        equity_usd=500.0,
    )
    runner.evaluate_event(ev_btc)
    assert runner.metrics["baseline_a"].decisions_seen == 0
    assert runner.btc_metrics["baseline_a"].decisions_seen == 1


def test_btc_shadow_enabled_only_when_explicitly_authorized() -> None:
    from backend.signals.adaptive_router import (
        AdaptiveStrategyRouter,
        EngineId,
        EngineSignal,
        MarketSnapshot,
        PortfolioState,
    )

    snap = MarketSnapshot(
        symbol="BTCUSDTm",
        hour_lima=14,
        h1_adx=25.0,
        h1_ema20=95000.0,
        h1_ema50=94500.0,
        h1_close=95100.0,
        h1_atr=300.0,
        atr7=100.0,
        atr50=120.0,
        spread_pct=0.0005,
        spread_median_pct=0.0005,
    )
    cands = [EngineSignal(engine=EngineId.TREND_FOLLOWING, direction="LONG", sl_distance=150.0, score=60.0)]

    router_default = AdaptiveStrategyRouter(strict_sessions=True)
    dec_default = router_default.route(snap, cands, PortfolioState(equity_usd=500.0), 95100.0)
    assert dec_default.approved is False
    assert dec_default.rejection_reason == "experimental_market_disabled:BTCUSDTm"

    router_shadow = AdaptiveStrategyRouter(strict_sessions=True, btc_shadow_enabled=True)
    dec_shadow = router_shadow.route(snap, cands, PortfolioState(equity_usd=500.0), 95100.0)
    assert dec_shadow.rejection_reason != "experimental_market_disabled:BTCUSDTm"
    assert EngineId.TREND_FOLLOWING in dec_shadow.eligible_engines


def test_news_intelligence_preventive_arm_b_and_counterfactual(tmp_path: Path) -> None:
    store = ProspectiveTraceStore(db_path=str(tmp_path / "shadow_news.db"))
    cfg = CandidateShadowConfig(trace_db_path=str(tmp_path / "shadow_news.db"), news_intelligence_enabled=True)
    runner = ComparativeShadowRunner(config=cfg, trace_store=store)

    res_low = runner.evaluate_news_preventive("USTECm", impact="LOW", verified=True)
    assert res_low["blocked"] is False

    res_med = runner.evaluate_news_preventive("EURUSDm", impact="MEDIUM", verified=True)
    assert res_med["blocked"] is False and res_med["warning"] is True

    res_unv = runner.evaluate_news_preventive("BTCUSDTm", impact="HIGH", verified=False)
    assert res_unv["blocked"] is False

    res_high = runner.evaluate_news_preventive("USTECm", impact="HIGH", verified=True)
    assert res_high["blocked"] is True
    assert runner.news_observability["blocked_entries"] == 1
    assert runner.news_observability["counterfactual_blocked_signals"] == 1
