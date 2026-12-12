from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
import math
import time
from typing import Any, Callable
import pandas as pd

from backend.config.config import AccountConfig, AppConfig
from backend.config.config import uses_mt5_orders
from backend.execution.exchange_client import ExchangeClient, UnconfirmedOrderError
from backend.config.formatters import display_currency_value
from backend.services.notifier import TelegramNotifier
from backend.storage.models import Position
from backend.risk.risk import AccountState, calculate_potential_loss
from backend.risk.adaptive_risk_reward import AdaptiveRiskRewardEngine, RiskRewardRequest
from backend.risk.adaptive_position_scaling import AdaptivePositionScalingEngine, PositionScalingRequest
from backend.v3.prospective_trace import ProspectiveTraceStore, TraceMode
from backend.storage.storage import Storage
from backend.risk.strategy import MomentumStrategy
from backend.intelligence.automatic_llm import entry_plans_match
from backend.markets.base.market_types import MarketCategory
from backend.markets.forex.risk_profile import ForexRiskProfile
from backend.markets.registry import detect_market_category
from backend.execution.execution_risk_budget import calculate_entry_risk_budget

class EntryExecutionMixin:
    def _calculate_mt5_order_profit(
        self,
        direction: str,
        quantity: float,
        entry_price: float,
        sl_price: float,
    ) -> tuple[float | None, Exception | None]:
        """Calcula el PnL potencial de una orden delegando a ExchangeClient si está disponible."""
        calc_fn = getattr(self.client, "calculate_order_profit", None)
        if callable(calc_fn) and not hasattr(calc_fn, "assert_called"):
            try:
                return calc_fn(self.symbol, direction, quantity, entry_price, sl_price), None
            except Exception as exc:
                return None, exc
        try:
            import MetaTrader5 as mt5

            order_type = mt5.ORDER_TYPE_BUY if direction == "LONG" else mt5.ORDER_TYPE_SELL
            return mt5.order_calc_profit(order_type, self.symbol, quantity, entry_price, sl_price), None
        except Exception as exc:
            return None, exc

    def _get_prospective_trace_store(self) -> ProspectiveTraceStore:
        """Devuelve el ProspectiveTraceStore inyectado o reutiliza uno interno lazy-loaded."""
        injected = getattr(self, "prospective_trace_store", None)
        if injected is not None:
            return injected
        internal = getattr(self, "_prospective_trace_store", None)
        if internal is None:
            db_path = getattr(self, "prospective_trace_db_path", None) or "data/prospective_trace.db"
            internal = ProspectiveTraceStore(db_path=db_path)
            self._prospective_trace_store = internal
        return internal

    def close_prospective_trace_store(self) -> None:
        """Cierra únicamente el ProspectiveTraceStore interno si fue creado por el mixin."""
        internal = getattr(self, "_prospective_trace_store", None)
        if internal is not None:
            try:
                internal.close()
            finally:
                self._prospective_trace_store = None

    def execute_entry(
        self,
        direction: str,
        decision: Any,
        entry_price: float,
        leverage: float,
        row: pd.Series,
        market_context: dict[str, Any],
        state: AccountState,
        capital_fraction: float,
        entry_setup: str = "",
        entry_metadata: dict[str, Any] | None = None,
        preview_only: bool = False,
        reviewed_plan: dict[str, Any] | None = None,
    ) -> Position | dict[str, Any] | None:
        if not preview_only and time.monotonic() < self.execution_retry_after:
            return None
        self.last_execution_error = "plan de entrada inválido"
        if not preview_only:
            self.execution_retry_reason = ""
        contract_size = self.client.get_contract_size(self.symbol)
        free_balance = max(0.0, state.paper_balance_usdt)
        stop_loss_pct = self.strategy.calculate_stop_loss_pct(
            self.symbol,
            row,
            str(market_context.get("market_regime", "normal")),
        )
        sign = 1 if direction == "LONG" else -1
        floor_sl_price = entry_price * (1 - sign * stop_loss_pct)
        floor_distance = abs(entry_price - floor_sl_price)
        sl_price = floor_sl_price
        candidate_sl = float(getattr(decision, "stop_loss_price", None) or 0.0)
        valid_candidate = candidate_sl > 0 and sign * (entry_price - candidate_sl) > 0
        if valid_candidate:
            sl_price = min(floor_sl_price, candidate_sl) if direction == "LONG" else max(floor_sl_price, candidate_sl)

        take_profit_pct = self.app_config.strategy.value_for_symbol(
            self.symbol,
            "take_profit_pct",
            self.app_config.strategy.take_profit_pct,
        )
        tp_price = (
            entry_price * (1 + take_profit_pct)
            if direction == "LONG" and take_profit_pct > 0
            else (entry_price * (1 - take_profit_pct) if take_profit_pct > 0 else 0.0)
        )
        if getattr(decision, "take_profit_price", None) and float(decision.take_profit_price) > 0:
            tp_price = float(decision.take_profit_price)

        daily_loss_limit = float(self.app_config.strategy.circuit_breaker_daily_loss_usd)
        remaining_daily_risk = (
            max(0.0, daily_loss_limit + float(state.daily_realized_pnl))
            if daily_loss_limit > 0 else float("inf")
        )
        paper_symbol_risk_cap = self.app_config.strategy.value_for_symbol(
            self.symbol,
            "paper_max_trade_risk_usd",
            0.0,
        )
        risk_budget = calculate_entry_risk_budget(
            free_balance=free_balance,
            capital_fraction=capital_fraction,
            account_trade_cap=self.account.trade_amount_usdt,
            daily_loss_limit=daily_loss_limit,
            daily_realized_pnl=float(state.daily_realized_pnl),
            paper_symbol_risk_cap=paper_symbol_risk_cap,
            paper_mode=self.app_config.trading_mode == "paper",
        )

        # Presupuesto anticipado por calidad de setup: los swings de alta
        # convicción llevan SL estructural amplio, así que el lote mínimo ya
        # implica un riesgo elevado que el capital_fraction base rechazaría.
        early_setup_l = str(entry_setup or getattr(decision, "strategy_name", "") or "").lower()
        early_score = float(getattr(decision, "score", 0.0) or 0.0)
        early_adx = float(market_context.get("adx", market_context.get("adx_14", 22.0)) or 22.0)
        early_base_risk = float(
            self.app_config.strategy.value_for_symbol(self.symbol, "max_risk_per_trade_pct", 0.01) or 0.01
        )
        if "swing" in early_setup_l:
            early_dyn_risk = min(early_base_risk * 1.6, 0.30)
        elif early_score >= 90.0:
            early_dyn_risk = min(early_base_risk * 1.4, 0.25)
        elif early_score >= 85.0:
            early_dyn_risk = min(early_base_risk * 1.2, 0.22)
        elif early_score >= 80.0 and early_adx >= 28.0:
            early_dyn_risk = min(early_base_risk * 1.15, 0.20)
        else:
            early_dyn_risk = min(early_base_risk, 0.20)
        if str(market_context.get("session_state", "") or "") == "open_slow":
            early_dyn_risk *= float(
                self.app_config.strategy.value_for_symbol(self.symbol, "session_slow_risk_factor", 1.0) or 1.0
            )
        early_dyn_risk *= float(market_context.get("session_stats_risk_factor", 1.0) or 1.0)
        risk_budget = min(max(risk_budget, free_balance * early_dyn_risk), remaining_daily_risk)

        spec = self.client.get_symbol_spec(self.symbol) or {}
        market_strategy = getattr(self, "market_strategy", None)
        if market_strategy is not None:
            spread_price = max(
                0.0,
                float(row.get("ask", entry_price) or entry_price)
                - float(row.get("bid", entry_price) or entry_price),
            )
            from backend.services.market_entries import minimum_entry_stop
            minimum_stop = minimum_entry_stop(market_strategy, entry_price, spread_price)
        else:
            minimum_stop = (
                ForexRiskProfile.get_min_stop_distance(self.symbol)
                if detect_market_category(self.symbol) == MarketCategory.FOREX else 0.0
            )
        if minimum_stop and abs(entry_price - sl_price) + 1e-9 < minimum_stop:
            self.last_execution_error = "distancia SL inferior al mínimo del mercado"
            return None
        raw_tv = spec.get("tick_value", 0.0)
        raw_ts = spec.get("tick_size", 0.0)
        tick_value = float(raw_tv) if isinstance(raw_tv, (int, float)) and not isinstance(raw_tv, bool) else 0.0
        tick_size = float(raw_ts) if isinstance(raw_ts, (int, float)) and not isinstance(raw_ts, bool) else 0.0
        jpy_usd_rate = 0.0
        if "JPY" in self.symbol.upper() and (tick_value <= 0.0 or tick_size <= 0.0) and hasattr(self.client, "get_last_price"):
            raw_jpy = self.client.get_last_price("USDJPYm")
            if isinstance(raw_jpy, (int, float)) and not isinstance(raw_jpy, bool) and raw_jpy > 0:
                jpy_usd_rate = float(raw_jpy)
        loss_per_lot = calculate_potential_loss(
            entry_price,
            sl_price,
            contract_size,
            1.0,
            self.symbol,
            tick_value=tick_value,
            tick_size=tick_size,
            jpy_usd_rate=jpy_usd_rate,
        )
        if risk_budget <= 0 or loss_per_lot <= 0:
            return None
        configured_lot_cap = self.app_config.strategy.value_for_symbol(
            self.symbol,
            "trade_volume_lots",
            self.app_config.mt5.trade_volume_lots,
        )
        demo_risk_sized_lots = (
            self.app_config.trading_mode == "demo" and self.app_config.mt5.demo_risk_sized_lots
        )
        risk_overridden = bool(
            self.app_config.trading_mode == "paper"
            and self.app_config.experiment.enabled
            and self.app_config.experiment.bypass_monetary_risk
        )
        configured_min_lot = float(
            self.app_config.strategy.value_for_symbol(self.symbol, "min_trade_volume_lots", 0.0)
        )
        minimum = max(float(spec.get("volume_min", 0.0)), configured_min_lot)
        min_position_floor = minimum
        hard_max_lot = float(
            self.app_config.strategy.value_for_symbol(self.symbol, "max_trade_volume_lots", 0.0)
        )
        demo_fixed_lot = (
            self.app_config.trading_mode == "demo"
            and self.app_config.strategy.bool_for_symbol(self.symbol, "demo_fixed_lot_enabled", False)
        )
        fixed_lot_requested = bool(
            (risk_overridden or demo_fixed_lot
             or (self.app_config.trading_mode == "paper" and self.app_config.mt5.paper_fixed_lot_enabled))
            and configured_lot_cap > 0
        )
        if fixed_lot_requested:
            quantity = self.client.normalize_amount(self.symbol, configured_lot_cap)
            # Para cuentas pequeñas (< 20 USD) en Oro (XAUUSDm), limitar a 0.01 lotes para permitir SL técnico sin sobreapalancamiento
            total_account_balance = max(free_balance, getattr(state, "wallet_total_usdt", 0.0))
            if not demo_fixed_lot and "XAU" in self.symbol.upper() and total_account_balance < 20.0 and quantity > 0.01:
                quantity = 0.01
                self.logger.info("Balance bajo (%.2f USD): lote de %s ajustado de %.2f a 0.01 para permitir SL técnico de scalping", total_account_balance, self.symbol, configured_lot_cap)
            lot_changed = abs(quantity - configured_lot_cap) > 1e-9
            if quantity < minimum or (lot_changed and (demo_fixed_lot or total_account_balance >= 20.0)):
                self.logger.warning(
                    "Lote fijo %.4f no admitido para %s (mínimo %.4f, normalizado %.4f); no se sustituye por otro lote",
                    configured_lot_cap, self.symbol, minimum, quantity,
                )
                return None
        else:
            risk_sized_quantity = self.client.normalize_amount(
                self.symbol,
                risk_budget / loss_per_lot,
            )
            quantity = risk_sized_quantity
            if configured_lot_cap > 0 and not demo_risk_sized_lots:
                configured_quantity_cap = self.client.normalize_amount(
                    self.symbol,
                    configured_lot_cap,
                )
                quantity = min(quantity, configured_quantity_cap)

        if hard_max_lot > 0:
            quantity = min(quantity, self.client.normalize_amount(self.symbol, hard_max_lot))

        if quantity < minimum:
            if hard_max_lot > 0 and minimum > hard_max_lot + 1e-9:
                self.last_execution_error = f"lote mínimo del broker {minimum:.4f} supera tope {hard_max_lot:.4f}"
                return None
            minimum_risk = minimum * loss_per_lot
            if not risk_overridden and minimum_risk > risk_budget + 1e-9:
                self.last_execution_error = f"riesgo mínimo {minimum_risk:.4f} USD supera presupuesto {risk_budget:.4f} USD"
                self.logger.warning(
                    "Riesgo mínimo de %s (%.4f USD) supera presupuesto %.4f USD",
                    self.symbol,
                    minimum_risk,
                    risk_budget,
                )
                return None
            if demo_risk_sized_lots or configured_lot_cap >= minimum:
                quantity = minimum
            else:
                self.last_execution_error = (
                    f"lote calculado {quantity:.4f} inferior al mínimo {minimum:.4f} "
                    f"(lote configurado: {configured_lot_cap:.4f})"
                )
                self.logger.warning("Entrada de %s cancelada: %s", self.symbol, self.last_execution_error)
                return None

        if hard_max_lot > 0 and quantity > hard_max_lot + 1e-9:
            self.last_execution_error = f"lote {quantity:.4f} supera tope {hard_max_lot:.4f}"
            self.logger.warning("Entrada de %s cancelada: %s", self.symbol, self.last_execution_error)
            return None

        max_initial_loss_usd = float(
            self.app_config.strategy.value_for_symbol(self.symbol, "max_initial_loss_usd", 0.0)
        )
        if max_initial_loss_usd > 0.0 and quantity > 0 and contract_size > 0:
            is_jpy = "JPY" in self.symbol.upper() and entry_price > 0
            is_gold = "XAU" in self.symbol.upper()
            tick_value = float(spec.get("tick_value", 0.0) or 0.0)
            tick_size = float(spec.get("tick_size", 0.0) or 0.0)
            usd_per_price_unit = (
                (tick_value / tick_size)
                if (tick_value > 0 and tick_size > 0)
                else (contract_size / entry_price if is_jpy else contract_size)
            )
            max_loss_dist = max_initial_loss_usd / (quantity * usd_per_price_unit)
            ticker = self.client.fetch_ticker(self.symbol)
            spread_dist = (
                (float(ticker.get("ask", 0.0)) - float(ticker.get("bid", 0.0)))
                if isinstance(ticker, dict)
                else 0.0
            )
            min_safe_dist = (
                max(spread_dist * 3.0, 0.80) if is_gold
                else max(minimum_stop, spread_dist * 2.5, 0.00015 * entry_price)
            )
            min_safe_dist = max(min_safe_dist, floor_distance)

            if max_loss_dist + 1e-9 < min_safe_dist:
                min_lot = self.client.normalize_amount(self.symbol, minimum) if minimum > 0 else 0.01
                if (
                    not fixed_lot_requested
                    and 0 < min_lot < quantity
                    and max_initial_loss_usd + 1e-9 >= min_safe_dist * min_lot * usd_per_price_unit
                ):
                    quantity = min_lot
                    max_loss_dist = max_initial_loss_usd / (quantity * usd_per_price_unit)
                    self.logger.info("Ajustando lote a %.4f para que SL de %s cumpla distancia segura (%.4f >= %.4f)", min_lot, self.symbol, max_loss_dist, min_safe_dist)
                else:
                    self.last_execution_error = "el tope de pérdida inicial exige un SL inferior a la distancia segura"
                    self.logger.warning(
                        "max_initial_loss_usd (%.2f USD) forzaría distancia de Stop Loss (%.4f) inferior al margen seguro (%.4f) para %s. Entrada cancelada para evitar stop inmediato.",
                        max_initial_loss_usd,
                        max_loss_dist,
                        min_safe_dist,
                        self.symbol,
                    )
                    return None

            if abs(entry_price - sl_price) > max_loss_dist:
                clamped_dist = max(max_loss_dist, min_safe_dist)
                clamped_sl = entry_price - sign * clamped_dist
                sl_price = min(floor_sl_price, clamped_sl) if direction == "LONG" else max(floor_sl_price, clamped_sl)

        stop_distance = abs(entry_price - sl_price)
        candidate_stop_distance = abs(entry_price - candidate_sl) if valid_candidate else 0.0
        stop_widened = stop_distance > floor_distance or (
            valid_candidate and stop_distance > candidate_stop_distance
        )
        if tp_price > 0 and stop_widened:
            if valid_candidate and candidate_stop_distance > 0 and sign * (tp_price - entry_price) > 0:
                original_rr = min(3.5, max(2.0, abs(tp_price - entry_price) / candidate_stop_distance))
                if sign * (tp_price - entry_price) < original_rr * stop_distance - 1e-9:
                    candidate_new_tp = entry_price + sign * original_rr * stop_distance
                    if candidate_new_tp > 0:
                        tp_price = candidate_new_tp
            elif sign * (tp_price - entry_price) < 1.5 * stop_distance:
                tp_price = entry_price + sign * 2.0 * stop_distance

        if stop_distance <= 0:
            self.last_execution_error = "stop_distance inválido (<= 0)"
            return None
        if not risk_overridden:
            rr_decision = None
            if tp_price > 0:
                rr_engine = AdaptiveRiskRewardEngine()
                raw_regime = str(market_context.get("market_regime", "TREND_MODERATE") or "TREND_MODERATE")
                rr_regime = "STRONG_TREND" if "STRONG_TREND" in raw_regime.upper() else raw_regime
                rr_decision = rr_engine.evaluate(
                    RiskRewardRequest(
                        symbol=self.symbol,
                        strategy=str(getattr(decision, "strategy_name", "") or entry_setup or "default"),
                        direction=direction,
                        entry_price=entry_price,
                        structural_sl_price=sl_price,
                        structural_tp_price=tp_price,
                        regime=rr_regime,
                        mtf_alignment_score=min(1.0, max(0.0, float(getattr(decision, "score", 70.0) or 70.0) / 100.0)),
                    )
                )
                if not rr_decision.allowed:
                    self.last_execution_error = rr_decision.rejection_reason or "rr_below_minimum"
                    self.logger.warning(
                        "Entrada de %s cancelada por RR insuficiente: %s (planned_rr=%.2f)",
                        self.symbol,
                        self.last_execution_error,
                        rr_decision.planned_rr,
                    )
                    return None
                if rr_decision.target_tp_price > 0:
                    tp_price = rr_decision.target_tp_price
            try:
                from backend.risk.symbol_adaptive_sizing import SymbolSpec
                scaling_engine = AdaptivePositionScalingEngine()
                cfg_min_lot = float(self.app_config.strategy.value_for_symbol(self.symbol, "min_trade_volume_lots", 0.02) or 0.02)
                broker_max_lot = float(spec.get("volume_max", 100.0) or 100.0)
                if hard_max_lot > 0:
                    broker_max_lot = min(broker_max_lot, hard_max_lot)
                spec_obj = SymbolSpec(
                    symbol=self.symbol,
                    volume_min=max(float(spec.get("volume_min", 0.01) or 0.01), cfg_min_lot),
                    volume_max=broker_max_lot,
                    volume_step=float(spec.get("volume_step", 0.01) or 0.01),
                    contract_size=float(contract_size or 1.0),
                    tick_size=float(tick_size or 0.01),
                    tick_value=float(tick_value or 0.01),
                )
                live_equity = float(getattr(state, "equity", 0.0) or getattr(state, "paper_balance_usdt", 0.0) or free_balance or 0.0)
                if live_equity <= 0:
                    self.last_execution_error = "PositionScaling rechazado: equity_unavailable"
                    return None
                spread_ratio_val = float(market_context.get("spread_ratio", 1.0) or 1.0)
                score_norm = min(1.0, max(0.0, float(getattr(decision, "score", 50.0) or 50.0) / 100.0))
                adx_val = float(market_context.get("adx", market_context.get("adx_14", 22.0)) or 22.0)
                oos_exp = float(market_context.get("pattern_oos_expectancy_r", 0.0) or 0.0)
                base_risk_pct = float(
                    self.app_config.strategy.value_for_symbol(self.symbol, "max_risk_per_trade_pct", 0.01) or 0.01
                )
                setup_l = str(entry_setup or getattr(decision, "strategy_name", "") or "").lower()
                score_pct = float(getattr(decision, "score", 0.0) or 0.0)
                if "swing" in setup_l:
                    dyn_boost = 1.6
                elif score_pct >= 90.0:
                    dyn_boost = 1.4
                elif score_pct >= 85.0:
                    dyn_boost = 1.2
                elif score_pct >= 80.0 and adx_val >= 28.0:
                    dyn_boost = 1.15
                else:
                    dyn_boost = 1.0
                dyn_risk_cap = 0.25 if "swing" in setup_l else 0.20
                dyn_risk_pct = min(base_risk_pct * dyn_boost, dyn_risk_cap)
                if str(market_context.get("session_state", "") or "") == "open_slow":
                    dyn_risk_pct *= float(
                        self.app_config.strategy.value_for_symbol(self.symbol, "session_slow_risk_factor", 1.0) or 1.0
                    )
                dyn_risk_pct *= float(market_context.get("session_stats_risk_factor", 1.0) or 1.0)
                # Trend-day boost: setups seguidores de tendencia alineados con la
                # amplitud global del mercado (RISK_ON->LONG, RISK_OFF->SHORT)
                # reciben +50% de riesgo autorizado (modo agresivo automático).
                # Sin alineación el riesgo queda en el nivel base moderado.
                # Acotado por dyn_risk_cap.
                breadth = market_context.get("market_breadth") or {}
                bregime = str(breadth.get("regime") or "")
                dir_u = str(direction or "").upper()
                breadth_enabled = bool(
                    self.app_config.strategy.value_for_symbol(self.symbol, "market_breadth_enabled", 0.0) or 0.0
                )
                breadth_aligned = breadth_enabled and (
                    (bregime == "RISK_ON" and dir_u == "LONG")
                    or (bregime == "RISK_OFF" and dir_u == "SHORT")
                )
                trend_family = any(k in setup_l for k in ("swing", "trend", "pullback"))
                if breadth_aligned and trend_family:
                    dyn_risk_pct *= 1.5
                # Cap incondicional: ningún factor puede dejar el riesgo por
                # encima del máximo autorizado para el tipo de setup.
                dyn_risk_pct = min(dyn_risk_pct, dyn_risk_cap)
                scaling_decision = scaling_engine.evaluate(
                    PositionScalingRequest(
                        symbol=self.symbol,
                        equity_usd=live_equity,
                        available_margin_usd=float(free_balance or live_equity),
                        authorized_risk_pct=dyn_risk_pct,
                        entry_price=entry_price,
                        stop_loss_price=sl_price,
                        take_profit_price=tp_price if tp_price > 0 else (entry_price + sign * 2.0 * stop_distance),
                        spec=spec_obj,
                        mtf_alignment_score=score_norm,
                        trend_adx=adx_val,
                        structure_quality=score_norm,
                        pattern_oos_expectancy_r=oos_exp,
                        spread_ratio=spread_ratio_val,
                        min_multiplier=int(
                            self.app_config.strategy.value_for_symbol(self.symbol, "min_position_multiplier", 1.0) or 1
                        ),
                    )
                )
                if not scaling_decision.allowed or float(getattr(scaling_decision, "lots", 0.0) or 0.0) <= 0.0:
                    rej = str(getattr(scaling_decision, "rejection_reason", "") or "scaling_rejected")
                    self.last_execution_error = f"PositionScaling rechazado: {rej}"
                    self.logger.warning(
                        "PositionScaling BLOCKED | symbol=%s req_mult=x%s auth_mult=x%s reason=%s",
                        self.symbol,
                        getattr(scaling_decision, "requested_multiplier", 0),
                        getattr(scaling_decision, "applied_multiplier", 0),
                        rej,
                    )
                    return None
                quantity = float(scaling_decision.lots)
                min_mult_req = int(
                    self.app_config.strategy.value_for_symbol(self.symbol, "min_position_multiplier", 1.0) or 1
                )
                scaling_base = float(getattr(scaling_decision, "base_lot", 0.0) or 0.0)
                if scaling_base > 0:
                    x_floor = self.client.normalize_amount(self.symbol, scaling_base * min_mult_req)
                    min_position_floor = max(minimum, x_floor)
                if hard_max_lot > 0:
                    quantity = min(quantity, self.client.normalize_amount(self.symbol, hard_max_lot))
                if quantity < min_position_floor - 1e-12:
                    self.last_execution_error = (
                        f"volumen {quantity:.4f} bajo el piso mínimo {min_position_floor:.4f} "
                        f"(mínimo {minimum:.4f}, x{min_mult_req} de base {scaling_base:.4f})"
                    )
                    self.logger.warning("P0.3 BLOCKED (%s): %s", self.symbol, self.last_execution_error)
                    return None
                auth_risk_pct = dyn_risk_pct
                risk_budget = min(max(risk_budget, live_equity * auth_risk_pct), remaining_daily_risk)
                if not preview_only:
                    calc_pnl, calc_exc = self._calculate_mt5_order_profit(
                        direction, quantity, entry_price, sl_price
                    )
                    if calc_pnl is None:
                        self.last_execution_error = (
                            f"Verificación monetaria MT5 no disponible ({calc_exc or 'sin resultado'}); entrada rechazada"
                        )
                        self.logger.warning("P0.3 BLOCKED (%s): %s", self.symbol, self.last_execution_error)
                        return None
                    real_risk_usd = abs(float(calc_pnl))
                    if not math.isfinite(real_risk_usd):
                        self.last_execution_error = (
                            f"Verificación monetaria MT5 devolvió valor no finito ({calc_pnl}); entrada rechazada"
                        )
                        self.logger.warning("P0.3 BLOCKED (%s): %s", self.symbol, self.last_execution_error)
                        return None
                    cfg_risk_pct = dyn_risk_pct
                    cfg_max_loss = float(self.app_config.strategy.value_for_symbol(self.symbol, "max_initial_loss_usd", 0.0) or 0.0)
                    usd_risk_cap = float(
                        self.app_config.strategy.value_for_symbol(self.symbol, "max_risk_usd_cap", 25.0) or 25.0
                    )
                    max_allowed_usd = min(live_equity * cfg_risk_pct, usd_risk_cap, remaining_daily_risk)
                    if cfg_max_loss > 0:
                        max_allowed_usd = min(max_allowed_usd, cfg_max_loss)
                    if real_risk_usd > max_allowed_usd + 0.05:
                        self.last_execution_error = f"Riesgo real MT5 {real_risk_usd:.2f} USD supera techo {max_allowed_usd:.2f} USD"
                        self.logger.warning("P0.3 BLOCKED (%s): %s", self.symbol, self.last_execution_error)
                        return None
                self.logger.info(
                    "PositionScaling | symbol=%s allowed=%s req_mult=x%s auth_mult=x%s final_lot=%.2f risk_usd=%.2f reason=%s",
                    self.symbol,
                    scaling_decision.allowed,
                    scaling_decision.requested_multiplier,
                    scaling_decision.applied_multiplier,
                    quantity,
                    float(getattr(scaling_decision, "effective_risk_usd", 0.0) or 0.0),
                    scaling_decision.rejection_reason or "ok",
                )
            except Exception as exc:
                self.last_execution_error = f"PositionScaling error: {exc}"
                self.logger.warning("AdaptivePositionScalingEngine BLOCKED (%s): %s", self.symbol, exc)
                return None
            if not preview_only:
                _trace_decision_id = None
                try:
                    _trace_dir = "LONG" if str(direction).upper() in {"BUY", "LONG"} else "SHORT"
                    _raw_score = getattr(decision, "score", None)
                    _score_val = float(_raw_score) if _raw_score is not None else None
                    _feats = market_context.get("features_24d") or getattr(decision, "features_24d", None)
                    _raw_mode = str(self.app_config.trading_mode).strip().lower()
                    _trace_mode = TraceMode.DEMO if _raw_mode == "demo" else TraceMode.SHADOW
                    _trace_store = self._get_prospective_trace_store()
                    _trace_rec = _trace_store.record_decision(
                        account_id=str(self.account.name),
                        mode=_trace_mode,
                        symbol=self.symbol,
                        engine=str(entry_setup or getattr(decision, "strategy_name", "") or "modular"),
                        direction=_trace_dir,
                        bar_timestamp_utc=datetime.now(timezone.utc).isoformat(),
                        approved=True,
                        regime=str(market_context.get("market_regime", "")),
                        session=str(market_context.get("session", "")),
                        entry_price_ref=float(entry_price),
                        stop_loss_price=float(sl_price),
                        take_profit_price=float(tp_price),
                        volume_lots=float(quantity),
                        risk_usd=float(risk_budget),
                        features_24d=_feats,
                        score=_score_val,
                        execution_mode=str(self.app_config.trading_mode).upper(),
                    )
                    _trace_decision_id = getattr(_trace_rec, "decision_id", None)
                except Exception as exc:
                    self.logger.warning("ProspectiveTraceStore record_decision error (%s): %s", self.symbol, exc)
            else:
                _trace_decision_id = None

        potential_loss = calculate_potential_loss(
            entry_price,
            sl_price,
            contract_size,
            quantity,
            symbol=self.symbol,
            tick_value=tick_value,
            tick_size=tick_size,
            jpy_usd_rate=jpy_usd_rate,
        )
        if not risk_overridden and potential_loss > risk_budget + 1e-9:
            self.last_execution_error = f"pérdida potencial {potential_loss:.4f} USD supera presupuesto {risk_budget:.4f} USD"
            self.logger.warning(
                "Entrada de %s cancelada: pérdida potencial %.2f USD supera presupuesto de riesgo %.2f USD",
                self.symbol,
                potential_loss,
                risk_budget,
            )
            return None

        trade_cost = quantity * contract_size * entry_price
        margin_to_use = self.client.calculate_margin(self.symbol, direction, quantity, entry_price)
        fee_rate = self.app_config.strategy.value_for_symbol(
            self.symbol,
            "open_fee_rate",
            self.app_config.strategy.open_fee_rate,
        )
        open_fee = trade_cost * fee_rate

        # Un lote fijo solicitado no se reduce silenciosamente por falta de margen.
        if not fixed_lot_requested and margin_to_use + open_fee > free_balance * 0.95:
            max_affordable = self.client.normalize_amount(
                self.symbol,
                quantity * ((free_balance * 0.90) / max(margin_to_use + open_fee, 1e-9)),
            )
            if max_affordable >= min_position_floor:
                quantity = max_affordable
                trade_cost = quantity * contract_size * entry_price
                margin_to_use = self.client.calculate_margin(self.symbol, direction, quantity, entry_price)
                open_fee = trade_cost * fee_rate
            elif max_affordable < min_position_floor:
                self.last_execution_error = (
                    f"margen insuficiente para lote mínimo x{min_position_floor / max(minimum, 1e-9):.0f} "
                    f"({min_position_floor:.4f}); ajustado máximo {max_affordable:.4f}"
                )
                return None

        if margin_to_use + open_fee > free_balance * 0.95:
            self.last_execution_error = f"margen insuficiente: requerido {margin_to_use + open_fee:.4f}, libre {free_balance:.4f} USD"
            self.logger.warning(
                "Margen insuficiente para %s: requerido %.4f, libre %.4f",
                self.symbol,
                margin_to_use + open_fee,
                free_balance,
            )
            return None
        effective_leverage = trade_cost / margin_to_use if margin_to_use > 0 else leverage

        # Preview and execution share every sizing, stop and margin calculation.
        plan = {
            "direction": direction, "entry_price": entry_price,
            "stop_loss_price": sl_price, "take_profit_price": tp_price,
            "quantity_lots": quantity,
            "risk_usd": calculate_potential_loss(
                entry_price,
                sl_price,
                contract_size,
                quantity,
                symbol=self.symbol,
                tick_value=tick_value,
                tick_size=tick_size,
                jpy_usd_rate=jpy_usd_rate,
            ),
            "risk_budget_usd": risk_budget, "margin_usd": margin_to_use,
            "estimated_open_fee_usd": open_fee,
            "exit_policy": "fixed_tp_and_trailing" if tp_price > 0 else "stop_and_trailing_no_fixed_tp",
        }
        for field in ("trailing_activation_pct", "trailing_distance_pct", "breakeven_trigger_pct"):
            plan[field] = self.app_config.strategy.value_for_symbol(
                self.symbol, field, getattr(self.app_config.strategy, field))
        numeric = [v for v in plan.values() if isinstance(v, (int, float))]
        valid_stop = 0 < sl_price < entry_price if direction == "LONG" else sl_price > entry_price > 0
        valid_tp = tp_price == 0 or (tp_price > entry_price if direction == "LONG" else 0 < tp_price < entry_price)
        if not all(math.isfinite(v) for v in numeric) or not valid_stop or not valid_tp or quantity <= 0:
            self.logger.warning("Plan de entrada inválido para %s; no se envía orden", self.symbol)
            return None
        if preview_only:
            return plan
        if reviewed_plan is not None and not entry_plans_match(reviewed_plan, plan):
            self.logger.warning("Plan de %s cambió desde la revisión LLM; requiere nueva aprobación", self.symbol)
            return None

        dispatched = self._dispatch_entry_order(
            direction=direction,
            quantity=quantity,
            entry_price=entry_price,
            sl_price=sl_price,
            tp_price=tp_price,
            contract_size=contract_size,
            leverage=leverage,
            fee_rate=fee_rate,
            margin_to_use=margin_to_use,
            open_fee=open_fee,
            trade_cost=trade_cost,
            effective_leverage=effective_leverage,
            state=state,
            preview_only=preview_only,
            _trace_decision_id=_trace_decision_id,
        )
        if dispatched is None:
            return None
        (
            order_id,
            entry_price,
            quantity,
            trade_cost,
            margin_to_use,
            open_fee,
            effective_leverage,
        ) = dispatched

        position = self.strategy.build_position(
            account_name=self.account_name,
            symbol=self.symbol,
            quantity=quantity,
            entry_price=entry_price,
            cost_usdt=trade_cost,
            leverage=effective_leverage,
            margin_used_usdt=margin_to_use,
            mode=self.app_config.trading_mode,
            row=row,
            side=direction,
            order_id=order_id,
            market_regime=str(market_context.get("market_regime", "normal")),
        )
        position.stop_loss_price = sl_price
        position.initial_stop_loss_price = position.stop_loss_price
        position.take_profit_price = tp_price
        position.macro_aligned = bool(
            market_context.get(
                "trend_1h_aligned" if direction == "LONG" else "trend_1h_bearish",
                False,
            )
        )
        if self.app_config.exchange == "exness":
            position.liquidation_price = 0.0
        if entry_setup:
            position.setup_name = entry_setup
            position.entry_reason = f"Entrada clasificada como {entry_setup}"
        position.institutional_setup_id = getattr(decision, "institutional_setup_id", None)
        position.invalidation_price = getattr(decision, "invalidation_price", None)
        if entry_setup and self.app_config.trading_mode == "paper":
            position.entry_order_id = f"paper-experiment:{entry_setup}:{order_id}"
        self.storage.upsert_position(position)
        if uses_mt5_orders(self.app_config.trading_mode):
            try:
                self.client.modify_position_stops(
                    position.entry_order_id,
                    position.symbol,
                    position.stop_loss_price,
                    position.take_profit_price,
                )
            except Exception as exc:
                self.logger.warning(
                    "Orden abierta pero no se pudo reajustar SL/TP de %s: %s",
                    self.symbol,
                    exc,
                )

        entry_context: dict[str, Any] = {
            "score": decision.score,
            "direction": direction,
            "confidence": decision.confidence,
            "leverage": effective_leverage,
            "risk_budget": round(risk_budget, 6),
            "potential_loss": round(potential_loss, 6),
            "risk_usd": calculate_potential_loss(
                entry_price,
                sl_price,
                contract_size,
                quantity,
                symbol=self.symbol,
                tick_value=tick_value,
                tick_size=tick_size,
                jpy_usd_rate=jpy_usd_rate,
            ),
            "max_initial_loss_usd": round(max_initial_loss_usd, 6),
            "initial_stop_loss": round(sl_price, 8),
            "risk_overridden": risk_overridden and potential_loss > risk_budget,
            "experiment_setup": entry_setup,
            "margin_used": round(margin_to_use, 6),
            "trade_cost": round(trade_cost, 6),
            "open_fee": round(open_fee, 6),
            "reasons": decision.reason,
        }
        if entry_metadata:
            entry_context["signal_fusion"] = entry_metadata
        context_json = json.dumps(entry_context, ensure_ascii=False)

        self.storage.save_trade(
            account_name=self.account_name,
            symbol=self.symbol,
            side=direction,
            quantity=quantity,
            price=entry_price,
            reason=(
                f"experiment_entry:{entry_setup}"
                if entry_setup
                else f"bot_{direction.lower()}_entry"
            ),
            mode=self.app_config.trading_mode,
            order_id=order_id,
            context_json=context_json,
        )

        if self.app_config.telegram.notify_buys and self.notifier is not None:
            entry_emoji = "🟢" if direction == "LONG" else "🔴"
            side_es = "COMPRA" if direction == "LONG" else "VENTA"
            dec = 2 if entry_price > 100 else 5
            tp_txt = f"{position.take_profit_price:.{dec}f}" if position.take_profit_price > 0 else "Trailing libre"
            sl_txt = f"{position.stop_loss_price:.{dec}f}" if position.stop_loss_price > 0 else "—"
            setup_label = entry_setup or decision.confidence or "auto"
            self.notifier.send_lines(
                f"{entry_emoji} {side_es} {self.symbol} ({quantity:g} lotes)",
                f"Entrada: {entry_price:.{dec}f} | SL: {sl_txt} | TP: {tp_txt}",
                f"Score IA: {decision.score:.0f}/100 ({setup_label})",
            )
        return position

__all__ = ["EntryExecutionMixin", "calculate_entry_risk_budget"]
