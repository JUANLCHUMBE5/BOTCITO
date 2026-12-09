# 217 — BOTXRP PostgreSQL Historical Data Audit

- **Base de datos:** PostgreSQL `127.0.0.1:5433`, `trading_bot` (modo solo lectura).
- **Tablas y conteos reales:**
  - `account_snapshots`: `1,630,391`
  - `prices`: `1,659,706`
  - `audit_events`: `160,841`
  - `trades`: `3,362` (`835` con `reason ILIKE '%desync%'`)
  - `positions`: `828` (`2026-08-23` a `2026-12-04`)
  - `paper_balance_adjustments`: `1`
  - `circuit_breaker_state`: `0`, `news_events`: `0`, `xrp_market_history`: `0`
- **Calidad:** `updated_at` es `timestamp` y `opened_at` es `text`. Se requiere reconciliación con `mt5.history_deals_get` para corregir `exchange_desync_closed` en datasets experimentales sin alterar las tablas operativas.
