from __future__ import annotations

from datetime import datetime, timezone

from backend.risk.portfolio_profit import (
    GlobalProfitTrailingEngine,
    PortfolioActionType,
    PortfolioPositionSnapshot,
    PortfolioProfitSupervisor,
    PortfolioTrailingConfig,
)


def _pos(
    pid: str,
    symbol: str,
    side: str,
    pnl: float,
    *,
    qty: float = 0.10,
    protected: bool = True,
    atr_pct: float = 0.002,
) -> PortfolioPositionSnapshot:
    entry = 100.0
    sl = 100.0 if protected else (95.0 if side == "LONG" else 105.0)
    return PortfolioPositionSnapshot(
        position_id=pid,
        symbol=symbol,
        side=side,
        quantity=qty,
        entry_price=entry,
        current_price=101.0 if side == "LONG" else 99.0,
        stop_loss_price=sl,
        unrealized_pnl_usd=pnl,
        breakeven_armed=protected,
        atr_pct=atr_pct,
    )


def test_partial_close_does_not_trigger_false_drawdown():
    engine = GlobalProfitTrailingEngine(
        PortfolioTrailingConfig(
            activation_usd=30.0,
            trailing_giveback_pct=0.10,
            use_adaptive_tiers=False,
            confirmation_ticks=1,
        ),
        session_id="s1",
    )
    supervisor = PortfolioProfitSupervisor(engine)

    # Paso 1: 0 realizado, $90 flotante -> pico neto = $90
    ev1 = supervisor.evaluate(
        [_pos("1", "USTECm", "SHORT", 60.0), _pos("2", "US30m", "SHORT", 30.0)],
        realized_session_pnl_usd=0.0,
    )
    assert ev1.state.flow_adjusted_peak_usd == 90.0
    assert ev1.drawdown_from_peak_usd == 0.0

    # Paso 2: Parcial de +$30 en USTECm -> flotante cae a $60, realizado sube a $30 -> neto = $90
    ev2 = supervisor.evaluate(
        [_pos("1", "USTECm", "SHORT", 30.0), _pos("2", "US30m", "SHORT", 30.0)],
        realized_session_pnl_usd=30.0,
    )
    assert ev2.state.net_session_profit_usd == 90.0
    assert ev2.drawdown_from_peak_usd == 0.0
    assert not any(a.action == PortfolioActionType.CONDITIONAL_CLOSE_ALL for a in ev2.actions)


def test_observed_live_trajectory_survives_pullback_and_protects_peak():
    # Trayectoria real: $75.01 -> $81.99 -> $90.41 -> $96.01 -> $86.50 -> $95.89 (+ $33.21 parciales)
    engine = GlobalProfitTrailingEngine(
        PortfolioTrailingConfig(
            activation_usd=35.0,
            trailing_giveback_pct=0.15,
            use_adaptive_tiers=False,
            confirmation_ticks=2,
        ),
        session_id="live-20261204",
    )
    supervisor = PortfolioProfitSupervisor(engine)

    for floating in (75.01, 81.99, 90.41, 96.01):
        ev = supervisor.evaluate(
            [_pos("1", "USTECm", "SHORT", floating)],
            realized_session_pnl_usd=33.21,
        )
    assert round(ev.state.flow_adjusted_peak_usd, 2) == 129.22

    # Retroceso normal a $86.50 (neto $119.71, caída de 7.36% < 15%) -> NO cierra
    ev_pullback = supervisor.evaluate(
        [_pos("1", "USTECm", "SHORT", 86.50)],
        realized_session_pnl_usd=33.21,
    )
    assert not any(
        a.action == PortfolioActionType.CONDITIONAL_CLOSE_ALL for a in ev_pullback.actions
    )

    # Si hubiese caído a $70.00 (neto $103.21 <= piso $109.84) por 2 ticks -> CIERRA
    ev_drop1 = supervisor.evaluate(
        [_pos("1", "USTECm", "SHORT", 70.00)],
        realized_session_pnl_usd=33.21,
    )
    assert not any(
        a.action == PortfolioActionType.CONDITIONAL_CLOSE_ALL for a in ev_drop1.actions
    )
    ev_drop2 = supervisor.evaluate(
        [_pos("1", "USTECm", "SHORT", 68.00)],
        realized_session_pnl_usd=33.21,
    )
    assert any(
        a.action == PortfolioActionType.CONDITIONAL_CLOSE_ALL for a in ev_drop2.actions
    )
    assert ev_drop2.block_new_entries is True


