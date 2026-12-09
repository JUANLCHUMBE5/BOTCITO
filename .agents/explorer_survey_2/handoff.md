# Handoff Report: Explorer Survey 2 (R2 Multi-Position Support in Database & Storage)
**Date:** 2026-09-08T02:38:00Z  
**Author:** Explorer Survey 2 (Storage & Database Specialist)  
**Recipient:** Orchestrator (`parent`, ID: `df2b3baf-bf6b-4d60-ba7b-c984f46e748d`)  
**Milestone:** M2_DB_MultiPosition  
**Type:** Hard Handoff (Investigation & Architecture Recommendations Complete)  

---

## 1. Observation

### 1.1 `backend/storage/db_schema.py` Schema & Constraints Audit
1. **Primary Key and Timestamp types (lines 10-11):**
   ```python
   pk_type = "SERIAL PRIMARY KEY" if is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
   time_type = "TIMESTAMP DEFAULT CURRENT_TIMESTAMP" if is_postgres else "DATETIME DEFAULT CURRENT_TIMESTAMP"
   ```
2. **`positions` Table DDL (lines 31-62):**
   ```python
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
   ```
   - **Primary Key:** `id INTEGER PRIMARY KEY AUTOINCREMENT` in SQLite; `id SERIAL PRIMARY KEY` in PostgreSQL.
   - **Table-Level Constraints:** There is NO inline `UNIQUE(account_name, symbol)` constraint in `CREATE TABLE IF NOT EXISTS positions`.
3. **Existing Migrations (lines 69-83):**
   ```python
   if is_postgres:
       cursor.execute(
           "ALTER TABLE positions DROP CONSTRAINT IF EXISTS positions_account_name_symbol_key"
       )
       for column, definition in migration_columns.items():
           cursor.execute(
               f"ALTER TABLE positions ADD COLUMN IF NOT EXISTS {column} {definition}"
           )
   else:
       cursor.execute("PRAGMA table_info(positions)")
       existing_columns = {str(row[1]) for row in cursor.fetchall()}
       for column, definition in migration_columns.items():
           if column not in existing_columns:
               cursor.execute(f"ALTER TABLE positions ADD COLUMN {column} {definition}")
   ```
   - PostgreSQL explicitly drops `positions_account_name_symbol_key` if it exists.
   - SQLite checks column presence via `PRAGMA table_info(positions)`.
4. **Indexes Declared (lines 191-202):**
   ```python
   cursor.execute(
       "CREATE INDEX IF NOT EXISTS idx_prices_account_symbol_time "
       "ON prices(account_name, symbol, timestamp)"
   )
   cursor.execute(
       "CREATE INDEX IF NOT EXISTS idx_trades_account_time "
       "ON trades(account_name, created_at)"
   )
   cursor.execute(
       "CREATE INDEX IF NOT EXISTS idx_audit_symbol_time "
       "ON audit_events(symbol, created_at)"
   )
   ```
   - **Zero Indexes on `positions`:** There is currently NO index on the `positions` table at all. Specifically, no index exists on `(account_name, entry_order_id)`, `(account_name, symbol, status)`, or `(account_name, status)`.

---

### 1.2 `backend/storage/storage.py` Query Methods Audit
1. **Root Cause of Single-Position Bug in `upsert_position` (lines 220-234):**
   ```python
   def upsert_position(self, position: Position) -> None:
       existing = None
       if position.entry_order_id:
           existing = self._fetchone(
               "SELECT id FROM positions WHERE account_name = ? AND entry_order_id = ? AND status = 'OPEN'",
               (position.account_name, position.entry_order_id),
           )
       if not existing:
           existing = self._fetchone(
               "SELECT id FROM positions WHERE account_name = ? AND symbol = ? AND side = ? AND status = 'OPEN'",
               (position.account_name, position.symbol, position.side),
           )
   ```
   - **Direct Observation:** When a second position on the same symbol and side is opened, it comes with a new `entry_order_id` (or `None`). The query on line 224 returns `None` because the new ticket does not exist in `positions` yet.
   - Then line 227 executes: `if not existing:`. Line 229 queries `SELECT id FROM positions WHERE account_name = ? AND symbol = ? AND side = ? AND status = 'OPEN'`.
   - Because Position 1 is currently OPEN on that symbol and side, query 2 matches Position 1 (`existing = {'id': 1}`).
   - Line 234 assigns `pos_id = existing["id"]`, and lines 237-294 execute `UPDATE positions SET ... WHERE id = pos_id`.
   - **Result:** The database record for Position 1 is completely overwritten with Position 2's data (new entry price, new SL, new ticket). Opening a second concurrent trade on the same symbol and side is physically impossible with this logic!
