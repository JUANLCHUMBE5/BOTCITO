# Auditoría de Arquitectura, ML y QA — `xrp-trading-bot` (Antigravity)

**Fecha:** 2026-12-12  
**Repositorio:** `C:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot`  
**Configuración auditada:** `exchange: exness`, `trading_mode: demo`, `strategy_mode: zone_bos_retest`, `timeframe: 1m`, 18 símbolos configurados (incluyendo `XAUUSDm`).

---

## 1. Resumen Ejecutivo y Alcance

- **Alcance:** Auditoría estática de `main.py`, `watchdog.py`, `bot/` (`controller.py`, `execution.py`, `reconciliation.py`, `signal_coordinator.py`, `trader.py` y shims), `backend/` (`controllers/`, `execution/`, `services/`, `risk/`, `storage/`, `intelligence/`, `ml/`, `application/`, `middleware/`), estado del pipeline ML (`data/models/entry_quality_report.json` y reportes por familia) y ejecución completa de la suite `pytest`.
- **Restricciones cumplidas:** No se modificó código ni configuración, no se alteró `trading_mode` y no se ejecutaron órdenes reales ni demo.
- **Nota de entorno (MCP Notion):** El servidor MCP de Notion (`notion_notion` / `notion-get-enabled-skills`) no estuvo disponible en esta sesión (solo `chrome-devtools-mcp`), por lo que no fue posible consultar las skills remotas en Notion. La auditoría se apoyó íntegramente en el repositorio local y en `AGENTS.md`, `docs/ARCHITECTURE.md`, `docs/CODEX_AUDIT_REPORT.md` y `docs/AUDITORIA_2026-09-05.md`.
- **Hallazgos previos verificados como resueltos (no repetidos):**
  - Validación de volumen mínimo/remanente en cierres parciales antes de persistir y soporte del prefijo `short_partial_tp_ladder` (`backend/execution/execution_closes.py:95,101-106,294-308`).
  - Persistencia de `initial_stop_loss_price` en `Position` (`backend/storage/models.py:38`).
  - Verificación del volumen cerrado reportado por MT5 antes de actualizar el estado local (`backend/execution/execution_closes.py:131-144`).

---

## 2. Auditoría de Arquitectura y Calidad de Código

### 2.1 `main.py`
- **[P0] Alerta de modo REAL omitida para Exness (`main.py:114-118`):**  
  `if config.trading_mode == "real" and config.exchange != "exness":` excluye explícitamente a `exness` (el exchange configurado en `config/settings.json:2`), dejando sin alerta de seguridad de Telegram un arranque en modo `real` sobre Exness.
- **[P1] Apagado desde signal handler y recursos sin esperar (`main.py:201-222`):**  
  `handle_stop` llama directamente a `dashboard.stop()` y `fastapi_server.stop()` dentro del signal handler (`SIGINT`/`SIGTERM`), exponiendo el proceso a deadlocks si el hilo principal o un worker posee locks internos de logging o socket. Además, `news_advisor.start()` (`main.py:217`) no tiene `join()` ni existe cierre explícito del pool de PostgreSQL en `finally`.
- **[P2] Doble superficie HTTP activa:**  
  Arranca simultáneamente `FastAPIControlServer` (`main.py:193-194`) y `WebDashboardServer` legacy (`main.py:196-199`).

### 2.2 `watchdog.py`
- **[P0] Incompatibilidad total con Windows (`watchdog.py:36-48,52`):**  
  Ejecuta `["systemctl", "is-active", "xrp-bot"]` y `["sudo", "systemctl", "restart", "xrp-bot"]` con mensaje hardcoded `"Monitoreando xrp-bot en AWS."`, mientras el bot corre en Windows con `.venv\Scripts\python.exe`, `terminal64.exe` y mutex `CreateMutexW` (`main.py:62-75`). En Windows falla con `FileNotFoundError`.
- **[P1] Falta de manejo de errores y backoff (`watchdog.py:46-59`):**  
  `restart_service()` usa `check=False` e ignora el `returncode`; `main()` envía la alerta de Telegram asumiendo éxito incluso si el reinicio falló, y reintenta indefinidamente cada 60 s sin backoff ni límite de intentos.

