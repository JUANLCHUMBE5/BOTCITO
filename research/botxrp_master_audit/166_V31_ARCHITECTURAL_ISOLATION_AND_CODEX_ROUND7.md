# 166 — BOTXRP V3.1: Aislamiento Arquitectónico, Integridad Transaccional y Auditoría Codex Ronda 7 (`gpt-6.2-sol`, `high`)

**Fecha:** 2026-12-04  
**Auditor independiente:** OpenAI Codex CLI v0.174.0 (`model = gpt-6.2-sol`, `model_reasoning_effort = high`, `--sandbox read-only`, sesión `01a243e1-1dff-7e30-8d60-f0440a735f52`)  
**Repositorio auditado:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp` (rama `v3.0-unified`, base `d92ca1cf`)  
**Suite `pytest` completa:** **`330 passed, 1 warning in 86.70s`** (`0:01:26`)  
**Veredicto oficial de Codex CLI (Ronda 7):** **REJECTED**  

---

## 1. Arquitectura Antes vs. Después

```mermaid
flowchart LR
  subgraph ANTES["Antes (Rondas 4-6): Estado Global Compartido"]
    Q1["Colas -> 1 Worker Global"] --> LB1["V3LiveBridge (_lock global)"]
    LB1 --> VA1["1 VirtualAccountEngine compartido (_in_tx)"]
    LB1 --> US1["UnifiedV3System (snapshot global Shadow)"]
    LB1 --> IO1["Persistencia global/cuenta bajo 1 worker"]
  end

  subgraph DESPUES["Después (Ronda 7): Particionamiento por account_id"]
    A["acct_A / acct_B / acct_C"] --> EX["1 ThreadPoolExecutor(max_workers=1) por account_id"]
    EX --> VA2["VirtualAccountEngine por account_id (begin_tx/commit_tx/rollback_tx)"]
    EX --> US2["UnifiedV3System: P7 + Shadow deltas por account_id"]
    EX --> IO2["_acct_io_locks + _latest_acct_tel_version tras os.replace()"]
  end
