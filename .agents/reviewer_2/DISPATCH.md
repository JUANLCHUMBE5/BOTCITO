# Task: WP_Verification & Independent Review (Reviewer 2)

## Working Directory
`c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\reviewer_2`

## References
- `ORIGINAL_REQUEST.md`: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\ORIGINAL_REQUEST.md
- `PROJECT.md`: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\orchestrator_3\PROJECT.md
- Worker Risk Handoff: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_risk_web\handoff.md
- Worker Storage Handoff: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_storage_db\handoff.md
- Worker Trader Handoff: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_trader_engine\handoff.md

## Directives
- DO NOT create any files in `tests/` directory!
- Adversarially verify:
  1. Could `upsert_position` corrupt or overwrite an open position if an order ticket is reused or missing?
  2. Could JPY PnL divide by zero if `current_price <= 0`?
  3. Could `reserve_portfolio_entry` ever exceed 8 positions?
  4. Is `backend/modules/gold/` 100% untouched?
  5. Are base lots configured at 0.02?
  6. Execute inline python commands via `run_command` to test import of `main.py`, `backend.services.trader`, `backend.risk.risk`, `backend.storage.storage`, etc.

Deliver your verdict (`APPROVE` or `REQUEST_CHANGES`) and report in `handoff.md`.
