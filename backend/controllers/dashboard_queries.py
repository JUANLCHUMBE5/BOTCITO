"""Read-only dashboard queries, independent of the HTTP framework."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from backend.controllers.bot_controller import BotController

from backend.config.config import AppConfig
from backend.risk.risk import calculate_position_metrics
from backend.services.mt5_notion_sync import classify_symbol_family, sanitize_text
from backend.storage.storage import Storage


class DashboardQueries:
    def __init__(
        self, config: AppConfig, storage: Storage, traders: list[Any], controller: BotController | None = None,
    ) -> None:
        self._config = config
        self._storage = storage
        self._traders = traders
        self._controller = controller

    def _trader(self, symbol: str) -> Any | None:
        return next((item for item in self._traders if item.symbol == symbol), None)

    def symbols(self) -> dict[str, Any]:
        return {"symbols": self._config.symbols, "exchange": self._config.exchange}

    def _get_live_quote(self, trader: Any, symbol: str) -> dict[str, Any]:
        """Obtiene un tick ejecutable de MT5 sin mezclarlo con la vela de análisis."""
        try:
            ticker = trader.client.fetch_ticker(symbol)
            bid = float(ticker.get("bid") or 0.0)
            ask = float(ticker.get("ask") or 0.0)
            last = float(ticker.get("last") or ((bid + ask) / 2 if bid and ask else 0.0))
            if bid <= 0 or ask <= 0 or ask < bid or last <= 0:
                raise ValueError("tick bid/ask inválido")

            timestamp_ms = int(ticker.get("timestamp_ms") or 0)
            age_seconds = (
                max(0.0, (time.time() * 1000 - timestamp_ms) / 1000)
                if timestamp_ms > 0
                else None
            )
            return {
                "connected": True,
                "bid": bid,
                "ask": ask,
                "last": last,
                "spread": ask - bid,
                "timestamp_ms": timestamp_ms,
                "age_seconds": age_seconds,
            }
        except Exception as exc:
            logging.getLogger(__name__).debug(
                "No se pudo obtener tick vivo de %s: %s", symbol, exc
            )
            return {
                "connected": False,
                "bid": 0.0,
                "ask": 0.0,
                "last": 0.0,
                "spread": 0.0,
                "timestamp_ms": 0,
                "age_seconds": None,
            }

    def status(self) -> dict[str, Any]:
        controller = self._controller or (self._traders[0].controller if self._traders else BotController(initially_paused=True))
        positions_list = []
        total_balance = 0.0
        total_equity = 0.0
        seen_accounts: set[str] = set()
        account_unrealized: dict[str, float] = {}
        connection_states: list[bool] = []
        tick_ages: list[float] = []

        for trader in self._traders:
            account_name = trader.account.name
            if account_name not in seen_accounts:
                seen_accounts.add(account_name)
                total_balance += trader.state.wallet_total_usdt
                total_equity += trader.state.wallet_total_usdt
            with trader.snapshot_lock:
                snap = dict(trader.latest_snapshot)
            quote = self._get_live_quote(trader, trader.symbol)
            execution_enabled = self._config.strategy.execution_enabled_for_symbol(
                trader.symbol
            )
            if execution_enabled:
                connection_states.append(bool(quote["connected"]))
                if quote["age_seconds"] is not None:
                    tick_ages.append(float(quote["age_seconds"]))
            if hasattr(self._storage, "get_open_positions_for_symbol"):
                open_positions = self._storage.get_open_positions_for_symbol(trader.account.name, trader.symbol)
            else:
                pos = self._storage.get_open_position(trader.account.name, trader.symbol)
                open_positions = [pos] if pos else []

            for pos in open_positions:
                if not pos or pos.mode != self._config.trading_mode:
                    continue
                if quote["connected"]:
                    current_price = float(quote["bid"] if pos.side == "LONG" else quote["ask"])
                else:
                    current_price = float(snap.get("price", pos.entry_price))
                contract_size = trader.client.get_contract_size(pos.symbol)
                margin_used, cost_usd, _, pnl, pnl_pct = calculate_position_metrics(
                    current_price,
                    pos,
                    contract_size,
                )
                if pos.account_name not in account_unrealized:
                    account_unrealized[pos.account_name] = 0.0
                account_unrealized[pos.account_name] += pnl
                # Protección Lifecycle
                trailing_is_protecting_profit = (
                    pos.trailing_stop_price > 0
                    and (
                        (pos.side == "LONG" and pos.stop_loss_price > pos.entry_price)
                        or (pos.side == "SHORT" and pos.stop_loss_price < pos.entry_price)
                    )
                )
                if trailing_is_protecting_profit:
                    protection_state = "Trailing Activo 🎯"
                elif pos.breakeven_armed:
                    protection_state = "Break-Even Protegido 🛡️"
                elif (pos.side == "LONG" and current_price > pos.entry_price) or (pos.side == "SHORT" and current_price < pos.entry_price):
                    protection_state = "Esperando Break-Even ⏳"
                else:
                    protection_state = "Stop Loss Inicial 🛑"

                # Riesgo monetario
                sl_distance = abs(current_price - pos.stop_loss_price) if pos.stop_loss_price > 0 else 0.0
                sl_distance_pct = (sl_distance / current_price * 100) if current_price > 0 else 0.0
                max_loss_usd = sl_distance * pos.quantity * contract_size
                if "JPY" in pos.symbol.upper() and current_price > 0:
                    max_loss_usd /= current_price
                account_risk_pct = (max_loss_usd / max(total_balance, 0.01) * 100) if total_balance > 0 else 0.0
                setup_name = getattr(pos, "setup_name", None)
                if not setup_name and str(pos.entry_order_id or "").startswith("paper-experiment:"):
                    setup_name = str(pos.entry_order_id).split(":", 1)[1]
                if not setup_name and pos.symbol:
                    try:
                        recent_t = self._storage.get_recent_trades(limit=20)
                        for t in recent_t:
                            if t.get("symbol") == pos.symbol and t.get("side") == pos.side:
                                r_str = str(t.get("reason") or "")
                                if "experiment_entry:" in r_str:
                                    setup_name = r_str.split("experiment_entry:", 1)[1]
                                    break
                                ctx_s = t.get("context_json")
                                if ctx_s:
                                    ctx = json.loads(ctx_s) if isinstance(ctx_s, str) else ctx_s
                                    s = ctx.get("experiment_setup") or ctx.get("setup") or ctx.get("signal_fusion", {}).get("primary_setup")
                                    if s:
                                        setup_name = s
                                        break
                    except Exception:
                        pass
                setup_name = setup_name or "normal_unclassified"
                entry_reason = getattr(pos, "entry_reason", None) or f"Entrada clasificada como {setup_name}"

                positions_list.append({
                    "account": pos.account_name,
                    "symbol": pos.symbol,
                    "side": pos.side,
                    "quantity": pos.quantity,
                    "entry_price": pos.entry_price,
                    "current_price": current_price,
                    "bid": quote["bid"] or None,
                    "ask": quote["ask"] or None,
                    "spread": quote["spread"] or None,
                    "tick_timestamp_ms": quote["timestamp_ms"] or None,
                    "tick_age_seconds": quote["age_seconds"],
                    "margin_used": round(margin_used, 2),
                    "leverage": round(pos.leverage, 1),
                    "account_leverage": self._config.exchange_leverage,
                    "sl": pos.stop_loss_price,
                    "tp": pos.take_profit_price,
                    "trailing_sl": pos.trailing_stop_price,
                    "pnl": round(pnl, 2),
                    "pnl_pct": round(pnl_pct, 2),
                    "opened_at": pos.opened_at,
                    "setup_name": setup_name,
                    "entry_reason": entry_reason,
                    "protection_state": protection_state,
                    "max_loss_usd": round(max_loss_usd, 2),
                    "sl_distance": round(sl_distance, 2),
                    "sl_distance_pct": round(sl_distance_pct, 2),
                    "account_risk_pct": round(account_risk_pct, 1),
                })
        total_equity += sum(account_unrealized.values())

        trades_today = self._storage.get_valid_trades_today(self._traders[0].account.name if self._traders else "default", mode=self._config.trading_mode)
        today_pnl = 0.0
        for trade in trades_today:
            side = str(trade.get("side") or "")
            if side.startswith("CLOSE_") or side == "RECONCILE_CLOSE":
                today_pnl += float(trade.get("pnl") or 0.0)
            elif side in {"LONG", "SHORT"}:
                try:
                    context = json.loads(str(trade.get("context_json") or "{}"))
                except (TypeError, ValueError, json.JSONDecodeError):
                    context = {}
                open_fee = context.get("open_fee")
                if open_fee is None:
                    fee_rate = self._config.strategy.value_for_symbol(
                        str(trade.get("symbol") or ""),
                        "open_fee_rate",
                        self._config.strategy.open_fee_rate,
                    )
                    open_fee = float(context.get("trade_cost") or 0.0) * fee_rate
                today_pnl -= float(open_fee or 0.0)
        closing_trades = [
            t for t in trades_today
            if str(t["side"]).startswith("CLOSE_") or str(t["side"]) == "RECONCILE_CLOSE"
        ]
        wins = [t for t in closing_trades if float(t["pnl"]) > 0]
        losses = [t for t in closing_trades if float(t["pnl"]) <= 0]
        win_rate = (len(wins) / len(closing_trades) * 100) if closing_trades else 0.0

        data = {
            "exchange": self._config.exchange,
            "mode": self._config.trading_mode,
            "paused": controller.is_paused(),
            "profile": controller.get_profile(),
            "strategy_mode": controller.get_strategy_mode(),
            "capital_fraction": controller.get_capital_fraction(),
            "min_entry_score": self._config.strategy.min_entry_score,
            "max_daily_entries": self._config.strategy.max_daily_entries,
            "daily_profit_target_usd": self._config.strategy.daily_profit_target_usd,
            "daily_loss_limit_usd": self._config.strategy.circuit_breaker_daily_loss_usd,
            "execution_symbols": [
                symbol
                for symbol in self._config.symbols
                if self._config.strategy.execution_enabled_for_symbol(symbol)
            ],
            "history_weight": controller.get_history_weight(),
            "experiment_mode": self._config.experiment.enabled,
            "experiment_setups": self._config.experiment.enabled_setups,
            "symbols": self._config.symbols,
            "total_balance": round(total_balance, 2),
            "total_equity": round(total_equity, 2),
            "today_pnl": round(today_pnl, 2),
            "today_trades_count": len(closing_trades),
            "wins_count": len(wins),
            "losses_count": len(losses),
            "win_rate": round(win_rate, 2),
            "display_currency": self._config.display_currency,
            "quote_rate": self._config.quote_to_display_rate,
            "open_positions": positions_list,
            "mt5_connected": bool(connection_states) and all(connection_states),
            "last_tick_age_seconds": round(max(tick_ages), 2) if tick_ages else None,
        }
        return data

    def market(self, symbol: str) -> dict[str, Any] | None:
        trader = self._trader(symbol)
        if not trader:
            return None

        with trader.snapshot_lock:
            snap = dict(trader.latest_snapshot)

        analysis_price = float(snap.get("price") or 0.0)
        quote = self._get_live_quote(trader, symbol)
        snap["analysis_price"] = analysis_price
        snap["price"] = quote["last"] if quote["connected"] else analysis_price
        snap["bid"] = quote["bid"] or None
        snap["ask"] = quote["ask"] or None
        snap["spread"] = quote["spread"] or None
        snap["tick_timestamp_ms"] = quote["timestamp_ms"] or None
        snap["last_tick_age_seconds"] = quote["age_seconds"]
        snap["live_price"] = bool(quote["connected"])

        # Exponer setups institucionales y niveles en /api/market
        if hasattr(trader, "setup_tracker"):
            snap["institutional_setups"] = trader.setup_tracker.get_active_setups_snapshot()
            snap["institutional_levels"] = trader.setup_tracker.get_active_levels()
            snap["institutional_summary"] = trader.setup_tracker.get_summary()

        return {
            "symbol": symbol,
            "snapshot": snap,
            "timeframe": self._config.timeframe,
            "poll_interval": self._config.poll_interval_seconds,
        }

    def active_setups(self, symbol: str) -> dict[str, Any] | None:
        if str(symbol).lower() == "all":
            all_setups: list[dict[str, Any]] = []
            levels_by_symbol: dict[str, Any] = {}
            for t in self._traders:
                if hasattr(t, "setup_tracker"):
                    all_setups.extend(t.setup_tracker.get_active_setups_snapshot())
                    levels_by_symbol[t.symbol] = t.setup_tracker.get_active_levels()
            return {
                "symbol": "ALL",
                "count": len(all_setups),
                "setups": all_setups,
                "levels_by_symbol": levels_by_symbol,
            }

        trader = self._trader(symbol)
        if not trader:
            return None

        active_setups: list[dict[str, Any]] = []
        active_levels: dict[str, Any] = {}
        summary: dict[str, Any] = {}

        if hasattr(trader, "setup_tracker"):
            active_setups = trader.setup_tracker.get_active_setups_snapshot()
            active_levels = trader.setup_tracker.get_active_levels()
            summary = trader.setup_tracker.get_summary()

        return {
            "symbol": symbol,
            "count": len(active_setups),
            "setups": active_setups,
            "levels": active_levels,
            "summary": summary,
        }

    def ai_evaluation(self, symbol: str) -> dict[str, Any] | None:
        trader = self._trader(symbol)
        if not trader:
            return None

        with trader.snapshot_lock:
            decision = dict(trader.latest_ai_decision)
            snap = dict(trader.latest_snapshot)

        return {
            "symbol": symbol,
            "decision": decision,
            "snapshot": snap,
            "automatic_llm": trader.automatic_llm.status() if hasattr(trader, "automatic_llm") else None,
            "market_news": (
                trader.market_news_advisor.status() if getattr(trader, "market_news_advisor", None) else None
            ),
        }

    def candles(
        self, symbol: str, timeframe: str | None = None, *, include_current: bool = True, limit: int = 75,
    ) -> dict[str, Any]:
        candles = []
        tf = (timeframe or "1m").lower()

        trader = self._trader(symbol)
        if trader and self._config.mt5.enabled:
            try:
                rates = trader.client.fetch_ohlcv(
                    symbol,
                    tf,
                    limit=limit,
                    include_current=include_current,
                )
                candles = [
                    {
                        "time": int(rate[0] / 1000),
                        "open": float(rate[1]),
                        "high": float(rate[2]),
                        "low": float(rate[3]),
                        "close": float(rate[4]),
                        "volume": float(rate[5]),
                    }
                    for rate in rates
                ]
            except Exception as e:
                logging.getLogger(__name__).warning("Error consultando velas multi-TF MT5: %s", e)

        if include_current and not candles and trader and tf == self._config.timeframe.lower():
            with trader.snapshot_lock:
                candles = list(trader.latest_candles)
                    
        return {"symbol": symbol, "timeframe": tf, "candles": candles}

    def audit(self, symbol: str | None, limit: int) -> dict[str, Any]:
        events = self._storage.get_recent_audit_events(limit=limit, symbol=symbol)
        return {"symbol": symbol, "audit_events": events, "count": len(events)}

    def trades(self, limit: int) -> dict[str, Any]:
        return {"trades": self._storage.get_recent_trades(limit=limit)}

    def experiments(self, account: str | None) -> dict[str, Any]:
        selected_account = account or (self._traders[0].account.name if self._traders else None)
        return {"enabled": self._config.experiment.enabled, "paper_only": True, "leaderboard": self._storage.get_experiment_leaderboard(selected_account)}

    def monitoring_summary(self, account: str | None = None, audit_limit: int = 100) -> dict[str, Any]:
        """Return consolidated read-only monitoring & Champion/Shadow telemetry."""
        status_data = self.status()
        open_positions = list(status_data.get("open_positions") or [])

        floating_pnl = round(sum(float(p.get("pnl") or 0.0) for p in open_positions), 2)
        realized_pnl = float(status_data.get("today_pnl") or 0.0)
        total_balance = float(status_data.get("total_balance") or 0.0)
        total_equity = float(status_data.get("total_equity") or 0.0)
        total_margin = round(sum(float(p.get("margin_used") or 0.0) for p in open_positions), 2)

        # MFE / Giveback across open positions
        total_mfe = 0.0
        total_giveback = 0.0
        position_excursions: list[dict[str, Any]] = []
        family_exposure: dict[str, dict[str, Any]] = {}

        for trader in self._traders:
            if hasattr(self._storage, "get_open_positions_for_symbol"):
                raw_positions = self._storage.get_open_positions_for_symbol(trader.account.name, trader.symbol)
            else:
                single = self._storage.get_open_position(trader.account.name, trader.symbol)
                raw_positions = [single] if single else []

            quote = self._get_live_quote(trader, trader.symbol)
            with trader.snapshot_lock:
                snap = dict(trader.latest_snapshot)

            for pos in raw_positions:
                if not pos or pos.mode != self._config.trading_mode:
                    continue
                current_price = (
                    float(quote["bid"] if pos.side == "LONG" else quote["ask"])
                    if quote["connected"]
                    else float(snap.get("price", pos.entry_price))
                )
                contract_size = trader.client.get_contract_size(pos.symbol)
                margin_used, _, _, pnl, _ = calculate_position_metrics(current_price, pos, contract_size)
                peak_pnl = max(float(getattr(pos, "favorable_peak_pnl_usd", 0.0) or 0.0), pnl, 0.0)
                giveback_usd = max(0.0, peak_pnl - pnl) if peak_pnl > 0 else 0.0
                giveback_pct = (giveback_usd / peak_pnl * 100.0) if peak_pnl > 0 else 0.0
                total_mfe += peak_pnl
                total_giveback += giveback_usd
                position_excursions.append({
                    "symbol": pos.symbol,
                    "side": pos.side,
                    "pnl_usd": round(pnl, 2),
                    "mfe_usd": round(peak_pnl, 2),
                    "giveback_usd": round(giveback_usd, 2),
                    "giveback_pct": round(giveback_pct, 2),
                })

                family = classify_symbol_family(pos.symbol)
                bucket = family_exposure.setdefault(
                    family,
                    {
                        "positions_count": 0,
                        "symbols": [],
                        "net_floating_usd": 0.0,
                        "gross_margin_usd": 0.0,
                        "sides": [],
                    },
                )
                bucket["positions_count"] += 1
                if pos.symbol not in bucket["symbols"]:
                    bucket["symbols"].append(pos.symbol)
                bucket["net_floating_usd"] = round(bucket["net_floating_usd"] + pnl, 2)
                bucket["gross_margin_usd"] = round(bucket["gross_margin_usd"] + margin_used, 2)
                bucket["sides"].append(pos.side)

        total_giveback_pct = (total_giveback / total_mfe * 100.0) if total_mfe > 0 else 0.0

        # Audit events -> Vetos & Operational Errors (sanitized)
        audit_events = self._storage.get_recent_audit_events(limit=max(1, min(500, audit_limit)))
        veto_keywords = ("veto", "block", "reject", "skip", "cooldown", "circuit_breaker")
        error_keywords = ("error", "fail", "exception", "critical", "disconnect", "timeout")
        veto_reasons: dict[str, int] = {}
        recent_vetos: list[dict[str, Any]] = []
        recent_errors: list[dict[str, Any]] = []

        for evt in audit_events:
            ev_type = str(evt.get("event_type") or evt.get("type") or "").lower()
            reason = str(evt.get("reason") or evt.get("message") or evt.get("detail") or "")
            combined = f"{ev_type} {reason}".lower()
            if any(kw in combined for kw in veto_keywords):
                key = sanitize_text(reason or ev_type)[:80] or "unknown_veto"
                veto_reasons[key] = veto_reasons.get(key, 0) + 1
                if len(recent_vetos) < 20:
                    recent_vetos.append({
                        "symbol": evt.get("symbol"),
                        "event_type": sanitize_text(ev_type),
                        "reason": sanitize_text(reason),
                        "created_at": evt.get("created_at"),
                    })
            if any(kw in combined for kw in error_keywords):
                if len(recent_errors) < 20:
                    recent_errors.append({
                        "symbol": evt.get("symbol"),
                        "event_type": sanitize_text(ev_type),
                        "message": sanitize_text(reason),
                        "created_at": evt.get("created_at"),
                    })

        # Opportunities & Workers
        opportunities: list[dict[str, Any]] = []
        workers: list[dict[str, Any]] = []
        for trader in self._traders:
            with trader.snapshot_lock:
                snap = dict(trader.latest_snapshot)
                ai_dec = dict(getattr(trader, "latest_ai_decision", {}) or {})
            quote = self._get_live_quote(trader, trader.symbol)
            setups = (
                trader.setup_tracker.get_active_setups_snapshot()
                if hasattr(trader, "setup_tracker")
                else []
            )
            for item in setups:
                opportunities.append({"symbol": trader.symbol, **item})
            if not setups and ai_dec.get("action") in {"BUY", "SELL", "LONG", "SHORT"}:
                opportunities.append({
                    "symbol": trader.symbol,
                    "action": ai_dec.get("action"),
                    "score": ai_dec.get("score") or snap.get("score"),
                    "reason": sanitize_text(str(ai_dec.get("reason") or "")),
                })

            thread_obj = getattr(trader, "thread", None) or getattr(trader, "_thread", None)
            last_err = getattr(trader, "last_error", None)
            if last_err:
                recent_errors.append({
                    "symbol": trader.symbol,
                    "event_type": "worker_error",
                    "message": sanitize_text(str(last_err)),
                    "created_at": None,
                })
            workers.append({
                "symbol": trader.symbol,
                "account": trader.account.name,
                "execution_enabled": self._config.strategy.execution_enabled_for_symbol(trader.symbol),
                "paused": bool(status_data.get("paused")),
                "mt5_connected": bool(quote["connected"]),
                "tick_age_seconds": quote["age_seconds"],
                "thread_alive": bool(thread_obj.is_alive()) if thread_obj is not None and hasattr(thread_obj, "is_alive") else None,
                "consecutive_failures": int(getattr(trader, "consecutive_failures", 0) or 0),
                "last_error": sanitize_text(str(last_err)) if last_err else None,
            })

        # Champion vs Shadow comparison
        selected_account = account or (self._traders[0].account.name if self._traders else None)
        raw_leaderboard = self._storage.get_experiment_leaderboard(selected_account) or []
        leaderboard = [
            {
                k: (sanitize_text(v) if isinstance(v, str) else v)
                for k, v in row.items()
                if k in {"setup", "experiment_setup", "symbol", "trades", "wins", "losses", "win_rate", "total_pnl", "pnl", "avg_pnl", "profit_factor"}
            }
            for row in raw_leaderboard
        ]
        shadow_total_pnl = round(sum(float(row.get("total_pnl") or row.get("pnl") or 0.0) for row in leaderboard), 2)
        best_shadow = max(
            leaderboard,
            key=lambda row: float(row.get("total_pnl") or row.get("pnl") or 0.0),
            default=None,
        )
        champion_net = round(realized_pnl + floating_pnl, 2)

        return {
            "read_only": True,
            "mode": self._config.trading_mode,
            "account": {
                "balance": round(total_balance, 2),
                "equity": round(total_equity, 2),
                "floating_pnl_usd": floating_pnl,
                "realized_pnl_today_usd": round(realized_pnl, 2),
                "net_session_profit_usd": champion_net,
                "margin_used_usd": total_margin,
            },
            "excursion": {
                "total_mfe_usd": round(total_mfe, 2),
                "total_giveback_usd": round(total_giveback, 2),
                "giveback_pct": round(total_giveback_pct, 2),
                "positions": position_excursions,
            },
            "family_exposure": family_exposure,
            "vetos": {
                "total_recent": sum(veto_reasons.values()),
                "by_reason": veto_reasons,
                "recent": recent_vetos,
            },
            "opportunities": {
                "count": len(opportunities),
                "items": opportunities,
            },
            "workers": workers,
            "errors": {
                "count": len(recent_errors),
                "recent": recent_errors,
            },
            "champion_vs_shadow": {
                "champion": {
                    "realized_pnl_usd": round(realized_pnl, 2),
                    "floating_pnl_usd": floating_pnl,
                    "net_pnl_usd": champion_net,
                    "trades_count": int(status_data.get("today_trades_count") or 0),
                    "wins_count": int(status_data.get("wins_count") or 0),
                    "losses_count": int(status_data.get("losses_count") or 0),
                    "win_rate": float(status_data.get("win_rate") or 0.0),
                },
                "shadow": {
                    "enabled": bool(self._config.experiment.enabled),
                    "paper_only": True,
                    "setups_count": len(leaderboard),
                    "total_pnl_usd": shadow_total_pnl,
                    "best_setup": best_shadow,
                    "leaderboard": leaderboard,
                },
                "delta_shadow_minus_champion_usd": round(shadow_total_pnl - champion_net, 2),
            },
            "v3": self._load_v3_telemetry(),
        }

    def _load_v3_telemetry(self) -> dict[str, Any]:
        """Read-only loader for V3.0 live telemetry and Notion sync status."""
        import json as _json
        from pathlib import Path as _Path

        v3_data: dict[str, Any] = {"active": False, "orders_sent_by_v3": 0, "positions_modified_by_v3": 0}
        v3_path = _Path("data/v3_live_telemetry.json")
        if v3_path.exists():
            try:
                loaded = _json.loads(v3_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    v3_data = loaded
            except Exception:
                pass
        sync_status: dict[str, Any] = {"available": False}
        sync_path = _Path("data/mt5_notion_sync_state.json")
        if sync_path.exists():
            try:
                s_loaded = _json.loads(sync_path.read_text(encoding="utf-8"))
                if isinstance(s_loaded, dict):
                    sync_status = {
                        "available": True,
                        "last_sync_utc": s_loaded.get("last_sync_utc"),
                        "status": sanitize_text(str(s_loaded.get("status") or "ok")),
                    }
            except Exception:
                pass
        v3_data["notion_sync"] = sync_status
        return v3_data

