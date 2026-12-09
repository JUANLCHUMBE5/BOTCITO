"""Independent multi-strategy signal generator for BOTXRP V3.0 (no dependency on ZBR)."""
from __future__ import annotations

from typing import Any, Mapping
import pandas as pd

from backend.signals.adaptive_router import EngineId
from backend.v3.contracts import MarketSnapshot, TradingSignal


def _col(df: pd.DataFrame, *names: str) -> pd.Series | None:
    for name in names:
        if name in df.columns:
            return pd.to_numeric(df[name], errors="coerce")
    return None


def _ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False).mean()


def _rsi(close: pd.Series, period: int = 14) -> float:
    if len(close) < period + 2:
        return 50.0
    delta = close.diff()
    gain = delta.clip(lower=0.0).rolling(period).mean()
    loss = (-delta.clip(upper=0.0)).rolling(period).mean()
    last_loss = float(loss.iloc[-1])
    if last_loss <= 1e-12:
        return 100.0 if float(gain.iloc[-1]) > 0 else 50.0
    rs = float(gain.iloc[-1]) / last_loss
    return float(100.0 - (100.0 / (1.0 + rs)))


def _atr(df: pd.DataFrame, period: int = 14) -> float:
    high = _col(df, "high", "High")
    low = _col(df, "low", "Low")
    close = _col(df, "close", "Close")
    if high is None or low is None or close is None or len(df) < 3:
        return 0.0
    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    val = tr.rolling(min(period, len(tr))).mean().iloc[-1]
    return float(val) if pd.notna(val) else 0.0


