# 159 — Backtest Causal de Bitcoin (`BTCUSDTm`) y Viabilidad `$50–$1,000`

**Fuente:** `mt5.copy_rates_from_pos("BTCUSDTm", M5, 0, 3000)` en `Exness-MT5Trial11` + `AdaptivePositionScalingEngine`.

---

## 1. Especificaciones Reales MT5 (`BTCUSDTm` vs `BTCUSDm`)
- `BTCUSDTm` (activo en `settings.json`, `74` barras H1 en `1–4 Dic`): `volume_min = 0.01`, `volume_max = 200.0`, `volume_step = 0.01`, `contract_size = 1.0`, `tick_value = 0.0099978`, `tick_size = 0.01`, `spread = 640` (`$6.40`), `margin_at_vmin = $0.22`, `swap_long = -1226.0`, `swap_short = 0.0`.

## 2. Backtest Causal (`3,000` velas M5, IS `60%` / OOS `40%`, costo `-0.08R`)

| Estrategia | `n` | Win Rate | Profit Factor | Expectancy Total | Expectancy OOS |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`NewsEvent_Shock`** | `33` | **`39.4%`** | **`1.20`** | **`+0.131R`** | **`+0.118R`** |
| **`LiqCascade_Proxy`** | `19` | `36.8%` | `1.08` | `+0.056R` | `+0.087R` |
| **`SMC_ICT`** | `180` | `31.7%` | `1.00` | `+0.003R` | `+0.239R` |
| **`TR`** | `122` | `27.9%` | `0.85` | `-0.116R` | `-0.089R` |
| **`ZBR_Proxy`** | `146` | `28.1%` | `0.85` | `-0.119R` | `-0.235R` |
| **`MB`** | `114` | `26.3%` | `0.80` | `-0.159R` | `-0.015R` |
| **`TF`** | `94` | `23.4%` | `0.63` | `-0.302R` | `-0.483R` |

## 3. Viabilidad por Capital (`SL = $350`, `0.01` lote = `$3.50` de riesgo)
- **`$50` y `$100` Standard:** **RECHAZADO** (`$3.50 > 2%` del capital).
- **`$200`, `$330.61`, `$500`, `$1,000` Standard:** Aprobado `×1` (`0.01` lote, `$3.50` riesgo, `$0.22` margen).
- **Decisión:** Mantener `BTCUSDTm` estrictamente en **Shadow** hasta acumular muestra OOS robusta.
