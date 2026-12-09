import sqlite3
from datetime import datetime, timezone

import pytest

from backend.v3.prospective_trace import ProspectiveTraceStore, TraceMode


def _iso(hour: int, minute: int = 0) -> str:
    return datetime(2026, 12, 8, hour, minute, 0, tzinfo=timezone.utc).isoformat()


def test_telemetry_delta_fields_and_long_slippage(tmp_path):
    db_path = tmp_path / "trace_long.db"
    store = ProspectiveTraceStore(db_path=db_path, freeze_timestamp_utc=_iso(0))
    try:
        rec = store.record_decision(
            decision_id="dec-long-1",
            account_id="demo-1",
            mode=TraceMode.SHADOW,
            symbol="XAUUSDm",
            engine="champion",
            direction="LONG",
            approved=True,
            bar_timestamp_utc=_iso(1, 0),
            decision_timestamp_utc=_iso(1, 1),
            regime="TRENDING_BULL",
            session="LONDON",
            entry_price_ref=2650.00,
            stop_loss_price=2640.00,
            take_profit_price=2670.00,
            volume_lots=0.02,
            risk_usd=20.0,
            score=78.5,
            execution_mode="DEMO",
        )
        assert rec.score == pytest.approx(78.5)
        assert rec.execution_mode == "DEMO"
        assert rec.slippage is None

        store.link_order(decision_id="dec-long-1", order_id="ord-1", order_timestamp_utc=_iso(1, 2))
        filled = store.link_deal(
            order_id="ord-1",
            deal_id="deal-in-1",
            entry_type="IN",
            volume=0.02,
            price=2650.35,
            position_id="pos-1",
            deal_timestamp_utc=_iso(1, 3),
        )
        # Adverse BUY slippage: fill - ref = +0.35
        assert filled.slippage == pytest.approx(0.35)

        closed = store.record_close(
            position_id="pos-1",
            close_deal_id="deal-out-1",
            close_price=2665.00,
            closed_volume=0.02,
            close_reason="TP",
            close_timestamp_utc=_iso(1, 30),
            gross_pnl_usd=29.30,
            commission_usd=-0.20,
            mfe_usd=31.50,
            mae_usd=-4.20,
        )
        assert closed.outcome is not None
        assert closed.outcome.mfe_usd == pytest.approx(31.50)
        assert closed.outcome.mae_usd == pytest.approx(-4.20)
        assert store.verify_chain("dec-long-1").valid is True

        loaded = store.get_by_decision_id("dec-long-1")
        assert loaded is not None
        assert loaded.score == pytest.approx(78.5)
        assert loaded.slippage == pytest.approx(0.35)
        assert loaded.execution_mode == "DEMO"
        assert loaded.outcome is not None
        assert loaded.outcome.mfe_usd == pytest.approx(31.50)
        assert loaded.outcome.mae_usd == pytest.approx(-4.20)
    finally:
        store.close()


def test_short_slippage_sign_and_none_defaults(tmp_path):
    db_path = tmp_path / "trace_short.db"
    store = ProspectiveTraceStore(db_path=db_path, freeze_timestamp_utc=_iso(0))
    try:
        rec = store.record_decision(
            decision_id="dec-short-1",
            account_id="demo-1",
            mode=TraceMode.SHADOW,
            symbol="XAUUSDm",
            engine="v3",
            direction="SHORT",
            approved=True,
            bar_timestamp_utc=_iso(2, 0),
            decision_timestamp_utc=_iso(2, 1),
            entry_price_ref=2650.00,
            volume_lots=0.02,
            risk_usd=20.0,
        )
        assert rec.score is None
        assert rec.execution_mode is None

        store.link_order(decision_id="dec-short-1", order_id="ord-2", order_timestamp_utc=_iso(2, 2))
        filled = store.link_deal(
            order_id="ord-2",
            deal_id="deal-in-2",
            entry_type="IN",
            volume=0.02,
            price=2649.60,
            position_id="pos-2",
            deal_timestamp_utc=_iso(2, 3),
        )
        # Adverse SELL slippage: ref - fill = +0.40
        assert filled.slippage == pytest.approx(0.40)

        closed = store.record_close(
            position_id="pos-2",
            close_deal_id="deal-out-2",
            close_price=2640.00,
            closed_volume=0.02,
            close_reason="TP",
            close_timestamp_utc=_iso(2, 20),
            gross_pnl_usd=19.20,
        )
        assert closed.outcome is not None
        assert closed.outcome.mfe_usd is None
        assert closed.outcome.mae_usd is None
    finally:
        store.close()