def test_state_persistence_survives_restart(tmp_path):
    state_file = tmp_path / "portfolio_profit_state.json"
    engine1 = GlobalProfitTrailingEngine(
        PortfolioTrailingConfig(activation_usd=30.0, trailing_giveback_pct=0.20, use_adaptive_tiers=False),
        session_id="persist-1",
        state_path=state_file,
    )
    engine1.update(realized_session_pnl_usd=20.0, unrealized_floating_pnl_usd=80.0)
    assert engine1.state.flow_adjusted_peak_usd == 100.0

    # Reinicio simulado cargando desde disco
    engine2 = GlobalProfitTrailingEngine(
        PortfolioTrailingConfig(activation_usd=30.0, trailing_giveback_pct=0.20, use_adaptive_tiers=False),
        session_id="persist-1",
        state_path=state_file,
    )
    assert engine2.state.flow_adjusted_peak_usd == 100.0
    assert engine2.state.armed is True
    assert engine2.state.trailing_floor_usd == 80.0


def test_correlation_reduction_tighten_protection_and_partials():
    engine = GlobalProfitTrailingEngine(
        PortfolioTrailingConfig(
            activation_usd=30.0,
            trailing_giveback_pct=0.20,
            max_cluster_positions=2,
            partial_trigger_usd=70.0,
        ),
        session_id="cluster-test",
    )
    supervisor = PortfolioProfitSupervisor(engine)

    positions = [
        _pos("p1", "USTECm", "SHORT", 32.0, protected=True),
        _pos("p2", "US30m", "SHORT", 24.0, protected=True),
        _pos("p3", "US500m", "SHORT", 18.0, protected=False),
        _pos("p4", "EURUSDm", "SHORT", 13.0, protected=False),
    ]
    ev = supervisor.evaluate(
        positions,
        realized_session_pnl_usd=10.0,
        now_utc=datetime(2026, 12, 4, 6, 0, tzinfo=timezone.utc),
    )
    action_types = {a.action for a in ev.actions}
    assert ev.dominant_cluster == ("US_EQUITY", "SHORT")
    assert ev.dominant_cluster_count == 3
    assert PortfolioActionType.REDUCE_CORRELATION in action_types
    assert PortfolioActionType.TIGHTEN_PROTECTION in action_types
    assert PortfolioActionType.TAKE_PARTIAL in action_types
    assert ev.block_new_entries is True


# =============================================================================
# FASE 4 — STRESS TESTS (8 escenarios obligatorios + idempotencia/reconciliación)
# =============================================================================


