import json
from pathlib import Path

from backend.risk.risk import circuit_breaker_reached


ROOT = Path(__file__).resolve().parents[1]


def test_demo_uses_risk_sized_volume_instead_of_paper_fixed_lots():
    settings = json.loads((ROOT / "config" / "settings.json").read_text(encoding="utf-8"))
    assert settings["trading_mode"] == "demo"
    assert settings["mt5"]["paper_fixed_lot_enabled"] is False


def test_daily_loss_guard_uses_configured_demo_ceiling():
    # The percentage limits a small account and the dollar ceiling limits a larger one.
    assert not circuit_breaker_reached(30.0, 0.01, 1.0, 500.0)
    assert circuit_breaker_reached(30.0, 0.0, 1.0, 500.0)
    start_equity = 2 * 500.0
    assert not circuit_breaker_reached(start_equity, 500.01, 1.0, 500.0)
    assert circuit_breaker_reached(start_equity, 499.99, 1.0, 500.0)
    assert not circuit_breaker_reached(30.0, 0.0, 0.0, 0.0)


def test_demo_mode_uses_daily_loss_limit_without_paper_only_risk_override():
    settings = json.loads((ROOT / "config" / "settings.json").read_text(encoding="utf-8"))
    assert settings["trading_mode"] == "demo"
    assert settings["strategy"]["circuit_breaker_daily_loss_usd"] >= 0.0
    assert settings["strategy"]["circuit_breaker_daily_loss_pct"] >= 0.0
    assert "paper_max_trade_risk_usd" not in settings["strategy"]["symbol_overrides"]["XAUUSDm"]
    assert settings["strategy"]["symbol_overrides"]["EURUSDm"]["execution_enabled"] is True
    assert 0.0 <= settings["ml_filter"]["minimum_probability"] <= 1.0
    assert settings["ml_filter"]["paper_only"] is False
