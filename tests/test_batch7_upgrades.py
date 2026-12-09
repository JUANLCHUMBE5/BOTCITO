from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from backend.config.config import load_config
from backend.signals.zone_bos_retest import detect_zone_bos_retest_setup


def test_real_profile_config_is_valid_and_conservative() -> None:
    real_cfg = load_config("config/settings_real_profile.json")
    assert real_cfg.trading_mode == "real"
    assert real_cfg.default_capital_fraction == 0.03
    assert real_cfg.strategy.circuit_breaker_daily_loss_pct == 0.06
    assert real_cfg.strategy.circuit_breaker_daily_loss_usd == 15.0
    assert real_cfg.strategy.correlation_guard_enabled is True
    assert real_cfg.strategy.max_unprotected_per_bucket == 1
    assert real_cfg.strategy.high_vol_max_unprotected_per_bucket == 1
    assert real_cfg.strategy_mode == "zone_bos_retest"


def test_demo_settings_stays_demo_with_macro_shield() -> None:
    demo_cfg = load_config("config/settings.json")
    assert demo_cfg.trading_mode == "demo"
    raw = json.loads(Path("config/settings.json").read_text(encoding="utf-8"))
    assert raw["news"]["macro_shield_enabled"] is True
    assert raw["news"]["macro_pre_news_minutes"] == 15
    assert raw["news"]["macro_post_news_minutes"] == 15
    assert raw["strategy"]["max_unprotected_per_bucket"] == 1


def test_zone_bos_retest_rejects_late_entry_far_from_broken_level() -> None:
    """Si la vela de confirmación cierra demasiado lejos del nivel roto (> 1.5*ATR), no debe entrar tarde."""
    prior = [(3996.0, 4000.5, 3994.0, 3997.0)] * 9
    bos = [
        (3997.0, 3998.0, 3992.0, 3992.5),
        (3992.5, 3993.0, 3990.0, 3990.5),
        (3990.5, 3993.2, 3990.2, 3993.0),
        (3993.0, 3994.5, 3991.5, 3992.0),
    ]
    # Vela toca 3994 con mecha pero cierra lejísimos en 3985.0 (9 pts > 1.5 * ATR=2.5)
    confirm = [(3993.8, 3994.2, 3984.5, 3985.0)]
    bars = prior + bos + confirm
    m5 = pd.DataFrame(
        {
            "timestamp": pd.date_range("2026-10-01T15:00:00Z", periods=len(bars), freq="5min"),
            "open": [b[0] for b in bars],
            "high": [b[1] for b in bars],
            "low": [b[2] for b in bars],
            "close": [b[3] for b in bars],
            "atr_14": 2.5,
            "volume": 100.0,
        }
    )
    setup = detect_zone_bos_retest_setup(
        h1=None,
        m15=None,
        m5=m5,
        row=m5.iloc[-1],
        context={"previous_day_high": 4000.0},
        symbol="XAUUSDm",
        minimum_stop=2.0,
        max_stop_distance=32.0,
    )
    assert setup is None or setup.valid is False


def test_watchdog_script_exists() -> None:
    script = Path("scripts/bot_watchdog.ps1")
    assert script.is_file()
    text = script.read_text(encoding="utf-8")
    assert "main.py" in text
    assert "TELEGRAM_TOKEN" in text
