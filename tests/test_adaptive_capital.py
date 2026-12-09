from __future__ import annotations

import json
from pathlib import Path
import random

from backend.intelligence.rag_memory import evaluate_causal_rag_veto
from backend.risk.adaptive_capital import (
    AdaptiveCapitalConfig,
    AdaptiveCapitalManager,
    CapitalState,
    SymbolSpec,
)


EURUSD_SPEC = SymbolSpec(
    symbol="EURUSDm",
    contract_size=100000.0,
    tick_value=1.0,
    tick_size=1e-5,
    volume_min=0.01,
    volume_max=200.0,
    volume_step=0.01,
)

EURJPY_SPEC = SymbolSpec(
    symbol="EURJPYm",
    contract_size=100000.0,
    tick_value=0.6220994612618665,
    tick_size=0.001,
    volume_min=0.01,
    volume_max=200.0,
    volume_step=0.01,
)

USTEC_SPEC = SymbolSpec(
    symbol="USTECm",
    contract_size=1.0,
    tick_value=0.01,
    tick_size=0.01,
    volume_min=0.05,
    volume_max=500.0,
    volume_step=0.01,
)

US500_SPEC = SymbolSpec(
    symbol="US500m",
    contract_size=1.0,
    tick_value=0.01,
    tick_size=0.01,
    volume_min=0.14,
    volume_max=1000.0,
    volume_step=0.01,
)


def test_small_account_blocks_indices_when_volume_min_exceeds_risk_cap() -> None:
    mgr = AdaptiveCapitalManager()
    state_50 = CapitalState(equity=50.0, account_type="STANDARD")
    # USTECm volume_min=0.05 con SL de 235 pts => $11.75 riesgo = 23.5% de $50 (> 3%)
    decision = mgr.compute_position_size(state_50, USTEC_SPEC, 26987.35, 27222.47)
    assert not decision.allowed
    assert decision.lots == 0.0
    assert "volume_min=0.05" in decision.reason

    state_100 = CapitalState(equity=100.0, account_type="STANDARD")
    decision_100 = mgr.compute_position_size(state_100, USTEC_SPEC, 26987.35, 27222.47)
    assert not decision_100.allowed
    assert decision_100.actual_risk_pct > 0.03


def test_standard_cent_enables_1pct_sizing_on_50_usd_account() -> None:
    mgr = AdaptiveCapitalManager()
    state_cent = CapitalState(equity=50.0, account_type="STANDARD_CENT")
    # En Standard Cent, 1 cent-lot = 0.01 standard lot -> SL 17.2 pips = $1.72 por 1.0 cent-lot
    # 1% de $50 = $0.50 -> ~0.29 cent-lots
    decision = mgr.compute_position_size(state_cent, EURUSD_SPEC, 1.08136, 1.08308, setup_score=85.0)
    assert decision.allowed
    assert 0.25 <= decision.lots <= 0.35
    assert decision.actual_risk_pct <= 0.011
    assert decision.tier == "MICRO_CENT"


def test_standard_300_usd_allows_controlled_sizing_and_jpy_conversion() -> None:
    mgr = AdaptiveCapitalManager()
    state_300 = CapitalState(equity=300.0, account_type="STANDARD")
    # EURJPYm SL = 0.326 -> $202.80 por 1.0 lote -> 1% de $300 ($3.00) -> 0.01 lote ($2.03 = 0.68%)
    decision = mgr.compute_position_size(state_300, EURJPY_SPEC, 173.758, 174.084)
    assert decision.allowed
    assert decision.lots == 0.01
    assert decision.actual_risk_pct < 0.01

    # US500m volume_min=0.14 con SL 29.36 pts -> $4.11 = 1.37% de $300 (< 3% cap)
    d_us500 = mgr.compute_position_size(state_300, US500_SPEC, 7338.95, 7368.31)
    assert d_us500.allowed
    assert d_us500.lots == 0.14
    assert d_us500.actual_risk_pct < 0.02


def test_drawdown_recovery_is_strictly_anti_martingale() -> None:
    mgr = AdaptiveCapitalManager()
    state = CapitalState(equity=300.0, peak_equity=300.0)

    mode_n, mult_n = mgr.get_recovery_mode(state)
    assert mode_n == "NORMAL" and mult_n == 1.0

    mgr.update_equity(state, 282.0, trade_pnl=-18.0)  # 6% DD
    mode_c, mult_c = mgr.get_recovery_mode(state)
    assert mode_c == "CAUTION" and mult_c == 0.70

    mgr.update_equity(state, 267.0, trade_pnl=-15.0)  # 11% DD
    mode_r, mult_r = mgr.get_recovery_mode(state)
    assert mode_r == "RECOVERY" and mult_r == 0.45

    # En RECOVERY exige setup_score >= 85
    blocked = mgr.compute_position_size(state, EURUSD_SPEC, 1.08136, 1.08308, setup_score=80.0)
    assert not blocked.allowed

    mgr.update_equity(state, 237.0, trade_pnl=-30.0)  # 21% DD -> HALT
    mode_h, mult_h = mgr.get_recovery_mode(state)
    assert mode_h == "HALT" and mult_h == 0.0
    halted = mgr.compute_position_size(state, EURUSD_SPEC, 1.08136, 1.08308, setup_score=95.0)
    assert not halted.allowed


