# 79 — Descubrimiento de Patrones Ganadores (Normalización por R vs Históricos)

**Fecha:** 2026-12-04  
**Base histórica analizada:** `backups/pre_p0_20261204/postgres_backup.json` (`823` posiciones, `3343` trades; `260` posiciones `CLOSED` emparejadas con cierres limpios, `224` con `risk_usd > $0.10` verificable).

---

## 1. El Efecto del Lotaje: Normalización por `R` (`PnL / risk_usd`)

Comparar operaciones solo por USD distorsiona la calidad estadística porque la versión pre-P0 operaba con `risk_budget = $25.00` y lotes de hasta `0.85`, mientras que históricos anteriores operaron con `risk_usd = $1.69–$9.25` y lotes `0.01–0.10`.

| Cohorte | N (con R) | PnL Mediano | Lote Mediano | Riesgo Inicial Mediano | `R` Mediano | `R` Promedio |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **8 Ganadoras Actuales (`2026-12-04`)** | **8 (8)** | **`+$16.29`** | **`0.12`** | **`$24.04`** | **`+0.70R`** | **`+0.67R`** |
| Históricas Ganadoras Totales (`> $0`) | `94 (88)` | `+$3.70` | `0.03` | `$3.32` | `+0.95R` | `+1.47R` |
| Históricas Grandes (`>= $10`) | `22 (21)` | `+$16.02` | `0.06` | `$9.25` | **`+2.26R`** | **`+2.90R`** |
| Históricas Mega (`>= $20`) | `8 (7)` | `+$27.75` | `0.09` | `$21.93` | **`+3.27R`** | **`+3.41R`** |
| Históricas Perdedoras (`< $0`) | `166 (136)` | `-$3.10` | `0.02` | `$3.04` | `-1.00R` | **`-1.97R`** |

### Hallazgo central
1. **Las 8 ganadoras actuales NO son "home runs" de alto `R`:** su `R` mediano es **`+0.70R`** (rango `0.22R` a `1.65R`), **inferior** al de las ganadoras históricas `>= $10` (`+2.26R`) y `>= $20` (`+3.27R`).
2. **Su PnL elevado (`+$129.10`) se explica por dos factores:**
   - **Apalancamiento de lote pre-P0 (`0.10` a `0.85` lotes, riesgo `$24/trade`)**: un modesto `+0.70R` produjo `+$16–$39` por operación.
   - **Alta tasa de acierto simultánea (`8/8`)** en un único evento direccional `RISK_OFF`.
3. **Comparación con top históricas por `R`:**
   - `pid=113716 BTCUSDTm SHORT`: **`+9.21R`** (`+$15.61`, lote `0.02`, riesgo `$1.69`).
   - `pid=113590 GBPJPYm SHORT`: **`+8.05R`** (`+$16.43`, lote `0.02`, riesgo `$2.04`).
   - `pid=113264 US500m LONG`: **`+6.29R`** (`+$26.52`, lote `0.28`, riesgo `$4.22`).
   - `pid=113261 USTECm LONG`: **`+6.06R`** (`+$26.81`, lote `0.10`, riesgo `$4.43`).
   - `pid=113835 XAUUSDm LONG` (`zone_bos_retest_m15_long`): **`+3.43R`** (`+$83.55`, lote `0.02`, riesgo `$24.36`).
4. **Asimetría negativa en perdedoras históricas:** las perdedoras tuvieron `mean_R = -1.97R` (peor que `-1.00R`), reflejo directo de los bugs pre-P0 de conversión JPY y lotes sobredimensionados que P0 acaba de corregir.

---

## 2. Patrones Comunes vs Diferenciadores en las 8 Ganadoras

| Dimensión | Patrón Observado en las 8 Operaciones | Implicación |
| :--- | :--- | :--- |
| **Dirección** | **100% SHORT (8/8)** | Capturaron un único impulso macro `RISK_OFF`. |
| **Setup / TF** | 7 `M5` (`score 84`), 1 `M15` (`score 88`) | El motor `M5` generó entradas tempranas y *scale-ins* tras BE. |
| **Gestión de Parciales** | 5 con parcial 50% en ~`0.30R–0.65R` (`USTECm`, `US30m`, `US500m`) | Aseguró `+$33.21` temprano, pero redujo captura final en `USTECm` (`57.9%` vs `MFE 2.85R`). |
| **MAE** | `7/8` tuvieron `MAE <= 0.42R` (mediana `0.219R`) | Entradas limpias, excepto `EURJPYm 791943842` (`MAE 0.829R`). |
| **Cierre** | Manual sincronizado (`06:01:15 UTC`) | Evitó posible reversión pre-Londres y preservó el `+0.67R` promedio. |
