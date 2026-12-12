from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from backend.config.config import load_config, validate_config
from backend.config.config_models import ManualBiasStrictShadowConfig
from backend.services.macro_calendar import MacroCalendarService, MacroEvent
from backend.services.manual_bias_strict_shadow import ManualBiasStrictShadowService
from backend.signals.manual_bias_strict import (
    classify_manual_bias_session,
    detect_manual_bias_strict_setup,
)
from backend.v3.prospective_trace import ProspectiveTraceStore, TraceMode, TraceStatus


def _make_df(bars: list[tuple[float, float, float, float]], start_utc: str = "2026-12-09T13:00:00Z") -> pd.DataFrame:
    start_dt = datetime.fromisoformat(start_utc.replace("Z", "+00:00"))
    rows = []
    for idx, (o, h, l, c) in enumerate(bars):
        ts = (start_dt + timedelta(minutes=5 * idx)).isoformat()
        rows.append(
            {
                "timestamp": ts,
                "open": float(o),
                "high": float(h),
                "low": float(l),
                "close": float(c),
                "volume": 100.0,
            }
        )
    return pd.DataFrame(rows)


def _bullish_pdl_sweep_ob_retest_df(start_utc: str = "2026-12-09T13:30:00Z") -> pd.DataFrame:
    # PDL = 100.00
    # Bar 0..3: consolidación sobre PDL
    # Bar 4: vela bajista (OB) que barre PDL (low=99.60, close=100.10) [o=100.30, h=100.40, l=99.60, c=100.10]
    # Bar 5: desplazamiento alcista fuerte que rompe high del OB (100.40) [o=100.10, h=101.30, l=100.05, c=101.20]
    # Bar 6: retroceso sin invalidar ob_low (99.60) [o=101.20, h=101.25, l=100.60, c=100.70]
    # Bar 7 (curr): retest al OB [99.60, 100.40] con low=100.25 y cierre alcista 100.80
    bars = [
        (100.60, 100.80, 100.40, 100.55),
        (100.55, 100.75, 100.35, 100.50),
        (100.50, 100.70, 100.30, 100.45),
        (100.45, 100.65, 100.25, 100.30),
        (100.30, 100.40, 99.60, 100.10),  # Sweep PDL + OB bajista
        (100.10, 101.30, 100.05, 101.20),  # Desplazamiento alcista
        (101.20, 101.25, 100.60, 100.70),  # Pullback
        (100.70, 100.90, 100.25, 100.80),  # Retest al OB + confirmación alcista
    ]
    return _make_df(bars, start_utc=start_utc)


def _bearish_pdh_sweep_ob_retest_df(start_utc: str = "2026-12-09T13:30:00Z") -> pd.DataFrame:
    # PDH = 105.00
    bars = [
        (104.40, 104.60, 104.20, 104.45),
        (104.45, 104.65, 104.25, 104.50),
        (104.50, 104.70, 104.30, 104.55),
        (104.55, 104.75, 104.35, 104.70),
        (104.70, 105.40, 104.60, 104.90),  # Sweep PDH + OB alcista
        (104.90, 104.95, 103.70, 103.80),  # Desplazamiento bajista
        (103.80, 104.30, 103.75, 104.20),  # Pullback
        (104.20, 104.75, 104.05, 104.10),  # Retest al OB + confirmación bajista
    ]
    return _make_df(bars, start_utc=start_utc)


# ---------------------------------------------------------------------------
# 1. Sesiones America/New_York (incluyendo DST)
# ---------------------------------------------------------------------------


