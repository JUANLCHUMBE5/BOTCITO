# 01 — Auditoría General de Arquitectura y Coherencia (BOTXRP)

**Alcance:** Auditoría estática y operativa de solo lectura (`bot-architecture` + `qa-sre`).  
**Evidencia verificada:** `main.py`, `config/settings.json`, `backend/`, `bot/`, `frontend/src/`, `watchdog.py`, `scripts/bot_watchdog.ps1`, `requirements.txt`, `DATA_SNAPSHOT.txt`.

---

## 1. Mapa de Arquitectura en 6 Capas

| Capa | Componentes Principales | Responsabilidad Real en Código |
| :--- | :--- | :--- |
| **1. Entrada y Orquestación** | `main.py`, `BotController` | Singleton en Windows vía mutex `Local\XRPTradingBot_SingleInstance`, auto-delegación a `.venv`, carga de `config/settings.json`, instanciación de `Storage`, `ExchangeClient`, `RAGMemoryEngine`, `MacroCalendarService`, `PortfolioSignalCoordinator`, 20 hilos `AccountTrader`, `MarketNewsAdvisor`, `FastAPIControlServer` y `WebDashboardServer`. |
| **2. Datos de Mercado e Inteligencia** | `backend/signals/`, `backend/intelligence/`, `backend/ml/`, `backend/services/macro_calendar.py`, `market_news_advisor.py` | Velas OHLCV y ticks desde MT5, calendario macroeconómico (`us_official_rss`, ventana ±15 min), flujo de ballenas (`whale_flow` para BTC/ETH/SOL), memoria episódica `RAGMemoryEngine`, filtro ML (`entry_quality.joblib`, `minimum_probability=0.35`, `fail_open=true`), asesor LLM bajo demanda (`llm_advisor.py`, auto desactivado). |
| **3. Estrategia y Coordinación de Señales** | `backend/risk/signal_coordinator.py`, `backend/services/trader.py` | Modo activo `zone_bos_retest` (1m, poll 2s, TZ `America/Lima`). `PortfolioSignalCoordinator` rankea señales en ventana de `0.25s` limitado por `max_simultaneous_positions`. |
| **4. Riesgo y Ejecución MT5** | `backend/risk/`, `backend/execution/exchange_client.py` | `AccountRuntime` por cuenta, cálculo de margen/lotaje (`demo_risk_sized_lots=true`, `margin_mode=hedging`), `ExchangeClient` con lock global `_MT5_LOCK` (`threading.RLock`), envío de órdenes, modificación SL/TP (`TRADE_ACTION_SLTP`) y reconciliación de cierres. |
| **5. Persistencia y Observabilidad** | `backend/storage/storage.py`, `db_schema.py`, `logs/bot.log`, `TelegramNotifier` | PostgreSQL local (`127.0.0.1:5433/trading_bot`, fallback a SQLite `data/trading_bot.db`) con 9 tablas: `account_snapshots`, `audit_events`, `circuit_breaker_state`, `news_events`, `paper_balance_adjustments`, `positions`, `prices`, `trades`, `xrp_market_history`. Logs rotativos (2 MB × 3 backups) y alertas Telegram. |
| **6. Control y Presentación** | `backend/controllers/web_server.py`, `fastapi_server.py`, `dashboard_queries.py`, `frontend/` → `web/` | Servidor HTTP legacy en `:8082` (`ThreadingHTTPServer` sirviendo SPA React/Vite compilada en `web/` + `/api/*`) y servidor opt-in `FastAPIControlServer` (`/api/v2/*` y `/health/live`), ambos delegando en `DashboardQueries`. |

---

## 2. Dependencias Críticas y Flujo de Datos

### Dependencias Clave (`requirements.txt`)
- **Ejecución / Mercado:** `MetaTrader5>=5.0.45`, `yfinance>=0.2.54`, `requests>=2.32.0`.
- **Cálculo y ML:** `pandas>=2.2.0`, `numpy>=1.26.0`, `scikit-learn>=1.5.0`, `joblib>=1.4.0`.
- **Persistencia y API:** `psycopg2-binary>=2.9.10`, `fastapi>=0.115.0,<1.0.0`, `uvicorn>=0.30.0,<1.0.0`, `python-dotenv>=1.0.1`.

### Flujo de Datos End-to-End
```text
MT5 Terminal (IPC + _MT5_LOCK)
   ├─► AccountTrader (20 hilos: 6 activos + 14 ociosos)
   │      ├─► Señales (zone_bos_retest) + MacroCalendar + WhaleFlow
   │      ├─► RAGMemoryEngine + MLFilter (fail_open=true)
   │      ├─► PortfolioSignalCoordinator (ventana 0.25s)
   │      └─► ExchangeClient (order_send / SL-TP / get_position_close_summary)
   │             └─► Storage (PostgreSQL :5433) + TelegramNotifier + logs/bot.log
   └─► DashboardQueries ──► WebDashboardServer (:8082) / FastAPIControlServer (/api/v2/*)
                                └─► Frontend React/Vite (web/)
```

