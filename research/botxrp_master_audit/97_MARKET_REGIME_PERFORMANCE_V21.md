# 97 — Market Regime Performance & SMC/ICT Shadow Audit (BOTXRP V2.1)

**Fecha:** 2026-12-04 (America/Lima)  
**Entorno evaluado:** `xrp-trading-bot-exp` (modo **offline / read-only**; sin modificar `xrp-trading-bot` ni `task-3754`)  
**Cobertura:** `6` mercados (`USTECm`, `US30m`, `US500m`, `XAUUSDm`, `EURUSDm`, `EURJPYm`), `99,999` velas M1/símbolo, simulación M1 barra a barra con spread real y desempate conservador SL-primero (**sin sesgo de supervivencia**: incluye el 100% de cierres, SL, TP, trailing y time-stops).

---

## 1. Rendimiento de Motores Core V2 (`C1_ZBR_Optimized + TrendFollowing`) — OOS 40% Final (`n = 1,946`)

**Resumen Global OOS:** `n = 1,946` | `WR = 44.6%` | `PF = 0.83` | `Exp = -0.098R` | `Sum = -190.71R` | `MaxDD = 209.34R`  
*(Muestra completa causal ALL: `n = 4,851` | `WR = 41.3%` | `PF = 0.69` | `Exp = -0.198R` | `Sum = -960.81R` | `MaxDD = 962.08R`)*

### 1.1 Por Mercado (`OOS 40%`)

| Mercado | `n` | WR (%) | PF | Exp (`R`) | Sum (`R`) | MaxDD (`R`) | Hold Prom. (min) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`USTECm`** | 346 | 48.8% | **1.05** | **`+0.028R`** | **`+9.66R`** | `15.13R` | 208.6m |
| **`XAUUSDm`** | 369 | 44.7% | **1.01** | **`+0.008R`** | **`+2.96R`** | `31.65R` | 237.0m |
| `US500m` | 342 | 44.7% | 0.82 | `-0.098R` | `-33.60R` | `38.51R` | 202.7m |
| `US30m` | 353 | 44.2% | 0.79 | `-0.119R` | `-42.10R` | `55.87R` | 211.7m |
| `EURUSDm` | 259 | 42.5% | 0.63 | `-0.239R` | `-61.82R` | `64.21R` | 197.8m |
| `EURJPYm` | 277 | 41.5% | 0.65 | `-0.238R` | `-65.82R` | `68.18R` | 230.8m |

### 1.2 Por Dirección (`OOS 40%`)

| Dirección | `n` | WR (%) | PF | Exp (`R`) | Sum (`R`) | MaxDD (`R`) | Hold Prom. (min) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `LONG` | 557 | 44.2% | 0.67 | `-0.199R` | `-110.84R` | `111.32R` | 199.0m |
| `SHORT` | 1,389 | 44.8% | 0.90 | `-0.058R` | `-79.87R` | `104.38R` | 221.7m |

### 1.3 Por Sesión Lima (`UTC-5`, `OOS 40%`)

| Sesión Lima | `n` | WR (%) | PF | Exp (`R`) | Sum (`R`) | MaxDD (`R`) | Hold Prom. (min) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `01_Asia_Madrugada (00–01)` | 207 | 42.5% | 0.60 | `-0.252R` | `-52.14R` | `52.98R` | 94.1m |
| **`02_Londres (02–06)`** | 465 | 49.0% | **1.03** | **`+0.016R`** | **`+7.54R`** | `23.00R` | 108.2m |
| `03_NY_Mañana (07–11)` | 481 | 48.0% | 1.00 | `-0.001R` | `-0.63R` | `44.36R` | 299.6m |
| `04_NY_Tarde (12–17)` | 263 | 38.4% | 0.68 | `-0.196R` | `-51.53R` | `57.72R` | 492.0m |
| `05_Noche_PostNY (18–23)` | 530 | 41.5% | 0.72 | `-0.177R` | `-93.96R` | `108.24R` | 142.5m |

### 1.4 Por Duración — Sin Sesgo de Supervivencia (`OOS 40%` y `ALL`)

Todos los trades cerrados o expirados por límite de barras están contabilizados (`<5m` incluido para sumar el 100%):

