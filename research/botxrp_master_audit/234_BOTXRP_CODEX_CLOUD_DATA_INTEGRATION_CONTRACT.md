# 234 — BOTXRP Codex Cloud Data Integration Contract

- **Esquema real PostgreSQL (sin credenciales):** `positions` (33 cols, `updated_at` timestamp, `opened_at` text), `trades` (15 cols, `parent_ticket`, `deal_id`, `reason`), `prices`, `account_snapshots`, `audit_events`.
- **Formato de reconciliación MT5:** Agrupación por `position_id` sobre `history_deals_get`, `net = profit + commission + swap`, clasificación `VERIFIED` / `RECONCILED` / `QUARANTINED` / `UNRESOLVED`.
- **Privacidad:** `0` datos privados o credenciales publicados en GitHub.
