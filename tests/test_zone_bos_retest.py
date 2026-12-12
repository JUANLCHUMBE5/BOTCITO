from __future__ import annotations

import logging
import pandas as pd
import pytest

from backend.markets.metals.strategy import GoldMarketStrategy
from backend.services.market_entries import evaluate_market_entry
from backend.signals.institutional_tracker import InstitutionalSetupTracker
from backend.signals.zone_bos_retest import detect_zone_bos_retest_setup, is_m5_accumulating


def _make_df(bars: list[tuple[float, float, float, float]], atr: float = 2.0) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "timestamp": pd.date_range("2026-10-01T15:00:00Z", periods=len(bars), freq="5min"),
            "open": [b[0] for b in bars],
            "high": [b[1] for b in bars],
            "low": [b[2] for b in bars],
            "close": [b[3] for b in bars],
            "atr_14": atr,
            "volume": 100.0,
        }
    )


def test_m5_accumulation_vetoes_entry() -> None:
    # 5 velas alternando color con cuerpos débiles en rango estrecho
    bars = [
        (3999.0, 4000.2, 3998.8, 3999.2),
        (3999.2, 4000.1, 3998.9, 3999.0),
        (3999.0, 4000.3, 3998.7, 3999.3),
        (3999.3, 4000.1, 3998.8, 3999.1),
        (3999.1, 4000.2, 3998.9, 3999.3),
        (3999.3, 4000.0, 3998.9, 3999.0),
    ]
    m5 = _make_df(bars, atr=3.0)
    accum, reason = is_m5_accumulating(m5)
    assert accum is True
    assert "acumulación" in reason or "indecisión" in reason


def test_zone_bos_retest_short_1_to_3_on_gold() -> None:
    # Estructura previa en zona 4000 (prior_low = 3994.0), luego BOS bajista debajo de 3994,
    # retroceso a 3994 y vela de confirmación bajista.
    prior = [(3996.0, 4000.5, 3994.0, 3997.0)] * 9
    bos = [
        (3997.0, 3998.0, 3992.0, 3992.5),  # BOS bajista < 3994
        (3992.5, 3993.0, 3990.0, 3990.5),
        (3990.5, 3993.2, 3990.2, 3993.0),
        (3993.0, 3994.5, 3991.5, 3992.0),
    ]
    confirm = [(3994.2, 3994.6, 3990.8, 3991.2)]  # retroceso a ~3994 + rechazo bajista fuerte
    m5 = _make_df(prior + bos + confirm, atr=2.5)
    row = m5.iloc[-1]
    setup = detect_zone_bos_retest_setup(
        h1=None,
        m15=None,
        m5=m5,
        row=row,
        context={"previous_day_high": 4000.0},
        symbol="XAUUSDm",
        minimum_stop=2.0,
        max_stop_distance=32.0,
    )
    assert setup.valid is True
    assert setup.direction == "SHORT"
    assert setup.setup_name == "zone_bos_retest_m5_short"
    risk = setup.stop_loss_price - float(row["close"])
    reward = float(row["close"]) - setup.take_profit_price
    assert risk >= 2.0
    assert reward == pytest.approx(3.0 * risk, rel=1e-6)


def test_zone_bos_retest_long_1_to_3_on_eurusd() -> None:
    # Estructura previa sobre soporte 1.0800 (prior_high = 1.0815), BOS alcista > 1.0815,
    # retroceso a 1.0815 y confirmación alcista.
    prior = [(1.0805, 1.0815, 1.0800, 1.0810)] * 9
    bos = [
        (1.0810, 1.0824, 1.0809, 1.0822),  # BOS alcista > 1.0815
        (1.0822, 1.0828, 1.0820, 1.0826),
        (1.0826, 1.0827, 1.0816, 1.0818),
        (1.0818, 1.0821, 1.0814, 1.0819),
    ]
    confirm = [(1.0816, 1.0828, 1.0814, 1.0826)]
    m5 = _make_df(prior + bos + confirm, atr=0.0008)
    row = m5.iloc[-1]
    setup = detect_zone_bos_retest_setup(
        h1=None,
        m15=None,
        m5=m5,
        row=row,
        context={"previous_day_low": 1.0800},
        symbol="EURUSDm",
        minimum_stop=0.0015,
        max_stop_distance=0.012,
    )
    assert setup.valid is True
    assert setup.direction == "LONG"
    risk = float(row["close"]) - setup.stop_loss_price
    reward = setup.take_profit_price - float(row["close"])
    assert risk >= 0.0015
    assert reward == pytest.approx(3.0 * risk, rel=1e-6)


def test_evaluate_market_entry_zone_bos_retest_is_exclusive() -> None:
    # Sin confirmación M5/M15 debe devolver HOLD (no caer a SMC/modular)
    bars = [
        (3999.0, 4000.2, 3998.8, 3999.2),
        (3999.2, 4000.1, 3998.9, 3999.0),
        (3999.0, 4000.3, 3998.7, 3999.3),
        (3999.3, 4000.1, 3998.8, 3999.1),
        (3999.1, 4000.2, 3998.9, 3999.3),
        (3999.3, 4000.0, 3998.9, 3999.0),
    ]
    m5 = _make_df(bars, atr=3.0)
    action, setup_name, decision = evaluate_market_entry(
        GoldMarketStrategy("XAUUSDm"),
        InstitutionalSetupTracker("XAUUSDm"),
        m5,
        m5.iloc[-1],
        {},
        {"5m": m5},
        None,
        logging.getLogger("test-zbr"),
        strategy_mode="zone_bos_retest",
    )
    assert action == "HOLD"
    assert setup_name == ""
    assert not decision.approved


def test_evaluate_market_entry_adaptive_allows_non_zbr_evaluation() -> None:
    bars = [
        (3999.0, 4000.2, 3998.8, 3999.2),
        (3999.2, 4000.1, 3998.9, 3999.0),
        (3999.0, 4000.3, 3998.7, 3999.3),
        (3999.3, 4000.1, 3998.8, 3999.1),
        (3999.1, 4000.2, 3998.9, 3999.3),
        (3999.3, 4000.0, 3998.9, 3999.0),
    ]
    m5 = _make_df(bars, atr=3.0)
    action, setup_name, decision = evaluate_market_entry(
        GoldMarketStrategy("XAUUSDm"),
        InstitutionalSetupTracker("XAUUSDm"),
        m5,
        m5.iloc[-1],
        {"market_regime": "STRONG_TREND_BULLISH"},
        {"5m": m5},
        None,
        logging.getLogger("test-adaptive"),
        strategy_mode="modular",
    )
    assert action == "HOLD"
    assert setup_name != "zone_bos_retest"
    assert not decision.approved
