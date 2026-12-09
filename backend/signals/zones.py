from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import pandas as pd


def is_induced_liquidity(
    frame: pd.DataFrame,
    idx: int,
    price: float,
    side: str,
    radius_pct: float,
) -> bool:
    """Detecta si un nivel de precio corresponde a liquidez inducida o una trampa de mercado."""
    row = frame.iloc[idx]
    body_pct = float(row.get("candle_body_pct", 0.0))
    volume_ratio = float(row.get("volume_ratio", 1.0))
    if side == "high":
        wick_pct = float(row.get("upper_wick_pct", 0.0))
        swept_later = bool((frame.iloc[idx + 1 :]["high"] > price * (1 + radius_pct * 0.7)).any())
    else:
        wick_pct = float(row.get("lower_wick_pct", 0.0))
        swept_later = bool((frame.iloc[idx + 1 :]["low"] < price * (1 - radius_pct * 0.7)).any())
    wick_rejection = wick_pct > max(body_pct * 1.8, radius_pct * 0.35) and volume_ratio < 1.15
    return bool(swept_later or wick_rejection)


def score_zone_probability(
    frame: pd.DataFrame,
    zone_price: float,
    side: str,
    radius_pct: float,
) -> tuple[float, int]:
    """Calcula la probabilidad histórica de rebote/reacción de una zona según toques pasados."""
    touches = 0
    wins = 0
    recent = frame.tail(180).reset_index(drop=True)
    reaction_window = 6
    start_idx = max(0, len(recent) - reaction_window - 90)
    end_idx = len(recent) - reaction_window

    for idx in range(start_idx, end_idx):
        row = recent.iloc[idx]
        touched = (
            float(row["low"]) <= zone_price * (1 + radius_pct)
            and float(row["high"]) >= zone_price * (1 - radius_pct)
        )
        if not touched:
            continue
        future = recent.iloc[idx + 1 : idx + 1 + reaction_window]
        if future.empty:
            continue
        touches += 1
        if side == "support":
            protected = float(future["low"].min()) >= zone_price * (1 - radius_pct * 1.4)
            reacted = float(future["high"].max()) >= zone_price * (1 + radius_pct * 2.2)
        else:
            protected = float(future["high"].max()) <= zone_price * (1 + radius_pct * 1.4)
            reacted = float(future["low"].min()) <= zone_price * (1 - radius_pct * 2.2)
        if protected and reacted:
            wins += 1

    if touches == 0:
        return 50.0, 0
    raw_probability = (wins / touches) * 100
    sample_bonus = min(12.0, touches * 2.0)
    probability = min(92.0, max(35.0, raw_probability * 0.88 + sample_bonus))
    return round(probability, 2), touches


def zone_grade(probability: float) -> int:
    """Retorna la calificación de confianza de la zona (fuegos 0 a 3)."""
    if probability >= 75:
        return 3
    if probability >= 65:
        return 2
    if probability >= 55:
        return 1
    return 0


def find_liquidity_target(
    frame: pd.DataFrame,
    current_price: float,
    direction: str,
    radius_pct: float,
) -> tuple[float, float, bool]:
    """Encuentra el objetivo de liquidez más cercano y si es inducido."""
    recent = frame.tail(150).reset_index(drop=True)
    candidates: list[tuple[float, int]] = []
    for idx in range(3, len(recent) - 3):
        row = recent.iloc[idx]
        if direction == "LONG":
            price = float(row["high"])
            if price <= current_price * (1 + radius_pct):
                continue
            is_pivot = (
                price >= float(recent.iloc[idx - 3 : idx]["high"].max())
                and price >= float(recent.iloc[idx + 1 : idx + 4]["high"].max())
            )
            side = "high"
        else:
            price = float(row["low"])
            if price >= current_price * (1 - radius_pct):
                continue
            is_pivot = (
                price <= float(recent.iloc[idx - 3 : idx]["low"].min())
                and price <= float(recent.iloc[idx + 1 : idx + 4]["low"].min())
            )
            side = "low"
        if not is_pivot:
            continue
        if is_induced_liquidity(recent, idx, price, side, radius_pct):
            continue
        candidates.append((price, idx))

    if not candidates:
        return 0.0, 0.0, True
    target_price, _ = min(candidates, key=lambda item: abs(item[0] - current_price))
    distance_pct = (
        (target_price - current_price) / current_price
        if direction == "LONG"
        else (current_price - target_price) / current_price
    )
    return round(target_price, 6), round(max(0.0, distance_pct), 6), False


