# 88 — Validación de Monitoreo MT5 MCP y `mt5_notion_sync.py` (Read-Only)

**Fecha:** 2026-12-04 (`America/Lima`)  
**Alcance:** Auditoría del entorno MCP en Antigravity/Codex y validación estrictamente *read-only* de `xrp-trading-bot-exp/backend/services/mt5_notion_sync.py`, sin modificar código operativo en `xrp-trading-bot` ni exponer credenciales.

---

## 1. Resolución de Discrepancia con el Informe 82 (MT5 MCP en Antigravity / Codex / Puertos Locales)

El Informe [`82_MT5_MCP_LIVE_MONITORING.md`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/82_MT5_MCP_LIVE_MONITORING.md) reportó que no existía un servidor MCP de MT5 conectado en el entorno actual, mientras que en el disco existen carpetas de esquemas `mt5-terminal` bajo `C:\Users\leonc\.gemini\`. La inspección directa del sistema resuelve exactamente la discrepancia:

### 1.1 Estado real de configuración en Antigravity y Codex
| Archivo / Directorio Inspeccionado | Estado Verificado | Servidores MCP Declarados |
| :--- | :--- | :--- |
| `C:\Users\leonc\.gemini\config\mcp_config.json` | Activo | `chrome-devtools-mcp`, `hotel-teinor-pe` *(sin `mt5-terminal`)* |
| `C:\Users\leonc\.gemini\antigravity-ide\mcp_config.json` | Activo | `chrome-devtools-mcp` *(sin `mt5-terminal`)* |
| `C:\Users\leonc\.gemini\antigravity\mcp_config.json` | No existe | — |
| `C:\Users\leonc\.gemini\antigravity-cli\mcp_config.json` | No existe | — |
| `C:\Users\leonc\.gemini\antigravity-backup\mcp_config.json` | Vacío (`0` bytes) | — |
| `C:\Users\leonc\.codex\config.toml` | Activo | `powerbi_local`, `figma`, `node_repl` *(sin MT5/MetaTrader)* |

### 1.2 Origen de los esquemas `mt5-terminal` y estado de puertos `22345` / `22346`
1. **Caché histórico en `.gemini`:** Existen directorios de esquemas cacheados de sesiones anteriores (`antigravity-cli/mcp/mt5-terminal/` del `2026-09-01`, `antigravity/mcp/mt5-terminal/` del `2026-10-09 18:33`, `antigravity-ide/mcp/mt5-terminal/` del `2026-10-09 19:10`) y un permiso residual `mcp(mt5-terminal/get_workspace_info)` en `C:\Users\leonc\.gemini\config\config.json` y `antigravity-cli\settings.json`.
2. **Log de desconexión previa:** En `C:\Users\leonc\.gemini\antigravity\log\cli-20261009_183316.log` (línea 75, `2026-10-09 19:16:30`) consta:
   `MCP server connection closed unexpectedly for mt5-terminal: ... Get "http://127.0.0.1:22346/mcp": dial tcp 127.0.0.1:22346: connectex`
3. **Configuración nativa en MetaQuotes (`assistant.ini`):** En ambas instalaciones locales (`53785E099C927DB68A545C249CDBCE06` y `D0E8209F77C8CF37AD8BF550E51FF075` bajo `AppData\Roaming\MetaQuotes\Terminal\...\config\assistant.ini`) están habilitados (`Enable=1`) los endpoints MCP embebidos de MetaQuotes:
   - `[MCP.MetaEditor]` → `http://127.0.0.1:22345/mcp` (requiere autenticación `Bearer` mediante `ApiKey` de `168` caracteres, **omitida/redactada**).
   - `[MCP.MetaTrader]` → `http://127.0.0.1:22346/mcp` (requiere autenticación `Bearer` mediante `ApiKey` de `168` caracteres, **omitida/redactada**).