def test_stress_1_global_profit_drawdown_adaptive_tiers_and_monotonic_floor():
    """Escenario 1: Retrocesos del beneficio global con tiers adaptativos y piso monotónico."""
    engine = GlobalProfitTrailingEngine(
        PortfolioTrailingConfig(
            activation_usd=35.0,
            use_adaptive_tiers=True,
            confirmation_ticks=2,
            tighten_drawdown_pct=0.10,
            block_entries_on_drawdown_pct=0.12,
        ),
        session_id="stress-dd",
    )
    supervisor = PortfolioProfitSupervisor(engine)

    # Escalada por tiers: 40 (25%), 70 (20%), 100 (15%), 130 (12%)
    for pnl in (40.0, 70.0, 100.0, 130.0):
        ev = supervisor.evaluate(
            [_pos("p1", "USTECm", "LONG", pnl, protected=False)],
            realized_session_pnl_usd=0.0,
        )

    assert ev.state.armed is True
    assert ev.state.flow_adjusted_peak_usd == 130.0
    # Tier >= 120 -> 12% giveback -> floor = 130 * 0.88 = 114.40
    assert round(ev.state.trailing_floor_usd, 2) == 114.40
    floor_at_peak = ev.state.trailing_floor_usd

    # Retroceso al 10.5% (116.35): debe disparar TIGHTEN_PROTECTION pero NO bloquear ni cerrar
    ev_10 = supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 116.35, protected=False)],
        realized_session_pnl_usd=0.0,
    )
    actions_10 = {a.action for a in ev_10.actions}
    assert PortfolioActionType.TIGHTEN_PROTECTION in actions_10
    assert PortfolioActionType.BLOCK_NEW_ENTRIES not in actions_10
    assert PortfolioActionType.CONDITIONAL_CLOSE_ALL not in actions_10
    assert ev_10.state.trailing_floor_usd == floor_at_peak

    # Retroceso por debajo del piso (113.0) por 1 tick -> breach_streak=1, aún NO cierra (confirmation_ticks=2)
    ev_breach1 = supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 113.0, protected=False)],
        realized_session_pnl_usd=0.0,
    )
    assert ev_breach1.state.breach_streak == 1
    assert PortfolioActionType.BLOCK_NEW_ENTRIES in {a.action for a in ev_breach1.actions}
    assert PortfolioActionType.CONDITIONAL_CLOSE_ALL not in {a.action for a in ev_breach1.actions}

    # Rebote por encima del piso (118.0) -> breach_streak se resetea a 0 (anti-flicker)
    ev_recover = supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 118.0, protected=True)],
        realized_session_pnl_usd=0.0,
    )
    assert ev_recover.state.breach_streak == 0
    assert ev_recover.state.trailing_floor_usd == floor_at_peak

    # Nueva caída bajo el piso por 2 ticks consecutivos -> CONDITIONAL_CLOSE_ALL
    supervisor.evaluate([_pos("p1", "USTECm", "LONG", 112.0, protected=True)], realized_session_pnl_usd=0.0)
    ev_close = supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 110.0, protected=True)],
        realized_session_pnl_usd=0.0,
    )
    assert ev_close.state.breach_streak == 2
    assert PortfolioActionType.CONDITIONAL_CLOSE_ALL in {a.action for a in ev_close.actions}
    assert ev_close.block_new_entries is True


def test_stress_2_multiple_partial_closes_and_milestone_stepping():
    """Escenario 2: Cierres parciales sucesivos sin falso drawdown ni re-disparo en el mismo nivel."""
    engine = GlobalProfitTrailingEngine(
        PortfolioTrailingConfig(
            activation_usd=30.0,
            trailing_giveback_pct=0.15,
            use_adaptive_tiers=False,
            partial_trigger_usd=75.0,
            partial_close_ratio=0.35,
            confirmation_ticks=2,
        ),
        session_id="stress-partials",
    )
    supervisor = PortfolioProfitSupervisor(engine)

    # Tick 1: llega a $80 flotante -> dispara TAKE_PARTIAL, milestone=80
    ev1 = supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 50.0, qty=0.20), _pos("p2", "XAUUSDm", "LONG", 30.0, qty=0.10)],
        realized_session_pnl_usd=0.0,
    )
    assert PortfolioActionType.TAKE_PARTIAL in {a.action for a in ev1.actions}
    assert ev1.state.partial_milestone_triggered_usd == 80.0

    # Tick 2: se ejecuta el parcial (+$28 realizado, flotante baja a $52, neto sigue en $80)
    ev2 = supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 32.0, qty=0.13), _pos("p2", "XAUUSDm", "LONG", 20.0, qty=0.065)],
        realized_session_pnl_usd=28.0,
    )
    assert ev2.state.net_session_profit_usd == 80.0
    assert ev2.drawdown_from_peak_usd == 0.0
    assert ev2.state.last_partial_realized_delta_usd == 28.0
    assert PortfolioActionType.TAKE_PARTIAL not in {a.action for a in ev2.actions}

    # Tick 3: sube a $100 neto (< milestone 80 + 25 = 105) -> NO dispara nuevo parcial
    ev3 = supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 45.0, qty=0.13), _pos("p2", "XAUUSDm", "LONG", 27.0, qty=0.065)],
        realized_session_pnl_usd=28.0,
    )
    assert ev3.state.net_session_profit_usd == 100.0
    assert PortfolioActionType.TAKE_PARTIAL not in {a.action for a in ev3.actions}

    # Tick 4: supera $105 ($106 neto) con delta_realized=0 -> SÍ dispara segundo TAKE_PARTIAL
    ev4 = supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 49.0, qty=0.13), _pos("p2", "XAUUSDm", "LONG", 29.0, qty=0.065)],
        realized_session_pnl_usd=28.0,
    )
    assert PortfolioActionType.TAKE_PARTIAL in {a.action for a in ev4.actions}
    assert ev4.state.partial_milestone_triggered_usd == 106.0


