# 101 — Despliegue Controlado en Demo (`BOTXRP V2.1` Fases 1–3)

**Fecha:** 2026-12-04 (America/Lima / `2026-12-04T19:00:19Z` UTC)  
**Repositorio operativo:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot` (commit `92e6531` + P0 + V2.1 Fases 1–3 aditivas)  
**Instancia Demo activa:** `task-3997` (PID launcher `39532` / worker `21324`, RAM `~227.5 MB`)  
**Freeze Timestamp Prospectivo:** `2026-12-04T18:55:00Z`

---

## 1. Verificaciones Previas al Reinicio (1–10)

1. **MT5 y PostgreSQL:** `Balance $330.61 | Equity $330.61 | Open 0` (`pg_open=0`, `positions=828`, `trades=3362`, `audit_events=159630`).
2. **Respaldo y restauración aislada:** `backups/pre_v21_20261204/` (`cfg_sha=5a3daccf07969f06`, `215` archivos en `code_snapshot/`, `settings.json`, `rag_trade_memory.json`, `pre_v21_snapshot.json`) verificado en directorio temporal aislado.
3. **Integridad de Champion:** Diff vacío (`0` cambios) en `trader.py`, `execution.py`, `main.py` y `config/settings.json` (`trading_mode="demo"`, `strategy_mode="zone_bos_retest"`, `experiment.enabled=false`).
4. **Validación cruzada:** `pytest` completo en `xrp-trading-bot` **`266 passed, 1 warning in 103.74s`** (`0` fallos); Codex CLI (`task-3970`, `task-3979`, `task-3983`) **`APROBADO PARA REINICIO DEMO`**.

---

## 2. Componentes Sincronizados (Exclusivamente Fases 1–3)

- **Fase 1:** `backend/controllers/dashboard_queries.py`, `backend/controllers/web_server.py`, `backend/controllers/fastapi_server.py`, `backend/services/mt5_notion_sync.py`.
- **Fase 2:** `backend/risk/portfolio_profit.py`, `backend/risk/portfolio_profit_observer.py`.
- **Fase 3:** `backend/services/prospective_shadow_runner.py`, `backend/signals/adaptive_router.py`, `backend/risk/adaptive_capital.py`, `backend/intelligence/rag_memory.py` (solo función aditiva `evaluate_causal_rag_veto`).

---

## 3. Verificación Post-Reinicio

- **Instancia única (`task-3997`):** `task-3754` detenido limpiamente sin procesos duplicados.
- **Workers activos (6/6):** `EURUSDm`, `EURJPYm`, `XAUUSDm`, `USTECm`, `US30m`, `US500m`.
- **RAG y Servicios:** `581` arquetipos cargados; PostgreSQL `127.0.0.1:5433` conectado; MT5 `480694529` en `Exness-MT5Trial11` enlazado; Dashboard `:8082` operativo.
- **Rollback:** Detener `task-3997` sin cerrar posiciones y restaurar `backups/pre_v21_20261204/`.