def test_profit_protection_engine_locks_intraday_gains() -> None:
    mgr = AdaptiveCapitalManager()
    state = CapitalState(equity=300.0, peak_equity=300.0, daily_start_equity=300.0)

    # Sube +10% en el día ($330, +$30 ganancia pico -> arma Profit Lock al 60% = $18)
    mgr.update_equity(state, 330.0, trade_pnl=30.0)
    assert state.profit_lock_floor_usd == 18.0
    ok, _ = mgr.check_capital_protection(state)
    assert ok

    # Retrocede a $317 (+$17 diario <= $18 piso) -> dispara Profit Lock
    mgr.update_equity(state, 317.0, trade_pnl=-13.0)
    ok_after, reason = mgr.check_capital_protection(state)
    assert not ok_after
    assert "profit lock" in reason.lower()


def test_capital_scaling_and_withdrawal_splits() -> None:
    mgr = AdaptiveCapitalManager()
    s50 = CapitalState(equity=50.0)
    assert mgr.compute_weekly_withdrawal(s50, 15.0) == (0.0, 15.0)

    s350 = CapitalState(equity=350.0)
    assert mgr.compute_weekly_withdrawal(s350, 100.0) == (25.0, 75.0)

    s1200 = CapitalState(equity=1200.0)
    assert mgr.compute_weekly_withdrawal(s1200, 200.0) == (100.0, 100.0)


def test_experimental_monte_carlo_adaptive_vs_fixed_3pct() -> None:
    """Valida que AdaptiveCapitalManager reduce Drawdown vs riesgo fijo 3% sobre muestra real."""
    pg_path = (
        Path(__file__).resolve().parents[1].parent
        / "xrp-trading-bot"
        / "research"
        / "botxrp_master_audit"
        / "snapshots"
        / "20261204_0105"
        / "pg_snapshot.json"
    )
    if pg_path.exists():
        pg = json.loads(pg_path.read_text(encoding="utf-8"))
        r_series = [float(t["pnl"]) / 25.0 for t in pg["trades"] if float(t["pnl"] or 0) != 0]
    else:
        r_series = [0.33, -0.98, 0.52, 0.78, -0.95, 0.31, -0.92, 0.65]

    rng = random.Random(42)
    mgr = AdaptiveCapitalManager(AdaptiveCapitalConfig(base_risk_pct=0.015, halt_dd_pct=0.25))

    adaptive_dds: list[float] = []
    fixed_dds: list[float] = []
    for _ in range(100):
        seq = [rng.choice(r_series) for _ in range(120)]
        st = CapitalState(equity=300.0)
        eq_fixed = 300.0
        peak_fixed = 300.0
        max_dd_a = 0.0
        max_dd_f = 0.0
        for idx, rm in enumerate(seq):
            if idx % 10 == 0:
                mgr.roll_day(st)
            _, mult = mgr.get_recovery_mode(st)
            if mult > 0:
                pnl_a = st.equity * 0.015 * mult * rm
                mgr.update_equity(st, st.equity + pnl_a, trade_pnl=pnl_a)
            max_dd_a = max(max_dd_a, mgr.drawdown_pct(st))

            eq_fixed += eq_fixed * 0.03 * rm
            peak_fixed = max(peak_fixed, eq_fixed)
            max_dd_f = max(max_dd_f, (peak_fixed - eq_fixed) / peak_fixed)

        adaptive_dds.append(max_dd_a)
        fixed_dds.append(max_dd_f)

    assert sum(adaptive_dds) / len(adaptive_dds) < sum(fixed_dds) / len(fixed_dds)


