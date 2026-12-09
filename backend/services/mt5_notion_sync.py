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


class MT5NotionSyncService:
    """Orchestrates read-only MT5 capture and multi-cadence Notion publishing."""

    def __init__(
        self,
        *,
        data_source: MT5DataSource,
        publisher: NotionPublisher | None = None,
        symbols: list[str] | None = None,
        cadence: SyncCadenceConfig | None = None,
        local_telemetry_path: str | Path | None = None,
        clock: Callable[[], float] | None = None,
        now_utc: Callable[[], datetime] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._data_source = data_source
        self._publisher = publisher or NullNotionPublisher()
        self._symbols = list(symbols or ["USTECm", "US500m", "US30m", "XAUUSDm", "EURUSDm", "EURJPYm"])
        self._cadence = cadence or SyncCadenceConfig()
        self._local_telemetry_path = Path(local_telemetry_path) if local_telemetry_path else None
        self._clock = clock or time.monotonic
        self._now_utc = now_utc or (lambda: datetime.now(timezone.utc))
        self._logger = logger or logging.getLogger("mt5_notion_sync")
        self.state = SyncState()

    def _safe_publish(self, stream: str, payload: dict[str, Any]) -> bool:
        try:
            ok = bool(self._publisher.publish(stream, payload))
            if not ok:
                self.state.notion_failures += 1
            return ok
        except Exception as exc:
            self.state.notion_failures += 1
            self._logger.warning("Notion publish error (%s): %s", stream, sanitize_text(str(exc)))
            return False

    def _append_local_telemetry(self, event_type: str, payload: dict[str, Any]) -> None:
        if self._local_telemetry_path is None:
            return
        self._local_telemetry_path.parent.mkdir(parents=True, exist_ok=True)
        record = {"event": event_type, "payload": payload}
        with self._local_telemetry_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def capture_high_frequency(self) -> dict[str, Any]:
        """Capture local floating MFE/MAE/giveback and risk/protection without calling Notion."""
        now_dt = self._now_utc()
        now_iso = now_dt.isoformat()
        positions = self._data_source.read_open_positions()
        active_tickets: set[int] = set()
        enriched: list[dict[str, Any]] = []
        family_exposure: dict[str, dict[str, Any]] = {}

        total_residual_risk = 0.0
        total_protected_profit = 0.0
        total_mfe = 0.0
        total_giveback = 0.0
        total_floating_pnl = 0.0

        for pos in positions:
            ticket = int(pos.get("ticket") or pos.get("identifier") or 0)
            symbol = str(pos.get("symbol") or "")
            side = "LONG" if int(pos.get("type", 0)) == 0 else "SHORT"
            volume = float(pos.get("volume") or 0.0)
            entry_price = float(pos.get("price_open") or 0.0)
            current_price = float(pos.get("price_current") or entry_price)
            sl_price = float(pos.get("sl") or 0.0)
            pnl = float(pos.get("profit") or 0.0)
            contract_size = self._data_source.get_contract_size(symbol)
            active_tickets.add(ticket)

            exc = self.state.excursions.get(ticket)
            if exc is None:
                exc = PositionExcursionState(
                    ticket=ticket,
                    symbol=symbol,
                    side=side,
                    volume=volume,
                    entry_price=entry_price,
                )
                self.state.excursions[ticket] = exc

            excursion_metrics = exc.update(pnl, now_iso)
            risk_metrics = compute_position_risk_and_protection(
                side=side,
                entry_price=entry_price,
                current_price=current_price,
                sl_price=sl_price,
                volume=volume,
                contract_size=contract_size,
                symbol=symbol,
            )

            family = classify_symbol_family(symbol)
            fam_bucket = family_exposure.setdefault(
                family,
                {
                    "positions": 0,
                    "net_lots": 0.0,
                    "floating_pnl_usd": 0.0,
                    "residual_risk_usd": 0.0,
                    "protected_profit_usd": 0.0,
                },
            )
            fam_bucket["positions"] += 1
            fam_bucket["net_lots"] = round(
                fam_bucket["net_lots"] + (volume if side == "LONG" else -volume), 4
            )
            fam_bucket["floating_pnl_usd"] = round(fam_bucket["floating_pnl_usd"] + pnl, 2)
            fam_bucket["residual_risk_usd"] = round(
                fam_bucket["residual_risk_usd"] + risk_metrics["residual_risk_usd"], 2
            )
            fam_bucket["protected_profit_usd"] = round(
                fam_bucket["protected_profit_usd"] + risk_metrics["protected_profit_usd"], 2
            )

            total_floating_pnl += pnl
            total_residual_risk += risk_metrics["residual_risk_usd"]
            total_protected_profit += risk_metrics["protected_profit_usd"]
            total_mfe += excursion_metrics["mfe_usd"]
            total_giveback += excursion_metrics["giveback_usd"]

            enriched.append(
                {
                    "ticket": ticket,
                    "symbol": symbol,
                    "family": family,
                    "side": side,
                    "volume": volume,
                    "entry_price": entry_price,
                    "current_price": current_price,
                    "sl": sl_price,
                    "tp": float(pos.get("tp") or 0.0),
                    "floating_pnl_usd": round(pnl, 2),
                    **excursion_metrics,
                    **risk_metrics,
                }
            )

        # Clean up closed tickets from active excursion tracker
        for stale_ticket in list(self.state.excursions.keys()):
            if stale_ticket not in active_tickets:
                del self.state.excursions[stale_ticket]

        snapshot = {
            "captured_at_utc": now_iso,
            "open_positions_count": len(enriched),
            "total_floating_pnl_usd": round(total_floating_pnl, 2),
            "total_mfe_usd": round(total_mfe, 2),
            "total_giveback_usd": round(total_giveback, 2),
            "total_residual_risk_usd": round(total_residual_risk, 2),
            "total_protected_profit_usd": round(total_protected_profit, 2),
            "family_exposure": family_exposure,
            "positions": enriched,
        }
        self._append_local_telemetry("high_freq_capture", snapshot)
        return snapshot

    def sync_account_and_positions(self) -> dict[str, Any]:
        """Build and publish 5m account + open positions + risk summary."""
        hf = self.capture_high_frequency()
        acct = self._data_source.read_account()
        raw_login = str(acct.get("login") or "")
        masked_login = f"***{raw_login[-4:]}" if len(raw_login) > 4 else "***"
        payload = {
            "captured_at_utc": hf["captured_at_utc"],
            "login": masked_login,
            "trade_mode": acct.get("trade_mode"),
            "balance": round(float(acct.get("balance") or 0.0), 2),
            "equity": round(float(acct.get("equity") or 0.0), 2),
            "margin": round(float(acct.get("margin") or 0.0), 2),
            "margin_free": round(float(acct.get("margin_free") or 0.0), 2),
            "margin_level": round(float(acct.get("margin_level") or 0.0), 2),
            "open_positions_count": hf["open_positions_count"],
            "total_floating_pnl_usd": hf["total_floating_pnl_usd"],
            "total_mfe_usd": hf["total_mfe_usd"],
            "total_giveback_usd": hf["total_giveback_usd"],
            "total_residual_risk_usd": hf["total_residual_risk_usd"],
            "total_protected_profit_usd": hf["total_protected_profit_usd"],
            "family_exposure": hf["family_exposure"],
            "positions": hf["positions"],
        }
        self._safe_publish("account_positions", payload)
        return payload

    def sync_closed_trades_on_change(self) -> list[dict[str, Any]]:
        """Detect newly closed deals and publish only when a change is observed."""
        deals = self._data_source.read_history_deals()
        closing_deals = [
            d for d in deals
            if int(d.get("entry", 0)) == 1 and int(d.get("ticket") or 0) > 0
        ]
        new_deals: list[dict[str, Any]] = []
        for deal in closing_deals:
            ticket = int(deal["ticket"])
            if ticket in self.state.seen_closed_deal_tickets:
                continue
            self.state.seen_closed_deal_tickets.add(ticket)
            deal_time = int(deal.get("time") or 0)
            dt_utc = datetime.fromtimestamp(deal_time, tz=timezone.utc) if deal_time > 0 else self._now_utc()
            net_pnl = (
                float(deal.get("profit") or 0.0)
                + float(deal.get("commission") or 0.0)
                + float(deal.get("swap") or 0.0)
                + float(deal.get("fee") or 0.0)
            )
            new_deals.append(
                {
                    "ticket": ticket,
                    "position_id": deal.get("position_id"),
                    "symbol": deal.get("symbol"),
                    "family": classify_symbol_family(str(deal.get("symbol") or "")),
                    "volume": float(deal.get("volume") or 0.0),
                    "price": float(deal.get("price") or 0.0),
                    "net_pnl_usd": round(net_pnl, 2),
                    "closed_at_utc": dt_utc.isoformat(),
                    "session_lima": classify_lima_session(dt_utc),
                    "comment": sanitize_text(str(deal.get("comment") or "")),
                }
            )

        if new_deals:
            payload = {
                "captured_at_utc": self._now_utc().isoformat(),
                "new_closed_count": len(new_deals),
                "deals": new_deals,
            }
            self._append_local_telemetry("closed_trades", payload)
            self._safe_publish("closed_trades", payload)
        return new_deals

    def sync_market_snapshot(self) -> dict[str, Any]:
        """Publish 15m market snapshot (bid/ask/spread) for configured symbols."""
        ticks = self._data_source.read_market_ticks(self._symbols)
        payload = {
            "captured_at_utc": self._now_utc().isoformat(),
            "symbols_count": len(ticks),
            "ticks": ticks,
        }
        self._safe_publish("market_snapshot", payload)
        return payload

    def _aggregate_deals_metrics(self, deals: list[dict[str, Any]]) -> dict[str, Any]:
        gross_profit = 0.0
        gross_loss = 0.0
        wins = 0
        losses = 0
        for d in deals:
            pnl = (
                float(d.get("profit") or 0.0)
                + float(d.get("commission") or 0.0)
                + float(d.get("swap") or 0.0)
                + float(d.get("fee") or 0.0)
            )
            if pnl > 0:
                wins += 1
                gross_profit += pnl
            else:
                losses += 1
                gross_loss += abs(pnl)
        total = wins + losses
        pf = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (round(gross_profit, 2) if gross_profit > 0 else 0.0)
        return {
            "trades_count": total,
            "wins": wins,
            "losses": losses,
            "win_rate_pct": round((wins / total * 100.0), 2) if total > 0 else 0.0,
            "net_pnl_usd": round(gross_profit - gross_loss, 2),
            "profit_factor": pf,
        }

    def sync_session_summary(self) -> dict[str, Any]:
        """Publish 1h session-level breakdown in America/Lima."""
        deals = [d for d in self._data_source.read_history_deals() if int(d.get("entry", 0)) == 1]
        by_session: dict[str, list[dict[str, Any]]] = {}
        for d in deals:
            deal_time = int(d.get("time") or 0)
            dt_utc = datetime.fromtimestamp(deal_time, tz=timezone.utc) if deal_time > 0 else self._now_utc()
            bucket = classify_lima_session(dt_utc)
            by_session.setdefault(bucket, []).append(d)

        sessions_summary = {
            session_name: self._aggregate_deals_metrics(session_deals)
            for session_name, session_deals in sorted(by_session.items())
        }
        payload = {
            "captured_at_utc": self._now_utc().isoformat(),
            "timezone": "America/Lima",
            "sessions": sessions_summary,
        }
        self._safe_publish("session_summary", payload)
        return payload

    def sync_daily_consolidation(self) -> dict[str, Any]:
        """Publish end-of-day consolidated performance report."""
        now_dt = self._now_utc()
        lima_date = now_dt.astimezone(LIMA_TZ).date().isoformat()
        acct = self._data_source.read_account()
        deals = [d for d in self._data_source.read_history_deals() if int(d.get("entry", 0)) == 1]
        metrics = self._aggregate_deals_metrics(deals)
        payload = {
            "captured_at_utc": now_dt.isoformat(),
            "date_lima": lima_date,
            "balance": round(float(acct.get("balance") or 0.0), 2),
            "equity": round(float(acct.get("equity") or 0.0), 2),
            **metrics,
        }
        self.state.last_daily_consolidation_date = lima_date
        self._append_local_telemetry("daily_consolidation", payload)
        self._safe_publish("daily_consolidation", payload)
        return payload

    def run_once(self) -> dict[str, Any]:
        """Evaluate all cadences and execute due tasks without blocking execution."""
        now_mono = self._clock()
        now_dt = self._now_utc()
        now_lima = now_dt.astimezone(LIMA_TZ)
        executed: list[str] = []

        if self.state.last_high_freq_ts == 0.0 or (now_mono - self.state.last_high_freq_ts) >= self._cadence.high_freq_capture_seconds:
            self.capture_high_frequency()
            self.state.last_high_freq_ts = now_mono
            executed.append("high_freq_capture")

        if self.state.last_account_sync_ts == 0.0 or (now_mono - self.state.last_account_sync_ts) >= self._cadence.account_positions_seconds:
            self.sync_account_and_positions()
            self.state.last_account_sync_ts = now_mono
            executed.append("account_positions")

        new_closed = self.sync_closed_trades_on_change()
        if new_closed:
            executed.append("closed_trades")

        if self.state.last_market_sync_ts == 0.0 or (now_mono - self.state.last_market_sync_ts) >= self._cadence.market_snapshot_seconds:
            self.sync_market_snapshot()
            self.state.last_market_sync_ts = now_mono
            executed.append("market_snapshot")

        if self.state.last_session_sync_ts == 0.0 or (now_mono - self.state.last_session_sync_ts) >= self._cadence.session_summary_seconds:
            self.sync_session_summary()
            self.state.last_session_sync_ts = now_mono
            executed.append("session_summary")

        today_lima = now_lima.date().isoformat()
        due_daily = (
            self.state.last_daily_consolidation_date != today_lima
            and (
                now_lima.hour > self._cadence.daily_consolidation_hour_lima
                or (
                    now_lima.hour == self._cadence.daily_consolidation_hour_lima
                    and now_lima.minute >= self._cadence.daily_consolidation_minute_lima
                )
            )
        )
        if due_daily:
            self.sync_daily_consolidation()
            executed.append("daily_consolidation")

        return {"executed": executed, "notion_failures": self.state.notion_failures}
