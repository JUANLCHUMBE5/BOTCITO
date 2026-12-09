# 55 — Reporte de Integración P0 y Reinicio Controlado en Demo (BOTXRP)

**Fecha:** 2026-12-04 (America/Lima)  
**Repositorio operativo:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot`  
**Rama experimental origen:** `exp/p0-backtester-v4` (`xrp-trading-bot-exp`, commit `d92ca1c` + fix de firma `storage.get_open_positions(account.name)` en `main.py`)  
**Modo activo:** `demo` | **Estrategia activa:** `zone_bos_retest` | **Experiment:** `enabled: false`

---

## 1. Respaldo y Protección Previa

Se creó y verificó restauración de respaldo completo en `backups/pre_p0_20261204/`:
- `settings.json`, `rag_trade_memory.json`, `models/`, `code_snapshot/` (`backend/`, `tests/`, `main.py`), `main_working_tree.patch`.
- `postgres_backup.json` (`positions: 823`, `trades: 3343`, `audit_events: 157815`, `circuit_breaker_state: 0`).

---

## 2. Validación Cruzada (Codex CLI + Pytest)

1. **Codex CLI (`codex exec --sandbox read-only`)**: veredicto **APROBADO** sobre `d92ca1c`:
   - `trader.py` pasa `tick_value`, `tick_size` y `jpy_usd_rate` (respaldo `USDJPYm` via `get_last_price`) a `calculate_position_metrics`.
   - `execution.py` aplica `hard_max_lot = 0.04` a todas las ramas de dimensionamiento (fijo y por riesgo) y valida `quantity > hard_max_lot + 1e-9` post-normalización; los 6 mercados activos fijan `min_trade_volume_lots: 0.01` y `max_trade_volume_lots: 0.04`.
   - `config/settings.json` mantiene `trading_mode: "demo"`, `strategy_mode: "zone_bos_retest"` y `experiment.enabled: false`.
2. **Pytest en `xrp-trading-bot` (tras el ajuste final en `main.py`)**: `229 passed, 1 warning in 70.60s` (`0` fallos, `0` pruebas excluidas).

---

## 3. Cambios Integrados (Exclusivamente P0)

- `backend/storage/db_schema.py` y `backend/storage/storage.py`: columnas `position_id`, `parent_ticket`, `deal_id` en `trades` (migración idempotente verificada en PostgreSQL), cuarentena de outliers (`is_corrupted_trade_outlier`) y consolidación de parciales (`consolidate_partial_trades`).
- `backend/execution/exchange_client.py`: código `-6` en `IPC_ERROR_CODES`, mapeo `DEAL_REASON_*`, `deal_id`/`position_id` en `get_position_close_summary`.
- `backend/risk/risk.py` y `backend/services/trader.py`: bucket `EUR_EXPOSURE` (`EURUSDm`, `EURJPYm`), conversión dinámica JPY en `calculate_potential_loss` (sin tasa fija `150.0`), y soporte `tick_value`/`tick_size`/`jpy_usd_rate` en `calculate_position_metrics`.
- `backend/execution/execution.py` y `backend/config/config.py`: `hard_max_lot` (`max_trade_volume_lots: 0.04`, `min_trade_volume_lots: 0.01`) en todas las ramas + trazabilidad de cierre (`position_id`, `parent_ticket`, `deal_id`).
- `backend/services/position_evaluator.py`: protección defensiva persistente de SL tras `ladder_step > 0 and not breakeven_armed`.
- `main.py`: instanciación de workers únicamente para símbolos con `execution_enabled: true` o con posiciones abiertas en DB del modo activo (eliminando los 14 workers ociosos).

**Excluido de Demo (permanece en Shadow Lab):** `PDH/PDL`, `Trend Following — XAUUSD`, `ZBR optimizado — USTEC`, `SMC/ICT 49–53`, `RAG Experience v3 24D`, `ML v4` y cambios experimentales de salidas (`54`).

---

## 4. Reinicio Controlado y Verificación en Vivo

- **Proceso previo detenido limpiamente:** `task-2917` cancelado a las `00:59:42` Lima; verificado `0` procesos duplicados de `main.py`.
- **Nueva instancia única iniciada:** `task-3473` (PID launcher `36808` -> worker `22696`, inicio `2026-12-04 01:00:33` Lima).
- **Workers activos confirmados (6/6):** `EURUSDm`, `EURJPYm`, `XAUUSDm`, `USTECm`, `US30m`, `US500m`.
- **Estado de servicios:**
  - PostgreSQL `127.0.0.1:5433` (`trading_bot`): conectado; columnas `['deal_id', 'parent_ticket', 'position_id']` presentes en `trades`.
  - RAG Memory: `568` arquetipos cargados al arranque -> `576` tras reconciliar cierres recientes.
  - MT5 (`480694529` en `Exness-MT5Trial11`): sesión verificada; Dashboard en `http://localhost:8082`.
- **Inventario MT5 pre-reinicio (`00:58:49`) vs post-reinicio (`01:02:27`):**
  - Pre-reinicio: `Balance $205.19 | Equity $294.38 | Flotante +$89.19 | 8 posiciones abiertas` (todas con SL/TP válidos).
  - Post-reinicio: las 8 posiciones previas cerraron con ganancia en MT5 (`Balance $301.08`), fueron reconciliadas en PostgreSQL y RAG (`569..576`), y la primera nueva entrada bajo P0 (`Ticket 792696983 EURUSDm SELL`) se ejecutó con **`0.04` lotes** (`sl=1.08267`, `tp=1.07555`), confirmando el tope `max_trade_volume_lots: 0.04` en vivo.

---

## 5. Rollback

En caso de incidencia, detener `task-3473` y restaurar `backups/pre_p0_20261204/code_snapshot/` + `backups/pre_p0_20261204/settings.json` (y `postgres_backup.json` solo si se requiere revertir estado de BD).