### 2.3 `bot/` (capa de compatibilidad)
- Los 26 archivos bajo `bot/` (`controller.py`, `execution.py`, `reconciliation.py`, `signal_coordinator.py`, `trader.py`, etc.) son *shims* de 2 líneas con `from backend.<capa>.<módulo> import *`. Preservan compatibilidad retroactiva, pero ocultan las exportaciones explícitas (`__all__`) y dificultan el análisis estático.

### 2.4 `backend/controllers/` (`bot_controller.py`, `web_server.py`, `fastapi_server.py`)
- **`bot_controller.py`:** Implementación limpia y thread-safe con `threading.Lock` (84 líneas).
- **[P1] Endpoints `GET` sin autenticación en servidor legacy (`backend/controllers/web_server.py:93-131`):**  
  `_require_api_auth()` solo se invoca en `do_POST` (`web_server.py:136,162`). Todos los `GET` (`/api/status`, `/api/trades`, `/api/audit`, `/api/monitoring`, `/api/experiments`, `/api/setups/active`, líneas 98-128) quedan abiertos sin token, mientras el servidor escucha en `0.0.0.0:8082` (`config/settings.json:711-712`) con `access_token` en texto plano `"nexus100"` (`config/settings.json:713`). Adicionalmente, `WebDashboardServer.__init__` muta atributos de clase en `WebDashboardHandler` (`web_server.py:230-234`).
- **`fastapi_server.py`:** Valida DTOs y protege `/api/v2/*` con `require_token` (`hmac.compare_digest`), manteniendo superficie consistente.

### 2.5 `backend/execution/` (`execution.py`, `execution_entry.py`, `execution_dispatch.py`, `execution_closes.py`)
- **[P1] Método monolítico y logs duplicados (`backend/execution/execution_entry.py`):**  
  `execute_entry` concentra ~788 líneas (líneas 30-817) con múltiples responsabilidades (SL/TP, presupuesto dinámico, sizing adaptativo, verificación MT5, trazas, dispatch y persistencia). Contiene además 10 llamadas `self.logger.info("FixedLot | symbol=%s lot=%.2f", ...)` repartidas en `execution_entry.py:208,233,248,262,319,377` y `execution_dispatch.py:47,73,84` incluso cuando no se usa lote fijo.
- **[P1] `time.sleep(0.5)` bajo lock global (`execution_dispatch.py:128`, `execution_closes.py:145`):**  
  `_execute_approved_entry` (`trader_evaluation.py:300`) y los cierres por circuit breaker (`trader.py:324,335`) sostienen `self.runtime.lock`, bloqueando al resto de hilos de símbolos durante 500 ms en cada apertura/cierre MT5.
- **[P1] Acoplamiento directo a MT5 y SQLite ad-hoc en ejecución:**  
  `execution_entry.py:503` importa `MetaTrader5 as mt5` directamente en lugar de delegar en `ExchangeClient`. Asimismo, `execution_entry.py:557` y `execution_dispatch.py:105` instancian `ProspectiveTraceStore(db_path="data/prospective_trace.db")` por cada orden con ruta relativa hardcoded.
- **[P1] Divergencia de presupuesto de riesgo entre preview/paper y live (`execution_entry.py:123,498,526`):**  
  `risk_budget = min(max(risk_budget, free_balance * early_dyn_risk), remaining_daily_risk)` puede elevar el presupuesto por encima de `trade_amount_usdt` / `capital_fraction` en `preview_only` o `paper`, mientras que en ejecución real se aplica el techo adicional `max_risk_usd_cap` (línea 526).

### 2.6 `backend/services/reconciliation.py`
- **[P1] Cierres parciales externos sin registro contable (`reconciliation.py:162-171`):**  
  Cuando `remote_qty < position.quantity * 0.99`, ajusta `cost_usdt`, `margin_used_usdt` y `quantity` directamente en almacenamiento, pero omite `storage.save_trade(...)`, no actualiza `position.realized_pnl` ni `state.daily_realized_pnl`, y no reescala `favorable_peak_pnl_usd` (a diferencia de `execution_closes.py:213-214`). Esto distorsiona el PnL diario y el circuit breaker.
