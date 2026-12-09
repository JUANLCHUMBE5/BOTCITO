from __future__ import annotations

from dataclasses import dataclass
from typing import Any
import pandas as pd


@dataclass
class SMCFibonacciSetup:
    valid: bool
    direction: str
    entry_price: float
    stop_loss_price: float
    take_profit_price: float
    sweep_price: float
    bos_price: float
    fvg_top: float
    fvg_bottom: float
    fib_negative_2_5: float
    fib_negative_4_0: float
    htf_confluence_level: float | None = None
    reason: str = ''


def calculate_fibonacci_extension(
    sweep_price: float,
    bos_price: float,
    direction: str,
) -> dict[str, float]:
    if direction == 'LONG':
        rango = abs(bos_price - sweep_price)
        return {
            'fib_1': sweep_price,
            'fib_0': bos_price,
            'fib_neg_1': bos_price + 1.0 * rango,
            'fib_neg_2_5': bos_price + 2.5 * rango,
            'fib_neg_4_0': bos_price + 4.0 * rango,
        }
    else:
        rango = abs(sweep_price - bos_price)
        return {
            'fib_1': sweep_price,
            'fib_0': bos_price,
            'fib_neg_1': bos_price - 1.0 * rango,
            'fib_neg_2_5': bos_price - 2.5 * rango,
            'fib_neg_4_0': bos_price - 4.0 * rango,
        }


def detect_smc_fvg_fib_setup(
    df: pd.DataFrame,
    market_context: dict[str, Any] | None = None,
    lookback: int = 40,
    *,
    min_reward_risk: float = 2.0,
    max_stop_distance: float | None = None,
) -> SMCFibonacciSetup | None:
    if df is None or len(df) < 12:
        return None

    market_context = market_context or {}
    closed = df.iloc[:-1] if len(df) >= 2 else df
    curr = df.iloc[-1]
    high_levels: list[float] = []
    low_levels: list[float] = []
    for key, value in market_context.items():
        if not isinstance(value, (int, float)) or value <= 0:
            continue
        key = key.lower()
        if any(name in key for name in ("pdh", "high_15m", "high_1h", "high_4h", "swing_high")):
            high_levels.append(float(value))
        if any(name in key for name in ("pdl", "low_15m", "low_1h", "low_4h", "swing_low")):
            low_levels.append(float(value))

    window = closed.tail(lookback)
    for direction, htf_levels in (("LONG", high_levels), ("SHORT", low_levels)):
        setup = _detect_direction(window, curr, direction, htf_levels, min_reward_risk, max_stop_distance)
        if setup:
            return setup
    return None


def _detect_direction(
    window: pd.DataFrame,
    current: pd.Series,
    direction: str,
    htf_levels: list[float],
    min_reward_risk: float,
    max_stop_distance: float | None,
) -> SMCFibonacciSetup | None:
    # Sign-normalized prices use the same comparisons for bullish and bearish patterns.
    long = direction == "LONG"
    sign = 1 if long else -1
    support_col, resistance_col = ("low", "high") if long else ("high", "low")
    close = sign * float(current["close"])
    current_support = sign * float(current[support_col])

    for index in range(len(window) - 4, 2, -1):
        candle = window.iloc[index]
        previous = window.iloc[max(0, index - 15):index]
        sweep = sign * float(candle[support_col])
        resistance = sign * float(candle[resistance_col])
        prior_support = (sign * previous[support_col]).min()
        if sweep >= prior_support or sign * float(candle["close"]) < sweep + (resistance - sweep) * 0.20:
            continue

        prior_resistance = (sign * previous[resistance_col]).max()
        post_sweep = window.iloc[index + 1:]
        broke_structure = post_sweep[sign * post_sweep["close"] > prior_resistance]
        if broke_structure.empty:
            continue
        bos = sign * float(broke_structure.iloc[0][resistance_col])

        gap: tuple[float, float] | None = None
        for gap_index in range(index, len(window) - 1):
            lower = sign * float(window.iloc[gap_index - 2][resistance_col])
            upper = sign * float(window.iloc[gap_index][support_col])
            if upper > lower and current_support <= upper and close >= lower - abs(lower) * 0.001:
                gap = (lower, upper)
                break
        if gap is None:
            continue

        fibs = calculate_fibonacci_extension(sign * sweep, sign * bos, direction)
        fib_2_5, fib_4_0 = fibs["fib_neg_2_5"], fibs["fib_neg_4_0"]
        band_min, band_max = sorted((fib_2_5, fib_4_0))
        htf_target = next((level for level in htf_levels if band_min * 0.995 <= level <= band_max * 1.005), None)
        target = sign * htf_target if htf_target is not None else max(bos, prior_resistance)
        stop = max(sweep, close - max_stop_distance) if max_stop_distance else sweep
        if not close > stop or target - close + 1e-9 < min_reward_risk * (close - stop):
            continue
        gap_bottom, gap_top = sorted((sign * gap[0], sign * gap[1]))
        target_reason = "TP en extensión Fibonacci con confluencia HTF" if htf_target is not None else "TP en extremo anterior"
        return SMCFibonacciSetup(
            valid=True,
            direction=direction,
            entry_price=sign * close,
            stop_loss_price=sign * stop,
            take_profit_price=sign * target,
            sweep_price=sign * sweep,
            bos_price=sign * bos,
            fvg_top=gap_top,
            fvg_bottom=gap_bottom,
            fib_negative_2_5=fib_2_5,
            fib_negative_4_0=fib_4_0,
            htf_confluence_level=htf_target,
            reason=f"SMC FVG Fib {direction}: barrido={sign * sweep:.6g}, BOS={sign * bos:.6g}. {target_reason}.",
        )
    return None
