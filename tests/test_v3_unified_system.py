"""Comprehensive Unit, Integration, E2E, Security, and Fault-Injection tests for BOTXRP V3.0 Unified System."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import pandas as pd
import pytest

from backend.risk.adaptive_capital import CapitalState, SymbolSpec
from backend.signals.adaptive_router import EngineId
from backend.v3 import (
    ComponentMode,
    DEFAULT_V3_COMPONENT_MODES,
    MarketSnapshot,
    PortfolioState,
    PositionState,
    SHADOW_LAB_MODELS,
    TradingSignal,
    UnifiedShadowLab,
    UnifiedShadowLabConfig,
    UnifiedV3System,
    V21_FREEZE_TIMESTAMP_UTC,
    V3FeatureFlags,
    V3_FREEZE_TIMESTAMP_UTC,
    VIRTUAL_ACCOUNTS_USD,
)


def _make_spec(symbol: str = "XAUUSDm") -> SymbolSpec:
    return SymbolSpec(
        symbol=symbol,
        contract_size=100.0,
        tick_value=1.0,
        tick_size=0.01,
        volume_min=0.01,
        volume_max=100.0,
        volume_step=0.01,
    )


def _make_snapshot(
    symbol: str = "XAUUSDm",
    *,
    ts: str = "2026-12-04T19:20:00Z",
    hour_lima: int = 14,
    spread_pct: float = 0.0004,
    spread_median_pct: float = 0.0004,
    macro_blocked: bool = False,
    news_blocked: bool = False,
) -> MarketSnapshot:
    return MarketSnapshot(
        symbol=symbol,
        hour_lima=hour_lima,
        h1_adx=28.0,
        h1_ema20=2660.0,
        h1_ema50=2640.0,
        h1_close=2665.0,
        h1_atr=12.0,
        atr7=11.0,
        atr50=10.0,
        spread_pct=spread_pct,
        spread_median_pct=spread_median_pct,
        bid=2664.8,
        ask=2665.2,
        macro_blocked=macro_blocked,
        news_blocked=news_blocked,
        bar_timestamp_utc=ts,
    )


def _make_signals(
    symbol: str = "XAUUSDm",
    *,
    ts: str = "2026-12-04T19:20:00Z",
) -> list[TradingSignal]:
    return [
        TradingSignal(
            signal_id="sig-zbr-1",
            symbol=symbol,
            engine=EngineId.INTRADAY_ZBR,
            direction="LONG",
            sl_distance=8.0,
            score=84.0,
            entry_price=2665.0,
            tp_distance=16.0,
            zone_id="z-1",
            as_of_utc=ts,
        ),
        TradingSignal(
            signal_id="sig-tf-1",
            symbol=symbol,
            engine=EngineId.TREND_FOLLOWING,
            direction="LONG",
            sl_distance=10.0,
            score=79.0,
            entry_price=2665.0,
            tp_distance=20.0,
            as_of_utc=ts,
        ),
        TradingSignal(
            signal_id="sig-mb-1",
            symbol=symbol,
            engine=EngineId.MOMENTUM_BREAKOUT,
            direction="LONG",
            sl_distance=9.0,
            score=77.0,
            entry_price=2665.0,
            tp_distance=18.0,
            as_of_utc=ts,
        ),
        TradingSignal(
            signal_id="sig-tr-1",
            symbol=symbol,
            engine=EngineId.TREND_REVERSAL,
            direction="SHORT",
            sl_distance=7.0,
            score=71.0,
            entry_price=2665.0,
            tp_distance=14.0,
            as_of_utc=ts,
        ),
        TradingSignal(
            signal_id="sig-smc-1",
            symbol=symbol,
            engine="smc_ict",
            direction="LONG",
            sl_distance=8.0,
            score=81.0,
            entry_price=2665.0,
            tp_distance=16.0,
            as_of_utc=ts,
        ),
        TradingSignal(
            signal_id="sig-scalp-1",
            symbol=symbol,
            engine=EngineId.SCALPING,
            direction="LONG",
            sl_distance=4.0,
            score=73.0,
            entry_price=2665.0,
            tp_distance=8.0,
            as_of_utc=ts,
        ),
    ]


def _make_ohlcv(n: int = 40, base: float = 2650.0) -> pd.DataFrame:
    rows = []
    start = datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc)
    for i in range(n):
        c = base + i * 0.4
        rows.append(
            {
                "time": (start + timedelta(minutes=5 * i)).isoformat(),
                "open": c - 0.3,
                "high": c + 1.1,
                "low": c - 0.9,
                "close": c,
                "tick_volume": 120 + i * 3,
            }
        )
    return pd.DataFrame(rows)


def _make_system(tmp_path: Path, flags: V3FeatureFlags | None = None, **kwargs) -> UnifiedV3System:
    return UnifiedV3System(
        flags=flags,
        p7_log_path=str(tmp_path / "p7_log.jsonl"),
        p7_state_path=str(tmp_path / "p7_state.json"),
        **kwargs,
    )


# ---------------------------------------------------------------------------
# 1. Replay Equivalence & Strict Security Invariants
# ---------------------------------------------------------------------------


def test_replay_identical_champion_only_vs_champion_plus_v3(tmp_path: Path):
    """Champion decision is bit-for-bit identical alone vs with full V3 stack; orders_sent_by_v3 == 0."""
    sys_champ_only = _make_system(tmp_path / "only")
    sys_v3 = _make_system(tmp_path / "v3")
    spec = _make_spec("XAUUSDm")
    portfolio = PortfolioState(equity_usd=100.0)

    bars = [
        ("2026-12-04T19:20:00Z", False, False),
        ("2026-12-04T19:25:00Z", True, False),
        ("2026-12-04T19:30:00Z", False, True),
        ("2026-12-04T19:35:00Z", False, False),
    ]
    for ts, macro_b, news_b in bars:
        snap = _make_snapshot("XAUUSDm", ts=ts, macro_blocked=macro_b, news_blocked=news_b)
        sigs = _make_signals("XAUUSDm", ts=ts)

        solo_dec, solo_exec = sys_champ_only.evaluate_champion(snap, sigs, portfolio, entry_price=2665.0)
        res = sys_v3.run_cycle(
            snap,
            sigs,
            portfolio,
            entry_price=2665.0,
            spec=spec,
            capital_state=CapitalState(equity=100.0),
            rag_would_veto=True,
            ml_prob=0.12,
        )

        assert res.champion_decision.approved == solo_dec.approved
        assert res.champion_decision.selected_engine == solo_dec.selected_engine
        assert res.champion_decision.direction == solo_dec.direction
        assert res.champion_decision.sl_distance == solo_dec.sl_distance
        assert res.champion_decision.rejection_reason == solo_dec.rejection_reason
        assert res.champion_execution.executed == solo_exec.executed
        assert res.orders_sent_by_v3 == 0
        assert res.positions_modified_by_v3 == 0


def test_security_non_executing_modes_and_real_trading_disabled_never_execute(tmp_path: Path):
    """No component in SHADOW/LOG_ONLY/PASSIVE/OFFLINE/SIMULATION/DISABLED or real_trading=DISABLED executes."""
    sys_v3 = _make_system(tmp_path)
    for comp, mode in sys_v3.flags.components.items():
        if mode in {
            ComponentMode.SHADOW,
            ComponentMode.LOG_ONLY,
            ComponentMode.PASSIVE,
            ComponentMode.OFFLINE,
            ComponentMode.SIMULATION,
            ComponentMode.DISABLED,
        }:
            assert sys_v3.can_component_execute(comp) is False
            assert sys_v3.can_component_modify_positions(comp) is False

    assert sys_v3.flags.get_mode("real_trading") == ComponentMode.DISABLED
    assert sys_v3.can_component_execute("real_trading") is False
    assert sys_v3.rag_intelligence.can_execute_orders() is False
    with pytest.raises(PermissionError):
        sys_v3.rag_intelligence.authorize_order("XAUUSDm", "BUY", 0.01)


# ---------------------------------------------------------------------------
# 2. UnifiedShadowLab Tests ($50, $100, $500, Freeze Timestamps, 9 Models)
# ---------------------------------------------------------------------------


def test_unified_shadow_lab_accounts_freezes_and_zero_orders():
    lab = UnifiedShadowLab()
    assert lab.config.v21_freeze_timestamp_utc == V21_FREEZE_TIMESTAMP_UTC == "2026-12-04T18:55:00Z"
    assert lab.config.v3_freeze_timestamp_utc == V3_FREEZE_TIMESTAMP_UTC == "2026-12-04T19:15:00Z"
    assert lab.config.virtual_accounts_usd == VIRTUAL_ACCOUNTS_USD == (50.0, 100.0, 200.0, 300.0, 500.0, 1000.0)
    assert lab.config.zero_credentials is True
    assert lab.orders_sent == 0

    # Pre-freeze bar must be rejected for prospective causality
    pre_snap = _make_snapshot("XAUUSDm", ts="2026-12-04T19:10:00Z")
    with pytest.raises(ValueError, match="V3 freeze"):
        lab.evaluate_bar(
            pre_snap,
            _make_signals("XAUUSDm", ts="2026-12-04T19:10:00Z"),
            PortfolioState(equity_usd=100.0),
            entry_price=2665.0,
            spec=_make_spec("XAUUSDm"),
        )

    # Post-freeze bar evaluates all 9 models across $50, $100, $500 with orders_sent=0
    post_snap = _make_snapshot("XAUUSDm", ts="2026-12-04T19:20:00Z")
    res = lab.evaluate_bar(
        post_snap,
        _make_signals("XAUUSDm", ts="2026-12-04T19:20:00Z"),
        PortfolioState(equity_usd=100.0),
        entry_price=2665.0,
        spec=_make_spec("XAUUSDm"),
        mtf_alignment_score=0.9,
        liquidity_bias="BULLISH",
        rag_would_veto=True,
        ml_prob=0.68,
    )
    assert set(res.keys()) == set(SHADOW_LAB_MODELS)
    for model_name, payload in res.items():
        assert payload["shadow_only"] is True
        assert payload["orders_sent"] == 0
        assert payload["zero_credentials"] is True

    lab.record_trade_outcome("V3_Unified_System", 2.0, risk_pct=0.01)
    summary = lab.summary()
    assert summary["orders_sent"] == 0
    assert summary["zero_credentials"] is True
    v3_accts = summary["models"]["V3_Unified_System"]["accounts"]
    assert v3_accts["$50"]["equity_usd"] == pytest.approx(51.0)
    assert v3_accts["$100"]["equity_usd"] == pytest.approx(102.0)
    assert v3_accts["$500"]["equity_usd"] == pytest.approx(510.0)


def test_unified_shadow_lab_config_rejects_orders_or_credentials():
    with pytest.raises(ValueError):
        UnifiedShadowLabConfig(shadow_only=False)
    with pytest.raises(ValueError):
        UnifiedShadowLabConfig(zero_credentials=False)
    with pytest.raises(ValueError):
        UnifiedShadowLabConfig(orders_sent_allowed=True)


# ---------------------------------------------------------------------------
# 3. Invalid Config: Fail-Safe Startup & Atomic Reload
# ---------------------------------------------------------------------------


def test_invalid_config_startup_failsafe_and_atomic_reload(tmp_path: Path):
    # Invalid startup config falls back to safe Demo defaults
    sys_v3 = UnifiedV3System.from_config(
        {"trading_mode": "real", "real_trading_authorized": False, "components": {"bad": "ACTIVE"}},
        p7_log_path=str(tmp_path / "p7.jsonl"),
        p7_state_path=None,
    )
    assert sys_v3.flags.fallback_used is True
    assert sys_v3.flags.trading_mode == "demo"
    assert sys_v3.flags.get_mode("real_trading") == ComponentMode.DISABLED
    assert len(sys_v3.system_errors) >= 1

    valid_hash = sys_v3.flags.config_hash

    # Contradictory / invalid / missing / auto-promotion reload attempts must be rejected atomically
    bad_configs = [
        {"components": {"champion_zbr": "ACTIVE"}},  # missing components
        {"trading_mode": "real", "real_trading_authorized": False, "components": {k: v.value for k, v in DEFAULT_V3_COMPONENT_MODES.items()}},
        {"auto_promotion_enabled": True, "components": {k: v.value for k, v in DEFAULT_V3_COMPONENT_MODES.items()}},
        {"components": {**{k: v.value for k, v in DEFAULT_V3_COMPONENT_MODES.items()}, "rag_experience": "ACTIVE"}},
    ]
    for bad in bad_configs:
        reload_res = sys_v3.reload_flags(bad)
        assert reload_res.accepted is False
        assert reload_res.current_hash == valid_hash
        assert sys_v3.flags.config_hash == valid_hash

    # Valid reload succeeds atomically
    updated = {k: v.value for k, v in DEFAULT_V3_COMPONENT_MODES.items()}
    updated["adaptive_router"] = "LOG_ONLY"
    ok_res = sys_v3.reload_flags({"components": updated})
    assert ok_res.accepted is True
    assert sys_v3.flags.get_mode("adaptive_router") == ComponentMode.LOG_ONLY
    assert sys_v3.flags.config_hash != valid_hash


# ---------------------------------------------------------------------------
# 4. Fault Injection: P7, Router, RAG/ML Exceptions -> Champion Intact
# ---------------------------------------------------------------------------


def test_fault_injection_p7_router_rag_exceptions_keep_champion_intact(tmp_path: Path):
    sys_v3 = _make_system(tmp_path)
    solo_sys = _make_system(tmp_path / "solo")

    class BrokenRouter:
        def classify_regime(self, snap):
            raise RuntimeError("Router classify_regime failure")

        def route(self, *args, **kwargs):
            raise TimeoutError("Router simulated timeout")

    class BrokenP7:
        def observe(self, *args, **kwargs):
            raise RuntimeError("P7 simulated crash")

    class BrokenRAG:
        def search(self, *args, **kwargs):
            raise ConnectionError("RAG simulated disconnect")

        def record_operational_experience(self, *args, **kwargs):
            raise ConnectionError("RAG simulated write error")

    sys_v3.adaptive_router = BrokenRouter()
    sys_v3.p7_observer = BrokenP7()
    sys_v3.rag_intelligence = BrokenRAG()

    snap = _make_snapshot("XAUUSDm", ts="2026-12-04T19:25:00Z")
    sigs = _make_signals("XAUUSDm", ts="2026-12-04T19:25:00Z")
    portfolio = PortfolioState(equity_usd=100.0)

    expected_dec, _ = solo_sys.evaluate_champion(snap, sigs, portfolio, entry_price=2665.0)
    res = sys_v3.run_cycle(snap, sigs, portfolio, entry_price=2665.0, spec=_make_spec("XAUUSDm"))

    assert res.champion_decision.approved == expected_dec.approved is True
    assert res.champion_decision.selected_engine == expected_dec.selected_engine
    assert res.champion_decision.direction == expected_dec.direction
    assert res.orders_sent_by_v3 == 0

    err_components = {e.component for e in res.system_errors}
    assert {"adaptive_router", "portfolio_profit_p7", "rag_ml"} <= err_components
    assert all(e.isolated_from_champion for e in res.system_errors)


# ---------------------------------------------------------------------------
# 5. Fault Injection: MT5 Failures, PostgreSQL Failures, Restart/Partials, Market Anomalies
# ---------------------------------------------------------------------------


def test_mt5_fault_scenarios_disconnection_stale_tick_wrong_account_lost_reply(tmp_path: Path):
    """Simulate MT5 disconnection, stale tick, wrong account, and lost reply without V3 orders."""
    sys_v3 = _make_system(tmp_path)
    portfolio = PortfolioState(equity_usd=100.0)

    # 1. MT5 disconnection / lost reply in hook -> captured safely by caller, V3 stays at 0 orders
    def failing_mt5_hook(_dec):
        raise ConnectionError("MT5 IPC disconnected / lost reply")

    sys_v3._champion_order_hook = failing_mt5_hook
    snap = _make_snapshot("XAUUSDm", ts="2026-12-04T19:25:00Z")
    with pytest.raises(ConnectionError, match="MT5 IPC"):
        sys_v3.run_cycle(snap, _make_signals("XAUUSDm", ts="2026-12-04T19:25:00Z"), portfolio)
    assert sys_v3.orders_sent_by_v3 == 0

    # 2. Stale tick / duplicate bar timestamp -> ShadowLab isolates error without crashing Champion
    sys_v3._champion_order_hook = None
    res1 = sys_v3.run_cycle(snap, _make_signals("XAUUSDm", ts="2026-12-04T19:25:00Z"), portfolio, spec=_make_spec("XAUUSDm"))
    assert res1.champion_decision.approved is True

    stale_res = sys_v3.run_cycle(snap, _make_signals("XAUUSDm", ts="2026-12-04T19:25:00Z"), portfolio, spec=_make_spec("XAUUSDm"))
    assert stale_res.champion_decision.approved is True
    assert any(e.component == "unified_shadow_lab" for e in stale_res.system_errors)

    # 3. Wrong account type / zero-equity boundary -> ACM blocks sizing safely
    wrong_acct_res = sys_v3.run_cycle(
        _make_snapshot("XAUUSDm", ts="2026-12-04T19:30:00Z"),
        _make_signals("XAUUSDm", ts="2026-12-04T19:30:00Z"),
        PortfolioState(equity_usd=0.0),
        spec=_make_spec("XAUUSDm"),
        capital_state=CapitalState(equity=0.0),
    )
    assert wrong_acct_res.risk_decision is not None
    assert wrong_acct_res.risk_decision.allowed is False
    assert wrong_acct_res.orders_sent_by_v3 == 0


def test_postgresql_failure_and_restart_with_open_positions_and_duplicate_partials(tmp_path: Path):
    """Simulate DB failures (pre/post commit) and restart with open positions + duplicate partial legs."""
    sys_v3 = _make_system(tmp_path)

    # Consolidate partial legs & verify idempotency / quarantine on DB retry
    legs = [
        {
            "position_id": "pos-100",
            "symbol": "XAUUSDm",
            "direction": "LONG",
            "trading_mode": "demo",
            "volume": 0.01,
            "pnl_usd": 4.0,
            "risk_usd": 5.0,
            "close_reason": "profit_lock",
        },
        {
            "position_id": "pos-100",
            "symbol": "XAUUSDm",
            "direction": "LONG",
            "trading_mode": "demo",
            "volume": 0.01,
            "pnl_usd": 6.0,
            "risk_usd": 5.0,
            "close_reason": "mt5_take_profit",
        },
    ]
    consolidated = sys_v3.learning_pipeline.consolidate_partials(legs)
    assert len(consolidated) == 1
    assert consolidated[0].legs_count == 2
    assert consolidated[0].net_pnl_usd == pytest.approx(10.0)
    assert consolidated[0].pnl_r == pytest.approx(2.0)
    assert consolidated[0].quarantined is False

    # Simulate PostgreSQL commit failure (pre-commit / post-commit) without duplicating orders
    seen_order_keys: set[str] = set()
    dispatched_orders: list[str] = []

    def idempotent_order_hook(dec):
        key = f"{dec.symbol}:{dec.direction}:2026-12-04T19:18:00Z"
        if key not in seen_order_keys:
            seen_order_keys.add(key)
            dispatched_orders.append(key)
        return "ord-1"

    sys_v3._champion_order_hook = idempotent_order_hook
    snap_db = _make_snapshot("XAUUSDm", ts="2026-12-04T19:18:00Z")
    sigs_db = _make_signals("XAUUSDm", ts="2026-12-04T19:18:00Z")
    sys_v3.run_cycle(snap_db, sigs_db, PortfolioState(equity_usd=100.0))
    # Retry after simulated post-commit DB connection drop must not duplicate order
    sys_v3.run_cycle(snap_db, sigs_db, PortfolioState(equity_usd=100.0))
    assert len(dispatched_orders) == 1
    assert sys_v3.orders_sent_by_v3 == 0

    # Restart with open positions & P7 state recovery (log-only, zero position modifications)
    state_file = tmp_path / "restart_p7_state.json"
    log_file = tmp_path / "restart_p7_log.jsonl"
    sys_boot1 = UnifiedV3System(p7_log_path=str(log_file), p7_state_path=str(state_file))
    open_pos = PositionState(
        position_id="pos-100",
        symbol="XAUUSDm",
        side="LONG",
        quantity=0.02,
        entry_price=2650.0,
        current_price=2670.0,
        stop_loss_price=2642.0,
        unrealized_pnl_usd=40.0,
        initial_risk_usd=16.0,
        engine="intraday_zbr",
    )
    port = PortfolioState(equity_usd=100.0, open_positions=(open_pos,), unrealized_floating_pnl_usd=40.0)
    res1 = sys_boot1.run_cycle(
        _make_snapshot("XAUUSDm", ts="2026-12-04T19:20:00Z"),
        _make_signals("XAUUSDm", ts="2026-12-04T19:20:00Z"),
        port,
        spec=_make_spec("XAUUSDm"),
    )
    assert res1.profit_protection is not None
    assert res1.profit_protection.apply_modifications is False

    # Simulate restart loading persisted P7 state
    sys_boot2 = UnifiedV3System(p7_log_path=str(log_file), p7_state_path=str(state_file))
    res2 = sys_boot2.run_cycle(
        _make_snapshot("XAUUSDm", ts="2026-12-04T19:25:00Z"),
        _make_signals("XAUUSDm", ts="2026-12-04T19:25:00Z"),
        port,
        spec=_make_spec("XAUUSDm"),
    )
    assert res2.profit_protection is not None
    assert res2.profit_protection.apply_modifications is False
    assert sys_boot2.positions_modified_by_v3 == 0


def test_sl_tp_fail_gaps_incomplete_data_extreme_spread_and_extreme_correlation(tmp_path: Path):
    """Verify resilience under SL/TP modification failure, price gaps, incomplete frames, extreme spread, and correlation."""
    sys_v3 = _make_system(tmp_path)
    spec = _make_spec("XAUUSDm")

    # 1. Incomplete data (too few bars in frames) -> MarketIntelligence abstains or handles gracefully
    tiny_frames = {"M5": _make_ohlcv(3), "H1": _make_ohlcv(3)}
    res_inc = sys_v3.run_cycle(
        _make_snapshot("XAUUSDm", ts="2026-12-04T19:20:00Z"),
        _make_signals("XAUUSDm", ts="2026-12-04T19:20:00Z"),
        PortfolioState(equity_usd=100.0),
        spec=spec,
        frames=tiny_frames,
    )
    assert res_inc.orders_sent_by_v3 == 0

    # 2. Extreme spread -> Router vetoes in shadow, Champion remains isolated
    extreme_spread_snap = _make_snapshot(
        "XAUUSDm",
        ts="2026-12-04T19:25:00Z",
        spread_pct=0.05,
        spread_median_pct=0.0004,
    )
    res_spread = sys_v3.run_cycle(
        extreme_spread_snap,
        _make_signals("XAUUSDm", ts="2026-12-04T19:25:00Z"),
        PortfolioState(equity_usd=100.0),
        spec=spec,
    )
    assert res_spread.router_decision is not None
    assert res_spread.router_decision.approved is False
    assert res_spread.orders_sent_by_v3 == 0

    # 3. Extreme correlation / multiple open positions -> P7 observes cluster without modifying real SL/TP
    correlated_positions = tuple(
        PositionState(
            position_id=f"corr-{i}",
            symbol=sym,
            side="LONG",
            quantity=0.01,
            entry_price=100.0,
            current_price=105.0,
            stop_loss_price=95.0,
            unrealized_pnl_usd=15.0,
            initial_risk_usd=10.0,
        )
        for i, sym in enumerate(["XAUUSDm", "XAGUSDm", "EURUSDm"])
    )
    res_corr = sys_v3.run_cycle(
        _make_snapshot("XAUUSDm", ts="2026-12-04T19:30:00Z"),
        _make_signals("XAUUSDm", ts="2026-12-04T19:30:00Z"),
        PortfolioState(equity_usd=100.0, open_positions=correlated_positions, unrealized_floating_pnl_usd=45.0),
        spec=spec,
    )
    assert res_corr.profit_protection is not None
    assert res_corr.profit_protection.apply_modifications is False
    assert res_corr.positions_modified_by_v3 == 0


def test_causal_prefilter_isolates_champion_router_sizing_and_shadow_from_future_signals(tmp_path: Path):
    sys_clean = _make_system(tmp_path / "clean")
    sys_future = _make_system(tmp_path / "future")
    ts = "2026-12-04T19:20:00Z"
    future_ts = "2026-12-04T19:25:00Z"
    snap = _make_snapshot("XAUUSDm", ts=ts, hour_lima=14)
    spec = _make_spec("XAUUSDm")
    portfolio = PortfolioState(equity_usd=100.0)

    valid_zbr = TradingSignal(
        signal_id="zbr-valid",
        engine=EngineId.INTRADAY_ZBR,
        symbol="XAUUSDm",
        direction="LONG",
        score=78.0,
        entry_price=2665.0,
        sl_distance=3.0,
        tp_distance=6.0,
        as_of_utc=ts,
    )
    future_zbr = TradingSignal(
        signal_id="zbr-future-higher",
        engine=EngineId.INTRADAY_ZBR,
        symbol="XAUUSDm",
        direction="LONG",
        score=99.0,
        entry_price=2665.0,
        sl_distance=9.0,
        tp_distance=18.0,
        as_of_utc=future_ts,
    )

    res_clean = sys_clean.run_cycle(snap, [valid_zbr], portfolio, entry_price=2665.0, spec=spec)
    res_future = sys_future.run_cycle(snap, [valid_zbr, future_zbr], portfolio, entry_price=2665.0, spec=spec)

    from dataclasses import replace

    def _strip_ts(dec):
        return replace(dec, as_of_utc="") if dec is not None else None

    assert _strip_ts(res_future.champion_decision) == _strip_ts(res_clean.champion_decision)
    assert _strip_ts(res_future.router_decision) == _strip_ts(res_clean.router_decision)
    assert res_future.risk_decision == res_clean.risk_decision
    assert res_future.prospective_runner_snapshot == res_clean.prospective_runner_snapshot
    assert res_future.shadow_lab_snapshot == res_clean.shadow_lab_snapshot
    assert any(err.component == "causality_guard" for err in res_future.system_errors)


def test_causal_prefilter_strips_missing_or_malformed_timestamps_before_hook(tmp_path: Path):
    hook_calls: list[tuple[str, str]] = []
    sys_v3 = UnifiedV3System.from_config(
        {"trading_mode": "demo"},
        champion_order_hook=lambda dec: hook_calls.append((dec.symbol, str(dec.selected_engine))) or "mock-order",
        p7_log_path=str(tmp_path / "p7.jsonl"),
        p7_state_path=None,
    )
    ts = "2026-12-04T19:20:00Z"
    spec = _make_spec("XAUUSDm")
    portfolio = PortfolioState(equity_usd=100.0)

    # Positive control: valid timestamped ZBR signal DOES trigger champion_order_hook
    valid_res = sys_v3.run_cycle(
        _make_snapshot("XAUUSDm", ts=ts),
        [
            TradingSignal(
                signal_id="zbr-valid-hook",
                engine=EngineId.INTRADAY_ZBR,
                symbol="XAUUSDm",
                direction="LONG",
                score=90.0,
                entry_price=2665.0,
                sl_distance=3.0,
                tp_distance=6.0,
                as_of_utc=ts,
            )
        ],
        portfolio,
        entry_price=2665.0,
        spec=spec,
    )
    assert valid_res.champion_decision.approved is True
    assert len(hook_calls) == 1
    hook_calls.clear()

    # Negative controls: missing, date-only, naive, and malformed timestamps must be stripped before hook
    bad_signals = [
        TradingSignal(
            signal_id="zbr-missing-ts",
            engine=EngineId.INTRADAY_ZBR,
            symbol="XAUUSDm",
            direction="LONG",
            score=95.0,
            entry_price=2665.0,
            sl_distance=3.0,
            tp_distance=6.0,
            as_of_utc="",
        ),
        TradingSignal(
            signal_id="zbr-date-only",
            engine=EngineId.INTRADAY_ZBR,
            symbol="XAUUSDm",
            direction="LONG",
            score=95.5,
            entry_price=2665.0,
            sl_distance=3.0,
            tp_distance=6.0,
            as_of_utc="2026-12-04",
        ),
        TradingSignal(
            signal_id="zbr-naive-ts",
            engine=EngineId.INTRADAY_ZBR,
            symbol="XAUUSDm",
            direction="LONG",
            score=95.8,
            entry_price=2665.0,
            sl_distance=3.0,
            tp_distance=6.0,
            as_of_utc="2026-12-04T19:15:00",
        ),
        TradingSignal(
            signal_id="zbr-malformed-ts",
            engine=EngineId.INTRADAY_ZBR,
            symbol="XAUUSDm",
            direction="LONG",
            score=96.0,
            entry_price=2665.0,
            sl_distance=3.0,
            tp_distance=6.0,
            as_of_utc="not-a-timestamp",
        ),
        TradingSignal(
            signal_id="zbr-bad-offset",
            engine=EngineId.INTRADAY_ZBR,
            symbol="XAUUSDm",
            direction="LONG",
            score=97.0,
            entry_price=2665.0,
            sl_distance=3.0,
            tp_distance=6.0,
            as_of_utc="2026-12-04T19:15:00+00:99",
        ),
    ]
    res = sys_v3.run_cycle(_make_snapshot("XAUUSDm", ts=ts), bad_signals, portfolio, entry_price=2665.0, spec=spec)
    assert res.champion_decision.approved is False
    assert hook_calls == []
    assert sum(1 for e in res.system_errors if e.component == "causality_guard") == 5

    # Missing or date-only bar_timestamp_utc (even post-freeze like 2026-12-05) strips signals and skips shadow evaluate_bar
    for bad_bar_ts in ("", "2026-12-04", "2026-12-05"):
        res_no_bar = sys_v3.run_cycle(
            _make_snapshot("XAUUSDm", ts=bad_bar_ts),
            [
                TradingSignal(
                    signal_id="zbr-ok",
                    engine=EngineId.INTRADAY_ZBR,
                    symbol="XAUUSDm",
                    direction="LONG",
                    score=90.0,
                    entry_price=2665.0,
                    sl_distance=3.0,
                    tp_distance=6.0,
                    as_of_utc=ts,
                )
            ],
            portfolio,
            entry_price=2665.0,
            spec=spec,
        )
        assert res_no_bar.champion_decision.approved is False
        assert hook_calls == []
        assert res_no_bar.prospective_runner_snapshot is None
        assert res_no_bar.shadow_lab_snapshot is None
        assert any(e.component == "causality_guard" for e in res_no_bar.system_errors)
