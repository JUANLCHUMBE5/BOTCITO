# 76 — Portfolio Profit Optimization Results

## 1. Comparativa Experimental `P0` vs `P1..P7` (`500` Sesiones Correlacionadas)

| Política | Descripción | Neto Medio (`$`) | Pico Medio (`$`) | Retención (`%`) | Giveback Medio (`$`) | Giveback (`%`) | Salidas Prematuras (`%`) | Giveback Catastrófico `>40%` (`%`) | Profit / Giveback | Sharpe Sesión |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`P0`** | Actual (sin trailing global) | `$63.96` | `$99.55` | `64.3%` | `$35.59` | `35.7%` | `0.0%` | **`42.0%`** | `1.80` | `1.81` |
| **`P1`** | Trailing 20% flotante bruto | `$83.96` | `$99.55` | `84.3%` | `$15.59` | `15.7%` | `1.2%` | `0.0%` | `5.39` | `3.56` |
| **`P2`** | Trailing 20% neto ajustado | `$83.11` | `$99.55` | `83.5%` | `$16.44` | `16.5%` | `0.0%` | `0.0%` | `5.05` | `3.63` |
| **`P3`** | Trailing 10% neto + 2-tick | `$85.34` | `$99.55` | `85.7%` | `$14.22` | `14.3%` | `0.0%` | `0.0%` | `6.00` | **`3.65`** |
| **`P4`** | Adaptive Tiered Trailing | `$82.33` | `$99.55` | `82.7%` | `$17.22` | `17.3%` | `0.0%` | `0.0%` | `4.78` | `3.36` |
| **`P5`** | Volatility-Adjusted Adaptive | `$82.33` | `$99.55` | `82.7%` | `$17.22` | `17.3%` | `0.0%` | `0.0%` | `4.78` | `3.36` |
| **`P6`** | Correlation-Aware Portfolio | `$84.05` | `$99.55` | `84.4%` | `$15.50` | `15.6%` | `0.0%` | `0.0%` | `5.42` | `3.43` |
| **`P7`** | **Hybrid Supervisor Completo** | **`$92.28`** | `$99.55` | **`92.7%`** | **`$7.78`** | **`7.8%`** | **`0.0%`** | **`0.0%`** | **`11.86`** | `3.28` |

---

## 2. Ganancia Incremental de `P7` frente a `P0` (Actual)

- **Beneficio neto medio por sesión:** **`$63.96 -> $92.28`** (**`+$28.32 USD` / `+44.3%`**).
- **Retención del pico de sesión:** **`64.3% -> 92.7%`** (**`+28.4 pp`**).
- **Reducción de Profit Giveback:** **`$35.59 -> $7.78`** (**`-78.1%`**).
- **Eliminación de givebacks catastróficos (`>40%`):** **`42.0% -> 0.0%`**.
- **Salidas prematuras por parciales:** **`0.0%`** (vs `1.2%` en `P1` sobre flotante bruto).

---

## 3. Validación Unitaria y de Integración (`xrp-trading-bot-exp`)

Ejecución de `python -m pytest tests/test_portfolio_profit.py -v` en `c:\Users\leonc\OneDrive\Documentos\Playground\xrp-trading-bot-exp`:
- `test_partial_close_does_not_trigger_false_drawdown` — **PASSED**
- `test_observed_live_trajectory_survives_pullback_and_protects_peak` — **PASSED**
- `test_state_persistence_survives_restart` — **PASSED**
- `test_correlation_reduction_tighten_protection_and_partials` — **PASSED**
- **Resultado:** **`4 passed in 2.42s`**.

## 4. Recomendación de Despliegue (Sin Modificar Producción Aún)

1. Integrar `PortfolioProfitSupervisor` y `GlobalProfitTrailingEngine` como capa de supervisión en `AccountRuntime` cuando `uses_mt5_orders(trading_mode)` esté activo, alimentando `symbol_unrealized_pnl` desde MT5 en cada ciclo.
2. Configuración recomendada inicial en demo: **`P7`** (`activation_usd=35.0`, `adaptive_tiers=((35, 0.25), (60, 0.20), (90, 0.15), (120, 0.12))`, `confirmation_ticks=2`, `max_cluster_positions=2`, `partial_trigger_usd=75.0`, persistencia JSON en `logs/portfolio_profit_state.json`).