def generate_independent_v3_signals(
    snapshot: MarketSnapshot,
    frames: Mapping[str, pd.DataFrame] | None,
    bar_timestamp_utc: str,
) -> list[TradingSignal]:
    """Generate independent TF, MB, TR, Scalping, and SMC/ICT signals from real OHLCV frames.

    Never depends on INTRADAY_ZBR signals; uses only causal closed-bar OHLCV data up to `bar_timestamp_utc`.
    """
    if not frames or not bar_timestamp_utc:
        return []

    m5 = frames.get("M5")
    if m5 is None or len(m5) < 25:
        m5 = frames.get("M15")
    if m5 is None or len(m5) < 25:
        for df_cand in frames.values():
            if isinstance(df_cand, pd.DataFrame) and len(df_cand) >= 25:
                m5 = df_cand
                break
    if m5 is None or len(m5) < 25:
        return []

    if "timestamp" in m5.columns:
        try:
            last_ts = pd.to_datetime(m5["timestamp"].iloc[-1], utc=True)
            bar_ts = pd.to_datetime(bar_timestamp_utc, utc=True)
            if pd.notna(last_ts) and pd.notna(bar_ts) and last_ts > bar_ts:
                return []
        except Exception:
            pass

    close = _col(m5, "close", "Close")
    high = _col(m5, "high", "High")
    low = _col(m5, "low", "Low")
    if close is None or high is None or low is None:
        return []

    price = float(close.iloc[-1])
    if price <= 0:
        return []

    atr = _atr(m5, 14) or max(snapshot.h1_atr * 0.35, price * 0.001)
    ema20 = _ema(close, 20)
    ema50 = _ema(close, 50) if len(close) >= 50 else _ema(close, 30)
    e20_now = float(ema20.iloc[-1])
    e50_now = float(ema50.iloc[-1])
    rsi_now = _rsi(close, 14)
    prev_high_20 = float(high.iloc[-21:-1].max())
    prev_low_20 = float(low.iloc[-21:-1].min())
    bar_high = float(high.iloc[-1])
    bar_low = float(low.iloc[-1])
    bar_range = max(bar_high - bar_low, 1e-9)

    signals: list[TradingSignal] = []

    # 1. Trend Following (EMA20 vs EMA50 alignment + H1 ADX trend regime)
    if snapshot.h1_adx >= 20.0 and e20_now != e50_now:
        tf_dir = "LONG" if e20_now > e50_now and price >= e20_now * 0.999 else (
            "SHORT" if e20_now < e50_now and price <= e20_now * 1.001 else ""
        )
        if tf_dir:
            score = min(95.0, 68.0 + max(0.0, snapshot.h1_adx - 20.0) * 0.8)
            signals.append(
                TradingSignal(
                    signal_id=f"tf-{snapshot.symbol}-{bar_timestamp_utc}",
                    engine=EngineId.TREND_FOLLOWING,
                    symbol=snapshot.symbol,
                    direction=tf_dir,
                    score=round(score, 2),
                    entry_price=price,
                    sl_distance=round(atr * 1.5, 6),
                    tp_distance=round(atr * 3.5, 6),
                    as_of_utc=bar_timestamp_utc,
                    metadata={"source": "independent_ohlcv", "adx": snapshot.h1_adx},
                )
            )

    # 2. Momentum Breakout (20-bar Donchian breakout + ATR expansion)
    if price > prev_high_20 and bar_range >= atr * 0.8:
        signals.append(
            TradingSignal(
                signal_id=f"mb-{snapshot.symbol}-{bar_timestamp_utc}",
                engine=EngineId.MOMENTUM_BREAKOUT,
                symbol=snapshot.symbol,
                direction="LONG",
                score=78.0,
                entry_price=price,
                sl_distance=round(atr * 1.3, 6),
                tp_distance=round(atr * 2.8, 6),
                as_of_utc=bar_timestamp_utc,
                metadata={"source": "independent_ohlcv", "breakout": "high_20"},
            )
        )
    elif price < prev_low_20 and bar_range >= atr * 0.8:
        signals.append(
            TradingSignal(
                signal_id=f"mb-{snapshot.symbol}-{bar_timestamp_utc}",
                engine=EngineId.MOMENTUM_BREAKOUT,
                symbol=snapshot.symbol,
                direction="SHORT",
                score=78.0,
                entry_price=price,
                sl_distance=round(atr * 1.3, 6),
                tp_distance=round(atr * 2.8, 6),
                as_of_utc=bar_timestamp_utc,
                metadata={"source": "independent_ohlcv", "breakout": "low_20"},
            )
        )

    # 3. Trend Reversal (RSI extreme + rejection wick at swing)
    if rsi_now <= 32.0 and price > bar_low + bar_range * 0.45:
        signals.append(
            TradingSignal(
                signal_id=f"tr-{snapshot.symbol}-{bar_timestamp_utc}",
                engine=EngineId.TREND_REVERSAL,
                symbol=snapshot.symbol,
                direction="LONG",
                score=74.0,
                entry_price=price,
                sl_distance=round(atr * 1.2, 6),
                tp_distance=round(atr * 2.4, 6),
                as_of_utc=bar_timestamp_utc,
                metadata={"source": "independent_ohlcv", "rsi": round(rsi_now, 2)},
            )
        )
    elif rsi_now >= 68.0 and price < bar_high - bar_range * 0.45:
        signals.append(
            TradingSignal(
                signal_id=f"tr-{snapshot.symbol}-{bar_timestamp_utc}",
                engine=EngineId.TREND_REVERSAL,
                symbol=snapshot.symbol,
                direction="SHORT",
                score=74.0,
                entry_price=price,
                sl_distance=round(atr * 1.2, 6),
                tp_distance=round(atr * 2.4, 6),
                as_of_utc=bar_timestamp_utc,
                metadata={"source": "independent_ohlcv", "rsi": round(rsi_now, 2)},
            )
        )

    # 4. Scalping (tight spread + short-term EMA slope)
    spread_ok = snapshot.spread_pct <= max(snapshot.spread_median_pct * 2.0, 0.002)
    if spread_ok and len(close) >= 5:
        slope = float(ema20.iloc[-1] - ema20.iloc[-4])
        if abs(slope) > atr * 0.05:
            sc_dir = "LONG" if slope > 0 else "SHORT"
            signals.append(
                TradingSignal(
                    signal_id=f"sc-{snapshot.symbol}-{bar_timestamp_utc}",
                    engine=EngineId.SCALPING,
                    symbol=snapshot.symbol,
                    direction=sc_dir,
                    score=71.0,
                    entry_price=price,
                    sl_distance=round(atr * 0.9, 6),
                    tp_distance=round(atr * 1.6, 6),
                    as_of_utc=bar_timestamp_utc,
                    metadata={"source": "independent_ohlcv", "spread_ok": True},
                )
            )

    # 5. SMC/ICT (3-bar Fair Value Gap imbalance detection)
    if len(m5) >= 5:
        h_2 = float(high.iloc[-3])
        l_2 = float(low.iloc[-3])
        h_0 = float(high.iloc[-1])
        l_0 = float(low.iloc[-1])
        if l_0 > h_2:
            signals.append(
                TradingSignal(
                    signal_id=f"smc-{snapshot.symbol}-{bar_timestamp_utc}",
                    engine="smc_ict",
                    symbol=snapshot.symbol,
                    direction="LONG",
                    score=76.0,
                    entry_price=price,
                    sl_distance=round(atr * 1.2, 6),
                    tp_distance=round(atr * 2.8, 6),
                    as_of_utc=bar_timestamp_utc,
                    metadata={"source": "independent_ohlcv", "pattern": "bullish_fvg"},
                )
            )
        elif h_0 < l_2:
            signals.append(
                TradingSignal(
                    signal_id=f"smc-{snapshot.symbol}-{bar_timestamp_utc}",
                    engine="smc_ict",
                    symbol=snapshot.symbol,
                    direction="SHORT",
                    score=76.0,
                    entry_price=price,
                    sl_distance=round(atr * 1.2, 6),
                    tp_distance=round(atr * 2.8, 6),
                    as_of_utc=bar_timestamp_utc,
                    metadata={"source": "independent_ohlcv", "pattern": "bearish_fvg"},
                )
            )

    return signals
