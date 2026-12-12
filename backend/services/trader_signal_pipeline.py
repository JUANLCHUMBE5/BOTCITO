from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import time
from typing import Any

import pandas as pd

from backend.intelligence.ai_filter import SignalDecision
from backend.intelligence.automatic_llm import review_context
from backend.intelligence.ml_filter import build_feature_frame
from backend.markets.base.market_types import MarketCategory
from backend.risk.risk import is_cooldown_active
from backend.services.entry_policy import (
    daily_entry_rejection,
    entry_score_allowed,
    market_entry_rejection,
    profit_lock_floor,
)
from backend.services.market_entries import (
    evaluate_market_entry,
    meets_entry_geometry,
    minimum_entry_stop,
)
from backend.services.trader_helpers import (
    build_confirmation_event_key,
    parse_pos_time,
    rag_consensus as _rag_consensus,
)
from backend.signals.confluence import fuse_experiment_signals
from backend.signals.experiment import choose_experiment_signal, detect_experiment_signals


@dataclass
class SignalEvaluation:
    """Estado mutable del pipeline de evaluación de una entrada."""

    frame: pd.DataFrame
    row: pd.Series
    market_context: dict[str, Any]

    candle_key: str = ""
    historical_context: dict[str, Any] = field(default_factory=dict)
    bypass_cooldown: bool = False

    direction: str = "LONG"
    decision: SignalDecision | None = None
    approved: bool = False
    rejection: str = ""
    entry_setup: str = ""
    signal_key: str = ""
    confluence_groups: list[str] = field(default_factory=list)
    confluence_confirmations: list[str] = field(default_factory=list)
    candidate_setups: list[str] = field(default_factory=list)
    experiment_active: bool = False
    experiment_direction: str = ""
    experiment_decision: SignalDecision | None = None
    confluence_approved: bool = True
    confirmation_event_key: str = ""
    long_decision: SignalDecision | None = None
    short_decision: SignalDecision | None = None

    ml_available: bool = False
    ml_approved: bool = True
    ml_probability: float | None = None
    ml_threshold: float | None = None
    ml_veto_overridden: bool = False
    feat_list: list[float] = field(default_factory=list)
    rag_samples: int = 0
    rag_confidence_delta: float = 0.0
    rag_reason: str = ""
    rag_score_before: float | None = None
    rag_session: str = ""
    rag_regime: str = ""

    market_ok: bool = False
    market_reason: str = ""
    bid: float = 0.0
    ask: float = 0.0
    spread_pct: float = 0.0
    slippage_pct: float = 0.0
    entry_price: float = 0.0
    leverage: Any = None

    daily_stats: dict[str, Any] = field(default_factory=dict)
    daily_peak_profit: float = 0.0
    daily_profit_floor: float = 0.0
    news_snapshot: Any = None
    strategy: Any = None
    target_score: float = 0.0
    eligibility_score: float = 0.0

    slot_reserved: bool = False
    sizing_preview: dict[str, float] = field(default_factory=dict)
    reviewed_entry_plan: Any = None
    exposure_keys: list[Any] = field(default_factory=list)

    position: Any = None
    status: str = ""
    effective_rejection_reason: str = ""
    timeframe_analysis: list[dict] = field(default_factory=list)
    audit_reason: str = ""


