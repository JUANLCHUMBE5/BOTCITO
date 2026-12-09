# 212 — BOTXRP Historical Performance Intelligence

- **Fecha:** 2026-12-05
- **Fuente:** PostgreSQL `trading_bot` (`positions: 828`, `trades: 3,362`) en modo solo lectura.
- **Ventanas (`positions`):** `24h=0`, `7d=501`, `14d=684`, `30d=684`, `90d=794`, `Total=828` (`2026-08-23` a `2026-12-04`).
- **Por modo:** `demo=693` (`+263.20 USD`), `paper=71`, `real=64`.
- **Inconsistencias detectadas:** `835` registros en `trades` con `reason ILIKE '%desync%'` (`exchange_desync_closed`). Se requiere consolidar cierres parciales por `position_id`/`parent_ticket` y reconciliar contra `mt5.history_deals_get`.
