# 227 — BOTXRP PostgreSQL vs. MT5 Reconciliation

- **Fecha:** 2026-12-05
- **MT5 (`480694529`):** `1,470` deals, `1,464` órdenes -> **`673` posiciones cerradas consolidadas** (`Neto=+165.61 USD`).
- **PostgreSQL (`trading_bot`, solo lectura):** `positions=828`, `trades=3,362`, de los cuales **`835`** tienen `reason ILIKE '%desync%'`.
- **Clasificación:**
  - `VERIFIED`: `13` tickets únicos con `parent_ticket` poblado en `trades` y coincidencia `13/13` en MT5.
  - `RECONCILED`: `660` posiciones cerradas consolidadas adicionales en MT5 (`history_deals_get`) que sirven como fuente de verdad de PnL neto.
  - `QUARANTINED` / `UNRESOLVED`: `835` registros `desync` en `trades` sin `parent_ticket` poblado; excluidos de entrenamiento ML directo hasta completar mapeo por timestamp/símbolo.
