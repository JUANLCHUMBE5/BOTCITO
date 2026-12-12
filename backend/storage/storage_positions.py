"""Storage positions mixin: CRUD de posiciones y conversión de filas."""

from __future__ import annotations

import time
from typing import Any

from backend.storage.models import Position


class PositionStorageMixin:
    def _row_to_position(self, row: Any) -> Position:
        r = dict(row) if not isinstance(row, dict) else row
        pos = Position(
            account_name=r["account_name"],
            symbol=r["symbol"],
            quantity=float(r["quantity"]),
            initial_quantity=float(r["initial_quantity"]),
            entry_price=float(r["entry_price"]),
            cost_usdt=float(r["cost_usdt"]),
            stop_loss_price=float(r["stop_loss_price"]),
            initial_stop_loss_price=float(r.get("initial_stop_loss_price") or 0.0),
            take_profit_price=float(r["take_profit_price"]),
            mode=r["mode"],
            side=r["side"],
            leverage=float(r["leverage"]),
            margin_used_usdt=float(r["margin_used_usdt"]),
            liquidation_price=float(r["liquidation_price"]),
            highest_price=float(r["highest_price"]),
            trailing_stop_price=float(r["trailing_stop_price"]),
            breakeven_armed=bool(r["breakeven_armed"]),
            favorable_peak_pnl_usd=float(r.get("favorable_peak_pnl_usd", 0.0) or 0.0),
            favorable_peak_at=r.get("favorable_peak_at"),
            profit_lock_armed=bool(r.get("profit_lock_armed", 0)),
            ladder_step=int(r["ladder_step"]),
            realized_pnl=float(r["realized_pnl"]),
            opened_at=r["opened_at"],
            last_funding_at=r["last_funding_at"],
            status=r["status"],
            entry_order_id=r["entry_order_id"],
            macro_aligned=bool(r.get("macro_aligned", 0)),
            setup_name=r.get("setup_name"),
            entry_reason=r.get("entry_reason"),
            institutional_setup_id=r.get("institutional_setup_id"),
            invalidation_price=float(r["invalidation_price"]) if r.get("invalidation_price") is not None else None,
        )
        if "id" in r and r["id"] is not None:
            pos.id = int(r["id"])
        return pos

    def upsert_position(self, position: Position) -> None:
        existing = None
        pos_id = getattr(position, "id", None)
        if pos_id:
            existing = self._fetchone(
                "SELECT id FROM positions WHERE id = ?",
                (pos_id,),
            )
        if not existing and position.entry_order_id:
            existing = self._fetchone(
                "SELECT id FROM positions WHERE account_name = ? AND entry_order_id = ? AND mode = ? ORDER BY id DESC LIMIT 1",
                (position.account_name, str(position.entry_order_id), position.mode),
            )
        if not existing and position.status == "OPEN" and not position.entry_order_id:
            existing = self._fetchone(
                "SELECT id FROM positions WHERE account_name = ? AND symbol = ? AND mode = ? AND status = 'OPEN' ORDER BY id DESC LIMIT 1",
                (position.account_name, position.symbol, position.mode),
            )

        if not existing and not position.entry_order_id:
            position.entry_order_id = f"pos_{position.symbol}_{position.side}_{int(time.time() * 1000)}"

        if existing:
            pos_id = existing["id"]
            position.id = pos_id
            self._execute_write(
                """
                UPDATE positions SET
                    symbol = ?,
                    quantity = ?,
                    initial_quantity = ?,
                    entry_price = ?,
                    cost_usdt = ?,
                    stop_loss_price = ?,
                    initial_stop_loss_price = ?,
                    take_profit_price = ?,
                    mode = ?,
                    side = ?,
                    leverage = ?,
                    margin_used_usdt = ?,
                    liquidation_price = ?,
                    highest_price = ?,
                    trailing_stop_price = ?,
                    breakeven_armed = ?,
                    favorable_peak_pnl_usd = ?,
                    favorable_peak_at = ?,
                    profit_lock_armed = ?,
                    ladder_step = ?,
                    realized_pnl = ?,
                    opened_at = ?,
                    last_funding_at = ?,
                    status = ?,
                    entry_order_id = ?,
                    macro_aligned = ?, setup_name = ?, entry_reason = ?,
                    institutional_setup_id = ?, invalidation_price = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    position.symbol,
                    position.quantity,
                    position.initial_quantity,
                    position.entry_price,
                    position.cost_usdt,
                    position.stop_loss_price,
                    position.initial_stop_loss_price,
                    position.take_profit_price,
                    position.mode,
                    position.side,
                    position.leverage,
                    position.margin_used_usdt,
                    position.liquidation_price,
                    position.highest_price,
                    position.trailing_stop_price,
                    int(position.breakeven_armed),
                    position.favorable_peak_pnl_usd,
                    position.favorable_peak_at,
                    int(position.profit_lock_armed),
                    position.ladder_step,
                    position.realized_pnl,
                    position.opened_at,
                    position.last_funding_at,
                    position.status,
                    position.entry_order_id,
                    int(position.macro_aligned),
                    position.setup_name,
                    position.entry_reason,
                    position.institutional_setup_id,
                    position.invalidation_price,
                    pos_id,
                ),
            )
        else:
            self._execute_write(
                """
                INSERT INTO positions (
                    account_name, symbol, quantity, initial_quantity, entry_price, cost_usdt, stop_loss_price, initial_stop_loss_price,
                    take_profit_price, mode, side, leverage, margin_used_usdt, liquidation_price,
                    highest_price, trailing_stop_price, breakeven_armed,
                    favorable_peak_pnl_usd, favorable_peak_at, profit_lock_armed, ladder_step,
                    realized_pnl, opened_at, last_funding_at, status, entry_order_id, macro_aligned, setup_name, entry_reason,
                    institutional_setup_id, invalidation_price, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (
                    position.account_name,
                    position.symbol,
                    position.quantity,
                    position.initial_quantity,
                    position.entry_price,
                    position.cost_usdt,
                    position.stop_loss_price,
                    position.initial_stop_loss_price,
                    position.take_profit_price,
                    position.mode,
                    position.side,
                    position.leverage,
                    position.margin_used_usdt,
                    position.liquidation_price,
                    position.highest_price,
                    position.trailing_stop_price,
                    int(position.breakeven_armed),
                    position.favorable_peak_pnl_usd,
                    position.favorable_peak_at,
                    int(position.profit_lock_armed),
                    position.ladder_step,
                    position.realized_pnl,
                    position.opened_at,
                    position.last_funding_at,
                    position.status,
                    position.entry_order_id,
                    int(position.macro_aligned),
                    position.setup_name,
                    position.entry_reason,
                    position.institutional_setup_id,
                    position.invalidation_price,
                ),
            )
            new_row = self._fetchone(
                "SELECT id FROM positions WHERE account_name = ? AND entry_order_id = ? AND mode = ? ORDER BY id DESC LIMIT 1",
                (position.account_name, str(position.entry_order_id), position.mode),
            )
            if new_row:
                position.id = new_row["id"]

    def get_open_position(self, account_name: str, symbol: str, entry_order_id: str | None = None) -> Position | None:
        if entry_order_id:
            row = self._fetchone(
                """
                SELECT id, account_name, symbol, quantity, initial_quantity, entry_price, cost_usdt, stop_loss_price, initial_stop_loss_price,
                       take_profit_price, mode, side, leverage, margin_used_usdt, liquidation_price,
                       highest_price, trailing_stop_price, breakeven_armed,
                       favorable_peak_pnl_usd, favorable_peak_at, profit_lock_armed, ladder_step,
                       realized_pnl, opened_at, last_funding_at, status, entry_order_id, macro_aligned,
                   setup_name, entry_reason, institutional_setup_id, invalidation_price
                FROM positions
                WHERE account_name = ? AND symbol = ? AND entry_order_id = ? AND status = 'OPEN'
                ORDER BY id DESC
                LIMIT 1
                """,
                (account_name, symbol, str(entry_order_id)),
            )
            return self._row_to_position(row) if row else None
        positions = self.get_open_positions_for_symbol(account_name, symbol)
        return positions[0] if positions else None

    def get_position(self, account_name: str, entry_order_id: str) -> Position | None:
        """Recupera una posición específica por su ticket / entry_order_id."""
        row = self._fetchone(
            """
            SELECT id, account_name, symbol, quantity, initial_quantity, entry_price, cost_usdt, stop_loss_price, initial_stop_loss_price,
                   take_profit_price, mode, side, leverage, margin_used_usdt, liquidation_price,
                   highest_price, trailing_stop_price, breakeven_armed,
                   favorable_peak_pnl_usd, favorable_peak_at, profit_lock_armed, ladder_step,
                   realized_pnl, opened_at, last_funding_at, status, entry_order_id, macro_aligned,
                   setup_name, entry_reason, institutional_setup_id, invalidation_price
            FROM positions
            WHERE account_name = ? AND entry_order_id = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (account_name, str(entry_order_id)),
        )
        return self._row_to_position(row) if row else None

    def get_open_positions_for_symbol(self, account_name: str, symbol: str) -> list[Position]:
        rows = self._fetchall(
            """
            SELECT id, account_name, symbol, quantity, initial_quantity, entry_price, cost_usdt, stop_loss_price, initial_stop_loss_price,
                   take_profit_price, mode, side, leverage, margin_used_usdt, liquidation_price,
                   highest_price, trailing_stop_price, breakeven_armed,
                   favorable_peak_pnl_usd, favorable_peak_at, profit_lock_armed, ladder_step,
                   realized_pnl, opened_at, last_funding_at, status, entry_order_id, macro_aligned,
                   setup_name, entry_reason, institutional_setup_id, invalidation_price
            FROM positions
            WHERE account_name = ? AND symbol = ? AND status = 'OPEN'
            ORDER BY opened_at ASC, id ASC
            """,
            (account_name, symbol),
        )
        return [self._row_to_position(r) for r in rows]

    def get_open_positions(self, account_name: str) -> list[Position]:
        rows = self._fetchall(
            """
            SELECT id, account_name, symbol, quantity, initial_quantity, entry_price, cost_usdt, stop_loss_price, initial_stop_loss_price,
                   take_profit_price, mode, side, leverage, margin_used_usdt, liquidation_price,
                   highest_price, trailing_stop_price, breakeven_armed,
                   favorable_peak_pnl_usd, favorable_peak_at, profit_lock_armed, ladder_step,
                   realized_pnl, opened_at, last_funding_at, status, entry_order_id, macro_aligned,
                   setup_name, entry_reason, institutional_setup_id, invalidation_price
            FROM positions
            WHERE account_name = ? AND status = 'OPEN'
            ORDER BY opened_at ASC, id ASC
            """,
            (account_name,),
        )
        return [self._row_to_position(r) for r in rows]

    def get_active_positions_count(self, account_name: str) -> int:
        row = self._fetchone(
            "SELECT COUNT(*) AS total FROM positions WHERE account_name = ? AND status = 'OPEN'",
            (account_name,),
        )
        return int(row["total"]) if row else 0

    def close_position(
        self, account_name: str, symbol: str, entry_order_id: str | None = None, *, mode: str | None = None,
    ) -> None:
        mode_filter = " AND mode = ?" if mode is not None else ""
        mode_params = (mode,) if mode is not None else ()
        if entry_order_id:
            self._execute_write(
                f"""
                UPDATE positions
                SET status = 'CLOSED', quantity = 0, cost_usdt = 0, margin_used_usdt = 0, updated_at = CURRENT_TIMESTAMP
                WHERE account_name = ? AND symbol = ? AND entry_order_id = ? AND status = 'OPEN'{mode_filter}
                """,
                (account_name, symbol, str(entry_order_id), *mode_params),
            )
        else:
            oldest = self._fetchone(
                f"""
                SELECT id FROM positions
                WHERE account_name = ? AND symbol = ? AND status = 'OPEN'{mode_filter}
                ORDER BY opened_at ASC, id ASC
                LIMIT 1
                """,
                (account_name, symbol, *mode_params),
            )
            if oldest:
                self._execute_write(
                    """
                    UPDATE positions
                    SET status = 'CLOSED', quantity = 0, cost_usdt = 0, margin_used_usdt = 0, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (oldest["id"],),
                )