def test_stress_3_simultaneous_reversals_across_portfolio():
    """Escenario 3: Reversión simultánea de múltiples posiciones multi-activo."""
    engine = GlobalProfitTrailingEngine(
        PortfolioTrailingConfig(
            activation_usd=35.0,
            use_adaptive_tiers=True,
            confirmation_ticks=2,
        ),
        session_id="stress-reversals",
    )
    supervisor = PortfolioProfitSupervisor(engine)

    # Pico de $140 en 4 posiciones diversificadas
    supervisor.evaluate(
        [
            _pos("p1", "USTECm", "LONG", 45.0),
            _pos("p2", "XAUUSDm", "LONG", 40.0),
            _pos("p3", "EURUSDm", "SHORT", 30.0),
            _pos("p4", "BTCUSDTm", "LONG", 25.0),
        ],
        realized_session_pnl_usd=0.0,
    )
    assert engine.state.flow_adjusted_peak_usd == 140.0
    # Floor = 140 * (1 - 0.12) = 123.20

    # Reversión violenta simultánea en todas las posiciones (neto cae a +$15 y luego -$20)
    ev1 = supervisor.evaluate(
        [
            _pos("p1", "USTECm", "LONG", 5.0),
            _pos("p2", "XAUUSDm", "LONG", 10.0),
            _pos("p3", "EURUSDm", "SHORT", -2.0),
            _pos("p4", "BTCUSDTm", "LONG", 2.0),
        ],
        realized_session_pnl_usd=0.0,
    )
    assert ev1.state.breach_streak == 1

    ev2 = supervisor.evaluate(
        [
            _pos("p1", "USTECm", "LONG", -10.0),
            _pos("p2", "XAUUSDm", "LONG", -5.0),
            _pos("p3", "EURUSDm", "SHORT", -3.0),
            _pos("p4", "BTCUSDTm", "LONG", -2.0),
        ],
        realized_session_pnl_usd=0.0,
    )
    close_actions = [a for a in ev2.actions if a.action == PortfolioActionType.CONDITIONAL_CLOSE_ALL]
    assert len(close_actions) == 1
    assert set(close_actions[0].target_position_ids) == {"p1", "p2", "p3", "p4"}
    assert close_actions[0].close_ratio == 1.0
    assert ev2.block_new_entries is True


