# BRIEFING — 2026-09-08T02:37:00Z

## Mission
Investigate R1 (JPY PnL Math conversion in risk.py, position_evaluator.py, web_server.py) and R4 (Global 8-position limit in risk.py).

## 🔒 My Identity
- Archetype: explorer
- Roles: Backend Pipeline Explorer
- Working directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_1
- Original parent: ab58faae-a4f7-41e3-bf62-ce49810f92fb
- Milestone: Explorer Survey M1 & M4

## 🔒 Key Constraints
- Read-only investigation — do NOT implement
- Base directory: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot
- Read ORIGINAL_REQUEST.md first
- CERO pruebas test en tests/. Todo directamente en código de producción cuando se implemente.
- Mantener las reglas y estrategias de backend/modules/gold/ 100% intactas.

## Current Parent
- Conversation ID: df2b3baf-bf6b-4d60-ba7b-c984f46e748d
- Updated: 2026-09-08T02:37:00Z

## Investigation State
- **Explored paths**:
  - `backend/risk/risk.py`: lines 52-70, 91-116, 166-174
  - `backend/services/position_evaluator.py`: lines 42-45, 60-174, 453-456, 587-590
  - `backend/controllers/web_server.py`: lines 206-367
  - `backend/execution/execution.py`: lines 205-235, 280-310, 420-465
- **Key findings**:
  - `backend/risk/risk.py`: `calculate_position_metrics` has initial JPY PnL division, but fallback margin uses JPY `cost_usdt` distorting %; `calculate_potential_loss` outputs JPY; `reserve_portfolio_entry` needs explicit `min(maximum, 8)` ceiling and score-based flexibilization for `second_requires_protected`.
  - `backend/services/position_evaluator.py`: `_apply_small_profit_protection` has critical bugs where `r_initial_usd`, `atr_usd`, and `min_breath_usd` remain in JPY (~300-600), blocking activation (< 2.16 USD); and `floor_price` adds `floor_usd / units` without multiplying by price, giving < 1 cent protection instead of real USD floor.
  - `backend/controllers/web_server.py`: `max_loss_usd` at line 266 does not divide by `current_price` on JPY pairs, exaggerating account risk % by 150x (showing 60% instead of 0.39%). Single-position call needs multi-position support.
- **Unexplored areas**: None within scope; survey complete.

## Key Decisions Made
- Fully documented exact line numbers, formulas, and before/after code proposals in `handoff.md`.

## Artifact Index
- handoff.md — 5-component handoff report
- DISPATCH.md — Log of received user/parent directives
- progress.md — Liveness heartbeat and status log
