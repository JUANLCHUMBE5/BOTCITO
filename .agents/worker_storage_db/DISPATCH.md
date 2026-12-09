# Task: WP_Storage_DB (R2 Multi-Position Support in Database & Storage)

## Working Directory
`c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_storage_db`

## References
- `ORIGINAL_REQUEST.md`: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\ORIGINAL_REQUEST.md
- Survey 2 Handoff: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_2\handoff.md
- `PROJECT.md`: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\orchestrator_3\PROJECT.md

## File Ownership
You EXCLUSIVELY own and modify:
- `backend/storage/db_schema.py`
- `backend/storage/storage.py`
- `backend/execution/execution.py` (specifically paper mode order ID generation)

DO NOT modify any other files (specifically, do NOT touch `backend/modules/gold/` or `backend/risk/` or `backend/services/trader.py`).
DO NOT create any files in `tests/` directory.

## Mandatory Integrity Warning
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

## Requirements to Implement:
### 1. `backend/storage/db_schema.py`:
- Asegurar que no exista ninguna restricción `UNIQUE (account_name, symbol)` activa en la tabla `positions` ni en SQLite ni en PostgreSQL.
- Ejecutar migraciones automáticas seguras si es necesario:
  - En PostgreSQL: `ALTER TABLE positions DROP CONSTRAINT IF EXISTS positions_account_name_symbol_key`.
  - Crear índices B-tree no únicos o seguros para rendimiento:
    - `CREATE INDEX IF NOT EXISTS idx_positions_account_order ON positions (account_name, entry_order_id);`
    - `CREATE INDEX IF NOT EXISTS idx_positions_account_symbol_status ON positions (account_name, symbol, status);`
    - `CREATE INDEX IF NOT EXISTS idx_positions_account_status ON positions (account_name, status);`

### 2. `backend/storage/storage.py`:
- `upsert_position`:
  - ELIMINAR el fallback destructivo que buscaba posiciones abiertas solo por `(account_name, symbol, side, status='OPEN')` cuando `entry_order_id` era nuevo.
  - La coincidencia de posición para actualización debe realizarse prioritariamente por `(account_name, entry_order_id)` o por `id`.
  - Si viene un `entry_order_id` nuevo y no existe ninguna fila con ese `(account_name, entry_order_id)`, DEBE INSERTAR una nueva posición independiente, permitiendo que existan 2, 3 o 4 posiciones abiertas simultáneas del mismo símbolo.
- `get_open_positions_for_symbol(account_name: str, symbol: str) -> list[Position]`:
  - Retornar todas las posiciones con `status = 'OPEN'` para esa cuenta y símbolo ordenadas por `opened_at ASC`.
- `get_open_positions(account_name: str) -> list[Position]`:
  - Retornar todas las posiciones abiertas reales de la cuenta sin omitir duplicados por símbolo.
- `get_open_position(account_name: str, symbol: str, entry_order_id: str | None = None) -> Position | None`:
  - Si se proporciona `entry_order_id`, retornar esa posición específica.
  - Si no, retornar la primera posición abierta para mantener retrocompatibilidad.
- `close_position(account_name: str, symbol: str, entry_order_id: str | None = None) -> None`:
  - Asegurar que cierre la posición identificada por `entry_order_id` (o la más antigua si no se pasa ticket).

### 3. `backend/execution/execution.py`:
- En `execute_order` para modo PAPER (o donde se genere la orden si `trading_mode != "real"`):
  - Asegurar que `order_id` nunca sea `None` ni vacío; si no viene ticket de exchange, generar un ID sintético único (ej. `f"paper_{symbol}_{direction}_{int(time.time()*1000)}"`) para que cada orden paper tenga su propio `entry_order_id` y no colisione en `upsert_position`.

Implement the changes directly in production code, verify python syntax/imports, and report your findings in `handoff.md`.

## 2026-09-08T02:39:17Z
You are worker_storage_db.
Your working directory is: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_storage_db
Read the task in: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_storage_db\DISPATCH.md
Also MUST read ORIGINAL_REQUEST.md at: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\ORIGINAL_REQUEST.md
Also read PROJECT.md at: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\orchestrator_3\PROJECT.md
Also read Survey 2 Handoff at: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_2\handoff.md

Your exclusive file ownership:
- backend/storage/db_schema.py
- backend/storage/storage.py
- backend/execution/execution.py (specifically paper mode order ID generation)

Implement R2 (Multi-position support in DB schema, indexes, ticket-based upsert_position, get_open_positions_for_symbol, paper order unique IDs).
Ensure:
- Zero files in tests/. Everything directly in production code.
- Gold module (backend/modules/gold/) remains 100% untouched.
- Verify python syntax and imports via run_command.
- Write your completion report to c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_storage_db\handoff.md and report back via send_message.

