from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


class StateRestoreMixin:
    """Reconstrucción del estado contable y de deduplicación al iniciar."""

    def _restore_consumed_confirmation_keys(self) -> None:
        """Conserva la deduplicacion aun cuando el proceso se reinicia."""
        if not hasattr(self.storage, "get_recent_trades"):
            return
        try:
            trades = self.storage.get_recent_trades(limit=500)
        except Exception:
            self.logger.debug("No se pudieron restaurar eventos HTF consumidos")
            return
        for trade in trades:
            if trade.get("account_name") != self.account.name:
                continue
            if trade.get("symbol") != self.symbol:
                continue
            if str(trade.get("side") or "").startswith("CLOSE_"):
                continue
            try:
                context = json.loads(str(trade.get("context_json") or "{}"))
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            fusion = context.get("signal_fusion") or {}
            key = str(fusion.get("confirmation_event_key") or "")
            if key:
                self.consumed_confirmation_keys.add(key)

    def _restore_state_from_storage(self) -> None:
        with self.runtime.lock:
            if self.runtime.restored:
                return
            self._restore_shared_state_from_storage()
            self.runtime.restored = True

    def _restore_shared_state_from_storage(self) -> None:
        self._restore_symbol_reentry_blocks()
        snapshot = self.storage.get_latest_account_snapshot(self.account.name)
        positions = self._open_positions()

        if self.app_config.trading_mode == "paper":
            # PAPER no permanece protegido mientras el proceso está apagado. No
            # reconstruir posiciones antiguas contra precios actuales ni inventar PnL.
            for position in positions:
                self.storage.close_position(
                    self.account.name,
                    position.symbol,
                    position.entry_order_id,
                    mode=position.mode,
                )
                self.logger.warning(
                    "Posición PAPER antigua cerrada administrativamente al iniciar: %s (%s); sin PnL sintético.",
                    position.symbol,
                    position.entry_order_id,
                )
            positions = []
            ledger = self.storage.get_paper_account_ledger(self.account.name)
            daily_stats = self.storage.get_paper_daily_stats(self.account.name)
            wallet_total = round(
                max(
                    0.0,
                    self.account.paper_balance_usdt
                    + float(ledger["close_pnl"])
                    - float(ledger["entry_fees"])
                    + float(ledger.get("balance_adjustments", 0.0)),
                ),
                2,
            )
            reserved = sum(
                p.margin_used_usdt if p.margin_used_usdt > 0 else p.cost_usdt
                for p in positions
            )
            self.state.wallet_total_usdt = wallet_total
            self.state.paper_balance_usdt = max(0.0, wallet_total - reserved)
            self.state.paper_xrp_balance = sum(
                p.quantity if p.side == "LONG" else -p.quantity for p in positions
            )
            self.state.daily_realized_pnl = float(daily_stats["realized_pnl"])
            self.state.daily_start_equity = round(
                max(0.0, wallet_total - self.state.daily_realized_pnl), 2
            )
            self.state.current_day = self._trading_day()
            cb_state = self.storage.get_circuit_breaker_state(self.account.name)
            self.state.circuit_breaker_triggered = bool(
                cb_state
                and cb_state["triggered"]
                and cb_state["triggered_date"] == self._trading_day().isoformat()
            )
            return

        snapshot_is_current = False
        if snapshot is not None and str(snapshot.get("mode", "")) == self.app_config.trading_mode:
            try:
                created_at = datetime.fromisoformat(str(snapshot["created_at"]).replace("Z", "+00:00"))
                if created_at.tzinfo is None:
                    created_at = created_at.replace(tzinfo=timezone.utc)
                local_tz = ZoneInfo(self.app_config.analysis_timezone)
                snapshot_is_current = created_at.astimezone(local_tz).date() == self._trading_day()
            except (KeyError, TypeError, ValueError):
                snapshot_is_current = False

        if snapshot_is_current:
            self.state.paper_balance_usdt = float(snapshot["paper_balance_usdt"])
            self.state.paper_xrp_balance = float(snapshot["paper_xrp_balance"])
            self.state.daily_start_equity = float(snapshot["estimated_equity"])
            self.state.wallet_total_usdt = float(snapshot["estimated_equity"])

        today_key = self._trading_day().isoformat()
        cb_state = self.storage.get_circuit_breaker_state(self.account.name)
        if (
            self.app_config.strategy.circuit_breaker_daily_loss_pct > 0
            and cb_state
            and cb_state["triggered"]
            and cb_state["triggered_date"] == today_key
        ):
            self.state.circuit_breaker_triggered = True
            self.state.current_day = self._trading_day()
        else:
            self.state.circuit_breaker_triggered = False

        if not positions:
            return

        reconstructed_fee = sum(
            p.cost_usdt
            * self.app_config.strategy.value_for_symbol(
                p.symbol,
                "open_fee_rate",
                self.app_config.strategy.open_fee_rate,
            )
            for p in positions
        )
        reserved = sum(
            p.margin_used_usdt if p.margin_used_usdt > 0 else p.cost_usdt
            for p in positions
        )
        reconstructed_free = max(0.0, self.account.paper_balance_usdt - reserved - reconstructed_fee)
        self.state.wallet_total_usdt = max(
            self.state.wallet_total_usdt,
            reconstructed_free + reserved,
        )
        if abs(self.state.paper_xrp_balance) <= 1e-12:
            self.state.paper_xrp_balance = sum(
                p.quantity if p.side == "LONG" else -p.quantity for p in positions
            )
        if not snapshot_is_current or not bool(snapshot.get("open_position")):
            self.state.paper_balance_usdt = reconstructed_free

    def _restore_symbol_reentry_blocks(self) -> None:
        now_utc = datetime.now(timezone.utc)
        for symbol in self.app_config.symbols:
            latest_close = self.storage.get_latest_close_trade(self.account.name, symbol, mode=self.app_config.trading_mode)
            if not latest_close or not latest_close.get("created_at"):
                continue
            cooldown_key = (
                "loss_reentry_cooldown_minutes"
                if float(latest_close.get("pnl") or 0.0) < 0
                else "reentry_cooldown_minutes"
            )
            default_cd = (
                getattr(self.app_config.strategy, "loss_reentry_cooldown_minutes", 5.0)
                if cooldown_key == "loss_reentry_cooldown_minutes"
                else getattr(self.app_config.strategy, "reentry_cooldown_minutes", 2.0)
            )
            cooldown_minutes = self.app_config.strategy.value_for_symbol(
                symbol,
                cooldown_key,
                default_cd or 5.0,
            )
            if cooldown_minutes <= 0:
                continue
            try:
                closed_at = datetime.fromisoformat(
                    str(latest_close["created_at"]).replace("Z", "+00:00")
                )
                if closed_at.tzinfo is None:
                    assumed_tz = (
                        ZoneInfo(self.app_config.analysis_timezone)
                        if self.storage.is_postgres
                        else timezone.utc
                    )
                    closed_at = closed_at.replace(tzinfo=assumed_tz)
                blocked_until = closed_at.astimezone(timezone.utc) + timedelta(
                    minutes=cooldown_minutes
                )
            except (TypeError, ValueError):
                continue
            if blocked_until > now_utc:
                self.state.symbol_block_until[symbol] = blocked_until