def test_session_classification_ny_windows_and_dst() -> None:
    # Invierno (EST = UTC-5): 2026-12-09
    # 02:30 NY = 07:30 UTC -> LONDON_STRICT
    s_london = classify_manual_bias_session(datetime(2026, 12, 9, 7, 30, tzinfo=timezone.utc))
    assert s_london.allowed is True
    assert s_london.session_window == "LONDON_STRICT"
    assert s_london.preferred_window is False

    # 06:00 NY = 11:00 UTC -> gap fuera de sesión
    s_gap = classify_manual_bias_session(datetime(2026, 12, 9, 11, 0, tzinfo=timezone.utc))
    assert s_gap.allowed is False
    assert s_gap.session_window == "OUTSIDE_STRICT_SESSION"

    # 09:00 NY = 14:00 UTC -> NY_STRICT + preferred_window (08:30-10:30 NY)
    s_pref = classify_manual_bias_session(datetime(2026, 12, 9, 14, 0, tzinfo=timezone.utc))
    assert s_pref.allowed is True
    assert s_pref.session_window == "NY_STRICT"
    assert s_pref.preferred_window is True

    # 11:15 NY = 16:15 UTC -> NY_STRICT no preferida
    s_ny_late = classify_manual_bias_session(datetime(2026, 12, 9, 16, 15, tzinfo=timezone.utc))
    assert s_ny_late.allowed is True
    assert s_ny_late.session_window == "NY_STRICT"
    assert s_ny_late.preferred_window is False

    # 12:00 NY = 17:00 UTC -> cutoff sin nuevas entradas
    s_cutoff = classify_manual_bias_session(datetime(2026, 12, 9, 17, 0, tzinfo=timezone.utc))
    assert s_cutoff.allowed is False
    assert s_cutoff.session_window == "AFTER_NY_CUTOFF"

    # Fin de semana (Sábado)
    s_wknd = classify_manual_bias_session(datetime(2026, 12, 12, 14, 0, tzinfo=timezone.utc))
    assert s_wknd.allowed is False
    assert s_wknd.session_window == "WEEKEND_CLOSED"

    # Verano DST (EDT = UTC-4): 2026-07-08 09:00 NY = 13:00 UTC
    s_edt = classify_manual_bias_session(datetime(2026, 7, 8, 13, 0, tzinfo=timezone.utc))
    assert s_edt.allowed is True
    assert s_edt.session_window == "NY_STRICT"
    assert s_edt.preferred_window is True


# ---------------------------------------------------------------------------
# 2. Detección SMC estricta (positivos y negativos)
# ---------------------------------------------------------------------------


def test_strict_smc_setup_bullish_pdl_and_bearish_pdh() -> None:
    df_long = _bullish_pdl_sweep_ob_retest_df()
    setup_long, diag_long = detect_manual_bias_strict_setup(df_long, {"pdl": 100.00, "pdh": 105.00})
    assert setup_long is not None
    assert setup_long.direction == "LONG"
    assert setup_long.sweep_source == "PDL"
    assert setup_long.rr_ratio >= 2.0
    assert setup_long.stop_loss_price < setup_long.entry_price < setup_long.take_profit_price
    assert diag_long["sweep_detected"] is True
    assert diag_long["ob_detected"] is True
    assert diag_long["retest_confirmed"] is True

    df_short = _bearish_pdh_sweep_ob_retest_df()
    setup_short, diag_short = detect_manual_bias_strict_setup(df_short, {"pdl": 100.00, "pdh": 105.00})
    assert setup_short is not None
    assert setup_short.direction == "SHORT"
    assert setup_short.sweep_source == "PDH"
    assert setup_short.rr_ratio >= 2.0
    assert setup_short.take_profit_price < setup_short.entry_price < setup_short.stop_loss_price
    assert diag_short["retest_confirmed"] is True


def test_strict_smc_setup_session_low_without_pdl() -> None:
    df_long = _bullish_pdl_sweep_ob_retest_df()
    # Sin PDH/PDL, el mínimo causal de las barras 0..3 es 100.25 -> barra 4 barre 99.60 < 100.25 y cierra 100.10?
    # Ajustamos la barra 4 para que recupere por encima del mínimo previo (100.25)
    df_long.loc[4, "close"] = 100.32
    df_long.loc[4, "open"] = 100.40
    setup, _ = detect_manual_bias_strict_setup(df_long, {})
    assert setup is not None
    assert setup.direction == "LONG"
    assert setup.sweep_source == "SESSION_LOW"


