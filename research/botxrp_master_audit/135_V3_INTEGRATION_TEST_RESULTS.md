# 135 — V3 Integration Test Results

## 1. Suite Específica V3 (`tests/test_v3_unified_system.py`)
Comando ejecutado en `xrp-trading-bot-exp` (rama `v3.0-unified`):
```powershell
..\xrp-trading-bot\.venv\Scripts\python.exe -m pytest tests/test_v3_unified_system.py -v
```
**Resultado:** `9 passed in 3.09s` (`0 failed`, `0 skipped`).

### Cobertura verificada:
1. `test_replay_identical_champion_only_vs_champion_plus_v3` — Replay idéntico `Champion` solo vs `Champion + V3` (`orders_sent_by_v3 == 0`, `positions_modified_by_v3 == 0`).
2. `test_security_non_executing_modes_and_real_trading_disabled_never_execute` — Ningún componente en `SHADOW`/`LOG_ONLY`/`PASSIVE`/`OFFLINE`/`SIMULATION`/`DISABLED` ni con `real_trading=DISABLED` ejecuta órdenes o modifica posiciones.
3. `test_unified_shadow_lab_accounts_freezes_and_zero_orders` — `UnifiedShadowLab` con cuentas `$50`, `$100`, `$500`, `orders_sent == 0`, `zero_credentials == True`, freeze V2.1 (`2026-12-04T18:55:00Z`) y freeze V3 (`2026-12-04T19:15:00Z`), evaluando los 9 modelos (`Champion`, `P_Core3+P7`, `V21_Calibrated_NoRAG`, `V3_Unified_System`, `TF`, `MB`, `TR`, `SMC/ICT`, `Scalping`).
4. `test_unified_shadow_lab_config_rejects_orders_or_credentials` — Bloqueo de configuraciones que habiliten órdenes o credenciales.
5. `test_invalid_config_startup_failsafe_and_atomic_reload` — Arranque fail-safe a `demo` y rechazo atómico de flags inválidos/contradictorios/ausentes en `reload_flags()`, conservando el `config_hash` previo válido.
6. `test_fault_injection_p7_router_rag_exceptions_keep_champion_intact` — Excepciones simultáneas en Router (`TimeoutError`/`RuntimeError`), P7 (`RuntimeError`) y RAG (`ConnectionError`) capturadas en `system_errors` sin alterar la decisión del Champion.
7. `test_mt5_fault_scenarios_disconnection_stale_tick_wrong_account_lost_reply` — Desconexión MT5 / respuesta perdida, tick duplicado/vencido y equidad cero/cuenta inválida con `orders_sent_by_v3 == 0`.
8. `test_postgresql_failure_and_restart_with_open_positions_and_duplicate_partials` — Consolidación de parciales (`consolidate_partials`), idempotencia ante reintento post-commit sin duplicar órdenes y reinicio con posiciones abiertas y estado P7 persistido en `LOG_ONLY`.
9. `test_sl_tp_fail_gaps_incomplete_data_extreme_spread_and_extreme_correlation` — Datos incompletos, spread extremo (`0.05`) vetado por Router en shadow y correlación extrema observada por P7 con `apply_modifications == False`.

## 2. Suite Completa del Repositorio (`tests/`)
Comando ejecutado en `xrp-trading-bot-exp` (rama `v3.0-unified`):
```powershell
..\xrp-trading-bot\.venv\Scripts\python.exe -m pytest tests -q --tb=short
```
**Resultado:** `293 passed, 1 warning in 95.41s (0:01:35)` (`0 failed`, `0 skipped`).

## 3. Métricas de `UnifiedShadowLab` (Verificación Determinista Post-Freeze V3)
- `shadow_only`: `True`
- `zero_credentials`: `True`
- `orders_sent`: `0`
- `v21_freeze_timestamp_utc`: `2026-12-04T18:55:00Z`
- `v3_freeze_timestamp_utc`: `2026-12-04T19:15:00Z`
- `virtual_accounts_usd`: `[50.0, 100.0, 500.0]`
- En la corrida determinista de 3 barras (`XAUUSDm`, `hour_lima=14`):
  - `Champion`, `TF`, `MB`, `TR`, `SMC/ICT`, `Scalping`: `signals_seen=3`, `approved_entries=3`, `vetoed_entries=0`, `orders_sent=0`.
  - `P_Core3+P7`, `V21_Calibrated_NoRAG`, `V3_Unified_System`: `signals_seen=3`, `approved_entries=0`, `vetoed_entries=3` (sesión estricta del Router fuera de ventana NY/London para `hour_lima=14`), `orders_sent=0`.