---

## 3. Código Obsoleto, Duplicado y Desperdicio de Recursos

| Hallazgo | Evidencia en Repo | Impacto Operativo | Recomendación |
| :--- | :--- | :--- | :--- |
| **14 workers `AccountTrader` ociosos** | `config/settings.json` declara **20 símbolos**, pero solo **6** tienen `execution_enabled=true` (Top 6: `USTECm`, `US500m`, `US30m`, `XAUUSDm`, `EURUSDm`, `EURJPYm`). `main.py:148-153` lanza 1 hilo por cada símbolo de `config.symbols`. | Los 14 hilos ociosos consultan MT5 (`symbol_info_tick`, `copy_rates_from_pos`, reconexión) compitiendo por `_MT5_LOCK` y amplificando tormentas IPC (ver `-6 Authorization failed`). | Instanciar hilos solo para `execution_symbols` o mover símbolos de observación a un único hilo lector de baja frecuencia. |
| **Watchdogs duplicados (`watchdog.py` vs `scripts/bot_watchdog.ps1`)** | `watchdog.py` (raíz) usa `systemctl` / `sudo` para un servicio Linux `xrp-bot` en AWS. `scripts/bot_watchdog.ps1` supervisa `python.exe *main.py*` en Windows. | Confusión operativa y deuda técnica; el watchdog Windows ni siquiera consulta `/health/live`. | Retirar o archivar `watchdog.py` si el despliegue es 100% Windows/MT5; endurecer `scripts/bot_watchdog.ps1`. |
| **Paquete legacy `bot/` paralelo a `backend/`** | `bot/` mantiene 24 módulos (`trader.py`, `storage.py`, `exchange_client.py`, `web_server.py`, `risk.py`, etc.) duplicando la jerarquía de `backend/`. | Riesgo de imports inconsistentes, mantenimiento doble y falsos positivos en búsquedas/tests. | Completar migración de imports y eliminar shims obsoletos tras validar cobertura de tests. |
| **Doble superficie HTTP (`web_server.py` + `fastapi_server.py`)** | `web_server.py` sirve `/api/*` y archivos estáticos en `:8082`; `fastapi_server.py` duplica casi las mismas rutas bajo `/api/v2/*` y añade `/health/live`. | Dos servidores para la misma capa `DashboardQueries`; además `web.access_token` está en texto plano dentro de `config/settings.json` (riesgo de exposición si se versiona). | Consolidar en FastAPI (sirviendo estáticos + `/api/v2/*` + `/health/live`) y mover el token de acceso exclusivamente a `.env`. |

---

## 4. Discrepancias: Documentación / Notion vs Código Real

1. **Nombre del proyecto vs alcance real:** El repo se llama `xrp-trading-bot` y conserva tabla `xrp_market_history`, pero **XRP ni siquiera está en `config.symbols`**; el bot opera CFDs Forex/Índices/Metales en Exness MT5 (`trading_mode: "demo"`).
2. **Despliegue AWS/Linux vs ejecución real Windows:** `watchdog.py` refiere a `xrp-bot` en AWS con `systemd`, pero la ejecución real depende de `MetaTrader5` nativo de Windows (`terminal64.exe`), mutex `kernel32.CreateMutexW` y PostgreSQL local en puerto `5433`.
3. **Conteo de activos operativos:** La configuración lista 20 símbolos y el dashboard muestra 20 activos en el selector, pero la ejecución real está acotada al Top 6 (`USTECm`, `US500m`, `US30m`, `XAUUSDm`, `EURUSDm`, `EURJPYm`), aunque el 02-Dic todavía se registraron 7 cierres fuera del Top 6 (`GBPUSDm`, `BTCUSDTm`, NetPnL `-$20.78`).
4. **Límite de posiciones en UI vs configuración:** `KpiTickerBar.tsx:103` muestra hardcoded `"/ 10 Posiciones"` independientemente de `max_simultaneous_positions`.
5. **Control de riesgo y secretos:** `config/settings.json` mantiene credenciales vacías para MT5/Postgres (correctamente delegadas a `.env`), pero conserva `web.access_token` en claro en el JSON; debe migrarse a variable de entorno.

---

## 5. Veredicto Arquitectónico

La separación conceptual en `backend/` (controllers, execution, intelligence, risk, services, storage) es sólida, pero arrastra **deuda de migración** (`bot/` legacy, doble servidor HTTP, doble watchdog) y un **cuello de botella de concurrencia** (20 hilos compartiendo un único `RLock` sobre IPC síncrono de MT5). Prioridad 1: desactivar hilos ociosos, blindar reconexión MT5 y unificar observabilidad/watchdog.
