# 82 — MT5 MCP Live Monitoring, Dashboard Inteligente y Validación Experimental

**Fecha:** 2026-12-04  
**Workspace experimental:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp` (repositorio principal `xrp-trading-bot` intacto en código)  
**Fuentes verificadas:**
- Snapshots read-only: `research/botxrp_master_audit/snapshots/20261204_0105/mt5_snapshot.json` y `pg_snapshot.json`
- Código analizado: `backend/controllers/web_server.py`, `backend/controllers/fastapi_server.py`, `backend/controllers/dashboard_queries.py`, `backend/execution/exchange_client.py`, `backend/providers/broker_provider.py`, `frontend/src/components/`
- Implementación nueva (experimental): `backend/services/mt5_notion_sync.py` y `tests/test_mt5_notion_sync.py`

---

## 1. Verificación de Herramientas MCP y Acceso Read-Only a MT5

### 1.1 Estado del entorno MCP
- **Servidores MCP activos en el entorno:** `chrome-devtools-mcp`, `hotel-teinor-pe`, `notion_notion`, `postman_postman`.
- **Servidor MCP de MetaTrader 5:** **No existe** un servidor MCP de MT5 conectado en la configuración actual del entorno.
- **Acceso directo local disponible:** El paquete oficial de Python `MetaTrader5` (`5.0.6090`) sí está instalado y operativo en el entorno local (`Exness-MT5Trial11`, login demo `480694529` observado en `mt5_snapshot.json`).

### 1.2 Decisión de Arquitectura: Lectura Directa Read-Only Desacoplada
Dado que no hay MCP de MT5 y que Notion no debe estar en el camino crítico de ejecución:
1. **`LiveMT5ReadOnlyDataSource`** en `backend/services/mt5_notion_sync.py` encapsula acceso estrictamente *read-only* (`account_info`, `positions_get`, `history_deals_get`, `symbol_info_tick`, `symbol_info`) sin invocar nunca `order_send` ni modificar órdenes/posiciones.
2. **`SnapshotMT5DataSource`** permite ejecutar, auditar y probar el pipeline completo contra `mt5_snapshot.json` sin abrir terminal MT5 ni consumir red.
3. **Desacoplamiento total de Notion:** Si `NOTION_API_KEY` no está definida o la API de Notion falla/expira (`URLError`, `TimeoutError`, `503`), `MT5NotionSyncService` incrementa `notion_failures` y continúa capturando telemetría local en JSONL sin afectar al bot de trading.

---

## 2. Diseño e Implementación de `mt5_notion_sync.py`

Archivo implementado en `xrp-trading-bot-exp/backend/services/mt5_notion_sync.py`:

### 2.1 Cadencias y Disparadores
| Flujo | Cadencia / Trigger | Contenido | Destino |
| :--- | :--- | :--- | :--- |
| **`high_freq_capture`** | Cada `10s` (local, sin Notion) | PnL flotante, **MFE flotante**, **MAE**, **giveback ($ y %)**, **riesgo residual**, **ganancia protegida** y exposición por familia. | JSONL local + estado en memoria |
| **`account_positions`** | Cada `300s` (5m) | Balance, equity, margen, nivel de margen, posiciones abiertas enriquecidas y resumen por familia. | Notion (`HttpNotionPublisher`) |
| **`closed_trades`** | **Por cambio** (nuevo deal `entry == 1`) | Ticket, `position_id`, símbolo, familia, volumen, precio, PnL neto (`profit + commission + swap + fee`) y sesión `America/Lima`. | JSONL local + Notion |
| **`market_snapshot`** | Cada `900s` (15m) | Bid, ask, spread y último precio para los símbolos monitoreados. | Notion |
| **`session_summary`** | Cada `3600s` (1h) | Métricas agrupadas por sesión `America/Lima` (`madrugada_00_04`, `manana_05_11`, `tarde_12_17`, `noche_18_23`): `trades_count`, `wins`, `losses`, `win_rate_pct`, `net_pnl_usd`, `profit_factor`. | Notion |
| **`daily_consolidation`** | `23:55 America/Lima` (1 vez por día) | Balance/equity de cierre y métricas consolidadas del día. | JSONL local + Notion |

### 2.2 Seguridad y Manejo de Secretos
- `HttpNotionPublisher` lee la credencial exclusivamente desde la variable de entorno `NOTION_API_KEY` (nunca en código, Git, logs ni páginas de Notion).
- `sanitize_text()` y `contains_secret()` enmascaran y bloquean patrones `ntn_*`, `secret_*`, `Bearer *` y `sk-*` antes de escribir logs o publicar payloads.

### 2.3 Validación con `pytest` (Offline / Sin MT5 ni Notion en vivo)
Ejecución en `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp`:
```powershell
python -m pytest tests/test_mt5_notion_sync.py -v
```
Resultado observado: **5 passed in 2.19s**:
1. `test_snapshot_source_loads_captured_mt5_data` — Valida lectura de `mt5_snapshot.json` (`login=480694529`, `balance=301.08`, `equity=299.84`, `1` posición abierta `EURUSDm`, `35` `history_deals`).
2. `test_high_frequency_mfe_and_giveback_without_notion_calls` — Valida subida a `MFE=$10.00` y retroceso a `$6.50` (`giveback=$3.50`, `35.0%`) con `0` llamadas a Notion y persistencia en JSONL local.
3. `test_residual_risk_vs_protected_profit_and_family_classification` — Valida cálculo de riesgo residual (`$6.92`) cuando SL está en zona de pérdida, ganancia protegida (`$5.76`) cuando SL supera el precio de entrada, y clasificación por familia (`indices_us`, `forex_usd_jpy`, `metals`, `crypto`).
4. `test_cadences_and_closed_trade_change_detection` — Valida cadencias `10s / 300s / 900s / 3600s`, detección única de deals cerrados y consolidado diario a las `23:55 America/Lima` sin duplicados.
5. `test_notion_failure_does_not_break_local_capture_and_secrets_are_redacted` — Valida tolerancia a fallos de Notion (`notion_failures >= 1` con JSONL local intacto) y sanitización/bloqueo de tokens.

---

## 3. Brechas del Dashboard Actual (`web_server.py` / `dashboard_queries.py`) frente a la Sección 30

Al inspeccionar `backend/controllers/web_server.py`, `backend/controllers/fastapi_server.py` y `backend/controllers/dashboard_queries.py`, se verificó que la superficie API actual (`/api/status`, `/api/market`, `/api/ai_evaluation`, `/api/experiments`, etc.) **ya calcula** balance, equity, PnL diario, estado de protección (`protection_state`) y `max_loss_usd`, pero **carece** de las siguientes métricas clave requeridas para observabilidad completa:

| Métrica / Capacidad (Sección 30) | Estado en `DashboardQueries` (`web_server.py`) | Brecha Detectada |
| :--- | :--- | :--- |
| **MFE flotante por posición** | **Faltante en API** (aunque `favorable_peak_pnl_usd` y `favorable_peak_at` sí existen en `positions` de PostgreSQL/`pg_snapshot.json`). | `DashboardQueries.status()` no incluye `favorable_peak_pnl_usd` ni `favorable_peak_at` en `open_positions`. |
| **Giveback en tiempo real (`$` y `%`)** | **Faltante** | No se calcula `max(0, MFE - pnl)` ni `giveback_pct` para detectar devolución excesiva de ganancia flotante antes del cierre. |
| **Riesgo residual vs Ganancia protegida** | **Incompleto / Mezclado** | `status()` calcula `max_loss_usd = abs(current_price - sl) * qty * contract_size`, mezclando distancia al SL cuando aún hay riesgo real con distancia cuando el SL ya está en breakeven/profit-lock. Falta separar `residual_risk_usd` y `protected_profit_usd` respecto a `entry_price` y agregar totales en `risk_summary`. |
| **Exposición por familia / correlación** | **Faltante** | No existe agregación por cluster (`indices_us`, `forex_usd_jpy`, `metals`, `crypto`) con lotes netos, conteo direccional y riesgo residual agregado. |
| **Estado de RAG / ML Filter** | **Parcial / Caja negra** | `ai_evaluation()` expone `decision`, `snapshot`, `automatic_llm` y `market_news`, pero no reporta salud de `entry_quality.joblib` (`activo/fail_open/fallback`, tasa de veto 24h), tamaño/similitud de `RAGMemoryEngine` ni cooldowns activos de `SetupCircuitBreaker`. |
| **Shadow Lab (`Champion vs Challenger`)** | **Desconectado en UI** | `/api/experiments` existe en backend y `frontend/src/components/Experiments/` existe en el repo, pero no está montado como tab activo en `DashboardPage.tsx` ni incluye comparativa estadística lado a lado (`n >= 30`, `WR`, `PF`, `Expectancy`, `MaxDD`). |

### Recomendación de Integración Segura
1. Reutilizar las funciones puras `compute_position_risk_and_protection` y `classify_symbol_family` ya probadas en `mt5_notion_sync.py` dentro de `DashboardQueries.status()` para añadir `favorable_peak_pnl_usd`, `giveback_usd`, `giveback_pct`, `residual_risk_usd`, `protected_profit_usd` y `risk_summary.family_exposure` sin romper compatibilidad con los campos actuales.
2. Ampliar `/api/ai_evaluation` (o añadir `/api/intelligence/health`) con telemetría de `RAGMemoryEngine`, filtro ML y `SetupCircuitBreaker`, y montar el tab de `Experiments` en `DashboardPage.tsx`.
