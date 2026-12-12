"""Independent, read-only MT5 live monitoring and Notion telemetry sync service.

Design invariants:
- Strictly read-only against MT5 (never places, modifies, or closes orders).
- Completely decoupled from trading execution (Notion failures or missing tokens
  never block local telemetry capture or bot execution).
- Never stores, logs, or publishes API keys or credentials.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Protocol
from zoneinfo import ZoneInfo

LIMA_TZ = ZoneInfo("America/Lima")

_SECRET_PATTERNS = (
    re.compile(r"(ntn_[A-Za-z0-9_\-]{8,})"),
    re.compile(r"(secret_[A-Za-z0-9_\-]{8,})"),
    re.compile(r"(Bearer\s+[A-Za-z0-9_\-\.]{8,})", re.IGNORECASE),
    re.compile(r"(sk-[A-Za-z0-9_\-]{8,})"),
)

SYMBOL_FAMILY_MAP: dict[str, str] = {
    "USTECm": "indices_us",
    "US500m": "indices_us",
    "US30m": "indices_us",
    "EURUSDm": "forex_usd_jpy",
    "EURJPYm": "forex_usd_jpy",
    "GBPUSDm": "forex_usd_jpy",
    "USDJPYm": "forex_usd_jpy",
    "XAUUSDm": "metals",
    "XAGUSDm": "metals",
    "XRPUSDm": "crypto",
    "XRPUSDTm": "crypto",
    "BTCUSDm": "crypto",
    "BTCUSDTm": "crypto",
}


def sanitize_text(text: str) -> str:
    """Mask any token-like substring before logging or persisting diagnostics."""
    cleaned = str(text or "")
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    return cleaned


def contains_secret(payload: Any) -> bool:
    """Return True if serialized payload contains any recognizable secret pattern."""
    raw = json.dumps(payload, ensure_ascii=False, default=str)
    return any(pattern.search(raw) for pattern in _SECRET_PATTERNS)


def classify_symbol_family(symbol: str) -> str:
    """Classify a broker symbol into its correlation family."""
    clean = str(symbol or "").strip()
    if clean in SYMBOL_FAMILY_MAP:
        return SYMBOL_FAMILY_MAP[clean]
    upper = clean.upper()
    if any(tag in upper for tag in ("USTEC", "NAS", "US500", "SPX", "US30", "DJI")):
        return "indices_us"
    if any(tag in upper for tag in ("XAU", "XAG", "GOLD", "SILVER")):
        return "metals"
    if any(tag in upper for tag in ("BTC", "ETH", "XRP", "SOL")):
        return "crypto"
    if any(tag in upper for tag in ("EUR", "GBP", "JPY", "AUD", "CAD", "CHF", "NZD")):
        return "forex_usd_jpy"
    return "other"


def classify_lima_session(dt_utc: datetime) -> str:
    """Classify a UTC datetime into an America/Lima trading session bucket."""
    local_dt = dt_utc.astimezone(LIMA_TZ)
    hour = local_dt.hour
    if 0 <= hour <= 4:
        return "madrugada_00_04"
    if 5 <= hour <= 11:
        return "manana_05_11"
    if 12 <= hour <= 17:
        return "tarde_12_17"
    return "noche_18_23"


def compute_position_risk_and_protection(
    *,
    side: str,
    entry_price: float,
    current_price: float,
    sl_price: float,
    volume: float,
    contract_size: float,
    symbol: str,
) -> dict[str, float]:
    """Compute residual risk vs protected profit in USD from SL relative to entry.

    - residual_risk_usd > 0 when SL is on the losing side of entry.
    - protected_profit_usd > 0 when SL has been trailed/moved past entry into profit.
    """
    if volume <= 0 or contract_size <= 0 or entry_price <= 0 or sl_price <= 0:
        return {"residual_risk_usd": 0.0, "protected_profit_usd": 0.0}

    is_long = str(side).upper() in {"LONG", "BUY", "0"}
    signed_diff = (sl_price - entry_price) if is_long else (entry_price - sl_price)
    usd_delta = signed_diff * volume * contract_size
    if "JPY" in str(symbol).upper() and current_price > 0:
        usd_delta /= current_price

    if usd_delta < 0:
        return {
            "residual_risk_usd": round(abs(usd_delta), 2),
            "protected_profit_usd": 0.0,
        }
    return {
        "residual_risk_usd": 0.0,
        "protected_profit_usd": round(usd_delta, 2),
    }


@dataclass(frozen=True)
class SyncCadenceConfig:
    """Cadences (in seconds) for local capture and Notion syncs."""

    high_freq_capture_seconds: float = 10.0
    account_positions_seconds: float = 300.0
    market_snapshot_seconds: float = 900.0
    session_summary_seconds: float = 3600.0
    daily_consolidation_hour_lima: int = 23
    daily_consolidation_minute_lima: int = 55


@dataclass
class PositionExcursionState:
    """Tracks high-frequency MFE/MAE and giveback for an open position."""

    ticket: int
    symbol: str
    side: str
    volume: float
    entry_price: float
    mfe_usd: float = 0.0
    mae_usd: float = 0.0
    last_pnl_usd: float = 0.0
    mfe_updated_at_utc: str = ""
    samples_count: int = 0

    def update(self, pnl_usd: float, timestamp_utc: str) -> dict[str, float]:
        self.samples_count += 1
        self.last_pnl_usd = float(pnl_usd)
        if pnl_usd > self.mfe_usd:
            self.mfe_usd = float(pnl_usd)
            self.mfe_updated_at_utc = timestamp_utc
        if pnl_usd < self.mae_usd:
            self.mae_usd = float(pnl_usd)

        giveback_usd = max(0.0, self.mfe_usd - pnl_usd) if self.mfe_usd > 0 else 0.0
        giveback_pct = (giveback_usd / self.mfe_usd * 100.0) if self.mfe_usd > 0 else 0.0
        return {
            "mfe_usd": round(self.mfe_usd, 2),
            "mae_usd": round(self.mae_usd, 2),
            "giveback_usd": round(giveback_usd, 2),
            "giveback_pct": round(giveback_pct, 2),
        }


class MT5DataSource(Protocol):
    """Read-only abstraction over MT5 terminal or snapshot fixtures."""

    def read_account(self) -> dict[str, Any]: ...
    def read_open_positions(self) -> list[dict[str, Any]]: ...
    def read_history_deals(self) -> list[dict[str, Any]]: ...
    def read_market_ticks(self, symbols: list[str]) -> list[dict[str, Any]]: ...
    def get_contract_size(self, symbol: str) -> float: ...


class NotionPublisher(Protocol):
    """Destination interface for Notion telemetry updates."""

    def publish(self, stream: str, payload: dict[str, Any]) -> bool: ...


class SnapshotMT5DataSource:
    """Read-only MT5DataSource backed by a captured mt5_snapshot.json dictionary."""

    def __init__(self, snapshot: Mapping[str, Any]) -> None:
        self._snapshot = dict(snapshot)
        self._specs = dict(snapshot.get("symbol_specs") or {})

    @classmethod
    def from_file(cls, path: str | Path) -> "SnapshotMT5DataSource":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(data)

    def read_account(self) -> dict[str, Any]:
        return dict(self._snapshot.get("account") or {})

    def read_open_positions(self) -> list[dict[str, Any]]:
        return [dict(item) for item in (self._snapshot.get("open_positions") or [])]

    def read_history_deals(self) -> list[dict[str, Any]]:
        return [dict(item) for item in (self._snapshot.get("history_deals") or [])]

    def read_market_ticks(self, symbols: list[str]) -> list[dict[str, Any]]:
        ticks: list[dict[str, Any]] = []
        positions_by_sym = {
            str(p.get("symbol")): p for p in (self._snapshot.get("open_positions") or [])
        }
        for sym in symbols:
            spec = self._specs.get(sym) or {}
            pos = positions_by_sym.get(sym) or {}
            bid = float(spec.get("bid") or pos.get("price_current") or 0.0)
            ask = float(spec.get("ask") or pos.get("price_current") or 0.0)
            ticks.append(
                {
                    "symbol": sym,
                    "bid": bid,
                    "ask": ask,
                    "spread": round(max(0.0, ask - bid), 6),
                    "last": float(pos.get("price_current") or bid or 0.0),
                    "captured_at_utc": self._snapshot.get("captured_at_utc"),
                }
            )
        return ticks

    def get_contract_size(self, symbol: str) -> float:
        spec = self._specs.get(symbol) or {}
        if spec.get("trade_contract_size"):
            return float(spec["trade_contract_size"])
        upper = str(symbol).upper()
        if "EURUSD" in upper or "GBPUSD" in upper or "EURJPY" in upper or "USDJPY" in upper:
            return 100000.0
        if "XAU" in upper:
            return 100.0
        return 1.0


class LiveMT5ReadOnlyDataSource:
    """Strictly read-only MT5 terminal reader using the local MetaTrader5 package."""

    def __init__(self, terminal_path: str | None = None) -> None:
        self._terminal_path = (terminal_path or "").strip()

    def _mt5(self) -> Any:
        import MetaTrader5 as mt5  # type: ignore

        ok = mt5.initialize(self._terminal_path, timeout=15000) if self._terminal_path else mt5.initialize(timeout=15000)
        if not ok:
            raise RuntimeError(f"MT5 read-only initialize failed: {mt5.last_error()}")
        return mt5

    def read_account(self) -> dict[str, Any]:
        mt5 = self._mt5()
        info = mt5.account_info()
        return info._asdict() if info is not None else {}

    def read_open_positions(self) -> list[dict[str, Any]]:
        mt5 = self._mt5()
        positions = mt5.positions_get() or ()
        return [p._asdict() for p in positions]

    def read_history_deals(self) -> list[dict[str, Any]]:
        mt5 = self._mt5()
        now = datetime.now(timezone.utc)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        deals = mt5.history_deals_get(start, now) or ()
        return [d._asdict() for d in deals]

    def read_market_ticks(self, symbols: list[str]) -> list[dict[str, Any]]:
        mt5 = self._mt5()
        out: list[dict[str, Any]] = []
        for sym in symbols:
            tick = mt5.symbol_info_tick(sym)
            if tick is None:
                continue
            d = tick._asdict()
            bid = float(d.get("bid") or 0.0)
            ask = float(d.get("ask") or 0.0)
            out.append(
                {
                    "symbol": sym,
                    "bid": bid,
                    "ask": ask,
                    "spread": round(max(0.0, ask - bid), 6),
                    "last": float(d.get("last") or ((bid + ask) / 2.0 if bid and ask else 0.0)),
                    "time": d.get("time"),
                }
            )
        return out

    def get_contract_size(self, symbol: str) -> float:
        mt5 = self._mt5()
        info = mt5.symbol_info(symbol)
        if info is not None and getattr(info, "trade_contract_size", 0):
            return float(info.trade_contract_size)
        return 1.0


class NullNotionPublisher:
    """Dry-run / offline publisher when Notion is disabled or token is absent."""

    def __init__(self) -> None:
        self.published: list[tuple[str, dict[str, Any]]] = []

    def publish(self, stream: str, payload: dict[str, Any]) -> bool:
        if contains_secret(payload):
            raise ValueError("Refusing to publish payload containing secret pattern")
        self.published.append((stream, payload))
        return True


class HttpNotionPublisher:
    """Minimal Notion REST publisher reading API key exclusively from env."""

    def __init__(
        self,
        *,
        database_ids: Mapping[str, str] | None = None,
        token_env_var: str = "NOTION_API_KEY",
        timeout_seconds: float = 8.0,
        logger: logging.Logger | None = None,
    ) -> None:
        self._database_ids = dict(database_ids or {})
        self._token_env_var = token_env_var
        self._timeout_seconds = timeout_seconds
        self._logger = logger or logging.getLogger("mt5_notion_sync")

    def publish(self, stream: str, payload: dict[str, Any]) -> bool:
        token = os.environ.get(self._token_env_var, "").strip()
        db_id = self._database_ids.get(stream, "").strip()
        if not token or not db_id:
            return False
        if contains_secret(payload):
            self._logger.error("Blocked Notion publish for stream=%s: secret detected in payload", stream)
            return False

        body = json.dumps(
            {
                "parent": {"database_id": db_id},
                "properties": {
                    "Stream": {"title": [{"text": {"content": f"{stream} @ {payload.get('captured_at_utc', '')}"}}]},
                    "Summary": {"rich_text": [{"text": {"content": json.dumps(payload, ensure_ascii=False)[:1900]}}]},
                },
            },
            ensure_ascii=False,
        ).encode("utf-8")

        req = urllib.request.Request(
            "https://api.notion.com/v1/pages",
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Notion-Version": "2022-06-28",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout_seconds) as resp:
                return 200 <= getattr(resp, "status", 200) < 300
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            self._logger.warning("Notion publish failed for stream=%s: %s", stream, sanitize_text(str(exc)))
            return False


@dataclass
class SyncState:
    """In-memory scheduler and excursion state for mt5_notion_sync."""

    last_account_sync_ts: float = 0.0
    last_market_sync_ts: float = 0.0
    last_session_sync_ts: float = 0.0
    last_high_freq_ts: float = 0.0
    last_daily_consolidation_date: str = ""
    seen_closed_deal_tickets: set[int] = field(default_factory=set)
    excursions: dict[int, PositionExcursionState] = field(default_factory=dict)
    notion_failures: int = 0

__all__ = [
    "LIMA_TZ",
    "SYMBOL_FAMILY_MAP",
    "sanitize_text",
    "contains_secret",
    "classify_symbol_family",
    "classify_lima_session",
    "compute_position_risk_and_protection",
    "SyncCadenceConfig",
    "PositionExcursionState",
    "MT5DataSource",
    "NotionPublisher",
    "SnapshotMT5DataSource",
    "LiveMT5ReadOnlyDataSource",
    "NullNotionPublisher",
    "HttpNotionPublisher",
    "SyncState",
]
