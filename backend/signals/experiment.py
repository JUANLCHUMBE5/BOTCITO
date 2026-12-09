from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any
import pandas as pd


EXPERIMENT_SETUPS = {
    "ema_cross",
    "breakout",
    "pullback_rejection",
    "rsi_reversal",
    "macd_momentum",
    "trend_continuation",
    "mean_reversion",
    "candle_impulse",
    "swing_reversal",
    "range_scalp_m1",
    "liquidity_sweep_reversal",
}


@dataclass(frozen=True)
class ExperimentSignal:
    setup: str
    direction: str
    score: float
    reason: str


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def detect_experiment_signals(
    frame: pd.DataFrame,
    row: pd.Series,
    market_context: dict[str, Any] | None,
    enabled_setups: list[str],
) -> list[ExperimentSignal]:
    """Detecta familias de entradas sin aplicar el motor normal de vetos/scoring."""
    if len(frame) < 3:
        return []
    enabled = set(enabled_setups) & EXPERIMENT_SETUPS
    context = market_context or {}
    previous = frame.iloc[-2]
    close = float(row["close"])
    open_price = float(row["open"])
    rsi = float(row["rsi_14"])
    distance = float(row["distance_from_ema20_pct"])
    momentum = float(row["momentum_5"])
    candle_bullish = close > open_price
    candle_bearish = close < open_price
    body_pct = float(row.get("candle_body_pct", 0.0))
    atr_pct = float(row.get("atr_pct", 0.0))
    impulse_floor = max(atr_pct * 0.6, 0.0004)
    confirmation_floor = max(atr_pct * 0.25, 0.00015)
    trend_15m_long = bool(context.get("trend_15m_aligned", False))
    trend_15m_short = bool(context.get("trend_15m_bearish", False))
    trend_1h_long = bool(context.get("trend_1h_aligned", False))
    trend_1h_short = bool(context.get("trend_1h_bearish", False))
    volume_ratio = float(row.get("volume_ratio", 1.0))
    is_strong_volume = volume_ratio >= 1.15 or body_pct >= impulse_floor * 1.2
    long_context_ok = (not trend_15m_short and not (trend_1h_short and not trend_15m_long)) or is_strong_volume
    short_context_ok = (not trend_15m_long and not (trend_1h_long and not trend_15m_short)) or is_strong_volume
    recent = frame.iloc[-3:-1]
    bullish_pullback_seen = any(
        float(item["close"]) < float(item["open"])
        for _, item in recent.iterrows()
    )
    bearish_pullback_seen = any(
        float(item["close"]) > float(item["open"])
        for _, item in recent.iterrows()
    )
    signals: list[ExperimentSignal] = []

    def add(setup: str, direction: str, score: float, reason: str) -> None:
        if setup not in enabled:
            return
        key = (setup, direction)
        if any((signal.setup, signal.direction) == key for signal in signals):
            return
        signals.append(ExperimentSignal(setup, direction, score, reason))

    # Scalping de rango exclusivamente con velas M1 cerradas. Los límites se
    # calculan sin incluir la vela actual para evitar reconocer el soporte o la
    # resistencia usando información posterior al momento de entrada.
    if "range_scalp_m1" in enabled and len(frame) >= 14:
        reference = frame.iloc[-13:-1]
        support = float(reference["low"].min())
        resistance = float(reference["high"].max())
        range_width_pct = (resistance - support) / max(abs(close), 1e-9)
        range_width_atr = range_width_pct / max(atr_pct, 1e-9)
        touch_band_price = max(
            (resistance - support) * 0.16,
            close * atr_pct * 0.45,
        )
        support_touches = int(
            (reference["low"].astype(float) <= support + touch_band_price).sum()
        )
        resistance_touches = int(
            (reference["high"].astype(float) >= resistance - touch_band_price).sum()
        )
        candle_range = max(float(row["high"]) - float(row["low"]), 1e-9)
        close_location = (close - float(row["low"])) / candle_range
        fast_long = close > float(previous["close"])
        fast_short = close < float(previous["close"])
        established_range = bool(
            2.0 <= range_width_atr <= 12.0
            and support_touches >= 2
            and resistance_touches >= 2
        )
        volume_ok = float(row.get("volume_ratio", 1.0)) >= 0.80
        meaningful_body = body_pct >= atr_pct * 0.25
        support_rejection = bool(
            established_range
            and float(row["low"]) <= support + touch_band_price
            and close > support
            and candle_bullish
            and fast_long
            and close_location >= 0.65
            and meaningful_body
            and volume_ok
        )
        resistance_rejection = bool(
            established_range
            and float(row["high"]) >= resistance - touch_band_price
            and close < resistance
            and candle_bearish
            and fast_short
            and close_location <= 0.35
            and meaningful_body
            and volume_ok
        )
        if support_rejection:
            add(
                "range_scalp_m1",
                "LONG",
                70.0,
                f"rebote M1 confirmado en soporte {support:.5f}",
            )
        if resistance_rejection:
            add(
                "range_scalp_m1",
                "SHORT",
                70.0,
                f"rechazo M1 confirmado en resistencia {resistance:.5f}",
            )

    if "ema_cross" in enabled:
        if (
            float(previous["ema_9"]) <= float(previous["ema_20"])
            and float(row["ema_9"]) > float(row["ema_20"])
            and candle_bullish
            and momentum > 0
            and long_context_ok
        ):
            add("ema_cross", "LONG", 62.0, "cruce EMA9 sobre EMA20")
        if (
            float(previous["ema_9"]) >= float(previous["ema_20"])
            and float(row["ema_9"]) < float(row["ema_20"])
            and candle_bearish
            and momentum < 0
            and short_context_ok
        ):
            add("ema_cross", "SHORT", 62.0, "cruce EMA9 bajo EMA20")

    if "breakout" in enabled:
        high_20 = row.get("breakout_high_20")
        low_20 = row.get("breakout_low_20")
        upper_wick = float(row.get("upper_wick_pct", 0.0))
        lower_wick = float(row.get("lower_wick_pct", 0.0))
        not_overextended_long = rsi <= 76 and distance <= 0.008 and upper_wick <= max(body_pct * 1.2, 0.0003)
        not_overextended_short = rsi >= 24 and distance >= -0.008 and lower_wick <= max(body_pct * 1.2, 0.0003)
        if (
            _finite(high_20)
            and close > float(high_20)
            and candle_bullish
            and momentum > 0
            and long_context_ok
            and not_overextended_long
        ):
            add("breakout", "LONG", 66.0, "ruptura del máximo de 20 velas")
        if (
            _finite(low_20)
            and close < float(low_20)
            and candle_bearish
            and momentum < 0
            and short_context_ok
            and not_overextended_short
        ):
            add("breakout", "SHORT", 66.0, "ruptura del mínimo de 20 velas")

    near_ema = abs(distance) <= 0.004
    if near_ema:
        long_pullback_aligned = bool(
            not context.get("trend_15m_bearish", False)
            and (
                context.get("trend_15m_aligned", False)
                or context.get("trend_1h_aligned", False)
            )
            and momentum > 0
        )
        short_pullback_aligned = bool(
            not context.get("trend_15m_aligned", False)
            and (
                context.get("trend_15m_bearish", False)
                or context.get("trend_1h_bearish", False)
            )
            and momentum < 0
        )
        if long_pullback_aligned and (
            bool(row.get("is_bullish_pinbar", False))
            or bool(row.get("is_bullish_engulfing", False))
        ):
            add("pullback_rejection", "LONG", 64.0, "rechazo alcista cerca de EMA20")
        if short_pullback_aligned and (
            bool(row.get("is_bearish_pinbar", False))
            or bool(row.get("is_bearish_engulfing", False))
        ):
            add("pullback_rejection", "SHORT", 64.0, "rechazo bajista cerca de EMA20")

    if rsi <= 35 and candle_bullish and momentum > 0 and long_context_ok:
        add("rsi_reversal", "LONG", 58.0, "RSI bajo con vela de recuperación")
    if rsi >= 65 and candle_bearish and momentum < 0 and short_context_ok:
        add("rsi_reversal", "SHORT", 58.0, "RSI alto con vela de rechazo")

    # Giro confirmado sin esperar a que RSI/MACD, que son indicadores rezagados,
    # alcancen un extremo. El pivote siempre pertenece a una vela ya cerrada y la
    # vela actual debe romper su extremo opuesto; así evitamos marcar el mínimo o
    # máximo retrospectivamente y entrar antes de que exista confirmación real.
    if "swing_reversal" in enabled and len(frame) >= 7:
        pivot = frame.iloc[-2]
        pivot_reference = frame.iloc[-7:-2]
        pivot_is_low = float(pivot["low"]) <= float(pivot_reference["low"].min())
        pivot_is_high = float(pivot["high"]) >= float(pivot_reference["high"].max())
        fast_momentum = close - float(previous["close"])
        if (
            pivot_is_low
            and candle_bullish
            and fast_momentum > 0
            and close > float(pivot["high"])
            and long_context_ok
        ):
            add(
                "swing_reversal",
                "LONG",
                63.0,
                "mínimo local confirmado y ruptura del máximo de la vela pivote",
            )
        if (
            pivot_is_high
            and candle_bearish
            and fast_momentum < 0
            and close < float(pivot["low"])
            and short_context_ok
        ):
            add(
                "swing_reversal",
                "SHORT",
                63.0,
                "máximo local confirmado y ruptura del mínimo de la vela pivote",
            )

    if "liquidity_sweep_reversal" in enabled:
        bullish_sources = [
            name
            for name, active in (
                ("PDL", context.get("pdl_sweep_bullish", False) and context.get("near_pdl", False)),
                ("SFP_M15", context.get("sfp_15m_bullish", False)),
                ("SFP_H1", context.get("sfp_1h_bullish", False)),
                ("SFP_H4", context.get("sfp_4h_bullish", False)),
            )
            if active
        ]
        bearish_sources = [
            name
            for name, active in (
                ("PDH", context.get("pdh_sweep_bearish", False) and context.get("near_pdh", False)),
                ("SFP_M15", context.get("sfp_15m_bearish", False)),
                ("SFP_H1", context.get("sfp_1h_bearish", False)),
                ("SFP_H4", context.get("sfp_4h_bearish", False)),
            )
            if active
        ]
        # A confirmed liquidity sweep is allowed to propose a counter-trend
        # reversal. The confluence layer still requires a structural M5 close,
        # so touching the higher-timeframe zone alone never opens a trade.
        if bullish_sources and candle_bullish and momentum > 0:
            add(
                "liquidity_sweep_reversal",
                "LONG",
                70.0,
                f"barrido HTF ({'+'.join(bullish_sources)}) con reacción M1",
            )
        if bearish_sources and candle_bearish and momentum < 0:
            add(
                "liquidity_sweep_reversal",
                "SHORT",
                70.0,
                f"barrido HTF ({'+'.join(bearish_sources)}) con reacción M1",
            )

    if (
        float(previous["macd"]) <= float(previous["macd_signal"])
        and float(row["macd"]) > float(row["macd_signal"])
        and candle_bullish
        and momentum > 0
        and long_context_ok
    ):
        add("macd_momentum", "LONG", 60.0, "cruce MACD alcista")
    if (
        float(previous["macd"]) >= float(previous["macd_signal"])
        and float(row["macd"]) < float(row["macd_signal"])
        and candle_bearish
        and momentum < 0
        and short_context_ok
    ):
        add("macd_momentum", "SHORT", 60.0, "cruce MACD bajista")

    if (
        trend_15m_long
        and close > float(row["ema_20"])
        and momentum > 0
        and candle_bullish
        and body_pct >= confirmation_floor
        and bullish_pullback_seen
    ):
        add("trend_continuation", "LONG", 68.0, "continuación a favor de tendencia 15m")
    if (
        trend_15m_short
        and close < float(row["ema_20"])
        and momentum < 0
        and candle_bearish
        and body_pct >= confirmation_floor
        and bearish_pullback_seen
    ):
        add("trend_continuation", "SHORT", 68.0, "continuación bajista de tendencia 15m")

    if distance <= -0.006 and candle_bullish and momentum > 0 and long_context_ok:
        add("mean_reversion", "LONG", 55.0, "retorno hacia EMA20 desde extensión bajista")
    if distance >= 0.006 and candle_bearish and momentum < 0 and short_context_ok:
        add("mean_reversion", "SHORT", 55.0, "retorno hacia EMA20 desde extensión alcista")

    if body_pct >= impulse_floor:
        direction = "LONG" if close > open_price else "SHORT"
        direction_ok = (
            direction == "LONG" and momentum > 0 and long_context_ok
        ) or (
            direction == "SHORT" and momentum < 0 and short_context_ok
        )
        if direction_ok:
            add("candle_impulse", direction, 50.0, "impulso confirmado por contexto y momentum")

    setup_order = {name: index for index, name in enumerate(enabled_setups)}
    return sorted(signals, key=lambda item: (setup_order.get(item.setup, 999), item.direction))


def choose_experiment_signal(
    signals: list[ExperimentSignal],
    rotation_index: int,
) -> ExperimentSignal | None:
    if not signals:
        return None
    return signals[rotation_index % len(signals)]
