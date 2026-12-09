# 176 — BOTXRP V3.1: Estado Confirmado, Recuperación de Versiones, Aislamiento por Cuenta y Auditoría Codex Ronda 11 (`gpt-6.2-sol`, `high`)

**Fecha:** 2026-12-05  
**Auditor independiente:** OpenAI Codex CLI v0.174.0 (`model = gpt-6.2-sol`, `model_reasoning_effort = high`, `--sandbox read-only`, sesión `01a2468e-2776-7c81-a9bf-b9235a282cb7`, `106,405` tokens)  
**Consumo acumulado Codex Rondas 9–11:** `86,033` (R9) + `111,731` (R10) + `106,405` (R11) = **`304,169` tokens**  
**Repositorio auditado:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp` (rama `v3.0-unified`, base `d92ca1c`)  
**Suite `pytest` completa:** **`369 passed, 1 warning, 0 failed`** (`133.56s`)  
**Veredicto oficial de Codex CLI (Ronda 11):** **REJECTED**  

---

## 1. Cambios Implementados en Ronda 11 (`xrp-trading-bot-exp`)
- `backend/v3/tx_state_store.py` (`L162-223`, `L252-420`, `L786-923`): `_registry_lock` + `_get_account_lock(account_id)` (`threading.RLock` por cuenta) + `get_max_delivered_version(account_id)`.
- `backend/v3/virtual_accounts.py` (`L314-340`): `committed_summary()` leyendo `_tx_snapshot` mientras `_in_tx=True`.
- `backend/v3/live_bridge.py` (`L100-119`, `L218`, `L1259-1579`, `L1805-1856`): `snapshot()` usa `committed_summary()`, `_read_valid_proj_version()`, seeding de `_latest_va_proj_version` / `_latest_acct_tel_version` / `_latest_tel_version` / `_persist_version` en `_hydrate_from_tx_store()`, y estampado de `_proj_version` / `_global_version`.
- `tests/test_v31_round11_committed_state_and_isolation.py`: **8 passed in 14.53s**; suite completa **`369 passed, 1 warning, 0 failed`**.

## 2. Resultado de los 3 Bloqueadores en Sondas Independientes Codex Ronda 11
1. **Committed State Reader:** Con Ciclo 2 pausado (`393.4156`), `snapshot('acct_A')`, `DashboardQueries` y ambas proyecciones de cuenta mostraron **`362.9217`** durante la pausa y tras rollback. **Hallazgo:** pausar al lector tras chequear `_in_tx` mientras el escritor ejecuta `finalize_tx()` lanzó `AttributeError` al limpiarse `_tx_snapshot` (`virtual_accounts.py:212, 336`).
2. **Version Recovery Across Restarts:** Con JSON intactos, un replay v1 tras reinicio preservó v2/v2/v4 byte a byte. **Hallazgo:** con VA JSON corrupto y telemetría borrada, `snapshot('acct_A')` lanzó `JSONDecodeError` en `VirtualAccountEngine` y las proyecciones perdieron el piso de versión de SQLite, permitiendo que un replay v1 sobrescribiera a `362.9217` mientras SQLite tenía v2 (`393.4156`) (`live_bridge.py:218, 1347, 1447`, `tx_state_store.py:877`).
3. **Per-Account SQLite Isolation:** `acct_B` completó enqueue, commit y flush en `0.16s` mientras `acct_A` mantenía abierta su transacción SQLite. **Hallazgo:** un segundo enqueue de `acct_A` durante esa pausa retuvo el `_lock` global del puente mientras esperaba el lock SQLite de `acct_A`, bloqueando el enqueue de `acct_B`; además dos commits concurrentes generaron ambos `global_version=1` (`tx_state_store.py:195`, `live_bridge.py:307, 897, 1072, 1564`).
- **Regresiones y Seguridad:** **PASS** (rollback `acct_A` preservó `acct_B`, barra vieja descartada, recuperación P7 post-`COMMIT`, `real_trading=DISABLED`, `orders_sent_by_v3=0`, `xrp-trading-bot` intacto).

## 3. Estado Operativo Revalidado y Respaldo
- **MT5 (`480694529`, `Exness-MT5Trial11`):** Conectado (`PID 24640`), `balance = 330.61`, `equity = 330.61`, **`0` abiertas**, `0` pendientes.
- **PostgreSQL (`127.0.0.1:5433`):** **`0` abiertas** (`828` cerradas).
- **Bot operativo y Dashboard `localhost:8082`:** Detenidos (no reiniciados).
- **Respaldo `backups/pre_v31_final_20261205/`:** `309` archivos respaldados + `manifest_sha256.json` verificado. *(No actualizado con cambios de Ronda 11 por veredicto `REJECTED`).*

## 4. Recomendación Final
Dado que la Ronda 11 fue **`REJECTED`** por las 3 condiciones de carrera/recuperación de `V3.1C` (mientras `V3.1A` y `V3.1B` están completamente probados y desacoplados a nivel de código), se recomienda **evaluar el despliegue modular propuesto en el Informe 177** (`V3.1A` primero en Demo, manteniendo `V3.1C/D` en experimental hasta cerrar esos 3 puntos).
