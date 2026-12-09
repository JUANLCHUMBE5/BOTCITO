# 87 — Portfolio Profit Stress Test (FASE 4 — Protección Financiera)

- **Repositorio bajo prueba:** `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp`
- **Módulo evaluado:** [`backend/risk/portfolio_profit.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/risk/portfolio_profit.py) (`PortfolioProfitSupervisor`, `GlobalProfitTrailingEngine`)
- **Suite de pruebas:** [`tests/test_portfolio_profit.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/tests/test_portfolio_profit.py)
- **Comando ejecutado:** `..\xrp-trading-bot\.venv\Scripts\python.exe -m pytest tests/test_portfolio_profit.py -v`
- **Resultado global:** **13 passed in 2.15s** (4 pruebas base existentes + 9 pruebas de estrés/reconciliación añadidas).

---

## 1. Resumen de los 8 Escenarios Obligatorios

| # | Escenario | Prueba(s) | Estado | Verificación clave |
| :--- | :--- | :--- | :--- | :--- |
| 1 | **Retrocesos del beneficio global** | `test_stress_1_global_profit_drawdown_adaptive_tiers_and_monotonic_floor`, `test_observed_live_trajectory_survives_pullback_and_protects_peak` | PASS | Escalado de tiers adaptativos (`$35→25%`, `$60→20%`, `$90→15%`, `$120→12%`), piso monotónico (`trailing_floor_usd` nunca retrocede), `TIGHTEN_PROTECTION` al 10%, `BLOCK_NEW_ENTRIES` al 12%, anti-flicker con `confirmation_ticks=2` y `CONDITIONAL_CLOSE_ALL` al confirmar brecha. |
| 2 | **Cierres parciales** | `test_stress_2_multiple_partial_closes_and_milestone_stepping`, `test_partial_close_does_not_trigger_false_drawdown` | PASS | Invarianza de `net_session_profit_usd = realized_session_pnl_usd + unrealized_floating_pnl_usd` al convertir flotante en realizado (`drawdown_from_peak_usd == 0.0`), bloqueo de re-disparo mientras `last_partial_realized_delta_usd > 0` y escalón mínimo de `+$25` (`partial_milestone_triggered_usd + 25.0`). |
| 3 | **Reversiones simultáneas** | `test_stress_3_simultaneous_reversals_across_portfolio` | PASS | Caída sincronizada de 4 posiciones multi-activo (`USTECm`, `XAUUSDm`, `EURUSDm`, `BTCUSDTm`) de `+$140` a `-$20`: `CONDITIONAL_CLOSE_ALL` apunta al 100% de los `target_position_ids` con `close_ratio=1.0` y activa `block_new_entries=True`. |
| 4 | **Reinicios (persistencia en disco)** | `test_stress_4_restarts_persistence_and_session_isolation`, `test_state_persistence_survives_restart` | PASS | Escritura atómica (`.tmp` + `replace`, sin archivo `.tmp` residual), preservación tras reinicio de `flow_adjusted_peak_usd`, `trailing_floor_usd`, `partial_milestone_triggered_usd` y `breach_streak`, más aislamiento estricto por `session_id`. |
| 5 | **Desconexiones** | `test_stress_5_disconnections_and_stale_or_empty_snapshots` | PASS | Salto temporal de 15 min y snapshot vacío transitorio (`[]`): no emite `CONDITIONAL_CLOSE_ALL` sobre 0 posiciones, conserva pico/piso intactos y resetea `breach_streak=0` al reconectar si el neto sigue sobre el piso. |
| 6 | **Fallos al ejecutar parciales** | `test_stress_6_partial_execution_failure_no_spam_and_trailing_still_protects` | PASS | Si el broker falla al ejecutar `TAKE_PARTIAL` (`realized_session_pnl_usd` no sube), `partial_milestone_triggered_usd` evita spam de órdenes en ticks consecutivos y el trailing global sigue protegiendo con `CONDITIONAL_CLOSE_ALL` si el mercado revierte. |
| 7 | **Gaps de mercado** | `test_stress_7_market_gaps_positive_and_negative_with_min_floor` | PASS | Gap alcista (`$0 → $150`) arma inmediatamente en el tier de 12% (`floor=$132.00`) y dispara `TAKE_PARTIAL`; gap bajista (`+$150 → -$40`) respeta `min_locked_floor_usd` (`$25.00`), dispara `CONDITIONAL_CLOSE_ALL` y bloquea nuevas entradas. |
| 8 | **Exposición correlacionada** | `test_stress_8_correlated_exposure_buckets_and_usdjpy_inversion`, `test_correlation_reduction_tighten_protection_and_partials` | PASS | Detección de buckets (`US_EQUITY`, `USD_EXPOSURE` incluyendo inversión `USDJPYm LONG` junto a `EURUSDm/GBPUSDm SHORT`), ajuste de `effective_trailing_pct` por `correlation_tighten_factor` y `REDUCE_CORRELATION` (`close_ratio=0.5`) sobre las posiciones de menor PnL del cluster. |

