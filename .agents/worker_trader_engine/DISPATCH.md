# Task: WP_Trader_Hedging (R3 Multi-Entries 3-4 per market & Bidirectional Hedging)

## Working Directory
`c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_trader_engine`

## References
- `ORIGINAL_REQUEST.md`: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\ORIGINAL_REQUEST.md
- Survey 3 Handoff: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\explorer_survey_3\handoff.md
- Worker Storage DB Handoff: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\worker_storage_db\handoff.md
- `PROJECT.md`: c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\orchestrator_3\PROJECT.md

## File Ownership
You EXCLUSIVELY own and modify:
- `backend/services/trader.py`

DO NOT modify any other files (specifically, do NOT touch `backend/modules/gold/` or `backend/storage/` or `backend/risk/`).
DO NOT create any files in `tests/` directory.

## Mandatory Integrity Warning
DO NOT CHEAT. All implementations must be genuine. DO NOT hardcode test results, create dummy/facade implementations, or circumvent the intended task. A auditor will independently verify your work. Integrity violations WILL be detected and your work WILL be rejected.

## Requirements to Implement in `backend/services/trader.py`:
1. **Multi-Position Fetch & Management in `_run_once`**:
   - Obtener todas las posiciones abiertas del símbolo con:
     `open_positions = self.storage.get_open_positions_for_symbol(self.account.name, self.symbol)`
   - En circuit breaker:
     Iterar sobre todas las posiciones abiertas y cerrarlas:
     `for p in open_positions: self.executor.close_position_quantity(p, close_price, p.quantity, "circuit_breaker", self.state)`
   - En el ciclo normal:
     - Gestionar todas las posiciones abiertas del símbolo:
       `for p in open_positions: self._manage_open_position(p, live_row, closed_frame, market_context)`
     - Re-consultar inmediatamente después del bucle de gestión:
       `open_positions = self.storage.get_open_positions_for_symbol(self.account.name, self.symbol)`
       para refrescar el estado tras posibles cierres por TP/SL/trailing.
2. **Eliminar Bloqueo de Señales (Permitir Multi-Entradas de 3 a 4 Operaciones)**:
   - ELIMINAR el bloque `if position is not None: ... else: self._evaluate_signals(...)` que impedía evaluar señales cuando ya había una posición abierta.
   - Permitir evaluar señales (`self._evaluate_signals(closed_frame, signal_row, market_context)`) siempre que:
     - El símbolo tenga menos de 4 posiciones abiertas (`len(open_positions) < 4`).
     - El total de posiciones de la cuenta sea menor al límite global (`len(all_account_positions) < 8`).
   - Esto permite que mercados con fuerte momentum y alta probabilidad abran 2, 3 o hasta 4 operaciones simultáneas.
3. **Cobertura Bidireccional (Hedging)**:
   - MT5 y la cuenta están configurados en modo hedging.
   - En `_evaluate_signals`:
     - NO bloquear una señal LONG por el hecho de tener una posición SHORT abierta, ni bloquear una señal SHORT si hay un LONG abierto (por ejemplo, si hay una oportunidad de scalping en contra de una posición macro protegida).
     - NO forzar el cierre de la posición opuesta. Ambas posiciones coexisten de manera independiente con sus propios tickets, SL y TP.
4. **Reconciliación y Restauración de Múltiples Posiciones No Rastreadas**:
   - En `_restore_untracked_exchange_position` o donde se sincronice con MT5:
     - Si hay múltiples posiciones activas en MT5 que no están en la BD local, restaurar todas las posiciones no rastreadas (iterando sobre las posiciones de MT5) en lugar de restaurar solo la primera.
5. **Preservación del Oro e Integridad**:
   - Mantener las reglas y estrategias de `backend/modules/gold/` 100% intactas.
   - Volumen base configurado en 0.02 lotes.
   - CERO archivos en `tests/`.

Implement directly in `backend/services/trader.py`, verify syntax and imports via Python execution, and write report to `handoff.md`.

## 2026-09-08T02:45:32Z
Received invocation:
- File ownership: `backend/services/trader.py`
- R3: Multi-entries 3-4 per market & bidirectional hedging
- Loop all open positions
- Refresh open_positions after management
- Remove single-position blocker (len(open_positions) < 4 and portfolio ceiling < 8)
- Support bidirectional hedging
- Restore all untracked MT5 positions
- Verify syntax/imports
- Zero files in tests/, Gold module 100% untouched.

