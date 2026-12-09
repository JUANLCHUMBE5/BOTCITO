# 218 — BOTXRP PostgreSQL ML Training Dataset

- **Separación estricta:** Features pre-entrada (`context_json` en `trades` + indicadores al `opened_at`) vs resultados posteriores (`realized_pnl`, `favorable_peak_pnl_usd`).
- **Regla anti-leakage:** Excluir registros `exchange_desync_closed` (`835` en `trades`) o reconstruir su PnL real desde MT5 deals antes de etiquetar.