- **[P2] Restauración limitada a setups `"swing"` (`reconciliation.py:99-102`):**  
  `restore_untracked_exchange_position` solo recupera `setup_name` cuando el token contiene `"swing"`, dejando sin `setup_name` recuperado a `zone_bos_retest` u otras estrategias tras un reinicio.

### 2.7 `backend/risk/signal_coordinator.py`
- Implementación thread-safe (`RLock` + `Condition`) y determinista en empates (`(-score, symbol)`).
- **[P2] Ventana corta frente a 18 hilos no sincronizados (`main.py:135`, `signal_coordinator.py:51-62`):**  
  Con `ranking_window_seconds=0.25`, las señales que terminan análisis después de 250 ms encuentran la ronda ya finalizada: si `max_winners` está lleno se descartan aunque tengan mayor score; si queda cupo, entran sin competir contra la ronda cerrada.

### 2.8 `backend/services/trader.py` y mixins (`trader_evaluation.py`, `trader_positions.py`, `trader_signal_pipeline.py`)
- **[P0] Bug funcional en cierre de trazas prospectivas (`backend/services/trader_positions.py:121-138`):**  
  `_record_trade_outcome` busca el identificador con `getattr(position, "ticket", "") or getattr(position, "id", "")`. La dataclass `Position` (`backend/storage/models.py:7-38`) no define ni `ticket` ni `id`; su campo es `entry_order_id`. Como resultado, `_pos_id` siempre evalúa a `""` y `ProspectiveTraceStore.record_close()` nunca se invoca, dejando las trazas abiertas indefinidamente en `data/prospective_trace.db`.
- **[P1] `initial_sl` mutado en memoria RAG (`trader_positions.py:93`):**  
  `trade_metrics["initial_sl"]` registra `position.stop_loss_price` (que ya fue movido por breakeven/trailing) en lugar de `position.initial_stop_loss_price`.
- **[P1] Contención de `self.runtime.lock` y sets sin poda (`trader.py:167-168,297-308`):**  
  Los 18 hilos ejecutan `_sync_wallet_balances()` (llamadas IPC síncronas a MT5) manteniendo `self.runtime.lock`. Adicionalmente, `executed_signal_keys` y `consumed_confirmation_keys` crecen sin límite en procesos de larga duración.
- **[P2] Excepción silenciada en `v3.live_bridge` (`trader.py:453-454`):**  
  `except Exception: pass` oculta cualquier fallo al encolar ciclos hacia `backend.v3.live_bridge`.

### 2.9 Deriva arquitectónica y persistencia en `backend/`
- **[P2] Documentación desactualizada (`docs/ARCHITECTURE.md`):**  
  Documenta `backend/repositories/` y `backend/providers/` (no existen), reporta 72/72 pruebas (actualmente 325) y omite `backend/v3/` (25 archivos), `backend/execution/`, `backend/intelligence/`, `backend/markets/` y `backend/application/`.
- **[P2] Dualidad de stacks ML:**  
  Coexisten `backend/intelligence/ml_filter.py` (pipeline activo en producción) y `backend/ml/` (arquitectura alternativa en construcción, no integrada en `AccountTrader`).
- **[P2] Inicialización de pool PostgreSQL sin lock (`backend/storage/storage_connection.py:114-125`):**  
  `_get_pg_pool()` crea `ThreadedConnectionPool` sin sincronización (riesgo de inicialización duplicada con 18 hilos arrancando en paralelo). En modo SQLite, cada lectura/escritura abre y cierra conexión ejecutando 3 `PRAGMA`.

---

## 3. Estado del Pipeline ML (`data/models/entry_quality_report.json`)

### 3.1 Lectura de `data/models/entry_quality_report.json`
- **`approved_for_filter`: `true`**
- `threshold`: `0.52`
- `mean_auc`: `0.5858219717494486`
- `mean_accuracy`: `0.710111531986532`
- `samples`: `118800`
- `features_count`: `75`
- `trained_at`: `2026-12-09T00:39:37.927632+00:00`
- `source_ranges`: 12 símbolos (`XAUUSDm`, `XAGUSDm`, `BTCUSDTm`, `SOLUSDm`, `EURUSDm`, `USDJPYm`, `EURJPYm`, `GBPUSDm`, `GBPJPYm`, `USTECm`, `US30m`, `US500m`), cada uno con `4950` filas (~3.5 a 6 días de velas M1 entre `2026-12-02`/`03`/`05` y `2026-12-09`).

