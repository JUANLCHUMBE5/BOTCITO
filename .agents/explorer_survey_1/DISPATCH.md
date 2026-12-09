## 2026-09-08T02:31:44Z

# Explorer Survey 1 Task: R1 (JPY PnL Math) & R4 (Risk Global 8-Position Limit)

Investigate:
1. `backend/risk/risk.py`:
   - Inspect `calculate_position_metrics`: how floating PnL is calculated. How is contract_size, quantity, price delta handled? Where is JPY conversion needed?
   - Inspect `favorable_peak_pnl_usd` tracking and break-even / profit lock logic.
   - Inspect `reserve_portfolio_entry`: how `occupied` is calculated, current portfolio limits, `second_requires_protected` rules.
2. `backend/services/position_evaluator.py`:
   - Inspect where PnL or metrics are calculated / evaluated for JPY pairs.
3. `backend/controllers/web_server.py`:
   - Inspect endpoints returning open positions and PnL (REST & WebSocket). How is PnL serialized/formatted?

Report findings, line numbers, exact code structures, and implementation recommendations to `handoff.md`.
