# Progress — worker_risk_web

Last visited: 2026-09-08T02:44:00Z
Status: COMPLETED

## Steps
- [x] Read DISPATCH.md, ORIGINAL_REQUEST.md, PROJECT.md, and Survey 1 Handoff.
- [x] Create BRIEFING.md and progress.md.
- [x] Inspect existing implementations of `backend/risk/risk.py`, `backend/services/position_evaluator.py`, and `backend/controllers/web_server.py`.
- [x] Modify `backend/risk/risk.py`:
  - `calculate_position_metrics` (JPY PnL conversion, cost_usd, margin_used, unrealized_pct)
  - `calculate_potential_loss` (symbol parameter / JPY conversion)
  - `reserve_entry` & `reserve_portfolio_entry` (strict 8 ceiling, relaxed second_requires_protected)
- [x] Modify `backend/services/position_evaluator.py`:
  - `_apply_small_profit_protection` (JPY r_initial_usd, atr_usd, min_breath_usd, floor_price delta, legacy peak pnl auto-heal)
- [x] Modify `backend/controllers/web_server.py`:
  - `_handle_api_status` (max_loss_usd JPY conversion, multi-position loop support)
- [x] Verify syntax and logic via static analysis.
- [x] Confirm gold module untouched and zero tests/ files created.
- [x] Write `handoff.md` and send completion message to parent.