def build_zone_context(
    frame: pd.DataFrame,
    row: pd.Series,
    low_probability_threshold: float = 60.0,
) -> dict[str, float | bool | int]:
    """Genera el mapa de zonas de soporte/demanda y resistencia/oferta con sus métricas."""
    current_price = float(row["close"])
    atr_pct = max(float(row.get("atr_pct", 0.001)), 0.00035)
    radius_pct = min(0.004, max(0.001, atr_pct * 1.25))
    recent = frame.tail(170).reset_index(drop=True)

    support_candidates: list[float] = []
    resistance_candidates: list[float] = []
    for idx in range(3, len(recent) - 3):
        low = float(recent.iloc[idx]["low"])
        high = float(recent.iloc[idx]["high"])
        if (
            low <= float(recent.iloc[idx - 3 : idx]["low"].min())
            and low <= float(recent.iloc[idx + 1 : idx + 4]["low"].min())
        ):
            support_candidates.append(low)
        if (
            high >= float(recent.iloc[idx - 3 : idx]["high"].max())
            and high >= float(recent.iloc[idx + 1 : idx + 4]["high"].max())
        ):
            resistance_candidates.append(high)

    supports = [p for p in support_candidates if p <= current_price * (1 + radius_pct * 2.5)]
    resistances = [p for p in resistance_candidates if p >= current_price * (1 - radius_pct * 2.5)]
    support_price = max(supports) if supports else 0.0
    resistance_price = min(resistances) if resistances else 0.0

    long_probability, long_touches = (
        score_zone_probability(recent, support_price, "support", radius_pct)
        if support_price > 0
        else (0.0, 0)
    )
    short_probability, short_touches = (
        score_zone_probability(recent, resistance_price, "resistance", radius_pct)
        if resistance_price > 0
        else (0.0, 0)
    )
    long_active = bool(
        support_price > 0 and abs(current_price - support_price) / current_price <= radius_pct * 2.5
    )
    short_active = bool(
        resistance_price > 0 and abs(resistance_price - current_price) / current_price <= radius_pct * 2.5
    )
    long_low_prob_block = bool(long_active and 0 < long_probability <= low_probability_threshold)
    short_low_prob_block = bool(short_active and 0 < short_probability <= low_probability_threshold)

    long_target, long_dist, long_induced = find_liquidity_target(recent, current_price, "LONG", radius_pct)
    short_target, short_dist, short_induced = find_liquidity_target(recent, current_price, "SHORT", radius_pct)

    return {
        "zone_radius_pct": round(radius_pct, 6),
        "zone_long_price": round(support_price, 6),
        "zone_short_price": round(resistance_price, 6),
        "zone_long_probability": long_probability,
        "zone_short_probability": short_probability,
        "zone_long_touches": long_touches,
        "zone_short_touches": short_touches,
        "zone_long_grade": zone_grade(long_probability) if long_active else 0,
        "zone_short_grade": zone_grade(short_probability) if short_active else 0,
        "zone_long_active": long_active,
        "zone_short_active": short_active,
        "zone_long_low_probability_block": long_low_prob_block,
        "zone_short_low_probability_block": short_low_prob_block,
        "next_long_liquidity": long_target,
        "next_short_liquidity": short_target,
        "next_long_liquidity_distance_pct": long_dist,
        "next_short_liquidity_distance_pct": short_dist,
        "next_long_liquidity_induced": long_induced,
        "next_short_liquidity_induced": short_induced,
    }


def build_session_context(
    frame: pd.DataFrame,
    row: pd.Series,
    timezone_str: str = "America/Lima",
    lookback_minutes: int = 240,
    neutral_floor: float = 45.0,
    neutral_ceiling: float = 56.0,
    small_tf_min_prob: float = 60.0,
    low_prob_threshold: float = 60.0,
) -> dict[str, float | str | bool]:
    """Evalúa la sesión de mercado horaria, estacionalidad y probabilidad de continuación."""
    try:
        local_tz = ZoneInfo(timezone_str)
    except Exception:
        local_tz = timezone.utc

    timestamp = row.get("timestamp")
    parsed = pd.to_datetime(timestamp, utc=True, errors="coerce")
    now = parsed if pd.notna(parsed) else datetime.now(timezone.utc)
    now_local = now.astimezone(local_tz)
    weekday = now_local.weekday()  # 5: Sábado, 6: Domingo
    is_weekend = weekday >= 5

    window_bars = max(12, int(lookback_minutes / 5))
    session_slice = frame.tail(window_bars)
    if session_slice.empty or len(session_slice) < 5:
        return {
            "session_direction": "NEUTRAL",
            "session_continuation_probability": 50.0,
            "micro_continuation_probability": 50.0,
            "session_no_trade": False,
            "session_low_probability_block": False,
            "session_low_probability_value": 50.0,
            "session_low_liquidity": is_weekend,
            "session_neutralized": False,
            "session_gap_open": False,
            "economic_holiday": False,
        }

    first_open = float(session_slice.iloc[0]["open"])
    current_close = float(row["close"])
    session_return = (current_close - first_open) / max(first_open, 1e-9)

    positive_bars = (session_slice["close"] > session_slice["open"]).sum()
    total_bars = len(session_slice)
    ratio = positive_bars / total_bars if total_bars > 0 else 0.5
    continuation_prob = round(ratio * 100, 2)

    recent_micro = frame.tail(6)
    micro_pos = (recent_micro["close"] > recent_micro["open"]).sum()
    micro_ratio = micro_pos / len(recent_micro) if len(recent_micro) > 0 else 0.5
    micro_prob = round(micro_ratio * 100, 2)

    if session_return > 0.003 and continuation_prob >= neutral_ceiling:
        direction = "LONG"
    elif session_return < -0.003 and continuation_prob <= (100 - neutral_ceiling):
        direction = "SHORT"
    else:
        direction = "NEUTRAL"

    low_prob_block = bool(
        neutral_floor <= continuation_prob <= neutral_ceiling
        or continuation_prob < low_prob_threshold
    )

    return {
        "session_direction": direction,
        "session_continuation_probability": continuation_prob,
        "micro_continuation_probability": micro_prob,
        "session_no_trade": False,
        "session_low_probability_block": low_prob_block,
        "session_low_probability_value": continuation_prob,
        "session_low_liquidity": is_weekend,
        "session_neutralized": direction == "NEUTRAL",
        "session_gap_open": False,
        "economic_holiday": False,
    }
