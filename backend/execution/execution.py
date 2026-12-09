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
from backend.modules.base.market_types import MarketCategory
from backend.modules.forex.risk_profile import ForexRiskProfile
from backend.modules.registry import detect_market_category


def calculate_entry_risk_budget(
    *,
    free_balance: float,
    capital_fraction: float,
    account_trade_cap: float,
    daily_loss_limit: float,
    daily_realized_pnl: float,
    paper_symbol_risk_cap: float = 0.0,
    paper_mode: bool = False,
) -> float:
    """Resolve entry risk budget, permitting a symbol-scoped PAPER cap only."""
    free_balance = max(0.0, float(free_balance))
    if paper_mode and paper_symbol_risk_cap > 0:
        # This explicit PAPER cap overrides account and percentage sizing only for
        # the configured symbol; free balance and the remaining daily limit still bind.
        risk_budget = min(free_balance, float(paper_symbol_risk_cap))
    else:
        risk_budget = free_balance * float(capital_fraction)
        if account_trade_cap > 0:
            risk_budget = min(risk_budget, float(account_trade_cap))

    if daily_loss_limit > 0:
        remaining_daily_risk = max(0.0, float(daily_loss_limit) + float(daily_realized_pnl))
        risk_budget = min(risk_budget, remaining_daily_risk)
    return max(0.0, risk_budget)


