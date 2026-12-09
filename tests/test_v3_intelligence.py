from __future__ import annotations

import pandas as pd
import pytest

from backend.signals.adaptive_router import EngineId
from backend.v3.intelligence import (
    AdaptivePositionManager,
    ContinuousMarketIntelligence,
    LiquidityIntelligenceEngine,
    ManagedPositionState,
    MultiTimeframeAnalyzer,
    OpportunityIntelligenceEngine,
)


def _make_ohlcv_df(
    start_ts: str,
    periods: int,
    freq: str = "5min",
    base_price: float = 100.0,
    step: float = 0.2,
    include_unclosed_spike: bool = False,
) -> pd.DataFrame:
    timestamps = pd.date_range(start=start_ts, periods=periods, freq=freq, tz="UTC")
    rows = []
    price = base_price
    for i, ts in enumerate(timestamps):
        o = price
        c = price + step
        h = max(o, c) + 0.35
        l = min(o, c) - 0.35
        rows.append(
            {
                "timestamp": ts,
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "volume": 1000.0 + i * 10.0,
                "is_closed": True,
            }
        )
        price = c

    if include_unclosed_spike and rows:
        rows[-1]["is_closed"] = False
        rows[-1]["high"] = rows[-1]["high"] + 50.0
        rows[-1]["close"] = rows[-1]["close"] + 45.0
    return pd.DataFrame(rows)


def test_causality_excludes_incomplete_candles() -> None:
    df_clean = _make_ohlcv_df("2026-12-01 00:00:00", periods=40, freq="5min")
    df_with_unclosed = _make_ohlcv_df(
        "2026-12-01 00:00:00", periods=41, freq="5min", include_unclosed_spike=True
    )

    mtf = MultiTimeframeAnalyzer()
    res_clean = mtf.analyze_timeframe("M5", df_clean)
    res_unclosed = mtf.analyze_timeframe("M5", df_with_unclosed)

    assert res_clean is not None and res_unclosed is not None
    assert res_clean.closed_timestamp == res_unclosed.closed_timestamp
    assert res_clean.close == pytest.approx(res_unclosed.close)
    assert res_clean.bar_count == res_unclosed.bar_count

    # Also test drop_last_incomplete=True when is_closed column is absent
    df_no_col = df_with_unclosed.drop(columns=["is_closed"])
    res_dropped = mtf.analyze_timeframe("M5", df_no_col, drop_last_incomplete=True)
    assert res_dropped is not None
    assert res_dropped.close == pytest.approx(res_clean.close)


def test_mtf_analyzer_base_and_optional_timeframes() -> None:
    mtf = MultiTimeframeAnalyzer()
    frames = {
        "D1": _make_ohlcv_df("2026-10-01 00:00:00", periods=45, freq="1D", step=0.5),
        "H4": _make_ohlcv_df("2026-11-15 00:00:00", periods=45, freq="4h", step=0.3),
        "H1": _make_ohlcv_df("2026-11-28 00:00:00", periods=45, freq="1h", step=0.2),
        "M15": _make_ohlcv_df("2026-12-01 00:00:00", periods=45, freq="15min", step=0.1),
        "M5": _make_ohlcv_df("2026-12-01 08:00:00", periods=45, freq="5min", step=0.08),
        "M1": _make_ohlcv_df("2026-12-01 11:00:00", periods=45, freq="1min", step=0.03),
    }
    res = mtf.analyze(frames)
    assert set(res.base_timeframes.keys()) == {"H4", "H1", "M15", "M5"}
    assert set(res.optional_timeframes.keys()) == {"D1", "M1"}
    assert res.htf_bias == "BULLISH"
    assert res.alignment_score > 0.0
    m5 = res.base_timeframes["M5"]
    assert m5.ema_20 > m5.ema_50
    assert m5.adx > 0.0
    assert m5.atr > 0.0
    assert 0.0 <= m5.rsi <= 100.0


def test_continuous_market_intelligence_decouples_analysis_from_trading() -> None:
    intel = ContinuousMarketIntelligence(max_spread_atr_ratio=0.20)
    frames = {
        "H4": _make_ohlcv_df("2026-11-15 00:00:00", periods=35, freq="4h", step=0.3),
        "H1": _make_ohlcv_df("2026-11-28 00:00:00", periods=35, freq="1h", step=0.2),
        "M15": _make_ohlcv_df("2026-12-01 00:00:00", periods=35, freq="15min", step=0.1),
        "M5": _make_ohlcv_df("2026-12-01 08:00:00", periods=35, freq="5min", step=0.05),
    }
    # High spread blocks trading, but continuous analysis remains active
    snap = intel.on_candle_close("USTECm", frames, primary_tf="M5", spread=5.0)
    assert snap is not None
    assert snap.analysis_active is True
    assert snap.analysis_mode == "CONTINUOUS_OBSERVATION"
    assert snap.trading_allowed is False
    assert snap.abstention_reason.startswith("spread_to_atr_exceeded:")

    # Same bar is not re-processed unless force=True
    assert intel.on_candle_close("USTECm", frames, primary_tf="M5", spread=0.01) is None
    snap_forced = intel.on_candle_close("USTECm", frames, primary_tf="M5", spread=0.01, force=True)
    assert snap_forced is not None
    assert snap_forced.trading_allowed is True


