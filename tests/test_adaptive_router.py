from __future__ import annotations

from backend.signals.adaptive_router import (
    ENGINE_EXIT_PROFILES,
    AdaptiveStrategyRouter,
    EngineId,
    EngineSignal,
    MarketRegime,
    MarketSnapshot,
    PortfolioState,
)


def _snap(
    symbol: str = "USTECm",
    hour_lima: int = 9,
    h1_adx: float = 28.0,
    h1_ema20: float = 20100.0,
    h1_ema50: float = 20000.0,
    h1_close: float = 20150.0,
    h1_atr: float = 80.0,
    atr7: float = 20.0,
    atr50: float = 20.0,
    spread_pct: float = 0.00004,
    spread_median_pct: float = 0.00004,
    macro_blocked: bool = False,
    news_blocked: bool = False,
    bar_timestamp_utc: str = "2026-12-04T06:00:00Z",
) -> MarketSnapshot:
    return MarketSnapshot(
        symbol=symbol,
        hour_lima=hour_lima,
        h1_adx=h1_adx,
        h1_ema20=h1_ema20,
        h1_ema50=h1_ema50,
        h1_close=h1_close,
        h1_atr=h1_atr,
        atr7=atr7,
        atr50=atr50,
        spread_pct=spread_pct,
        spread_median_pct=spread_median_pct,
        macro_blocked=macro_blocked,
        news_blocked=news_blocked,
        bar_timestamp_utc=bar_timestamp_utc,
    )


def _sig(
    engine: EngineId,
    direction: str,
    sl_distance: float,
    score: float = 0.0,
    as_of_utc: str = "2026-12-04T06:00:00Z",
) -> EngineSignal:
    return EngineSignal(engine=engine, direction=direction, sl_distance=sl_distance, score=score, as_of_utc=as_of_utc)


def test_regime_classification_all_six() -> None:
    router = AdaptiveStrategyRouter()
    assert router.classify_regime(_snap(h1_adx=28.0)) == MarketRegime.TREND_STRONG
    assert router.classify_regime(_snap(h1_adx=21.0)) == MarketRegime.TREND_MODERATE
    assert router.classify_regime(_snap(atr7=14.0, atr50=20.0)) == MarketRegime.COMPRESSION_SQUEEZE
    assert router.classify_regime(_snap(h1_adx=14.0)) == MarketRegime.RANGE_MEAN_REVERT
    assert router.classify_regime(_snap(h1_close=20350.0, h1_ema20=20100.0, h1_atr=80.0)) == MarketRegime.EXHAUSTION_EXTREME
    assert router.classify_regime(_snap(macro_blocked=True)) == MarketRegime.NO_TRADE_TOXIC
    assert router.classify_regime(_snap(spread_pct=0.00010, spread_median_pct=0.00004)) == MarketRegime.NO_TRADE_TOXIC


def test_routes_all_five_engines_to_proper_regimes_and_exits() -> None:
    router = AdaptiveStrategyRouter()
    portfolio = PortfolioState(equity_usd=500.0)

    # 1. Trend Following in TREND_STRONG
    d1 = router.route(
        _snap(symbol="USTECm", hour_lima=9, h1_adx=30.0),
        [_sig(EngineId.TREND_FOLLOWING, "LONG", sl_distance=30.0, score=85.0)],
        portfolio,
        entry_price=20150.0,
    )
    assert d1.approved
    assert d1.selected_engine == EngineId.TREND_FOLLOWING
    assert d1.exit_profile == ENGINE_EXIT_PROFILES[EngineId.TREND_FOLLOWING]

    # 2. Intraday ZBR in TREND_MODERATE
    d2 = router.route(
        _snap(symbol="USTECm", hour_lima=9, h1_adx=21.0),
        [_sig(EngineId.INTRADAY_ZBR, "LONG", sl_distance=30.0, score=80.0)],
        portfolio,
        entry_price=20150.0,
    )
    assert d2.approved
    assert d2.selected_engine == EngineId.INTRADAY_ZBR
    assert d2.exit_profile == ENGINE_EXIT_PROFILES[EngineId.INTRADAY_ZBR]

    # 3. Momentum Breakout in COMPRESSION_SQUEEZE
    d3 = router.route(
        _snap(symbol="USTECm", hour_lima=9, atr7=14.0, atr50=20.0),
        [_sig(EngineId.MOMENTUM_BREAKOUT, "LONG", sl_distance=25.0, score=82.0)],
        portfolio,
        entry_price=20150.0,
    )
    assert d3.approved
    assert d3.selected_engine == EngineId.MOMENTUM_BREAKOUT
    assert d3.exit_profile == ENGINE_EXIT_PROFILES[EngineId.MOMENTUM_BREAKOUT]

    # 4. Trend Reversal in EXHAUSTION_EXTREME (XAUUSDm)
    d4 = router.route(
        _snap(symbol="XAUUSDm", hour_lima=8, h1_close=2700.0, h1_ema20=2650.0, h1_atr=15.0),
        [_sig(EngineId.TREND_REVERSAL, "SHORT", sl_distance=10.0, score=78.0)],
        portfolio,
        entry_price=2700.0,
    )
    assert d4.approved
    assert d4.selected_engine == EngineId.TREND_REVERSAL
    assert d4.risk_multiplier == 0.5

    # 5. Scalping in RANGE_MEAN_REVERT (EURUSDm)
    d5 = router.route(
        _snap(symbol="EURUSDm", hour_lima=9, h1_adx=14.0, h1_close=1.0850, h1_ema20=1.0848, h1_ema50=1.0849, h1_atr=0.0020),
        [_sig(EngineId.SCALPING, "LONG", sl_distance=0.0015, score=75.0)],
        portfolio,
        entry_price=1.0850,
    )
    assert d5.approved
    assert d5.selected_engine == EngineId.SCALPING
    assert d5.exit_profile == ENGINE_EXIT_PROFILES[EngineId.SCALPING]


