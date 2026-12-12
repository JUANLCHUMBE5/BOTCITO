"""Tests para el detector de capitulación/momentum breakout."""

from __future__ import annotations

import numpy as np
import pandas as pd

from backend.signals.capitulation import detect_capitulation_setup


def _make_m15(closes: list[float], volumes: list[float] | None = None) -> pd.DataFrame:
    closes = np.asarray(closes, dtype=float)
    n = len(closes)
    opens = np.concatenate([[closes[0]], closes[:-1]])
    # rangos pequeños y regulares para ATR estable
    highs = np.maximum(opens, closes) + 0.10
    lows = np.minimum(opens, closes) - 0.10
    if volumes is None:
        volumes = [100.0] * n
    idx = pd.date_range("2026-01-01", periods=n, freq="15min")
    return pd.DataFrame(
        {
            "open": opens, "high": highs, "low": lows,
            "close": closes, "volume": volumes,
        },
        index=idx,
    )


def _crash_m15(direction: str = "SHORT") -> pd.DataFrame:
    """M15: rango lateral + capitulación de 4 velas aceleradas con volumen."""
    n = 40
    calm = [100.0 + (i % 3) * 0.2 - 0.2 for i in range(n - 4)]
    vols = [100.0] * (n - 4)
    if direction == "SHORT":
        drops = [0.8, 1.1, 1.4, 1.8]
    else:
        drops = [-0.8, -1.1, -1.4, -1.8]
    closes = list(calm)
    volumes = list(vols)
    price = closes[-1]
    for i, d in enumerate(drops):
        price = price - d if direction == "SHORT" else price - d
        closes.append(price)
        volumes.append(150.0 + i * 60.0)
    df = _make_m15(closes, volumes)
    # vela de señal: cuerpo grande en la dirección del crack
    last_close = closes[-1]
    prev_close = closes[-2]
    if direction == "SHORT":
        df.iloc[-1] = {
            "open": prev_close + 0.1, "high": prev_close + 0.3,
            "low": last_close - 0.2, "close": last_close, "volume": 330.0,
        }
    else:
        df.iloc[-1] = {
            "open": prev_close - 0.1, "high": last_close + 0.2,
            "low": prev_close - 0.3, "close": last_close, "volume": 330.0,
        }
    return df


def _row(price: float) -> pd.Series:
    return pd.Series({"close": price, "open": price, "high": price, "low": price})


def test_capitulation_short_crash():
    m15 = _crash_m15("SHORT")
    price = float(m15["close"].iloc[-1])
    ctx = {"trend_4h": "BEARISH", "trend_1h": "BEARISH"}
    setup = detect_capitulation_setup(
        m15, None, None, _row(price), ctx, "XAUUSDm", 0.5, price * 0.03
    )
    assert setup.valid, setup.reason
    assert setup.direction == "SHORT"
    assert "capitulation" in setup.setup_name or "momentum" in setup.setup_name
    risk = setup.stop_loss_price - price
    reward = price - setup.take_profit_price
    assert reward >= 1.9 * risk


def test_capitulation_long_rally():
    m15 = _crash_m15("LONG")
    price = float(m15["close"].iloc[-1])
    ctx = {"trend_4h": "BULLISH", "trend_1h": "BULLISH"}
    setup = detect_capitulation_setup(
        m15, None, None, _row(price), ctx, "EURUSDm", 0.0005, price * 0.03
    )
    assert setup.valid, setup.reason
    assert setup.direction == "LONG"


def test_capitulation_rejects_no_volume():
    m15 = _crash_m15("SHORT")
    m15["volume"] = 100.0  # volumen normal -> no hay capitulación
    m15.loc[m15.index[-1], "volume"] = 100.0
    price = float(m15["close"].iloc[-1])
    ctx = {}
    setup = detect_capitulation_setup(
        m15, None, None, _row(price), ctx, "XAUUSDm", 0.5, price * 0.03
    )
    assert not setup.valid


def test_capitulation_rejects_small_candle():
    # mercado tranquilo: velas pequeñas, sin ruptura
    n = 40
    closes = [100.0 + (i % 2) * 0.1 for i in range(n)]
    m15 = _make_m15(closes)
    price = float(m15["close"].iloc[-1])
    setup = detect_capitulation_setup(
        m15, None, None, _row(price), {}, "EURUSDm", 0.0005, price * 0.03
    )
    assert not setup.valid


def test_capitulation_requires_m15():
    setup = detect_capitulation_setup(
        None, None, None, _row(1.1), {}, "EURUSDm", 0.0005, 0.02
    )
    assert not setup.valid
