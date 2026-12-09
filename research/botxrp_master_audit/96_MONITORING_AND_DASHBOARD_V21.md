# 96 — Monitoreo y Dashboard V2.1 (`mt5_notion_sync.py` & Telemetría Shadow)

- **Repositorio modificado:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp` (sin modificaciones en `xrp-trading-bot` ni `task-3754`)
- **Módulos validados / extendidos:**
  - [`backend/services/mt5_notion_sync.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/services/mt5_notion_sync.py) *(read-only)*
  - [`backend/controllers/dashboard_queries.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/controllers/dashboard_queries.py) (`DashboardQueries.monitoring_summary`)
  - [`backend/controllers/web_server.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/controllers/web_server.py) (`GET /api/monitoring`)
  - [`backend/controllers/fastapi_server.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/controllers/fastapi_server.py) (`GET /api/v2/monitoring`)
- **Pruebas unitarias:** [`tests/test_mt5_notion_sync.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/tests/test_mt5_notion_sync.py) (`5 passed`), [`tests/test_monitoring_dashboard.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/tests/test_monitoring_dashboard.py) (`2 passed`).

---

## 1. Validación Read-Only de `mt5_notion_sync.py`

| Control | Estado | Evidencia |
| :--- | :---: | :--- |
| **Sin herramientas de ejecución MT5** | **PASS** | `LiveMT5ReadOnlyDataSource` solo invoca `initialize`, `account_info`, `positions_get`, `history_deals_get`, `symbol_info_tick`, `symbol_info`. Cero llamadas a `order_send` o `order_check`. |
| **Cero secretos expuestos** | **PASS** | `HttpNotionPublisher` lee `NOTION_API_KEY` desde `os.environ`. `sanitize_text()` y `contains_secret()` enmascaran/bloquean patrones `ntn_*`, `secret_*`, `Bearer *` y `sk-*`. |
| **Resiliencia ante fallos de Notion** | **PASS** | `_safe_publish()` captura errores HTTP/red sin interrumpir la captura local JSONL (`5 passed` en `test_mt5_notion_sync.py`). |

---

## 2. Extensión de Telemetría y Dashboard en `xrp-trading-bot-exp`

Se implementó `DashboardQueries.monitoring_summary(account=None, audit_limit=100)` (`read_only=True`) y se expuso vía `GET /api/monitoring` (`web_server.py`) y `GET /api/v2/monitoring` (`fastapi_server.py`, protegido con `require_token`):

| Bloque de Telemetría | Campos Expuestos | Origen / Regla de Seguridad |
| :--- | :--- | :--- |
| **`account`** | `balance`, `equity`, `floating_pnl_usd`, `realized_pnl_today_usd`, `net_session_profit_usd`, `margin_used_usd` | Calculado desde `DashboardQueries.status()` y `calculate_position_metrics()`. |
| **`excursion`** | `total_mfe_usd`, `total_giveback_usd`, `giveback_pct`, `positions[]` (`mfe_usd`, `giveback_usd`, `giveback_pct`) | Basado en `favorable_peak_pnl_usd` vs PnL flotante actual. |
| **`family_exposure`** | Agrupado por familia (`indices_us`, `forex_usd_jpy`, `metals`, `crypto`, `other`): `positions_count`, `symbols`, `net_floating_usd`, `gross_margin_usd`, `sides` | Reutiliza `classify_symbol_family()` de `mt5_notion_sync.py`. |
| **`vetos`** | `total_recent`, `by_reason`, `recent[]` | Extraído de `get_recent_audit_events()` (`veto`, `block`, `reject`, `skip`, `cooldown`, `circuit_breaker`) con `sanitize_text()`. |
| **`opportunities`** | `count`, `items[]` | Extraído de `setup_tracker.get_active_setups_snapshot()` o `latest_ai_decision`. |
| **`workers`** | Lista por símbolo: `symbol`, `account`, `execution_enabled`, `paused`, `mt5_connected`, `tick_age_seconds`, `thread_alive`, `consecutive_failures`, `last_error` | Estado en memoria del worker con `last_error` sanitizado. |
| **`errors`** | `count`, `recent[]` | Eventos de fallo en auditoría + `last_error` de workers, sanitizados con `sanitize_text()` (verificado con `not contains_secret()`). |
| **`champion_vs_shadow`** | `champion` (`realized_pnl_usd`, `floating_pnl_usd`, `net_pnl_usd`, `trades_count`, `win_rate`) vs `shadow` (`enabled`, `paper_only=True`, `setups_count`, `total_pnl_usd`, `best_setup`, `leaderboard`) y `delta_shadow_minus_champion_usd` | Compara desempeño real/demo contra `get_experiment_leaderboard()`. |

---

## 3. Resultados de `pytest` (tras la última edición)

- **Suite focalizada (`test_portfolio_profit.py`, `test_mt5_notion_sync.py`, `test_monitoring_dashboard.py`):**
  ```text
  20 passed in 3.82s
  ```
- **Suite completa de `xrp-trading-bot-exp` (`pytest tests/ -q`):**
  ```text
  264 passed, 1 warning in 105.46s (0:01:45)
  ```
