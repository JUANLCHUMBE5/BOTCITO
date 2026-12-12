"""Independent, read-only MT5 live monitoring and Notion telemetry sync service.

Orquestador del sync; modelos, data sources y publishers viven en
mt5_notion_sync_models.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from backend.services.mt5_notion_sync_models import *  # noqa: F401,F403

logger = logging.getLogger("mt5_notion_sync")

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

__all__ = ["MT5NotionSyncService"]
