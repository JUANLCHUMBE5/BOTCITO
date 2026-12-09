# 181 — V3.1C: Estabilización Transaccional Ronda 12 (Estado Congelado)

**Fecha:** 2026-12-05  
**Estado:** **BLOCKED** (Congelada su integración operativa conforme a Fase 18; no se inicia Ronda 13 automática)  

## 1. Avances Confirmados en Ronda 12
- **`committed_summary()` (`virtual_accounts.py:204, 351`):** **PASS** en Codex (2,336 lecturas concurrentes, 700 finalizations + 700 rollbacks, **0 `AttributeError`**, **0 exposición de `393.4156`**).
- **Aislamiento por cuenta (`tx_state_store.py:195`, `live_bridge.py:330`):** **PASS** en aislamiento (`acct_B` encoló y confirmó en `48 ms` mientras `acct_A` estuvo pausado pre-`COMMIT`; versiones globales `1, 2, 3` distintas).
- **Recuperación P7 y Seguridad:** **PASS** (`trailing_floor_usd=225.28`, 1 registro JSONL tras 2 reinicios, `real_trading=DISABLED`, `orders_sent_by_v3=0`).
- **Pytest completo (`xrp-trading-bot-exp`):** **`373 passed, 1 warning, 0 failed`** (`114.62s`), incluyendo `tests/test_v31_round12_final_stabilization.py` (`4 passed in 4.00s`).

## 2. Diagnóstico Concreto Pendiente en `V3.1C` (Congelado en Experimental)
1. En `_hydrate_from_tx_store()` (`live_bridge.py:1439, 1529`), la reconstrucción de `v3_live_telemetry.json` tras borrado debe agregar `cycles_by_symbol` y `p7_decisions_count` desde las cuentas hidratadas de SQLite.
2. En `_hydrate_payload` (`virtual_accounts.py:389`), validar `isinstance(d, dict)` antes de leer `d["account_label"]` para tolerar portfolios `null`.
3. En `on_bar_cycle` (`live_bridge.py:795, 1106`), calcular el contador global `cycles_total` desde el agregado comprometido (o dentro de la asignación atómica post-`COMMIT`) para que la proyección global nunca quede en `2` cuando SQLite tiene `3`.