---

## 2. Verificación de Idempotencia, Persistencia y Reconciliación

1. **Idempotencia (`test_idempotency_and_action_reconciliation_on_close_all`):**
   - Evaluaciones repetidas en estado estable retornan `[PortfolioActionType.HOLD]` sin mutar `flow_adjusted_peak_usd`, `trailing_floor_usd` ni `breach_streak`.
   - `TAKE_PARTIAL` actualiza `partial_milestone_triggered_usd` y persiste a disco de inmediato, evitando duplicación tras reinicios o fallos de ejecución.
2. **Persistencia (`GlobalProfitTrailingEngine.save_state` / `load_state`):**
   - Serialización JSON atómica vía archivo temporal `.tmp` reemplazado con `Path.replace`.
   - Validación de `session_id` al cargar para evitar contaminación entre sesiones distintas.
3. **Reconciliación de acciones (`PortfolioProfitSupervisor.evaluate`):**
   - Cuando `close_triggered` es `True` (`CONDITIONAL_CLOSE_ALL`), las acciones `REDUCE_CORRELATION`, `TIGHTEN_PROTECTION` y `TAKE_PARTIAL` quedan suprimidas (`not close_triggered`), evitando órdenes contradictorias sobre las mismas posiciones.
   - `BLOCK_NEW_ENTRIES` permanece compatible y `block_new_entries=True` se mantiene activo ante cierres globales, drawdowns ≥ `block_entries_on_drawdown_pct` o sobre-concentración de cluster.
   - **Nota operativa observada:** El conteo de `breach_streak` avanza por llamada a `evaluate()` mientras `net_session <= trailing_floor_usd`; si un caller reinyecta exactamente el mismo tick repetido durante una desconexión en zona de brecha, `confirmation_ticks` avanzará por cada invocación (comportamiento esperado para un motor stateless respecto a deduplicación de timestamps).

---

## 3. Salida de `pytest`

```text
============================= test session starts =============================
platform win32 -- Python 3.14.3, pytest-8.4.2, pluggy-1.6.0 -- C:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp
plugins: anyio-4.15.1
collecting ... collected 13 items

tests/test_portfolio_profit.py::test_partial_close_does_not_trigger_false_drawdown PASSED [  7%]
tests/test_portfolio_profit.py::test_observed_live_trajectory_survives_pullback_and_protects_peak PASSED [ 15%]
tests/test_portfolio_profit.py::test_state_persistence_survives_restart PASSED [ 23%]
tests/test_portfolio_profit.py::test_correlation_reduction_tighten_protection_and_partials PASSED [ 30%]
tests/test_portfolio_profit.py::test_stress_1_global_profit_drawdown_adaptive_tiers_and_monotonic_floor PASSED [ 38%]
tests/test_portfolio_profit.py::test_stress_2_multiple_partial_closes_and_milestone_stepping PASSED [ 46%]
tests/test_portfolio_profit.py::test_stress_3_simultaneous_reversals_across_portfolio PASSED [ 53%]
tests/test_portfolio_profit.py::test_stress_4_restarts_persistence_and_session_isolation PASSED [ 61%]
tests/test_portfolio_profit.py::test_stress_5_disconnections_and_stale_or_empty_snapshots PASSED [ 69%]
tests/test_portfolio_profit.py::test_stress_6_partial_execution_failure_no_spam_and_trailing_still_protects PASSED [ 76%]
tests/test_portfolio_profit.py::test_stress_7_market_gaps_positive_and_negative_with_min_floor PASSED [ 84%]
tests/test_portfolio_profit.py::test_stress_8_correlated_exposure_buckets_and_usdjpy_inversion PASSED [ 92%]
tests/test_portfolio_profit.py::test_idempotency_and_action_reconciliation_on_close_all PASSED [100%]

============================= 13 passed in 2.15s ==============================
```
