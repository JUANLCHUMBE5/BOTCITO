from backend.storage.storage import Storage


def test_daily_limits_and_pnl_do_not_mix_execution_modes(tmp_path):
    storage = Storage(tmp_path / "modes.db")
    for mode, pnl in (("paper", -30), ("demo", 2), ("real", 5)):
        storage.save_trade("account", "XAUUSDm", "LONG", 0.01, 4000, "entry", mode)
        storage.save_trade("account", "XAUUSDm", "CLOSE_LONG", 0.01, 4001, "exit", mode, pnl=pnl)
    stats = storage.get_paper_daily_stats("account", mode="demo")
    assert stats["entries"] == 1
    assert stats["realized_pnl"] == 2
    assert len(storage.get_valid_trades_today("account", mode="demo")) == 2
