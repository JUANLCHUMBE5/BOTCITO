# 167 — BOTXRP V3.1: Arquitectura de Estado Transaccional y Auditoría Codex Ronda 8 (`gpt-6.2-sol`, `high`)

**Fecha:** 2026-12-04  
**Auditor independiente:** OpenAI Codex CLI v0.174.0 (`model = gpt-6.2-sol`, `model_reasoning_effort = high`, `--sandbox read-only`, sesión `01a24496-0c3d-7662-abd6-ff373569cbd9`)  
**Repositorio auditado:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp` (rama `v3.0-unified`, base `d92ca1cf`)  
**Suite `pytest` completa:** **`347 passed, 1 warning in 96.57s`** (`0:01:36`)  
**Veredicto oficial de Codex CLI (Ronda 8):** **REJECTED**  

---

## 1. Comparación de Alternativas Arquitectónicas y Decisión Técnica

| Alternativa | Ventajas | Desventajas | Decisión |
| :--- | :--- | :--- | :--- |
| **Persistencia JSON actual (`os.replace`)** | Cero dependencias. | Múltiples archivos independientes no forman una transacción atómica; riesgo de estado partido ante fallos intermedios. | Descartada como fuente de verdad (conservada solo como proyección Outbox). |
| **Journal transaccional en archivo** | Append rápido. | Requiere parser de replay/compactación propio y manejo manual de locks entre cuentas. | Sustituida por tabla `transaction_journal` dentro de BD ACID. |
| **PostgreSQL ACID (`botxrp_v31_exp`)** | Transacciones ACID reales, concurrencia nativa y compatibilidad con el stack del proyecto. | No disponible dentro de entornos aislados/sandbox sin red o en pruebas unitarias rápidas en `tmp_path`. | **Soportada como backend opcional** en esquema experimental `botxrp_v31_exp` (`public` explícitamente rechazado). |
| **SQLite WAL ACID por cuenta (`v3_tx_{account_id}.sqlite`)** | Cero contención entre cuentas, `BEGIN IMMEDIATE / COMMIT / ROLLBACK` ACID real, funciona offline y en pruebas. | Un escritor por archivo WAL (resuelto al aislar 1 archivo por `account_id` + Outbox asíncrono). | **Adoptada como backend por defecto** en `TransactionalStateStore`. |

---

## 2. Diagrama Antes vs. Después y Modelo de Datos

```mermaid
flowchart LR
  subgraph ANTES["Antes (Ronda 7): Múltiples os.replace sin frontera única"]
    W1["Workers por cuenta"] --> M1["Mutación en memoria (cycles_total, VA, P7, Shadow)"]
    M1 --> D1["Múltiples os.replace() independientes"]
  end

  subgraph DESPUES["Después (Ronda 8): TransactionalStateStore + Outbox"]
    W2["1 Worker por account_id"] --> TX["1 Transacción ACID (v3_tx_{account_id}.sqlite / botxrp_v31_exp)"]
    TX -->|"COMMIT único"| OB["telemetry_outbox (delivered=0)"]
    OB -->|"Dispatcher asíncrono"| PRJ["Proyecciones JSON / JSONL"]
  end