class SignalPipelineMixin:
    """Producción y filtrado de candidatos de entrada (señal → gates)."""

    def _begin_signal_evaluation(
        self,
        frame: pd.DataFrame,
        row: pd.Series,
        market_context: dict[str, Any],
    ) -> SignalEvaluation | None:
        ctx = SignalEvaluation(frame=frame, row=row, market_context=market_context)
        ctx.experiment_active = bool(
            self.app_config.experiment.enabled
            and self.app_config.experiment.bypass_entry_filters
        )
        ctx.bypass_cooldown = bool(
            self.app_config.experiment.enabled
            and self.app_config.experiment.bypass_cooldowns
        )
        cooldown_active = (
            is_cooldown_active(self.state.post_profit_cooldown_until)
            or is_cooldown_active(self.state.post_loss_cooldown_until)
        )
        if self.controller.is_paused() or (cooldown_active and not ctx.bypass_cooldown):
            return None

        ctx.candle_key = str(row.get("timestamp", ""))
        if ctx.candle_key != self.signal_candle_key:
            self.signal_candle_key = ctx.candle_key
            self.executed_signal_keys.clear()

        utc_hour = datetime.now(timezone.utc).hour
        ctx.historical_context = (
            self.storage.get_hourly_history_context(utc_hour)
            if "XRP" in self.symbol.upper()
            else {"avg_hourly_return": 0.0, "positive_hour_ratio": 0.5}
        )
        return ctx

    def _detect_entry_signal(self, ctx: SignalEvaluation) -> bool:
        frame = ctx.frame
        row = ctx.row
        market_context = ctx.market_context
        candle_key = ctx.candle_key
        experiment_active = ctx.experiment_active

        if experiment_active:
            candidates = detect_experiment_signals(
                frame,
                row,
                market_context,
                self.app_config.experiment.enabled_setups,
            )
            candidates = [
                candidate
                for candidate in candidates
                if f"{candle_key}:{candidate.setup}:{candidate.direction}"
                not in self.executed_signal_keys
            ]
            if self.app_config.experiment.confluence_enabled:
                selected = fuse_experiment_signals(
                    candidates,
                    row,
                    market_context,
                    rotation_index=self.experiment_rotation_index,
                    minimum_confirmation_groups=self.app_config.experiment.minimum_confirmation_groups,
                    minimum_body_atr_ratio=self.app_config.experiment.minimum_body_atr_ratio,
                    breakout_penetration_atr_ratio=self.app_config.experiment.breakout_penetration_atr_ratio,
                    minimum_volume_ratio=self.app_config.experiment.minimum_volume_ratio,
                    exceptional_body_atr_ratio=self.app_config.strategy.value_for_symbol(
                        self.symbol, "exceptional_m1_body_atr_ratio", 1.20
                    ),
                    exceptional_volume_ratio=self.app_config.strategy.value_for_symbol(
                        self.symbol, "exceptional_m1_volume_ratio", 1.10
                    ),
                    exceptional_requires_both_higher_timeframes=self.app_config.strategy.bool_for_symbol(
                        self.symbol, "exceptional_m1_requires_both_higher_timeframes", False
                    ),
                    require_htf_ltf_confirmation=(
                        self.app_config.experiment.require_htf_ltf_confirmation
                    ),
                )
            else:
                selected = choose_experiment_signal(candidates, self.experiment_rotation_index)
            if selected is None:
                return False
            self.experiment_rotation_index += 1
            ctx.entry_setup = selected.setup
            ctx.confluence_groups = list(getattr(selected, "confirmation_groups", ()))
            ctx.confluence_confirmations = list(getattr(selected, "confirmations", ()))
            ctx.candidate_setups = list(getattr(selected, "candidate_setups", (selected.setup,)))
            confluence_approved = bool(getattr(selected, "approved", True))
            ctx.confluence_approved = confluence_approved
            ml_result = self.entry_quality_model.evaluate(
                row,
                market_context,
                self.symbol,
                selected.direction,
                selected.setup,
                history=frame,
            )
            ctx.ml_available = ml_result.available
            ctx.ml_approved = ml_result.approved
            ctx.ml_probability = ml_result.probability
            ctx.ml_threshold = ml_result.threshold
            combined_reason = selected.reason
            if ml_result.available:
                combined_reason = f"{combined_reason}; {ml_result.reason}"
            decision = SignalDecision(
                approved=confluence_approved,
                score=selected.score,
                confidence=(
                    "experimental_confluence_ml"
                    if ml_result.available
                    else "experimental_confluence"
                    if self.app_config.experiment.confluence_enabled
                    else "experimental"
                ),
                reason=f"experiment:{selected.setup}; {combined_reason}",
            )
            ctx.experiment_direction = selected.direction.upper()
            if self.app_config.experiment.require_htf_ltf_confirmation:
                ctx.confirmation_event_key = build_confirmation_event_key(
                    self.symbol,
                    ctx.experiment_direction,
                    market_context,
                )
            ctx.experiment_decision = decision
            rejected = SignalDecision(False, 0.0, "experimental", "dirección no seleccionada")
            should_long = confluence_approved and ctx.experiment_direction == "LONG"
            should_short = confluence_approved and ctx.experiment_direction == "SHORT"
            ctx.signal_key = f"{candle_key}:{selected.setup}:{selected.direction}"
            long_decision = decision if ctx.experiment_direction == "LONG" else rejected
            short_decision = decision if ctx.experiment_direction == "SHORT" else rejected
        else:
            strategy_mode = self.controller.get_strategy_mode()
            use_grid = (
                strategy_mode == "adaptive_grid"
                or (
                    strategy_mode == "hybrid_auto"
                    and market_context.get("market_regime") in {"rango", "rango_constructivo", "mixto", "lateral"}
                )
            )
            if use_grid:
                session = self.market_strategy.get_session_info(self.market_strategy.candle_time(row))
                if not session.is_tradable:
                    should_long, long_decision = False, SignalDecision(False, 0.0, "session_veto", session.reason)
                    should_short, short_decision = False, SignalDecision(False, 0.0, "session_veto", session.reason)
                else:
                    portfolio_positions = self._open_positions()
                    grid_enter, grid_side, grid_sl, grid_tp, grid_reason = self.grid_strategy.evaluate_entry(
                        self.symbol,
                        float(row["close"]),
                        row,
                        portfolio_positions,
                    )
                    if grid_enter:
                        should_long = grid_side == "LONG"
                        should_short = grid_side == "SHORT"
                        grid_dec = SignalDecision(
                            approved=True,
                            score=82.0,
                            confidence="adaptive_grid",
                            reason=f"grid:{grid_reason}",
                        )
                        ctx.entry_setup = grid_reason
                        long_decision = grid_dec if should_long else SignalDecision(False, 0.0, "grid", "no long")
                        short_decision = grid_dec if should_short else SignalDecision(False, 0.0, "grid", "no short")
                    else:
                        should_long, long_decision = False, SignalDecision(False, 0.0, "grid", "no grid trigger")
                        should_short, short_decision = False, SignalDecision(False, 0.0, "grid", "no grid trigger")
            else:
                routed_mode = strategy_mode
                try:
                    regime_str = str(market_context.get("market_regime", "normal") or "normal")
                    regime_up = regime_str.upper()
                    t4h = bool(market_context.get("trend_4h_aligned") or market_context.get("trend_4h") == "BULLISH")
                    t1h = bool(market_context.get("trend_1h_aligned") or market_context.get("trend_1h") == "BULLISH")
                    t5m = bool(market_context.get("trend_5m_aligned") or market_context.get("trend_5m") == "BULLISH")
                    b4h = bool(market_context.get("trend_4h_bearish") or market_context.get("trend_4h") == "BEARISH")
                    b1h = bool(market_context.get("trend_1h_bearish") or market_context.get("trend_1h") == "BEARISH")
                    b5m = bool(market_context.get("trend_5m_bearish") or market_context.get("trend_5m") == "BEARISH")
                    aligned_early_turn = (t4h and t1h and t5m) or (b4h and b1h and b5m)
                    if str(strategy_mode).lower() == "zone_bos_retest" and (
                        any(k in regime_up for k in ("TREND", "TENDENCIA", "BAJISTA"))
                        or (
                            regime_up == "RANGING_CHOP"
                            and (
                                aligned_early_turn
                                or getattr(self.market_strategy, "category", None) == MarketCategory.GOLD
                            )
                        )
                    ):
                        routed_mode = "modular"
                    market_context["routed_strategy_mode"] = routed_mode
                except Exception:
                    routed_mode = strategy_mode
                action, entry_setup, market_decision = evaluate_market_entry(
                    self.market_strategy, self.setup_tracker, frame, row, market_context,
                    self.timeframe_dataframes, self.state, self.logger,
                    strategy_mode=routed_mode,
                )
                ctx.entry_setup = entry_setup
                should_long = action == "LONG"
                should_short = action == "SHORT"
                hold = SignalDecision(False, 0.0, market_decision.confidence, market_decision.reason)
                long_decision = market_decision if should_long else hold
                short_decision = market_decision if should_short else hold

                if strategy_mode == "conservative":
                    if long_decision.score < 80.0:
                        should_long = False
                    if short_decision.score < 80.0:
                        should_short = False

        ctx.market_ok, ctx.market_reason = self.client.validate_symbol_market(self.symbol)
        ticker = self.client.fetch_ticker(self.symbol) if ctx.market_ok else {}
        ctx.bid = float(ticker.get("bid") or row["close"])
        ctx.ask = float(ticker.get("ask") or row["close"])
        ctx.spread_pct = max(0.0, (ctx.ask - ctx.bid) / ctx.ask) if ctx.ask else 0.0

        if experiment_active:
            ctx.direction = ctx.experiment_direction
            ctx.approved = bool(confluence_approved)
            assert ctx.experiment_decision is not None
            decision = ctx.experiment_decision
        else:
            if should_short and not should_long:
                ctx.direction = "SHORT"
                ctx.approved = True
                decision = short_decision
            elif should_long and not should_short:
                ctx.direction = "LONG"
                ctx.approved = True
                decision = long_decision
            elif should_long and should_short:
                if short_decision.score >= long_decision.score:
                    ctx.direction = "SHORT"
                    ctx.approved = True
                    decision = short_decision
                else:
                    ctx.direction = "LONG"
                    ctx.approved = True
                    decision = long_decision
            else:
                ctx.direction = "LONG" if long_decision.score >= short_decision.score else "SHORT"
                ctx.approved = False
                decision = long_decision if ctx.direction == "LONG" else short_decision

        # Sincronización estricta: asegurar que el setup corresponda a la dirección elegida
        if ctx.direction == "SHORT" and ctx.entry_setup.endswith("_long"):
            ctx.entry_setup = ctx.entry_setup[:-5] + "_short"
        elif ctx.direction == "LONG" and ctx.entry_setup.endswith("_short"):
            ctx.entry_setup = ctx.entry_setup[:-6] + "_long"

        if not experiment_active:
            ctx.signal_key = f"{candle_key}:normal:{ctx.direction}"
        ctx.decision = decision
        ctx.long_decision = long_decision
        ctx.short_decision = short_decision
        return True

    def _score_entry_signal(self, ctx: SignalEvaluation) -> None:
        frame = ctx.frame
        row = ctx.row
        market_context = ctx.market_context
        direction = ctx.direction
        entry_setup = ctx.entry_setup
        decision = ctx.decision
        approved = ctx.approved

        ctx.rejection = ""
        ctx.rag_regime = str(market_context.get("market_regime") or "")
        if approved:
            # 1. Machine Learning Inference
            ml_res = self.entry_quality_model.evaluate(
                row,
                market_context,
                self.symbol,
                direction,
                entry_setup,
                history=frame,
            )
            ctx.ml_available = ml_res.available
            ctx.ml_approved = ml_res.approved
            ctx.ml_probability = ml_res.probability
            ctx.ml_threshold = ml_res.threshold
            if ml_res.available and not ml_res.approved:
                ctx.ml_veto_overridden = True
                self.logger.info(
                    "ML informativo (%s): %s (sin veto operativo)",
                    self.symbol,
                    ml_res.reason,
                )

        if approved:
            # The persisted RAG vectors use the 69-column schema.
            row_frame = pd.DataFrame([row.to_dict()])
            context_frame = pd.DataFrame([market_context], index=row_frame.index)
            features = build_feature_frame(row_frame, context_frame, self.symbol, direction, entry_setup)
            ctx.feat_list = features.iloc[0, :69].tolist()
            ctx.rag_session = self.market_strategy.get_session_info(
                self.market_strategy.candle_time(row)
            ).current_session
            # 3. Memoria Adaptativa RAG
            rag_insight = self.rag_memory.query_similarity(
                self.symbol,
                direction,
                ctx.feat_list,
                setup=entry_setup,
                session=ctx.rag_session,
                regime=ctx.rag_regime,
            )
            ctx.rag_samples = rag_insight.samples_found
            ctx.rag_confidence_delta = rag_insight.confidence_delta
            ctx.rag_reason = rag_insight.reason
            if (
                rag_insight.available
                and rag_insight.samples_found >= self.rag_memory.min_samples
            ):
                ctx.rag_confidence_delta, protect_score = _rag_consensus(
                    rag_insight, ctx.ml_available, ctx.ml_probability, ctx.ml_threshold
                )
                if protect_score:
                    ctx.rag_score_before = decision.score
                decision.score = max(0.0, min(100.0, decision.score + ctx.rag_confidence_delta))
                if (
                    not protect_score
                    and decision.score < self.app_config.strategy.min_entry_score
                    and not ctx.experiment_active
                ):
                    ctx.approved = False
                    ctx.rejection = f"Score insuficiente tras RAG ({decision.score:.1f} < {self.app_config.strategy.min_entry_score}): {rag_insight.reason}"
                    self.logger.warning("🚫 Entrada %s vetada por RAG: %s", self.symbol, ctx.rejection)
                elif rag_insight.confidence_delta >= 6.0:
                    self.logger.info("⭐ Entrada %s fortalecida por RAG: %s (+%.1f pts)", self.symbol, rag_insight.reason, rag_insight.confidence_delta)

            # 4. Disyuntor Dinámico de Setups (SetupCircuitBreaker)
            if ctx.approved:
                scb_blocked, scb_reason = self.setup_circuit_breaker.is_blocked(
                    self.symbol, entry_setup, direction
                )
                if scb_blocked:
                    if self.app_config.experiment.enabled and self.app_config.experiment.bypass_cooldowns:
                        self.logger.info("⚡ SetupCircuitBreaker ignorado por bypass_cooldowns para %s | %s", self.symbol, entry_setup)
                    else:
                        ctx.approved = False
                        ctx.rejection = f"disyuntor activo por racha de pérdidas: {scb_reason}"
                        self.logger.warning(
                            "🛡️ SetupCircuitBreaker vetando %s | %s | %s: %s",
                            self.symbol,
                            entry_setup,
                            direction,
                            scb_reason,
                        )

        ctx.entry_price = ctx.ask if direction == "LONG" and ctx.ask > 0 else ctx.bid if ctx.bid > 0 else float(row["close"])
        ctx.slippage_pct = abs(ctx.entry_price - float(row["close"])) / max(float(row["close"]), 1e-9)
        ctx.leverage = (
            self.client.get_account_leverage()
            if self.app_config.exchange == "exness"
            else self.strategy.select_leverage(decision.score)
        )
        ctx.rejection = ctx.rejection or ""
        ctx.slot_reserved = False
        ctx.sizing_preview = {}
        daily_stats = self.storage.get_paper_daily_stats(self.account.name, mode=self.app_config.trading_mode)
        ctx.daily_stats = daily_stats
        ctx.daily_peak_profit = float(daily_stats.get("peak_realized_pnl", 0.0))
        ctx.daily_profit_floor = profit_lock_floor(self.app_config.strategy, daily_stats)
        ctx.news_snapshot = (
            self.news_service.get_snapshot()
            if self.app_config.news.enabled and (
                self.app_config.news.provider == "us_official_rss"
                or ("XRP" in self.symbol.upper() and self.app_config.news.block_on_negative_news)
            )
            else None
        )
        strategy = self.app_config.strategy
        ctx.strategy = strategy
        ctx.target_score = float(strategy.value_for_symbol(self.symbol, "min_entry_score", strategy.min_entry_score))
        if str(market_context.get("session_state", "") or "") == "open_slow":
            ctx.target_score += float(
                strategy.value_for_symbol(self.symbol, "session_slow_score_bonus", 10.0) or 0.0
            )
        sess_adj = self.session_stats.adjustment(str(market_context.get("session_name", "") or ""))
        hour_key = datetime.now(timezone.utc).strftime("UTC_%H")
        hour_adj = self.session_stats.adjustment(hour_key, min_samples=6)
        sess_bonus = float(sess_adj.get("score_bonus", 0.0) or 0.0)
        hour_bonus = float(hour_adj.get("score_bonus", 0.0) or 0.0)
        ctx.target_score += max(-8.0, min(24.0, sess_bonus + hour_bonus))
        combined_rf = float(sess_adj.get("risk_factor", 1.0) or 1.0) * float(
            hour_adj.get("risk_factor", 1.0) or 1.0
        )
        market_context["session_stats_risk_factor"] = max(0.4, combined_rf)
        ctx.eligibility_score = decision.score if ctx.rag_score_before is None else ctx.rag_score_before

    def _apply_entry_gates(self, ctx: SignalEvaluation) -> None:
        strategy = ctx.strategy
        direction = ctx.direction
        entry_setup = ctx.entry_setup
        market_context = ctx.market_context
        decision = ctx.decision
        daily_stats = ctx.daily_stats
        news_snapshot = ctx.news_snapshot
        approved = ctx.approved
        rejection = ctx.rejection

        blocked_until = self.state.symbol_block_until.get(self.symbol)
        dir_blocked_until = self.directional_cooldown_until.get(direction)
        execution_retry_remaining = max(
            0.0, float(getattr(self.executor, "execution_retry_after", 0.0)) - time.monotonic()
        )
        execution_retry_reason = str(getattr(self.executor, "execution_retry_reason", ""))
        target_score = ctx.target_score
        eligibility_score = ctx.eligibility_score
        # Amplitud de mercado: penalizar entradas contra la dirección global H1
        # cuando la mayoría de símbolos coinciden (RISK_ON / RISK_OFF).
        breadth = market_context.get("market_breadth") or {}
        if strategy.value_for_symbol(self.symbol, "market_breadth_enabled", 0.0):
            bscore = float(breadth.get("score") or 0.0)
            bregime = str(breadth.get("regime") or "")
            counter_trend = (
                bregime == "RISK_OFF" and direction == "LONG"
            ) or (
                bregime == "RISK_ON" and direction == "SHORT"
            )
            aligned_trend = (
                bregime == "RISK_ON" and direction == "LONG"
            ) or (
                bregime == "RISK_OFF" and direction == "SHORT"
            )
            if counter_trend:
                target_score += float(
                    strategy.value_for_symbol(self.symbol, "breadth_counter_score_bonus", 15.0) or 0.0
                )
            elif aligned_trend:
                target_score += float(
                    strategy.value_for_symbol(self.symbol, "breadth_aligned_score_bonus", -5.0) or 0.0
                )
        if self.controller.get_profile() == "conservador":
            target_score = max(80.0, target_score)
            ctx.target_score = target_score
        if approved and execution_retry_remaining > 0:
            rejection = execution_retry_reason or (
                f"Reintento de orden suspendido ({execution_retry_remaining:.0f}s restantes)"
            )
        elif (
            approved
            and dir_blocked_until
            and datetime.now(timezone.utc) < dir_blocked_until
            and not ctx.bypass_cooldown
        ):
            remaining_s = (dir_blocked_until - datetime.now(timezone.utc)).total_seconds()
            rejection = f"cooldown direccional activo para {direction} tras pérdida ({remaining_s:.0f}s restantes para estabilización de mercado)"
        elif (
            approved
            and ctx.confirmation_event_key
            and ctx.confirmation_event_key in self.consumed_confirmation_keys
        ):
            rejection = "evento HTF ya consumido; esperando una confirmacion macro nueva"
        elif (
            approved
            and blocked_until
            and datetime.now(timezone.utc) < blocked_until
            and not ctx.bypass_cooldown
        ):
            rejection = f"cooldown activo tras cierre hasta {blocked_until.strftime('%H:%M:%S')}"
        elif approved and ctx.signal_key in self.executed_signal_keys:
            rejection = "señal ya ejecutada en esta vela"
        elif approved and self._symbol_daily_loss_breached(strategy):
            if getattr(self, "_symbol_daily_loss_unverified", False):
                rejection = (
                    "no se pudo verificar el PnL diario del símbolo "
                    "(almacenamiento); entrada bloqueada por precaución"
                )
            else:
                rejection = (
                    f"límite de pérdida diaria del símbolo alcanzado "
                    f"({self._symbol_daily_pnl:.2f} USD); sin nuevas entradas hoy"
                )
        elif approved and self._weekend_close_imminent():
            rejection = "cierre de fin de semana próximo: sin nuevas entradas (riesgo de gap)"
        elif approved and not self.app_config.strategy.execution_enabled_for_symbol(self.symbol):
            rejection = "instrumento configurado sólo para análisis"
        elif approved and not entry_score_allowed(eligibility_score, target_score, ctx.experiment_active):
            rejection = f"score insuficiente ({eligibility_score:.0f}/{target_score:.0f})"
        elif approved and not ctx.experiment_active and market_context.get(
            f"zone_{direction.lower()}_low_probability_block", False,
        ):
            rejection = "zona activa con probabilidad inferior al umbral configurado"
        elif approved and entry_setup.startswith(("inst_", "smc_fvg_fib_")) and not meets_entry_geometry(
            direction, ctx.entry_price, decision.stop_loss_price, decision.take_profit_price,
            minimum_entry_stop(self.market_strategy, ctx.entry_price, max(0.0, ctx.ask - ctx.bid)),
        ):
            rejection = "la cotización ejecutable ya no cumple el stop mínimo o el objetivo 2:1"
        elif approved:
            rejection = daily_entry_rejection(strategy, daily_stats) or market_entry_rejection(
                strategy, market_ok=ctx.market_ok, market_reason=ctx.market_reason,
                spread=ctx.spread_pct, slippage=ctx.slippage_pct, experiment_active=ctx.experiment_active,
                macro_status=lambda: self.macro_calendar.is_news_blocked(self.symbol),
                news_reason=news_snapshot.reason if (
                    direction == "LONG" and news_snapshot is not None and news_snapshot.should_block_buy
                ) else "",
            )
        if (
            approved
            and not rejection
            and ctx.experiment_active
            and self.app_config.experiment.bypass_monetary_risk
        ):
            capacity_ok, capacity_reason, sizing_preview = self.executor.preview_fixed_lot_capacity(
                direction,
                ctx.entry_price,
                self.state,
            )
            ctx.sizing_preview = sizing_preview
            if not capacity_ok:
                rejection = capacity_reason
        if approved and not rejection:
            loss_guard = self.loss_pattern_guard.evaluate(self.symbol, entry_setup, direction, self.app_config.trading_mode)
            if loss_guard.blocked:
                rejection = loss_guard.reason

        if approved and not rejection:
            symbol_open_positions = self._open_positions(self.symbol)

            # Regla de Capital Micro: Si el balance de la cuenta es menor a $60 USD, solo 1 posición por símbolo
            account_balance = float(getattr(self.runtime.state, "paper_balance_usdt", 100.0))
            if hasattr(self.client, "get_account_info"):
                try:
                    acc_info = self.client.get_account_info()
                    if acc_info and "balance" in acc_info:
                        account_balance = float(acc_info["balance"])
                except Exception:
                    pass

            max_symbol_positions = 1 if account_balance < 60.0 else min(self.app_config.strategy.max_simultaneous_positions, 2)

            if len(symbol_open_positions) >= max_symbol_positions:
                rejection = f"límite de posiciones para {self.symbol} alcanzado ({len(symbol_open_positions)}/{max_symbol_positions})"
            elif symbol_open_positions:
                opposite_side = [p for p in symbol_open_positions if p.side != direction]
                if opposite_side:
                    rejection = f"auto-hedging bloqueado: ya existe posición {opposite_side[0].side} abierta en {self.symbol}"
                else:
                    same_side = symbol_open_positions
                    # Permitir piramidar SOLO si las posiciones previas están completamente blindadas en Break-Even
                    is_protected = lambda p: p.breakeven_armed or (
                        p.stop_loss_price >= p.entry_price if p.side == "LONG" else 0 < p.stop_loss_price <= p.entry_price
                    )
                    if not all(is_protected(p) for p in same_side):
                        rejection = f"posiciones previas en {self.symbol} deben tener Stop Loss en Break-Even antes de agregar otra"
                    else:
                        # Espaciado prudente de 180 segundos (3 minutos)
                        now_utc = datetime.now(timezone.utc)
                        for p in same_side:
                            dt = parse_pos_time(p.opened_at)
                            if dt and (now_utc - dt).total_seconds() < 180.0:
                                elapsed = (now_utc - dt).total_seconds()
                                rejection = f"espaciado mínimo entre entradas en {self.symbol} ({elapsed:.0f}s < 180s)"
                                break

        ctx.rejection = rejection

    def _symbol_daily_loss_breached(self, strategy: Any) -> bool:
        """True si el PnL realizado del día del símbolo ya supera el límite."""
        self._symbol_daily_pnl = 0.0
        self._symbol_daily_loss_unverified = False
        limit = float(
            strategy.value_for_symbol(self.symbol, "symbol_daily_loss_limit_usd", 0.0) or 0.0
        )
        if limit <= 0:
            return False
        try:
            self._symbol_daily_pnl = float(
                self.storage.get_symbol_daily_close_pnl(
                    self.account.name, self.symbol, mode=self.app_config.trading_mode,
                )
            )
        except Exception as exc:
            self.logger.warning("No se pudo consultar PnL diario de %s: %s", self.symbol, exc)
            self._symbol_daily_loss_unverified = True
            return True  # fail-closed: sin verificar el límite, no se entra
        return self._symbol_daily_pnl <= -limit

    def _weekend_close_imminent(self) -> bool:
        """True en las últimas horas antes del cierre del viernes (gap risk)."""
        from backend.v3.weekend_intelligence import WeekendIntelligenceMode
        if WeekendIntelligenceMode.is_24_7_crypto(self.symbol):
            return False
        now = datetime.now(timezone.utc)
        wd = now.weekday()  # Mon=0 .. Fri=4, Sat=5, Sun=6
        if wd == 4 and now.hour >= 20:
            return True
        if wd == 5:
            return True
        if wd == 6 and now.hour < 22:
            return True
        return False

    def _prepare_entry_plan(self, ctx: SignalEvaluation) -> None:
        ctx.reviewed_entry_plan = None
        if ctx.approved and not ctx.rejection:
            ctx.sizing_preview = self.executor.execute_entry(
                ctx.direction, ctx.decision, ctx.entry_price, ctx.leverage, ctx.row, ctx.market_context,
                self.state, self.controller.get_capital_fraction(), preview_only=True,
                entry_setup=ctx.entry_setup,
            )
            if ctx.sizing_preview is None:
                ctx.sizing_preview = {}
                ctx.rejection = f"Plan no viable: {self.executor.last_execution_error}"
        if ctx.approved and not ctx.rejection and self.automatic_llm.enabled:
            llm_context = review_context(
                self.symbol, ctx.row, ctx.market_context, ctx.direction, ctx.entry_setup, entry_plan=ctx.sizing_preview,
                spread_fraction=float(ctx.spread_pct), slippage_fraction=float(ctx.slippage_pct),
            )
            llm_context["signal_reason"] = str(ctx.decision.reason)[:300]
            llm_review = self.automatic_llm.evaluate(
                "entry", f"{ctx.candle_key}|{ctx.direction}|{ctx.entry_setup}", llm_context, float(ctx.entry_price)
            )
            if llm_review.get("action") != "ALLOW":
                ctx.rejection = f"LLM automático: {llm_review['reason']}"
            else:
                ctx.reviewed_entry_plan = llm_review["entry_plan"]