2. **`get_open_position` (lines 337-339):**
   ```python
   def get_open_position(self, account_name: str, symbol: str) -> Position | None:
       positions = self.get_open_positions_for_symbol(account_name, symbol)
       return positions[0] if positions else None
   ```
   - Returns only `positions[0]`. Any additional concurrent open positions are discarded.
3. **`get_open_positions_for_symbol` (lines 341-355):**
   ```python
   def get_open_positions_for_symbol(self, account_name: str, symbol: str) -> list[Position]:
       rows = self._fetchall(
           """
           SELECT account_name, symbol, quantity, initial_quantity, entry_price, cost_usdt, stop_loss_price,
                  take_profit_price, mode, side, leverage, margin_used_usdt, liquidation_price,
                  highest_price, trailing_stop_price, breakeven_armed,
                  favorable_peak_pnl_usd, favorable_peak_at, profit_lock_armed, ladder_step,
                  realized_pnl, opened_at, last_funding_at, status, entry_order_id, macro_aligned
           FROM positions
           WHERE account_name = ? AND symbol = ? AND status = 'OPEN'
           ORDER BY id ASC
           """,
           (account_name, symbol),
       )
       return [self._row_to_position(r) for r in rows]
   ```
   - Correctly selects all open positions for `(account_name, symbol)`.
   - Notice: Column `id` is omitted from the SELECT columns, so the in-memory `Position` object lacks knowledge of its primary key `id`.
4. **`get_open_positions` (lines 357-371):**
   ```python
   def get_open_positions(self, account_name: str) -> list[Position]:
       rows = self._fetchall(
           """
           SELECT account_name, symbol, quantity, initial_quantity, entry_price, cost_usdt, stop_loss_price,
                  take_profit_price, mode, side, leverage, margin_used_usdt, liquidation_price,
                  highest_price, trailing_stop_price, breakeven_armed,
                  favorable_peak_pnl_usd, favorable_peak_at, profit_lock_armed, ladder_step,
                  realized_pnl, opened_at, last_funding_at, status, entry_order_id, macro_aligned
           FROM positions
           WHERE account_name = ? AND status = 'OPEN'
           ORDER BY id ASC
           """,
           (account_name,),
       )
       return [self._row_to_position(r) for r in rows]
   ```
   - Correctly queries all open positions across the portfolio for `account_name`.
   - Also omits `id` in SELECT.
5. **`get_position` method:**
   - **Direct Observation:** There is currently NO `get_position(account_name, entry_order_id)` method in `storage.py`.
6. **`close_position` (lines 380-398):**
   ```python
   def close_position(self, account_name: str, symbol: str, entry_order_id: str | None = None) -> None:
       if entry_order_id:
           self._execute_write(
               """
               UPDATE positions
               SET status = 'CLOSED', quantity = 0, cost_usdt = 0, margin_used_usdt = 0, updated_at = CURRENT_TIMESTAMP
               WHERE account_name = ? AND symbol = ? AND entry_order_id = ? AND status = 'OPEN'
               """,
               (account_name, symbol, entry_order_id),
           )
       else:
           self._execute_write(
               """
               UPDATE positions
               SET status = 'CLOSED', quantity = 0, cost_usdt = 0, margin_used_usdt = 0, updated_at = CURRENT_TIMESTAMP
               WHERE account_name = ? AND symbol = ? AND status = 'OPEN'
               """,
               (account_name, symbol),
           )
   ```
   - If `entry_order_id` is provided, closes only the targeted position.
   - If `entry_order_id` is omitted/None, it closes ALL open positions for that symbol.

---

### 1.3 How Tickets and `entry_order_id` Flow Across the System
1. **MT5 Live Execution (`backend/execution/exchange_client.py`):**
   - In `_execute_order` (lines 527, 540): MT5 returns `result = mt5.order_send(request)`. `result.order` is the 64-bit integer ticket. The dictionary returned contains `"id": str(result.order)`.
   - In `fetch_positions` (line 381): Raw MT5 positions from `mt5.positions_get()` map `p.ticket` to `"id": str(p.ticket)`.
   - In `modify_position_stops` (lines 598-620): `position_id` is converted to `ticket = int(position_id or 0)` and sent to MT5 in `request["position"] = ticket`.
