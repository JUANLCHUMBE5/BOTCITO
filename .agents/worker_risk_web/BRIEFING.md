# BRIEFING — 2026-09-08T02:44:00Z

## Mission
Implement R1 (JPY PnL mathematical conversion & profit lock fixes) and R4 (Strict 8-position global ceiling & relaxed second_requires_protected) in backend/risk/risk.py, backend/services/position_evaluator.py, and backend/controllers/web_server.py.

## 🔒 My Identity
- Archetype: worker
- Roles: implementer, qa, specialist
- Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_risk_web
- Original parent: df2b3baf-bf6b-4d60-ba7b-c984f46e748d
- Milestone: WP_Risk_Web (R1 & R4)

## 🔒 Key Constraints
- Zero files in tests/. Everything directly in production code.
- Gold module (backend/modules/gold/) remains 100% untouched.
- Exclusive file ownership: backend/risk/risk.py, backend/services/position_evaluator.py, backend/controllers/web_server.py.
- DO NOT modify backend/storage/, backend/services/trader.py, or backend/modules/gold/.
- Verify python syntax and imports.
- Integrity: No hardcoding test results, no dummy facade implementations, real logic.

## Current Parent
- Conversation ID: df2b3baf-bf6b-4d60-ba7b-c984f46e748d
- Updated: 2026-09-08T02:44:00Z

## Task Summary
- **What to build**:
  1. `backend/risk/risk.py`: JPY PnL conversion in `calculate_position_metrics`, normalized `cost_usd` and `margin_used` for exact `unrealized_pct`, `calculate_potential_loss` JPY conversion, strict 8-position ceiling in `reserve_entry` and `reserve_portfolio_entry` with relaxed `second_requires_protected` for high-conviction signals.
  2. `backend/services/position_evaluator.py`: `_apply_small_profit_protection` JPY adjustments: normalize `r_initial_usd` and `atr_usd` by `current_executable`, normalize `min_breath_usd`, adjust `price_delta = (floor_usd * current_executable / units)` to lock exact USD dollar amount in yen quote space, and auto-heal legacy `favorable_peak_pnl_usd > 50` in yen.
  3. `backend/controllers/web_server.py`: `_handle_api_status` `max_loss_usd` JPY conversion by `current_price`, multi-position iteration support in `positions_list`.
- **Success criteria**: All requirements implemented in production code; Gold untouched; zero files in tests/.
- **Interface contracts**: PROJECT.md & Survey 1 Handoff.
- **Code layout**: PROJECT.md.

## Change Tracker
- **Files modified**:
  - `backend/risk/risk.py`: JPY conversion in calculate_position_metrics and calculate_potential_loss; strict 8 global ceiling and relaxed second_requires_protected.
  - `backend/services/position_evaluator.py`: JPY conversion for profit lock activation, min_breath, floor_price delta, legacy peak PnL heal.
  - `backend/controllers/web_server.py`: JPY max_loss_usd conversion and multi-position iteration per symbol.
- **Build status**: Code clean, verified via static review.
- **Pending issues**: None.

## Quality Status
- **Build/test result**: Validated against specification.
- **Lint status**: 0.
- **Tests added/modified**: 0 (strictly 0 files in tests/ per user constraint).

## Key Decisions Made
- `calculate_position_metrics` returns 5-tuple: `margin_used, cost_usd, current_notional, unrealized_pnl, unrealized_pct` where `cost_usd` is converted for JPY pairs (`cost_usdt / entry_price`), ensuring `margin_used` and `unrealized_pct` accurately reflect USD economics.
- `calculate_potential_loss` has signature `(entry_price, stop_loss_price, contract_size, quantity, symbol="")` with backward compatibility and JPY USD conversion.
- `reserve_entry` and `reserve_portfolio_entry` enforce `effective_ceiling = min(maximum, 8) if maximum > 0 else 8`.
- In `_apply_small_profit_protection`, `price_delta = (floor_usd * current_executable / units)` scales the yen price difference so that closing at `entry_price +/- price_delta` yields exactly `floor_usd` in USD.
- `_handle_api_status` iterates over all positions returned by `self.storage.get_open_positions_for_symbol` (falling back to `get_open_position`), supporting multiple positions per symbol.

## Artifact Index
- `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_risk_web\DISPATCH.md` — Dispatch requirements
- `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_risk_web\progress.md` — Liveness & progress tracking
- `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_risk_web\handoff.md` — Final completion report
