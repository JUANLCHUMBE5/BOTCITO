"""Build entry candidates from the market strategy and institutional detectors."""

from __future__ import annotations

import logging

import pandas as pd

from backend.intelligence.ai_filter import SignalDecision
from backend.markets.base.base_strategy import BaseMarketStrategy
from backend.markets.base.market_types import MarketCategory, MarketSessionState
from backend.markets.forex.risk_profile import ForexRiskProfile
from backend.signals.indicators import candle_size_ratios
from backend.signals.institutional_price_action import detect_price_action_setups
from backend.signals.institutional_tracker import InstitutionalSetupTracker
from backend.signals.institutional_volume import evaluate_volume_setups
from backend.signals.capitulation import detect_capitulation_setup
from backend.signals.smc_fvg_fib import detect_smc_fvg_fib_setup
from backend.signals.swing_htf import detect_swing_htf_setup
from backend.signals.swing_h1 import detect_swing_h1_setup
from backend.signals.zone_bos_retest import detect_zone_bos_retest_setup


def meets_entry_geometry(
    direction: str, entry: float, stop: float, target: float, minimum_stop: float = 0.0,
) -> bool:
    sign = 1 if direction == "LONG" else -1
    risk = sign * (entry - stop)
    reward = sign * (target - entry)
    return entry > 0 and stop > 0 and target > 0 and risk > 0 and risk + 1e-9 >= minimum_stop and reward + 1e-9 >= 2 * risk


def minimum_entry_stop(strategy: BaseMarketStrategy, price: float, spread: float) -> float:
    minimum_stop = 0.0
    if strategy.category == MarketCategory.FOREX:
        minimum_stop = ForexRiskProfile.get_min_stop_distance(strategy.symbol)
    elif strategy.category in (MarketCategory.GOLD, MarketCategory.INDICES, MarketCategory.EQUITIES):
        minimum_stop = float(strategy.get_risk_parameters().min_stop_distance_points or 0.0)
    elif strategy.category == MarketCategory.CRYPTO:
        minimum_stop = max(price * 0.0025, spread)
    elif strategy.category == MarketCategory.ENERGY:
        minimum_stop = 0.35

    if strategy.config is not None:
        minimum_stop = max(minimum_stop, price * strategy.configured_fixed_stop_loss_pct(0.0))
    return minimum_stop


def evaluate_candle_quality(row: pd.Series, setup_name: str) -> bool:
    body_to_range, body_atr, range_atr = candle_size_ratios(row, float(row.get("atr_14", 0.0)))
    if "pinbar" in setup_name or "shooting_star" in setup_name:
        return range_atr >= 0.80
    return body_to_range >= 0.35 and body_atr >= 0.45


