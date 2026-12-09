from __future__ import annotations

import logging
import json
from contextlib import closing, contextmanager
from pathlib import Path
import re
import sqlite3
import time
from typing import Any

try:
    import psycopg2
    from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
    from psycopg2.extras import RealDictCursor
    from psycopg2.pool import ThreadedConnectionPool
except ImportError:
    psycopg2 = None
    RealDictCursor = None
    ThreadedConnectionPool = None

from backend.config.config import DatabaseConfig
from backend.storage.db_schema import init_database_schema
from backend.storage.models import Position


class Storage:
    def __init__(self, db_path: Path, db_config: DatabaseConfig | None = None) -> None:
        self.db_path = db_path
        self.db_config = db_config
        self.is_postgres = False
        self._pg_pool: Any = None
        self.logger = logging.getLogger("Storage")
        self._initialize()

    def init_db(self) -> None:
        pass

    def _initialize(self) -> None:
        if self.db_config and self.db_config.engine == "postgres" and psycopg2 is None:
            if not self.db_config.fallback_to_sqlite:
                raise RuntimeError(
                    "PostgreSQL está configurado pero psycopg2 no está instalado."
                )
            self.logger.warning("psycopg2 no está instalado; usando SQLite por configuración.")

        if self.db_config and self.db_config.engine == "postgres" and psycopg2 is not None:
            try:
                self._init_postgres()
                self.is_postgres = True
                self.logger.info(
                    "Conexión a PostgreSQL EXITOSA (Host: %s:%d | DB: %s). Datos visibles en pgAdmin.",
                    self.db_config.host,
                    self.db_config.port,
                    self.db_config.database,
                )
                return
            except Exception as exc:
                if not self.db_config.fallback_to_sqlite:
                    raise RuntimeError(
                        f"No se pudo conectar a PostgreSQL: {exc}"
                    ) from exc
                self.logger.warning(
                    "No se pudo conectar a PostgreSQL (%s). Usando fallback local SQLite en %s.",
                    exc,
                    self.db_path,
                )

        # Fallback a SQLite
        self.is_postgres = False
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect_sqlite()) as conn:
            init_database_schema(conn, is_postgres=False)

    def _init_postgres(self) -> None:
        assert self.db_config is not None
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", self.db_config.database):
            raise ValueError("Nombre de base PostgreSQL inválido")
        # Intentar conectar a la base de datos objetivo o crearla
        try:
            conn = psycopg2.connect(
                host=self.db_config.host,
                port=self.db_config.port,
                user=self.db_config.user,
                password=self.db_config.password,
                dbname=self.db_config.database,
                connect_timeout=3,
            )
        except Exception:
            # Conectar a la base default 'postgres' para crear la BD 'trading_bot'
            admin_conn = psycopg2.connect(
                host=self.db_config.host,
                port=self.db_config.port,
                user=self.db_config.user,
                password=self.db_config.password,
                dbname="postgres",
                connect_timeout=3,
            )
            admin_conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
            cur = admin_conn.cursor()
            cur.execute(f"SELECT 1 FROM pg_database WHERE datname = '{self.db_config.database}'")
            if not cur.fetchone():
                cur.execute(f"CREATE DATABASE {self.db_config.database}")
            admin_conn.close()

            conn = psycopg2.connect(
                host=self.db_config.host,
                port=self.db_config.port,
                user=self.db_config.user,
                password=self.db_config.password,
                dbname=self.db_config.database,
                connect_timeout=3,
            )

        init_database_schema(conn, is_postgres=True)
        conn.close()

    def _connect_sqlite(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _get_pg_pool(self) -> Any:
        if self._pg_pool is None and ThreadedConnectionPool is not None and self.db_config is not None:
            self._pg_pool = ThreadedConnectionPool(
                minconn=4,
                maxconn=25,
                host=self.db_config.host,
                port=self.db_config.port,
                user=self.db_config.user,
                password=self.db_config.password,
                dbname=self.db_config.database,
            )
        return self._pg_pool

    @contextmanager
    def _pg_conn(self) -> Any:
        pool = self._get_pg_pool()
        if pool is not None:
            conn = pool.getconn()
            broken = False
            try:
                yield conn
            except Exception:
                broken = getattr(conn, "closed", 0) != 0
                try:
                    if not broken:
                        conn.rollback()
                except Exception:
                    broken = True
                raise
            finally:
                pool.putconn(conn, close=broken)
        else:
            conn = self._connect_pg()
            try:
                yield conn
            finally:
                conn.close()

    def _connect_pg(self) -> Any:
        assert self.db_config is not None
        conn = psycopg2.connect(
            host=self.db_config.host,
            port=self.db_config.port,
            user=self.db_config.user,
            password=self.db_config.password,
            dbname=self.db_config.database,
        )
        return conn

    def _execute_write(self, sql: str, params: tuple = ()) -> None:
        if self.is_postgres:
            pg_sql = sql.replace("?", "%s")
            with self._pg_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(pg_sql, params)
                conn.commit()
        else:
            with closing(self._connect_sqlite()) as conn:
                conn.execute(sql, params)
                conn.commit()

    def _fetchone(self, sql: str, params: tuple = ()) -> Any:
        if self.is_postgres:
            pg_sql = sql.replace("?", "%s")
            with self._pg_conn() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(pg_sql, params)
                    return cur.fetchone()
        else:
            with closing(self._connect_sqlite()) as conn:
                return conn.execute(sql, params).fetchone()

    def _fetchall(self, sql: str, params: tuple = ()) -> list[Any]:
        if self.is_postgres:
            pg_sql = sql.replace("?", "%s")
            with self._pg_conn() as conn:
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(pg_sql, params)
                    return cur.fetchall()
        else:
            with closing(self._connect_sqlite()) as conn:
                return conn.execute(sql, params).fetchall()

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

    def get_experiment_leaderboard(self, account_name: str | None = None) -> list[dict[str, Any]]:
        params: tuple[Any, ...] = ("CLOSE_%",)
        account_filter = ""
        if account_name:
            account_filter = "AND account_name = ?"
            params = (*params, account_name)
        rows = self._fetchall(
            f"""
            SELECT account_name, symbol, side, pnl, context_json, created_at
            FROM trades
            WHERE mode = 'paper'
              AND side LIKE ?
              AND context_json IS NOT NULL
              {account_filter}
            ORDER BY id DESC
            LIMIT 5000
            """,
            params,
        )
        grouped: dict[str, dict[str, Any]] = {}
        for raw_row in rows:
            row = dict(raw_row)
            try:
                context = json.loads(str(row.get("context_json") or "{}"))
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if context.get("invalidated") is True:
                continue
            setup = str(context.get("experiment_setup") or context.get("setup") or context.get("setup_name") or "").strip()
            if not setup:
                raw_reason = str(context.get("reason") or row.get("reason") or "")
                if "setup=" in raw_reason:
                    try:
                        setup = raw_reason.split("setup=")[1].split(";")[0].strip()
                    except Exception:
                        setup = ""
                if not setup:
                    setup = "MOMENTUM_PULLBACK"
            pnl = float(row.get("pnl") or 0.0)
            item = grouped.setdefault(setup, {
                "setup": setup,
                "trades": 0,
                "wins": 0,
                "losses": 0,
                "gross_profit": 0.0,
                "gross_loss": 0.0,
                "net_pnl": 0.0,
                "best_pnl": pnl,
                "worst_pnl": pnl,
                "symbols": set(),
            })
            item["trades"] += 1
            if pnl > 0:
                item["wins"] += 1
                item["gross_profit"] += pnl
            else:
                item["losses"] += 1
                item["gross_loss"] += abs(pnl)
            item["net_pnl"] += pnl
            item["best_pnl"] = max(float(item["best_pnl"]), pnl)
            item["worst_pnl"] = min(float(item["worst_pnl"]), pnl)
            item["symbols"].add(str(row.get("symbol") or ""))

        leaderboard: list[dict[str, Any]] = []
        for item in grouped.values():
            trades = int(item["trades"])
            wins = int(item["wins"])
            losses = int(item["losses"])
            gross_p = float(item["gross_profit"])
            gross_l = float(item["gross_loss"])
            pf = round(gross_p / gross_l, 2) if gross_l > 0 else (99.0 if gross_p > 0 else 0.0)
            leaderboard.append({
                "setup": item["setup"],
                "trades": trades,
                "wins": wins,
                "losses": losses,
                "win_rate": round(wins / trades * 100, 1) if trades else 0.0,
                "net_pnl": round(float(item["net_pnl"]), 2),
                "avg_pnl": round(float(item["net_pnl"]) / trades, 2) if trades else 0.0,
                "profit_factor": pf,
                "best_pnl": round(float(item["best_pnl"]), 2),
                "worst_pnl": round(float(item["worst_pnl"]), 2),
                "symbols": sorted(item["symbols"]),
            })
        return sorted(
            leaderboard,
            key=lambda item: (item["net_pnl"], item["win_rate"], item["trades"]),
            reverse=True,
        )

    def save_history_rows(
        self,
        source: str,
        interval: str,
        rows: list[tuple[str, float, float, float, float, float]],
    ) -> int:
        if not rows:
            return 0
        params = [
            (source, interval, timestamp, open_price, high, low, close, volume)
            for timestamp, open_price, high, low, close, volume in rows
        ]
        if self.is_postgres:
            conn = self._connect_pg()
            try:
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO xrp_market_history (
                            source, interval, timestamp, open, high, low, close, volume
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT(source, interval, timestamp) DO NOTHING
                        """,
                        params,
                    )
                    inserted = max(0, cur.rowcount)
                conn.commit()
                return inserted
            finally:
                conn.close()

        with closing(self._connect_sqlite()) as conn:
            before = conn.total_changes
            conn.executemany(
                """
                INSERT OR IGNORE INTO xrp_market_history (
                    source, interval, timestamp, open, high, low, close, volume
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                params,
            )
            inserted = conn.total_changes - before
            conn.commit()
            return inserted

    def get_hourly_history_context(self, hour: int) -> dict[str, float]:
        if self.is_postgres:
            hour_expression = "EXTRACT(HOUR FROM CAST(timestamp AS TIMESTAMP))"
        else:
            hour_expression = "CAST(strftime('%H', timestamp) AS INTEGER)"
        rows = self._fetchall(
            f"""
            SELECT {hour_expression} as h, close, open, high, low, volume
            FROM xrp_market_history
            WHERE interval = '1h' AND {hour_expression} = ?
            ORDER BY timestamp DESC
            LIMIT 100
            """,
            (hour,),
        )
        if not rows:
            return {
                "avg_hourly_return": 0.0,
                "positive_hour_ratio": 0.5,
                "avg_hourly_range_pct": 0.0,
                "avg_hourly_volume_30d": 0.0,
                "projected_hourly_volume_ratio": 0.0,
                "samples": 0.0,
            }

        returns = [
            (float(r["close"]) - float(r["open"])) / max(float(r["open"]), 1e-9)
            for r in rows
            if float(r["open"]) > 0
        ]
        if not returns:
            return {
                "avg_hourly_return": 0.0,
                "positive_hour_ratio": 0.5,
                "avg_hourly_range_pct": 0.0,
                "avg_hourly_volume_30d": 0.0,
                "projected_hourly_volume_ratio": 0.0,
                "samples": 0.0,
            }

        positives = sum(1 for r in returns if r > 0)
        ranges = [
            (float(r["high"]) - float(r["low"])) / max(float(r["open"]), 1e-9)
            for r in rows
            if float(r["open"]) > 0
        ]
        volumes = [float(r["volume"]) for r in rows]
        return {
            "avg_hourly_return": sum(returns) / len(returns),
            "positive_hour_ratio": positives / len(returns),
            "avg_hourly_range_pct": sum(ranges) / len(ranges) if ranges else 0.0,
            "avg_hourly_volume_30d": sum(volumes) / len(volumes) if volumes else 0.0,
            "projected_hourly_volume_ratio": 0.0,
            "samples": float(len(returns)),
        }

    def set_circuit_breaker_state(self, account_name: str, triggered: bool, date_str: str) -> None:
        self._execute_write(
            """
            INSERT INTO circuit_breaker_state (account_name, triggered, triggered_date)
            VALUES (?, ?, ?)
            ON CONFLICT(account_name) DO UPDATE SET
                triggered = excluded.triggered,
                triggered_date = excluded.triggered_date
            """,
            (account_name, int(triggered), date_str),
        )

    def get_circuit_breaker_state(self, account_name: str) -> dict[str, Any] | None:
        row = self._fetchone(
            "SELECT * FROM circuit_breaker_state WHERE account_name = ?",
            (account_name,),
        )
        return dict(row) if row else None
