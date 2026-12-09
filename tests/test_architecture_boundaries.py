"""Regression checks for the incremental architecture migration."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from types import SimpleNamespace

from backend.application.ports import BrokerPort, NotifierPort
from backend.controllers.bot_controller import BotController
from backend.observability import report_operational_failure
from backend.application.worker_supervisor import TradingWorkerSupervisor
from backend.controllers.fastapi_server import create_control_app


@dataclass
class FakeBroker:
    def fetch_ohlcv(self, symbol, timeframe, limit, include_current=True): return []
    def fetch_ticker(self, symbol): return {}
    def fetch_positions(self, symbols=None): return []
    def get_contract_size(self, symbol): return 1.0
    def get_symbol_spec(self, symbol): return {}
    def normalize_amount(self, symbol, amount): return amount
    def calculate_margin(self, symbol, side, volume, price): return 0.0
    def create_market_buy(self, symbol, amount, **kwargs): return {}
    def create_market_sell(self, symbol, amount, **kwargs): return {}
    def close(self): return None


class FakeNotifier:
    def send(self, message): pass
    def send_lines(self, *lines): pass


def test_adapters_satisfy_application_ports():
    assert isinstance(FakeBroker(), BrokerPort)
    assert isinstance(FakeNotifier(), NotifierPort)


def test_risk_critical_failure_pauses_new_entries():
    controller = BotController()
    report_operational_failure(
        logging.getLogger("architecture-test"),
        "risk_check",
        RuntimeError("simulated failure"),
        controller=controller,
        risk_critical=True,
    )
    assert controller.is_paused()


def test_worker_supervisor_pauses_after_three_failures_without_sleeping():
    controller = BotController()
    attempts = {"count": 0}

    def failing_cycle():
        attempts["count"] += 1
        raise RuntimeError("broker unavailable")

    stop_checks = {"count": 0}
    def stop_requested():
        stop_checks["count"] += 1
        return stop_checks["count"] > 3

    supervisor = TradingWorkerSupervisor(
        logger=logging.getLogger("worker-supervisor-test"),
        controller=controller,
        stop_requested=stop_requested,
        poll_interval_seconds=0,
        sleep=lambda _: None,
    )
    supervisor.run(initialize=lambda: None, cycle=failing_cycle, worker_name="test")
    assert controller.is_paused()


def test_fastapi_control_requires_token_and_validates_actions():
    from fastapi.testclient import TestClient

    controller = BotController()
    config = SimpleNamespace(web=SimpleNamespace(access_token="control-token"))
    client = TestClient(create_control_app(config, controller))

    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.post("/api/v2/control", json={"action": "pause"}).status_code == 401
    assert client.post(
        "/api/v2/control",
        headers={"Authorization": "Bearer control-token"},
        json={"action": "risk", "risk": 0.2},
    ).status_code == 422
    response = client.post(
        "/api/v2/control",
        headers={"Authorization": "Bearer control-token"},
        json={"action": "pause"},
    )
    assert response.status_code == 200
    assert controller.is_paused()


def test_fastapi_read_symbols_uses_dashboard_query_boundary():
    from fastapi.testclient import TestClient

    controller = BotController()
    config = SimpleNamespace(
        web=SimpleNamespace(access_token="control-token"),
        symbols=["BTCUSDTm"],
        exchange="exness",
    )
    client = TestClient(create_control_app(config, controller, storage=object(), traders=[]))
    response = client.get("/api/v2/symbols", headers={"Authorization": "Bearer control-token"})
    assert response.status_code == 200
    assert response.json() == {"symbols": ["BTCUSDTm"], "exchange": "exness"}
