from __future__ import annotations

import numpy as np
import pandas as pd


def build_dataframe(ohlcv: list[list[float]]) -> pd.DataFrame:
    columns = ["timestamp", "open", "high", "low", "close", "volume"]
    frame = pd.DataFrame(ohlcv, columns=columns)
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], unit="ms", utc=True)
    return frame


def ema(series: pd.Series, period: int) -> pd.Series:
    """EMA estándar usada por todos los detectores de tendencia."""
    return series.astype(float).ewm(span=period, adjust=False).mean()


def frame_atr(df: pd.DataFrame, period: int = 14, fallback_to_range: bool = False) -> float:
    """ATR de una vela/frame completa; usa columna atr_14 si existe."""
    if df is None or df.empty:
        return 0.0
    if "atr_14" in df.columns:
        val = float(df["atr_14"].iloc[-1])
        if np.isfinite(val) and val > 0:
            return val
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)
    tr = pd.concat(
        [(high - low), (high - close.shift()).abs(), (low - close.shift()).abs()], axis=1
    ).max(axis=1)
    val = float(tr.tail(period).mean())
    if np.isfinite(val) and val > 0:
        return val
    if fallback_to_range:
        return float((high.iloc[-1] - low.iloc[-1]) or 0.0)
    return 0.0


def calculate_adx(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """Calcula +DI, -DI y ADX para medir fuerza direccional vs mercado lateral."""
    high = df["high"]
    low = df["low"]
    close = df["close"]

    up_move = high.diff()
    down_move = -low.diff()
    plus_dm = pd.Series(np.where((up_move > down_move) & (up_move > 0), up_move, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down_move > up_move) & (down_move > 0), down_move, 0.0), index=df.index)

    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    atr = tr.rolling(period).mean()
    plus_di = 100 * (plus_dm.rolling(period).mean() / atr.replace(0, np.nan))
    minus_di = 100 * (minus_dm.rolling(period).mean() / atr.replace(0, np.nan))

    dx = (100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)).fillna(0)
    adx = dx.rolling(period).mean().fillna(0)

    df["plus_di"] = plus_di.fillna(0)
    df["minus_di"] = minus_di.fillna(0)
    df["adx"] = adx
    return df


def detect_candlestick_patterns(df: pd.DataFrame) -> pd.DataFrame:
    """Detecta patrones de velas (Pinbar/Rechazo, Envolvente, Doji)."""
    body = (df["close"] - df["open"]).abs()
    total_range = (df["high"] - df["low"]).replace(0, 1e-9)
    upper_wick = df["high"] - df[["open", "close"]].max(axis=1)
    lower_wick = df[["open", "close"]].min(axis=1) - df["low"]

    # Pinbar alcista (mecha inferior >= 60% del rango total, cuerpo pequeño)
    df["is_bullish_pinbar"] = (lower_wick / total_range >= 0.55) & (body / total_range <= 0.35)
    # Pinbar bajista (mecha superior >= 60% del rango total)
    df["is_bearish_pinbar"] = (upper_wick / total_range >= 0.55) & (body / total_range <= 0.35)

    # Envolvente alcista (vela verde que envuelve el cuerpo de la vela anterior roja)
    prev_close = df["close"].shift(1)
    prev_open = df["open"].shift(1)
    prev_is_red = prev_close < prev_open
    curr_is_green = df["close"] > df["open"]
    df["is_bullish_engulfing"] = (
        prev_is_red
        & curr_is_green
        & (df["open"] <= prev_close)
        & (df["close"] >= prev_open)
    )

    # Envolvente bajista
    prev_is_green = prev_close > prev_open
    curr_is_red = df["close"] < df["open"]
    df["is_bearish_engulfing"] = (
        prev_is_green
        & curr_is_red
        & (df["open"] >= prev_close)
        & (df["close"] <= prev_open)
    )

    return df


