from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any

import pandas as pd

from backend.config.config import uses_mt5_orders
from backend.risk.risk import get_exposure_keys, is_position_protected
from backend.services.entry_policy import daily_entry_rejection
from backend.services.trader_signal_pipeline import SignalEvaluation, SignalPipelineMixin
from backend.signals.timeframes import (
    build_closed_timeframe_context,
    summarize_timeframe,
)


class SignalExecutionMixin(SignalPipelineMixin):
    """Compromiso, ejecución y registro de la señal evaluada."""

    def _evaluate_signals(self, frame: pd.DataFrame, row: pd.Series, market_context: dict[str, Any]) -> None:
        ctx = self._begin_signal_evaluation(frame, row, market_context)
        if ctx is None:
            return
        if not self._detect_entry_signal(ctx):
            return
        self._score_entry_signal(ctx)
        self._apply_entry_gates(ctx)
        self._prepare_entry_plan(ctx)
        self._reserve_portfolio_capacity(ctx)
        self._publish_signal_snapshot(ctx)
        self._apply_counter_trend_filters(ctx)
        self._execute_approved_entry(ctx)
        self._audit_signal_evaluation(ctx)

    def _reserve_portfolio_capacity(self, ctx: SignalEvaluation) -> None:
        strategy = ctx.strategy
        market_context = ctx.market_context
        exposure_keys = []
        if ctx.approved and not ctx.rejection:
            bucket_cap = None
            if strategy.correlation_guard_enabled:
                atr_average = float(ctx.row.get("atr_14_sma20", 0.0) or 0.0)
                atr_ratio = (
                    float(ctx.row.get("atr_14", 0.0)) / atr_average
                    if atr_average > 0 else float(ctx.row.get("atr_ratio_20", 1.0))
                )
                high_vol_stress = (
                    market_context.get("risk_state") == "sobreextendido"
                    or (strategy.spread_limit_pct > 0 and ctx.spread_pct >= 0.75 * strategy.spread_limit_pct)
                    or atr_ratio >= strategy.high_vol_atr_ratio_threshold
                )
                bucket_cap = (
                    strategy.high_vol_max_unprotected_per_bucket if high_vol_stress
                    else strategy.max_unprotected_per_bucket
                )
                exposure_keys = get_exposure_keys(self.symbol, ctx.direction)
            with self.runtime.lock:
                portfolio_positions = self._open_positions()
                open_positions_count = len(portfolio_positions)
                if uses_mt5_orders(self.app_config.trading_mode):
                    open_positions_count = max(
                        open_positions_count,
                        self.client.get_global_open_position_count(),
                    )
                base_max = min(self.app_config.strategy.max_simultaneous_positions, 8) if self.app_config.strategy.max_simultaneous_positions > 0 else 4
                maximum = base_max
                if open_positions_count >= maximum:
                    ctx.rejection = f"techo global de posiciones alcanzado ({open_positions_count}/{maximum})"
                else:
                    existing_positions_protected = bool(portfolio_positions) and all(
                        is_position_protected(position)
                        for position in portfolio_positions
                    )
                    daily_loss_cap = float(self.app_config.strategy.circuit_breaker_daily_loss_usd)
                    open_risk_usd = 0.0
                    jpy_rate = 0.0
                    if any("JPY" in str(getattr(pos, "symbol", "")).upper() for pos in portfolio_positions) \
                            and hasattr(self.client, "get_last_price"):
                        try:
                            jpy_rate = float(self.client.get_last_price("USDJPYm") or 0.0)
                        except Exception:
                            jpy_rate = 0.0
                    for pos in portfolio_positions:
                        if pos.breakeven_armed or pos.stop_loss_price <= 0:
                            continue
                        adverse_dist = (
                            max(0.0, pos.entry_price - pos.stop_loss_price)
                            if pos.side == "LONG"
                            else max(0.0, pos.stop_loss_price - pos.entry_price)
                        )
                        if adverse_dist <= 0:
                            continue
                        c_size = (
                            pos.cost_usdt / (pos.entry_price * max(pos.quantity, 1e-12))
                            if pos.entry_price > 0 and pos.quantity > 0
                            else 0.0
                        )
                        pos_risk = adverse_dist * pos.quantity * c_size
                        if "JPY" in pos.symbol.upper():
                            divisor = jpy_rate if jpy_rate > 0 else pos.entry_price
                            if divisor > 0:
                                pos_risk /= divisor
                        open_risk_usd += pos_risk
                    new_trade_risk = float(ctx.sizing_preview.get("risk_usd", 0.0) or 0.0)
                    remaining_daily_cap = max(0.0, daily_loss_cap + float(ctx.daily_stats.get("realized_pnl", 0.0) or 0.0))
                    if daily_loss_cap > 0 and (open_risk_usd + new_trade_risk) > remaining_daily_cap + 1e-6:
                        ctx.slot_reserved = False
                        ctx.rejection = (
                            f"riesgo abierto total ({open_risk_usd + new_trade_risk:.2f} USD) "
                            f"supera límite diario restante ({remaining_daily_cap:.2f} USD)"
                        )
                    else:
                        ctx.slot_reserved, portfolio_rejection = self.runtime.reserve_portfolio_entry(
                            open_positions=open_positions_count,
                            maximum=maximum,
                            score=ctx.eligibility_score,
                            second_min_score=self.app_config.strategy.value_for_symbol(
                                self.symbol,
                                "second_position_min_score",
                                self.app_config.strategy.second_position_min_score,
                            ),
                            second_requires_protected=self.app_config.strategy.bool_for_symbol(
                                self.symbol,
                                "second_position_requires_protected",
                                self.app_config.strategy.second_position_requires_protected,
                            ),
                            third_min_score=self.app_config.strategy.third_position_min_score,
                            third_requires_protected=self.app_config.strategy.third_position_requires_protected,
                            existing_positions_protected=existing_positions_protected,
                            symbol=self.symbol,
                            side=ctx.direction,
                            bucket_cap=bucket_cap,
                            portfolio_positions=portfolio_positions,
                        )
                        if not ctx.slot_reserved:
                            ctx.rejection = portfolio_rejection

        if (
            ctx.approved and not ctx.rejection and ctx.slot_reserved
            and self.signal_coordinator is not None
            and self.app_config.strategy.execution_enabled_for_symbol(self.symbol)
        ):
            try:
                selected, winner = self.signal_coordinator.submit(
                    account_name=self.account.name,
                    candle_key=ctx.candle_key,
                    symbol=self.symbol,
                    score=ctx.decision.score + self.app_config.strategy.value_for_symbol(
                        self.symbol, "portfolio_priority_bonus", 0.0
                    ),
                    eligible=True,
                )
            except Exception:
                self.runtime.release_entry(exposure_keys=exposure_keys)
                ctx.slot_reserved = False
                ctx.rejection = "ranking global: coordinador no disponible"
                self.logger.exception("No se pudo completar el ranking global de %s", self.symbol)
            else:
                if not selected:
                    self.runtime.release_entry(exposure_keys=exposure_keys)
                    ctx.slot_reserved = False
                    ctx.rejection = (
                        f"ranking global: señal superior en {winner}"
                        if winner
                        else "ranking global: ninguna señal elegible"
                    )
        ctx.approved = bool(ctx.approved and not ctx.rejection and ctx.slot_reserved)
        ctx.exposure_keys = exposure_keys

    def _publish_signal_snapshot(self, ctx: SignalEvaluation) -> None:
        try:
            ctx.audit_reason = ctx.rejection or f"{ctx.direction}: {ctx.decision.reason}"
            if ctx.ml_veto_overridden:
                ctx.audit_reason += (
                    f"; ML advisory {float(ctx.ml_probability or 0.0):.1%} no veto "
                    f"(impulse BTC PAPER score {ctx.decision.score:.0f})"
                )
            ctx.effective_rejection_reason = (
                "" if ctx.approved else (ctx.rejection or ctx.decision.reason)
            )
            timeframe_analysis = list(ctx.market_context.get("timeframe_analysis", []))
            base_timeframe = self.app_config.timeframe
            base_context = build_closed_timeframe_context(ctx.frame, base_timeframe)
            if base_context and all(item["timeframe"] != base_timeframe for item in timeframe_analysis):
                timeframe_analysis.insert(0, summarize_timeframe(base_context, base_timeframe))
            ctx.timeframe_analysis = timeframe_analysis

            with self.snapshot_lock:
                self.latest_ai_decision = {
                    "symbol": self.symbol,
                    "direction": ctx.direction if ctx.approved or ctx.decision.score > 0 else None,
                    "signal_state": "APPROVED" if ctx.approved else "NO_SIGNAL" if ctx.decision.score == 0 else "FILTERED",
                    "score": ctx.decision.score,
                    "confidence": ctx.decision.confidence,
                    "approved": ctx.approved,
                    "experiment_mode": ctx.experiment_active,
                    "experiment_setup": ctx.entry_setup,
                    "candidate_setups": ctx.candidate_setups,
                    "confluence_groups": ctx.confluence_groups,
                    "confluence_confirmations": ctx.confluence_confirmations,
                    "confluence_count": len(ctx.confluence_groups),
                    "ml_available": ctx.ml_available,
                    "ml_approved": ctx.ml_approved,
                    "ml_probability": ctx.ml_probability,
                    "ml_threshold": ctx.ml_threshold,
                    "rag_samples": ctx.rag_samples,
                    "rag_confidence_delta": ctx.rag_confidence_delta,
                    "rag_reason": ctx.rag_reason,
                    "long_score": ctx.long_decision.score,
                    "short_score": ctx.short_decision.score,
                    "reasons": ctx.decision.reason.split(", ") if ctx.decision.reason else [],
                    "market_regime": ctx.market_context.get("market_regime", "normal"),
                    "trend_15m": ctx.market_context.get("trend_15m_aligned", False),
                    "trend_1h": ctx.market_context.get("trend_1h_aligned", False),
                    "zone_long_prob": ctx.market_context.get("zone_long_probability", 0.0),
                    "zone_short_prob": ctx.market_context.get("zone_short_probability", 0.0),
                    "zone_long_grade": ctx.market_context.get("zone_long_grade", 0),
                    "zone_short_grade": ctx.market_context.get("zone_short_grade", 0),
                    "evaluated_at": datetime.now(timezone.utc).isoformat(),
                    "execution_enabled": self.app_config.strategy.execution_enabled_for_symbol(self.symbol),
                    "daily_entries": int(ctx.daily_stats["entries"]),
                    "daily_entry_limit": self.app_config.strategy.max_daily_entries,
                    "daily_realized_pnl": round(float(ctx.daily_stats["realized_pnl"]), 2),
                    "daily_peak_profit": round(ctx.daily_peak_profit, 2),
                    "daily_profit_lock_floor": round(ctx.daily_profit_floor, 2),
                    "rejection_reason": ctx.effective_rejection_reason,
                    "timeframe_analysis": timeframe_analysis,
                    "sizing_preview": ctx.sizing_preview,
                    "portfolio_rank_score": ctx.decision.score + self.app_config.strategy.value_for_symbol(
                        self.symbol, "portfolio_priority_bonus", 0.0
                    ),
                }
        except Exception:
            if ctx.slot_reserved:
                self.runtime.release_entry(exposure_keys=ctx.exposure_keys)
            raise

    def _apply_counter_trend_filters(self, ctx: SignalEvaluation) -> None:
        if not (ctx.approved and not ctx.experiment_active):
            return
        tf_trends = {
            str(item.get("timeframe", "")).upper(): str(item.get("trend") or item.get("bias") or "")
            for item in (ctx.timeframe_analysis or [])
            if isinstance(item, dict)
        }
        h1_trend = tf_trends.get("H1", tf_trends.get("1H", ""))
        m5_trend = tf_trends.get("M5", tf_trends.get("5M", ""))
        is_counter_m5 = (ctx.direction == "LONG" and m5_trend == "Bajista") or (
            ctx.direction == "SHORT" and m5_trend == "Alcista"
        )
        if is_counter_m5:
            ctx.approved = False
            ctx.effective_rejection_reason = "m5_en_contra_sin_giro_confirmado"
            with self.snapshot_lock:
                if isinstance(self.latest_ai_decision, dict):
                    self.latest_ai_decision.update({
                        "approved": False,
                        "signal_state": "FILTERED",
                        "rejection_reason": ctx.effective_rejection_reason,
                    })
            if ctx.slot_reserved:
                self.runtime.release_entry(exposure_keys=ctx.exposure_keys)
                ctx.slot_reserved = False
        is_counter_h1 = ctx.approved and ((ctx.direction == "LONG" and h1_trend == "Bajista") or (
            ctx.direction == "SHORT" and h1_trend == "Alcista"
        ))
        if is_counter_h1:
            spread_ratio_ct = float(ctx.market_context.get("spread_ratio", 1.0) or 1.0)
            if ctx.direction == "LONG":
                has_extra_struct = any(
                    bool(ctx.market_context.get(k))
                    for k in ("choch_detected", "liquidity_sweep", "m5_bos_long", "bos_15m_bullish", "sfp_bullish", "pdl_sweep_bullish")
                ) or (bool(ctx.market_context.get("bos_detected")) and bool(ctx.market_context.get("retest_detected")))
            else:
                has_extra_struct = any(
                    bool(ctx.market_context.get(k))
                    for k in ("choch_detected", "liquidity_sweep", "m5_bos_short", "bos_15m_bearish", "sfp_bearish", "pdh_sweep_bearish")
                ) or (bool(ctx.market_context.get("bos_detected")) and bool(ctx.market_context.get("retest_detected")))
            if spread_ratio_ct > 1.5 or not has_extra_struct:
                ctx.approved = False
                ctx.effective_rejection_reason = (
                    "contra_h1_spread_elevado" if spread_ratio_ct > 1.5 else "contra_h1_sin_confirmacion_estructural_extra"
                )
                with self.snapshot_lock:
                    if isinstance(self.latest_ai_decision, dict):
                        self.latest_ai_decision.update({
                            "approved": False,
                            "signal_state": "FILTERED",
                            "rejection_reason": ctx.effective_rejection_reason,
                        })
                if ctx.slot_reserved:
                    self.runtime.release_entry(exposure_keys=ctx.exposure_keys)
                    ctx.slot_reserved = False

    def _execute_approved_entry(self, ctx: SignalEvaluation) -> None:
        if not ctx.approved:
            return
        try:
            with self.runtime.lock:
                final_daily_rejection = daily_entry_rejection(
                    ctx.strategy, self.storage.get_paper_daily_stats(self.account.name, mode=self.app_config.trading_mode),
                )
                if final_daily_rejection:
                    self.executor.last_execution_error = final_daily_rejection
                    ctx.position = None
                elif self.controller.is_paused():
                    self.executor.last_execution_error = "operación pausada antes de enviar la orden"
                    ctx.position = None
                else:
                    ctx.position = self.executor.execute_entry(
                        ctx.direction,
                        ctx.decision,
                        ctx.entry_price,
                        ctx.leverage,
                        ctx.row,
                        ctx.market_context,
                        self.state,
                        self.controller.get_capital_fraction(),
                        entry_setup=ctx.entry_setup,
                        reviewed_plan=ctx.reviewed_entry_plan,
                        entry_metadata={
                            "primary_setup": ctx.entry_setup,
                            "candidate_setups": ctx.candidate_setups,
                            "confirmation_groups": ctx.confluence_groups,
                            "confirmations": ctx.confluence_confirmations,
                            "ml_probability": ctx.ml_probability,
                            "ml_threshold": ctx.ml_threshold,
                            "ml_approved": ctx.ml_approved,
                            "ml_veto_overridden": ctx.ml_veto_overridden,
                            "confirmation_event_key": ctx.confirmation_event_key,
                            "feature_vector": ctx.feat_list,
                            "session": ctx.rag_session,
                            "regime": ctx.rag_regime,
                        },
                    )
            if ctx.position is not None and uses_mt5_orders(self.app_config.trading_mode):
                # Keep the entry reservation during settlement, not the account lock.
                time.sleep(0.5)
            if ctx.position is None:
                ctx.rejection = self.executor.last_execution_error or "plan rechazado antes de confirmar el envío"
                ctx.status = (
                    "EXECUTION_UNCONFIRMED"
                    if self.executor.execution_retry_after == float("inf") else "EXECUTION_REJECTED"
                )
                if ctx.status == "EXECUTION_UNCONFIRMED":
                    self.controller.pause()
                ctx.audit_reason = f"{ctx.status} {ctx.direction} {ctx.entry_setup}: {ctx.rejection}"
                ctx.approved = False
                with self.snapshot_lock:
                    self.latest_ai_decision.update({
                        "approved": False,
                        "signal_state": ctx.status,
                        "rejection_reason": ctx.rejection,
                    })
                self.logger.warning("%s %s", self.symbol, ctx.audit_reason)
            else:
                ctx.audit_reason = f"EXECUTED {ctx.direction} {ctx.entry_setup}: ticket {ctx.position.entry_order_id}"
                with self.snapshot_lock:
                    self.latest_ai_decision["signal_state"] = "EXECUTED"
                inst_id = getattr(ctx.decision, "institutional_setup_id", None)
                if inst_id:
                    self.setup_tracker.mark_in_trade(inst_id)
                if ctx.signal_key:
                    self.executed_signal_keys.add(ctx.signal_key)
                if ctx.confirmation_event_key:
                    self.consumed_confirmation_keys.add(ctx.confirmation_event_key)
        finally:
            self.runtime.release_entry(exposure_keys=ctx.exposure_keys)

    def _audit_signal_evaluation(self, ctx: SignalEvaluation) -> None:
        audit_key = "|".join(
            (ctx.candle_key, ctx.direction, ctx.entry_setup, str(ctx.approved), ctx.audit_reason)
        )
        intel_ctx = self._evaluate_intelligence_context(
            entry_price=float(ctx.entry_price or 0.0),
            market_context=ctx.market_context,
            approved=ctx.approved,
        )
        if not isinstance(intel_ctx, dict):
            intel_ctx = {}
        self._log_strategic_evaluation(
            candle_key=str(ctx.candle_key),
            session=str(ctx.rag_session or "NOT_EVALUATED"),
            timeframe_analysis=ctx.timeframe_analysis,
            regime=str(ctx.market_context.get("market_regime", "NOT_EVALUATED")),
            strategy_name=str(ctx.entry_setup or "NOT_EVALUATED"),
            direction=ctx.direction,
            approved=ctx.approved,
            score=float(ctx.decision.score),
            threshold=float(ctx.target_score),
            market_context=ctx.market_context,
            entry_price=float(ctx.entry_price or 0.0),
            sl_price=float(getattr(ctx.decision, "stop_loss_price", 0.0) or 0.0),
            tp_price=float(getattr(ctx.decision, "take_profit_price", 0.0) or 0.0),
            sizing_preview=ctx.sizing_preview,
            rejection_reason=str(ctx.rejection or ctx.effective_rejection_reason or "NONE"),
            execution_enabled=bool(self.app_config.strategy.execution_enabled_for_symbol(self.symbol)),
            order_status=(
                f"ORDER_SENT(ticket={getattr(ctx.position, 'entry_order_id', getattr(ctx.position, 'ticket', 'OK'))})"
                if ctx.approved and ctx.position is not None
                else (
                    str(ctx.status)
                    if ctx.status
                    else ("FILTERED" if not ctx.approved else "NO_ORDER")
                )
            ),
            crypto_intel=intel_ctx.get("crypto_intel", "N/A"),
            weekend_intel=intel_ctx.get("weekend_intel", "N/A"),
            news_intel=intel_ctx.get("news_intel", "N/A"),
        )
        if audit_key != self.last_audit_key:
            self.storage.save_audit_event(
                account_name=self.account.name,
                symbol=self.symbol,
                approved=ctx.approved,
                decision_score=ctx.decision.score,
                confidence=ctx.decision.confidence,
                leverage=ctx.leverage,
                spread_pct=ctx.spread_pct,
                slippage_pct=ctx.slippage_pct,
                close_price=float(ctx.row["close"]),
                volume_ratio=float(ctx.row["volume_ratio"]),
                atr_pct=float(ctx.row["atr_pct"]),
                rsi=float(ctx.row["rsi_14"]),
                macd=float(ctx.row["macd"]),
                historical_return=ctx.historical_context.get("avg_hourly_return", 0.0),
                historical_positive_ratio=ctx.historical_context.get("positive_hour_ratio", 0.5),
                reason=ctx.audit_reason,
            )
            self.last_audit_key = audit_key
