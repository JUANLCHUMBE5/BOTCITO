# 163 — BOTXRP V3.1: Auditoría Final Integral con Codex CLI (`gpt-6.2-sol`, `medium`)

**Fecha:** 2026-12-04  
**Auditor independiente:** OpenAI Codex CLI v0.174.0 (`model = gpt-6.2-sol`, `model_reasoning_effort = medium`, `--sandbox read-only`, sesión `01a243a1-2168-72a1-a297-7542ec8806e8`)  
**Repositorio auditado:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp` (rama `v3.0-unified`, commit base `d92ca1c` + cambios locales V3.1)  
**Veredicto oficial de Codex CLI (Ronda 4):** **REJECTED**  

---

## 1. Resumen Ejecutivo

Tras resolver los puntos #9 (segregación por cuenta en `V3LiveBridge` y `DashboardQueries`, además de separar `self._cycle_lock` de `self._lock` para `run_cycle`) y #10 (eliminación de la función duplicada en `tests/test_v3_live_components.py` y sincronización determinística con `threading.Event`), la suite completa en `xrp-trading-bot-exp` alcanzó **`309 passed, 1 warning in 97.85s`**.

Sin embargo, la **Ronda 4 de auditoría independiente con Codex CLI (`gpt-6.2-sol`, `medium`)** ejecutó pruebas de sonda en vivo (*in-memory probes*) y emitió veredicto **REJECTED** al reproducir **bloqueadores reales de integración multi-cuenta y persistencia** que deben corregirse antes de autorizar cualquier despliegue a Demo:

1. **Contaminación cruzada en P7 (`P7Observer` compartido):** En una secuencia `acct_A -> acct_B -> acct_A`, `acct_B` (con $0 de PnL de sesión) heredó el *trailing floor* de **$85** de `acct_A` porque `UnifiedV3System.p7_observer` (`backend/v3/unified_system.py:939`) es una instancia única compartida entre cuentas.
2. **Colisión entre cuentas en Shadow Engines (`#7`):** `ProspectiveShadowRunner` (`backend/services/prospective_shadow_runner.py:94`) y `UnifiedShadowLab` (`backend/v3/unified_system.py:298`) deduplican por `(symbol, bar_timestamp_utc)` sin incluir `account_id`. Cuando `acct_B` procesa la misma barra que ya procesó `acct_A`, ambos motores devuelven error y `acct_B` falla (`dedup_committed = False`). Además, reintentar tras un ciclo parcialmente exitoso falla porque ambos motores Shadow ya consumieron la barra, y cancelar un `Future` en cola deja huérfana la reserva en `_in_flight_bars` y un slot de `_pending_count`.
3. **Contabilización de error de valoración de riesgo (`#9`):** Un fallo de valoración de riesgo en `backend/v3/live_bridge.py:384` incrementó `errors_count` global pero dejó `errors_count = 0` en `acct_st`.
4. **Bloqueo de `enqueue_bar_cycle` durante persistencia en disco (`#9`):** Aunque `_cycle_lock` separó `run_cycle` de `_lock`, `_persist_telemetry` y `_persist_dedup_state` (`backend/v3/live_bridge.py:514-622`) siguen ejecutándose bajo `self._lock`, por lo que `enqueue_bar_cycle` espera si la escritura en disco es lenta.
5. **Brechas parciales (#1, #6, #8 y BTC Shadow):**
   - **#1:** `AdaptivePositionScalingEngine` (`backend/risk/adaptive_position_scaling.py:162`) usa el `volume_min` del bróker (`0.01`) sin aplicar el piso configurado para índices (`0.05` en `USTECm`/`US30m`, `0.14` en `US500m`).
   - **#6:** `trader.py:763` no envía `news_items` / `news_events` dentro de `market_context` hacia `V3LiveBridge.enqueue_bar_cycle`.
   - **#8 / BTC Shadow:** `WeekendIntelligenceMode.run_offline_cycle` (`backend/v3/weekend_intelligence.py:63`) no tiene invocador en el flujo en vivo, y `main.py:154` omite el worker de `BTCUSDTm` al arranque si `execution_enabled=false` y no hay posición abierta, dejando `CryptoIntelligenceEngine` sin alimentación Shadow continua en arranque normal.

---

## 2. Matriz de Verificación Codex CLI (Ronda 4 — `gpt-6.2-sol`)

| Punto | Resultado Ronda 4 | Evidencia / Hallazgo |
| :--- | :--- | :--- |
| **#1 · Rangos de lotaje en índices y riesgo monetario** | **Partial** | `config/settings.json` (`431, 464, 655`) y `execution.py` (`241, 379`) aplican `0.05-0.20` (`USTECm`, `US30m`) y `0.14-0.56` (`US500m`) con validación de riesgo monetario; el path Shadow `adaptive_position_scaling.py:162` devolvió `0.01` para `USTECm` al usar `volume_min=0.01` del bróker. |
| **#2 · Margen no positivo** | **Verified (sizing engine)** | `symbol_adaptive_sizing.py:150` rechaza `available_margin_usd <= 0` en los 3 índices; `live_bridge.py:490` pasa una estimación basada en equity. |
| **#3 · Fallback `chosen_lots = 0.0`** | **Verified** | `adaptive_position_scaling.py:153` usa el tamaño tope si cumple `volume_min` del bróker; persiste la brecha de piso de índices de #1. |
| **#4 · SHORT SL/TP** | **Verified** | `unified_system.py:843` ubica SL arriba de entrada y TP abajo en `SHORT`. |
| **#5 · `profile_id` duplicado** | **Verified** | `multi_account_mt5.py:89` lanza `CrossAccountIsolationError`. |
| **#6 · Presupuesto Groq e ingesta** | **Partial** | `news_intelligence.py:58, 153` resetea por hora e ingiere noticias directamente; `trader.py:763` no pasa `news_items`/`news_events` en `market_context`. |
| **#7 · Reservas in-flight y recuperación** | **Open** | `live_bridge.py:168, 514, 639`, `prospective_shadow_runner.py:94`, `unified_system.py:298`: colisión entre cuentas `acct_A`/`acct_B` en misma barra, reintento fallido tras consumo parcial y fuga de slot al cancelar `Future`. |
| **#8 · Llamadas efectivas y logging** | **Partial** | `live_bridge.py:178, 220, 433-512` llama ciclo unificado, RR, scaling y MTM virtual y registra warnings de cola; `weekend_intelligence.py:63` sin caller vivo y gaps de noticias/BTC. |
| **#9 · Telemetría por cuenta y locking** | **Open** | `live_bridge.py:384, 514-622, 670`, `unified_system.py:939`, `dashboard_queries.py:621`: `DashboardQueries` pasó, pero `p7_observer` contamina entre cuentas ($85 floor), error de riesgo solo va a global y persistencia sigue bajo `_lock`. |
| **#10 · Tests live-components** | **Structure verified** | `tests/test_v3_live_components.py:333, 383`: 6 tests únicos sin duplicados; la suite completa de `pytest` ejecutada fuera del sandbox de Codex obtuvo **`309 passed, 1 warning in 97.85s`**. |

---

## 3. Matriz de Estado Operativo Actual (V3.1 Experimental vs Demo Vivo)

| Componente | Estado en `xrp-trading-bot-exp` | Estado en Demo Vivo (`xrp-trading-bot`, `task-4345`) |
| :--- | :--- | :--- |
| **Motor clásico Demo (`main` / `task-4345`)** | `ACTIVE` (no desplegado) | `ACTIVE` (`RUNNING`, sin alteraciones, rama `main` @ `92e6531`) |
| **V3LiveBridge + UnifiedV3System + P7** | `SHADOW` (`orders_sent_by_v3 = 0`) | `SHADOW` (`V3.0`, `orders_v3 = 0`, >13,260 ciclos) |
| **SymbolAdaptiveSizingEngine + Indices (`USTECm`, `US30m`, `US500m`)** | `ACTIVE` (en `execution.py` exp) / `SHADOW` (en `V3LiveBridge`) | No desplegado |
| **AdaptiveRiskRewardEngine & AdaptivePositionScalingEngine** | `SHADOW` | No desplegado |
| **VirtualAccountEngine (9 cuentas)** | `SHADOW` | V3.0 (6 cuentas) |
| **MultiAccountMT5Coordinator** | `SHADOW` / Experimental (sin cuentas externas conectadas) | No desplegado |
| **CryptoIntelligenceEngine (`BTCUSDTm`)** | `SHADOW` / `DISABLED` ejecución (`execution_enabled=false`, omitido en worker startup sin posición) | No desplegado |
| **RealTimeNewsEngine + WeekendIntelligenceMode** | `SHADOW` / `LOG_ONLY` | No desplegado |
| **Real Trading (`real_trading`)** | `DISABLED` (`real_trading_authorized = False`) | `DISABLED` |

---

## 4. Verificación de Respaldo, Rollback y Bot Vivo

- **Bot Demo vivo (`task-4345`):** Confirmado `RUNNING` en `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot` sin modificaciones ni reinicios (`orders_v3=0`).
- **Respaldo pre-V3:** Verificado en `backups/pre_v3_20261204/` (`backend`, `config`, `data`, `main.py`, `pg_snapshot.json`).
- **Despliegue Demo:** **NO ejecutado ni autorizado**, conforme al veredicto **REJECTED** de Codex CLI (Ronda 4) y la regla de seguridad del proyecto.

---

## 5. Próximos Pasos Requeridos Antes de Solicitar Despliegue a Demo

1. Aislar el estado de `P7Observer` por `account_id` (instancia o diccionario por cuenta en `UnifiedV3System` / `V3LiveBridge`).
2. Incluir `account_id` en la clave de deduplicación de `ProspectiveShadowRunner` y `UnifiedShadowLab` (y evitar consumo irreversible si el ciclo falla parcialmente).
3. Sacar `_persist_telemetry` y `_persist_dedup_state` fuera de `self._lock` (serializar solo con un lock de E/S o snapshots inmutables), y registrar errores de valoración de riesgo en `acct_st`.
4. Pasar `news_items` / `news_events` desde `trader.py` hacia `V3LiveBridge` y permitir worker Shadow de `BTCUSDTm` aunque `execution_enabled=false`.
5. Re-ejecutar `pytest` completo y **Ronda 5 de Codex CLI (`gpt-6.2-sol`)** hasta obtener `APPROVED` o `APPROVED WITH CONDITIONS`.