def test_liquidity_intelligence_pdh_pdl_sweep_and_volume_source() -> None:
    # Build 2 days of H1 data so PDH/PDL and PWH/PWL exist
    day1 = _make_ohlcv_df("2026-11-30 00:00:00", periods=24, freq="1h", base_price=100.0, step=0.1)
    day2 = _make_ohlcv_df("2026-12-01 00:00:00", periods=16, freq="1h", base_price=102.0, step=-0.05)
    df = pd.concat([day1, day2], ignore_index=True)

    expected_pdh = float(day1["high"].max())
    expected_pdl = float(day1["low"].min())

    # Craft a sweep of PDH on the final closed bar (wick above PDH, close below PDH)
    df.loc[df.index[-1], "high"] = expected_pdh + 0.50
    df.loc[df.index[-1], "close"] = expected_pdh - 0.20

    cfd_engine = LiquidityIntelligenceEngine(volume_source="TICK_VOLUME_CFD")
    cex_engine = LiquidityIntelligenceEngine(volume_source="CENTRALIZED_EXCHANGE")

    res_cfd = cfd_engine.analyze(df)
    res_cex = cex_engine.analyze(df)

    assert res_cfd is not None and res_cex is not None
    assert res_cfd.is_tick_volume_proxy is True
    assert res_cex.is_tick_volume_proxy is False
    assert res_cfd.volume_confidence_weight < res_cex.volume_confidence_weight
    assert res_cfd.levels.pdh == pytest.approx(expected_pdh)
    assert res_cfd.levels.pdl == pytest.approx(expected_pdl)
    assert any(s.level_name == "PDH" and s.direction == "BEARISH" for s in res_cfd.sweeps)


def test_opportunity_intelligence_tracking_and_counterfactuals() -> None:
    opp = OpportunityIntelligenceEngine(max_tracking_bars=10)
    r_acc = opp.record_detected(
        timestamp="2026-12-01T10:00:00Z",
        symbol="USTECm",
        timeframe="M5",
        engine_id="intraday_zbr",
        direction="LONG",
        entry_price=100.0,
        stop_loss=98.0,
        take_profit=106.0,
        opportunity_id="opp-1",
    )
    opp.mark_accepted(r_acc.opportunity_id, latency_ms=12.5, reason="confluence_ok")
    opp.update_excursions("opp-1", high=103.0, low=99.0, close=102.0)
    opp.update_excursions("opp-1", high=106.5, low=101.0, close=106.0)

    r_rej = opp.record_detected(
        timestamp="2026-12-01T10:15:00Z",
        symbol="EURUSDm",
        timeframe="M15",
        engine_id="trend_following",
        direction="SHORT",
        entry_price=1.1000,
        stop_loss=1.1020,
        take_profit=1.0940,
        opportunity_id="opp-2",
    )
    opp.mark_rejected(r_rej.opportunity_id, latency_ms=4.0, reason="spread_too_high")
    opp.update_excursions("opp-2", high=1.1025, low=1.0995, close=1.1022)

    summary = opp.summary()
    assert summary["total_detected"] == 2
    assert summary["accepted_count"] == 1
    assert summary["rejected_count"] == 1
    assert opp.get("opp-1").counterfactual_hit == "TP"
    assert opp.get("opp-1").mfe_r == pytest.approx(3.25)
    assert opp.get("opp-2").counterfactual_hit == "SL"
    assert summary["rejected_counterfactual_expectancy_r"] == pytest.approx(-1.0)


def test_adaptive_position_manager_exits_and_overnight() -> None:
    mgr = AdaptivePositionManager()
    sl = mgr.compute_structural_sl("LONG", entry_price=100.0, swing_level=98.5, atr=1.0)
    tp = mgr.compute_adaptive_tp("LONG", entry_price=100.0, stop_loss=sl, engine_id=EngineId.TREND_FOLLOWING)
    assert sl < 98.5
    assert tp > 100.0

    pos = ManagedPositionState(
        position_id="pos-1",
        symbol="USTECm",
        side="LONG",
        engine_id=EngineId.INTRADAY_ZBR,
        entry_price=100.0,
        initial_stop_loss=98.0,
        current_stop_loss=98.0,
        take_profit=106.0,
        trailing_mode="CHANDELIER",
    )
    # Move >= 1R triggers both BE (1.0R) and partial (1.0R) for INTRADAY_ZBR
    mgr.step_position(pos, high=102.5, low=99.8, close=102.2, atr=0.8)
    assert pos.be_armed is True
    assert pos.partial_taken is True
    assert pos.runner_active is True
    assert pos.current_stop_loss >= 100.0

    overnight = mgr.evaluate_overnight_continuity(pos, htf_bias="BULLISH", current_utc_hour=21)
    assert overnight.action == "HOLD_OVERNIGHT"
    assert overnight.is_protected is True

    bars = _make_ohlcv_df("2026-12-01 08:00:00", periods=25, freq="5min", base_price=100.0, step=0.25)
    comparison = mgr.compare_exit_policies(
        symbol="USTECm",
        side="LONG",
        engine_id=EngineId.INTRADAY_ZBR,
        entry_price=100.0,
        initial_stop_loss=98.0,
        take_profit=106.0,
        bars=bars,
    )
    assert set(comparison.keys()) == {"ATR", "CHANDELIER", "STRUCTURAL_M15", "STRUCTURAL_H1"}