### 3.2 Comparativa de todos los reportes en `data/models/`

| Archivo | `approved_for_filter` | `threshold` | AUC reportado | Fecha entrenamiento |
|---|---:|---:|---:|---|
| `entry_quality_report.json` (global) | `true` | `0.52` | `0.5858` (mean CV) | `2026-12-09` |
| `entry_quality_gold_report.json` (`XAUUSDm`) | **`false`** | `0.51` | Val `0.4976` / Test `0.4831` | `2026-12-01` |
| `entry_quality_crypto_report.json` | **`false`** | `0.56` | Val `0.5146` / Test `0.5218` | `2026-12-01` |
| `entry_quality_indices_report.json` | **`false`** | `0.52` | Val `0.4627` / Test `0.4861` | `2026-12-01` |
| `entry_quality_forex_report.json` | `true` | `0.57` | Val `0.5240` / Test `0.5614` | `2026-12-01` |
| `entry_quality_energy_report.json` | `true` | `0.67` | Val `0.5876` / Test `0.5285` | `2026-11-30` |

### 3.3 Hallazgos críticos del pipeline ML
- **[P0] Abstención silenciosa en `XAUUSDm`:**  
  `EntryQualityModel._resolve_artifact("XAUUSDm")` (`backend/intelligence/ml_filter.py:442-459`) prioriza el modelo de familia `entry_quality_gold.joblib` + `entry_quality_gold_report.json`, cuyo `approved_for_filter` es `false` (AUC test `0.4831`, por debajo de azar). Por ello, aunque el reporte global dice `true`, el filtro ML se abstiene en oro (`ml_filter.py:513-514`).
- **[P0] Fallas metodológicas en `scripts/train_ml_model.py` (origen de `entry_quality_report.json`):**
  1. Hardcodea `"approved_for_filter": True` sin compuerta de validación (`train_ml_model.py:196`).
  2. Concatena bloques de 12 símbolos secuencialmente y aplica `TimeSeriesSplit(n_splits=4)` sin ordenar por timestamp ni usar purga/embargo (`train_ml_model.py:156-175`), mezclando ventanas temporales futuras entre símbolos (fuga temporal).
  3. Rellena el contexto MTF (`5m`, `15m`, `1h`) con valores constantes (`trend_*_aligned = 1.0`, `bearish = 0.0`, `micro_spread_pct = 0.0001` para LONG y SHORT, `train_ml_model.py:133-138`), produciendo sesgo entrenamiento/inferencia (*train/serving skew*).
  4. Si MT5 no devuelve velas, genera caminatas aleatorias sintéticas (`generate_synthetic_candles_if_needed`, `train_ml_model.py:46-64,118-120`) sin registrarlo en el reporte.
- **[P1] Override de umbral en configuración (`config/settings.json:720`, `ml_filter.py:554`):**  
  `ml_filter.minimum_probability = 0.35` reemplaza los umbrales propios de cada artefacto (`0.52`, `0.57`, `0.67`) cuando el filtro está aprobado.

---

## 4. Resultados de la Suite de Pruebas (`pytest`)

- **Comando ejecutado:** `.venv\Scripts\python.exe -m pytest tests -x -q`
- **Resultado:** **PASS — `325 passed, 0 failed, 1 warning in 106.93s (0:01:46)`**
- **Detalle de warning:** `UserWarning` de `joblib/loky` en Windows (`[WinError 2]`) al detectar núcleos físicos durante `tests/test_family_ml_and_utc_hours.py::test_train_entry_quality_model_by_family_generates_family_artifacts`.
- **Bloqueos externos:** Ninguno en la suite de tests.

---

## 5. Mejoras Priorizadas (P0 / P1 / P2)

