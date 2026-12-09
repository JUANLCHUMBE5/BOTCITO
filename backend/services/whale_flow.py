"""Read-only market-flow observations; these signals never place or approve orders."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import logging
import statistics
import threading
import time
from typing import Any

import requests

from backend.config.config import WhaleFlowConfig


@dataclass(frozen=True)
class AggressorTrade:
    timestamp_ms: int
    price: float
    quote_quantity: float
    buyer_is_maker: bool


class BinanceSpotFlowMonitor:
    """Poll public BTCUSDT aggregate trades and book depth for advisory flow only."""

    BASE_URL = "https://api.binance.com"

    def __init__(
        self,
        *,
        symbol: str,
        config: WhaleFlowConfig,
        stop_event: threading.Event,
        logger: logging.Logger,
    ) -> None:
        self.symbol = symbol.upper()
        self.config = config
        self.stop_event = stop_event
        self.logger = logger
        self._lock = threading.RLock()
        self._trades: deque[AggressorTrade] = deque(maxlen=50_000)
        self._last_aggregate_id: int | None = None
        self._last_trade_time_ms = 0
        self._last_poll_success_monotonic = 0.0
        self._last_error = ""
        self._book_imbalance: float | None = None
        self._book_updated_monotonic = 0.0
        self._next_book_poll = 0.0
        self._thread: threading.Thread | None = None
        self._started = False
        self._session = requests.Session()

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
            self._thread = threading.Thread(
                target=self._run,
                daemon=True,
                name=f"market-flow-{self.symbol.lower()}",
            )
            self._thread.start()

    def _run(self) -> None:
        backoff = 1.0
        while not self.stop_event.is_set():
            try:
                self._poll_aggregate_trades()
                now = time.monotonic()
                if now >= self._next_book_poll:
                    self._poll_order_book()
                    self._next_book_poll = now + self.config.depth_refresh_seconds
                with self._lock:
                    self._last_poll_success_monotonic = time.monotonic()
                    self._last_error = ""
                backoff = 1.0
            except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
                with self._lock:
                    self._last_error = str(exc)[:240]
                self.logger.debug("Flujo Binance no disponible para %s: %s", self.symbol, exc)
                backoff = min(15.0, max(2.0, backoff * 2.0))
            self.stop_event.wait(backoff)

    def _poll_aggregate_trades(self) -> None:
        params: dict[str, Any] = {"symbol": self.symbol, "limit": 1000}
        if self._last_aggregate_id is not None:
            params["fromId"] = self._last_aggregate_id + 1
        response = self._session.get(
            f"{self.BASE_URL}/api/v3/aggTrades",
            params=params,
            timeout=(1.0, 1.5),
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise ValueError("Respuesta aggTrades inesperada")

        cutoff_ms = int(time.time() * 1000) - max(
            self.config.baseline_seconds + self.config.window_seconds,
            60,
        ) * 1000
        parsed: list[AggressorTrade] = []
        latest_id = self._last_aggregate_id
        for item in payload:
            trade_id = int(item["a"])
            latest_id = trade_id if latest_id is None else max(latest_id, trade_id)
            timestamp_ms = int(item["T"])
            if timestamp_ms < cutoff_ms:
                continue
            price = float(item["p"])
            quantity = float(item["q"])
            if price <= 0 or quantity <= 0:
                continue
            parsed.append(
                AggressorTrade(
                    timestamp_ms=timestamp_ms,
                    price=price,
                    quote_quantity=price * quantity,
                    buyer_is_maker=bool(item["m"]),
                )
            )
        with self._lock:
            self._last_aggregate_id = latest_id
            if parsed:
                self._trades.extend(parsed)
                self._last_trade_time_ms = max(t.timestamp_ms for t in parsed)

    def _poll_order_book(self) -> None:
        response = self._session.get(
            f"{self.BASE_URL}/api/v3/depth",
            params={"symbol": self.symbol, "limit": 20},
            timeout=(1.0, 1.5),
        )
        response.raise_for_status()
        book = response.json()
        bid_notional = sum(float(price) * float(qty) for price, qty in book.get("bids", []))
        ask_notional = sum(float(price) * float(qty) for price, qty in book.get("asks", []))
        total = bid_notional + ask_notional
        imbalance = (bid_notional - ask_notional) / total if total > 0 else None
        with self._lock:
            self._book_imbalance = imbalance
            self._book_updated_monotonic = time.monotonic()

    def snapshot(self) -> dict[str, Any]:
        now_ms = int(time.time() * 1000)
        now_monotonic = time.monotonic()
        with self._lock:
            trades = list(self._trades)
            last_trade_ms = self._last_trade_time_ms
            last_poll_age = now_monotonic - self._last_poll_success_monotonic
            book_age = (
                now_monotonic - self._book_updated_monotonic
                if self._book_updated_monotonic
                else None
            )
            book_imbalance = self._book_imbalance
            error = self._last_error

        trade_age = (now_ms - last_trade_ms) / 1000 if last_trade_ms else None
        result: dict[str, Any] = {
            "provider": "Binance Spot",
            "symbol": self.symbol,
            "source": "aggTrades + top-20 order book",
            "status": "WARMING_UP",
            "direction": "NEUTRAL",
            "reason": "Reuniendo historial reciente para establecer la línea base.",
            "window_seconds": self.config.window_seconds,
            "trade_age_seconds": round(trade_age, 2) if trade_age is not None else None,
            "poll_age_seconds": round(last_poll_age, 2) if last_poll_age > 0 else None,
            "book_age_seconds": round(book_age, 2) if book_age is not None else None,
            "book_imbalance": round(book_imbalance, 4) if book_imbalance is not None else None,
            "buy_quote_usd": 0.0,
            "sell_quote_usd": 0.0,
            "buy_pressure_pct": 50.0,
            "volume_multiple": None,
            "price_change_pct": 0.0,
            "large_trade_count": 0,
            "error": error,
        }
        if last_poll_age > self.config.max_data_age_seconds:
            result["status"] = "UNAVAILABLE"
            result["reason"] = error or "Sin actualización reciente de la fuente pública."
            return result
        if trade_age is None or trade_age > self.config.max_data_age_seconds:
            result["status"] = "STALE"
            result["reason"] = "La última operación de Binance está desactualizada."
            return result

        window_ms = self.config.window_seconds * 1000
        current_start = now_ms - window_ms
        recent = [trade for trade in trades if trade.timestamp_ms >= current_start]
        buy_quote = sum(t.quote_quantity for t in recent if not t.buyer_is_maker)
        sell_quote = sum(t.quote_quantity for t in recent if t.buyer_is_maker)
        total_quote = buy_quote + sell_quote
        buy_pressure = buy_quote / total_quote if total_quote > 0 else 0.5
        price_change = (
            recent[-1].price / recent[0].price - 1.0
            if len(recent) >= 2 and recent[0].price > 0
            else 0.0
        )
        large_trade_count = sum(
            t.quote_quantity >= self.config.large_trade_quote_usd for t in recent
        )

        current_bucket = now_ms // window_ms
        baseline_quotes = []
        for bucket in range(current_bucket - 10, current_bucket):
            lower = bucket * window_ms
            upper = lower + window_ms
            quote = sum(
                t.quote_quantity
                for t in trades
                if lower <= t.timestamp_ms < upper
            )
            if quote > 0:
                baseline_quotes.append(quote)
        baseline = statistics.median(baseline_quotes) if len(baseline_quotes) >= 3 else None
        volume_multiple = total_quote / baseline if baseline and baseline > 0 else None

        result.update({
            "buy_quote_usd": round(buy_quote, 2),
            "sell_quote_usd": round(sell_quote, 2),
            "buy_pressure_pct": round(buy_pressure * 100, 1),
            "volume_multiple": round(volume_multiple, 2) if volume_multiple is not None else None,
            "baseline_quote_usd": round(baseline, 2) if baseline is not None else None,
            "price_change_pct": round(price_change * 100, 4),
            "large_trade_count": large_trade_count,
            "baseline_windows": len(baseline_quotes),
        })
        if volume_multiple is None:
            result["reason"] = "La línea base de volumen todavía se está formando."
            return result

        book_is_fresh = (
            book_imbalance is not None
            and book_age is not None
            and book_age <= self.config.depth_refresh_seconds * 2
        )
        buy_impulse = (
            volume_multiple >= self.config.volume_multiple
            and buy_pressure >= self.config.min_aggressor_ratio
            and large_trade_count >= 1
            and price_change >= self.config.min_price_change_pct
            and book_is_fresh
            and float(book_imbalance) >= self.config.min_book_imbalance
        )
        sell_impulse = (
            volume_multiple >= self.config.volume_multiple
            and buy_pressure <= 1.0 - self.config.min_aggressor_ratio
            and large_trade_count >= 1
            and price_change <= -self.config.min_price_change_pct
            and book_is_fresh
            and float(book_imbalance) <= -self.config.min_book_imbalance
        )
        if buy_impulse or sell_impulse:
            direction = "BUY" if buy_impulse else "SELL"
            result["status"] = f"{direction}_FLOW_IMPULSE"
            result["direction"] = direction
            result["reason"] = (
                f"Flujo {direction.lower()} confirmado: {volume_multiple:.1f}x la mediana, "
                f"{large_trade_count} aggTrade(s) >= ${self.config.large_trade_quote_usd:,.0f}, "
                f"agresores {buy_pressure * 100:.0f}% compradores y libro alineado."
            )
        else:
            result["status"] = "NO_IMPULSE"
            result["reason"] = "No coinciden volumen anómalo, agresor, movimiento de precio y profundidad."
        return result


def broker_activity_proxy(
    symbol: str,
    row: Any,
    market_context: dict[str, Any],
    *,
    volume_multiple: float = 3.0,
    min_book_imbalance: float = 0.20,
    min_price_change_pct: float = 0.0003,
) -> dict[str, Any]:
    """Low-confidence MT5 activity proxy; it is not a whale/real-volume detector."""
    open_price = float(row.get("open", 0.0))
    close_price = float(row.get("close", 0.0))
    change = close_price / open_price - 1.0 if open_price > 0 else 0.0
    volume_ratio = float(row.get("volume_ratio", 0.0))
    volume_zscore = float(row.get("volume_zscore", 0.0))
    bar_delta = float(row.get("bar_delta_proxy", 0.0))
    bull_abs = bool(row.get("is_bullish_absorption", False)) or bool(row.get("is_bullish_stop_hunt", False))
    bear_abs = bool(row.get("is_bearish_absorption", False)) or bool(row.get("is_bearish_stop_hunt", False))
    book_imbalance = float(market_context.get("order_book_imbalance", 0.0))
    direction = "BUY" if (change > 0 or bull_abs) else "SELL" if (change < 0 or bear_abs) else "NEUTRAL"
    has_l2_book = abs(book_imbalance) > 1e-6
    aligned_book = (
        (book_imbalance >= min_book_imbalance if direction == "BUY" else book_imbalance <= -min_book_imbalance)
        if has_l2_book
        else ((direction == "BUY" and (bar_delta > 0 or bull_abs)) or (direction == "SELL" and (bar_delta < 0 or bear_abs)))
    )
    confirmed = (
        direction != "NEUTRAL"
        and (
            (volume_ratio >= volume_multiple and abs(change) >= min_price_change_pct and aligned_book)
            or (volume_zscore >= 2.0 and aligned_book)
            or bull_abs
            or bear_abs
        )
    )
    status_label = (
        f"{direction}_ABSORPTION_PROXY"
        if (bull_abs or bear_abs)
        else (f"{direction}_ACTIVITY_PROXY" if confirmed else "NO_PROXY_IMPULSE")
    )
    return {
        "provider": "MT5 orderflow proxy",
        "source": "tick volume + delta/absorption proxy",
        "status": status_label,
        "direction": direction if confirmed else "NEUTRAL",
        "confidence": "MEDIUM" if (bull_abs or bear_abs) else "LOW",
        "reason": (
            "Absorción/barrido institucional detectado por volumen tick y delta MT5."
            if (bull_abs or bear_abs)
            else (
                "Impulso de actividad institucional detectado por volumen tick y delta MT5."
                if confirmed
                else "Sin confluencia suficiente entre volumen tick, delta y precio."
            )
        ),
        "volume_ratio": round(volume_ratio, 2),
        "price_change_pct": round(change * 100, 4),
        "book_imbalance": round(book_imbalance, 4),
        "symbol": symbol,
        "window_seconds": 60,
    }
