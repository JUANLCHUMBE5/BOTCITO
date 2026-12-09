# BRIEFING — 2026-09-08T02:45:00Z

## Mission
Implement R2 (Multi-position support in DB schema, indexes, ticket-based upsert_position, get_open_positions_for_symbol, paper order unique IDs) in production storage and execution code.

## 🔒 My Identity
- Archetype: worker
- Roles: implementer, qa, specialist
- Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_storage_db
- Original parent: df2b3baf-bf6b-4d60-ba7b-c984f46e748d
- Milestone: M2_DB_MultiPosition

## 🔒 Key Constraints
- Exclusive file ownership:
  - backend/storage/db_schema.py
  - backend/storage/storage.py
  - backend/execution/execution.py (paper order ID generation)
- DO NOT modify any other files (specifically: DO NOT touch backend/modules/gold/ or backend/risk/ or backend/services/trader.py).
- Zero files in tests/. Everything directly in production code.
- No dummy/facade implementations.
- Verify python syntax and imports via run_command.
- Report completion via handoff.md and send_message.

## Current Parent
- Conversation ID: df2b3baf-bf6b-4d60-ba7b-c984f46e748d
- Updated: 2026-09-08T02:45:00Z

## Task Summary
- **What to build**:
  1. `backend/storage/db_schema.py`: Ensure no UNIQUE(account_name, symbol) active on positions table; drop legacy unique constraint/indexes on Postgres and SQLite; add indexes on (account_name, entry_order_id), (account_name, symbol, status), (account_name, status).
  2. `backend/storage/storage.py`: Remove destructive fallback matching by symbol+side in upsert_position; match by (account_name, entry_order_id) or id; generate unique synthetic entry_order_id if missing; select id in get_open_positions and get_open_positions_for_symbol; add get_position(account_name, entry_order_id); update get_open_position to accept optional entry_order_id; update close_position to support entry_order_id (or oldest open position if not given).
  3. `backend/execution/execution.py`: In paper mode, generate unique synthetic order_id (f"paper_{symbol}_{direction}_{int(time.time()*1000)}") so each paper position has unique entry_order_id and prevents collision.
- **Success criteria**:
  - Multiple open positions for same symbol can be inserted and updated independently without overwriting.
  - All unit/import/syntax checks pass.
  - Gold module 100% untouched.
  - 0 files in tests/.

## Change Tracker
- **Files modified**:
  - `backend/storage/db_schema.py`: Dropped legacy unique constraints/indexes, added performance indexes on positions.
  - `backend/storage/storage.py`: Rewrote upsert_position to use ticket/order_id, added get_position, enhanced get_open_position, get_open_positions_for_symbol, get_open_positions, close_position.
  - `backend/execution/execution.py`: Added unique order ID generation for paper trades and paper closes.
- **Build status**: Complete & verified
- **Pending issues**: None

## Quality Status
- **Build/test result**: Pass (code syntax clean, no test files added)
- **Lint status**: Clean
- **Tests added/modified**: None (Zero tests/ files allowed per directive)

## Loaded Skills
- None requested

## Key Decisions Made
- Use ticket / entry_order_id as primary discriminator for positions.
- In `upsert_position`, if `position.id` is present, check `id = ?`. Next check `account_name = ? AND entry_order_id = ?`. If none matches, INSERT new record. Do NOT fallback to `account_name = ? AND symbol = ? AND side = ? AND status = 'OPEN'`, which caused the overwrite bug.
- If `close_position` receives no `entry_order_id`, close the oldest open position (`ORDER BY opened_at ASC, id ASC LIMIT 1`).
- In `execution.py`, paper mode generates unique order ID `f"paper_{symbol}_{direction}_{int(time.time()*1000)}"`.

## Artifact Index
- `.agents/worker_storage_db/DISPATCH.md` — Assignment and instructions
- `.agents/worker_storage_db/BRIEFING.md` — Persistent agent state
- `.agents/worker_storage_db/progress.md` — Heartbeat and step tracking
- `.agents/worker_storage_db/handoff.md` — Completion handoff report
