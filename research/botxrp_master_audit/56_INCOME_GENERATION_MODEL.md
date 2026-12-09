# 56. Modelo de Generación de Ingresos (Income Generation Model)

> **Base empírica verificada:** `mt5_snapshot.json` (cuenta Exness Demo `480694529`, balance `$301.08`, apalancamiento `1:2000`) y `pg_snapshot.json` (`n = 59` cierres reales con `pnl != 0`, `risk_budget = $25.00`).

---

## 1. Descomposición de las 8 Operaciones Ganadoras (`791909859..792643191`)

Las 8 posiciones cerradas en la sesión del `2026-12-04 06:01:15 UTC` generaron **`+$129.10`** brutos (`+43.03%` sobre `$300.00`). Sin embargo, el análisis por `position_id` y `context_json` demuestra que el resultado estuvo dominado por el **tamaño de exposición** (`risk_budget = $25.00`, ~`7.9%–8.3%` del capital por operación):

| `position_id` | Símbolo | Lote Real | `volume_min` | Riesgo SL (`$`) | PnL Total (`$`) | Múltiplo `R` | PnL @ `0.01` (`$`) | Riesgo @ `0.01` (`$`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `791909859` | `EURUSDm` | `0.14` | `0.01` | `$24.08` | `+$5.74` | `+0.24R` | `+$0.41` | `$1.72` |
| `791935543` | `US30m` | `0.12` | `0.05` | `$24.54` | `+$22.10` | `+0.90R` | `+$1.84` | `$2.05` |
| `791943842` | `EURJPYm` | `0.12` | `0.01` | `$22.57` | `+$15.53` | `+0.69R` | `+$1.29` | `$1.88` |
| `792273459` | `US30m` | `0.11` | `0.05` | `$24.01` | `+$17.05` | `+0.71R` | `+$1.55` | `$2.18` |
| `792352301` | `USTECm` | `0.22` | `0.05` | `$24.07` | `+$39.73` | `+1.65R` | `+$1.81` | `$1.09` |
| `792373436` | `US500m` | `0.85` | `0.14` | `$24.95` | `+$17.78` | `+0.71R` | `+$0.21` | `$0.29` |
| `792639936` | `USTECm` | `0.10` | `0.05` | `$23.51` | `+$6.17` | `+0.26R` | `+$0.62` | `$2.35` |
| `792643191` | `EURJPYm` | `0.12` | `0.01` | `$22.50` | `+$5.00` | `+0.22R` | `+$0.42` | `$1.87` |
| **Total / Promedio** | — | — | — | **`$190.23`** | **`+$129.10`** | **`+0.6786R`** | **`+$8.14`** | **`$1.68` avg** |

### Separación: Calidad de Entrada vs. Tamaño de Exposición (Cuenta `$300`)
- **Calidad de entrada (1.0% riesgo = `$3.00`/trade):** Las mismas 8 entradas hubieran producido **`+$16.16` (`+5.39%`)** (**`12.5%`** del `$129.10`).
- **Tamaño de exposición (`~7.93%` riesgo/trade promedio, `$23.78`):** Aportó **`+$112.94`** (**`87.5%`** del `$129.10`).
- **Conclusión:** El edge de entrada existe (`+0.68R` en esa racha; `+0.0554R`/cierre y `Profit Factor = 1.285` en la muestra histórica de 59 cierres), pero replicar `+$129.10` con `$300` requeriría asumir ~8% de riesgo por operación, lo cual es estadísticamente insostenible.

---

## 2. Recálculo por Lotaje (`0.01–0.04`) y Capital (`$50, $100, $200, $300`)

> **Restricción crítica `volume_min` en Exness Standard (`mt5_snapshot.json`):** `USTECm = 0.05`, `US30m = 0.05`, `US500m = 0.14`. Solo `EURUSDm`, `EURJPYm` y `XAUUSDm` permiten `0.01–0.04`. Por ello se distinguen: (A) **Escenario Teórico / Standard Cent** (8/8 trades lineales) y (B) **Exness Standard Viable** (solo `3/8` trades: `EURUSDm` + `2x EURJPYm`).

| Lotaje | PnL 8/8 (Teórico/Cent) | Riesgo Avg 8/8 | Retorno `$50` / `$100` / `$200` / `$300` (8/8) | PnL 3/8 (Standard Viable) | Riesgo Avg 3/8 | Retorno `$50` / `$100` / `$200` / `$300` (3/8) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`0.01`** | `+$8.14` | `$1.68` (`max $2.35`) | `16.29% / 8.14% / 4.07% / 2.71%` | `+$2.12` | `$1.83` | `4.24% / 2.12% / 1.06% / 0.71%` |
| **`0.02`** | `+$16.29` | `$3.36` (`max $4.70`) | `32.58% / 16.29% / 8.14% / 5.43%` | `+$4.24` | `$3.65` | `8.48% / 4.24% / 2.12% / 1.41%` |
| **`0.03`** | `+$24.43` | `$5.04` (`max $7.05`) | `48.87% / 24.43% / 12.22% / 8.14%` | `+$6.36` | `$5.48` | `12.72% / 6.36% / 3.18% / 2.12%` |
| **`0.04`** | `+$32.58` | `$6.72` (`max $9.40`) | `65.16% / 32.58% / 16.29% / 10.86%` | `+$8.48` | `$7.30` | `16.97% / 8.48% / 4.24% / 2.83%` |

### Impacto de `volume_min` en Índices US (Exness Standard)
| Símbolo | `volume_min` | Riesgo Avg @ `volume_min` | `% de $50` | `% de $100` | `% de $200` | `% de $300` | Veredicto |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `US30m` | `0.05` | `$10.57` | **`21.1%`** | **`10.6%`** | `5.3%` | `3.5%` | Bloqueado en `$50–$100` |
| `USTECm` | `0.05` | `$8.61` | **`17.2%`** | **`8.6%`** | `4.3%` | `2.9%` | Bloqueado en `$50–$100` |
| `US500m` | `0.14` | `$4.11` | **`8.2%`** | **`4.1%`** | `2.1%` | `1.4%` | Viable desde `$200–$300` |
| `EURUSDm` | `0.01` | `$1.72` | `3.4%` | `1.7%` | `0.9%` | `0.6%` | Viable en Standard desde `$100` |
| `EURJPYm` | `0.01` | `$1.88` | `3.8%` | `1.9%` | `0.9%` | `0.6%` | Viable en Standard desde `$100` |