def test_strict_smc_negative_cases() -> None:
    # A. Sin liquidity sweep (PDL muy por debajo)
    df_no_sweep = _bullish_pdl_sweep_ob_retest_df()
    setup_a, diag_a = detect_manual_bias_strict_setup(df_no_sweep, {"pdl": 95.0, "pdh": 110.0, "session_low": 95.0, "session_high": 110.0})
    assert setup_a is None
    assert diag_a["failure_reason"] == "no_liquidity_sweep"

    # B. Sweep sin Order Block / desplazamiento
    df_no_ob = _bullish_pdl_sweep_ob_retest_df()
    # Hacemos la barra de desplazamiento débil y sin romper ob_high (100.40)
    df_no_ob.loc[5, "close"] = 100.20
    df_no_ob.loc[5, "high"] = 100.30
    setup_b, diag_b = detect_manual_bias_strict_setup(df_no_ob, {"pdl": 100.00, "pdh": 110.0})
    assert setup_b is None
    assert diag_b["failure_reason"] == "no_order_block"

    # C. Sweep + OB sin retest en la vela cerrada actual
    df_no_retest = _bullish_pdl_sweep_ob_retest_df()
    df_no_retest.loc[7, "low"] = 100.90  # No llega al OB [99.60, 100.40]
    df_no_retest.loc[7, "open"] = 100.95
    df_no_retest.loc[7, "close"] = 101.10
    setup_c, diag_c = detect_manual_bias_strict_setup(df_no_retest, {"pdl": 100.00, "pdh": 110.0})
    assert setup_c is None
    assert diag_c["failure_reason"] == "no_ob_retest"

    # D. OB invalidado antes del retest
    df_inv = _bullish_pdl_sweep_ob_retest_df()
    df_inv.loc[6, "close"] = 99.40  # Cierra por debajo de ob_low (99.60)
    setup_d, diag_d = detect_manual_bias_strict_setup(df_inv, {"pdl": 100.00, "pdh": 110.0})
    assert setup_d is None
    assert diag_d["failure_reason"] == "ob_invalidated"


# ---------------------------------------------------------------------------
# 3. Veto por noticias de alto impacto USD
# ---------------------------------------------------------------------------


def test_usd_high_impact_news_veto_macro_calendar_and_news_service() -> None:
    store = ProspectiveTraceStore(":memory:")
    cfg = ManualBiasStrictShadowConfig(enabled=True, shadow_only=True)
    svc = ManualBiasStrictShadowService(cfg, trace_store=store)

    df = _bullish_pdl_sweep_ob_retest_df("2026-12-09T13:30:00Z")
    bar_ts = pd.to_datetime(df.iloc[-1]["timestamp"], utc=True).to_pydatetime()

    cal = MacroCalendarService(enabled=True, pre_news_minutes=15, post_news_minutes=15)
    cal._cached_events = [
        MacroEvent(
            title="US CPI m/m",
            country="USD",
            date_utc=bar_ts + timedelta(minutes=5),
            impact="High",
        )
    ]
    cal._last_fetch_time = datetime.now(timezone.utc)

    res_macro = svc.evaluate_bar(
        symbol="XAUUSDm",
        closed_frame=df,
        signal_row=df.iloc[-1],
        market_context={"pdl": 100.00, "pdh": 105.00},
        macro_calendar=cal,
    )
    assert res_macro is not None
    assert res_macro["approved"] is False
    assert res_macro["order_sent"] is False
    assert res_macro["rejection_reason"].startswith("usd_news_veto:")
    assert res_macro["conditions_evaluated"]["news_veto"] is True

    # Veto vía NewsService
    df_next = _bullish_pdl_sweep_ob_retest_df("2026-12-10T13:30:00Z")
    fake_news = SimpleNamespace(
        config=SimpleNamespace(enabled=True),
        get_snapshot=lambda: SimpleNamespace(should_block_buy=True, reason="Titulares negativos USD"),
    )
    res_news = svc.evaluate_bar(
        symbol="XAUUSDm",
        closed_frame=df_next,
        signal_row=df_next.iloc[-1],
        market_context={"pdl": 100.00, "pdh": 105.00},
        news_service=fake_news,
    )
    assert res_news is not None
    assert res_news["approved"] is False
    assert "Titulares negativos USD" in res_news["rejection_reason"]
    store.close()


# ---------------------------------------------------------------------------
# 4. Límites diarios (máximo 1 trade/día y 1 activo/día) + persistencia SHADOW
# ---------------------------------------------------------------------------


