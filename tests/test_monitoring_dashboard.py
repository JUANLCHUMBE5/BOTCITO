"""Unit tests for read-only monitoring summary, Champion/Shadow metrics, and endpoints."""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.controllers.bot_controller import BotController
from backend.controllers.dashboard_queries import DashboardQueries
from backend.controllers.fastapi_server import create_control_app
from backend.services.mt5_notion_sync import contains_secret
from backend.storage.models import Position


class FakeClient:
    def fetch_ticker(self, symbol: str) -> dict:
        if symbol == "USTECm":
            return {"bid": 21100.0, "ask": 21101.0, "last": 21100.5, "timestamp_ms": 0}
        return {"bid": 1.0800, "ask": 1.0802, "last": 1.0801, "timestamp_ms": 0}

    def get_contract_size(self, symbol: str) -> float:
        return 100000.0 if "EUR" in symbol else 1.0


class FakeSetupTracker:
    def __init__(self, setups: list[dict]) -> None:
        self._setups = setups

    def get_active_setups_snapshot(self) -> list[dict]:
        return list(self._setups)

    def get_active_levels(self) -> dict:
        return {}

    def get_summary(self) -> dict:
        return {"active": len(self._setups)}


class FakeStorage:
    def __init__(self, positions: list[Position], trades: list[dict], audit_events: list[dict], leaderboard: list[dict]) -> None:
        self._positions = positions
        self._trades = trades
        self._audit = audit_events
        self._leaderboard = leaderboard

    def get_open_positions_for_symbol(self, account_name: str, symbol: str) -> list[Position]:
        return [p for p in self._positions if p.account_name == account_name and p.symbol == symbol]

    def get_valid_trades_today(self, account_name: str, mode: str | None = None) -> list[dict]:
        return list(self._trades)

    def get_recent_trades(self, limit: int = 100) -> list[dict]:
        return list(self._trades)[:limit]

    def get_recent_audit_events(self, limit: int = 50, symbol: str | None = None) -> list[dict]:
        return list(self._audit)[:limit]

    def get_experiment_leaderboard(self, account_name: str | None = None) -> list[dict]:
        return list(self._leaderboard)


def _build_fixture():
    config = SimpleNamespace(
        exchange="mt5",
        trading_mode="demo",
        symbols=["USTECm", "EURUSDm"],
        timeframe="1m",
        poll_interval_seconds=10,
        exchange_leverage=2000,
        display_currency="USD",
        quote_to_display_rate=1.0,
        web=SimpleNamespace(access_token="secret-dash-token"),
        experiment=SimpleNamespace(enabled=True, enabled_setups=["trend_continuation", "breakout"]),
        strategy=SimpleNamespace(
            min_entry_score=70.0,
            max_daily_entries=10,
            daily_profit_target_usd=100.0,
            circuit_breaker_daily_loss_usd=120.0,
            open_fee_rate=0.0,
            execution_enabled_for_symbol=lambda s: True,
            value_for_symbol=lambda s, k, d: d,
        ),
        mt5=SimpleNamespace(enabled=True),
    )

    pos_ustec = Position(
        account_name="ExnessDemo",
        symbol="USTECm",
        side="LONG",
        quantity=0.10,
        initial_quantity=0.10,
        entry_price=21000.0,
        cost_usdt=2100.0,
        leverage=20.0,
        stop_loss_price=21010.0,
        take_profit_price=21300.0,
        trailing_stop_price=21010.0,
        breakeven_armed=True,
        favorable_peak_pnl_usd=25.0,
        opened_at="2026-12-04T01:00:00Z",
        entry_order_id="ord-1",
        mode="demo",
    )
    pos_eur = Position(
        account_name="ExnessDemo",
        symbol="EURUSDm",
        side="SHORT",
        quantity=0.05,
        initial_quantity=0.05,
        entry_price=1.0810,
        cost_usdt=5405.0,
        leverage=20.0,
        stop_loss_price=1.0830,
        take_profit_price=1.0750,
        trailing_stop_price=0.0,
        breakeven_armed=False,
        favorable_peak_pnl_usd=8.0,
        opened_at="2026-12-04T01:10:00Z",
        entry_order_id="ord-2",
        mode="demo",
    )

    trades_today = [
        {"symbol": "USTECm", "side": "CLOSE_LONG", "pnl": 20.0, "context_json": "{}"},
        {"symbol": "EURUSDm", "side": "CLOSE_SHORT", "pnl": -5.0, "context_json": "{}"},
    ]
    audit_events = [
        {"symbol": "EURUSDm", "event_type": "entry_veto", "reason": "veto: spread_too_wide", "created_at": "2026-12-04T01:15:00Z"},
        {"symbol": "USTECm", "event_type": "entry_block", "reason": "block: cooldown_active", "created_at": "2026-12-04T01:16:00Z"},
        {"symbol": "EURUSDm", "event_type": "sync_error", "reason": "MT5 timeout with Bearer ntn_fake_token_999999", "created_at": "2026-12-04T01:17:00Z"},
    ]
    leaderboard = [
        {"setup": "trend_continuation", "trades": 5, "win_rate": 60.0, "total_pnl": 42.5},
        {"setup": "breakout", "trades": 3, "win_rate": 33.3, "total_pnl": -8.0},
    ]

    storage = FakeStorage([pos_ustec, pos_eur], trades_today, audit_events, leaderboard)
    controller = BotController(initially_paused=False)

    t1 = SimpleNamespace(
        symbol="USTECm",
        account=SimpleNamespace(name="ExnessDemo"),
        state=SimpleNamespace(wallet_total_usdt=300.0),
        client=FakeClient(),
        snapshot_lock=threading.Lock(),
        latest_snapshot={"price": 21100.5, "score": 82.0},
        latest_ai_decision={"action": "BUY", "score": 82.0, "reason": "trend_aligned"},
        setup_tracker=FakeSetupTracker([{"setup": "intraday_zbr", "direction": "LONG", "score": 84.0}]),
        consecutive_failures=0,
        last_error=None,
        controller=controller,
    )
    t2 = SimpleNamespace(
        symbol="EURUSDm",
        account=SimpleNamespace(name="ExnessDemo"),
        state=SimpleNamespace(wallet_total_usdt=300.0),
        client=FakeClient(),
        snapshot_lock=threading.Lock(),
        latest_snapshot={"price": 1.0801, "score": 65.0},
        latest_ai_decision={"action": "HOLD", "score": 65.0},
        setup_tracker=FakeSetupTracker([]),
        consecutive_failures=1,
        last_error="tick stale sk-secret-12345678",
        controller=controller,
    )
    return config, controller, storage, [t1, t2]


