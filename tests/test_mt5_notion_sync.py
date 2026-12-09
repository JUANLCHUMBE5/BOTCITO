"""Offline unit tests for backend.services.mt5_notion_sync using read-only snapshots and mocks."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.services.mt5_notion_sync import (
    MT5NotionSyncService,
    NullNotionPublisher,
    SnapshotMT5DataSource,
    SyncCadenceConfig,
    classify_symbol_family,
    compute_position_risk_and_protection,
    contains_secret,
    sanitize_text,
)

SNAPSHOT_PATH = (
    Path(__file__).resolve().parents[2]
    / "xrp-trading-bot"
    / "research"
    / "botxrp_master_audit"
    / "snapshots"
    / "20261204_0105"
    / "mt5_snapshot.json"
)


class MutableSnapshotSource(SnapshotMT5DataSource):
    """Mutable wrapper for simulating tick/deal changes without touching live MT5."""

    def set_open_positions(self, positions: list[dict]) -> None:
        self._snapshot["open_positions"] = positions

    def set_history_deals(self, deals: list[dict]) -> None:
        self._snapshot["history_deals"] = deals


class FailingNotionPublisher:
    def publish(self, stream: str, payload: dict) -> bool:
        raise RuntimeError("Notion API 503 with Bearer ntn_fake_secret_token_123456")


def test_snapshot_source_loads_captured_mt5_data():
    if not SNAPSHOT_PATH.exists():
        pytest.skip("Snapshot fixture not present")
    source = SnapshotMT5DataSource.from_file(SNAPSHOT_PATH)
    acct = source.read_account()
    positions = source.read_open_positions()
    deals = source.read_history_deals()

    assert acct["login"] == 480694529
    assert acct["balance"] == pytest.approx(301.08)
    assert acct["equity"] == pytest.approx(299.84)
    assert len(positions) == 1
    assert positions[0]["symbol"] == "EURUSDm"
    assert len(deals) == 35


def test_high_frequency_mfe_and_giveback_without_notion_calls(tmp_path):
    source = MutableSnapshotSource(
        {
            "captured_at_utc": "2026-12-04T06:05:41+00:00",
            "account": {"login": 480694529, "balance": 301.08, "equity": 301.08},
            "open_positions": [
                {
                    "ticket": 792696983,
                    "symbol": "EURUSDm",
                    "type": 1,
                    "volume": 0.04,
                    "price_open": 1.08094,
                    "price_current": 1.08050,
                    "sl": 1.08267,
                    "tp": 1.07555,
                    "profit": 1.76,
                }
            ],
            "history_deals": [],
        }
    )
    publisher = NullNotionPublisher()
    telemetry_file = tmp_path / "telemetry.jsonl"
    svc = MT5NotionSyncService(
        data_source=source,
        publisher=publisher,
        local_telemetry_path=telemetry_file,
    )

    # Sample 1: floating +1.76 -> MFE = 1.76
    snap1 = svc.capture_high_frequency()
    assert snap1["total_mfe_usd"] == pytest.approx(1.76)
    assert snap1["total_giveback_usd"] == pytest.approx(0.0)
    assert publisher.published == []  # High-freq capture never calls Notion

    # Sample 2: floating rises to +10.00 -> MFE = 10.00
    pos = source.read_open_positions()[0]
    pos["profit"] = 10.0
    source.set_open_positions([pos])
    snap2 = svc.capture_high_frequency()
    assert snap2["total_mfe_usd"] == pytest.approx(10.0)
    assert snap2["total_giveback_usd"] == pytest.approx(0.0)

    # Sample 3: floating pulls back to +6.50 -> giveback = 3.50 (35%)
    pos["profit"] = 6.5
    source.set_open_positions([pos])
    snap3 = svc.capture_high_frequency()
    assert snap3["total_mfe_usd"] == pytest.approx(10.0)
    assert snap3["total_giveback_usd"] == pytest.approx(3.5)
    assert snap3["positions"][0]["giveback_pct"] == pytest.approx(35.0)
    assert telemetry_file.exists()
    assert len(telemetry_file.read_text(encoding="utf-8").splitlines()) == 3


def test_residual_risk_vs_protected_profit_and_family_classification():
    # SHORT EURUSDm with SL above entry -> residual risk > 0, protected = 0
    risk_open = compute_position_risk_and_protection(
        side="SHORT",
        entry_price=1.08094,
        current_price=1.08125,
        sl_price=1.08267,
        volume=0.04,
        contract_size=100000.0,
        symbol="EURUSDm",
    )
    assert risk_open["residual_risk_usd"] == pytest.approx(6.92, abs=0.02)
    assert risk_open["protected_profit_usd"] == 0.0

    # SHORT EURUSDm with SL trailed below entry -> residual risk = 0, protected > 0
    risk_locked = compute_position_risk_and_protection(
        side="SHORT",
        entry_price=1.08094,
        current_price=1.07800,
        sl_price=1.07950,
        volume=0.04,
        contract_size=100000.0,
        symbol="EURUSDm",
    )
    assert risk_locked["residual_risk_usd"] == 0.0
    assert risk_locked["protected_profit_usd"] == pytest.approx(5.76, abs=0.02)

    assert classify_symbol_family("USTECm") == "indices_us"
    assert classify_symbol_family("EURJPYm") == "forex_usd_jpy"
    assert classify_symbol_family("XAUUSDm") == "metals"
    assert classify_symbol_family("BTCUSDTm") == "crypto"


def test_cadences_and_closed_trade_change_detection():
    base_snapshot = {
        "captured_at_utc": "2026-12-04T06:05:41+00:00",
        "account": {"login": 480694529, "balance": 301.08, "equity": 299.84},
        "open_positions": [],
        "history_deals": [
            {
                "ticket": 629903009,
                "entry": 1,
                "symbol": "USTECm",
                "volume": 0.07,
                "price": 27627.8,
                "profit": 15.0,
                "commission": 0.0,
                "swap": 0.0,
                "fee": 0.0,
                "time": 1796335041,
            }
        ],
    }
    source = MutableSnapshotSource(base_snapshot)
    publisher = NullNotionPublisher()
    clock_state = {"mono": 1000.0, "dt": datetime(2026, 12, 4, 15, 0, 0, tzinfo=timezone.utc)}

    svc = MT5NotionSyncService(
        data_source=source,
        publisher=publisher,
        cadence=SyncCadenceConfig(),
        clock=lambda: clock_state["mono"],
        now_utc=lambda: clock_state["dt"],
    )

    # First run triggers all periodic streams + initial closed deal
    res1 = svc.run_once()
    assert set(res1["executed"]) == {
        "high_freq_capture",
        "account_positions",
        "closed_trades",
        "market_snapshot",
        "session_summary",
    }

    # 2 seconds later: nothing due, no duplicate closed deal
    clock_state["mono"] += 2.0
    res2 = svc.run_once()
    assert res2["executed"] == []

    # +300s: high_freq + account_positions due
    clock_state["mono"] += 300.0
    res3 = svc.run_once()
    assert res3["executed"] == ["high_freq_capture", "account_positions"]

    # New closed deal arrives -> closed_trades triggers immediately
    deals = source.read_history_deals()
    deals.append(
        {
            "ticket": 629903999,
            "entry": 1,
            "symbol": "US500m",
            "volume": 0.2,
            "price": 7410.0,
            "profit": 12.5,
            "commission": 0.0,
            "swap": 0.0,
            "fee": 0.0,
            "time": 1796335500,
        }
    )
    source.set_history_deals(deals)
    clock_state["mono"] += 15.0
    res4 = svc.run_once()
    assert "closed_trades" in res4["executed"]

    # 23:55 America/Lima -> 04:55 UTC next day triggers daily_consolidation once
    clock_state["dt"] = datetime(2026, 12, 5, 4, 55, 0, tzinfo=timezone.utc)
    clock_state["mono"] += 3600.0
    res5 = svc.run_once()
    assert "daily_consolidation" in res5["executed"]

    # Immediate re-run on same Lima date does not duplicate daily_consolidation
    clock_state["mono"] += 15.0
    res6 = svc.run_once()
    assert "daily_consolidation" not in res6["executed"]


def test_notion_failure_does_not_break_local_capture_and_secrets_are_redacted(tmp_path):
    source = SnapshotMT5DataSource(
        {
            "account": {"login": 480694529, "balance": 301.08, "equity": 299.84},
            "open_positions": [],
            "history_deals": [],
        }
    )
    telemetry_file = tmp_path / "telemetry.jsonl"
    svc = MT5NotionSyncService(
        data_source=source,
        publisher=FailingNotionPublisher(),
        local_telemetry_path=telemetry_file,
    )

    res = svc.run_once()
    assert res["notion_failures"] >= 1
    assert telemetry_file.exists()

    masked = sanitize_text("Failed with Bearer ntn_secret_value_12345 and sk-abcdef123456")
    assert "ntn_secret_value_12345" not in masked
    assert "sk-abcdef123456" not in masked
    assert contains_secret({"token": "ntn_1234567890abcdef"}) is True
    assert contains_secret({"balance": 301.08}) is False
