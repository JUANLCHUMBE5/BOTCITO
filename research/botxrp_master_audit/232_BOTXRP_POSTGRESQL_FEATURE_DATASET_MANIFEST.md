# 232 — BOTXRP PostgreSQL Feature & Dataset Manifest

- **Conteos reales actualizados (2026-12-05, solo lectura):**
  - `positions`: `828`
  - `trades`: `3,362` (`835` `desync` excluidos/cuarentena)
  - `prices`: `1,661,607`
  - `account_snapshots`: `1,632,296`
  - `audit_events`: `160,865`
  - `RAG`: `581` experiencias (`rag_trade_memory.json`)
- **Separación causal:** Features pre-decisión (`context_json` + `prices <= opened_at`) estrictamente separadas de etiquetas post-cierre (`MT5 net_profit`).