def test_directional_conflict_abstains_and_same_dir_picks_priority() -> None:
    router = AdaptiveStrategyRouter()
    portfolio = PortfolioState(equity_usd=500.0)
    snap = _snap(symbol="USTECm", hour_lima=9, h1_adx=30.0)

    conflict = router.route(
        snap,
        [
            _sig(EngineId.TREND_FOLLOWING, "LONG", sl_distance=30.0, score=90.0),
            _sig(EngineId.INTRADAY_ZBR, "SHORT", sl_distance=25.0, score=85.0),
        ],
        portfolio,
        entry_price=20150.0,
    )
    assert not conflict.approved
    assert conflict.rejection_reason == "directional_conflict"

    aligned = router.route(
        snap,
        [
            _sig(EngineId.INTRADAY_ZBR, "LONG", sl_distance=25.0, score=90.0),
            _sig(EngineId.TREND_FOLLOWING, "LONG", sl_distance=30.0, score=80.0),
        ],
        portfolio,
        entry_price=20150.0,
    )
    assert aligned.approved
    assert aligned.selected_engine == EngineId.TREND_FOLLOWING
    assert aligned.confluence_tags == ("intraday_zbr",)


def test_session_small_account_cluster_and_circuit_breakers() -> None:
    router = AdaptiveStrategyRouter()

    # Session blocked (Lima 13:00)
    blocked_sess = router.route(
        _snap(symbol="USTECm", hour_lima=13),
        [_sig(EngineId.TREND_FOLLOWING, "LONG", sl_distance=30.0)],
        PortfolioState(equity_usd=500.0),
        entry_price=20150.0,
    )
    assert not blocked_sess.approved
    assert "session_blocked" in blocked_sess.rejection_reason

    # Small account ($100) blocks XAUUSDm ($11.45 min lot risk = 11.45% > 3%)
    small_acc = router.route(
        _snap(symbol="XAUUSDm", hour_lima=8),
        [_sig(EngineId.TREND_FOLLOWING, "LONG", sl_distance=12.0)],
        PortfolioState(equity_usd=100.0, max_risk_pct_per_trade=0.03),
        entry_price=2650.0,
    )
    assert not small_acc.approved
    assert "min_lot_risk_exceeds_budget" in small_acc.rejection_reason

    # US_INDICES cluster cap: USTECm open blocks US500m
    cluster_blocked = router.route(
        _snap(symbol="US500m", hour_lima=9),
        [_sig(EngineId.TREND_FOLLOWING, "LONG", sl_distance=10.0)],
        PortfolioState(equity_usd=500.0, open_positions={"USTECm": {"direction": "LONG"}}),
        entry_price=5900.0,
    )
    assert not cluster_blocked.approved
    assert "cluster_cap_US_INDICES" in cluster_blocked.rejection_reason

    # EURUSDm + XAUUSDm same direction halves risk_multiplier
    eur_halved = router.route(
        _snap(symbol="EURUSDm", hour_lima=8),
        [_sig(EngineId.TREND_FOLLOWING, "LONG", sl_distance=0.0020)],
        PortfolioState(equity_usd=500.0, open_positions={"XAUUSDm": {"direction": "LONG"}}),
        entry_price=1.0850,
    )
    assert eur_halved.approved
    assert eur_halved.risk_multiplier == 0.5

    # Daily loss limit -3.0R blocks all
    daily_stop = router.route(
        _snap(symbol="USTECm", hour_lima=9),
        [_sig(EngineId.TREND_FOLLOWING, "LONG", sl_distance=30.0)],
        PortfolioState(equity_usd=500.0, daily_realized_r=-3.1),
        entry_price=20150.0,
    )
    assert not daily_stop.approved
    assert "daily_loss_limit" in daily_stop.rejection_reason

    # Experimental BTCUSDTm blocked by default, allowed when allow_experimental=True
    btc_blocked = router.route(
        _snap(symbol="BTCUSDTm", hour_lima=10),
        [_sig(EngineId.TREND_FOLLOWING, "LONG", sl_distance=500.0)],
        PortfolioState(equity_usd=500.0),
        entry_price=95000.0,
    )
    assert not btc_blocked.approved
    assert "experimental_market_disabled" in btc_blocked.rejection_reason

    exp_router = AdaptiveStrategyRouter(allow_experimental=True)
    btc_ok = exp_router.route(
        _snap(symbol="BTCUSDTm", hour_lima=10),
        [_sig(EngineId.TREND_FOLLOWING, "LONG", sl_distance=500.0)],
        PortfolioState(equity_usd=500.0),
        entry_price=95000.0,
    )
    assert btc_ok.approved
