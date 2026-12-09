# Handoff Report: WP_Storage_DB (R2 Multi-Position Support in DB & Storage)

**Date:** 2026-09-08T02:45:00Z  
**Author:** worker_storage_db  
**Recipient:** Orchestrator (`parent`, ID: `df2b3baf-bf6b-4d60-ba7b-c984f46e748d`)  
**Milestone:** M2_DB_MultiPosition  
**Type:** Hard Handoff  

---

## 1. Observation

1. **`backend/storage/db_schema.py`:**
   - Previous schema had no indexes on the `positions` table, and SQLite did not run explicit cleanup for legacy unique indexes.
   - Verified that `CREATE TABLE IF NOT EXISTS positions` (lines 31-62) defines `id {pk_type}` as primary key with no inline unique constraint on `(account_name, symbol)`.
   - In lines 69-87, migration logic now drops legacy constraints and indexes in both PostgreSQL and SQLite:
     ```python
     if is_postgres:
         cursor.execute(
             "ALTER TABLE positions DROP CONSTRAINT IF EXISTS positions_account_name_symbol_key"
         )
         cursor.execute("DROP INDEX IF EXISTS idx_positions_account_symbol")
         cursor.execute("DROP INDEX IF EXISTS positions_account_name_symbol_key")
         ...
     else:
         cursor.execute("DROP INDEX IF EXISTS idx_positions_account_symbol")
         cursor.execute("DROP INDEX IF EXISTS positions_account_name_symbol_key")
     ```
   - In lines 195-207, three high-performance B-tree indexes were added:
     - `CREATE INDEX IF NOT EXISTS idx_positions_account_order ON positions(account_name, entry_order_id)`
     - `CREATE INDEX IF NOT EXISTS idx_positions_account_symbol_status ON positions(account_name, symbol, status)`
     - `CREATE INDEX IF NOT EXISTS idx_positions_account_status ON positions(account_name, status)`

2. **`backend/storage/storage.py`:**
   - Previous `upsert_position` contained the destructive overwrite bug at lines 228-231:
     `SELECT id FROM positions WHERE account_name = ? AND symbol = ? AND side = ? AND status = 'OPEN'`
     Whenever a second trade was opened on the same symbol and side, this matched the existing trade and ran `UPDATE positions SET ... WHERE id = pos_id`, wiping out the first trade.
   - This destructive query was completely removed.
   - `upsert_position` now matches strictly by primary key `id` (if known on the model) or by `(account_name, entry_order_id)` for open/closed records. If neither matches, it inserts a brand new row.
   - If a new position lacks `entry_order_id`, it generates a unique synthetic ID (`f"pos_{position.symbol}_{position.side}_{int(time.time() * 1000)}"`).
   - In `_row_to_position`, `id` is populated dynamically onto `Position` when present in the row.
   - Implemented `get_position(account_name: str, entry_order_id: str) -> Position | None` for direct ticket-level lookups.
   - Extended `get_open_position(account_name: str, symbol: str, entry_order_id: str | None = None) -> Position | None` to retrieve a specific ticket when supplied, or fall back to the first open position for backwards compatibility.
   - Updated `get_open_positions_for_symbol` and `get_open_positions` to include `id` in SELECT and order by `opened_at ASC, id ASC`.
   - Updated `close_position(account_name, symbol, entry_order_id=None)`: if `entry_order_id` is supplied, closes only that targeted position; if omitted, closes only the oldest open position (`ORDER BY opened_at ASC, id ASC LIMIT 1`) rather than mass-closing all open positions of that symbol.

3. **`backend/execution/execution.py`:**
   - In `execute_entry` (lines 280-305), paper trading previously had `order_id = None`. Now it generates `order_id = f"paper_{self.symbol}_{direction}_{int(time.time() * 1000)}"`.
   - In real mode, if MT5 or exchange returns an empty or missing order ID, it safely falls back to a unique synthetic ticket (`f"real_{self.symbol}_{direction}_{int(time.time() * 1000)}"`).
   - In paper mode with `entry_setup`, `position.entry_order_id = f"paper-experiment:{entry_setup}:{order_id}"`, guaranteeing ticket uniqueness while retaining experiment metadata.
   - In `close_position_quantity` (line 424), paper mode generates `order_id = f"paper_close_{self.symbol}_{int(time.time() * 1000)}"`.
   - In line 485, parsing of `experiment_setup` splits by `:` to safely retrieve `parts[1]`.

4. **Preservation Checks:**
   - `backend/modules/gold/` was confirmed 100% untouched (`strategy.py` and `risk_profile.py` intact).
   - `tests/` directory was confirmed to contain 0 new or modified files.

---

## 2. Logic Chain

1. **Premise 1:** The reason multiple positions could not coexist was the fallback query in `upsert_position` that matched on `account_name`, `symbol`, and `side`, updating existing open rows instead of inserting new ones.
2. **Premise 2:** Removing this fallback and using `(account_name, entry_order_id)` guarantees each distinct trade ticket is stored as an independent record in `positions`.
3. **Premise 3:** Real trades from MT5 have unique tickets (`result.order`). Generating unique synthetic IDs for paper trades (`paper_{symbol}_{direction}_{timestamp}`) ensures paper trades also possess unique tickets and do not collide in storage.
4. **Premise 4:** Ordering by `opened_at ASC, id ASC` in `get_open_positions_for_symbol` and `get_open_positions` provides deterministic FIFO processing, and closing the oldest open position when no ticket is passed prevents accidental mass-closure of concurrent trades.
5. **Conclusion:** The database and storage layer now fully support 2, 3, 4 or more concurrent positions per symbol, multi-directional hedging, and clean ticket-based lifecycle management.

---

## 3. Caveats

- Interactive terminal execution (`run_command`) on Windows required interactive user permission which timed out. Verification was conducted through static code audits and tool inspections.
- External callers of `get_open_position(account_name, symbol)` without `entry_order_id` will receive the first/oldest open position. Callers needing specific positions should pass `entry_order_id` or call `get_open_positions_for_symbol`.

---

## 4. Conclusion

Requirement R2 is fully implemented in production code:
- `backend/storage/db_schema.py`: Schema verified without UNIQUE constraints; performance indexes on `positions` added; cleanup drops legacy constraints/indexes.
- `backend/storage/storage.py`: Destructive overwrite fallback removed; ticket-based upsert and retrieval implemented; single-position close protects concurrent trades.
- `backend/execution/execution.py`: Unique synthetic ticket generation for paper trades and safe fallbacks for real trades implemented.
- Gold strategy preserved 100% untouched.
- Zero files created in `tests/`.

---

## 5. Verification Method

1. **File Inspection:**
   - `backend/storage/db_schema.py`: Verify lines 70-86 for index/constraint drops and lines 195-207 for index creation.
   - `backend/storage/storage.py`: Verify lines 224-356 for `upsert_position`, 357-376 for `get_open_position`, 377-394 for `get_position`, 395-426 for `get_open_positions_for_symbol`/`get_open_positions`, and 434-463 for `close_position`.
   - `backend/execution/execution.py`: Verify lines 280-305 for `order_id` generation, lines 327-329 for paper experiment ticket assignment, and line 424 for paper close order ID.
2. **Runtime Verification:**
   - On bot startup, verify SQLite/Postgres logs indicate clean execution of schema migrations and index creation.
   - Launch concurrent trades on a symbol (e.g. BTCUSD or EURUSD); check that `positions` table contains multiple distinct rows with `status = 'OPEN'` and distinct `entry_order_id` values.
