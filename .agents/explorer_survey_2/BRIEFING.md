# BRIEFING — 2026-09-08T02:38:30Z

## Mission
Investigate R2 (Multi-Position Support in Database & Storage): db_schema.py and storage.py constraints, upsert, query methods, ticket/entry_order_id identification, and produce concrete implementation recommendations for M2.

## 🔒 My Identity
- Archetype: explorer
- Roles: investigation, synthesis
- Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_2
- Original parent: ab58faae-a4f7-41e3-bf62-ce49810f92fb
- Milestone: Institutional Setups Survey & Architecture Specification
- Current Milestone: M2_DB_MultiPosition

## 🔒 Key Constraints
- Read-only investigation — do NOT implement source code
- Base findings strictly on verified codebase observations and ORIGINAL_REQUEST.md requirements
- Files for content delivery, send_message for parent notification
- Gold module 100% untouched
- CERO tests/ files

## Current Parent
- Conversation ID: df2b3baf-bf6b-4d60-ba7b-c984f46e748d
- Updated: 2026-09-08T02:38:30Z

## Investigation State
- **Explored paths**:
  - `backend/storage/db_schema.py`: Analyzed SQLite & PostgreSQL DDL for positions table, PKs, constraints, and indexes.
  - `backend/storage/storage.py`: Audited `upsert_position`, `get_open_positions_for_symbol`, `get_open_positions`, `close_position`.
  - `backend/storage/models.py`: Inspected `Position` dataclass.
  - `backend/execution/exchange_client.py`: Analyzed MT5 ticket format and order return payloads.
  - `backend/execution/execution.py`: Audited paper/real order creation and ticket propagation.
  - `backend/controllers/web_server.py`: Verified how web snapshot consumes `get_open_position`.
- **Key findings**:
  - Root cause of position overwriting is the fallback query in `storage.py:228-231` searching by `account_name, symbol, side, status = 'OPEN'`, which always matched and overwrote prior open positions when opening a new one.
  - SQLite and Postgres `positions` table has NO inline UNIQUE constraint in current DDL; Postgres drops constraint if existing.
  - The `positions` table lacks B-tree indexes; proposed 3 indexes (`idx_positions_account_order`, `idx_positions_account_symbol_status`, `idx_positions_account_status`).
  - `get_open_positions_for_symbol` and `get_open_positions` already exist but omit `id`; proposed selecting `id` and adding `id: int | None = None` to `Position`.
  - `get_position` does not exist; formulated complete drop-in implementation for ticket-based retrieval.
  - Paper mode needs unique synthetic tickets (`paper_{symbol}_{direction}_{timestamp}`) to avoid `None` tickets.
- **Unexplored areas**: None for M2 DB & Storage. Ready for implementer.

## Key Decisions Made
- Replace fallback search in `upsert_position` with deterministic ticket/ID matching.
- Add index definitions to `db_schema.py` for high-frequency position polling.
- Document cross-service implications for `execution.py` and `web_server.py`.

## Artifact Index
- `handoff.md` — 5-component hard handoff report with exact code snippets and rationale
- `progress.md` — Liveness heartbeat
- `DISPATCH.md` — Task description
