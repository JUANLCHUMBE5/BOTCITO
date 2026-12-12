from __future__ import annotations

from typing import Any


def init_database_schema(connection: Any, is_postgres: bool = False) -> None:
    """Crea e inicializa todas las tablas e índices para PostgreSQL o SQLite."""
    cursor = connection.cursor()

    pk_type = "SERIAL PRIMARY KEY" if is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
    time_type = "TIMESTAMP DEFAULT CURRENT_TIMESTAMP" if is_postgres else "DATETIME DEFAULT CURRENT_TIMESTAMP"

    cursor.execute(
        f"""
        CREATE TABLE IF NOT EXISTS prices (
            id {pk_type},
            account_name TEXT NOT NULL,
            symbol TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            close REAL NOT NULL,
            volume REAL NOT NULL,
            rsi REAL NOT NULL,
            macd REAL NOT NULL,
            created_at {time_type}
        )
        """
    )

    cursor.execute(
        f"""
        CREATE TABLE IF NOT EXISTS positions (
            id {pk_type},
            account_name TEXT NOT NULL,
            symbol TEXT NOT NULL,
            quantity REAL NOT NULL,
            initial_quantity REAL NOT NULL DEFAULT 0,
            entry_price REAL NOT NULL,
            cost_usdt REAL NOT NULL DEFAULT 0,
            stop_loss_price REAL NOT NULL,
            take_profit_price REAL NOT NULL,
            mode TEXT NOT NULL,
            side TEXT NOT NULL DEFAULT 'LONG',
            leverage REAL NOT NULL DEFAULT 1,
            margin_used_usdt REAL NOT NULL DEFAULT 0,
            liquidation_price REAL NOT NULL DEFAULT 0,
            highest_price REAL NOT NULL DEFAULT 0,
            trailing_stop_price REAL NOT NULL DEFAULT 0,
            breakeven_armed INTEGER NOT NULL DEFAULT 0,
            favorable_peak_pnl_usd REAL NOT NULL DEFAULT 0,
            favorable_peak_at TEXT,
            profit_lock_armed INTEGER NOT NULL DEFAULT 0,
            ladder_step INTEGER NOT NULL DEFAULT 0,
            realized_pnl REAL NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'OPEN',
            entry_order_id TEXT,
            macro_aligned INTEGER NOT NULL DEFAULT 0,
            opened_at TEXT,
            last_funding_at TEXT,
            updated_at {time_type}
        )
        """
    )

    migration_columns = {
        "initial_stop_loss_price": (
            "DOUBLE PRECISION NOT NULL DEFAULT 0" if is_postgres else "REAL NOT NULL DEFAULT 0"
        ),
        "favorable_peak_pnl_usd": "REAL NOT NULL DEFAULT 0",
        "favorable_peak_at": "TEXT",
        "profit_lock_armed": "INTEGER NOT NULL DEFAULT 0",
        "setup_name": "TEXT",
        "entry_reason": "TEXT",
        "institutional_setup_id": "TEXT",
        "invalidation_price": "DOUBLE PRECISION" if is_postgres else "REAL",
    }
    if is_postgres:
        cursor.execute(
            "ALTER TABLE positions DROP CONSTRAINT IF EXISTS positions_account_name_symbol_key"
        )
        cursor.execute("DROP INDEX IF EXISTS idx_positions_account_symbol")
        cursor.execute("DROP INDEX IF EXISTS positions_account_name_symbol_key")
        for column, definition in migration_columns.items():
            cursor.execute(
                f"ALTER TABLE positions ADD COLUMN IF NOT EXISTS {column} {definition}"
            )
    else:
        cursor.execute("DROP INDEX IF EXISTS idx_positions_account_symbol")
        cursor.execute("DROP INDEX IF EXISTS positions_account_name_symbol_key")
        cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='positions'")
        res = cursor.fetchone()
        table_sql = res[0] if res else ""
        if "UNIQUE(ACCOUNT_NAME,SYMBOL)" in table_sql.replace(" ", "").replace("\n", "").upper():
            cursor.execute("PRAGMA foreign_keys=OFF")
            cursor.execute("DROP TABLE IF EXISTS positions_migration_backup")
            cursor.execute("CREATE TABLE positions_migration_backup AS SELECT * FROM positions")
            cursor.execute("DROP TABLE positions")
            cursor.execute(f"""
                CREATE TABLE positions (
                    id {pk_type},
                    account_name TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    initial_quantity REAL NOT NULL DEFAULT 0,
                    entry_price REAL NOT NULL,
                    cost_usdt REAL NOT NULL DEFAULT 0,
                    stop_loss_price REAL NOT NULL,
                    take_profit_price REAL NOT NULL,
                    mode TEXT NOT NULL,
                    side TEXT NOT NULL DEFAULT 'LONG',
                    leverage REAL NOT NULL DEFAULT 1,
                    margin_used_usdt REAL NOT NULL DEFAULT 0,
                    liquidation_price REAL NOT NULL DEFAULT 0,
                    highest_price REAL NOT NULL DEFAULT 0,
                    trailing_stop_price REAL NOT NULL DEFAULT 0,
                    breakeven_armed INTEGER NOT NULL DEFAULT 0,
                    favorable_peak_pnl_usd REAL NOT NULL DEFAULT 0,
                    favorable_peak_at TEXT,
                    profit_lock_armed INTEGER NOT NULL DEFAULT 0,
                    ladder_step INTEGER NOT NULL DEFAULT 0,
                    realized_pnl REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'OPEN',
                    entry_order_id TEXT,
                    macro_aligned INTEGER NOT NULL DEFAULT 0,
                    opened_at TEXT,
                    last_funding_at TEXT,
                    updated_at {time_type}
                )
            """)
            cursor.execute("PRAGMA table_info(positions)")
            new_cols = [r[1] for r in cursor.fetchall()]
            cursor.execute("PRAGMA table_info(positions_migration_backup)")
            old_cols = [r[1] for r in cursor.fetchall()]
            common_cols = [c for c in new_cols if c in old_cols]
            cols_str = ", ".join(common_cols)
            cursor.execute(f"INSERT INTO positions ({cols_str}) SELECT {cols_str} FROM positions_migration_backup")
            cursor.execute("DROP TABLE positions_migration_backup")
            cursor.execute("PRAGMA foreign_keys=ON")

        cursor.execute("PRAGMA table_info(positions)")
        existing_columns = {str(row[1]) for row in cursor.fetchall()}
        for column, definition in migration_columns.items():
            if column not in existing_columns:
                cursor.execute(f"ALTER TABLE positions ADD COLUMN {column} {definition}")

    cursor.execute(
        f"""
        CREATE TABLE IF NOT EXISTS trades (
            id {pk_type},
            account_name TEXT NOT NULL,
            symbol TEXT NOT NULL,
            side TEXT NOT NULL,
            quantity REAL NOT NULL,
            price REAL NOT NULL,
            reason TEXT,
            mode TEXT NOT NULL,
            order_id TEXT,
            position_id TEXT,
            parent_ticket TEXT,
            deal_id TEXT,
            context_json TEXT,
            pnl REAL DEFAULT 0,
            created_at {time_type}
        )
        """
    )

    trade_migration_columns = {
        "position_id": "TEXT",
        "parent_ticket": "TEXT",
        "deal_id": "TEXT",
    }
    if is_postgres:
        for column, definition in trade_migration_columns.items():
            cursor.execute(f"ALTER TABLE trades ADD COLUMN IF NOT EXISTS {column} {definition}")
    else:
        cursor.execute("PRAGMA table_info(trades)")
        existing_trade_cols = {str(row[1]) for row in cursor.fetchall()}
        for column, definition in trade_migration_columns.items():
            if column not in existing_trade_cols:
                cursor.execute(f"ALTER TABLE trades ADD COLUMN {column} {definition}")
    try:
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_trades_position_id ON trades(position_id)")
    except Exception:
        pass

    cursor.execute(
        f"""
        CREATE TABLE IF NOT EXISTS news_events (
            id {pk_type},
            symbol TEXT NOT NULL,
            provider TEXT NOT NULL,
            title TEXT NOT NULL,
            source TEXT NOT NULL,
            url TEXT,
            published_at TEXT,
            sentiment_score REAL NOT NULL,
            summary TEXT,
            created_at {time_type}
        )
        """
    )

    cursor.execute(
        f"""
        CREATE TABLE IF NOT EXISTS account_snapshots (
            id {pk_type},
            account_name TEXT NOT NULL,
            mode TEXT NOT NULL,
            symbol TEXT NOT NULL,
            close_price REAL NOT NULL,
            paper_balance_usdt REAL NOT NULL,
            paper_xrp_balance REAL NOT NULL,
            estimated_equity REAL NOT NULL,
            open_position INTEGER NOT NULL,
            note TEXT,
            created_at {time_type}
        )
        """
    )

    cursor.execute(
        f"""
        CREATE TABLE IF NOT EXISTS paper_balance_adjustments (
            id {pk_type},
            account_name TEXT NOT NULL,
            amount_usdt REAL NOT NULL,
            reason TEXT NOT NULL,
            reference TEXT NOT NULL,
            created_at {time_type},
            UNIQUE(account_name, reference)
        )
        """
    )

    cursor.execute(
        f"""
        CREATE TABLE IF NOT EXISTS xrp_market_history (
            id {pk_type},
            source TEXT NOT NULL,
            interval TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            open REAL NOT NULL,
            high REAL NOT NULL,
            low REAL NOT NULL,
            close REAL NOT NULL,
            volume REAL NOT NULL,
            created_at {time_type},
            UNIQUE(source, interval, timestamp)
        )
        """
    )

    cursor.execute(
        f"""
        CREATE TABLE IF NOT EXISTS audit_events (
            id {pk_type},
            account_name TEXT NOT NULL,
            symbol TEXT NOT NULL,
            approved INTEGER NOT NULL,
            decision_score REAL NOT NULL,
            confidence TEXT NOT NULL,
            leverage REAL NOT NULL,
            spread_pct REAL NOT NULL,
            slippage_pct REAL NOT NULL,
            close_price REAL NOT NULL,
            volume_ratio REAL NOT NULL,
            atr_pct REAL NOT NULL,
            rsi REAL NOT NULL,
            macd REAL NOT NULL,
            historical_return REAL NOT NULL,
            historical_positive_ratio REAL NOT NULL,
            reason TEXT NOT NULL,
            created_at {time_type}
        )
        """
    )

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS circuit_breaker_state (
            account_name TEXT PRIMARY KEY,
            triggered INTEGER NOT NULL DEFAULT 0,
            triggered_date TEXT NOT NULL DEFAULT ''
        )
        """
    )

    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_positions_account_order "
        "ON positions(account_name, entry_order_id)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_positions_account_symbol_status "
        "ON positions(account_name, symbol, status)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_positions_account_status "
        "ON positions(account_name, status)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_prices_account_symbol_time "
        "ON prices(account_name, symbol, timestamp)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_trades_account_time "
        "ON trades(account_name, created_at)"
    )
    # Índices para las queries frecuentes de storage_trades.py:
    #   WHERE account_name=? AND symbol=? AND side LIKE 'CLOSE_%' ...
    #   WHERE account_name=? AND mode='paper'  (ledger / leaderboard)
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_trades_account_symbol "
        "ON trades(account_name, symbol)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_trades_account_mode "
        "ON trades(account_name, mode)"
    )
    # storage_trades.get_latest_account_snapshot: WHERE account_name=? ORDER BY id DESC
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_account_snapshots_account "
        "ON account_snapshots(account_name)"
    )
    # storage_trades.get_paper_account_ledger:
    #   SELECT SUM(amount_usdt) ... WHERE account_name=?
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_paper_balance_adjustments_account "
        "ON paper_balance_adjustments(account_name)"
    )
    # storage_trades.get_recent_audit_events: WHERE symbol=? ORDER BY id DESC
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_symbol_id "
        "ON audit_events(symbol, id)"
    )
    # storage_history.get_hourly_history_context:
    #   WHERE interval='1h' AND <hour_expr>=? ORDER BY timestamp DESC
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_xrp_history_interval_timestamp "
        "ON xrp_market_history(interval, timestamp)"
    )
    cursor.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_symbol_time "
        "ON audit_events(symbol, created_at)"
    )

    # TODO(migracion-timestamps): positions.opened_at, positions.last_funding_at,
    # prices.timestamp, xrp_market_history.timestamp, news_events.published_at y
    # circuit_breaker_state.triggered_date siguen como TEXT a propósito.
    # El código escribe/lee ISO strings con timezone (opened_at se parsea con
    # datetime.fromisoformat / pd.to_datetime en varios servicios) y en Postgres
    # TIMESTAMP devuelve datetime, lo que cambiaría el tipo que recibe la app.
    # Migrar solo tras verificar todos los consumidores (ver
    # scripts/migrate_pg_timestamps.py para la conversión de datos en Postgres).

    connection.commit()
