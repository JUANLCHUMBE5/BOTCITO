# Project: XRP Trading Bot - JPY PnL Math, Multi-Position DB, Multi-Entries & Hedging, 8-Position Global Ceiling

## Architecture
The system is an institutional trading bot written in Python with a FastAPI web server, MT5 execution engine, multi-market modules (gold, forex, energy, crypto, indices), risk management engine, and PostgreSQL/SQLite persistence.

### Key Components:
- **Risk Engine (`backend/risk/risk.py`)**: Computes floating PnL, handles `reserve_portfolio_entry`, strict 8-position global ceiling, peak favorable PnL.
- **Position Evaluator (`backend/services/position_evaluator.py`)**: Evaluates active positions, handles trailing stops, profit locks, break-evens with JPY currency adjustments.
- **Web Controller (`backend/controllers/web_server.py`)**: Exposes REST & WebSocket endpoints for open positions, metrics (in real USD), and chart overlays.
- **Database & Storage (`backend/storage/db_schema.py`, `backend/storage/storage.py`)**: Manages positions schema, indexes, upserts matching on (account_name, entry_order_id).
- **Execution Service (`backend/execution/execution.py`)**: Executes orders, generates synthetic unique IDs for paper mode to prevent DB collisions.
- **Trader Execution Service (`backend/services/trader.py`)**: Runs symbol loop, evaluates signals, triggers orders, manages multiple positions (3-4 per market) and bidirectional hedging.
- **Market Modules (`backend/modules/`)**: Market-specific strategies, with Gold preserved 100% untouched.

## Feature Inventory
| # | Feature | Description | Milestone | Source | Status |
|---|---------|-------------|-----------|--------|--------|
| 1 | JPY PnL Conversion | Convert JPY quote currency PnL to USD via current price division | M1 | R1 | PLANNED |
| 2 | JPY Peak Favorable PnL | Correct favorable_peak_pnl_usd to evaluate real USD for BE/profit-lock | M1 | R1 | PLANNED |
| 3 | Dashboard JPY USD Display | Web server endpoints reflect genuine USD PnL and risk for JPY pairs | M1 | R1 | PLANNED |
| 4 | DB Multi-Position Schema | Drop UNIQUE(account_name, symbol) in positions; index by account_name + entry_order_id | M2 | R2 | PLANNED |
| 5 | Storage Multi-Position Ops | Update upsert_position for ticket/order_id conflict; add get_open_positions_for_symbol | M2 | R2 | PLANNED |
| 6 | Trader Multi-Position Loop | Loop over all open positions of symbol; remove single-position blocker | M3 | R3 | PLANNED |
| 7 | Multi-Entry (3-4 per market) | Allow up to 3-4 concurrent entries on strong momentum | M3 | R3 | PLANNED |
| 8 | Bidirectional Hedging | Allow opposite-direction scalping entries without closing or blocking macro positions | M3 | R3 | PLANNED |
| 9 | Strict 8-Position Portfolio Ceiling | reserve_portfolio_entry enforces occupied = open_positions + pending_entries < 8 strictly | M1_M4 | R4 | PLANNED |
| 10| Flexible Second Position Check | Relax second_requires_protected so high-conviction entries are not blocked under 8 limit | M1_M4 | R4 | PLANNED |
| 11| Gold Preservation & Verification | Gold module 100% untouched, 0.02 base lots, zero tests/ files, clean startup | M5 | R5 | PLANNED |

## Milestones & Work Packages
| # | Name | Scope | Owned Files | Status |
|---|------|-------|-------------|--------|
| 1 | WP_Risk_Web (R1 & R4) | JPY PnL Math, Profit-lock JPY fixes, Web Server USD formatting, Strict 8-pos ceiling | `backend/risk/risk.py`, `backend/services/position_evaluator.py`, `backend/controllers/web_server.py` | IN_PROGRESS |
| 2 | WP_Storage_DB (R2) | Multi-position schema, indexes, ticket-based upsert_position, get_open_positions_for_symbol, paper order id | `backend/storage/db_schema.py`, `backend/storage/storage.py`, `backend/execution/execution.py` | IN_PROGRESS |
| 3 | WP_Trader_Hedging (R3) | Multi-position iteration, remove blocker, 3-4 ops per market, bidirectional hedging, multi-restore | `backend/services/trader.py` | PLANNED |
| 4 | WP_Verification (R5) | Syntax/import check, verify gold preservation, verify base lot 0.02, verify 0 files in tests/ | All modified production files | PLANNED |

## Code Layout & Exclusive Ownership
- `worker_risk_web` exclusively owns:
  - `backend/risk/risk.py`
  - `backend/services/position_evaluator.py`
  - `backend/controllers/web_server.py`
- `worker_storage_db` exclusively owns:
  - `backend/storage/db_schema.py`
  - `backend/storage/storage.py`
  - `backend/execution/execution.py`
- `worker_trader_engine` exclusively owns:
  - `backend/services/trader.py`
- FORBIDDEN: `backend/modules/gold/` (MUST REMAIN 100% UNTOUCHED)
- FORBIDDEN: `tests/` (ZERO files to be created in tests/)
