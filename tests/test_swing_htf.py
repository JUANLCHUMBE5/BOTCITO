"""Tests para el detector swing HTF (H4 bias + gatillo H1)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from backend.signals.swing_htf import detect_swing_htf_setup


def _make_df(closes: list[float], start: float = 0.0) -> pd.DataFrame:
    closes = np.asarray(closes, dtype=float)
    opens = np.concatenate([[closes[0]], closes[:-1]])
    highs = np.maximum(opens, closes) + 0.05
    lows = np.minimum(opens, closes) - 0.05
    idx = pd.date_range("2026-01-01", periods=len(closes), freq="h")
    return pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes}, index=idx
    )


def _bull_h4(n: int = 60) -> pd.DataFrame:
    return _make_df([100.0 + i * 0.6 for i in range(n)])


def _bear_h4(n: int = 60) -> pd.DataFrame:
    return _make_df([200.0 - i * 0.6 for i in range(n)])


def _h1_pullback_reclaim(direction: str = "LONG") -> pd.DataFrame:
    """H1: rampa + retroceso que toca EMA20 + última vela recupera sobre EMA20."""
    n = 60
    if direction == "LONG":
        ramp = [100.0 + i * 0.25 for i in range(48)]
        # retroceso: 8 velas bajando ~0.35 para tocar ema20
        pull = [ramp[-1] - 0.35 * (i + 1) for i in range(8)]
        closes = ramp + pull
        # última vela: rebote que cierra sobre ema20
        closes[-1] = closes[-2] + 0.9
    else:
        ramp = [200.0 - i * 0.25 for i in range(48)]
        pull = [ramp[-1] + 0.35 * (i + 1) for i in range(8)]
        closes = ramp + pull
        closes[-1] = closes[-2] - 0.9
    return _make_df(closes)


def _row(price: float) -> pd.Series:
    return pd.Series({"close": price, "open": price, "high": price, "low": price})


def test_swing_long_pullback_reclaim():
    h4 = _bull_h4()
    h1 = _h1_pullback_reclaim("LONG")
    price = float(h1["close"].iloc[-1])
    setup = detect_swing_htf_setup(
        h4, h1, None, _row(price), {}, "EURUSDm", 0.001, price * 0.03
    )
    assert setup.valid, setup.reason
    assert setup.direction == "LONG"
    assert setup.setup_name == "swing_htf_long"
    assert setup.stop_loss_price < price < setup.take_profit_price
    risk = price - setup.stop_loss_price
    reward = setup.take_profit_price - price
    assert reward >= 2.9 * risk
    assert setup.score >= 86.0


def test_swing_short_pullback_reclaim():
    h4 = _bear_h4()
    h1 = _h1_pullback_reclaim("SHORT")
    price = float(h1["close"].iloc[-1])
    setup = detect_swing_htf_setup(
        h4, h1, None, _row(price), {}, "EURUSDm", 0.001, price * 0.03
    )
    assert setup.valid, setup.reason
    assert setup.direction == "SHORT"
    assert setup.setup_name == "swing_htf_short"
    risk = setup.stop_loss_price - price
    reward = price - setup.take_profit_price
    assert reward >= 2.9 * risk


def test_swing_rejects_without_h4():
    h1 = _h1_pullback_reclaim("LONG")
    setup = detect_swing_htf_setup(
        None, h1, None, _row(float(h1["close"].iloc[-1])), {}, "EURUSDm", 0.001, 1.0
    )
    assert not setup.valid


def test_swing_rejects_choppy_h4():
    # H4 lateral: ema20 ~ ema50, sin separación -> sin sesgo
    n = 60
    closes = [100.0 + (0.4 if i % 2 == 0 else -0.4) for i in range(n)]
    h4 = _make_df(closes)
    h1 = _h1_pullback_reclaim("LONG")
    price = float(h1["close"].iloc[-1])
    setup = detect_swing_htf_setup(
        h4, h1, None, _row(price), {}, "EURUSDm", 0.001, price * 0.03
    )
    assert not setup.valid


def test_swing_rejects_m15_contradiction():
    h4 = _bull_h4()
    h1 = _h1_pullback_reclaim("LONG")
    price = float(h1["close"].iloc[-1])
    ctx = {"trend_15m": "BEARISH"}
    setup = detect_swing_htf_setup(
        h4, h1, None, _row(price), ctx, "EURUSDm", 0.001, price * 0.03
    )
    assert not setup.valid