def classify_market_regime(df: pd.DataFrame) -> pd.DataFrame:
    """
    Clasifica el régimen de mercado en:
    - BULLISH: Precio > EMA20 > EMA50, ADX >= 20, +DI > -DI
    - BEARISH: Precio < EMA20 < EMA50, ADX >= 20, -DI > +DI
    - RANGING_NO_TRADE: ADX < 20, compresión de bandas o EMAs entrelazadas
    """
    is_bull = (
        (df["close"] > df["ema_20"])
        & (df["ema_20"] >= df["ema_50"])
        & (df["adx"] >= 19.0)
        & (df["plus_di"] >= df["minus_di"])
    )

    is_bear = (
        (df["close"] < df["ema_20"])
        & (df["ema_20"] <= df["ema_50"])
        & (df["adx"] >= 19.0)
        & (df["minus_di"] > df["plus_di"])
    )

    regime = pd.Series("RANGING_NO_TRADE", index=df.index)
    regime[is_bull] = "BULLISH"
    regime[is_bear] = "BEARISH"
    df["market_regime"] = regime
    return df


def detect_market_structure(df: pd.DataFrame) -> pd.DataFrame:
    """
    Detecta la Estructura de Mercado Institucional:
    - Higher Lows (HL) / Lower Highs (LH) para tendencias en escalera.
    - Break of Structure (BOS): Rompimiento del swing anterior con continuación.
    - Pullback de Tendencia: Entradas en el retroceso antes de la siguiente pierna.
    """
    high = df["high"]
    low = df["low"]

    recent_min_10 = low.shift(1).rolling(10).min().fillna(low)
    recent_max_10 = high.shift(1).rolling(10).max().fillna(high)

    df["is_higher_low"] = (low > recent_min_10) & (df["close"] >= df["open"]) & (df["close"] >= df["ema_20"])
    df["is_lower_high"] = (high < recent_max_10) & (df["close"] <= df["open"]) & (df["close"] <= df["ema_20"])
    df["is_bullish_bos"] = (df["close"] > recent_max_10) & (df["close"] > df["open"])
    df["is_bearish_bos"] = (df["close"] < recent_min_10) & (df["close"] < df["open"])
    df["is_pullback_long"] = df["is_higher_low"] & (df["close"] >= df["ema_20"])
    df["is_pullback_short"] = df["is_lower_high"] & (df["close"] <= df["ema_20"])

    return df


def candle_size_ratios(row: pd.Series, atr: float) -> tuple[float, float, float]:
    """Return body/range, body/ATR and range/ATR for a signal candle."""
    close = float(row["close"])
    body = abs(close - float(row.get("open", close)))
    span = max(0.0, float(row.get("high", close)) - float(row.get("low", close)))
    return (
        body / span if span > 0 else 0.0,
        body / atr if atr > 0 else 0.0,
        span / atr if atr > 0 else 0.0,
    )


