# Task: WP_Verification & Independent Review (Reviewer 1)

## Working Directory
`c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\reviewer_1`

## References
- `ORIGINAL_REQUEST.md`: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\ORIGINAL_REQUEST.md
- `PROJECT.md`: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\orchestrator_3\PROJECT.md
- Worker Risk Handoff: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_risk_web\handoff.md
- Worker Storage Handoff: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_storage_db\handoff.md
- Worker Trader Handoff: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_trader_engine\handoff.md

## Directives
- DO NOT create any files in `tests/` directory!
- Verify that `backend/modules/gold/` is 100% UNTOUCHED.
- Verify base volume is 0.02 lots across all markets in `config/settings.json`.
- Verify full syntax and import correctness of:
  - `backend/risk/risk.py`
  - `backend/services/position_evaluator.py`
  - `backend/controllers/web_server.py`
  - `backend/storage/db_schema.py`
  - `backend/storage/storage.py`
  - `backend/execution/execution.py`
  - `backend/services/trader.py`
- Verify mathematical correctness of:
  - JPY PnL math (dividing by current_price).
  - Profit lock activation & floor price in USD for JPY.
  - Multi-position upsert & query methods.
  - 3-4 multi-entries per market and bidirectional hedging.
  - Strict 8-position global ceiling in `reserve_portfolio_entry`.

Deliver your verdict (`APPROVE` or `REQUEST_CHANGES`) and report in `handoff.md`.
