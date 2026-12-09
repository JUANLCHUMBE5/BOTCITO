from __future__ import annotations

from typing import Any
import pandas as pd


def aggregate_closed_25m(frame: pd.DataFrame) -> pd.DataFrame:
    """Build UTC-aligned 25m candles from five consecutive closed M5 bars."""
    bars = frame.sort_values("timestamp").drop_duplicates("timestamp").set_index("timestamp")
    groups = bars.resample("25min", origin="epoch")
    candles = groups.agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    )
    return candles.loc[groups.size().eq(5)].reset_index()


def summarize_timeframe(context: dict[str, Any], prefix: str) -> dict[str, Any]:
    def direction(bullish: str, bearish: str) -> str:
        bull, bear = bool(context.get(bullish)), bool(context.get(bearish))
        return "Mixta" if bull and bear else "Alcista" if bull else "Bajista" if bear else "Neutral"

    return {
        "timeframe": prefix,
        "timestamp": context[f"closed_timestamp_{prefix}"],
        "trend": direction(f"trend_{prefix}_aligned", f"trend_{prefix}_bearish"),
        "structure": direction(f"structure_{prefix}_bullish", f"structure_{prefix}_bearish"),
        "rejection": direction(f"sfp_{prefix}_bullish", f"sfp_{prefix}_bearish"),
        "rsi": round(context[f"rsi_{prefix}"], 2),
    }