def test_monitoring_summary_exposes_all_required_telemetry():
    config, controller, storage, traders = _build_fixture()
    queries = DashboardQueries(config, storage, traders, controller)

    summary = queries.monitoring_summary()

    assert summary["read_only"] is True
    assert summary["account"]["balance"] == pytest.approx(300.0)
    # USTECm LONG: (21100.0 - 21000.0) * 0.10 * 1.0 = +10.0
    # EURUSDm SHORT: (1.0810 - 1.0802) * 0.05 * 100000 = +4.0
    assert summary["account"]["floating_pnl_usd"] == pytest.approx(14.0)
    assert summary["account"]["realized_pnl_today_usd"] == pytest.approx(15.0)
    assert summary["account"]["equity"] == pytest.approx(314.0)
    assert summary["account"]["net_session_profit_usd"] == pytest.approx(29.0)

    # MFE = 25.0 + 8.0 = 33.0; Giveback = (25-10) + (8-4) = 19.0
    assert summary["excursion"]["total_mfe_usd"] == pytest.approx(33.0)
    assert summary["excursion"]["total_giveback_usd"] == pytest.approx(19.0)
    assert summary["excursion"]["giveback_pct"] == pytest.approx(57.58, abs=0.05)

    # Family exposure
    assert summary["family_exposure"]["indices_us"]["positions_count"] == 1
    assert summary["family_exposure"]["indices_us"]["net_floating_usd"] == pytest.approx(10.0)
    assert summary["family_exposure"]["forex_usd_jpy"]["positions_count"] == 1
    assert summary["family_exposure"]["forex_usd_jpy"]["net_floating_usd"] == pytest.approx(4.0)

    # Vetos & Opportunities
    assert summary["vetos"]["total_recent"] == 2
    assert summary["opportunities"]["count"] == 1
    assert summary["opportunities"]["items"][0]["symbol"] == "USTECm"

    # Workers & Sanitized Errors
    assert len(summary["workers"]) == 2
    assert summary["workers"][1]["consecutive_failures"] == 1
    assert summary["errors"]["count"] == 2
    assert not contains_secret(summary)

    # Champion vs Shadow
    cmp = summary["champion_vs_shadow"]
    assert cmp["champion"]["net_pnl_usd"] == pytest.approx(29.0)
    assert cmp["champion"]["win_rate"] == pytest.approx(50.0)
    assert cmp["shadow"]["paper_only"] is True
    assert cmp["shadow"]["total_pnl_usd"] == pytest.approx(34.5)
    assert cmp["delta_shadow_minus_champion_usd"] == pytest.approx(5.5)


def test_fastapi_monitoring_endpoint_auth_and_payload():
    config, controller, storage, traders = _build_fixture()
    app = create_control_app(config, controller, storage, traders)
    client = TestClient(app)

    assert client.get("/api/v2/monitoring").status_code == 401
    resp = client.get(
        "/api/v2/monitoring",
        headers={"Authorization": "Bearer secret-dash-token"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["read_only"] is True
    assert "family_exposure" in body
    assert "champion_vs_shadow" in body
    assert not contains_secret(body)