| Duración | OOS `n` | OOS WR | OOS PF | OOS Exp (`R`) | OOS Sum (`R`) | ALL `n` (`4,851`) | ALL WR | ALL PF | ALL Exp (`R`) | ALL Sum (`R`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `<5m` | 37 | 2.7% | 0.04 | `-1.142R` | `-42.27R` | 91 | 2.2% | 0.04 | `-1.140R` | `-103.76R` |
| `5m–15m` | 158 | 10.8% | 0.08 | `-0.931R` | `-147.15R` | 441 | 9.5% | 0.06 | `-0.992R` | `-437.37R` |
| `15m–30m` | 255 | 14.5% | 0.13 | `-0.815R` | `-207.89R` | 637 | 14.1% | 0.12 | `-0.864R` | `-550.17R` |
| `30m–60m` | 358 | 30.4% | 0.39 | `-0.452R` | `-161.97R` | 902 | 31.0% | 0.36 | `-0.485R` | `-437.35R` |
| `1–2h` | 428 | 50.0% | 0.89 | `-0.056R` | `-23.98R` | 1,130 | 46.2% | 0.74 | `-0.149R` | `-167.82R` |
| **`2–4h`** | 337 | 65.6% | **2.09** | **`+0.373R`** | **`+125.54R`** | 807 | 62.2% | **1.80** | **`+0.304R`** | **`+244.95R`** |
| **`4–6h`** | 153 | 75.8% | **4.20** | **`+0.797R`** | **`+121.87R`** | 337 | 70.6% | **2.91** | **`+0.580R`** | **`+195.43R`** |
| **`6h+`** | 220 | 69.5% | **4.28** | **`+0.660R`** | **`+145.13R`** | 506 | 65.0% | **3.12** | **`+0.584R`** | **`+295.28R`** |

> **Hallazgo clave:** La rentabilidad positiva nace estrictamente a partir de **`2h+`** (`2–4h`, `4–6h`, `6h+`), mientras que el tramo `<60m` concentra las pérdidas por barridos tempranos de SL.

### 1.5 Por Régimen de Mercado (`AdaptiveStrategyRouter.classify_regime`, `OOS 40%` y `ALL`)

| Régimen | OOS `n` | OOS WR | OOS PF | OOS Exp (`R`) | OOS Sum (`R`) | ALL `n` (`4,851`) | ALL PF | ALL Exp (`R`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `COMPRESSION_SQUEEZE` | 360 | 48.1% | 0.93 | `-0.037R` | `-13.24R` | 886 | 0.67 | `-0.216R` |
| `RANGE_MEAN_REVERT` | 475 | 46.5% | 0.92 | `-0.042R` | `-20.09R` | 1,390 | 0.70 | `-0.186R` |
| `EXHAUSTION_EXTREME` | 271 | 43.5% | 0.81 | `-0.107R` | `-29.02R` | 607 | 0.72 | `-0.165R` |
| `TREND_MODERATE` | 169 | 43.8% | 0.78 | `-0.135R` | `-22.80R` | 382 | 0.67 | `-0.210R` |
| `TREND_STRONG` | 660 | 42.4% | 0.75 | `-0.150R` | `-98.70R` | 1,563 | 0.68 | `-0.205R` |
| `NO_TRADE_TOXIC` | 11 | 18.2% | 0.26 | `-0.622R` | `-6.85R` | 23 | 0.40 | `-0.467R` |

---

## 2. Evaluación `SMC/ICT` como Candidato Shadow (`OOS 40% Final`, `n = 1,213`)

Estrategias evaluadas estrictamente en **modo Shadow** (`smc_ict_v4_backtest.py` sin activación automática): `Liquidity Sweep + CHoCH` (`n=727`), `PDH/PDL Breakout-Retest` (`n=393`) y `OrderBlock + FVG` (`n=93`).

### 2.1 Resumen Global por Estrategia `SMC/ICT` (`OOS 40%`)

| Estrategia Shadow | `n` | WR (%) | PF | Exp (`R`) | Sum (`R`) | MaxDD (`R`) | Hold Prom. |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `SMC_PDH_PDL_BreakoutRetest` | 393 | 22.1% | 0.77 | `-0.145R` | `-56.89R` | `63.67R` | 97.6m |
| `SMC_Sweep_CHoCH` | 727 | 23.0% | 0.70 | `-0.191R` | `-139.21R` | `149.51R` | 117.8m |
| `SMC_OrderBlock_FVG` | 93 | 30.1% | 0.69 | `-0.205R` | `-19.11R` | `25.39R` | 273.8m |

### 2.2 `SMC/ICT` por Mercado (`OOS 40%`) y Detalle por Estrategia

| Mercado | Total `SMC` `n` | Total WR | Total PF | Total Exp (`R`) | Total Sum (`R`) | `Sweep_CHoCH` Sum (`n`) | `PDH_PDL` Sum (`n`) | `OB_FVG` Sum (`n`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`XAUUSDm`** | 225 | 28.4% | **1.26** | **`+0.136R`** | **`+30.68R`** | `+14.49R` (`139`, PF `1.20`) | `+20.30R` (`72`, PF `1.54`) | `-4.10R` (`14`, PF `0.53`) |
| `US30m` | 229 | 23.6% | 0.79 | `-0.127R` | `-29.16R` | `-16.72R` (`135`, PF `0.81`) | `-15.32R` (`81`, PF `0.68`) | `+2.87R` (`13`, PF `1.43`) |
| `USTECm` | 235 | 21.7% | 0.70 | `-0.179R` | `-42.01R` | `-30.06R` (`147`, PF `0.65`) | `-8.30R` (`72`, PF `0.81`) | `-3.65R` (`16`, PF `0.66`) |
| `EURJPYm` | 156 | 23.1% | 0.65 | `-0.256R` | `-39.96R` | `-20.29R` (`97`, PF `0.70`) | `-23.17R` (`42`, PF `0.37`) | `+3.51R` (`17`, PF `1.38`) |
| `US500m` | 243 | 22.6% | 0.57 | `-0.277R` | `-67.21R` | `-44.12R` (`130`, PF `0.49`) | `-11.10R` (`94`, PF `0.80`) | `-11.99R` (`19`, PF `0.23`) |
| `EURUSDm` | 125 | 17.6% | 0.36 | `-0.540R` | `-67.54R` | `-42.50R` (`79`, PF `0.36`) | `-19.29R` (`32`, PF `0.33`) | `-5.75R` (`14`, PF `0.48`) |

### 2.3 `SMC/ICT` por Dirección, Sesión Lima, Duración y Régimen (`OOS 40%`, `n = 1,213`)

- **Dirección:**
  - `LONG`: `n = 574` | `WR = 19.9%` | `PF = 0.52` | `Exp = -0.330R` | `Sum = -189.14R` | `MaxDD = 196.03R`
  - `SHORT`: `n = 639` | `WR = 26.3%` | `PF = 0.93` | `Exp = -0.041R` | `Sum = -26.06R` | `MaxDD = 45.27R`
- **Sesión Lima (`UTC-5`):**
  - `01_Asia_Madrugada (00–01)`: `n = 103` | `WR = 23.3%` | `PF = 0.66` | `Exp = -0.241R` | `Sum = -24.79R`
  - `02_Londres (02–06)`: `n = 292` | `WR = 23.3%` | `PF = 0.66` | `Exp = -0.227R` | `Sum = -66.24R`
  - `03_NY_Mañana (07–11)`: `n = 303` | `WR = 25.7%` | `PF = 0.80` | `Exp = -0.112R` | `Sum = -34.07R`
  - `04_NY_Tarde (12–17)`: `n = 203` | `WR = 19.7%` | `PF = 0.55` | `Exp = -0.286R` | `Sum = -58.16R`
  - `05_Noche_PostNY (18–23)`: `n = 312` | `WR = 23.1%` | `PF = 0.85` | `Exp = -0.102R` | `Sum = -31.93R`
- **Duración (sin sesgo de supervivencia):**
  - `<5m`: `n=48, WR=2.1%, PF=0.02, Exp=-1.134R, Sum=-54.41R`
  - `5m–15m`: `n=192, WR=3.1%, PF=0.03, Exp=-1.033R, Sum=-198.29R`
  - `15m–30m`: `n=193, WR=6.7%, PF=0.21, Exp=-0.719R, Sum=-138.75R`
  - `30m–60m`: `n=250, WR=18.4%, PF=0.54, Exp=-0.288R, Sum=-72.02R`
  - **`1–2h`**: `n=267, WR=31.8%, PF=1.39, Exp=+0.173R, Sum=+46.32R`
  - **`2–4h`**: `n=148, WR=45.3%, PF=3.53, Exp=+0.752R, Sum=+111.36R`
  - **`4–6h`**: `n=58, WR=55.2%, PF=5.34, Exp=+0.844R, Sum=+48.93R`
  - **`6h+`**: `n=57, WR=56.1%, PF=4.54, Exp=+0.731R, Sum=+41.67R`
- **Régimen (`AdaptiveStrategyRouter`):**
  - `NO_TRADE_TOXIC`: `n=8, WR=50.0%, PF=1.47, Exp=+0.214R, Sum=+1.71R` *(muestra mínima)*
  - `TREND_STRONG`: `n=360, WR=25.6%, PF=0.82, Exp=-0.108R, Sum=-39.06R`
  - `TREND_MODERATE`: `n=163, WR=23.9%, PF=0.73, Exp=-0.176R, Sum=-28.72R`
  - `EXHAUSTION_EXTREME`: `n=133, WR=21.1%, PF=0.75, Exp=-0.165R, Sum=-21.89R`
  - `COMPRESSION_SQUEEZE`: `n=178, WR=16.3%, PF=0.66, Exp=-0.231R, Sum=-41.16R`
  - `RANGE_MEAN_REVERT`: `n=371, WR=24.3%, PF=0.65, Exp=-0.232R, Sum=-86.08R`

---

## 3. Veredicto Shadow para `SMC/ICT`

1. **Mantener `SMC/ICT` estrictamente en Shadow (NO activar automáticamente):** En el agregado de los 6 mercados OOS (`n=1,213`), las 3 estrategias presentan PF `< 0.80` y expectancia negativa (`-0.145R` a `-0.205R`).
2. **Único nicho positivo observado:** `XAUUSDm` con `PDH_PDL_BreakoutRetest` (`n=72, PF=1.54, Exp=+0.282R, Sum=+20.30R`) y `Sweep_CHoCH` (`n=139, PF=1.20, Exp=+0.104R, Sum=+14.49R`). `OB+FVG` en `US30m` (`n=13, PF=1.43`) y `EURJPYm` (`n=17, PF=1.38`) tienen muestra insuficiente (`n < 30`).
3. **Criterio de promoción futuro:** Solo considerar Shadow-to-Demo para `XAUUSDm` (`PDH_PDL` / `Sweep_CHoCH`) tras acumular `n >= 150` trades OOS adicionales con `PF >= 1.25` y filtrado de duración/SL temprano (`<60m`).
