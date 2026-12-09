# 63. Motor de Protección de Ganancias (Profit Protection Engine)

> **Implementación:** `AdaptiveCapitalManager.update_equity` y `check_capital_protection` en `xrp-trading-bot-exp/backend/risk/adaptive_capital.py`.

---

## 1. Problema Observado en la Operativa Real

En `pg_snapshot.json`, varias posiciones alcanzaron parciales ganadores (`partial_tp_ladder_1` de `+$7.49` a `+$19.39`) o cerraron con `+$129.10` en una sesión, mientras que en la misma ventana de 40 horas hubo **14 cierres negativos** entre `-$4.10` y `-$25.33` que redujeron el neto acumulado de los `59` cierres a **`+$81.71`**. Sin un candado intradía de ganancias (*Profit Lock*), una sesión excepcional puede devolverse en la siguiente racha de 2–3 stops.

---

## 2. Mecánica de Tres Capas del Profit Protection Engine

1. **Profit Lock Ratchet (Candado de Ganancia Diaria):**
   - **Activación (`profit_lock_arm_pct = 0.03`):** Cuando el PnL diario alcanza `+3.0%` del `daily_start_equity` (ej. `+$9.00` en `$300`), se arma el candado.
   - **Piso dinámico (`profit_lock_retain_ratio = 0.60`):** El piso se fija en `60%` de `daily_peak_pnl_usd` (solo sube, nunca baja durante el día).
   - **Disparo:** Si el PnL diario retrocede hasta `<= profit_lock_floor_usd`, `check_capital_protection()` detiene nuevas entradas por el resto de la sesión, asegurando mínimo el `60%` del pico intradía.
   - *Validado en `test_profit_protection_engine_locks_intraday_gains`*: con `$300` -> pico `$330` (`+$30`) -> piso `$18`; al caer a `$317` (`+$17`), bloquea nuevas operaciones.
2. **Daily Profit Throttle (`daily_profit_cap_pct = 0.08`):**
   - Al superar `+8.0%` en el día, el tamaño de nuevas posiciones se reduce automáticamente a la mitad (`0.50x`) para evitar devolver ganancias por exceso de confianza.
3. **Resguardo de Capital Semilla y Retiros (`compute_weekly_withdrawal`):**
   - Transfiere entre `10%` y `50%` de la ganancia neta semanal fuera de la cuenta de margen a partir de `$125–$1,000+`, aislando el beneficio realizado del riesgo de mercado.
