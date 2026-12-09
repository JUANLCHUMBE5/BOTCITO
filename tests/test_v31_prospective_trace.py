"""Unit tests for isolated BOTXRP Shadow & Demo prospective traceability."""
from __future__ import annotations

from pathlib import Path
import sqlite3

import pytest

from backend.v3.prospective_trace import (
    ProspectiveTraceStore,
    TraceCausalityError,
    TraceError,
    TraceIntegrityError,
    TraceMode,
    TraceNotFoundError,
    TraceStatus,
)


FREEZE_UTC = "2026-12-04T18:55:00Z"


def test_full_demo_lifecycle_with_partial_and_final_close_and_all_lookups(tmp_path: Path) -> None:
    db_file = tmp_path / "prospective_trace.sqlite"
    store = ProspectiveTraceStore(db_file, freeze_timestamp_utc=FREEZE_UTC)
    try:
        dec = store.record_decision(
            decision_id="dec_demo_001",
            account_id="demo_main",
            mode=TraceMode.DEMO,
            symbol="USTECm",
            engine="zone_bos_retest_m5_long",
            direction="LONG",
            bar_timestamp_utc="2026-12-05T14:30:00Z",
            decision_timestamp_utc="2026-12-05T14:30:02Z",
            approved=True,
            regime="STRONG_TREND_BULLISH",
            session="US_CASH_MARKET",
            asset_family="indices",
            entry_price_ref=21500.0,
            stop_loss_price=21450.0,
            take_profit_price=21600.0,
            volume_lots=0.10,
            risk_usd=10.0,
            features_24d=[0.1] * 24,
            rag_observed_only={"would_veto": False, "delta": 0.0},
            ml_observed_only={"prob": 0.58},
        )
        assert dec.status == TraceStatus.DECISION_RECORDED
        assert dec.features_hash

        ord_rec = store.link_order(
            "dec_demo_001",
            "ord_mt5_9001",
            order_timestamp_utc="2026-12-05T14:30:03Z",
        )
        assert ord_rec.status == TraceStatus.ORDER_SUBMITTED
        assert ord_rec.order_sent is True

        deal_in = store.link_deal(
            order_id="ord_mt5_9001",
            deal_id="deal_mt5_in_1",
            entry_type="IN",
            volume=0.10,
            price=21501.0,
            commission_usd=-0.35,
            fee_usd=-0.05,
            deal_timestamp_utc="2026-12-05T14:30:04Z",
        )
        assert deal_in.status == TraceStatus.DEAL_FILLED
        assert deal_in.entry_deal_id == "deal_mt5_in_1"

        pos_rec = store.link_position(
            position_id="pos_mt5_777",
            deal_id="deal_mt5_in_1",
            opened_timestamp_utc="2026-12-05T14:30:04Z",
        )
        assert pos_rec.status == TraceStatus.POSITION_OPENED
        assert pos_rec.position_id == "pos_mt5_777"

        part_rec = store.record_close(
            position_id="pos_mt5_777",
            close_order_id="ord_mt5_9002",
            close_deal_id="deal_mt5_out_1",
            close_price=21551.0,
            closed_volume=0.04,
            close_reason="ladder_take_profit_1",
            close_timestamp_utc="2026-12-05T15:00:00Z",
            gross_pnl_usd=8.00,
            commission_usd=-0.14,
            partial=True,
        )
        assert part_rec.status == TraceStatus.PARTIALLY_CLOSED
        assert part_rec.outcome is None

        final_rec = store.record_close(
            position_id="pos_mt5_777",
            close_order_id="ord_mt5_9003",
            close_deal_id="deal_mt5_out_2",
            close_price=21581.0,
            closed_volume=0.06,
            close_reason="mt5_take_profit",
            close_timestamp_utc="2026-12-05T16:30:04Z",
            gross_pnl_usd=15.00,
            commission_usd=-0.21,
            swap_usd=-0.30,
            expected_net_pnl_usd=21.95,
        )
        assert final_rec.status == TraceStatus.OUTCOME_FINALIZED
        assert final_rec.outcome is not None
        assert final_rec.outcome.gross_pnl_usd == pytest.approx(23.00)
        assert final_rec.outcome.commission_usd == pytest.approx(-0.70)
        assert final_rec.outcome.swap_usd == pytest.approx(-0.30)
        assert final_rec.outcome.fee_usd == pytest.approx(-0.05)
        assert final_rec.outcome.net_pnl_usd == pytest.approx(21.95)
        assert final_rec.outcome.won is True
        assert final_rec.outcome.pnl_r == pytest.approx(2.195)
        assert final_rec.outcome.holding_seconds == pytest.approx(7200.0)
        assert final_rec.outcome.learning_eligible is True

        # Lookup works across every identifier in the chain
        for looked in (
            store.get_by_decision_id("dec_demo_001"),
            store.get_by_order_id("ord_mt5_9001"),
            store.get_by_order_id("ord_mt5_9003"),
            store.get_by_deal_id("deal_mt5_in_1"),
            store.get_by_deal_id("deal_mt5_out_1"),
            store.get_by_deal_id("deal_mt5_out_2"),
            store.get_by_position_id("pos_mt5_777"),
        ):
            assert looked is not None
            assert looked.decision_id == "dec_demo_001"

        ver = store.verify_chain("dec_demo_001")
        assert ver.valid is True
        assert ver.complete_trade_chain is True
        assert ver.learning_eligible is True
        assert ver.missing_links == ()
        assert ver.errors == ()

        exported = store.export_clean_learning_records(mode=TraceMode.DEMO)
        assert len(exported) == 1
        assert exported[0]["decision_id"] == "dec_demo_001"
        assert exported[0]["position_id"] == "pos_mt5_777"
        assert exported[0]["net_pnl_usd"] == pytest.approx(21.95)
        assert exported[0]["pnl_r"] == pytest.approx(2.195)
    finally:
        store.close()

    # Reopen from WAL file to confirm durable persistence
    reopened = ProspectiveTraceStore(db_file, freeze_timestamp_utc=FREEZE_UTC)
    try:
        conn = sqlite3.connect(str(db_file))
        assert str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower() == "wal"
        conn.close()
        ver2 = reopened.verify_chain("dec_demo_001")
        assert ver2.valid and ver2.complete_trade_chain and ver2.learning_eligible
    finally:
        reopened.close()


