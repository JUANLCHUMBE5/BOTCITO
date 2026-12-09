# Task: WP_Risk_Web (R1 JPY PnL Math & R4 8-Position Global Ceiling)

## Working Directory
`c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_risk_web`

## References
- `ORIGINAL_REQUEST.md`: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\ORIGINAL_REQUEST.md
- Survey 1 Handoff: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_1\handoff.md
- `PROJECT.md`: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\orchestrator_3\PROJECT.md

## File Ownership
You EXCLUSIVELY own and modify:
- `backend/risk/risk.py`
- `backend/services/position_evaluator.py`
- `backend/controllers/web_server.py`

DO NOT modify any other files (specifically, do NOT touch `backend/modules/gold/` or `backend/storage/` or `backend/services/trader.py`).
DO NOT create any files in `tests/` directory.

## Mandatory Integrity Warning
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

## Requirements to Implement:
### 1. `backend/risk/risk.py`:
- `calculate_position_metrics`:
  - En pares con cotización en JPY (ej. USDJPYm), convertir `unrealized_pnl` dividiendo entre `current_price`.
  - Normalizar `cost_usd = position.cost_usdt / (position.entry_price if position.entry_price > 0 else current_price)` para pares JPY.
  - Asegurar que `margin_used` use `cost_usd` cuando `position.margin_used_usdt <= 0`, para que `unrealized_pct` sea porcentualmente exacto en USD.
  - Retornar: `margin_used, cost_usd, current_notional, unrealized_pnl, unrealized_pct`.
- `calculate_potential_loss`:
  - Si el símbolo contiene "JPY" y `entry_price > 0`, convertir la pérdida a USD dividiendo entre `entry_price`.
- `reserve_portfolio_entry`:
  - Imponer el techo global inviolable de 8 operaciones: `effective_ceiling = min(maximum, 8) if maximum > 0 else 8`.
  - Si `occupied = open_positions + self.pending_entries >= effective_ceiling`: rechazar la reserva (`return False, f"techo global de posiciones alcanzado ({occupied}/{effective_ceiling})"`).
  - Flexibilizar las condiciones de `second_requires_protected` y `third_requires_protected`: si la señal tiene alta convicción (`score >= second_min_score`), no bloquear por falta de protección previa.

### 2. `backend/services/position_evaluator.py`:
- En `_apply_small_profit_protection`:
  - Detectar `is_jpy = "JPY" in position.symbol.upper()`.
  - Si `is_jpy` y `current_executable > 0`:
    - Normalizar `r_initial_usd /= current_executable` y `atr_usd /= current_executable` para que `activation` esté en USD reales.
    - Normalizar `min_breath_usd /= current_executable` para que no destruya `dynamic_floor_usd`.
    - Calcular `price_delta = (floor_usd * current_executable / units) if units > 0 else 0.0`. Al mover el SL (`floor_price = entry + price_delta` para LONG, o `entry - price_delta` para SHORT), asegurar que el SL en yenes asegure exactamente los dólares de `floor_usd`.
  - Proteger contra `favorable_peak_pnl_usd` heredados que pudieran venir en yenes (si `is_jpy and position.favorable_peak_pnl_usd > 50`, dividirlo preventivamente por `current_executable`).

### 3. `backend/controllers/web_server.py`:
- En `_handle_api_status`:
  - `max_loss_usd`: si `"JPY" in pos.symbol.upper()` y `current_price > 0`, convertir `max_loss_usd /= current_price`.
  - Asegurar que el dashboard web muestre el riesgo y PnL en dólares reales para pares JPY.
  - Al armar `positions_list`, soportar múltiples posiciones iterando sobre todas las posiciones del símbolo/cuenta.

Implement the changes directly in production code, verify python syntax/imports, and report your findings in `handoff.md`.

## 2026-09-08T02:39:17Z
Caller: parent (df2b3baf-bf6b-4d60-ba7b-c984f46e748d)
Message:
You are worker_risk_web.
Your working directory is: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_risk_web
Read the task in: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_risk_web\DISPATCH.md
Also MUST read ORIGINAL_REQUEST.md at: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\ORIGINAL_REQUEST.md
Also read PROJECT.md at: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\orchestrator_3\PROJECT.md
Also read Survey 1 Handoff at: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_1\handoff.md

Your exclusive file ownership:
- backend/risk/risk.py
- backend/services/position_evaluator.py
- backend/controllers/web_server.py

Implement R1 (JPY PnL mathematical conversion & profit lock fixes) and R4 (Strict 8-position global ceiling & relaxed second_requires_protected).
Ensure:
- Zero files in tests/. Everything directly in production code.
- Gold module (backend/modules/gold/) remains 100% untouched.
- Verify python syntax and imports via run_command.
- Write your completion report to c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_risk_web\handoff.md and report back via send_message.
