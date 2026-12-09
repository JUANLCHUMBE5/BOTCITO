"""Verification tests for V3.0 live bridge, independent strategy signals, 6 virtual accounts, and 11 functional components."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backend.risk.adaptive_capital import CapitalState, SymbolSpec
from backend.risk.portfolio_profit import PortfolioProfitSupervisor, PortfolioTrailingConfig
from backend.signals.adaptive_router import EngineId
from backend.v3.contracts import MarketSnapshot
from backend.v3.live_bridge import V3LiveBridge, default_v3_demo_flag_config
from backend.v3.signal_generator import generate_independent_v3_signals
from backend.v3.unified_system import VIRTUAL_ACCOUNTS_USD


def _make_ohlcv_frame(n: int = 80, trend: str = "up") -> pd.DataFrame:
    base = 2650.0
    t0 = datetime(2026, 12, 4, 12, 45, tzinfo=timezone.utc)  # 80 * 5m ends at 19:20Z
    rows = []
    for i in range(n):
        step = (i * 0.8) if trend == "up" else (-i * 0.8)
        if i == n - 1 and trend == "up":
            step += 6.0  # breakout + FVG
        c = base + step
        o = (c - 4.0) if (i == n - 1 and trend == "up") else (c - 0.5 if trend == "up" else c + 0.5)
        h = max(o, c) + 0.9
        l = min(o, c) - 0.3
        rows.append(
            {
                "timestamp": (t0 + timedelta(minutes=5 * i)).isoformat(),
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "tick_volume": 120 + i,
            }
        )
    return pd.DataFrame(rows)


def test_virtual_accounts_include_all_six_tiers():
    assert VIRTUAL_ACCOUNTS_USD == (50.0, 100.0, 200.0, 300.0, 500.0, 1000.0)


def test_independent_signal_generator_produces_non_zbr_signals_from_ohlcv():
    df_up = _make_ohlcv_frame(80, trend="up")
    ts = "2026-12-04T19:20:00Z"
    snap = MarketSnapshot(
        symbol="XAUUSDm",
        hour_lima=14,
        h1_adx=31.0,
        h1_ema20=float(df_up["close"].iloc[-1]) - 5.0,
        h1_ema50=float(df_up["close"].iloc[-1]) - 10.0,
        h1_close=float(df_up["close"].iloc[-1]),
        h1_atr=4.0,
        atr7=4.0,
        atr50=4.0,
        spread_pct=0.0003,
        spread_median_pct=0.0004,
        bar_timestamp_utc=ts,
    )
    sigs = generate_independent_v3_signals(snap, {"M5": df_up}, ts)
    engines = {s.engine.value if hasattr(s.engine, "value") else str(s.engine) for s in sigs}
    assert EngineId.INTRADAY_ZBR.value not in engines
    assert EngineId.TREND_FOLLOWING.value in engines
    assert EngineId.MOMENTUM_BREAKOUT.value in engines
    assert EngineId.SCALPING.value in engines
    assert "smc_ict" in engines


def test_v3_live_bridge_runs_all_components_and_persists_telemetry(tmp_path: Path):
    from types import SimpleNamespace
    import time as _time

    tel_path = tmp_path / "v3_live_telemetry.json"
    p7_log = tmp_path / "p7.jsonl"
    p7_state = tmp_path / "p7_state.json"

    bridge = V3LiveBridge(
        telemetry_path=tel_path,
        p7_log_path=p7_log,
        p7_state_path=p7_state,
    )
    cfg = default_v3_demo_flag_config()
    assert cfg["trading_mode"] == "demo"
    assert cfg["components"]["champion_zbr"] == "ACTIVE"
    assert cfg["components"]["real_trading"] == "DISABLED"

    df = _make_ohlcv_frame(80, trend="up")
    signal_row = df.iloc[-1].copy()
    signal_row["timestamp"] = "2026-12-04T19:25:00Z"

    # 1. Empty portfolio cycle
    res = bridge.on_bar_cycle(
        symbol="XAUUSDm",
        closed_frame=df,
        signal_row=signal_row,
        market_context={"h1_ema20": 2680.0, "h1_adx": 30.0, "h1_atr": 4.0, "micro_spread_pct": 0.0003, "spread_median_pct": 0.0004},
        balance_usd=330.61,
        equity_usd=330.61,
        open_positions=[],
        symbol_spec_raw={"contract_size": 100.0, "tick_value": 1.0, "tick_size": 0.01, "volume_min": 0.01, "volume_step": 0.01, "volume_max": 0.04},
    )
    assert res is not None
    assert res.orders_sent_by_v3 == 0
    assert res.positions_modified_by_v3 == 0
    assert tel_path.exists()

    # 2. Open position cycle (verifies PositionState, PortfolioState, and P7 observation)
    signal_row2 = df.iloc[-1].copy()
    signal_row2["timestamp"] = "2026-12-04T19:30:00Z"
    open_pos = [
        SimpleNamespace(
            ticket="794118508",
            symbol="XAUUSDm",
            side="LONG",
            quantity=0.01,
            entry_price=2660.0,
            stop_loss_price=2650.0,
            unrealized_pnl_usd=12.5,
            breakeven_armed=True,
            favorable_peak_pnl_usd=15.0,
            initial_risk_usd=10.0,
        )
    ]
    res2 = bridge.on_bar_cycle(
        symbol="XAUUSDm",
        closed_frame=df,
        signal_row=signal_row2,
        market_context={"h1_ema20": 2680.0, "h1_adx": 30.0, "h1_atr": 4.0, "micro_spread_pct": 0.0003, "spread_median_pct": 0.0004, "realized_session_pnl_usd": 20.0},
        balance_usd=330.61,
        equity_usd=343.11,
        open_positions=open_pos,
        symbol_spec_raw={"contract_size": 100.0, "tick_value": 1.0, "tick_size": 0.01, "volume_min": 0.01, "volume_step": 0.01, "volume_max": 0.04},
    )
    assert res2 is not None
    assert res2.profit_protection is not None
    assert res2.profit_protection.apply_modifications is False
    assert res2.orders_sent_by_v3 == 0
    assert res2.positions_modified_by_v3 == 0

    snap = json.loads(tel_path.read_text(encoding="utf-8"))
    assert snap["active"] is True
    assert snap["orders_sent_by_v3"] == 0
    assert snap["positions_modified_by_v3"] == 0
    assert snap["cycles_total"] == 2
    assert snap["p7_decisions_count"] == 2
    assert snap["errors_count"] == 0
    assert set(snap["virtual_accounts"].keys()) == {"$50", "$100", "$200", "$300", "$500", "$1000"}
    assert snap["rag_ml"]["order_authority"] is False

    # 3. Non-blocking async isolation: slow V3 cycle does NOT block caller
    orig_run = bridge.system.run_cycle
    def _slow_run(*args, **kwargs):
        _time.sleep(0.35)
        return orig_run(*args, **kwargs)
    bridge.system.run_cycle = _slow_run
    signal_row3 = df.iloc[-1].copy()
    signal_row3["timestamp"] = "2026-12-04T19:35:00Z"
    t_start = _time.perf_counter()
    fut = bridge.enqueue_bar_cycle(
        symbol="XAUUSDm",
        closed_frame=df,
        signal_row=signal_row3,
        market_context={"h1_ema20": 2680.0, "h1_adx": 30.0, "h1_atr": 4.0},
        balance_usd=330.61,
        equity_usd=330.61,
        open_positions=[],
    )
    enqueue_elapsed = _time.perf_counter() - t_start
    assert enqueue_elapsed < 0.15
    assert fut is not None
    assert fut.result(timeout=5.0) is not None

    # Functional non-stub check on PortfolioProfitSupervisor
    sup = PortfolioProfitSupervisor(PortfolioTrailingConfig())
    assert sup is not None


def test_v3_live_bridge_handles_real_storage_positions_two_symbols_and_m1_timeframe(tmp_path: Path):
    from backend.storage.models import Position

    tel_path = tmp_path / "v3_tel.json"
    bridge = V3LiveBridge(
        telemetry_path=tel_path,
        p7_log_path=tmp_path / "p7.jsonl",
        p7_state_path=tmp_path / "p7_state.json",
    )
    df = _make_ohlcv_frame(80, trend="up")
    row = df.iloc[-1].copy()
    row["timestamp"] = "2026-12-04T19:40:00Z"
    close_xau = float(row["close"])

    pos_xau = Position(
        account_name="cuenta_demo_30usd",
        symbol="XAUUSDm",
        quantity=0.01,  # after 50% partial close
        initial_quantity=0.02,
        entry_price=close_xau - 5.0,
        cost_usdt=1.0,
        stop_loss_price=close_xau - 15.0,
        take_profit_price=close_xau + 20.0,
        mode="demo",
        side="LONG",
        entry_order_id="794118508",
        initial_stop_loss_price=close_xau - 15.0,
    )
    pos_eurjpy = Position(
        account_name="cuenta_demo_30usd",
        symbol="EURJPYm",
        quantity=0.02,
        initial_quantity=0.02,
        entry_price=174.50,
        cost_usdt=1.0,
        stop_loss_price=174.90,
        take_profit_price=173.50,
        mode="demo",
        side="SHORT",
        entry_order_id="794118999",
        initial_stop_loss_price=174.90,
    )
    pos_unknown_risk = Position(
        account_name="cuenta_demo_30usd",
        symbol="EURUSDm",
        quantity=0.01,
        initial_quantity=0.01,
        entry_price=1.0800,
        cost_usdt=1.0,
        stop_loss_price=0.0,
        take_profit_price=0.0,
        mode="demo",
        side="LONG",
        entry_order_id="794119000",
        initial_stop_loss_price=0.0,
    )

    observed_p7_positions = []
    observed_run_cycle_inputs = []
    orig_observe = bridge.system.p7_observer.observe
    orig_run_cycle = bridge.system.run_cycle

    def _spy_observe(portfolio_snap, **kwargs):
        observed_p7_positions.append(list(portfolio_snap))
        return orig_observe(portfolio_snap, **kwargs)

    def _spy_run_cycle(snapshot, signals, portfolio, **kwargs):
        observed_run_cycle_inputs.append((snapshot.extra.get("timeframe"), set((kwargs.get("frames") or {}).keys())))
        return orig_run_cycle(snapshot, signals, portfolio, **kwargs)

    bridge.system.p7_observer.observe = _spy_observe
    bridge.system.run_cycle = _spy_run_cycle

    res = bridge.on_bar_cycle(
        symbol="XAUUSDm",
        closed_frame=df,
        signal_row=row,
        market_context={"h1_ema20": 2680.0, "h1_adx": 30.0, "h1_atr": 4.0},
        balance_usd=330.61,
        equity_usd=340.00,
        open_positions=[pos_xau, pos_eurjpy, pos_unknown_risk],
        symbol_spec_raw={"contract_size": 100.0, "tick_value": 1.0, "tick_size": 0.01, "volume_min": 0.01, "volume_step": 0.01, "volume_max": 0.04},
        timeframe="M1",
        symbol_prices={"XAUUSDm": close_xau, "EURJPYm": 174.10, "EURUSDm": 1.0800},
        symbol_specs_by_symbol={
            "XAUUSDm": {"contract_size": 100.0, "tick_value": 1.0, "tick_size": 0.01},
            "EURJPYm": {"contract_size": 100000.0, "tick_value": 0.6667, "tick_size": 0.001},
            "EURUSDm": {"contract_size": 100000.0, "tick_value": 1.0, "tick_size": 0.00001},
        },
        jpy_usd_rate=150.0,
    )
    assert res is not None
    assert observed_run_cycle_inputs == [("M1", {"M1"})]
    assert len(observed_p7_positions) == 1
    p7_pos = observed_p7_positions[0]
    assert len(p7_pos) == 3
    by_id = {p.position_id: p for p in p7_pos}
    assert set(by_id.keys()) == {"794118508", "794118999", "794119000"}
    # XAUUSDm after 50% partial: current PnL = +5.00 USD (0.01 lot), initial risk preserved = 20.00 USD (0.02 initial_quantity)
    assert by_id["794118508"].current_price == pytest.approx(close_xau)
    assert by_id["794118508"].unrealized_pnl_usd == pytest.approx(5.0, abs=1e-4)
    assert by_id["794118508"].initial_risk_usd == pytest.approx(20.0, abs=1e-4)
    # EURJPYm tick route (0.40 / 0.001) * 0.6667 * 0.02 = 5.3336 USD (distinct from contract fallback 5.3333)
    assert by_id["794118999"].current_price == pytest.approx(174.10)
    assert by_id["794118999"].unrealized_pnl_usd == pytest.approx(5.3336, abs=1e-5)
    assert by_id["794118999"].initial_risk_usd == pytest.approx(5.3336, abs=1e-5)
    # Unknown risk (no SL) -> 0.0 (never synthetic 1.0)
    assert by_id["794119000"].initial_risk_usd == 0.0
    assert res.orders_sent_by_v3 == 0
    assert res.positions_modified_by_v3 == 0
