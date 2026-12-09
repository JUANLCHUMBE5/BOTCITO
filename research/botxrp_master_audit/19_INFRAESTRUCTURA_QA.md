# 19 — Auditoría de Infraestructura, Ejecución MT5 y QA/SRE

**Alcance:** Confiabilidad de ejecución MT5, integridad de datos PostgreSQL, suite de pruebas, Watchdog/Healthchecks y recuperación de herramientas auxiliares (`qa-sre` + `execution-optimization` + `mt5-execution-specialist`).  
**Evidencia verificada:** `backend/execution/exchange_client.py`, `backend/storage/db_schema.py`, `backend/controllers/fastapi_server.py`, `scripts/bot_watchdog.ps1`, `logs/bot.log`, `DATA_SNAPSHOT.txt`.

---

## 1. Incidente MT5 IPC: `-6 Authorization failed` (62 errores en 1.8 s)

### Evidencia en Logs y Código
- **Tormenta de errores verificada en `logs/bot.log`:** Entre `2026-12-03 20:52:01,725` y `2026-12-03 20:52:03,554` (**1.83 segundos**) se registraron **62 errores** idénticos:
  `No se pudo enlazar con el único terminal MT5 configurado (...terminal64.exe): -6 - Terminal: Authorization failed.`
- **Causa raíz en `backend/execution/exchange_client.py`:**
  1. `IPC_ERROR_CODES = frozenset(range(-10005, -9999))` (línea 18) **no incluye el código `-6`** (`RES_E_AUTH_FAILED`).
  2. `ensure_ready()` (líneas 131-143) no tiene **backoff exponencial ni cooldown de reconexión**: cuando `self.is_ready` pasa a `False`, los **20 hilos `AccountTrader`** (incluyendo los 14 ociosos como `USOILm`, `GBPJPYm`, `NVDAm`, `XAGUSDm`, `AAPLm`) serializan llamadas a `mt5.initialize()` bajo `_MT5_LOCK` en bucle continuo.
  3. Cada hilo dispara una reconexión fallida en ~30 ms, saturando el canal IPC del terminal y los logs.

### Mitigación Recomendada
- Añadir un **circuit breaker de reconexión compartida** en `ExchangeClient` (p. ej., backoff exponencial `2s → 5s → 15s → 30s`, máx. 1 intento global por ventana).
- Clasificar `-6` como fallo de sesión/autorización de terminal que pausa nuevas entradas, emite **una sola alerta deduplicada** por Telegram y evita reintentos en ráfaga.
- Reducir concurrencia eliminando los 14 hilos ociosos que golpean `ensure_ready()`.

---

## 2. Forense de `exchange_desync_closed`

### Datos Verificados (`DATA_SNAPSHOT.txt`)
- **Total histórico:** `n = 835` cierres marcados como `exchange_desync_closed`, con `NetPnL acumulado = -$4,488.03`.
- **Anomalía crítica (outlier único):**
  `2026-09-01 01:17:07 | mode=real | XAUUSDm | CLOSE_LONG | qty=0.01 | price=4432.982 | pnl=-$4,433.54`
  (un único registro corrupto concentra el **98.8%** de la pérdida contable; sin outliers `pnl <= -500`, el resto son `n = 834` con `sum = -$54.49`).
- **Mecanismo en `exchange_client.py:701-733` (`get_position_close_summary`):**
  - Solo clasifica como `mt5_stop_loss` (`DEAL_REASON_SL=4`), `mt5_take_profit` (`DEAL_REASON_TP=5`) y `mt5_stop_out` (`DEAL_REASON_SO=6`).
  - **Cualquier otro cierre** (manual en terminal/móvil, cierre por script/EA externo o cierre donde `deals` llega incompleto/tardío) cae en el `else: close_reason = "exchange_desync_closed"`.
  - Si la reconciliación no obtiene `entry_price` o `deals` completos de MT5, el cálculo fallback de PnL puede generar outliers imposibles (como `-$4,433.54` en `0.01` lotes de oro).

### Correcciones Requeridas
- Validar sanidad del PnL calculado antes de persistir (`abs(pnl) <= notional_bound` o prioridad estricta a `history_deals_get(position=ticket)` con reintento corto si el deal aún no se propaga).
- Distinguir `mt5_manual_close` (`DEAL_REASON_CLIENT=0`, `DEAL_REASON_MOBILE=1`, `DEAL_REASON_WEB=2`) de una verdadera desincronización (`exchange_desync_closed`).
- Marcar/cuarentenar outliers históricos en reportes analíticos para no contaminar KPIs de rentabilidad ni entrenamiento ML/RAG.

---

## 3. Trazabilidad en PostgreSQL: Falta de `position_id` y `parent_ticket`

