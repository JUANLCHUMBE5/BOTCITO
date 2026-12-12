from types import SimpleNamespace

import pandas as pd

from backend.intelligence.ml_filter import (
    allow_paper_btc_impulse_ml_override,
    canonical_setup_name,
)
from backend.markets.crypto.strategy import CryptoMarketStrategy


def make_strategy() -> CryptoMarketStrategy:
    config = SimpleNamespace(
        strategy=SimpleNamespace(
            symbol_overrides={
                "BTCUSDTm": {
                    "exceptional_m1_volume_ratio": 0.65,
                    "exceptional_m1_body_atr_ratio": 0.20,
                    "exceptional_m1_requires_both_higher_timeframes": True,
                }
            }
        )
    )
    return CryptoMarketStrategy("BTCUSDTm", config=config)


def market_fixture(volume_ratio: float = 0.70):
    closes = [100.0 + index for index in range(30)]
    frame = pd.DataFrame(
        {
            "high": [value + 0.5 for value in closes],
            "low": [value - 0.5 for value in closes],
            "atr_14": [2.0] * 30,
            "ema_20": [125.0] * 30,
            "ema_50": [120.0] * 30,
            "rsi_14": [88.0] * 30,
            "volume_ma_20": [100.0] * 30,
        }
    )
    live = pd.Series(
        {
            "open": 129.8,
            "high": 131.2,
            "low": 129.7,
            "close": 131.0,
            "volume": volume_ratio * 100.0,
        }
    )
    context = {
        "market_regime": "STRONG_TREND_BULLISH",
        "trend_15m_aligned": True,
        "trend_1h_aligned": True,
    }
    return live, frame, context


def test_btc_impulse_breakout_can_pass_high_rsi_with_volume_and_htf_confirmation():
    live, frame, context = market_fixture()

    result = make_strategy().analyze_market(live, frame, context)

    assert result.action == "LONG"
    assert result.setup_name == "btc_impulse_breakout_long"
    assert result.score >= 80.0
    assert result.stop_loss_price is not None
    assert result.take_profit_price is not None
    assert canonical_setup_name(result.setup_name) == "breakout"


def test_btc_impulse_breakout_still_requires_volume_and_both_higher_timeframes():
    live, frame, context = market_fixture(volume_ratio=0.60)
    low_volume = make_strategy().analyze_market(live, frame, context)
    assert low_volume.action == "HOLD"

    live, frame, context = market_fixture()
    context["trend_1h_aligned"] = False
    missing_htf = make_strategy().analyze_market(live, frame, context)
    assert missing_htf.action == "HOLD"


def test_breakout_reference_excludes_the_signal_candle_extreme():
    live, frame, context = market_fixture(volume_ratio=1.30)
    frame.loc[frame.index[-1], "high"] = 132.0
    frame.loc[frame.index[-1], "rsi_14"] = 75.0
    live["open"] = 130.2

    result = make_strategy().analyze_market(live, frame, context)

    assert result.action == "LONG"
    assert result.setup_name == "btc_impulse_breakout_long"


def test_ml_override_is_limited_to_high_score_btc_impulse_in_paper():
    assert allow_paper_btc_impulse_ml_override(
        "paper", "BTCUSDTm", "btc_impulse_breakout_long", 80.0
    )
    assert not allow_paper_btc_impulse_ml_override(
        "real", "BTCUSDTm", "btc_impulse_breakout_long", 90.0
    )
    assert not allow_paper_btc_impulse_ml_override(
        "paper", "EURUSDm", "btc_impulse_breakout_long", 90.0
    )
    assert not allow_paper_btc_impulse_ml_override(
        "paper", "BTCUSDTm", "btc_trend_long", 90.0
    )
    assert not allow_paper_btc_impulse_ml_override(
        "paper", "BTCUSDTm", "btc_impulse_breakout_long", 79.9
    )