def test_shadow_mode_enforces_zero_orders_and_isolates_from_demo() -> None:
    store = ProspectiveTraceStore(":memory:", freeze_timestamp_utc=FREEZE_UTC)
    try:
        store.record_decision(
            decision_id="dec_sh_1",
            account_id="shadow_acct",
            mode=TraceMode.SHADOW,
            symbol="XAUUSDm",
            engine="trend_following",
            direction="SHORT",
            bar_timestamp_utc="2026-12-05T10:00:00Z",
            decision_timestamp_utc="2026-12-05T10:00:01Z",
            approved=True,
            regime="STRONG_TREND_BEARISH",
            session="LONDON_SESSION",
            asset_family="gold",
            volume_lots=0.02,
            risk_usd=5.0,
        )
        with pytest.raises(TraceIntegrityError, match="order_sent=True"):
            store.link_order(
                "dec_sh_1",
                "sh_ord_1",
                order_sent=True,
                order_timestamp_utc="2026-12-05T10:00:02Z",
            )

        ord_rec = store.link_order(
            "dec_sh_1",
            "sh_ord_1",
            order_timestamp_utc="2026-12-05T10:00:02Z",
        )
        assert ord_rec.order_sent is False

        store.link_deal(
            order_id="sh_ord_1",
            deal_id="sh_deal_in_1",
            position_id="sh_pos_1",
            entry_type="IN",
            volume=0.02,
            price=2650.0,
            deal_timestamp_utc="2026-12-05T10:00:02Z",
        )
        closed = store.record_close(
            position_id="sh_pos_1",
            close_deal_id="sh_deal_out_1",
            close_price=2660.0,
            closed_volume=0.02,
            close_reason="mt5_stop_loss",
            close_timestamp_utc="2026-12-05T11:00:00Z",
            gross_pnl_usd=-5.0,
        )
        assert closed.outcome is not None
        assert closed.outcome.won is False
        assert closed.outcome.pnl_r == pytest.approx(-1.0)

        assert len(store.list_traces(mode=TraceMode.SHADOW)) == 1
        assert len(store.list_traces(mode=TraceMode.DEMO)) == 0
        assert len(store.export_clean_learning_records(mode=TraceMode.DEMO)) == 0
        assert len(store.export_clean_learning_records(mode=TraceMode.SHADOW)) == 1
    finally:
        store.close()