def test_legacy_sqlite_migration_adds_new_columns(tmp_path):
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE prospective_traces (
            decision_id TEXT PRIMARY KEY,
            account_id TEXT NOT NULL,
            mode TEXT NOT NULL,
            symbol TEXT NOT NULL,
            status TEXT NOT NULL,
            approved INTEGER NOT NULL,
            order_id TEXT,
            entry_deal_id TEXT,
            position_id TEXT,
            close_deal_id TEXT,
            bar_timestamp_utc TEXT NOT NULL,
            decision_timestamp_utc TEXT NOT NULL,
            close_timestamp_utc TEXT,
            net_pnl_usd REAL,
            pnl_r REAL,
            learning_eligible INTEGER NOT NULL DEFAULT 0,
            chain_hash TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            updated_at_utc TEXT NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()

    store = ProspectiveTraceStore(db_path=db_path)
    try:
        cols = {
            row[1]
            for row in store._conn.execute("PRAGMA table_info(prospective_traces)").fetchall()
        }
        assert {"score", "slippage", "execution_mode", "mfe_usd", "mae_usd"}.issubset(cols)
    finally:
        store.close()


def test_partial_close_features_hash_and_latency(tmp_path):
    import time

    db_path = tmp_path / "trace_perf.db"
    store = ProspectiveTraceStore(db_path=db_path, freeze_timestamp_utc=_iso(0))
    try:
        t0 = time.perf_counter()
        rec = store.record_decision(
            decision_id="dec-partial-1",
            account_id="demo-1",
            mode=TraceMode.SHADOW,
            symbol="USTECm",
            engine="champion",
            direction="LONG",
            approved=True,
            bar_timestamp_utc=_iso(3, 0),
            decision_timestamp_utc=_iso(3, 1),
            entry_price_ref=21000.0,
            volume_lots=0.04,
            risk_usd=20.0,
            features_24d=[0.1] * 24,
            score=82.0,
            execution_mode="DEMO",
        )
        assert len(rec.features_hash) == 64
        assert rec.features_values == tuple([0.1] * 24)

        store.link_order(decision_id="dec-partial-1", order_id="ord-p1", order_timestamp_utc=_iso(3, 2))
        store.link_deal(
            order_id="ord-p1",
            deal_id="deal-p-in",
            entry_type="IN",
            volume=0.04,
            price=21001.0,
            position_id="pos-p1",
            deal_timestamp_utc=_iso(3, 3),
        )
        part = store.record_close(
            position_id="pos-p1",
            close_deal_id="deal-p-out1",
            close_price=21020.0,
            closed_volume=0.02,
            close_reason="PARTIAL_TP",
            close_timestamp_utc=_iso(3, 10),
            gross_pnl_usd=15.0,
            partial=True,
        )
        assert part.outcome is None
        final = store.record_close(
            position_id="pos-p1",
            close_deal_id="deal-p-out2",
            close_price=21030.0,
            closed_volume=0.02,
            close_reason="TP",
            close_timestamp_utc=_iso(3, 20),
            gross_pnl_usd=20.0,
            mfe_usd=36.0,
            mae_usd=-3.0,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert final.outcome is not None
        assert final.outcome.net_pnl_usd == pytest.approx(35.0)
        assert final.outcome.mfe_usd == pytest.approx(36.0)
        assert final.outcome.mae_usd == pytest.approx(-3.0)
        assert store.verify_chain("dec-partial-1").valid is True
        assert elapsed_ms < 250.0
    finally:
        store.close()


def test_trace_mode_mapping_and_manual_close(tmp_path):
    db_path = tmp_path / "trace_manual.db"
    store = ProspectiveTraceStore(db_path=db_path, freeze_timestamp_utc=_iso(0))
    try:
        rec = store.record_decision(
            decision_id="dec-demo-1",
            account_id="demo-1",
            mode=TraceMode.DEMO,
            symbol="EURUSDm",
            engine="champion",
            direction="LONG",
            approved=True,
            bar_timestamp_utc=_iso(4, 0),
            decision_timestamp_utc=_iso(4, 1),
            entry_price_ref=1.0850,
            volume_lots=0.02,
            risk_usd=20.0,
            execution_mode="DEMO",
        )
        assert rec.mode == TraceMode.DEMO
        store.link_order(decision_id="dec-demo-1", order_id="ord-m1", order_timestamp_utc=_iso(4, 2))
        store.link_deal(
            order_id="ord-m1",
            deal_id="deal-m-in",
            entry_type="IN",
            volume=0.02,
            price=1.0851,
            position_id="pos-m1",
            deal_timestamp_utc=_iso(4, 3),
        )
        closed = store.record_close(
            position_id="pos-m1",
            close_deal_id="deal-m-out",
            close_price=1.0840,
            closed_volume=0.02,
            close_reason="MANUAL",
            close_timestamp_utc=_iso(4, 15),
            gross_pnl_usd=-2.0,
        )
        assert closed.outcome is not None
        assert closed.outcome.close_reason == "MANUAL"
    finally:
        store.close()


def test_manifest_has_49_original_and_7_derived_m3():
    import json
    from pathlib import Path

    m = json.loads(Path("data/historical/v1/manifest.json").read_text(encoding="utf-8"))
    assert len(m["datasets"]) == 49
    assert len(m.get("derived_datasets", [])) == 7
    assert sum(x["bars"] for x in m["derived_datasets"]) == 233604
