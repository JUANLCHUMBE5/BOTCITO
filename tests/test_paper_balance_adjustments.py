import json

from backend.storage.storage import Storage


def test_paper_balance_adjustment_is_idempotent_and_visible_without_changing_pnl(tmp_path):
    storage = Storage(db_path=tmp_path / "paper-balance.db")
    storage.save_trade(
        account_name="demo",
        symbol="BTCUSDTm",
        side="LONG",
        quantity=0.02,
        price=85000.0,
        reason="bot_long_entry",
        mode="paper",
        context_json=json.dumps({"open_fee": 0.03}),
    )
    storage.save_trade(
        account_name="demo",
        symbol="BTCUSDTm",
        side="CLOSE_LONG",
        quantity=0.02,
        price=85000.0,
        reason="stop_loss",
        mode="paper",
        pnl=-1.00,
    )

    storage.save_paper_balance_adjustment(
        "demo", 27.01, "Conciliacion con saldo MT5 demo", "mt5-demo-2026-10-05"
    )
    storage.save_paper_balance_adjustment(
        "demo", 27.01, "Conciliacion con saldo MT5 demo", "mt5-demo-2026-10-05"
    )

    ledger = storage.get_paper_account_ledger("demo")
    assert ledger["close_pnl"] == -1.00
    assert ledger["entry_fees"] == 0.03
    assert ledger["balance_adjustments"] == 27.01
    assert round(10.00 + ledger["close_pnl"] - ledger["entry_fees"] + ledger["balance_adjustments"], 2) == 35.98

    history = storage.get_recent_trades(limit=10)
    adjustment = next(row for row in history if row.get("record_type") == "balance_adjustment")
    assert adjustment["amount_usdt"] == 27.01
    assert len([row for row in history if row.get("record_type") == "balance_adjustment"]) == 1
