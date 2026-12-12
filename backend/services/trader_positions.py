from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

import pandas as pd

from backend.intelligence.automatic_llm import review_context
from backend.markets.base.market_types import MarketCategory
from backend.services.reconciliation import (
    reconcile_exchange_position,
    restore_untracked_exchange_position,
)
from backend.services.structure_exit import evaluate_structure_exit
from backend.storage.models import Position


def _is_swing_position(position: Position) -> bool:
    name = f"{getattr(position, 'setup_name', '') or ''} {getattr(position, 'entry_reason', '') or ''}"
    return "swing" in name


def _swing_initial_risk(position: Position) -> float:
    ref_sl = float(getattr(position, "initial_stop_loss_price", 0.0) or 0.0)
    if ref_sl <= 0:
        ref_sl = float(getattr(position, "stop_loss_price", 0.0) or 0.0)
    return abs(float(position.entry_price) - ref_sl)


class PositionManagementMixin:
    """Ciclo de vida de posiciones: restauración, reconciliación, gestión y aprendizaje."""

    def _record_trade_outcome(
        self,
        position: Position,
        total_pnl: float,
        close_reason: str,
    ) -> None:
        """Alimenta RAG sólo con entradas trazables y desenlaces confiables."""
        if close_reason == "exchange_desync_closed":
            self.logger.warning(
                "RAG omitido para %s: cierre externo sin PnL realizado verificado.",
                self.symbol,
            )
            return
        max_initial_loss = float(
            self.app_config.strategy.value_for_symbol(
                self.symbol,
                "max_initial_loss_usd",
                0.0,
            )
        )
        if max_initial_loss > 0 and abs(float(total_pnl)) > max(10.0, max_initial_loss * 10.0):
            self.logger.warning(
                "RAG omitido para %s: PnL %.2f fuera del rango confiable.",
                self.symbol,
                total_pnl,
            )
            return

        entry_trade: dict[str, Any] | None = None
        for trade in self.storage.get_recent_trades(limit=500):
            if trade.get("account_name") != self.account.name or trade.get("symbol") != self.symbol:
                continue
            if str(trade.get("side") or "").upper() not in {"LONG", "SHORT"}:
                continue
            if position.entry_order_id and str(trade.get("order_id", "")) == str(position.entry_order_id):
                entry_trade = trade
                break
            if entry_trade is None:
                entry_trade = trade
        if entry_trade is None:
            return
        try:
            context = json.loads(str(entry_trade.get("context_json") or "{}"))
        except (TypeError, ValueError, json.JSONDecodeError):
            return
        fusion = context.get("signal_fusion") or {}
        feature_vector = fusion.get("feature_vector") or []
        if not isinstance(feature_vector, list) or not feature_vector:
            return
        setup_name = str(fusion.get("primary_setup") or context.get("experiment_setup") or "unknown")
        if position.side == "SHORT" and setup_name.endswith("_long"):
            setup_name = setup_name[:-5] + "_short"
        elif position.side == "LONG" and setup_name.endswith("_short"):
            setup_name = setup_name[:-6] + "_long"

        trade_metrics: dict[str, Any] = {
            "net_pnl_usd": float(total_pnl),
            "close_reason": str(close_reason or ""),
            "entry_price": float(getattr(position, "entry_price", 0.0) or 0.0),
            "initial_sl": float(getattr(position, "initial_stop_loss_price", 0.0) or 0.0),
            "initial_tp": float(getattr(position, "take_profit_price", 0.0) or 0.0),
            "break_even_activated": bool(getattr(position, "breakeven_armed", False)),
            "trailing_activated": bool(getattr(position, "trailing_stop_price", 0.0) or 0.0),
        }
        if context.get("atr") is not None:
            trade_metrics["entry_atr"] = float(context["atr"])
        opened_at = getattr(position, "opened_at", None)
        if isinstance(opened_at, datetime):
            trade_metrics["duration_minutes"] = round(
                max(0.0, (datetime.now(timezone.utc) - opened_at).total_seconds() / 60.0),
                2,
            )

        self.rag_memory.record_trade_outcome(
            symbol=self.symbol,
            direction=position.side,
            setup=setup_name,
            feature_vector=feature_vector,
            pnl_usd=float(total_pnl),
            timestamp=datetime.now(timezone.utc).isoformat(),
            risk_usd=float(context.get("risk_usd", context.get("potential_loss")) or 0.0),
            session=str(fusion.get("session") or ""),
            regime=str(fusion.get("regime") or ""),
            trade_metrics=trade_metrics,
        )
        _trace_store = None
        try:
            _pos_id = str(getattr(position, "entry_order_id", "") or "").strip()
            if _pos_id:
                from backend.v3.prospective_trace import ProspectiveTraceStore

                _trace_store = ProspectiveTraceStore(db_path="data/prospective_trace.db")
                trace = _trace_store.get_by_position_id(_pos_id)
                if trace is not None:
                    _cl_price = float(getattr(position, "close_price", 0.0) or getattr(position, "entry_price", 1.0) or 1.0)
                    # El callback final recibe quantity=0. Descontar las salidas ya trazadas.
                    _cl_vol = (trace.entry_fill_volume or trace.volume_lots) - sum(
                        leg.volume for leg in trace.deals if leg.entry_type in {"OUT", "OUT_BY"}
                    )
                    _trace_store.record_close(
                        position_id=_pos_id,
                        close_deal_id=f"close-{_pos_id}",
                        close_price=_cl_price if _cl_price > 0 else 1.0,
                        closed_volume=_cl_vol,
                        close_reason=str(trade_metrics.get("close_reason") or "CLOSED"),
                        gross_pnl_usd=float(total_pnl),
                        mfe_usd=getattr(position, "favorable_peak_pnl_usd", None),
                        mae_usd=getattr(position, "mae_usd", None),
                    )
        except Exception as _exc:
            self.logger.warning("ProspectiveTraceStore record_close error (%s): %s", self.symbol, _exc)
        finally:
            if _trace_store is not None:
                try:
                    _trace_store.close()
                except Exception:
                    pass
        self.setup_circuit_breaker.record_outcome(
            symbol=self.symbol,
            setup=setup_name,
            direction=position.side,
            won=float(total_pnl) > 0.0,
            pnl_usd=float(total_pnl),
        )
        try:
            entry_session = str(fusion.get("session") or "")
            close_session = ""
            try:
                close_session = str(
                    self.market_strategy.get_session_info(datetime.now(timezone.utc)).current_session or ""
                )
            except Exception:
                pass
            self.session_stats.record(
                entry_session or close_session or "UNKNOWN",
                won=float(total_pnl) > 0.0,
                pnl=float(total_pnl),
            )
            entry_hour_dt = getattr(position, "opened_at", None)
            if isinstance(entry_hour_dt, str):
                try:
                    entry_hour_dt = datetime.fromisoformat(entry_hour_dt.replace("Z", "+00:00"))
                except ValueError:
                    entry_hour_dt = None
            if not isinstance(entry_hour_dt, datetime):
                entry_hour_dt = None
            hour_src = (entry_hour_dt or datetime.now(timezone.utc))
            if hour_src.tzinfo is None:
                hour_src = hour_src.replace(tzinfo=timezone.utc)
            close_hour_key = hour_src.astimezone(timezone.utc).strftime("UTC_%H")
            self.session_stats.record(
                close_hour_key,
                won=float(total_pnl) > 0.0,
                pnl=float(total_pnl),
            )
        except Exception as _exc:
            self.logger.warning("session_stats record error (%s): %s", self.symbol, _exc)
        if float(total_pnl) < 0.0:
            # Cooldown direccional anti-ametralladora de 90 segundos para no reentrar en la misma dirección
            self.directional_cooldown_until[position.side.upper()] = datetime.now(timezone.utc) + timedelta(seconds=90)
            self.logger.warning(
                "🛡️ Cooldown direccional activado en %s para %s por 90s tras Stop Loss (PnL: %.2f USD)",
                self.symbol,
                position.side.upper(),
                float(total_pnl),
            )

    def _manage_swing_position(
        self,
        position: Position,
        row: pd.Series,
        market_context: dict[str, Any],
    ) -> None:
        """Gestión swing HTF: SL/TP estructural amplio + trailing por múltiplos de R.

        No usa breakeven/trailing/profit-lock de scalps: protege por niveles
        de R (1R, 2R, trailing a 1R del pico) y sale si el sesgo H4 se invierte.
        """
        price = float(row["close"])
        entry = float(position.entry_price)
        short = str(position.side).upper() == "SHORT"
        sign = -1 if short else 1
        better = min if short else max
        risk = _swing_initial_risk(position)
        if risk <= 0:
            return

        prev_sl = float(position.stop_loss_price or 0.0)
        position.highest_price = better(
            float(getattr(position, "highest_price", 0.0) or entry), price
        )
        peak_fav = sign * (position.highest_price - entry)
        peak_r = peak_fav / risk

        # Salida por invalidación de tesis: el sesgo HTF se dio vuelta y el trade
        # aún no alcanzó 2R (si ya va largo, el trailing/TP se encargan).
        # swing_h1 usa H1 como timeframe de tesis: el sesgo H4 no la invalida.
        is_h1_swing = "swing_h1" in (
            f"{getattr(position, 'setup_name', '') or ''} {getattr(position, 'entry_reason', '') or ''}"
        )
        bias_against = bool(
            (not short and (
                market_context.get("trend_4h_bearish")
                or str(market_context.get("trend_4h", "")).upper() == "BEARISH"
            ))
            or (short and (
                market_context.get("trend_4h_aligned")
                or str(market_context.get("trend_4h", "")).upper() == "BULLISH"
            ))
        )
        if is_h1_swing:
            # swing_h1: la tesis es H1; se invalida solo si H1 gira en contra.
            bias_against = bool(
                (not short and (
                    market_context.get("trend_1h_bearish")
                    or str(market_context.get("trend_1h", "")).upper() == "BEARISH"
                ))
                or (short and (
                    market_context.get("trend_1h_aligned")
                    or str(market_context.get("trend_1h", "")).upper() == "BULLISH"
                ))
            )
        if bias_against and peak_r < 2.0:
            self.executor.close_position_quantity(
                position, price, position.quantity,
                "swing_htf_bias_flip", self.state,
                account_lock=self.runtime.lock,
            )
            return

        # Ratchet de protección por múltiplos de R (solo endurece el SL).
        target_sl = prev_sl
        if peak_r >= 3.0:
            candidate = entry + sign * max(peak_fav - 1.0 * risk, 0.5 * risk)
        elif peak_r >= 2.0:
            candidate = entry + sign * 1.0 * risk
        elif peak_r >= 1.0:
            candidate = entry + sign * 0.3 * risk
        else:
            candidate = 0.0
        if candidate > 0:
            target_sl = better(prev_sl, candidate) if prev_sl > 0 else candidate

        if target_sl != prev_sl:
            try:
                updated = self.client.modify_position_stops(
                    position.entry_order_id, position.symbol,
                    target_sl, float(position.take_profit_price or 0.0),
                )
                if updated is False:
                    raise RuntimeError("MT5 aplazó la actualización de SL swing")
                position.stop_loss_price = target_sl
            except Exception as exc:
                self.logger.warning("SL swing no actualizado en %s: %s", self.symbol, exc)

        # Escala de ganancias: a +1.5R actual asegurar ~50% del trade y dejar
        # correr el resto con el SL ya protegido por el ratchet de R.
        # Idempotente: la marca se confirma por reducción efectiva de volumen
        # (close_position_quantity muta position.quantity sólo si ejecutó).
        # Si el broker no ejecutó nada, la marca se revierte y se reintenta.
        cur_r = sign * (price - entry) / risk
        # Auto-sanación: si la marca de parcial existe pero el volumen nunca se
        # redujo (crash entre marca y cierre), el flag es huérfano → reset.
        init_qty = float(getattr(position, "initial_quantity", 0.0) or 0.0)
        if (
            position.ladder_step == 1
            and init_qty > 0
            and position.quantity >= init_qty * 0.95
        ):
            position.ladder_step = 0
        if (
            cur_r >= 1.5
            and position.ladder_step == 0
            and position.quantity >= 0.02
            and self._swing_partial_already_recorded(position)
        ):
            # El parcial ya quedó registrado en trades aunque la marca local se perdió.
            position.ladder_step = 1
        if cur_r >= 1.5 and position.ladder_step == 0 and position.quantity >= 0.02:
            partial_qty = round(position.quantity * 0.5, 4)
            be_price = float(position.stop_loss_price or 0.0)
            if be_price <= 0:
                be_price = entry
            pre_qty = float(position.quantity or 0.0)
            position.ladder_step = 1
            self.storage.upsert_position(position)
            try:
                self.executor.close_position_quantity(
                    position, price, partial_qty,
                    "partial_tp_ladder_swing_1", self.state,
                    partial_breakeven_price=be_price,
                    account_lock=self.runtime.lock,
                )
            except Exception:
                post_qty_exc = float(getattr(position, "quantity", 0.0) or 0.0)
                if post_qty_exc < pre_qty - 1e-12:
                    raise  # el volumen sí bajó: el cierre se ejecutó, marca válida
                # El broker pudo ejecutar aunque el estado local no lo refleje:
                # consultar posiciones en vivo (no la caché) y validar por ticket.
                remote_qty: float | None = None
                try:
                    ticket = str(position.entry_order_id or "")
                    remote_positions = self.client.fetch_positions([self.symbol])
                    match = next(
                        (p for p in remote_positions
                         if str(p.get("id", "")) == ticket),
                        None,
                    )
                    if match is not None:
                        remote_qty = abs(float(match.get("contracts", 0.0) or 0.0))
                except Exception:
                    remote_qty = None  # sin verificación
                if remote_qty is not None and remote_qty >= pre_qty * 0.9:
                    # Verificado: el broker NO ejecutó el cierre → liberar la marca.
                    position.ladder_step = 0
                    self.storage.upsert_position(position)
                # Si remote_qty es None (sin verificación) o menor al 90% (ejecutó),
                # se conserva la marca: la auto-sanación la corregirá si procede.
                raise
            post_qty = float(getattr(position, "quantity", 0.0) or 0.0)
            if post_qty >= pre_qty - 1e-12:
                position.ladder_step = 0
            else:
                # Normaliza a 1: el ejecutor puede haber incrementado el contador.
                position.ladder_step = 1
            if post_qty > 1e-12:
                self.storage.upsert_position(position)
            return

        position.breakeven_armed = peak_r >= 1.0
        self.storage.upsert_position(position)

    def _swing_partial_already_recorded(self, position: Position) -> bool:
        """True si ya existe un cierre parcial swing registrado para la posición."""
        try:
            lookup = getattr(self.storage, "has_close_trade_reason", None)
            if not callable(lookup):
                return False
            return bool(lookup(
                self.account.name, self.symbol, str(position.entry_order_id or ""),
                "partial_tp_ladder_swing%", mode=self.app_config.trading_mode,
            ))
        except Exception:
            return False

    def _restore_untracked_exchange_position(
        self,
        row: pd.Series,
        exchange_position: dict[str, Any] | None = None,
    ) -> Position | None:
        target_pos = (
            exchange_position
            if exchange_position is not None
            else getattr(self, "latest_exchange_position", None)
        )
        return restore_untracked_exchange_position(
            symbol=self.symbol,
            account_name=self.account.name,
            trading_mode=self.app_config.trading_mode,
            exchange_position=target_pos,
            client=self.client,
            storage=self.storage,
            row=row,
            logger=self.logger,
        )

    def _restore_untracked_exchange_positions(
        self,
        row: pd.Series,
        tracked_positions: list[Position] | None = None,
    ) -> list[Position]:
        tracked = tracked_positions or []
        tracked_order_ids = {str(p.entry_order_id) for p in tracked if p.entry_order_id}
        restored_positions: list[Position] = []
        exchange_positions = getattr(self, "latest_exchange_positions", [])
        for ex_pos in exchange_positions:
            pos_id = str(ex_pos.get("id", ""))
            if not pos_id or pos_id not in tracked_order_ids:
                restored = self._restore_untracked_exchange_position(row, exchange_position=ex_pos)
                if restored:
                    restored_positions.append(restored)
                    if restored.entry_order_id:
                        tracked_order_ids.add(str(restored.entry_order_id))
        return restored_positions

    def _reconcile_exchange_position(
        self,
        position: Position,
        current_price: float,
    ) -> Position | None:
        matching_exchange = None
        exchange_positions = getattr(self, "latest_exchange_positions", [])
        if position.entry_order_id:
            for p in exchange_positions:
                if str(p.get("id")) == str(position.entry_order_id):
                    matching_exchange = p
                    break
        return reconcile_exchange_position(
            position=position,
            exchange_position=matching_exchange,
            trading_mode=self.app_config.trading_mode,
            close_price=current_price,
            storage=self.storage,
            state=self.state,
            executor=self.executor,
            logger=self.logger,
        )

    def _manage_open_position(
        self, position: Position, row: pd.Series,
        closed_frame: pd.DataFrame | None = None,
        market_context: dict[str, Any] | None = None,
    ) -> None:
        management_row = row.copy()
        if self.automatic_llm.enabled:
            self.automatic_llm.evaluate(
                "exit", str(position.entry_order_id),
                review_context(self.symbol, row, market_context or {}, position.side, position=position),
                float(row["close"]),
            )
        try:
            ticker = self.client.fetch_ticker(position.symbol)
            bid = float(ticker.get("bid") or row["close"])
            ask = float(ticker.get("ask") or row["close"])
            management_row["spread_price"] = max(0.0, ask - bid)
            management_row["close"] = bid if position.side == "LONG" else ask
        except Exception as exc:
            self.logger.warning("No se pudo obtener tick para gestionar %s: %s", position.symbol, exc)
            management_row["spread_price"] = 0.0

        # 0. Invalidation check for institutional positions before full SL is hit
        closed_candle = closed_frame.iloc[-1] if (closed_frame is not None and not closed_frame.empty) else None
        is_invalidated, inv_reason = self.setup_tracker.check_position_invalidation(
            position,
            float(management_row["close"]),
            candle=closed_candle,
        )
        if is_invalidated:
            self.logger.info("Cierre protector institucional en %s: %s", self.symbol, inv_reason)
            self.executor.close_position_quantity(
                position,
                float(management_row["close"]),
                position.quantity,
                f"institutional_invalidation:{inv_reason}",
                self.state,
                account_lock=self.runtime.lock,
            )
            setup_id = getattr(position, "institutional_setup_id", None)
            if setup_id:
                self.setup_tracker.mark_invalidated(setup_id, inv_reason)
            return

        entry_reason = getattr(position, "entry_reason", "")
        if _is_swing_position(position):
            self._manage_swing_position(position, management_row, market_context or {})
            return
        if entry_reason and "grid" in str(entry_reason):
            grid_exit = self.grid_strategy.evaluate_exit(position, float(management_row["close"]))
            if grid_exit["close"]:
                self.executor.close_position_quantity(
                    position,
                    float(management_row["close"]),
                    position.quantity,
                    grid_exit["reason"],
                    self.state,
                    account_lock=self.runtime.lock,
                )
                return

        if hasattr(self, "market_strategy") and self.market_strategy:
            should_close_mkt, mkt_reason, mkt_price = self.market_strategy.evaluate_exit(
                position,
                float(management_row["close"]),
                closed_candle if self.market_strategy.category == MarketCategory.CRYPTO else management_row,
                dict(self.market_context_cache),
            )
            if should_close_mkt:
                self.executor.close_position_quantity(
                    position,
                    float(mkt_price or management_row["close"]),
                    position.quantity,
                    mkt_reason,
                    self.state,
                    account_lock=self.runtime.lock,
                )
                return

        # Time-stop de estancados: si la posición lleva demasiado tiempo en
        # pérdida sin recuperación, salir antes de aguantar hasta el SL lleno.
        if self.app_config.strategy.value_for_symbol(
            self.symbol, "stagnant_exit_enabled", 0.0
        ):
            try:
                from backend.services.trader_helpers import parse_pos_time
                opened_dt = parse_pos_time(getattr(position, "opened_at", None))
                age_min = (
                    (datetime.now(timezone.utc) - opened_dt).total_seconds() / 60.0
                    if opened_dt is not None else 0.0
                )
                max_age = float(self.app_config.strategy.value_for_symbol(
                    self.symbol, "stagnant_exit_minutes", 45.0
                ) or 45.0)
                adverse_r_limit = float(self.app_config.strategy.value_for_symbol(
                    self.symbol, "stagnant_exit_max_adverse_r", -0.3
                ) or -0.3)
                entry_p = float(position.entry_price or 0.0)
                sl_p = float(position.stop_loss_price or 0.0)
                cur_p = float(management_row["close"])
                risk = abs(entry_p - sl_p)
                if risk > 0 and entry_p > 0:
                    sign = -1.0 if str(position.side).upper() == "SHORT" else 1.0
                    adverse_r = sign * (cur_p - entry_p) / risk
                    if age_min >= max_age and adverse_r <= adverse_r_limit:
                        self.logger.info(
                            "Time-stop estancado en %s %s: %.0fmin, R_adverse=%.2f",
                            self.symbol, position.side, age_min, adverse_r,
                        )
                        self.executor.close_position_quantity(
                            position, cur_p, position.quantity,
                            "stagnant_time_stop", self.state,
                            account_lock=self.runtime.lock,
                        )
                        return
            except Exception as exc:
                self.logger.debug("stagnant_exit check falló en %s: %s", self.symbol, exc)

        previous_sl = position.stop_loss_price
        previous_tp = position.take_profit_price
        previous_trailing = position.trailing_stop_price
        previous_breakeven = position.breakeven_armed
        previous_profit_lock = position.profit_lock_armed
        jpy_usd_rate = 0.0
        if "JPY" in str(getattr(position, "symbol", "")).upper() and hasattr(self.client, "get_last_price"):
            try:
                jpy_usd_rate = float(self.client.get_last_price("USDJPYm") or 0.0)
            except Exception:
                jpy_usd_rate = 0.0
        evaluation = self.strategy.evaluate_position(position, management_row, jpy_usd_rate=jpy_usd_rate)
        if (
            not evaluation["should_close"]
            and self.app_config.strategy.value_for_symbol(self.symbol, "structure_exit_enabled", 0.0)
            and self.app_config.timeframe == "1m"
            and closed_frame is not None
        ):
            structure_review = evaluate_structure_exit(position, closed_frame, market_context or {})
            review_key = (position.entry_order_id, str(closed_frame.iloc[-1]["timestamp"])) if not closed_frame.empty else None
            if review_key != getattr(self, "_last_structure_review_key", None):
                self.logger.info("Gestión estructural %s %s: %s", self.symbol, position.side, structure_review["detail"])
                self._last_structure_review_key = review_key
            if structure_review["should_close"]:
                evaluation = structure_review
        if not evaluation["should_close"] and (
            position.stop_loss_price != previous_sl
            or position.take_profit_price != previous_tp
        ):
            try:
                updated = self.client.modify_position_stops(
                    position.entry_order_id,
                    position.symbol,
                    position.stop_loss_price,
                    position.take_profit_price,
                )
                if updated is False:
                    raise RuntimeError("MT5 aplazó la actualización de SL/TP")
                if position.breakeven_armed and not previous_breakeven and getattr(self, "notifier", None) is not None:
                    try:
                        self.notifier.send_lines(
                            f"🛡️ Break-Even activado | {self.symbol} ({position.side})",
                            f"SL={position.stop_loss_price:.5f} | Ticket={position.entry_order_id}",
                        )
                    except Exception as notify_exc:
                        self.logger.warning("Error notificando Break-Even para %s: %s", self.symbol, notify_exc)
            except Exception as exc:
                position.stop_loss_price = previous_sl
                position.take_profit_price = previous_tp
                position.trailing_stop_price = previous_trailing
                position.breakeven_armed = previous_breakeven
                position.profit_lock_armed = previous_profit_lock
                self.logger.warning("Aviso SL/TP en MT5 para %s: %s", self.symbol, exc)
        partial_breakeven_price = evaluation.get("partial_breakeven_price")
        if partial_breakeven_price is None:
            self.storage.upsert_position(position)
        if evaluation["should_close"]:
            close_options = (
                {"partial_breakeven_price": float(partial_breakeven_price)}
                if partial_breakeven_price is not None else {}
            )
            self.executor.close_position_quantity(
                position, float(management_row["close"]), float(evaluation["quantity"]),
                str(evaluation["reason"]), self.state, **close_options,
                account_lock=self.runtime.lock,
            )
            if getattr(self, "notifier", None) is not None:
                close_kind = "Cierre total" if position.quantity <= 1e-12 else "Cierre parcial"
                try:
                    self.notifier.send_lines(
                        f"📌 {close_kind} | {self.symbol} ({position.side})",
                        f"Qty={float(evaluation['quantity']):.2f} | Motivo={evaluation['reason']} | Ticket={position.entry_order_id}",
                    )
                except Exception as notify_exc:
                    self.logger.warning("Error notificando cierre para %s: %s", self.symbol, notify_exc)
            setup_id = getattr(position, "institutional_setup_id", None)
            if setup_id and position.quantity <= 1e-12:
                self.setup_tracker.mark_closed(setup_id, outcome=str(evaluation["reason"]))