```

### Causa Raíz de los Bloqueadores de Rondas 4–6
1. **Estado mutable compartido sin partición por `account_id`:** `ProspectiveShadowRunner`, `UnifiedShadowLab`, `VirtualAccountEngine` y los snapshots de rollback en `UnifiedV3System` mutaban estructuras globales, permitiendo que el rollback de `acct_A` borrara commits de `acct_B` o provocara `RuntimeError: VirtualAccountEngine transaction already in progress`.
2. **Worker único y E/S síncrona:** Un único `ThreadPoolExecutor(max_workers=1)` serializaba todas las cuentas, y `_latest_acct_tel_version` avanzaba antes de `os.replace()`.
3. **Llamada previa sin guarda en `AccountTrader._evaluate_signals()`:** `news_service.get_snapshot()` abortaba `_run_once()` antes de llegar al `enqueue_bar_cycle()` cuando las entradas estaban activas.

---

## 2. Archivos Modificados en `xrp-trading-bot-exp`

- `backend/services/prospective_shadow_runner.py`: métricas por cuenta (`_metrics_by_account`), `snapshot_account_state()` / `restore_account_state()` con rollback por delta.
- `backend/v3/unified_system.py`: `_models_by_account`, `snapshot_account_state()` / `restore_account_state()` en `UnifiedShadowLab`, rollback/commit por `(account_id, cycle_id)` en `UnifiedV3System`.
- `backend/v3/virtual_accounts.py`: `begin_tx()`, `commit_tx()`, `rollback_tx()` y `mark_to_market_all()` atómicos (`schema_version=2` + `$330.61`).
- `backend/v3/live_bridge.py`: `_account_executors` por cuenta (`_MAX_PENDING_PER_ACCOUNT=16`, `_MAX_PENDING_QUEUE=64`), `get_virtual_accounts_engine(account_id)`, `RLock`, commit de `_seen_bars` posterior a `mark_to_market` y `snapshot()`, versiones `_latest_*_version` actualizadas solo tras `os.replace()`.
- `backend/services/news_service.py`, `backend/services/trader.py`, `backend/v3/news_intelligence.py`: contrato completo de `NewsItem` (`received_at_utc` real sin inventar `published_at`) y `try/except` en TODAS las llamadas a `news_service.get_snapshot()` (incluyendo `_evaluate_signals()`).
- `tests/test_v31_round7_stress_and_isolation.py`: 5 pruebas nuevas de inyección de fallos y estrés de 100 iteraciones con semilla `20261204`.

---

## 3. Resultados de Pruebas y Estrés

- **`tests/test_v31_round7_stress_and_isolation.py`:** **`5 passed in 9.61s`** (incluyendo el estrés reproducible de 100 iteraciones con 3 cuentas, 7 mercados, 10 cuentas virtuales, cancelaciones de `Future` y saturación de colas, con `orders_sent_by_v3 == 0`).
- **Suite completa `pytest` (`xrp-trading-bot-exp`):** **`330 passed, 1 warning in 86.70s`** (`0:01:26`).

---

## 4. Veredicto Codex CLI Ronda 7 (`gpt-6.2-sol`, `high`): **REJECTED**

### Controles Aprobados en Sondas en Vivo
- **Versionado en `os.replace()`:** Fallos inyectados preservaron bytes previos y `_latest_*_version`; `acct_st` registró errores diferenciados; reintentos exitosos (`live_bridge.py:901`).
- **Resiliencia y timestamps de noticias:** Con entradas activas y `us_official_rss` lanzando error, `_run_once()` registró warnings, completó evaluación técnica y encoló con `news_unavailable=True`; XML sin `pubDate` generó `received_at_utc` UTC y `published_at=""` (`trader.py:763`, `news_service.py:105`).
- **Grillas `Decimal` y migración v2:** 5 grillas (`0.03`, `0.18`, `0.15`, `0.28`, `0.30`) y migración v1->v2 con `$330.61` aprobadas (`adaptive_position_scaling.py:133`, `virtual_accounts.py:332`).
- **P7, `Future.cancel()`, `BTCUSDTm`, Scheduler Weekend y Seguridad:** P7 `A->B->A` (`55/55`, `8/8`, `20/55`), `Future.cancel()` recuperado, `BTCUSDTm` solo análisis (`orders=0`), scheduler sábado recuperado de error de proveedor, `real_trading=DISABLED`, `orders_sent_by_v3=0`.

### 5 Bloqueadores Residuales Reproducidos por Codex (motivo de `REJECTED`)
1. **Fuga de rollback a caché de telemetría y P7 (`live_bridge.py:704, 815`, `unified_system.py:1095`):** `acct_B` expuso `18` observaciones Shadow frente a `9` en el agregado tras rollback de `acct_A`; intento fallido + reintento de `acct_A` dejó 2 registros P7 en la misma barra.
2. **Estado parcial en fallo de `snapshot()` / `commit_tx()` (`live_bridge.py:603, 710`, `virtual_accounts.py:201`):** Fallo en `snapshot()` aún incrementó `cycles_total` (`1 -> 2` en reintento); fallo en `os.replace()` de `commit_tx()` dejó el equity mutado en memoria porque el snapshot undo ya se había limpiado; error recuperable Shadow confirmó cambios virtuales sin confirmar dedup.
3. **Lock compartido en persistencia global y dedup (`live_bridge.py:924, 949`):** `acct_B` y `acct_C` no se bloquean por `tel_acct_A.json`, pero aún esperan si `acct_A` se detiene dentro del `os.replace` de telemetría global o de dedup.
4. **Recuperación de dedup tras reinicio (`live_bridge.py:715`, `unified_system.py:642`, `portfolio_profit_observer.py:53`):** Tras fallo de `os.replace` en dedup + reinicio, `P7Observer` recargó su último timestamp mientras `UnifiedV3System._last_p7_obs_ts_by_account` inició vacío, fallando el 1.er replay con `portfolio_profit_p7`.
5. **Barra antigua en cola puede retroceder dedup (`live_bridge.py:340, 718`):** Ciclos encolados omiten el chequeo de dedup al momento de ejecución, permitiendo que una barra vieja en cola retroceda `_seen_bars`.

*(Nota de Codex sobre `test_v31_round7_stress_and_isolation.py`: `patch.object(bridge.virtual_accounts_engine, ...)` en el test de estrés y el fixture de `snapshot()` apuntaron al engine por defecto en lugar de `get_virtual_accounts_engine(acct)`.)*

---

## 5. Matriz `ACTIVE` / `SHADOW` / `LOG_ONLY` / `DISABLED` y Bot Vivo

| Componente | Estado en `xrp-trading-bot-exp` | Estado en Demo Vivo (`xrp-trading-bot`, `task-4345`) |
| :--- | :--- | :--- |
| **Motor clásico Demo** | `ACTIVE` (no desplegado) | `ACTIVE` (`RUNNING`, `cycles=23029`, `orders_v3=0`) |
| **UnifiedV3System + P7 aislado** | `SHADOW` (`orders_sent_by_v3=0`) | V3.0 `SHADOW` (`orders_v3=0`) |
| **AdaptivePositionScalingEngine (`Decimal`)** | `SHADOW` | No desplegado |
| **VirtualAccountEngine (`schema_version=2`, `$330.61`)** | `SHADOW` | V3.0 (6 cuentas) |
| **CryptoIntelligenceEngine (`BTCUSDTm`)** | `SHADOW` (`analysis_enabled=true`, `execution_enabled=false`) | No desplegado |
| **RealTimeNewsEngine + WeekendIntelligenceMode** | `SHADOW` / `LOG_ONLY` | No desplegado |
| **Real Trading (`real_trading`)** | `DISABLED` | `DISABLED` |

**Despliegue a Demo:** **NO ejecutado ni autorizado** (mantiene `REJECTED` en Ronda 7; `task-4345` intacto).