def build_closed_timeframe_context(frame: pd.DataFrame, prefix: str) -> dict[str, Any]:
    """Build context from a frame that contains closed candles only.

    The last row is the newest candle allowed to influence a decision. Reference
    windows always end before that row, which prevents look-ahead leakage.
    """
    if len(frame) < 3:
        return {}

    row = frame.iloc[-1]
    context: dict[str, Any] = {
        f"trend_{prefix}_aligned": bool(
            row["close"] > row["ema_50"] and row["ema_20"] > row["ema_50"]
        ),
        f"trend_{prefix}_bearish": bool(
            row["close"] < row["ema_50"] and row["ema_20"] < row["ema_50"]
        ),
        f"macd_{prefix}_bullish": bool(row["macd"] > row["macd_signal"]),
        f"macd_{prefix}_bearish": bool(row["macd"] < row["macd_signal"]),
        f"rsi_{prefix}": float(row["rsi_14"]),
        f"closed_timestamp_{prefix}": str(row.get("timestamp", "")),
    }

    structure_window = frame.iloc[-21:-1]
    recent_structure = frame.iloc[-4:-1]
    prior_high = float(structure_window["high"].max()) if not structure_window.empty else float(row["high"])
    prior_low = float(structure_window["low"].min()) if not structure_window.empty else float(row["low"])
    higher_sequence = False
    lower_sequence = False
    if len(recent_structure) >= 3:
        highs = [float(value) for value in recent_structure["high"].tail(3)]
        lows = [float(value) for value in recent_structure["low"].tail(3)]
        higher_sequence = highs[0] < highs[1] < highs[2] and lows[0] < lows[1] < lows[2]
        lower_sequence = highs[0] > highs[1] > highs[2] and lows[0] > lows[1] > lows[2]

    context[f"structure_{prefix}_bullish"] = bool(float(row["close"]) > prior_high or higher_sequence)
    context[f"structure_{prefix}_bearish"] = bool(float(row["close"]) < prior_low or lower_sequence)
    context[f"structure_{prefix}_aligned"] = context[f"structure_{prefix}_bullish"]

    if not structure_window.empty:
        body_pct = float(row.get("candle_body_pct", 0.0))
        atr_pct = max(float(row.get("atr_pct", 0.0)), 1e-9)
        upper_wick = float(row.get("upper_wick_pct", 0.0))
        lower_wick = float(row.get("lower_wick_pct", 0.0))
        minimum_rejection = max(body_pct * 1.5, atr_pct * 0.35)
        context[f"sfp_{prefix}_bullish"] = bool(
            float(row["low"]) < prior_low
            and float(row["close"]) > prior_low
            and lower_wick >= minimum_rejection
        )
        context[f"sfp_{prefix}_bearish"] = bool(
            float(row["high"]) > prior_high
            and float(row["close"]) < prior_high
            and upper_wick >= minimum_rejection
        )

    if prefix == "15m":
        context["above_15m_vwap"] = bool(row["close"] >= row["rolling_vwap_20"])
        context["below_15m_vwap"] = bool(row["close"] <= row["rolling_vwap_20"])
        reference = frame.iloc[-5:-1]
        if not reference.empty:
            swing_high = float(reference["high"].max())
            swing_low = float(reference["low"].min())
            context["bos_15m_bullish"] = bool(float(row["close"]) > swing_high)
            context["bos_15m_bearish"] = bool(float(row["close"]) < swing_low)
            # Backward-compatible names used by the dashboard/confluence layer.
            context["breaker_15m_bullish"] = context["bos_15m_bullish"]
            context["breaker_15m_bearish"] = context["bos_15m_bearish"]

    if prefix == "5m":
        candle_long = bool(row["close"] > row["open"])
        candle_short = bool(row["close"] < row["open"])
        momentum_long = bool(float(row.get("momentum_5", 0.0)) > 0)
        momentum_short = bool(float(row.get("momentum_5", 0.0)) < 0)
        body_atr = float(row.get("candle_body_pct", 0.0)) / max(
            float(row.get("atr_pct", 0.0)), 1e-9
        )
        reference = frame.iloc[-6:-1]
        bos_long = bool(
            candle_long and not reference.empty and float(row["close"]) > float(reference["high"].max())
        )
        bos_short = bool(
            candle_short and not reference.empty and float(row["close"]) < float(reference["low"].min())
        )

        bullish_fvg = False
        bearish_fvg = False
        if len(frame) >= 3:
            first = frame.iloc[-3]
            bullish_fvg = bool(candle_long and float(row["low"]) > float(first["high"]) and body_atr >= 0.25)
            bearish_fvg = bool(candle_short and float(row["high"]) < float(first["low"]) and body_atr >= 0.25)

        previous = frame.iloc[-2]
        bullish_order_block = bool(
            candle_long
            and float(previous["close"]) < float(previous["open"])
            and float(row["close"]) > float(previous["high"])
            and body_atr >= 0.50
        )
        bearish_order_block = bool(
            candle_short
            and float(previous["close"]) > float(previous["open"])
            and float(row["close"]) < float(previous["low"])
            and body_atr >= 0.50
        )

        structural_long = bool(bos_long or bullish_fvg or bullish_order_block)
        structural_short = bool(bos_short or bearish_fvg or bearish_order_block)
        context.update(
            {
                "m5_bos_long": bos_long,
                "m5_bos_short": bos_short,
                "m5_fvg_long": bullish_fvg,
                "m5_fvg_short": bearish_fvg,
                "m5_order_block_long": bullish_order_block,
                "m5_order_block_short": bearish_order_block,
                "m5_structure_confirmation_long": structural_long,
                "m5_structure_confirmation_short": structural_short,
                "m5_confirmation_long": _confirmation_name(
                    bos_long, bullish_order_block, bullish_fvg
                ),
                "m5_confirmation_short": _confirmation_name(
                    bos_short, bearish_order_block, bearish_fvg
                ),
                "m5_body_atr": body_atr,
                "m5_closed_timestamp": str(row.get("timestamp", "")),
            }
        )
        context["m5_setup_long"] = bool(
            candle_long
            and momentum_long
            and body_atr >= 0.25
            and (
                structural_long
                or context.get("trend_5m_aligned", False)
                or context.get("structure_5m_bullish", False)
                or context.get("macd_5m_bullish", False)
            )
        )
        context["m5_setup_short"] = bool(
            candle_short
            and momentum_short
            and body_atr >= 0.25
            and (
                structural_short
                or context.get("trend_5m_bearish", False)
                or context.get("structure_5m_bearish", False)
                or context.get("macd_5m_bearish", False)
            )
        )

    return context


def build_daily_liquidity_context(frame: pd.DataFrame) -> dict[str, Any]:
    """Compare the live daily candle with the immediately previous closed day."""
    if len(frame) < 2:
        return {}
    previous_day = frame.iloc[-2]
    current_day = frame.iloc[-1]
    pdh = float(previous_day["high"])
    pdl = float(previous_day["low"])
    close = float(current_day["close"])
    return {
        "pdh": pdh,
        "pdl": pdl,
        "prev_day_close": float(previous_day["close"]),
        "pdl_sweep_bullish": bool(float(current_day["low"]) < pdl and close > pdl),
        "pdh_sweep_bearish": bool(float(current_day["high"]) > pdh and close < pdh),
        "near_pdl": bool(abs(close - pdl) / max(abs(close), 1e-9) <= 0.0035),
        "near_pdh": bool(abs(pdh - close) / max(abs(close), 1e-9) <= 0.0035),
        "daily_live_timestamp": str(current_day.get("timestamp", "")),
    }


def _confirmation_name(bos: bool, order_block: bool, fvg: bool) -> str:
    names = []
    if bos:
        names.append("BOS")
    if order_block:
        names.append("ORDER_BLOCK")
    if fvg:
        names.append("FVG")
    return "+".join(names)