def test_stress_4_restarts_persistence_and_session_isolation(tmp_path):
    """Escenario 4: Reinicios, persistencia atómica en disco, milestone guardado y aislamiento de sesión."""
    state_file = tmp_path / "nested" / "portfolio_profit_state.json"
    cfg = PortfolioTrailingConfig(
        activation_usd=35.0,
        trailing_giveback_pct=0.15,
        use_adaptive_tiers=False,
        partial_trigger_usd=70.0,
        confirmation_ticks=2,
    )

    sup1 = PortfolioProfitSupervisor(
        GlobalProfitTrailingEngine(cfg, session_id="sess-A", state_path=state_file)
    )
    ev1 = sup1.evaluate([_pos("p1", "USTECm", "LONG", 85.0)], realized_session_pnl_usd=15.0)
    assert ev1.state.flow_adjusted_peak_usd == 100.0
    assert ev1.state.partial_milestone_triggered_usd == 100.0
    assert not state_file.with_suffix(".json.tmp").exists()

    # Primer tick de breach antes del reinicio
    sup1.evaluate([_pos("p1", "USTECm", "LONG", 60.0)], realized_session_pnl_usd=15.0)
    assert sup1.engine.state.breach_streak == 1

    # Reinicio con mismo session_id: conserva pico, piso, milestone y breach_streak
    sup2 = PortfolioProfitSupervisor(
        GlobalProfitTrailingEngine(cfg, session_id="sess-A", state_path=state_file)
    )
    assert sup2.engine.state.flow_adjusted_peak_usd == 100.0
    assert sup2.engine.state.trailing_floor_usd == 85.0
    assert sup2.engine.state.partial_milestone_triggered_usd == 100.0
    assert sup2.engine.state.breach_streak == 1

    # Segundo tick tras reinicio completa confirmation_ticks=2 y dispara cierre
    ev2 = sup2.evaluate([_pos("p1", "USTECm", "LONG", 58.0)], realized_session_pnl_usd=15.0)
    assert PortfolioActionType.CONDITIONAL_CLOSE_ALL in {a.action for a in ev2.actions}
    # No debe re-disparar TAKE_PARTIAL tras reinicio porque milestone=100 ya está persistido
    assert PortfolioActionType.TAKE_PARTIAL not in {a.action for a in ev2.actions}

    # Nueva sesión con distinto session_id NO contamina ni hereda estado anterior
    sup_other = PortfolioProfitSupervisor(
        GlobalProfitTrailingEngine(cfg, session_id="sess-B", state_path=state_file)
    )
    assert sup_other.engine.state.flow_adjusted_peak_usd == 0.0
    assert sup_other.engine.state.armed is False


def test_stress_5_disconnections_and_stale_or_empty_snapshots():
    """Escenario 5: Desconexiones temporales (gap temporal y snapshot vacío transitorio)."""
    engine = GlobalProfitTrailingEngine(
        PortfolioTrailingConfig(
            activation_usd=35.0,
            trailing_giveback_pct=0.15,
            use_adaptive_tiers=False,
            confirmation_ticks=2,
        ),
        session_id="stress-disconnect",
    )
    supervisor = PortfolioProfitSupervisor(engine)

    t0 = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
    supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 90.0)],
        realized_session_pnl_usd=10.0,
        now_utc=t0,
    )
    assert engine.state.flow_adjusted_peak_usd == 100.0
    assert engine.state.trailing_floor_usd == 85.0

    # Desconexión de 15 minutos con snapshot vacío transitorio (0 posiciones reportadas por pérdida de feed)
    t_disconnect = datetime(2026, 12, 4, 10, 15, tzinfo=timezone.utc)
    ev_empty = supervisor.evaluate([], realized_session_pnl_usd=10.0, now_utc=t_disconnect)
    # No debe emitir CONDITIONAL_CLOSE_ALL sin posiciones ni perder el pico/piso
    assert PortfolioActionType.CONDITIONAL_CLOSE_ALL not in {a.action for a in ev_empty.actions}
    assert ev_empty.state.flow_adjusted_peak_usd == 100.0
    assert ev_empty.state.trailing_floor_usd == 85.0
    assert ev_empty.state.breach_streak == 1

    # Reconexión: la posición sigue viva con +$88 flotante -> neto $98 > piso $85 -> resetea streak
    t_reconnect = datetime(2026, 12, 4, 10, 16, tzinfo=timezone.utc)
    ev_rec = supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 88.0)],
        realized_session_pnl_usd=10.0,
        now_utc=t_reconnect,
    )
    assert ev_rec.state.breach_streak == 0
    assert PortfolioActionType.CONDITIONAL_CLOSE_ALL not in {a.action for a in ev_rec.actions}


