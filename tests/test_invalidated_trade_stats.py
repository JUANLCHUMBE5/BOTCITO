import json

from backend.storage.storage import Storage


def test_daily_valid_trades_exclude_invalidated_rows_but_preserve_valid_pnl():
    storage = Storage.__new__(Storage)
    storage.get_trades_today = lambda _account: [  # type: ignore[method-assign]
        {"id": 1, "side": "CLOSE_LONG", "pnl": -237.282, "context_json": json.dumps({"invalidated": True})},
        {"id": 2, "side": "CLOSE_LONG", "pnl": -1.0057, "context_json": json.dumps({"reason": "stop_loss_initial"})},
    ]

    valid_trades = storage.get_valid_trades_today("paper-account")
    for trade in valid_trades:
        trade["mode"] = "paper"
    storage.get_trades_today = lambda _account: valid_trades
    daily_stats = storage.get_paper_daily_stats("paper-account")

    assert [trade["id"] for trade in valid_trades] == [2]
    assert daily_stats["closes"] == 1
    assert daily_stats["realized_pnl"] == -1.0057
