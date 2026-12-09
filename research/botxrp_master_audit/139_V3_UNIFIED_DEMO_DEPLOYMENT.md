# 139 — BOTXRP V3.0: Despliegue Unificado y Controlado en Exness Demo

**Fecha:** 2026-12-04  
**Repositorio activo:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot` (commit base `92e653102642ef83f4dca6ee9926a2c9a3131efc`)  
**Rama experimental origen:** `v3.0-unified` (`d92ca1cf2610b578b93b28098ae68108cb351ab1`) en `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp`  
**Proceso Demo activo:** `task-4345` (`python.exe main.py`, instancia única tras detener `task-3997`)

---

## 1. Estado Previo y Posterior al Despliegue

| Indicador | Pre-despliegue (`task-3997`) | Post-despliegue (`task-4345`) |
| :--- | :--- | :--- |
| **Cuenta Exness Demo** | `480694529` (`Exness-MT5Trial11`, `trade_mode=0`) | `480694529` (`Exness-MT5Trial11`, `trade_mode=0`) |
| **Balance / Equity / Margen** | `$330.61` / `$330.61` / `$0.00` | `$330.61` / `$330.61` / `$0.00` |
| **Posiciones abiertas MT5** | `0` | `0` |
| **PostgreSQL (`127.0.0.1:5433/trading_bot`)** | `3,362` trades registrados, `9` tablas | Conectado y operativo |
| **Memoria RAG** | `581` arquetipos | `581` arquetipos |
| **Workers activos** | `6/6` (`EURUSDm`, `EURJPYm`, `XAUUSDm`, `USTECm`, `US30m`, `US500m`) | `6/6` activos |
| **V3.0 Live Bridge** | No conectado | Conectado (`ThreadPoolExecutor` asíncrono en `Trader._step()`) |
| **Órdenes / Modificaciones por V3** | N/A | `orders_sent_by_v3 = 0`, `positions_modified_by_v3 = 0` |
| **Dashboard `/api/monitoring`** | `HTTP 200`, `read_only=True` | `HTTP 200`, `read_only=True`, sección `"v3"` activa |

---

## 2. Respaldo, Pruebas y Auditoría

- **Respaldo previo creado:** `backups/pre_v3_20261204/` (`backend/`, `config/`, `data/`, `main.py`, `pg_snapshot.json`).
- **Suite completa `pytest` en experimental (`task-4325`):** `299 passed, 1 warning in 93.23s (0:01:33)`.
- **Suite completa `pytest` en repositorio activo (`task-4337`):** `299 passed, 1 warning in 93.97s (0:01:33)` (incluyendo `33/33` en `tests/test_v3_*.py`).
- **Auditoría independiente Codex CLI (`task-4326`):** Validó las correcciones de código y cobertura (`initial_quantity` tras parciales, `0.0` en riesgo desconocido con registro `risk_valuation`, `EURJPYm` por ruta de ticks `5.3336` a `1e-5` y `timeframe=M1`), con la única salvedad de que su sandbox `read-only` carecía de directorio temporal escribible para `tmp_path` (`2 passed, 2 errors` de `tempfile`), ejecutado y verificado al `100%` en `task-4337`.

---

## 3. Feature Flags Desplegados (`config_hash: 18cdd62492fd06dda2a03eb34a0239e60755d798afc80f398ef056fcaec20890`)

- `champion_zbr = ACTIVE`, `market_intelligence = ACTIVE`, `monitoring_dashboard = ACTIVE`
- `adaptive_router = SHADOW`, `trend_following = SHADOW`, `momentum_breakout = SHADOW`, `trend_reversal = SHADOW`, `scalping = SHADOW`, `smc_ict = SHADOW`, `adaptive_capital_manager = SHADOW`
- `portfolio_profit_p7 = LOG_ONLY`, `rag_experience = LOG_ONLY`, `ml_filter = LOG_ONLY`
- `knowledge_base = PASSIVE`, `continuous_learning = OFFLINE`, `capital_scaling = SIMULATION`
- `real_trading = DISABLED` (`trading_mode = "demo"`, `real_trading_authorized = False`, `auto_promotion_enabled = False`)