def evaluate_market_entry(
    strategy: BaseMarketStrategy,
    tracker: InstitutionalSetupTracker,
    frame: pd.DataFrame,
    row: pd.Series,
    context: dict,
    timeframes: dict[str, pd.DataFrame],
    account_state,
    logger: logging.Logger,
    *,
    strategy_mode: str = "",
) -> tuple[str, str, SignalDecision]:
    symbol = strategy.symbol
    price = float(row["close"])
    session = strategy.get_session_info(strategy.candle_time(row))
    context["session_state"] = str(getattr(session.state, "value", session.state) or "")
    context["session_name"] = str(getattr(session, "current_session", "") or "")
    if not session.is_tradable:
        return "HOLD", "", SignalDecision(False, 0.0, "session_veto", session.reason)

    h1, m15, m5 = (timeframes.get(key) for key in ("1h", "15m", "5m"))
    h4 = timeframes.get("4h")
    spread = float(context.get("micro_spread_pct", 0.0)) * price
    minimum_stop = minimum_entry_stop(strategy, price, spread)
    max_stop_distance = price * (0.008 if strategy.category == MarketCategory.GOLD else 0.012)

    swing_cfg = getattr(getattr(strategy, "config", None), "strategy", None)
    swing_enabled = True
    if swing_cfg is not None and hasattr(swing_cfg, "bool_for_symbol"):
        swing_enabled = swing_cfg.bool_for_symbol(symbol, "swing_htf_enabled", True)
    if swing_enabled and context.get("session_state") == MarketSessionState.OPEN_ACTIVE.value:
        swing_max_stop = price * (0.035 if strategy.category == MarketCategory.GOLD else 0.03)
        swing = detect_swing_htf_setup(
            h4, h1, m15, row, context, symbol, minimum_stop, swing_max_stop,
        )
        if swing.valid and meets_entry_geometry(
            swing.direction, price, swing.stop_loss_price, swing.take_profit_price, minimum_stop,
        ):
            decision = SignalDecision(True, swing.score, swing.setup_name, swing.reason)
            decision.stop_loss_price = swing.stop_loss_price
            decision.take_profit_price = swing.take_profit_price
            return swing.direction, swing.setup_name, decision

    if context.get("session_state") == MarketSessionState.OPEN_ACTIVE.value:
        swing1_max_stop = price * (0.025 if strategy.category == MarketCategory.GOLD else 0.02)
        swing1 = detect_swing_h1_setup(
            h1, m15, m5, row, context, symbol, minimum_stop, swing1_max_stop,
        )
        if swing1.valid and meets_entry_geometry(
            swing1.direction, price, swing1.stop_loss_price, swing1.take_profit_price, minimum_stop,
        ):
            decision = SignalDecision(True, swing1.score, swing1.setup_name, swing1.reason)
            decision.stop_loss_price = swing1.stop_loss_price
            decision.take_profit_price = swing1.take_profit_price
            return swing1.direction, swing1.setup_name, decision

    cap_max_stop = price * (0.03 if strategy.category == MarketCategory.GOLD else 0.025)
    cap = detect_capitulation_setup(
        m15, h1, m5, row, context, symbol, minimum_stop, cap_max_stop,
    )
    if cap.valid and meets_entry_geometry(
        cap.direction, price, cap.stop_loss_price, cap.take_profit_price, minimum_stop,
    ):
        decision = SignalDecision(True, cap.score, cap.setup_name, cap.reason)
        decision.stop_loss_price = cap.stop_loss_price
        decision.take_profit_price = cap.take_profit_price
        return cap.direction, cap.setup_name, decision

    active_mode = (strategy_mode or str(getattr(strategy.config, "strategy_mode", "") or "")).lower()
    if active_mode == "zone_bos_retest":
        zbr = detect_zone_bos_retest_setup(
            h1, m15, m5, row, context, symbol, minimum_stop, max_stop_distance,
        )
        if zbr.valid and meets_entry_geometry(
            zbr.direction, price, zbr.stop_loss_price, zbr.take_profit_price, minimum_stop,
        ):
            decision = SignalDecision(True, zbr.score, zbr.setup_name, zbr.reason)
            decision.stop_loss_price = zbr.stop_loss_price
            decision.take_profit_price = zbr.take_profit_price
            return zbr.direction, zbr.setup_name, decision
        return "HOLD", "", SignalDecision(False, 0.0, "zone_bos_retest", zbr.reason)

    if h1 is not None and m5 is not None and len(h1) >= 5 and len(m5) >= 3:
        try:
            tracker.evaluate_incoming_setups(detect_price_action_setups(h1, m5, symbol=symbol, spread=spread))
        except Exception:
            logger.warning("Error escaneando acción del precio en %s", symbol, exc_info=True)
    if m15 is not None and len(m15) >= 5:
        try:
            tracker.evaluate_incoming_setups(evaluate_volume_setups(m15, m5, symbol=symbol, spread=spread))
        except Exception:
            logger.warning("Error escaneando volumen institucional en %s", symbol, exc_info=True)
    if m5 is not None and not m5.empty:
        tracker.update_with_candle(m5.iloc[-1], timeframe="5m")

    triggered = sorted(tracker.get_triggered_setups(), key=lambda candidate: (
        candidate.risk_reward_ratio, candidate.created_at,
    ), reverse=True)
    h1_bull = bool(context.get("trend_1h_aligned") or context.get("trend_1h") == "BULLISH")
    h1_bear = bool(context.get("trend_1h_bearish") or context.get("trend_1h") == "BEARISH")
    m15_bull = bool(context.get("trend_15m_aligned") or context.get("trend_15m") == "BULLISH")
    m15_bear = bool(context.get("trend_15m_bearish") or context.get("trend_15m") == "BEARISH")

    def _htf_allows(direction: str) -> bool:
        if direction == "LONG":
            return not (h1_bear and not h1_bull)
        return not (h1_bull and not h1_bear)

    for institutional in triggered:
        direction = "LONG" if institutional.is_long else "SHORT"
        if not _htf_allows(direction):
            continue
        stop = float(institutional.stop_loss_price)
        target = float(institutional.take_profit_price)
        if abs(price - stop) > max_stop_distance + 1e-9:
            continue
        if meets_entry_geometry(direction, price, stop, target, minimum_stop):
            setup = f"inst_{institutional.setup_type}_{direction.lower()}"
            decision = SignalDecision(True, 96.0, setup, f"Institutional setup: {institutional.setup_id}")
            decision.stop_loss_price = stop
            decision.take_profit_price = target
            decision.institutional_setup_id = institutional.setup_id
            decision.invalidation_price = institutional.invalidation_price or stop
            return direction, setup, decision

    smc_frame = m5 if m5 is not None and len(m5) >= 12 else frame
    smc = detect_smc_fvg_fib_setup(
        smc_frame, context,
        max_stop_distance=max(price * 0.008, minimum_stop * 2.0) if strategy.category == MarketCategory.GOLD else None,
    )
    if smc and smc.valid and _htf_allows(smc.direction) and meets_entry_geometry(
        smc.direction, price, smc.stop_loss_price, smc.take_profit_price, minimum_stop,
    ):
        setup = f"smc_fvg_fib_{smc.direction.lower()}"
        decision = SignalDecision(True, 92.0, setup, smc.reason)
        decision.stop_loss_price = smc.stop_loss_price
        decision.take_profit_price = smc.take_profit_price
        return smc.direction, setup, decision

    analysis = strategy.analyze_market(row, frame, context, account_state)

    confidence = f"{strategy.category.value}_modular"
    reason = "; ".join(analysis.reasons) or f"{strategy.category.value} modular en espera de setup claro"
    decision = SignalDecision(analysis.action in {"LONG", "SHORT"}, analysis.score, confidence, reason)
    decision.stop_loss_price = analysis.stop_loss_price
    decision.take_profit_price = analysis.take_profit_price
    return analysis.action, analysis.setup_name, decision
