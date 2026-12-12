"""Storage trades mixin: trades, snapshots, auditoría y ledger de papel."""

from __future__ import annotations

import json
from typing import Any


class TradeStorageMixin:
    def save_price(self, account_name: str, symbol: str, row: Any) -> None:
        self._execute_write(
            """
            INSERT INTO prices (account_name, symbol, timestamp, close, volume, rsi, macd)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                account_name,
                symbol,
                row["timestamp"].isoformat(),
                float(row["close"]),
                float(row["volume"]),
                float(row["rsi_14"]),
                float(row["macd"]),
            ),
        )

    def save_trade(
        self,
        account_name: str,
        symbol: str,
        side: str,
        quantity: float,
        price: float,
        reason: str | None,
        mode: str,
        order_id: str | None = None,
        context_json: str | None = None,
        pnl: float = 0.0,
        position_id: str | None = None,
        parent_ticket: str | None = None,
        deal_id: str | None = None,
    ) -> None:
        self._execute_write(
            """
            INSERT INTO trades (account_name, symbol, side, quantity, price, reason, mode, order_id, position_id, parent_ticket, deal_id, context_json, pnl)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (account_name, symbol, side, quantity, price, reason, mode, order_id, position_id, parent_ticket, deal_id, context_json, pnl),
        )

    @staticmethod
    def is_corrupted_trade_outlier(pnl: float, risk_usd: float = 0.0, max_abs_pnl_usd: float = 500.0) -> bool:
        """Detecta registros corruptos (ej. precio guardado como PnL de -$4,433.54) para cuarentena."""
        if abs(pnl) >= max_abs_pnl_usd:
            return True
        if risk_usd > 0 and abs(pnl) > 6.0 * risk_usd:
            return True
        return False

    @staticmethod
    def consolidate_partial_trades(trade_rows: list[dict]) -> list[dict]:
        """Consolida cierres parciales y finales por position_id / parent_ticket (fallback order_id)."""
        groups: dict[str, dict] = {}
        ordered: list[dict] = []
        for row in trade_rows:
            pid = str(row.get("position_id") or row.get("parent_ticket") or "").strip()
            key = f"{row.get('symbol','')}:{row.get('side','')}:{pid}" if pid else f"row:{row.get('id', len(ordered))}"
            pnl_val = float(row.get("pnl", 0.0) or 0.0)
            if key not in groups:
                entry = {
                    "position_id": pid or None,
                    "symbol": row.get("symbol"),
                    "side": row.get("side"),
                    "pnl": pnl_val,
                    "legs": 1,
                    "reasons": [row.get("reason")],
                }
                groups[key] = entry
                ordered.append(entry)
            else:
                groups[key]["pnl"] += pnl_val
                groups[key]["legs"] += 1
                groups[key]["reasons"].append(row.get("reason"))
        return ordered

    def save_account_snapshot(
        self,
        account_name: str,
        mode: str,
        symbol: str,
        close_price: float,
        paper_balance_usdt: float,
        paper_xrp_balance: float,
        estimated_equity: float,
        open_position: bool,
        note: str | None = None,
    ) -> None:
        self._execute_write(
            """
            INSERT INTO account_snapshots (
                account_name, mode, symbol, close_price, paper_balance_usdt,
                paper_xrp_balance, estimated_equity, open_position, note
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                account_name,
                mode,
                symbol,
                close_price,
                paper_balance_usdt,
                paper_xrp_balance,
                estimated_equity,
                int(open_position),
                note,
            ),
        )

    def get_latest_account_snapshot(self, account_name: str) -> dict[str, Any] | None:
        row = self._fetchone(
            """
            SELECT * FROM account_snapshots
            WHERE account_name = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (account_name,),
        )
        return dict(row) if row else None

    def save_audit_event(
        self,
        account_name: str,
        symbol: str,
        approved: bool,
        decision_score: float,
        confidence: str,
        leverage: float,
        spread_pct: float,
        slippage_pct: float,
        close_price: float,
        volume_ratio: float,
        atr_pct: float,
        rsi: float,
        macd: float,
        historical_return: float,
        historical_positive_ratio: float,
        reason: str,
    ) -> None:
        self._execute_write(
            """
            INSERT INTO audit_events (
                account_name, symbol, approved, decision_score, confidence, leverage,
                spread_pct, slippage_pct, close_price, volume_ratio, atr_pct, rsi, macd,
                historical_return, historical_positive_ratio, reason
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                account_name,
                symbol,
                int(approved),
                decision_score,
                confidence,
                leverage,
                spread_pct,
                slippage_pct,
                close_price,
                volume_ratio,
                atr_pct,
                rsi,
                macd,
                historical_return,
                historical_positive_ratio,
                reason,
            ),
        )

    def get_recent_audit_events(self, limit: int = 50, symbol: str | None = None) -> list[dict[str, Any]]:
        if symbol:
            rows = self._fetchall(
                "SELECT * FROM audit_events WHERE symbol = ? ORDER BY id DESC LIMIT ?",
                (symbol, limit),
            )
        else:
            rows = self._fetchall(
                "SELECT * FROM audit_events ORDER BY id DESC LIMIT ?",
                (limit,),
            )
        return [dict(r) for r in rows]

    def get_recent_trades(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._fetchall("SELECT * FROM trades ORDER BY id DESC LIMIT ?", (limit,))
        trades = [dict(r) for r in rows]
        adjustments = self._fetchall(
            "SELECT * FROM paper_balance_adjustments ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        for raw in adjustments:
            row = dict(raw)
            trades.append({
                "id": -int(row["id"]),
                "record_type": "balance_adjustment",
                "account_name": row["account_name"],
                "symbol": "USD",
                "side": "BALANCE_ADJUSTMENT",
                "quantity": 0.0,
                "price": 0.0,
                "reason": row["reason"],
                "mode": "paper",
                "order_id": None,
                "context_json": None,
                "pnl": 0.0,
                "amount_usdt": float(row["amount_usdt"]),
                "created_at": row["created_at"],
            })
        trades.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return trades[:max(0, int(limit))]

    def save_paper_balance_adjustment(
        self,
        account_name: str,
        amount_usdt: float,
        reason: str,
        reference: str,
    ) -> None:
        """Registra un movimiento de capital PAPER idempotente y auditable."""
        self._execute_write(
            """
            INSERT INTO paper_balance_adjustments (account_name, amount_usdt, reason, reference)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(account_name, reference) DO NOTHING
            """,
            (account_name, float(amount_usdt), reason, reference),
        )

    def get_latest_close_trade(self, account_name: str, symbol: str, *, mode: str | None = None) -> dict[str, Any] | None:
        mode_filter = " AND mode = ?" if mode is not None else ""
        mode_params = (mode,) if mode is not None else ()
        row = self._fetchone(
            f"""
            SELECT * FROM trades
            WHERE account_name = ? AND symbol = ? AND side LIKE ?{mode_filter}
            ORDER BY id DESC
            LIMIT 1
            """,
            (account_name, symbol, "CLOSE_%", *mode_params),
        )
        return dict(row) if row else None

    def get_entry_trade_for_order(
        self, account_name: str, symbol: str, order_id: str, mode: str | None = None,
    ) -> dict[str, Any] | None:
        """Última operación de entrada asociada a un ticket/orden (para recuperar setup)."""
        oid = str(order_id or "")
        if not oid:
            return None
        mode_filter = " AND mode = ?" if mode is not None else ""
        mode_params = (mode,) if mode is not None else ()
        row = self._fetchone(
            f"""
            SELECT reason, context_json, quantity, created_at FROM trades
            WHERE account_name = ? AND symbol = ? AND side NOT LIKE ?
              AND (position_id = ? OR order_id = ? OR parent_ticket = ? OR deal_id = ?)
              {mode_filter}
            ORDER BY id DESC
            LIMIT 1
            """,
            (account_name, symbol, "CLOSE_%", oid, oid, oid, oid, *mode_params),
        )
        return dict(row) if row else None

    def has_close_trade_reason(
        self, account_name: str, symbol: str, order_id: str,
        reason_like: str, mode: str | None = None,
    ) -> bool:
        """True si existe un trade de cierre con reason LIKE reason_like para la posición."""
        oid = str(order_id or "")
        if not oid:
            return False
        mode_filter = " AND mode = ?" if mode is not None else ""
        mode_params = (mode,) if mode is not None else ()
        row = self._fetchone(
            f"""
            SELECT 1 AS found FROM trades
            WHERE account_name = ? AND symbol = ? AND side LIKE ?
              AND reason LIKE ?
              AND (position_id = ? OR parent_ticket = ? OR deal_id = ?)
              {mode_filter}
            LIMIT 1
            """,
            (account_name, symbol, "CLOSE_%", reason_like, oid, oid, oid, *mode_params),
        )
        return row is not None

    def get_symbol_daily_close_pnl(
        self, account_name: str, symbol: str, mode: str | None = None,
    ) -> float:
        """PnL realizado del día para un símbolo (solo cierres)."""
        date_predicate = (
            "created_at::date = CURRENT_DATE"
            if self.is_postgres
            else "date(created_at) = date('now')"
        )
        mode_filter = " AND mode = ?" if mode is not None else ""
        mode_params = (mode,) if mode is not None else ()
        row = self._fetchone(
            f"""
            SELECT COALESCE(SUM(pnl), 0) AS total
            FROM trades
            WHERE account_name = ? AND symbol = ? AND side LIKE ?
              AND {date_predicate}{mode_filter}
            """,
            (account_name, symbol, "CLOSE_%", *mode_params),
        )
        if row is None:
            return 0.0
        try:
            return float(row["total"] or 0.0)
        except (TypeError, KeyError, IndexError):
            return float(row[0] or 0.0)

    def get_paper_account_ledger(self, account_name: str) -> dict[str, float]:
        """Reconstruye el efectivo paper desde operaciones, sin snapshots por símbolo."""
        rows = self._fetchall(
            """
            SELECT side, pnl, context_json
            FROM trades
            WHERE account_name = ? AND mode = 'paper'
            ORDER BY id ASC
            """,
            (account_name,),
        )
        close_pnl = 0.0
        entry_fees = 0.0
        balance_adjustments = self._fetchone(
            "SELECT COALESCE(SUM(amount_usdt), 0) AS total "
            "FROM paper_balance_adjustments WHERE account_name = ?",
            (account_name,),
        )
        for raw_row in rows:
            row = dict(raw_row)
            try:
                context = json.loads(str(row.get("context_json") or "{}"))
            except (TypeError, ValueError, json.JSONDecodeError):
                context = {}
            if context.get("invalidated") is True:
                continue
            side = str(row.get("side") or "")
            if side.startswith("CLOSE_"):
                close_pnl += float(row.get("pnl") or 0.0)
                continue
            entry_fees += float(context.get("open_fee") or 0.0)
        return {
            "close_pnl": close_pnl,
            "entry_fees": entry_fees,
            "balance_adjustments": float(balance_adjustments["total"] or 0.0),
        }

    def invalidate_trade(self, trade_id: int, reason: str) -> None:
        """Excluye una operación mal conciliada de estadísticas, conservándola para auditoría."""
        row = self._fetchone(
            "SELECT context_json FROM trades WHERE id = ?",
            (int(trade_id),),
        )
        if row is None:
            raise ValueError(f"No existe la operación {trade_id}.")
        try:
            context = json.loads(str(row["context_json"] or "{}"))
        except (TypeError, ValueError, json.JSONDecodeError):
            context = {}
        context["invalidated"] = True
        context["invalidation_reason"] = str(reason).strip() or "invalidada"
        self._execute_write(
            "UPDATE trades SET context_json = ? WHERE id = ?",
            (json.dumps(context, ensure_ascii=False, separators=(",", ":")), int(trade_id)),
        )

    def get_trades_today(self, account_name: str) -> list[dict[str, Any]]:
        date_predicate = (
            "CAST(created_at AS DATE) = CURRENT_DATE"
            if self.is_postgres
            else "date(created_at) = date('now')"
        )
        rows = self._fetchall(
            f"""
            SELECT * FROM trades
            WHERE account_name = ? AND {date_predicate}
            ORDER BY id DESC
            """,
            (account_name,),
        )
        return [dict(r) for r in rows]

    @staticmethod
    def _is_trade_invalidated(trade: dict[str, Any]) -> bool:
        try:
            context = json.loads(str(trade.get("context_json") or "{}"))
        except (TypeError, ValueError, json.JSONDecodeError):
            return False
        return context.get("invalidated") is True

    def get_valid_trades_today(self, account_name: str, mode: str | None = None) -> list[dict[str, Any]]:
        """Daily trades eligible for PAPER statistics; keep invalidated rows for audit."""
        return [
            trade
            for trade in self.get_trades_today(account_name)
            if not self._is_trade_invalidated(trade)
            and (mode is None or trade.get("mode") == mode)
        ]

    def get_paper_daily_stats(self, account_name: str, mode: str = "paper") -> dict[str, float | int]:
        trades = self.get_valid_trades_today(account_name, mode=mode)
        entries = 0
        closes = 0
        realized_pnl = 0.0
        entry_fees = 0.0
        running_pnl = 0.0
        peak_realized_pnl = 0.0
        for trade in reversed(trades):
            try:
                context = json.loads(str(trade.get("context_json") or "{}"))
            except (TypeError, ValueError, json.JSONDecodeError):
                context = {}
            side = str(trade.get("side") or "")
            if side.startswith("CLOSE_"):
                closes += 1
                trade_pnl = float(trade.get("pnl") or 0.0)
                realized_pnl += trade_pnl
                running_pnl += trade_pnl
                peak_realized_pnl = max(peak_realized_pnl, running_pnl)
                continue
            entries += 1
            open_fee = float(context.get("open_fee") or 0.0)
            entry_fees += open_fee
            running_pnl -= open_fee
            peak_realized_pnl = max(peak_realized_pnl, running_pnl)
        return {
            "entries": entries,
            "closes": closes,
            "realized_pnl": realized_pnl - entry_fees,
            "entry_fees": entry_fees,
            "peak_realized_pnl": peak_realized_pnl,
        }
