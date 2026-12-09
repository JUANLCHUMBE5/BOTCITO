"""Salida por invalidación confirmada; no predice velas futuras ni sustituye al SL."""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite
from typing import Any

import pandas as pd

from backend.storage.models import Position


def evaluate_structure_exit(
    position: Position,
    closed_m1: pd.DataFrame,
    context: dict[str, Any],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Dos cierres M1 rompen el rango previo, con momentum y contexto contrarios.

    El llamador entrega exclusivamente velas cerradas. Datos ausentes, antiguos
    o anteriores a la entrada no crean una salida; el SL continúa gestionándose.
    """
    result: dict[str, Any] = {
        "should_close": False,
        "reason": "structure_hold",
        "quantity": position.quantity,
        "detail": "sin invalidación confirmada; mantener protecciones",
    }
    required = ["timestamp", "high", "low", "close", "ema_20", "macd_hist"]
    if len(closed_m1) < 7 or not set(required).issubset(closed_m1.columns):
        result["detail"] = "historial M1 insuficiente; mantener protecciones"
        return result
    try:
        current = pd.Timestamp(now or datetime.now(timezone.utc))
        if current.tzinfo is None:
            current = current.tz_localize("UTC")
        bars = closed_m1.tail(7)
        numeric = bars[required[1:]].apply(pd.to_numeric, errors="coerce")
        if not all(isfinite(value) for value in numeric.to_numpy().flat):
            raise ValueError("indicadores no finitos")
        timestamps = pd.to_datetime(bars["timestamp"], utc=True, errors="coerce")
        opened = pd.to_datetime(position.opened_at, utc=True, errors="coerce")
        if pd.isna(opened) or timestamps.isna().any():
            raise ValueError("fechas no disponibles")
        if not timestamps.diff().iloc[1:].eq(pd.Timedelta(minutes=1)).all():
            raise ValueError("velas M1 discontinuas")
        if len(timestamps) >= 3 and timestamps.iloc[-3] < opened:
            result["detail"] = "esperar tres velas M1 completas posteriores a la entrada"
            return result
        m1_age = (current - timestamps.iloc[-1]).total_seconds()
        if not 60 <= m1_age <= 180:
            raise ValueError("última vela M1 no cerrada o antigua")
        for prefix, minutes in (("5m", 5), ("15m", 15)):
            timestamp = pd.to_datetime(context.get(f"closed_timestamp_{prefix}"), utc=True, errors="coerce")
            # MT5 fecha la APERTURA: la última vela cerrada M5 tiene entre
            # 5 y 10 minutos de edad (M15: 15 a 30), más la caché de consulta.
            if pd.isna(timestamp) or not minutes * 60 <= (current - timestamp).total_seconds() <= (2 * minutes + 2) * 60:
                raise ValueError(f"contexto {prefix} no cerrado o antiguo")

        reference = numeric.iloc[:-2]
        confirmations = numeric.iloc[-2:]
        last = confirmations.iloc[-1]
        long = position.side == "LONG"
        level = float(reference["low"].min() if long else reference["high"].max())
        broken = bool((confirmations["close"] < level).all() if long else (confirmations["close"] > level).all())
        momentum = bool(
            ((confirmations["close"] < confirmations["ema_20"]).all() and last["macd_hist"] < 0)
            if long else
            ((confirmations["close"] > confirmations["ema_20"]).all() and last["macd_hist"] > 0)
        )
        opposite = "bearish" if long else "aligned"
        m5 = bool(context.get(f"trend_5m_{opposite}", False))
        m15 = bool(context.get(f"trend_15m_{opposite}", False))
        m5_bos = bool(context.get("m5_bos_short" if long else "m5_bos_long", False))
        confirmed = broken and momentum and m5 and (m15 or m5_bos)
        result.update({
            "should_close": confirmed,
            "reason": "structure_invalidation_exit" if confirmed else "structure_hold",
            "detail": f"M1 ruptura={broken}, momentum contrario={momentum}, M5 contrario={m5}, M15 contrario={m15}, BOS M5={m5_bos}, nivel={level:.5f}",
            "candle_timestamp": timestamps.iloc[-1].isoformat(),
        })
    except (ValueError, TypeError, OverflowError) as exc:
        result["detail"] = f"sin confirmación fiable: {exc}; mantener protecciones"
    return result
