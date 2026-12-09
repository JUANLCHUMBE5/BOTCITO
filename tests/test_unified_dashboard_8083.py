"""Focused tests for the read-only Unified Dashboard on port 8083."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.services.unified_dashboard_8083 import app, build_unified_snapshot


def test_unified_snapshot_read_only_and_btc_separated(tmp_path: Path) -> None:
    shadow_file = tmp_path / "shadow_status.json"
    shadow_file.write_text(
        json.dumps(
            {
                "pid": 9220,
                "shadow_only": True,
                "execute_orders": False,
                "last_heartbeat_utc": datetime.now(timezone.utc).isoformat(),
                "cycle_count": 10,
                "open_virtual_positions": 0,
                "arms_core6": {"baseline_a": {"closed_trades": 0}, "candidate_b": {"closed_trades": 0}},
                "arms_btc_shadow": {"baseline_a": {"decisions_seen": 1}, "candidate_b": {"decisions_seen": 1}},
            }
        ),
        encoding="utf-8",
    )
    snap = build_unified_snapshot(op_url="http://127.0.0.1:59999/nope", shadow_path=shadow_file)
    assert snap["read_only"] is True
    assert snap["execute_orders"] is False
    assert snap["operational"]["status"] == "OFFLINE"
    assert snap["shadow_process"]["status"] == "ONLINE"
    assert snap["btc_shadow_separate"]["baseline_a"]["decisions_seen"] == 1


def test_unified_dashboard_endpoints() -> None:
    client = TestClient(app)
    r_html = client.get("/")
    assert r_html.status_code == 200
    assert "NEXUS QUANTUM V2" in r_html.text

    r_prev = client.get("/preview-8082/")
    assert r_prev.status_code == 200
    assert "<!doctype html>" in r_prev.text.lower()

    r_api = client.get("/api/unified-status")
    assert r_api.status_code == 200
    assert r_api.json()["read_only"] is True

    r_port = client.get("/api/portfolio?limit=10&offset=0")
    assert r_port.status_code == 200
    assert "items" in r_port.json()

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert "dashboard_ram_mb" in r_health.json()
