from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd

from backend.intelligence.rag_memory import RAGMemoryInsight


def build_confirmation_event_key(
    symbol: str,
    direction: str,
    market_context: dict[str, Any],
) -> str:
    """Identifica la oportunidad HTF que autoriza una entrada.

    Una confirmacion H4/H1 puede seguir visible durante muchas velas M1.  Sin
    esta identidad, cada nueva reaccion M1 vuelve a autorizar exactamente la
    misma tesis y el bot termina sobreoperando un evento ya consumido.
    """
    bullish = direction.upper() == "LONG"
    suffix = "bullish" if bullish else "bearish"
    events: list[str] = []

    for prefix in ("15m", "1h", "4h"):
        if market_context.get(f"sfp_{prefix}_{suffix}", False):
            timestamp = str(market_context.get(f"closed_timestamp_{prefix}", ""))
            events.append(f"sfp_{prefix}:{timestamp}")

    if bullish and market_context.get("pdl_sweep_bullish", False):
        events.append(f"pdl:{market_context.get('daily_live_timestamp', '')}")
    elif not bullish and market_context.get("pdh_sweep_bearish", False):
        events.append(f"pdh:{market_context.get('daily_live_timestamp', '')}")

    if market_context.get(f"breaker_15m_{suffix}", False):
        timestamp = str(market_context.get("closed_timestamp_15m", ""))
        events.append(f"bos_15m:{timestamp}")

    if not events:
        return ""
    return f"{symbol}:{direction.upper()}:{'|'.join(events)}"


def split_live_and_closed_frame(
    frame: pd.DataFrame,
) -> tuple[pd.Series, pd.DataFrame, pd.Series]:
    """Separa la vela MT5 en formación de las velas utilizables para señales."""
    if len(frame) < 3:
        raise ValueError("se requieren al menos tres velas")
    live_row = frame.iloc[-1]
    closed_frame = frame.iloc[:-1].copy()
    return live_row, closed_frame, closed_frame.iloc[-1]


def parse_pos_time(val: Any) -> datetime | None:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def rag_consensus(
    insight: RAGMemoryInsight,
    ml_available: bool,
    ml_probability: float | None,
    ml_threshold: float | None,
) -> tuple[float, bool]:
    strong_ml = (
        ml_available and ml_probability is not None and ml_threshold is not None
        and ml_probability >= ml_threshold + 0.12
    )
    delta = insight.confidence_delta
    if strong_ml and delta < 0:
        return delta * 0.5, not insight.same_symbol_chronic_trap
    return delta, False