def test_stress_6_partial_execution_failure_no_spam_and_trailing_still_protects():
    """Escenario 6: Fallo al ejecutar parciales -> no re-spamea TAKE_PARTIAL y el trailing sigue protegiendo."""
    engine = GlobalProfitTrailingEngine(
        PortfolioTrailingConfig(
            activation_usd=35.0,
            trailing_giveback_pct=0.15,
            use_adaptive_tiers=False,
            partial_trigger_usd=75.0,
            confirmation_ticks=2,
        ),
        session_id="stress-partial-fail",
    )
    supervisor = PortfolioProfitSupervisor(engine)

    # Tick 1: solicita TAKE_PARTIAL a $80
    ev1 = supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 80.0, qty=0.20)],
        realized_session_pnl_usd=0.0,
    )
    assert PortfolioActionType.TAKE_PARTIAL in {a.action for a in ev1.actions}

    # Tick 2 y 3: el parcial FALLÓ en el broker (realized sigue en 0.0, qty sigue en 0.20, pnl en $82/$84)
    ev2 = supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 82.0, qty=0.20)],
        realized_session_pnl_usd=0.0,
    )
    ev3 = supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 84.0, qty=0.20)],
        realized_session_pnl_usd=0.0,
    )
    assert PortfolioActionType.TAKE_PARTIAL not in {a.action for a in ev2.actions}
    assert PortfolioActionType.TAKE_PARTIAL not in {a.action for a in ev3.actions}
    assert ev3.state.flow_adjusted_peak_usd == 84.0

    # Si tras el fallo del parcial el mercado se gira bajo el piso (84 * 0.85 = 71.40), el trailing cierra igual
    supervisor.evaluate([_pos("p1", "USTECm", "LONG", 65.0, qty=0.20)], realized_session_pnl_usd=0.0)
    ev_close = supervisor.evaluate(
        [_pos("p1", "USTECm", "LONG", 60.0, qty=0.20)],
        realized_session_pnl_usd=0.0,
    )
    assert PortfolioActionType.CONDITIONAL_CLOSE_ALL in {a.action for a in ev_close.actions}


def test_stress_7_market_gaps_positive_and_negative_with_min_floor():
    """Escenario 7: Gaps de mercado (gap alcista que salta tiers y gap bajista severo con min_locked_floor)."""
    engine = GlobalProfitTrailingEngine(
        PortfolioTrailingConfig(
            activation_usd=35.0,
            use_adaptive_tiers=True,
            confirmation_ticks=1,
            partial_trigger_usd=75.0,
            min_locked_floor_usd=25.0,
        ),
        session_id="stress-gaps",
    )
    supervisor = PortfolioProfitSupervisor(engine)

    # Gap positivo repentino: salta de $0 a $150 en un solo tick
    ev_gap_up = supervisor.evaluate(
        [_pos("p1", "XAUUSDm", "LONG", 150.0, qty=0.20)],
        realized_session_pnl_usd=0.0,
    )
    assert ev_gap_up.state.armed is True
    assert ev_gap_up.state.flow_adjusted_peak_usd == 150.0
    # Tier >= 120 -> 12% giveback -> floor = 132.0
    assert round(ev_gap_up.state.trailing_floor_usd, 2) == 132.0
    assert PortfolioActionType.TAKE_PARTIAL in {a.action for a in ev_gap_up.actions}

    # Gap negativo severo: salta de +$150 directamente a -$40 en un tick (confirmation_ticks=1)
    ev_gap_down = supervisor.evaluate(
        [_pos("p1", "XAUUSDm", "LONG", -40.0, qty=0.20)],
        realized_session_pnl_usd=0.0,
    )
    assert PortfolioActionType.CONDITIONAL_CLOSE_ALL in {a.action for a in ev_gap_down.actions}
    assert ev_gap_down.block_new_entries is True
    assert ev_gap_down.state.trailing_floor_usd >= 25.0


