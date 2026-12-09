from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Protocol, Sequence
import pandas as pd


class SignalLike(Protocol):
    setup: str
    direction: str
    score: float
    reason: str


SETUP_FAMILY = {
    "breakout": "structure",
    "pullback_rejection": "structure",
    "trend_continuation": "trend",
    "ema_cross": "momentum",
    "macd_momentum": "momentum",
    "candle_impulse": "price_action",
    "rsi_reversal": "reversal",
    "mean_reversion": "reversal",
    "swing_reversal": "reversal",
    "range_scalp_m1": "range",
    "liquidity_sweep_reversal": "liquidity_sweep",
}


@dataclass(frozen=True)
class ConfluenceResult:
    approved: bool
    setup: str
    direction: str
    score: float
    reason: str
    confirmations: tuple[str, ...]
    confirmation_groups: tuple[str, ...]
    candidate_setups: tuple[str, ...]


def _number(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def _direction_matches(direction: str, bullish: bool, bearish: bool) -> bool:
    return bullish if direction == "LONG" else bearish


def _evaluate_candidate(
    signal: SignalLike,
    row: pd.Series,
    context: dict[str, Any],
    minimum_confirmation_groups: int,
    minimum_body_atr_ratio: float,
    breakout_penetration_atr_ratio: float,
    minimum_volume_ratio: float,
    exceptional_body_atr_ratio: float,
    exceptional_volume_ratio: float,
    exceptional_requires_both_higher_timeframes: bool,
    require_htf_ltf_confirmation: bool,
    candidate_setups: tuple[str, ...],
) -> ConfluenceResult:
    direction = signal.direction.upper()
    close = _number(row.get("close"))
    open_price = _number(row.get("open"), close)
    atr_pct = max(_number(row.get("atr_pct")), 1e-9)
    body_pct = _number(row.get("candle_body_pct"))
    range_pct = _number(row.get("range_pct"))
    momentum = _number(row.get("momentum_5"))
    macd_hist = _number(row.get("macd")) - _number(row.get("macd_signal"))
    volume_ratio = _number(row.get("volume_ratio"), 1.0)
    spread_pct = max(0.0, _number(context.get("micro_spread_pct")))
    candle_bullish = close > open_price
    candle_bearish = close < open_price
    directional_candle = _direction_matches(direction, candle_bullish, candle_bearish)
    directional_momentum = momentum > 0 if direction == "LONG" else momentum < 0
    directional_macd = macd_hist > 0 if direction == "LONG" else macd_hist < 0

    confirmations: list[tuple[str, str]] = []

    trend_5m = bool(
        context.get("trend_5m_aligned" if direction == "LONG" else "trend_5m_bearish", False)
    )
    trend_15m = bool(
        context.get("trend_15m_aligned" if direction == "LONG" else "trend_15m_bearish", False)
    )
    trend_1h = bool(
        context.get("trend_1h_aligned" if direction == "LONG" else "trend_1h_bearish", False)
    )
    trend_4h = bool(
        context.get("trend_4h_aligned" if direction == "LONG" else "trend_4h_bearish", False)
    )
    m5_setup_aligned = bool(
        context.get("m5_setup_long" if direction == "LONG" else "m5_setup_short", False)
    )
    liquidity_setup = signal.setup == "liquidity_sweep_reversal"
    m5_structure_aligned = bool(
        context.get(
            "m5_structure_confirmation_long"
            if direction == "LONG"
            else "m5_structure_confirmation_short",
            False,
        )
    )
    m5_structure_name = str(
        context.get(
            "m5_confirmation_long" if direction == "LONG" else "m5_confirmation_short",
            "",
        )
    )
    sfp_aligned = bool(
        context.get("sfp_15m_bullish" if direction == "LONG" else "sfp_15m_bearish", False)
        or context.get("sfp_1h_bullish" if direction == "LONG" else "sfp_1h_bearish", False)
        or context.get("sfp_4h_bullish" if direction == "LONG" else "sfp_4h_bearish", False)
    )
    pdl_sweep_aligned = bool(
        direction == "LONG"
        and context.get("pdl_sweep_bullish", False)
        and context.get("near_pdl", False)
    )
    pdh_sweep_aligned = bool(
        direction == "SHORT"
        and context.get("pdh_sweep_bearish", False)
        and context.get("near_pdh", False)
    )
    breaker_aligned = bool(
        context.get("breaker_15m_bullish" if direction == "LONG" else "breaker_15m_bearish", False)
    )
    m1_range_confirmed = signal.setup == "range_scalp_m1"
    if m1_range_confirmed:
        confirmations.append(("m1_range", f"rango M1 cerrado {direction.lower()}"))
    if (liquidity_setup or require_htf_ltf_confirmation) and m5_structure_aligned:
        confirmations.append(
            ("m5_structure", f"confirmacion M5 cerrada {m5_structure_name or direction.lower()}")
        )
    elif m5_setup_aligned:
        confirmations.append(("m5_setup", f"setup M5 cerrado {direction.lower()}"))
    if pdl_sweep_aligned:
        confirmations.append(("liquidity_sweep", "manipulación del low del día anterior (PDL)"))
    elif pdh_sweep_aligned:
        confirmations.append(("liquidity_sweep", "manipulación del high del día anterior (PDH)"))
    elif breaker_aligned:
        confirmations.append(("breaker_block", f"quiebre de estructura M15 {direction.lower()}"))
    if sfp_aligned:
        confirmations.append(("macro_sfp", f"barrido SFP M15/H1/H4 {direction.lower()}"))
    if trend_5m or trend_15m or trend_1h or trend_4h:
        frames = "+".join(
            name
            for name, active in (("M5", trend_5m), ("M15", trend_15m), ("H1", trend_1h), ("H4", trend_4h))
            if active
        )
        confirmations.append(("trend", f"tendencia {frames} {direction.lower()}"))

    if directional_momentum and directional_macd:
        confirmations.append(("momentum", "momentum y MACD alineados"))
    elif directional_momentum:
        confirmations.append(("momentum", "momentum direccional confirmado"))

    body_atr_ratio = body_pct / atr_pct
    range_atr_ratio = range_pct / atr_pct
    spread_covered = body_pct >= spread_pct * 1.25 if spread_pct > 0 else True
    body_confirmed = directional_candle and body_atr_ratio >= minimum_body_atr_ratio and spread_covered
    rejection_pattern = bool(
        row.get("is_bullish_pinbar" if direction == "LONG" else "is_bearish_pinbar", False)
        or row.get("is_bullish_engulfing" if direction == "LONG" else "is_bearish_engulfing", False)
    )
    rejection_confirmed = rejection_pattern and range_atr_ratio >= 0.70
    if body_confirmed:
        confirmations.append(("price_action", f"cuerpo {body_atr_ratio:.2f} ATR"))
    elif rejection_confirmed:
        confirmations.append(("price_action", f"rechazo {range_atr_ratio:.2f} ATR"))

    structure_confirmed = signal.setup in {
        "pullback_rejection",
        "trend_continuation",
        "swing_reversal",
        "range_scalp_m1",
        "liquidity_sweep_reversal",
    }
    breakout_penetration = 0.0
    if signal.setup == "breakout":
        level = _number(
            row.get("breakout_high_20" if direction == "LONG" else "breakout_low_20"),
            close,
        )
        penetration_pct = abs(close - level) / max(abs(close), 1e-9)
        breakout_penetration = penetration_pct / atr_pct
        structure_confirmed = breakout_penetration >= breakout_penetration_atr_ratio
    if structure_confirmed:
        detail = (
            f"ruptura profunda {breakout_penetration:.2f} ATR"
            if signal.setup == "breakout"
            else "estructura del setup confirmada"
        )
        confirmations.append(("structure", detail))

    if volume_ratio >= minimum_volume_ratio:
        confirmations.append(("volume", f"volumen {volume_ratio:.2f}x"))

    primary_family = SETUP_FAMILY.get(signal.setup, "trigger")
    independent_groups = tuple(sorted({group for group, _ in confirmations if group != primary_family}))
    confirmation_names = tuple(detail for _, detail in confirmations)
    movement_confirmed = body_confirmed or rejection_confirmed or m1_range_confirmed
    if signal.setup == "breakout":
        movement_confirmed = movement_confirmed and structure_confirmed
    exceptional_higher_timeframe_ok = bool(
        (trend_15m and trend_1h)
        if exceptional_requires_both_higher_timeframes
        else (trend_15m or trend_1h)
    )
    exceptional_m1 = bool(
        body_atr_ratio >= exceptional_body_atr_ratio
        and directional_momentum
        and directional_macd
        and volume_ratio >= exceptional_volume_ratio
        and exceptional_higher_timeframe_ok
    )
    if (
        exceptional_m1
        and not m5_setup_aligned
        and not liquidity_setup
        and not require_htf_ltf_confirmation
    ):
        confirmations.append(("early_m1", "impulso M1 cerrado con M15+H1 alineados"))
        independent_groups = tuple(
            sorted({group for group, _ in confirmations if group != primary_family})
        )
        confirmation_names = tuple(detail for _, detail in confirmations)

    vetoes: list[str] = []
    if not movement_confirmed:
        if not directional_candle and body_atr_ratio >= minimum_body_atr_ratio:
            vetoes.append(f"vela M1 no confirma direccion {direction}")
        else:
            vetoes.append(
                f"movimiento pequeno: cuerpo {body_atr_ratio:.2f} ATR, "
                f"minimo {minimum_body_atr_ratio:.2f} ATR"
            )
    m5_gate_aligned = (
        m5_structure_aligned
        if liquidity_setup or require_htf_ltf_confirmation
        else m5_setup_aligned
    )
    exceptional_m1_allowed = bool(
        exceptional_m1 and not liquidity_setup and not require_htf_ltf_confirmation
    )
    m1_range_bypass = bool(m1_range_confirmed and not require_htf_ltf_confirmation)
    if not m5_gate_aligned and not exceptional_m1_allowed and not m1_range_bypass:
        vetoes.append("sin confirmacion M5 cerrada")
    htf_sweep_aligned = bool(pdl_sweep_aligned or pdh_sweep_aligned or sfp_aligned)
    # En modo estricto una tendencia HTF por sí sola sólo aporta contexto; la
    # autorización macro requiere un barrido/reingreso o quiebre estructural.
    htf_context_aligned = bool(htf_sweep_aligned or breaker_aligned)
    m5_aligned_or_trending = bool(m5_structure_aligned or m5_setup_aligned or trend_5m)
    if require_htf_ltf_confirmation and not htf_context_aligned:
        vetoes.append("sin confirmacion HTF cerrada en M15/H1/H4 o PDH/PDL")
    if require_htf_ltf_confirmation and not m5_aligned_or_trending:
        vetoes.append("contexto HTF sin confirmacion de tendencia o estructura en M5")
    if require_htf_ltf_confirmation and not m5_structure_aligned:
        vetoes.append("sin BOS, order block o FVG confirmado en M5")
    if liquidity_setup and not htf_sweep_aligned:
        vetoes.append("sin barrido de liquidez cerrado en M15/H1/H4 o PDH/PDL")
    if liquidity_setup and not m5_structure_aligned:
        vetoes.append("barrido HTF sin BOS, order block o FVG confirmado en M5")
    counter_trend_macro = bool(
        (direction == "LONG" and (context.get("trend_15m_bearish", False) or context.get("trend_1h_bearish", False)))
        or (direction == "SHORT" and (context.get("trend_15m_aligned", False) or context.get("trend_1h_aligned", False)))
    )
    confirmed_counter_trend_reversal = bool(
        liquidity_setup and htf_sweep_aligned and m5_structure_aligned
    )
    if counter_trend_macro and not confirmed_counter_trend_reversal:
        vetoes.append("contra tendencia macro M15 o H1")
    rsi_val = _number(row.get("rsi_14"), 50.0)
    if signal.setup == "breakout" and direction == "LONG" and rsi_val >= 78.0:
        vetoes.append("breakout en sobrecompra extrema (RSI >= 78)")
    if signal.setup == "breakout" and direction == "SHORT" and rsi_val <= 22.0:
        vetoes.append("breakout en sobreventa extrema (RSI <= 22)")
    near_pdl = bool(context.get("near_pdl", False))
    near_pdh = bool(context.get("near_pdh", False))
    if direction == "LONG" and near_pdl and not m5_gate_aligned:
        vetoes.append("en zona PDL sin quiebre/rebote confirmado en M5")
    if direction == "SHORT" and near_pdh and not m5_gate_aligned:
        vetoes.append("en zona PDH sin quiebre/rechazo confirmado en M5")
    if len(independent_groups) < minimum_confirmation_groups:
        vetoes.append(
            f"confluencia {len(independent_groups)}/{minimum_confirmation_groups} grupos"
        )

    approved = not vetoes
    score_bonus = min(12.0, len(independent_groups) * 3.0 + (1.0 if volume_ratio >= minimum_volume_ratio else 0.0))
    score = min(100.0, float(signal.score) + score_bonus) if approved else float(signal.score)
    group_text = ", ".join(independent_groups) or "ninguno"
    reason = f"{signal.reason}; confluencia [{group_text}]"
    if vetoes:
        reason = f"{reason}; veto: {'; '.join(vetoes)}"

    return ConfluenceResult(
        approved=approved,
        setup=signal.setup,
        direction=direction,
        score=score,
        reason=reason,
        confirmations=confirmation_names,
        confirmation_groups=independent_groups,
        candidate_setups=candidate_setups,
    )


def fuse_experiment_signals(
    signals: Sequence[SignalLike],
    row: pd.Series,
    market_context: dict[str, Any] | None,
    rotation_index: int = 0,
    minimum_confirmation_groups: int = 2,
    minimum_body_atr_ratio: float = 0.30,
    breakout_penetration_atr_ratio: float = 0.25,
    minimum_volume_ratio: float = 1.05,
    exceptional_body_atr_ratio: float = 1.20,
    exceptional_volume_ratio: float = 1.10,
    exceptional_requires_both_higher_timeframes: bool = False,
    require_htf_ltf_confirmation: bool = False,
) -> ConfluenceResult | None:
    """Fusiona triggers correlacionados y exige confirmaciones de familias independientes."""
    if not signals:
        return None
    context = market_context or {}
    candidate_setups = tuple(dict.fromkeys(signal.setup for signal in signals))
    evaluated = [
        _evaluate_candidate(
            signal,
            row,
            context,
            minimum_confirmation_groups,
            minimum_body_atr_ratio,
            breakout_penetration_atr_ratio,
            minimum_volume_ratio,
            exceptional_body_atr_ratio,
            exceptional_volume_ratio,
            exceptional_requires_both_higher_timeframes,
            require_htf_ltf_confirmation,
            candidate_setups,
        )
        for signal in signals
    ]
    size = len(evaluated)
    return max(
        enumerate(evaluated),
        key=lambda item: (
            int(item[1].approved),
            len(item[1].confirmation_groups),
            item[1].score,
            -((item[0] - rotation_index) % size),
        ),
    )[1]
