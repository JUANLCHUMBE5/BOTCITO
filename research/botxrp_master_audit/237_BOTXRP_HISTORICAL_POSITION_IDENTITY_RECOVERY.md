# 237 — BOTXRP Historical Position Identity Recovery

- **Alcance:** `835` registros `desync` en `trades` (PostgreSQL `trading_bot`, modo solo lectura).
- **Resultado:**
  - `exact_id` (coincidencia exacta por `parent_ticket`, `deal_id` o `order_id` contra MT5): **`0` / `835`**.
  - `sym_candidate` (coincidencia por símbolo en el histórico MT5): **`835` / `835`**.
- **Regla de integridad:** Al no haber coincidencia exacta de IDs en esos `835` registros, permanecen clasificados como `QUARANTINED` (no se aceptan coincidencias ambiguas como `VERIFIED`, ni se modifica PostgreSQL operativo).