def test_stress_8_correlated_exposure_buckets_and_usdjpy_inversion():
    """Escenario 8: Exposición correlacionada (incluyendo inversión USDJPYm en USD_EXPOSURE)."""
    engine = GlobalProfitTrailingEngine(
        PortfolioTrailingConfig(
            activation_usd=35.0,
            trailing_giveback_pct=0.20,
            use_adaptive_tiers=False,
            max_cluster_positions=2,
            correlation_tighten_factor=0.75,
        ),
        session_id="stress-corr",
    )
    supervisor = PortfolioProfitSupervisor(engine)

    # EURUSDm SHORT, GBPUSDm SHORT y USDJPYm LONG comparten bucket ("USD_EXPOSURE", "SHORT")
    positions = [
        _pos("e1", "EURUSDm", "SHORT", 40.0),
        _pos("g1", "GBPUSDm", "SHORT", 25.0),
        _pos("j1", "USDJPYm", "LONG", 10.0),
    ]
    ev = supervisor.evaluate(positions, realized_session_pnl_usd=0.0)
    assert ev.dominant_cluster == ("USD_EXPOSURE", "SHORT")
    assert ev.dominant_cluster_count == 3
    # Trailing apretado por correlación: 0.20 * 0.75 = 0.15
    assert round(ev.effective_trailing_pct, 4) == 0.15
    assert round(ev.state.trailing_floor_usd, 2) == round(75.0 * 0.85, 2)

    reduce_actions = [a for a in ev.actions if a.action == PortfolioActionType.REDUCE_CORRELATION]
    assert len(reduce_actions) == 1
    # Debe recortar la posición de menor PnL del cluster (j1 con +10.0)
    assert reduce_actions[0].target_position_ids == ("j1",)
    assert reduce_actions[0].close_ratio == 0.5
    assert ev.block_new_entries is True


def test_idempotency_and_action_reconciliation_on_close_all():
    """Verifica idempotencia en estado estable y reconciliación de acciones cuando close_triggered=True."""
    engine = GlobalProfitTrailingEngine(
        PortfolioTrailingConfig(
            activation_usd=30.0,
            trailing_giveback_pct=0.20,
            use_adaptive_tiers=False,
            max_cluster_positions=2,
            partial_trigger_usd=60.0,
            confirmation_ticks=1,
        ),
        session_id="stress-reconcile",
    )
    supervisor = PortfolioProfitSupervisor(engine)

    # Estado estable repetido 3 veces -> siempre HOLD, sin mutar pico/piso/breach_streak
    for _ in range(3):
        ev_hold = supervisor.evaluate(
            [_pos("p1", "USTECm", "LONG", 20.0, protected=True)],
            realized_session_pnl_usd=0.0,
        )
        assert [a.action for a in ev_hold.actions] == [PortfolioActionType.HOLD]
        assert ev_hold.state.flow_adjusted_peak_usd == 20.0
        assert ev_hold.state.breach_streak == 0

    # Subida a $100 -> floor = $80
    supervisor.evaluate([_pos("p1", "USTECm", "LONG", 100.0)], realized_session_pnl_usd=0.0)

    # Caída a $70 con 3 posiciones correlacionadas y desprotegidas:
    # CONDITIONAL_CLOSE_ALL debe suprimir REDUCE_CORRELATION, TIGHTEN_PROTECTION y TAKE_PARTIAL
    ev_close = supervisor.evaluate(
        [
            _pos("c1", "USTECm", "LONG", 25.0, protected=False),
            _pos("c2", "US30m", "LONG", 25.0, protected=False),
            _pos("c3", "US500m", "LONG", 20.0, protected=False),
        ],
        realized_session_pnl_usd=0.0,
    )
    action_types = {a.action for a in ev_close.actions}
    assert PortfolioActionType.CONDITIONAL_CLOSE_ALL in action_types
    assert PortfolioActionType.REDUCE_CORRELATION not in action_types
    assert PortfolioActionType.TIGHTEN_PROTECTION not in action_types
    assert PortfolioActionType.TAKE_PARTIAL not in action_types
