from __future__ import annotations

from datetime import datetime, timezone
import json

from backend.risk.portfolio_profit import PortfolioPositionSnapshot
from backend.risk.portfolio_profit_observer import PortfolioProfitLogOnlyObserver


def test_p7_log_only_observer_never_executes_and_logs_hypotheticals(tmp_path) -> None:
    log_file = tmp_path / "p7_log_only.jsonl"
    state_file = tmp_path / "p7_state.json"
    observer = PortfolioProfitLogOnlyObserver(
        session_id="test_obs",
        log_path=log_file,
        state_path=state_file,
    )
    assert observer.log_only is True
    assert observer.execution_enabled is False

    positions = [
        PortfolioPositionSnapshot("p1", "USTECm", "SHORT", 0.04, 27100.0, 27045.0, 27130.0, 55.0),
        PortfolioPositionSnapshot("p2", "XAUUSDm", "LONG", 0.01, 3700.0, 3740.0, 3690.0, 40.0),
    ]
    rec1 = observer.observe(
        positions,
        realized_session_pnl_usd=0.0,
        champion_actual_pnl_usd=95.0,
        now_utc=datetime(2026, 12, 4, 16, 0, tzinfo=timezone.utc),
    )
    assert rec1["log_only"] is True
    assert rec1["execution_enabled"] is False
    assert rec1["max_floating_observed_usd"] == 95.0
    assert all(a["executed"] is False for a in rec1["hypothetical_actions"])

    # Drop below trailing floor for 2 ticks -> logs hypothetical close without executing
    dropped = [
        PortfolioPositionSnapshot("p1", "USTECm", "SHORT", 0.04, 27100.0, 27070.0, 27130.0, 30.0),
        PortfolioPositionSnapshot("p2", "XAUUSDm", "LONG", 0.01, 3700.0, 3730.0, 3690.0, 30.0),
    ]
    observer.observe(dropped, realized_session_pnl_usd=0.0, now_utc=datetime(2026, 12, 4, 16, 1, tzinfo=timezone.utc))
    rec3 = observer.observe(dropped, realized_session_pnl_usd=0.0, now_utc=datetime(2026, 12, 4, 16, 2, tzinfo=timezone.utc))
    assert rec3["hypothetical_close_events"] >= 1
    assert all(a["executed"] is False for a in rec3["hypothetical_actions"])

    lines = log_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 3
    parsed = json.loads(lines[-1])
    assert parsed["log_only"] is True
