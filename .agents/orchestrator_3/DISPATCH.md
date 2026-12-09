## 2026-09-08T02:31:04Z
You are the Project Orchestrator for the XRP Trading Bot project.

Your working directory is:
c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\orchestrator_3

The verbatim user request is stored in:
c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.agents\ORIGINAL_REQUEST.md
and
c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\ORIGINAL_REQUEST.md

Please review the latest request dated 2026-09-08T02:28:03Z and execute the project according to all requirements:

## Requirements:
### R1. Corrección Matemática de PnL en Pares JPY (USDJPYm)
- En backend/risk/risk.py (calculate_position_metrics), backend/services/position_evaluator.py y backend/controllers/web_server.py:
  - En pares donde la divisa de cotización es JPY (ej. USDJPYm), el resultado de (entry - current) * quantity * contract_size viene en Yenes japoneses. Convertir siempre a USD dividiendo entre current_price.
  - Evitar que 240 JPY se muestren en el dashboard web como +$240.00 USD (la ganancia real comprobada es de +$2.16 USD cuando cerró en MT5).
  - Corregir el cálculo de favorable_peak_pnl_usd para que las protecciones automáticas de break-even y profit lock evalúen dólares reales y no yenes.

### R2. Soporte de Multi-Posiciones en Base de Datos y Almacenamiento
- En backend/storage/db_schema.py y PostgreSQL/SQLite:
  - Eliminar la restricción UNIQUE (account_name, symbol) en la tabla positions para permitir múltiples posiciones abiertas del mismo símbolo.
  - Asegurar unicidad o indexación por (account_name, entry_order_id) o ticket de orden MT5.
  - En backend/storage/storage.py:
    - Actualizar upsert_position para manejar conflictos por ticket/order_id en lugar de solo por símbolo.
    - Implementar get_open_positions_for_symbol(account_name, symbol) y optimizar get_open_positions(account_name) para retornar todas las posiciones activas reales.

### R3. Multi-Entradas por Mercado (3 a 4 Operaciones) y Hedging Bidireccional
- En backend/services/trader.py:
  - Eliminar el bloqueo if position is not None: que saltaba _evaluate_signals cuando ya existía una posición previa.
  - Gestionar todas las posiciones abiertas del símbolo en el ciclo (for pos in open_positions:).
  - Permitir que si un mercado (ej. Bitcoin, Oro, etc.) tiene buen momentum y señales de alta probabilidad, pueda abrir 2, 3 o 4 operaciones.
  - Permitir cobertura bidireccional (hedging): si el mercado presenta una oportunidad de scalping en dirección contraria a una macro posición protegida, permitir la entrada sin bloquear ni forzar el cierre de la opuesta.

### R4. Techo Global Inviolable de 8 Operaciones Máximas en la Cuenta
- En backend/risk/risk.py (reserve_portfolio_entry):
  - Controlar de forma estricta que la suma total de posiciones abiertas en todos los mercados no supere jamás las 8 operaciones: occupied = open_positions + pending_entries < 8.
  - Si ya hay 8 operaciones abiertas en la cuenta, se rechaza cualquier nueva entrada hasta que se libere un slot.
  - Flexibilizar las condiciones de second_requires_protected para no bloquear entradas de alta convicción dentro del límite de 8.

### R5. Preservación del Oro e Integridad de Producción
- Mantener las reglas y estrategias de backend/modules/gold/ 100% intactas.
- Todas las operaciones con volumen base configurado en 0.02 lotes.
- CERO archivos en carpetas de tests/. Todo directamente en código de producción.