```

### Modelo de Datos (`backend/v3/tx_state_store.py`)
1. `account_state` (`account_id` PK, `version`, `cycles_total`, `payload_json`, `updated_at_utc`)
2. `processed_cycles` (`(account_id, symbol, timeframe, bar_ts_utc)` PK, `cycle_id`, `committed_at_utc`)
3. `watermarks` (`(account_id, symbol, timeframe)` PK, `last_bar_ts_utc`)
4. `shadow_observations` (`cycle_id` PK, `account_id`, `symbol`, `bar_ts_utc`, `payload_json`)
5. `virtual_account_state` (`account_id` PK, `schema_version`, `payload_json`, `updated_at_utc`)
6. `p7_state` (`account_id` PK, `last_obs_ts_utc`, `payload_json`, `updated_at_utc`)
7. `telemetry_outbox` (`event_id` PK, `account_id`, `version`, `topic`, `payload_json`, `delivered`, `created_at_utc`, `delivered_at_utc`)
8. `transaction_journal` (`tx_id` PK, `account_id`, `cycle_id`, `status`, `error`, `created_at_utc`)

---

## 3. Resultados de Pruebas y Estrés (`pytest`)

- **`tests/test_v31_tx_state_store.py`:** `6 passed in 2.50s` (ACID commit/rollback, rechazo PK duplicado, watermark monotónico, rechazo de esquema `public`).
- **`tests/test_v31_round8_transactional_arch.py`:** `11 passed in 12.71s` (bloqueadores 1–5, recuperación Outbox y estrés multi-semilla `[101, 202]` con `orders_sent_by_v3 == 0`).
- **Suite completa `pytest` (`xrp-trading-bot-exp`):** **`347 passed, 1 warning in 96.57s`** (`0:01:36`).

---

## 4. Veredicto Independiente Codex CLI Ronda 8 (`gpt-6.2-sol`, `high`): **REJECTED**

Codex ejecutó 11 sondas independientes sobre el código real y SQLite:

| Bloqueador / Área (Informe 166) | Resultado Ronda 8 | Evidencia |
| :--- | :--- | :--- |
| **1. Rollback entre cuentas (`acct_A` / `acct_B`)** | **PASS** | `acct_B` mantuvo 9 observaciones Shadow (1 por modelo, no 18) y el reintento de `acct_A` generó 1 registro P7 (`unified_system.py:664`). |
| **2. Atomicidad del ciclo** | **FAIL (parcial)** | Fallo en `snapshot()` pre-commit mantuvo `cycles_total=0` (reintento=1) y fallo Shadow revirtió estado virtual y dedup. Pero al fallar `va_engine.commit_tx()` **después** del commit SQLite, el equity en memoria volvió a `330.61` mientras SQLite conservó `362.1374` (`live_bridge.py:724, 870`, `virtual_accounts.py:216`). |
| **3. Aislamiento de workers** | **PASS** | `acct_B` y `acct_C` completaron mientras `acct_A` estuvo retenido en `os.replace` de telemetría global y en `os.replace` de dedup (`live_bridge.py:1180, 1214`). |
| **4. Fallo de escritura dedup y reinicio** | **PASS** | Sin JSON dedup, el puente recuperó el watermark desde SQLite, omitió el 1.er replay y procesó la siguiente barra con **0 errores `portfolio_profit_p7`** (`live_bridge.py:1069`, `portfolio_profit_observer.py:102`). |
| **5. Barra antigua en cola** | **PASS** | Rechazada al salir de cola sin retroceder `_seen_bars` ni watermark SQLite, `cycles_total=1`, 0 errores (`live_bridge.py:379`). |
| **Transactional Outbox** | **FAIL** | Rollback ante fallo de insert en outbox pasó, pero tras simular caída inmediatamente después del commit SQLite, el nuevo puente no descubrió al arranque los eventos pendientes de `acct_A` en `v3_tx_*.sqlite`, y `flush_outbox` confirmó entrega antes de que fallara el `os.replace` de dedup (`tx_state_store.py:498`, `live_bridge.py:1106`). |
| **Seguridad e invariantes** | **PASS** | `real_trading=DISABLED`, `orders_sent_by_v3=0`, 0 modificaciones de posición y `xrp-trading-bot` intacto (`live_bridge.py:38`, `unified_system.py:900`). |

---

## 5. Riesgos Residuales (Motivo de `REJECTED`) y Matriz Operativa

1. **Eliminar `va_engine.commit_tx(persist=True)` post-SQLite:** Convertir `tx_store.commit_cycle_tx(...)` en la única frontera de commit (`finalize_tx()` en memoria) y proyectar JSON/JSONL exclusivamente vía Outbox (reconciliando `VirtualAccountEngine` y `P7Observer` desde `tx_store` al reiniciar).
2. **Descubrimiento de Outbox al arranque y ACK post-`os.replace()`:** Escanear `v3_tx_*.sqlite` en `__init__` para encolar pendientes tras caída, y ejecutar `mark_outbox_delivered()` **solo después** de que `os.replace()` de cada proyección tenga éxito.

| Componente | Estado en `xrp-trading-bot-exp` | Estado en Demo Vivo (`xrp-trading-bot`, `task-4345`) |
| :--- | :--- | :--- |
| **Motor clásico Demo** | `ACTIVE` (no desplegado) | `ACTIVE` (`RUNNING`, `cycles=42680`, `orders_v3=0`) |
| **TransactionalStateStore (SQLite WAL / PG `botxrp_v31_exp`)** | `SHADOW` (experimental, aislado) | No desplegado |
| **UnifiedV3System + P7 aislado + ShadowLab** | `SHADOW` (`orders_sent_by_v3=0`) | V3.0 `SHADOW` (`orders_v3=0`) |
| **AdaptivePositionScalingEngine (`Decimal`) + VirtualAccounts v2** | `SHADOW` | V3.0 (6 cuentas) |
| **CryptoIntelligenceEngine (`BTCUSDTm`) + Weekend + News** | `SHADOW` / `LOG_ONLY` (`execution_enabled=false`) | No desplegado |
| **Real Trading (`real_trading`)** | `DISABLED` | `DISABLED` |

**Despliegue a Demo:** **NO ejecutado ni autorizado** hasta cerrar los 2 puntos de Outbox/proyección post-SQLite.