def test_daily_limits_and_shadow_trace_persistence() -> None:
    store = ProspectiveTraceStore(":memory:")
    cfg = ManualBiasStrictShadowConfig(enabled=True, shadow_only=True, max_trades_per_day=1, max_assets_per_day=1)
    svc = ManualBiasStrictShadowService(cfg, trace_store=store)

    # Trade 1 en día 2026-12-09 (NY 09:05) -> APROBADO
    df_day1 = _bullish_pdl_sweep_ob_retest_df("2026-12-09T13:30:00Z")
    r1 = svc.evaluate_bar(
        symbol="XAUUSDm",
        closed_frame=df_day1,
        signal_row=df_day1.iloc[-1],
        market_context={"pdl": 100.00, "pdh": 105.00},
    )
    assert r1 is not None and r1["approved"] is True
    assert r1["shadow_only"] is True
    assert r1["order_sent"] is False

    # Barra duplicada -> ignorada (None)
    assert (
        svc.evaluate_bar(
            symbol="XAUUSDm",
            closed_frame=df_day1,
            signal_row=df_day1.iloc[-1],
            market_context={"pdl": 100.00, "pdh": 105.00},
        )
        is None
    )

    # Segundo activo mismo día -> rechazado por daily_asset_limit_reached
    df_day1_other = _bullish_pdl_sweep_ob_retest_df("2026-12-09T14:00:00Z")
    r2_asset = svc.evaluate_bar(
        symbol="EURUSDm",
        closed_frame=df_day1_other,
        signal_row=df_day1_other.iloc[-1],
        market_context={"pdl": 100.00, "pdh": 105.00},
    )
    assert r2_asset is not None and r2_asset["approved"] is False
    assert r2_asset["rejection_reason"] == "daily_asset_limit_reached"

    # Mismo activo, segundo trade mismo día -> rechazado por daily_trade_limit_reached
    r2_trade = svc.evaluate_bar(
        symbol="XAUUSDm",
        closed_frame=df_day1_other,
        signal_row=df_day1_other.iloc[-1],
        market_context={"pdl": 100.00, "pdh": 105.00},
    )
    assert r2_trade is not None and r2_trade["approved"] is False
    assert r2_trade["rejection_reason"] == "daily_trade_limit_reached"

    # Día siguiente NY (2026-12-10) -> límite reseteado, otro activo permitido
    df_day2 = _bearish_pdh_sweep_ob_retest_df("2026-12-10T13:30:00Z")
    r3_next_day = svc.evaluate_bar(
        symbol="USTECm",
        closed_frame=df_day2,
        signal_row=df_day2.iloc[-1],
        market_context={"pdl": 100.00, "pdh": 105.00},
    )
    assert r3_next_day is not None and r3_next_day["approved"] is True

    # Verificar ProspectiveTraceStore
    rec1 = store.get_by_decision_id(r1["decision_id"])
    assert rec1 is not None
    assert rec1.mode == TraceMode.SHADOW
    assert rec1.engine == "manual_bias_strict"
    assert rec1.status == TraceStatus.DECISION_RECORDED
    assert rec1.order_sent is False
    assert rec1.volume_lots == 0.0
    assert rec1.risk_usd == 0.0
    assert rec1.metadata["shadow_only"] is True
    assert rec1.metadata["order_sent"] is False

    rec2 = store.get_by_decision_id(r2_asset["decision_id"])
    assert rec2 is not None
    assert rec2.status == TraceStatus.DECISION_REJECTED
    assert rec2.rejection_reason == "daily_asset_limit_reached"
    store.close()


# ---------------------------------------------------------------------------
# 5. Config OFF por defecto y validación
# ---------------------------------------------------------------------------


def test_config_default_off_and_validation(tmp_path: Path) -> None:
    raw_cfg = json.loads(Path("config/settings.json").read_text(encoding="utf-8"))
    raw_cfg.pop("manual_bias_strict_shadow", None)
    default_cfg_path = tmp_path / "settings_default.json"
    default_cfg_path.write_text(json.dumps(raw_cfg), encoding="utf-8")

    app_cfg = load_config(str(default_cfg_path))
    assert app_cfg.trading_mode == "demo"
    assert app_cfg.manual_bias_strict_shadow.enabled is False
    assert app_cfg.manual_bias_strict_shadow.shadow_only is True
    validate_config(app_cfg)

    real_cfg = load_config("config/settings.json")
    assert real_cfg.manual_bias_strict_shadow.shadow_only is True
    validate_config(real_cfg)

    store = ProspectiveTraceStore(":memory:")
    svc_off = ManualBiasStrictShadowService(app_cfg.manual_bias_strict_shadow, trace_store=store)
    df = _bullish_pdl_sweep_ob_retest_df()
    assert (
        svc_off.evaluate_bar(
            symbol="XAUUSDm",
            closed_frame=df,
            signal_row=df.iloc[-1],
            market_context={"pdl": 100.00, "pdh": 105.00},
        )
        is None
    )
    assert store.list_traces() == []
    store.close()

    app_cfg.manual_bias_strict_shadow.shadow_only = False
    with pytest.raises(ValueError, match="shadow_only=True"):
        validate_config(app_cfg)