### Estado Actual (`backend/storage/db_schema.py`)
- **`positions` (líneas 31-55):** Guarda `entry_order_id TEXT` con índice `positions(account_name, entry_order_id)`.
- **`trades` (líneas 147-161):** Solo posee columnas `id, account_name, symbol, side, quantity, price, reason, mode, order_id, context_json, pnl, created_at`.
- **Brecha de trazabilidad:**
  - La tabla `trades` **no tiene columnas dedicadas ni indexadas para `position_id` ni `parent_ticket`** (ni `deal_id` ni `mt5_magic`).
  - En modo `hedging` (múltiples posiciones simultáneas del mismo símbolo), `order_id` en el cierre guarda el ticket del deal/orden de salida, lo que impide unir determinísticamente `OPEN_*` ↔ `CLOSE_*` vía SQL sin parsear `context_json`.
  - Además, existen 3 modos mezclados en la misma tabla (`demo`: 1,510 filas / 835 cierres / `+$1.28`; `paper`: 594 / 296 / `-$287.00`; `real`: 1,235 / 655 / `-$4,353.18`), exigiendo filtrar siempre por `mode`.

### Esquema Objetivo (Migración Aditiva Segura)
- Añadir a `trades`: `position_id TEXT`, `parent_ticket TEXT`, `deal_id TEXT`, `close_reason_code INTEGER`, más índice compuesto `(mode, account_name, position_id, created_at)`.
- Poblar `position_id` desde `ExchangeClient._execute_order()` (que ya retorna `position_id` y `deal_id` en líneas 587-595) en cada apertura y cierre.

---

## 4. Calidad de Pruebas (`pytest`)

- **Estado reportado de la suite:** **216 passed / 9 failed**.
- **Riesgo SRE:** Mantener 9 pruebas fallando normaliza regresiones silenciosas en ejecución, riesgo y reconciliación.
- **Acción recomendada:**
  1. Clasificar los 9 fallos en: (a) tests desactualizados tras cambios de `zone_bos_retest`/config, (b) dependencias ambientales (MT5/Postgres), y (c) bugs reales de lógica.
  2. Configurar `scripts/verify.ps1` como gate obligatorio previo a cualquier cambio en producción/demo (`pytest` en verde + lint + verificación de esquema).
  3. Añadir pruebas unitarias específicas para: tormenta IPC `-6` con backoff, mapeo de `DEAL_REASON_CLIENT/MOBILE` y validación de outliers de PnL.

---

## 5. Watchdog y Healthchecks (`/health/live`)

| Aspecto | Estado Actual | Brecha | Mejora Propuesta |
| :--- | :--- | :--- | :--- |
| **Supervisión de proceso** | `scripts/bot_watchdog.ps1` verifica cada 30s si existe `python.exe` con `*main.py*`. | Detecta crash del proceso, pero **no detecta deadlock** (p. ej., `_MT5_LOCK` colgado o hilos muertos con `main.py` vivo). | Añadir probe HTTP contra `http://127.0.0.1:<api_port>/health/live` (FastAPI) y/o `:8082/api/status`. |
| **Endpoint `/health/live`** | Existe en `fastapi_server.py:51-53`, pero devuelve `{"status": "ok"}` estático. | No verifica estado de MT5 (`is_ready`), edad del último tick ni conectividad PostgreSQL. | Separar `/health/live` (proceso vivo) de `/health/ready` (MT5 conectado, tick `< 15s`, Postgres OK, hilos activos). |
| **Reinicio en bucle** | Reinicia indefinidamente cada 30s sin límite de reintentos. | Puede provocar crash-loop silencioso si MT5 o Postgres están caídos. | Implementar límite de reinicios (ej. máx. 3 en 10 min) con alerta escalada en Telegram. |

---

## 6. Procedimiento de Recuperación de Codex CLI (`401 token_revoked`)

> **Nota de seguridad:** No almacenar, imprimir ni pegar tokens OAuth ni claves API en logs, Markdown o `settings.json`.

Cuando Codex CLI falla con `HTTP 401 token_revoked` (sesión OAuth revocada o expirada):
1. **Cerrar sesión y limpiar caché local de autenticación:**
   ```powershell
   codex logout
   ```
   Si persiste el error por archivo de sesión corrupto, respaldar/eliminar únicamente el archivo de credenciales local bajo `%USERPROFILE%\.codex\` (sin commitear nada al repo).
2. **Re-autenticar por flujo oficial:**
   ```powershell
   codex login
   ```
   Completar el inicio de sesión en el navegador con la cuenta autorizada (o configurar la variable de entorno de API key oficial en el shell de usuario, nunca en archivos del repositorio).
3. **Verificar conectividad sin exponer credenciales:**
   ```powershell
   codex --version
   codex exec "Responde OK"
   ```
4. **Prevención:** Evitar compartir el mismo perfil `.codex` entre múltiples máquinas/sesiones concurrentes que roten o revoquen el refresh token.
