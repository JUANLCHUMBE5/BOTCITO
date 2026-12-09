# 136 — BOTXRP V3.0: Auditoría Independiente con Codex CLI y Verificación Causal

**Fecha:** 2026-12-04  
**Rama experimental:** `v3.0-unified` (base `d92ca1c`) en `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp`  
**Veredicto final de Codex CLI:** **APROBADO PARA SHADOW V3.0**  
**Suite completa verificada (`pytest`):** `295 passed, 1 warning in 94.94s (0:01:34)`

---

## 1. Resumen del Ciclo de Auditoría Independiente (Codex CLI)

La auditoría independiente se ejecutó mediante `codex exec --sandbox read-only -` sobre `backend/v3/unified_system.py`, `backend/v3/feature_flags.py` y `tests/test_v3_unified_system.py` en tres rondas iterativas hasta cerrar todos los hallazgos bloqueantes:

| Ronda | Hallazgos detectados por Codex CLI | Corrección aplicada | Verificación posterior |
| :--- | :--- | :--- | :--- |
| **Ronda 1 (`task-4075`)** | 1. **Crítico:** `AdaptiveStrategyRouter`, `AdaptiveCapitalManager` (`setup_score` / `sl_distance`), `ProspectiveShadowRunner` y `UnifiedShadowLab` recibían `signals` sin filtrar en lugar de `causal_signals`.<br>2. **Alto:** El pre-filtro causal dejaba pasar señales sin `as_of_utc` o barras sin `bar_timestamp_utc`, y un timestamp malformado podía lanzar `ValueError`. | Se exigió `bar_timestamp_utc` y `as_of_utc` válidos antes de Champion/hook y se enrutó exclusivamente `causal_signals` a todos los consumidores (`router`, `adaptive_capital`, `prospective_runner`, `shadow_lab`). | Verificado en Ronda 2 (`task-4096`). |
| **Ronda 2 (`task-4096`)** | 1. **Bloqueante:** `_parse_utc("2026-12-04")` aceptaba fechas sin hora asignando `00:00:00Z`.<br>2. **Bloqueante:** El test `test_causal_prefilter_strips_missing_or_malformed_timestamps_before_hook` usaba `champion_hook=` en vez de `champion_order_hook=`. | Se creó `_parse_strict_utc_timestamp` exigiendo hora y zona horaria explícita y se corrigió la firma del test con control positivo (`len(hook_calls) == 1`) y controles negativos. | Verificado en `test_v3_unified_system.py` (`11 passed in 2.57s`). |
| **Ronda 3 (`task-4113` -> `task-4127`)** | 1. **Bloqueante:** Python `datetime.fromisoformat("2026-12-04T19:15:00+00:99")` normalizó un offset fuera de rango a `17:36Z`.<br>2. **Bloqueante:** `#8 ProspectiveShadowRunner` y `#9 UnifiedShadowLab` volvían a evaluar `snapshot.bar_timestamp_utc` con `_parse_utc` cuando `bar_dt is None`. | Se añadió validación regex `(?:Z|[+-](?:[01]\d|2[0-3]):?[0-5]\d)$` en `_parse_strict_utc_timestamp` y los gates `#8` y `#9` ahora verifican `bar_dt is not None` y `bar_dt >= freeze`. | **Codex CLI (`task-4127`):** `APROBADO PARA SHADOW V3.0`.<br>**Pytest completo (`task-4126`):** `295 passed, 1 warning in 94.94s`. |

---

## 2. Evidencia Directa de Codex CLI (`task-4127`)

En ejecución read-only independiente contra `UnifiedV3System.from_config(...)`, Codex CLI midió directamente las llamadas a `evaluate_bar` de `ProspectiveShadowRunner` y `UnifiedShadowLab`:

| Timestamp de la barra (`bar_timestamp_utc`) | `ProspectiveShadowRunner.evaluate_bar` | `UnifiedShadowLab.evaluate_bar` | Resultado |
| :--- | :---: | :---: | :--- |
| `2026-12-05` (sin hora) | `0` | `0` | Rechazada por `causality_guard` |
| `2026-12-05T12:00:00+00:99` (offset inválido) | `0` | `0` | Rechazada por `causality_guard` |
| `2026-12-05T12:00:00Z` (válida post-freeze) | `1` | `1` | Evaluada en Shadow (`orders_sent=0`) |

---

## 3. Otras Verificaciones Confirmadas por Codex CLI

- **`ACCEPTED` único en OpportunityIntelligence:** Solo el `signal_id` ganador de `INTRADAY_ZBR` (`selected_zbr_id`) se marca `ACCEPTED` cuando `champion_decision.approved` es `True`.
- **No contaminación de RAG:** Se eliminó `record_operational_experience(..., won=champion_decision.approved)`; en el ciclo solo se emiten eventos `SIGNAL_EVALUATED` sin asignar resultado de operación.
- **`reload_flags` atómico y fail-safe:** Usa `fail_safe=False` sobre `Mapping`; ante configuración inválida, contradictoria o booleano no estricto en `real_trading_authorized` / `auto_promotion_enabled`, rechaza el cambio y conserva `config_hash` previo.
- **Cero ejecución en Shadow/Log-Only/Disabled:** `orders_sent_by_v3 == 0` y `positions_modified_by_v3 == 0` bajo todas las combinaciones de falla y modo no-activo.