def add_indicators(frame: pd.DataFrame) -> pd.DataFrame:
    df = frame.copy()
    df["ema_9"] = df["close"].ewm(span=9, adjust=False).mean()
    df["ema_20"] = df["close"].ewm(span=20, adjust=False).mean()
    df["ema_50"] = df["close"].ewm(span=50, adjust=False).mean()
    df["ema_100"] = df["close"].ewm(span=100, adjust=False).mean()
    df["ema_200"] = df["close"].ewm(span=200, adjust=False).mean()
    df["volume_ma_20"] = df["volume"].rolling(20).mean()
    df["volume_std_20"] = df["volume"].rolling(20).std()
    df["volume_ratio"] = (df["volume"] / df["volume_ma_20"].replace(0, np.nan)).fillna(1.0)
    df["volume_zscore"] = (
        (df["volume"] - df["volume_ma_20"]) / df["volume_std_20"].replace(0, np.nan)
    ).fillna(0.0)
    df["momentum_5"] = df["close"].pct_change(5)
    df["momentum_20"] = df["close"].pct_change(20)
    df["momentum_1"] = df["close"].pct_change(1)
    df["momentum_3"] = df["close"].pct_change(3)
    minute_return = df["close"].pct_change()
    for lag in range(1, 11):
        df[f"return_lag_{lag}"] = minute_return.shift(lag - 1)
    df["ema9_slope_3_pct"] = (df["ema_9"] / df["ema_9"].shift(3).replace(0, np.nan) - 1).fillna(0)
    df["ema20_slope_5_pct"] = (df["ema_20"] / df["ema_20"].shift(5).replace(0, np.nan) - 1).fillna(0)
    for window in (10, 20):
        rolling_high = df["high"].rolling(window).max()
        rolling_low = df["low"].rolling(window).min()
        df[f"range_position_{window}"] = (
            (df["close"] - rolling_low) / (rolling_high - rolling_low).replace(0, np.nan)
        ).fillna(0.5)
    df["realized_vol_10"] = minute_return.rolling(10).std().fillna(0)
    df["volume_trend_3"] = (df["volume_ratio"] - df["volume_ratio"].shift(3)).fillna(0)
    df["range_pct"] = ((df["high"] - df["low"]) / df["open"].replace(0, np.nan)).fillna(0)
    df["candle_body_pct"] = ((df["close"] - df["open"]).abs() / df["open"].replace(0, np.nan)).fillna(0)
    df["upper_wick_pct"] = (
        (df["high"] - df[["open", "close"]].max(axis=1)) / df["open"].replace(0, np.nan)
    ).fillna(0)
    df["lower_wick_pct"] = (
        (df[["open", "close"]].min(axis=1) - df["low"]) / df["open"].replace(0, np.nan)
    ).fillna(0)
    df["distance_from_ema20_pct"] = ((df["close"] - df["ema_20"]) / df["ema_20"].replace(0, np.nan)).fillna(0)
    df["distance_from_ema50_pct"] = ((df["close"] - df["ema_50"]) / df["ema_50"].replace(0, np.nan)).fillna(0)
    df["trend_strength_pct"] = ((df["ema_20"] - df["ema_200"]) / df["ema_200"].replace(0, np.nan)).fillna(0)
    df["breakout_high_20"] = df["high"].rolling(20).max().shift(1)
    df["breakout_low_20"] = df["low"].rolling(20).min().shift(1)
    df["breakout_high_50"] = df["high"].rolling(50).max().shift(1)
    df["breakout_low_50"] = df["low"].rolling(50).min().shift(1)

    typical_price = (df["high"] + df["low"] + df["close"]) / 3
    rolling_volume = df["volume"].rolling(20).sum().replace(0, np.nan)
    df["rolling_vwap_20"] = ((typical_price * df["volume"]).rolling(20).sum() / rolling_volume).fillna(df["close"])
    df["distance_from_vwap_pct"] = (
        (df["close"] - df["rolling_vwap_20"]) / df["rolling_vwap_20"].replace(0, np.nan)
    ).fillna(0)

    delta = df["close"].diff()
    gain = pd.Series(np.where(delta > 0, delta, 0.0), index=df.index)
    loss = pd.Series(np.where(delta < 0, -delta, 0.0), index=df.index)
    avg_gain = gain.rolling(14).mean()
    avg_loss = loss.rolling(14).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    rsi = rsi.where(avg_loss > 0, np.where(avg_gain > 0, 100.0, 50.0))
    df["rsi_14"] = rsi.fillna(50.0)

    ema_12 = df["close"].ewm(span=12, adjust=False).mean()
    ema_26 = df["close"].ewm(span=26, adjust=False).mean()
    df["macd"] = ema_12 - ema_26
    df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
    df["macd_hist"] = df["macd"] - df["macd_signal"]

    high_low = df["high"] - df["low"]
    high_close = (df["high"] - df["close"].shift()).abs()
    low_close = (df["low"] - df["close"].shift()).abs()
    true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    df["atr_14"] = true_range.rolling(14, min_periods=1).mean()
    body = (df["close"] - df["open"]).abs()
    safe_atr = df["atr_14"].where(df["atr_14"] > 0)
    df["body_to_range_ratio"] = (body / high_low.where(high_low > 0)).fillna(0.0)
    df["body_atr"] = (body / safe_atr).fillna(0.0)
    df["range_atr"] = (high_low.clip(lower=0) / safe_atr).fillna(0.0)
    df["dist_from_ema20_atr"] = ((df["close"] - df["ema_20"]).abs() / safe_atr).fillna(0.0)
    df["is_weak_candle"] = (df["body_to_range_ratio"] < 0.35) | (df["body_atr"] < 0.45)
    displacement = (
        (df["body_atr"] >= 1.2)
        & (df["body_to_range_ratio"] >= 0.60)
        & (df["volume_ratio"] >= 1.25)
        & (df["dist_from_ema20_atr"] <= 2.8)
    )
    df["is_bullish_displacement"] = displacement & (df["close"] > df["open"]) & (df["close"] > df["ema_20"])
    df["is_bearish_displacement"] = displacement & (df["close"] < df["open"]) & (df["close"] < df["ema_20"])

    df["atr_pct"] = (df["atr_14"] / df["close"].replace(0, np.nan)).fillna(0)
    df["atr_ratio_20"] = (
        df["atr_14"] / df["atr_14"].rolling(20).mean().replace(0, np.nan)
    ).fillna(1.0)

    df["bb_middle_20"] = df["close"].rolling(20).mean()
    df["bb_std_20"] = df["close"].rolling(20).std()
    df["bb_upper_20"] = df["bb_middle_20"] + (df["bb_std_20"] * 2)
    df["bb_lower_20"] = df["bb_middle_20"] - (df["bb_std_20"] * 2)
    df["bb_width_pct"] = (
        (df["bb_upper_20"] - df["bb_lower_20"]) / df["bb_middle_20"].replace(0, np.nan)
    ).fillna(0)

    # Proxies de Orderflow MT5 (Delta/CVD, Absorción institucional y Caza de Stops)
    bar_range = (df["high"] - df["low"]).replace(0, 1e-9)
    clv = ((df["close"] - df["low"]) - (df["high"] - df["close"])) / bar_range
    df["bar_delta_proxy"] = (clv * df["volume"]).fillna(0.0)
    df["cvd_20"] = df["bar_delta_proxy"].rolling(20).sum().fillna(0.0)
    df["cvd_slope_5"] = (df["cvd_20"] - df["cvd_20"].shift(5)).fillna(0.0)
    lower_wick_ratio = ((df[["open", "close"]].min(axis=1) - df["low"]) / bar_range).clip(0, 1)
    upper_wick_ratio = ((df["high"] - df[["open", "close"]].max(axis=1)) / bar_range).clip(0, 1)
    high_vol_effort = (df["volume_ratio"] >= 1.8) | (df["volume_zscore"] >= 1.8)
    df["is_bullish_absorption"] = high_vol_effort & (df["body_atr"] <= 0.45) & (lower_wick_ratio >= 0.45)
    df["is_bearish_absorption"] = high_vol_effort & (df["body_atr"] <= 0.45) & (upper_wick_ratio >= 0.45)
    df["is_bullish_stop_hunt"] = (
        (df["low"] < df["breakout_low_20"])
        & (df["close"] > df["breakout_low_20"])
        & (df["volume_ratio"] >= 1.5)
        & (lower_wick_ratio >= 0.40)
    ).fillna(False)
    df["is_bearish_stop_hunt"] = (
        (df["high"] > df["breakout_high_20"])
        & (df["close"] < df["breakout_high_20"])
        & (df["volume_ratio"] >= 1.5)
        & (upper_wick_ratio >= 0.40)
    ).fillna(False)

    # Añadir ADX, Patrones de velas, Estructura de Mercado y Clasificación de Régimen
    df = calculate_adx(df, period=14)
    df = detect_candlestick_patterns(df)
    df = detect_market_structure(df)
    df = classify_market_regime(df)

    return df