def test_rejected_decision_and_unsupported_modes() -> None:
    store = ProspectiveTraceStore(":memory:", freeze_timestamp_utc=FREEZE_UTC)
    try:
        with pytest.raises(TraceError, match="Unsupported prospective trace mode"):
            store.record_decision(
                account_id="acct",
                mode="REAL",
                symbol="USTECm",
                engine="zbr",
                direction="LONG",
                bar_timestamp_utc="2026-12-05T10:00:00Z",
                approved=True,
            )

        with pytest.raises(TraceError, match="rejection_reason"):
            store.record_decision(
                account_id="acct",
                mode=TraceMode.SHADOW,
                symbol="USTECm",
                engine="zbr",
                direction="LONG",
                bar_timestamp_utc="2026-12-05T10:00:00Z",
                approved=False,
            )

        rej = store.record_decision(
            decision_id="dec_rej_1",
            account_id="acct",
            mode=TraceMode.SHADOW,
            symbol="USTECm",
            engine="zbr",
            direction="LONG",
            bar_timestamp_utc="2026-12-05T10:00:00Z",
            decision_timestamp_utc="2026-12-05T10:00:00Z",
            approved=False,
            rejection_reason="outside_session",
        )
        assert rej.status == TraceStatus.DECISION_REJECTED
        with pytest.raises(TraceIntegrityError, match="terminal status"):
            store.link_order("dec_rej_1", "ord_x", order_timestamp_utc="2026-12-05T10:00:01Z")

        ver = store.verify_chain("dec_rej_1")
        assert ver.valid is True
        assert ver.complete_trade_chain is False
        assert ver.learning_eligible is False
    finally:
        store.close()