### P0 — Crítico (Correctitud de trazas, seguridad operativa, watchdog y ML)
1. **Corregir cierre de trazas prospectivas (`backend/services/trader_positions.py:121`):**  
   Reemplazar `getattr(position, "ticket", "") or getattr(position, "id", "")` por `getattr(position, "entry_order_id", "")` para que `ProspectiveTraceStore.record_close()` registre los cierres y MFE/MAE.
2. **Corregir alerta de modo REAL en Exness (`main.py:114`):**  
   Eliminar la exclusión `and config.exchange != "exness"` para que toda cuenta en `trading_mode == "real"` emita alerta de seguridad.
3. **Portar `watchdog.py` a Windows:**  
   Sustituir `systemctl`/`sudo` por monitoreo del proceso/mutex (`XRPTradingBot_SingleInstance`) + healthcheck HTTP a `/health/live`, verificación de `returncode` antes de notificar a Telegram y backoff exponencial acotado.
4. **Retirar o corregir `scripts/train_ml_model.py`:**  
   Unificar el entrenamiento en `scripts/train_entry_quality_model.py` (con `TimeSeriesPurgedKFold` y contexto MTF real), eliminar el `"approved_for_filter": True` hardcoded, prohibir datos sintéticos en artefactos de producción y respetar los umbrales calibrados del artefacto en lugar de `0.35`.

### P1 — Alto (Concurrencia, contabilidad, seguridad web y ejecución)
1. **Reducir contención de `self.runtime.lock`:**  
   Mover `_sync_wallet_balances()` (`trader.py:297-308`) y los `time.sleep(0.5)` (`execution_dispatch.py:128`, `execution_closes.py:145`) fuera del lock compartido.
2. **Completar contabilidad en cierres parciales externos (`backend/services/reconciliation.py:163-170`):**  
   Registrar `storage.save_trade(...)`, actualizar `realized_pnl` y `state.daily_realized_pnl`, y reescalar `favorable_peak_pnl_usd`.
3. **Cerrar brecha de autenticación en `backend/controllers/web_server.py`:**  
   Exigir `_require_api_auth()` también en los endpoints `GET /api/*` (o retirar el servidor HTTP legacy y servir exclusivamente `FastAPIControlServer`), y mover `web.access_token` fuera de `config/settings.json` a variable de entorno.
4. **Descomponer `execution_entry.py` y limpiar deuda técnica:**  
   Dividir `execute_entry()` (788 líneas) en etapas cohesivas, eliminar los 10 logs duplicados `FixedLot`, abstraer `mt5.order_calc_profit` detrás de `ExchangeClient`, e inyectar `ProspectiveTraceStore` en lugar de abrirlo por orden.
5. **Corregir `initial_sl` en RAG, podar sets y mejorar shutdown:**  
   Usar `position.initial_stop_loss_price` en `trader_positions.py:93`, acotar `executed_signal_keys`/`consumed_confirmation_keys` (`trader.py:167-168`), y ejecutar `dashboard.stop()`/`fastapi_server.stop()`/`news_advisor.join()` en el hilo principal tras `stop_event.set()`.

### P2 — Medio (Mantenibilidad, observabilidad y persistencia)
1. **Sincronizar `docs/ARCHITECTURE.md`:** Documentar `backend/v3/`, `execution/`, `intelligence/`, `markets/`, `application/` y actualizar el conteo real de pruebas (325).
2. **Consolidar pipelines ML y retirar shims:** Completar la migración entre `backend/intelligence/ml_filter.py` y `backend/ml/`, y reemplazar `from ... import *` en `bot/` por importaciones explícitas o deprecación programada.
3. **Endurecer `StorageConnectionMixin` y observabilidad `v3`:** Proteger `_get_pg_pool()` con `threading.Lock`, cerrar el pool al apagar el bot, y registrar excepciones de `backend.v3.live_bridge` en `trader.py:453-454`.
4. **Mejorar restauración y coordinación multi-activo:** Restaurar cualquier `setup_name` (incluyendo `zone_bos_retest`) en `reconciliation.py:99-102` y evaluar ampliar `ranking_window_seconds` (`main.py:135`) si los 18 hilos superan los 250 ms por ciclo.