2. **Order Execution Service (`backend/execution/execution.py`):**
   - In `open_position_market` (lines 281, 312): Real mode sets `order_id = str(order.get("id", ""))`.
   - In line 324-325: In paper mode, if `entry_setup` was supplied, `position.entry_order_id = f"paper-experiment:{entry_setup}"`. But if `entry_setup` was None, `entry_order_id` remained `None`.
   - In `close_position_quantity` (line 500): `self.storage.close_position(self.account_name, self.symbol, entry_order_id=position.entry_order_id)`.
3. **Reconciliation Service (`backend/services/reconciliation.py`):**
   - In `restore_untracked_position` (line 59): `entry_order_id=str(exchange_position.get("id", ""))` maps MT5 ticket to `entry_order_id`.
   - In `_reconcile_exchange_position` (`backend/services/trader.py:585-589`): Matches remote MT5 positions by `str(p.get("id")) == str(position.entry_order_id)`.
4. **Web Server (`backend/controllers/web_server.py`):**
   - Line 231: `pos = self.storage.get_open_position(trader.account.name, trader.symbol)` fetches only 1 position. If 3 positions exist, only the first is returned and displayed in the frontend snapshot!

---

## 2. Logic Chain

1. **Premise 1 (From Observation 1.1):**
   The `positions` table in `backend/storage/db_schema.py` has `id {pk_type}` as its primary key. There is no inline `UNIQUE` constraint in the SQLite DDL, and PostgreSQL already runs `ALTER TABLE positions DROP CONSTRAINT IF EXISTS positions_account_name_symbol_key`. However, there are no database indexes on `positions`.
2. **Premise 2 (From Observation 1.2):**
   The barrier preventing multi-positions is NOT a database UNIQUE constraint; it is the fallback query in `backend/storage/storage.py:228-231`:
   `SELECT id FROM positions WHERE account_name = ? AND symbol = ? AND side = ? AND status = 'OPEN'`.
   Whenever a second position is opened on the same symbol and side, this query matches the existing open position and UPDATES it, effectively overwriting it in the database and destroying the previous position record.
3. **Premise 3 (From Observation 1.3):**
   Every real MT5 position has a unique numeric ticket (`p.ticket`) which is stored in `entry_order_id`. In paper mode, if `entry_setup` is not set, `entry_order_id` can be `None`, or if two trades share `paper-experiment:{entry_setup}`, their `entry_order_id` strings collide.
4. **Inference 1 (Fixing `upsert_position`):**
   Eliminating the fallback query `WHERE account_name = ? AND symbol = ? AND side = ? AND status = 'OPEN'` from `upsert_position` immediately allows multiple positions for the same symbol and side to coexist.
   Lookup must strictly be performed by:
   - Primary: `WHERE account_name = ? AND entry_order_id = ? AND status = 'OPEN'` (or `WHERE id = position.id`).
   - If not found: INSERT a new row into `positions`.
   - If `position.entry_order_id` is missing or empty, assign a unique synthetic ID (`pos_{symbol}_{side}_{int(time.time()*1000)}`) so that every position is deterministically uniquely identified.
5. **Inference 2 (Performance & Indexing):**
   With multiple positions per symbol, queries filtering by `(account_name, entry_order_id)`, `(account_name, symbol, status = 'OPEN')`, and `(account_name, status = 'OPEN')` will be executed on every cycle (up to several times per second across symbols). Adding explicit B-tree indexes (`idx_positions_account_order`, `idx_positions_account_symbol_status`, and `idx_positions_account_status`) in `db_schema.py` ensures O(log N) lookups for SQLite and PostgreSQL.
6. **Inference 3 (API Completeness):**
   - `get_open_positions_for_symbol(account_name, symbol)` already exists in `storage.py:341` and returns `list[Position]`. Adding `id` to its SELECT query allows in-memory positions to retain their DB primary key.
   - `get_open_positions(account_name)` already exists in `storage.py:357` and returns `list[Position]`. It must also include `id`.
   - `get_position(account_name, entry_order_id)` must be implemented to allow retrieving any specific position by ticket/order ID.
   - `get_open_position(account_name, symbol, entry_order_id: str | None = None)` should accept an optional `entry_order_id` for targeted lookup, falling back to `positions[0] if positions else None` for backward compatibility.
   - `web_server.py:231` should iterate over `get_open_positions_for_symbol` so that all concurrent open positions appear on the dashboard.

---

## 3. Caveats