def test_recovery_allows_zbr_score_75_while_keeping_preservation_and_halt_protections() -> None:
    mgr = AdaptiveCapitalManager()
    # DD multi-semana del 11% -> RECOVERY sin disparar límite diario/semanal
    state = CapitalState(equity=890.0, peak_equity=1000.0, account_type="STANDARD")
    mode, mult = mgr.get_recovery_mode(state)
    assert mode == "RECOVERY" and mult == 0.45

    # intraday_zbr con score 75 pasa en RECOVERY si el lote respeta raw_risk_pct
    zbr_ok = mgr.compute_position_size(
        state,
        EURUSD_SPEC,
        1.08000,
        1.08250,
        setup_score=75.0,
        strategy="intraday_zbr",
        regime="TREND_MODERATE",
    )
    assert zbr_ok.allowed
    assert zbr_ok.actual_risk_pct <= zbr_ok.risk_pct + 1e-9

    # trend_following con score 80 sigue bloqueado en RECOVERY
    tf_blocked = mgr.compute_position_size(
        state,
        EURUSD_SPEC,
        1.08000,
        1.08250,
        setup_score=80.0,
        strategy="trend_following",
        regime="TREND_STRONG",
    )
    assert not tf_blocked.allowed

    # 16% DD -> PRESERVATION sigue exigiendo >= 85 incluso para intraday_zbr
    state_p = CapitalState(equity=840.0, peak_equity=1000.0, account_type="STANDARD")
    mode_p, _ = mgr.get_recovery_mode(state_p)
    assert mode_p == "PRESERVATION"
    zbr_pres_blocked = mgr.compute_position_size(
        state_p,
        EURUSD_SPEC,
        1.08000,
        1.08250,
        setup_score=75.0,
        strategy="intraday_zbr",
        regime="TREND_MODERATE",
    )
    assert not zbr_pres_blocked.allowed


def test_recovery_blocks_when_volume_min_nullifies_risk_reduction() -> None:
    mgr = AdaptiveCapitalManager()
    # $300 pico con 11% DD -> $267 en RECOVERY (mult=0.45, score=75 -> 0.80 -> raw_risk_pct=0.36%, ~$0.96)
    state = CapitalState(equity=267.0, peak_equity=300.0, account_type="STANDARD")

    # USTECm volume_min=0.05 con SL=60 pts -> $3.00 = 1.12% > raw_risk_pct (0.36%) aunque < hard_vmin_risk_cap_pct (2%)
    blocked = mgr.compute_position_size(
        state,
        USTEC_SPEC,
        20000.0,
        20060.0,
        setup_score=75.0,
        strategy="intraday_zbr",
        regime="TREND_MODERATE",
    )
    assert not blocked.allowed
    assert "raw_risk_pct" in blocked.reason


def test_rag_causal_abstention_min_effective_n_and_ucb95() -> None:
    qv = [1.0, 0.5, 0.2, 0.1]
    # 10 episodios perdedores -> n_eff = 10 < 30 -> debe abstenerse (sin veto en frío)
    cold_pool = [
        {"symbol": "USTECm", "direction": "LONG", "entry_ts": i, "exit_ts": i + 1, "net_r": -1.0, "f24": qv}
        for i in range(10)
    ]
    res_cold = evaluate_causal_rag_veto(qv, cold_pool, as_of_ts=100, min_effective_n=30.0)
    assert res_cold["abstained"] is True
    assert res_cold["veto"] is False

    # 35 episodios deduplicados negativos con exit_ts <= 100 -> n_eff >= 30 y UCB95 < 0 -> veto
    warm_bad = [
        {"symbol": "USTECm", "direction": "LONG", "entry_ts": i, "exit_ts": i + 1, "net_r": -0.6, "f24": qv}
        for i in range(35)
    ]
    # Agregar 20 futuros no causales positivos que NO deben contaminar as_of_ts=100
    warm_bad.extend(
        {"symbol": "USTECm", "direction": "LONG", "entry_ts": 200 + i, "exit_ts": 201 + i, "net_r": 2.0, "f24": qv}
        for i in range(20)
    )
    res_veto = evaluate_causal_rag_veto(qv, warm_bad, as_of_ts=100, min_effective_n=30.0)
    assert res_veto["abstained"] is False
    assert res_veto["n_eff"] >= 30.0
    assert res_veto["ucb95"] < 0.0
    assert res_veto["veto"] is True

    # 35 episodios con media ligeramente negativa (-0.05R) pero alta varianza -> UCB95 >= 0 -> NO veta
    high_var = [
        {
            "symbol": "USTECm",
            "direction": "LONG",
            "entry_ts": i,
            "exit_ts": i + 1,
            "net_r": (1.5 if i % 2 == 0 else -1.6),
            "f24": qv,
        }
        for i in range(36)
    ]
    res_uncertain = evaluate_causal_rag_veto(qv, high_var, as_of_ts=100, min_effective_n=30.0)
    assert res_uncertain["abstained"] is False
    assert res_uncertain["ucb95"] >= 0.0
    assert res_uncertain["veto"] is False
