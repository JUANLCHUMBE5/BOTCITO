from backend.strategies.experimental_candidates import (
    MARKET_PROFILES,
    eval_liquidity_sweep_reversal,
    eval_mean_reversion_zscore,
    eval_orb_retest,
    eval_trend_pullback_adx,
    eval_volatility_squeeze_expansion,
    eval_zone_bos_retest_er,
)


def test_all_6_candidate_strategies_buy_sell_wait():
    trend_up = [100.0 + i for i in range(12)]
    chop = [100.0, 102.0, 100.0, 102.0, 100.0, 102.0, 100.0, 102.0, 100.0, 102.0, 100.0, 102.0]

    assert eval_zone_bos_retest_er(bos_direction="BUY", retest_confirmed=True, closes=trend_up).direction == "BUY"
    assert eval_zone_bos_retest_er(bos_direction="SELL", retest_confirmed=True, closes=trend_up).direction == "SELL"
    assert eval_zone_bos_retest_er(bos_direction="BUY", retest_confirmed=True, closes=chop).direction == "WAIT"

    assert eval_orb_retest(price=105.0, or_high=104.0, or_low=100.0, retest_ok=True).direction == "BUY"
    assert eval_orb_retest(price=99.0, or_high=104.0, or_low=100.0, retest_ok=True).direction == "SELL"
    assert eval_orb_retest(price=102.0, or_high=104.0, or_low=100.0, retest_ok=True).direction == "WAIT"

    assert eval_liquidity_sweep_reversal(swept_side="SSL", displacement_confirmed=True).direction == "BUY"
    assert eval_liquidity_sweep_reversal(swept_side="BSL", displacement_confirmed=True).direction == "SELL"
    assert eval_liquidity_sweep_reversal(swept_side="SSL", displacement_confirmed=False).direction == "WAIT"

    assert eval_volatility_squeeze_expansion(squeeze_active=True, close=105.0, upper_band=104.0, lower_band=96.0).direction == "BUY"
    assert eval_volatility_squeeze_expansion(squeeze_active=True, close=95.0, upper_band=104.0, lower_band=96.0).direction == "SELL"
    assert eval_volatility_squeeze_expansion(squeeze_active=False, close=105.0, upper_band=104.0, lower_band=96.0).direction == "WAIT"

    assert eval_mean_reversion_zscore(zscore=-2.2, adx=18.0).direction == "BUY"
    assert eval_mean_reversion_zscore(zscore=2.2, adx=18.0).direction == "SELL"
    assert eval_mean_reversion_zscore(zscore=-2.2, adx=30.0).direction == "WAIT"

    assert eval_trend_pullback_adx(trend_dir="BUY", adx=28.0, pullback_to_ema20=True).direction == "BUY"
    assert eval_trend_pullback_adx(trend_dir="SELL", adx=28.0, pullback_to_ema20=True).direction == "SELL"
    assert eval_trend_pullback_adx(trend_dir="BUY", adx=18.0, pullback_to_ema20=True).direction == "WAIT"


def test_7_market_profiles_defined():
    expected = {"XAUUSDm", "USTECm", "US500m", "US30m", "EURUSDm", "EURJPYm", "BTCUSDTm"}
    assert set(MARKET_PROFILES.keys()) == expected
    for sym, prof in MARKET_PROFILES.items():
        assert len(prof["preferred_lima_slots"]) >= 1
        assert len(prof["strategies"]) >= 1