1. **Existing SQLite Databases on Disk:**
   If an old SQLite database file (`data/bot.db` or `data/trading_bot.db`) was created with a legacy unique index or table constraint, running `DROP INDEX IF EXISTS idx_positions_account_symbol` and `DROP INDEX IF EXISTS positions_account_name_symbol_key` will safely drop index-based uniqueness. If an ancient database created with an inline table constraint is encountered, SQLite would reject duplicate inserts; however, inspection of the codebase confirms `CREATE TABLE positions` in `db_schema.py` has never contained an inline table constraint in the current repository history.
2. **Paper Mode Synthetic IDs:**
   In paper trading mode, `open_position_market` must ensure `position.entry_order_id` is never `None`. Setting `order_id = f"paper_{symbol}_{direction}_{int(time.time()*1000)}"` when `order_id is None` ensures paper positions behave with the exact same uniqueness guarantees as real MT5 tickets.
3. **Gold Module Untouched (R5):**
   None of these storage and schema changes alter the strategy, risk profile, or math of `backend/modules/gold/`. The Gold module consumes `storage.get_open_positions_for_symbol` and `storage.upsert_position` via `AccountTrader`, which remains fully compatible.

---

## 4. Conclusion & Concrete Recommendations

### 4.1 Changes in `backend/storage/db_schema.py`
Add three high-performance indexes and idempotent migration cleanup in `init_database_schema`:
```python
# In migration block (around line 70):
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
    cursor.execute("PRAGMA table_info(positions)")
    existing_columns = {str(row[1]) for row in cursor.fetchall()}
    for column, definition in migration_columns.items():
        if column not in existing_columns:
            cursor.execute(f"ALTER TABLE positions ADD COLUMN {column} {definition}")

# In index creation block (around line 191):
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
```

### 4.2 Changes in `backend/storage/models.py`
Add `id: int | None = None` to the `Position` dataclass (line 34):
```python
@dataclass
class Position:
    account_name: str
    symbol: str
    quantity: float
    initial_quantity: float
    entry_price: float
    cost_usdt: float
    stop_loss_price: float
    take_profit_price: float
    mode: str
    side: str = "LONG"
    leverage: float = 1.0
    margin_used_usdt: float = 0.0
    liquidation_price: float = 0.0
    highest_price: float = 0.0
    trailing_stop_price: float = 0.0
    breakeven_armed: bool = False
    favorable_peak_pnl_usd: float = 0.0
    favorable_peak_at: str | None = None
    profit_lock_armed: bool = False
    ladder_step: int = 0
    realized_pnl: float = 0.0
    opened_at: str | None = None
    last_funding_at: str | None = None
    status: str = "OPEN"
    entry_order_id: str | None = None
    macro_aligned: bool = False
    id: int | None = None  # Database primary key
```

### 4.3 Changes in `backend/storage/storage.py`
1. **Update `_row_to_position`:**
   Include `id=int(row["id"]) if row.get("id") is not None else None`.
2. **Rewrite `upsert_position`:**
   Remove the fallback search by `symbol` and `side`. Replace with ticket-based and ID-based matching:
   ```python
   def upsert_position(self, position: Position) -> None:
       existing = None
       # 1. Buscar por primary key si ya fue asignado
       if getattr(position, "id", None):
           existing = self._fetchone(
               "SELECT id FROM positions WHERE id = ?",
               (position.id,),
           )
       # 2. Buscar por ticket / entry_order_id
       if not existing and position.entry_order_id:
           existing = self._fetchone(
               "SELECT id FROM positions WHERE account_name = ? AND entry_order_id = ? AND status = 'OPEN'",
               (position.account_name, str(position.entry_order_id)),
           )
           if not existing and position.status == "CLOSED":
               existing = self._fetchone(
                   "SELECT id FROM positions WHERE account_name = ? AND entry_order_id = ?",
                   (position.account_name, str(position.entry_order_id)),
               )

       # Si no tiene entry_order_id y es nueva inserción, generar identificador único
       if not existing and not position.entry_order_id:
           import time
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
                   macro_aligned = ?,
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
                   pos_id,
               ),
           )
       else:
           self._execute_write(
               """
               INSERT INTO positions (
                   account_name, symbol, quantity, initial_quantity, entry_price, cost_usdt, stop_loss_price,
                   take_profit_price, mode, side, leverage, margin_used_usdt, liquidation_price,
                   highest_price, trailing_stop_price, breakeven_armed,
                   favorable_peak_pnl_usd, favorable_peak_at, profit_lock_armed, ladder_step,
                   realized_pnl, opened_at, last_funding_at, status, entry_order_id, macro_aligned, updated_at
               )
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
               """,
               (
                   position.account_name,
                   position.symbol,
                   position.quantity,
                   position.initial_quantity,
                   position.entry_price,
                   position.cost_usdt,
                   position.stop_loss_price,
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
               ),
           )
   ```