class OrderExecutor:
    def __init__(
        self,
        app_config: AppConfig,
        account: AccountConfig,
        symbol: str,
        account_name: str,
        client: ExchangeClient,
        strategy: MomentumStrategy,
        storage: Storage,
        notifier: TelegramNotifier,
        logger: logging.Logger,
        trade_outcome_callback: Callable[[Position, float, str], None] | None = None,
    ) -> None:
        self.app_config = app_config
        self.account = account
        self.symbol = symbol
        self.account_name = account_name
        self.client = client
        self.strategy = strategy
        self.storage = storage
        self.notifier = notifier
        self.logger = logger
        self.trade_outcome_callback = trade_outcome_callback
        self.execution_retry_after = 0.0
        self.last_execution_error = ""
        self.unconfirmed_close_tickets: set[str] = set()
        self.execution_retry_reason = ""

    def preview_fixed_lot_capacity(
        self,
        direction: str,
        entry_price: float,
        state: AccountState,
    ) -> tuple[bool, str, dict[str, float]]:
        """Comprueba el lote PAPER experimental antes de reservar la señal global."""
        configured_lot = self.app_config.strategy.value_for_symbol(
            self.symbol,
            "trade_volume_lots",
            self.app_config.mt5.trade_volume_lots,
        )
        quantity = self.client.normalize_amount(self.symbol, configured_lot)
        spec = self.client.get_symbol_spec(self.symbol)
        configured_min_lot = float(
            self.app_config.strategy.value_for_symbol(self.symbol, "min_trade_volume_lots", 0.0)
        )
        minimum = max(float(spec.get("volume_min", 0.0)), configured_min_lot)
        free_balance = max(0.0, state.paper_balance_usdt)
        if quantity < minimum or abs(quantity - configured_lot) > 1e-9:
            details = {"quantity": quantity, "required": 0.0, "free": free_balance}
            return False, f"lote fijo {configured_lot:.4f} no admitido (mínimo {minimum:.4f})", details

        contract_size = self.client.get_contract_size(self.symbol)
        margin = self.client.calculate_margin(
            self.symbol,
            direction,
            quantity,
            entry_price,
        )
        fee_rate = self.app_config.strategy.value_for_symbol(
            self.symbol,
            "open_fee_rate",
            self.app_config.strategy.open_fee_rate,
        )
        fee = quantity * contract_size * entry_price * fee_rate
        required = margin + fee
        details = {
            "quantity": quantity,
            "margin": margin,
            "fee": fee,
            "required": required,
            "free": free_balance,
        }
        if required > free_balance * 0.95:
            return (
                False,
                f"margen insuficiente para lote fijo {configured_lot:.2f}: requiere {required:.2f} USD, libre {free_balance:.2f} USD",
                details,
            )
        return True, "capacidad disponible", details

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

        spec = self.client.get_symbol_spec(self.symbol) or {}
        minimum_forex_stop = (
            ForexRiskProfile.get_min_stop_distance(self.symbol)
            if detect_market_category(self.symbol) == MarketCategory.FOREX else 0.0
        )
        if minimum_forex_stop and abs(entry_price - sl_price) + 1e-9 < minimum_forex_stop:
            self.last_execution_error = "distancia SL inferior al mínimo Forex"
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
            self.logger.info(
                "FixedLot | symbol=%s lot=%.2f",
                self.symbol,
                quantity,
            )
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
            self.logger.info(
                "FixedLot | symbol=%s lot=%.2f",
                self.symbol,
                quantity,
            )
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
            self.logger.info(
                "FixedLot | symbol=%s lot=%.2f",
                self.symbol,
                quantity,
            )
            if demo_risk_sized_lots or configured_lot_cap >= minimum:
                quantity = minimum
            else:
                self.last_execution_error = (
                    f"lote calculado {quantity:.4f} inferior al mínimo {minimum:.4f} "
                    f"(lote configurado: {configured_lot_cap:.4f})"
                )
                self.logger.warning("Entrada de %s cancelada: %s", self.symbol, self.last_execution_error)
                return None
            self.logger.info(
                "FixedLot | symbol=%s lot=%.2f",
                self.symbol,
                quantity,
            )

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
                else max(minimum_forex_stop, spread_dist * 2.5, 0.00015 * entry_price)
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
            self.logger.info(
                "FixedLot | symbol=%s lot=%.2f",
                self.symbol,
                quantity,
            )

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
            self.logger.info(
                "FixedLot | symbol=%s lot=%.2f",
                self.symbol,
                quantity,
            )
            try:
                from backend.risk.symbol_adaptive_sizing import SymbolSpec
                scaling_engine = AdaptivePositionScalingEngine()
                cfg_min_lot = float(self.app_config.strategy.value_for_symbol(self.symbol, "min_trade_volume_lots", 0.02) or 0.02)
                spec_obj = SymbolSpec(
                    symbol=self.symbol,
                    volume_min=max(float(spec.get("volume_min", 0.01) or 0.01), cfg_min_lot),
                    volume_max=float(spec.get("volume_max", 100.0) or 100.0),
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
                scaling_decision = scaling_engine.evaluate(
                    PositionScalingRequest(
                        symbol=self.symbol,
                        equity_usd=live_equity,
                        available_margin_usd=float(free_balance or live_equity),
                        authorized_risk_pct=float(
                            self.app_config.strategy.value_for_symbol(self.symbol, "max_risk_per_trade_pct", 0.01) or 0.01
                        ),
                        entry_price=entry_price,
                        stop_loss_price=sl_price,
                        take_profit_price=tp_price if tp_price > 0 else (entry_price + sign * 2.0 * stop_distance),
                        spec=spec_obj,
                        mtf_alignment_score=score_norm,
                        trend_adx=adx_val,
                        structure_quality=score_norm,
                        pattern_oos_expectancy_r=oos_exp,
                        spread_ratio=spread_ratio_val,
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
                auth_risk_pct = float(
                    self.app_config.strategy.value_for_symbol(self.symbol, "max_risk_per_trade_pct", 0.25) or 0.25
                )
                risk_budget = max(risk_budget, live_equity * auth_risk_pct)
                if not preview_only:
                    try:
                        import MetaTrader5 as mt5
                        order_type = mt5.ORDER_TYPE_BUY if direction == "LONG" else mt5.ORDER_TYPE_SELL
                        calc_pnl = mt5.order_calc_profit(order_type, self.symbol, quantity, entry_price, sl_price)
                        if calc_pnl is not None:
                            real_risk_usd = abs(float(calc_pnl))
                            cfg_risk_pct = float(self.app_config.strategy.value_for_symbol(self.symbol, "max_risk_per_trade_pct", 0.25) or 0.25)
                            cfg_max_loss = float(self.app_config.strategy.value_for_symbol(self.symbol, "max_initial_loss_usd", 0.0) or 0.0)
                            max_allowed_usd = min(live_equity * cfg_risk_pct, 25.0)
                            if cfg_max_loss > 0:
                                max_allowed_usd = min(max_allowed_usd, cfg_max_loss)
                            if real_risk_usd > max_allowed_usd + 0.05:
                                self.last_execution_error = f"Riesgo real MT5 {real_risk_usd:.2f} USD supera techo {max_allowed_usd:.2f} USD"
                                self.logger.warning("P0.3 BLOCKED (%s): %s", self.symbol, self.last_execution_error)
                                return None
                    except Exception:
                        pass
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
                _trace_store = None
                _trace_decision_id = None
                try:
                    _trace_dir = "LONG" if str(direction).upper() in {"BUY", "LONG"} else "SHORT"
                    _raw_score = getattr(decision, "score", None)
                    _score_val = float(_raw_score) if _raw_score is not None else None
                    _feats = market_context.get("features_24d") or getattr(decision, "features_24d", None)
                    _raw_mode = str(self.app_config.trading_mode).strip().lower()
                    _trace_mode = TraceMode.DEMO if _raw_mode == "demo" else TraceMode.SHADOW
                    _trace_store = ProspectiveTraceStore(db_path="data/prospective_trace.db")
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
                finally:
                    if _trace_store is not None:
                        try:
                            _trace_store.close()
                        except Exception:
                            pass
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
            if max_affordable >= minimum:
                quantity = max_affordable
                trade_cost = quantity * contract_size * entry_price
                margin_to_use = self.client.calculate_margin(self.symbol, direction, quantity, entry_price)
                open_fee = trade_cost * fee_rate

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

        order_id = None
        if uses_mt5_orders(self.app_config.trading_mode):
            market_ok, market_reason = self.client.validate_symbol_market(self.symbol)
            if not market_ok:
                self.last_execution_error = market_reason
                self.logger.warning("Entrada bloqueada en %s: %s", self.symbol, market_reason)
                return None
            self.logger.info(
                "FixedLot | symbol=%s lot=%.2f",
                self.symbol,
                quantity,
            )
            params = {"sl": sl_price, "tp": tp_price, "reason": f"bot_{direction.lower()}"}
            try:
                if direction == "SHORT":
                    order = self.client.create_market_sell(self.symbol, quantity, params=params)
                else:
                    order = self.client.create_market_buy(self.symbol, quantity, params=params)
            except Exception as exc:
                self.last_execution_error = str(exc)
                if isinstance(exc, UnconfirmedOrderError):
                    self.execution_retry_after = math.inf
                    self.execution_retry_reason = str(exc)
                    self.logger.error("Orden de %s pendiente de conciliación: %s", self.symbol, exc)
                elif "10027" in str(exc) or "AutoTrading disabled" in str(exc):
                    self.logger.warning("Esperando activación de Algo Trading en MetaTrader 5 para abrir %s...", self.symbol)
                elif "10019" in str(exc) or "no money" in str(exc).lower():
                    self.execution_retry_after = time.monotonic() + 300.0
                    self.execution_retry_reason = "MT5 rechazó la orden por margen insuficiente; reintento en 5 minutos"
                    self.logger.error("%s en %s; símbolo en pausa durante 5 minutos", self.execution_retry_reason, self.symbol)
                else:
                    self.logger.error("No se pudo ejecutar orden real en %s: %s", self.symbol, exc)
                return None
            self.logger.info(
                "FixedLot | symbol=%s lot=%.2f",
                self.symbol,
                quantity,
            )
            order_id = str(order.get("position_id") or order.get("id") or "")
            if not order_id or order_id == "0":
                self.execution_retry_after = math.inf
                self.execution_retry_reason = "MT5 reportó una orden sin ticket de posición."
                self.last_execution_error = self.execution_retry_reason
                return None
            self.logger.info(
                "FixedLot | symbol=%s lot=%.2f",
                self.symbol,
                quantity,
            )
            entry_price = float(order.get("price") or entry_price)
            quantity = float(order.get("volume") or quantity)
            trade_cost = quantity * contract_size * entry_price
            margin_to_use = self.client.calculate_margin(
                self.symbol,
                direction,
                quantity,
                entry_price,
            )
            open_fee = trade_cost * fee_rate
            effective_leverage = trade_cost / margin_to_use if margin_to_use > 0 else leverage
            if not preview_only and _trace_decision_id:
                _link_store = None
                try:
                    _link_ord_id = str(order.get("id") or order_id)
                    _link_deal_id = str(order.get("deal_id") or _link_ord_id)
                    _link_store = ProspectiveTraceStore(db_path="data/prospective_trace.db")
                    _link_store.link_order(
                        _trace_decision_id,
                        _link_ord_id,
                        order_sent=True,
                        volume_lots=float(quantity),
                    )
                    _link_store.link_deal(
                        order_id=_link_ord_id,
                        deal_id=_link_deal_id,
                        entry_type="IN",
                        volume=float(quantity),
                        price=float(entry_price),
                        position_id=str(order_id),
                    )
                except Exception as exc:
                    self.logger.warning("ProspectiveTraceStore link_deal error (%s): %s", self.symbol, exc)
                finally:
                    if _link_store is not None:
                        try:
                            _link_store.close()
                        except Exception:
                            pass
            time.sleep(0.5)
        else:
            total_debit = margin_to_use + open_fee
            state.paper_balance_usdt -= total_debit
            state.wallet_total_usdt = max(0.0, state.wallet_total_usdt - open_fee)
            state.paper_xrp_balance += quantity if direction == "LONG" else -quantity
            state.daily_realized_pnl -= open_fee
            order_id = f"paper_{self.symbol}_{direction}_{int(time.time() * 1000)}"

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

    def close_position_quantity(
        self,
        position: Position,
        price: float,
        quantity: float,
        reason: str,
        state: AccountState,
        *,
        broker_close: dict[str, Any] | None = None,
        partial_breakeven_price: float | None = None,
    ) -> float:
        quantity = min(quantity, position.quantity)
        mt5_mode = uses_mt5_orders(self.app_config.trading_mode)
        partial_tp = reason.startswith(("partial_tp_ladder", "short_partial_tp_ladder"))
        if mt5_mode and broker_close is None:
            spec = self.client.get_symbol_spec(self.symbol)
            vol_min = float(spec.get("volume_min", 0.01) or 0.01)
            norm_qty = self.client.normalize_amount(self.symbol, quantity)
            remainder = position.quantity - norm_qty
            if partial_tp and (norm_qty < vol_min - 1e-9 or remainder < vol_min - 1e-9):
                self.logger.info(
                    "Parcial omitido en %s: cierre %.4f, remanente %.4f, mínimo %.4f.",
                    self.symbol, norm_qty, remainder, vol_min,
                )
                return 0.0
            if norm_qty < vol_min or (0 < remainder < vol_min - 1e-9):
                quantity = position.quantity
            else:
                quantity = norm_qty
        contract_size = self.client.get_contract_size(self.symbol)
        order_id = None
        order = None

        if mt5_mode and broker_close is None:
            ticket = str(position.entry_order_id or "")
            if (
                reason in {"exchange_desync_closed", "mt5_stop_loss", "mt5_take_profit", "mt5_stop_out"}
                or ticket in self.unconfirmed_close_tickets
            ):
                return 0.0
            params = {"reduceOnly": True, "position": position.entry_order_id}
            if partial_tp:
                params["partial_tp"] = True
            try:
                if position.side == "SHORT":
                    order = self.client.create_market_buy(self.symbol, quantity, params=params)
                else:
                    order = self.client.create_market_sell(self.symbol, quantity, params=params)
                order_id = str(order.get("id", ""))
                filled_quantity = float(order.get("volume") or 0.0)
                if filled_quantity > 0:
                    quantity = min(quantity, filled_quantity)
                    price = float(order.get("price") or price)
                else:
                    self.logger.info("Posición %s ya no existe en MT5 (posiblemente cerrada en terminal). Sincronizando estado local.", self.symbol)
            except Exception as exc:
                if isinstance(exc, UnconfirmedOrderError):
                    self.unconfirmed_close_tickets.add(ticket)
                self.logger.warning("No se pudo cerrar la posición en MT5 %s: %s. Se conserva el estado local abierto.", self.symbol, exc)
                return 0.0
            if order is None or float(order.get("volume") or 0.0) <= 0.0:
                self.logger.warning("MT5 no confirmó volumen cerrado para %s; se conserva el estado local abierto.", self.symbol)
                return 0.0
            time.sleep(0.5)
        elif broker_close is not None:
            self.unconfirmed_close_tickets.discard(str(position.entry_order_id or ""))
            order_id = str(broker_close["id"])
            price = float(broker_close["price"])
        else:
            order_id = f"paper_close_{self.symbol}_{int(time.time() * 1000)}"

        release_ratio = quantity / max(position.quantity, 1e-9)
        cost_released = position.cost_usdt * release_ratio
        margin_released = position.margin_used_usdt * release_ratio
        gross_proceeds = price * quantity * contract_size
        fee_rate = self.app_config.strategy.value_for_symbol(
            self.symbol,
            "open_fee_rate",
            self.app_config.strategy.open_fee_rate,
        )
        sell_fee = gross_proceeds * fee_rate
        pnl = (
            gross_proceeds - sell_fee - cost_released
            if position.side == "LONG"
            else cost_released - gross_proceeds - sell_fee
        )
        if "JPY" in self.symbol.upper() and price > 0:
            pnl /= price
        broker_pnl: float | None = float(broker_close["pnl"]) if broker_close is not None else None
        broker_pnl_is_lifecycle_total = broker_close is not None
        if uses_mt5_orders(self.app_config.trading_mode) and order is not None and order.get("pnl") is not None:
            broker_pnl = float(order["pnl"])
        if uses_mt5_orders(self.app_config.trading_mode) and broker_pnl is None:
            realized_lookup = getattr(self.client, "get_position_realized_pnl", None)
            if callable(realized_lookup):
                try:
                    realized_value = realized_lookup(position.entry_order_id)
                    if realized_value is not None:
                        broker_pnl = float(realized_value)
                        broker_pnl_is_lifecycle_total = True
                except Exception as exc:
                    self.logger.warning(
                        "No se pudo consultar PnL realizado de %s: %s",
                        self.symbol,
                        exc,
                    )
        if broker_pnl is not None:
            pnl = (
                broker_pnl - position.realized_pnl
                if broker_pnl_is_lifecycle_total
                else broker_pnl
            )

        if not uses_mt5_orders(self.app_config.trading_mode):
            if position.side == "LONG":
                state.paper_xrp_balance = max(0.0, state.paper_xrp_balance - quantity)
            else:
                state.paper_xrp_balance = min(0.0, state.paper_xrp_balance + quantity)
            state.paper_balance_usdt += max(0.0, margin_released + pnl)
            state.wallet_total_usdt = max(0.0, state.wallet_total_usdt + pnl)
        state.daily_realized_pnl += pnl
        pnl_pct = (pnl / margin_released * 100) if margin_released > 0 else 0.0

        position.cost_usdt = max(0.0, position.cost_usdt - cost_released)
        position.margin_used_usdt = max(0.0, position.margin_used_usdt - margin_released)
        position.quantity = max(0.0, position.quantity - quantity)
        position.realized_pnl += pnl
        if reason.startswith("ladder_take_profit_"):
            position.ladder_step += 1

        experiment_setup = ""
        if str(position.entry_order_id or "").startswith("paper-experiment:"):
            parts = str(position.entry_order_id).split(":")
            experiment_setup = parts[1] if len(parts) > 1 else ""

        self.storage.save_trade(
            account_name=self.account_name,
            symbol=self.symbol,
            side="CLOSE_SHORT" if position.side == "SHORT" else "CLOSE_LONG",
            quantity=quantity,
            price=price,
            reason=reason,
            mode=self.app_config.trading_mode,
            order_id=order_id,
            position_id=position.entry_order_id,
            parent_ticket=position.entry_order_id,
            deal_id=order_id,
            context_json=json.dumps({
                "reason": reason,
                "pnl": round(pnl, 4),
                "experiment_setup": experiment_setup,
                "position_id": position.entry_order_id,
            }),
            pnl=pnl,
        )

        if position.quantity <= 1e-12:
            self.storage.close_position(
                self.account_name, self.symbol, entry_order_id=position.entry_order_id, mode=position.mode,
            )
            total_pnl = position.realized_pnl
            cooldown_key = (
                "loss_reentry_cooldown_minutes"
                if total_pnl < 0
                else "reentry_cooldown_minutes"
            )
            default_cd = (
                getattr(self.app_config.strategy, "loss_reentry_cooldown_minutes", 5.0)
                if total_pnl < 0
                else getattr(self.app_config.strategy, "reentry_cooldown_minutes", 2.0)
            )
            reentry_minutes = self.app_config.strategy.value_for_symbol(
                self.symbol,
                cooldown_key,
                default_cd or 5.0,
            )
            if reentry_minutes > 0:
                state.symbol_block_until[self.symbol] = datetime.now(timezone.utc) + timedelta(
                    minutes=reentry_minutes
                )
            total_margin = position.margin_used_usdt + margin_released
            total_pnl_pct = total_pnl / max(total_margin, 1e-9) * 100
            if total_pnl > 0 and (
                total_pnl >= self.app_config.post_profit_min_pnl_usdt
                or total_pnl_pct >= self.app_config.post_profit_min_pnl_pct
            ):
                state.post_profit_cooldown_until = datetime.now(timezone.utc) + timedelta(
                    minutes=self.app_config.post_profit_cooldown_minutes
                )
            elif total_pnl < 0:
                state.post_loss_cooldown_until = datetime.now(timezone.utc) + timedelta(
                    minutes=self.app_config.post_loss_cooldown_minutes
                )
            if self.trade_outcome_callback is not None:
                try:
                    callback_reason = reason
                    if reason == "exchange_desync_closed" and broker_pnl is not None:
                        callback_reason = "exchange_desync_closed_verified"
                    self.trade_outcome_callback(position, total_pnl, callback_reason)
                except Exception as exc:
                    self.logger.warning(
                        "No se pudo registrar el desenlace adaptativo de %s: %s",
                        self.symbol,
                        exc,
                    )
        else:
            if partial_tp and partial_breakeven_price is not None:
                position.ladder_step += 1
                try:
                    if mt5_mode:
                        updated = self.client.modify_position_stops(
                            position.entry_order_id, position.symbol,
                            partial_breakeven_price, position.take_profit_price,
                        )
                        if updated is False:
                            raise RuntimeError("MT5 aplazó la actualización de SL/TP")
                    position.stop_loss_price = partial_breakeven_price
                    position.breakeven_armed = True
                except Exception as exc:
                    self.logger.warning("Breakeven pendiente en %s tras el cierre parcial: %s", self.symbol, exc)
            self.storage.upsert_position(position)

        if self.app_config.telegram.notify_sells and self.notifier is not None:
            pnl_emoji = "✅ GANANCIA" if pnl >= 0 else "❌ PÉRDIDA"
            dec = 2 if price > 100 else 5
            reason_map = {
                "exchange_desync_closed": "SL / Trailing en MT5",
                "mt5_stop_loss": "Stop Loss (MT5)",
                "mt5_take_profit": "Take Profit (MT5)",
                "mt5_stop_out": "Stop Out (MT5)",
                "partial_tp_ladder_1": "Cierre parcial 50% (TP1)",
                "profit_lock_giveback": "Candado de ganancia",
                "trailing_stop": "Trailing Stop",
                "short_trailing_stop": "Trailing Stop",
                "breakeven_stop": "Break-Even",
                "short_breakeven_stop": "Break-Even",
                "stop_loss_initial": "Stop Loss",
                "short_stop_loss_initial": "Stop Loss",
            }
            motivo_es = reason_map.get(reason, "Cambio de estructura" if "structural" in reason else reason)
            sign_str = "+" if pnl >= 0 else ""
            soles = pnl * self.app_config.quote_to_display_rate
            soles_sign = "+" if soles >= 0 else ""
            self.notifier.send_lines(
                f"{pnl_emoji} {self.symbol} ({position.side} · {quantity:g} lotes)",
                f"Resultado: {sign_str}${pnl:.2f} USD ({soles_sign}{self.app_config.display_currency} {soles:.2f})",
                f"Salida: {price:.{dec}f} | Motivo: {motivo_es}",
            )
        return pnl