4. **Estado actual de red y procesos:** No hay procesos `terminal64.exe` ni `metaeditor64.exe` activos en el momento de la verificación, y los intentos de conexión TCP a `127.0.0.1:22345` y `127.0.0.1:22346` devuelven `10035` (no hay servidor escuchando).

### 1.3 Conclusión sobre la discrepancia con el Informe 82
El Informe 82 fue **correcto** respecto a la sesión activa de Antigravity por tres causas combinadas:
1. `mt5-terminal` **ya no está declarado** en los archivos `mcp_config.json` vigentes ni en `~/.codex/config.toml` (solo quedaron cachés de esquemas de septiembre/octubre).
2. Los servidores MCP nativos de MetaQuotes (`127.0.0.1:22345/mcp` y `127.0.0.1:22346/mcp`) **solo escuchan mientras MetaEditor / MetaTrader 5 están abiertos**.
3. Ambos endpoints exigen cabecera `Authorization: Bearer <ApiKey>` configurada en `assistant.ini`.

> [!WARNING]
> **Riesgo de superficie de ejecución en `mt5-terminal`:** Los esquemas cacheados en `.gemini/antigravity/mcp/mt5-terminal/` incluyen herramientas de escritura y ejecución real (`trade_send_market_order.json`, `trade_send_pending_order.json`, `trade_close_single_position.json`, `trade_close_by_position.json`, `trade_modify_sl_tp.json`, `trade_delete_order.json`, `chart_add_expert.json`, `delete_file.json`). Si en el futuro se reconectara `http://127.0.0.1:22346/mcp`, **no es read-only por defecto** salvo restricción explícita de permisos/herramientas.

---

## 2. Validación Read-Only de `mt5_notion_sync.py`

Archivo auditado: [`mt5_notion_sync.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/services/mt5_notion_sync.py) (`747` líneas) y su suite [`test_mt5_notion_sync.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/tests/test_mt5_notion_sync.py).

| Control Auditado | Resultado | Evidencia en Código / Ejecución |
| :--- | :---: | :--- |
| **Sin herramientas de ejecución MT5** | **PASS** | `LiveMT5ReadOnlyDataSource` (líneas 247–305) solo invoca `mt5.initialize`, `account_info`, `positions_get`, `history_deals_get`, `symbol_info_tick`, `symbol_info`. Cero llamadas a `order_send`, `order_check` o cierre/modificación de órdenes. |
| **Cero credenciales expuestas** | **PASS** | `HttpNotionPublisher` (líneas 321–373) lee `NOTION_API_KEY` exclusivamente desde `os.environ`. `sanitize_text()` y `contains_secret()` (líneas 27–62) enmascaran/bloquean patrones `ntn_*`, `secret_*`, `Bearer *` y `sk-*` antes de loguear o publicar. |
| **Desacoplamiento ante fallos** | **PASS** | `MT5NotionSyncService._safe_publish()` captura excepciones y fallos HTTP sin interrumpir el flujo local JSONL; incrementa `state.notion_failures`. |
| **Suite `pytest` offline** | **PASS** | `python -m pytest tests/test_mt5_notion_sync.py -v` → **`5 passed in 2.07s`**. |
| **Smoke test read-only con snapshot** | **PASS** | Ejecución con `SnapshotMT5DataSource` sobre [`mt5_snapshot.json`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot/research/botxrp_master_audit/snapshots/20261204_0105/mt5_snapshot.json) y `NullNotionPublisher`: emitió `['account_positions', 'closed_trades', 'market_snapshot', 'session_summary']`, `Contains secret in published: False`, `JSONL lines: 3`, `notion_failures: 0`. |

**Veredicto Fase 5:** La arquitectura recomendada para monitoreo en vivo es **`mt5_notion_sync.py` (`LiveMT5ReadOnlyDataSource`)**, ya que garantiza aislamiento *read-only* y protección de secretos, a diferencia de `mt5-terminal` MCP que expone herramientas de trading si se habilita sin filtrado.