3. **Include `id` in `get_open_positions_for_symbol` and `get_open_positions`:**
   Change SELECT statements to:
   `SELECT id, account_name, symbol, quantity, ...`
4. **Implement `get_position`:**
   ```python
   def get_position(self, account_name: str, entry_order_id: str) -> Position | None:
       """Recupera una posición específica por su ticket / entry_order_id."""
       row = self._fetchone(
           """
           SELECT id, account_name, symbol, quantity, initial_quantity, entry_price, cost_usdt, stop_loss_price,
                  take_profit_price, mode, side, leverage, margin_used_usdt, liquidation_price,
                  highest_price, trailing_stop_price, breakeven_armed,
                  favorable_peak_pnl_usd, favorable_peak_at, profit_lock_armed, ladder_step,
                  realized_pnl, opened_at, last_funding_at, status, entry_order_id, macro_aligned
           FROM positions
           WHERE account_name = ? AND entry_order_id = ?
           ORDER BY id DESC
           LIMIT 1
           """,
           (account_name, str(entry_order_id)),
       )
       return self._row_to_position(row) if row else None
   ```
5. **Update `get_open_position` with optional ticket parameter:**
   ```python
   def get_open_position(self, account_name: str, symbol: str, entry_order_id: str | None = None) -> Position | None:
       if entry_order_id:
           row = self._fetchone(
               """
               SELECT id, account_name, symbol, quantity, initial_quantity, entry_price, cost_usdt, stop_loss_price,
                      take_profit_price, mode, side, leverage, margin_used_usdt, liquidation_price,
                      highest_price, trailing_stop_price, breakeven_armed,
                      favorable_peak_pnl_usd, favorable_peak_at, profit_lock_armed, ladder_step,
                      realized_pnl, opened_at, last_funding_at, status, entry_order_id, macro_aligned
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
   ```
6. **Ensure `str(entry_order_id)` in `close_position`:**
   In line 388, bind `str(entry_order_id)` to handle integer tickets consistently across SQLite and Postgres.

### 4.4 Companion Recommendation for `execution.py` (Paper Mode Ticket Generation)
In `backend/execution/execution.py` line 267:
```python
order_id = None
if self.app_config.trading_mode == "real":
    ...
    order_id = str(order.get("id", ""))
else:
    order_id = f"paper_{self.symbol}_{direction}_{int(time.time() * 1000)}"
```
This guarantees every paper trade receives a unique synthetic ticket before `build_position` is called.

---

## 5. Verification Method

1. **Direct Inspection of Code References:**
   - Verify `backend/storage/db_schema.py` lines 31-62 for `positions` DDL and lines 191-202 for index definitions.
   - Verify `backend/storage/storage.py` lines 220-234 for the existing fallback lookup `WHERE account_name = ? AND symbol = ? AND side = ? AND status = 'OPEN'`.
   - Verify `backend/execution/exchange_client.py` lines 381, 527, 540 for MT5 ticket propagation to `"id"`.
2. **Post-Implementation Multi-Position Simulation:**
   - Instantiate `Storage` with a test SQLite connection.
   - Call `upsert_position` with Position 1 (`symbol="EURUSD"`, `side="BUY"`, `entry_order_id="1001"`).
   - Call `upsert_position` with Position 2 (`symbol="EURUSD"`, `side="BUY"`, `entry_order_id="1002"`).
   - Verify `get_open_positions_for_symbol("default", "EURUSD")` returns 2 distinct positions with tickets `"1001"` and `"1002"`.
   - Update Position 1 SL (`position1.stop_loss_price = 1.0500`), call `upsert_position(position1)`.
   - Verify Position 2 remains untouched and Position 1 has updated SL.
   - Call `close_position("default", "EURUSD", entry_order_id="1001")`.
   - Verify Position 1 status is `'CLOSED'`, Position 2 status remains `'OPEN'`, and count is 1.
3. **Invalidation Condition:**
   - This specification would be invalidated only if MT5 stopped using numeric tickets for open positions or if the database schema transitioned to an external ORM (such as SQLAlchemy) that fundamentally altered DDL and query generation.