def test_causality_freeze_and_misattribution_guards() -> None:
    store = ProspectiveTraceStore(":memory:", freeze_timestamp_utc=FREEZE_UTC)
    try:
        # Pre-freeze rejected
        with pytest.raises(TraceCausalityError, match="precedes freeze"):
            store.record_decision(
                account_id="demo_1",
                mode=TraceMode.DEMO,
                symbol="EURJPYm",
                engine="zbr",
                direction="LONG",
                bar_timestamp_utc="2026-12-04T18:54:59Z",
                approved=True,
            )

        # Naive timestamp rejected
        with pytest.raises(TraceCausalityError, match="explicit timezone"):
            store.record_decision(
                account_id="demo_1",
                mode=TraceMode.DEMO,
                symbol="EURJPYm",
                engine="zbr",
                direction="LONG",
                bar_timestamp_utc="2026-12-05T10:00:00",
                approved=True,
            )

        store.record_decision(
            decision_id="dec_1",
            account_id="demo_1",
            mode=TraceMode.DEMO,
            symbol="EURJPYm",
            engine="zbr",
            direction="LONG",
            bar_timestamp_utc="2026-12-05T10:00:00Z",
            decision_timestamp_utc="2026-12-05T10:00:05Z",
            approved=True,
            volume_lots=0.05,
            risk_usd=10.0,
        )
        store.record_decision(
            decision_id="dec_2",
            account_id="demo_1",
            mode=TraceMode.DEMO,
            symbol="EURJPYm",
            engine="zbr",
            direction="LONG",
            bar_timestamp_utc="2026-12-05T10:05:00Z",
            decision_timestamp_utc="2026-12-05T10:05:05Z",
            approved=True,
            volume_lots=0.05,
            risk_usd=10.0,
        )

        # Out-of-order order timestamp rejected
        with pytest.raises(TraceCausalityError, match="precedes decision_timestamp_utc"):
            store.link_order("dec_1", "ord_1", order_timestamp_utc="2026-12-05T10:00:04Z")

        store.link_order("dec_1", "ord_1", order_timestamp_utc="2026-12-05T10:00:06Z")

        # Duplicate order_id across decisions blocked
        with pytest.raises(TraceIntegrityError, match="already bound"):
            store.link_order("dec_2", "ord_1", order_timestamp_utc="2026-12-05T10:05:06Z")

        # Cannot bind position before entry deal
        with pytest.raises(TraceIntegrityError, match="before order_id and entry deal_id"):
            store.link_position(position_id="pos_1", decision_id="dec_1", opened_timestamp_utc="2026-12-05T10:00:07Z")

        store.link_deal(
            order_id="ord_1",
            deal_id="deal_1",
            entry_type="IN",
            volume=0.05,
            price=160.0,
            deal_timestamp_utc="2026-12-05T10:00:07Z",
        )
        store.link_position(
            position_id="pos_1",
            order_id="ord_1",
            opened_timestamp_utc="2026-12-05T10:00:07Z",
        )

        # Duplicate position_id across decisions blocked
        store.link_order("dec_2", "ord_2", order_timestamp_utc="2026-12-05T10:05:06Z")
        with pytest.raises(TraceIntegrityError, match="already bound"):
            store.link_deal(
                order_id="ord_2",
                deal_id="deal_2",
                position_id="pos_1",
                entry_type="IN",
                volume=0.05,
                price=160.2,
                deal_timestamp_utc="2026-12-05T10:05:07Z",
            )

        # Failed reconciliation rolls back cleanly (exit deal is NOT persisted)
        with pytest.raises(TraceIntegrityError, match="Net PnL reconciliation mismatch"):
            store.record_close(
                position_id="pos_1",
                close_deal_id="deal_close_bad",
                close_price=161.0,
                closed_volume=0.05,
                close_reason="mt5_take_profit",
                close_timestamp_utc="2026-12-05T10:30:00Z",
                gross_pnl_usd=12.0,
                expected_net_pnl_usd=99.0,
            )
        assert store.get_by_deal_id("deal_close_bad") is None
        assert store.get_by_decision_id("dec_1").status == TraceStatus.POSITION_OPENED

        # Missing trace raises TraceNotFoundError
        with pytest.raises(TraceNotFoundError):
            store.link_order("dec_missing", "ord_missing")
    finally:
        store.close()


def test_quarantine_for_desync_and_missing_risk_or_regime() -> None:
    store = ProspectiveTraceStore(":memory:", freeze_timestamp_utc=FREEZE_UTC)
    try:
        store.record_decision(
            decision_id="dec_desync",
            account_id="demo_1",
            mode=TraceMode.DEMO,
            symbol="XAUUSDm",
            engine="zbr",
            direction="LONG",
            bar_timestamp_utc="2026-12-05T10:00:00Z",
            decision_timestamp_utc="2026-12-05T10:00:01Z",
            approved=True,
            regime="",
            volume_lots=0.02,
            risk_usd=0.0,
        )
        store.link_order("dec_desync", "ord_desync", order_timestamp_utc="2026-12-05T10:00:02Z")
        store.link_deal(
            order_id="ord_desync",
            deal_id="deal_desync_in",
            position_id="pos_desync",
            entry_type="IN",
            volume=0.02,
            price=2650.0,
            deal_timestamp_utc="2026-12-05T10:00:02Z",
        )
        rec = store.record_close(
            position_id="pos_desync",
            close_deal_id="deal_desync_out",
            close_price=2640.0,
            closed_volume=0.02,
            close_reason="exchange_desync_closed",
            close_timestamp_utc="2026-12-05T10:15:00Z",
            gross_pnl_usd=-10.0,
        )
        assert rec.outcome is not None
        assert rec.outcome.learning_eligible is False
        assert set(rec.outcome.quarantine_reasons) == {
            "missing_risk_usd",
            "quarantined_close_reason:exchange_desync_closed",
            "missing_regime",
        }
        ver = store.verify_chain("dec_desync")
        assert ver.valid is True
        assert ver.complete_trade_chain is True
        assert ver.learning_eligible is False
        assert store.export_clean_learning_records() == []
    finally:
        store.close()
