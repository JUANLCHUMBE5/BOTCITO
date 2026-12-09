# 67. Win Rate vs Expectancy Analysis — ¿Es Viable 70%–80% WR Fuera de Muestra?

> **Alcance:** Evaluación causal con Backtester Causal v4 (Holdout 30% OOS, Purged 5-Fold CV con Embargo y Walk-Forward 4-Folds) para responder con datos reales si alguna estrategia o filtro alcanza `70%–80%` Win Rate fuera de muestra, y comparar dicho régimen frente a estrategias de menor Win Rate y mayor expectativa neta.  
> **Evidencia:** [`DELIVERABLES_65_70_SNAPSHOT.txt`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/research/botxrp_master_audit/DELIVERABLES_65_70_SNAPSHOT.txt), [`V4_BACKTEST_RESULTS.txt`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/research/botxrp_master_audit/V4_BACKTEST_RESULTS.txt), [`run_65_70_experiments.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/research/backtester_v4/run_65_70_experiments.py).

---

## 1. Respuesta Directa Basada en Evidencia Causal OOS

**No.** Ninguna estrategia ni filtro evaluado en el Backtester Causal v4 alcanza `70%–80%` de Win Rate fuera de muestra con expectativa positiva neta (`Exp > 0`). Al forzar un Win Rate cercano al `70%` mediante un Take Profit corto (`TP = 0.35R`), el Win Rate sube a **`69.3%`**, pero la expectativa neta colapsa a **`-0.149R/trade`** (`PF = 0.53`, `Sum = -127.03R` en Holdout OOS).

---

## 2. Barrido Empírico de `TP_RR` en Holdout 30% OOS (`n = 850` trades, Top 6 Mercados)

Simulación idéntica sobre entradas `C1_ZBR_Optimized` sin BE ni trailing para aislar el efecto puro de la relación Riesgo:Beneficio sobre el Win Rate y la Expectativa Neta (incluyendo spread M1 real + slippage `0.01%`):

| Take Profit (`TP_RR`) | `n` (Holdout OOS) | Win Rate (`WR`) | Profit Factor (`PF`) | Expectativa Neta (`Exp`) | Suma Neta (`Sum`) | `MaxDD` |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`0.35R`** | 850 | **69.3%** | 0.53 | **-0.149R** | -127.03R | 127.98R |
| **`0.50R`** | 850 | **64.1%** | 0.61 | **-0.155R** | -131.60R | 133.11R |
| **`0.75R`** | 850 | 55.2% | 0.71 | -0.144R | -122.68R | 131.60R |
| **`1.00R`** | 850 | 49.9% | 0.80 | -0.112R | -95.14R | 120.57R |
| **`1.50R`** | 850 | 43.1% | 0.91 | -0.054R | -45.60R | 90.21R |
| **`2.00R`** | 850 | 38.6% | 0.98 | -0.013R | -10.75R | 76.41R |
| **`3.00R`** | 850 | **32.7%** | **1.01** | **+0.010R** | **+8.38R** | **47.21R** |

### ¿Por qué falla matemáticamente buscar 70%–80% WR en M1/M5?
1. **Asimetría de pérdida (`1 : 0.35`):** con `TP = 0.35R` y `SL = 1.00R`, el punto de equilibrio teórico **sin costos** exige `WR > 1 / (1 + 0.35) = 74.1%`.
2. **Impuesto del Spread + Slippage (`cost_r`):** cuando el TP es `0.35R`, una fricción típica de `0.06R–0.10R` reduce la ganancia neta por acierto a `~0.26R` y amplía la pérdida neta a `~-1.08R`, elevando el break-even real a **`~80.6% WR`**, inalcanzable de forma estable fuera de muestra.
3. **Curva inversa de MaxDD:** conforme el `TP_RR` sube de `0.35R` a `3.00R`, el `WR` baja de `69.3%` a `32.7%`, pero el `MaxDD` **cae en 63%** (`127.98R -> 47.21R`) y la expectativa pasa de `-0.149R` a `+0.010R`.

---

## 3. Comparación: Estrategias de Alto WR Artificial vs Expectativa Neta Real

Cuando combinamos **selección de régimen y mercado** (`AdaptiveStrategyRouter`) con **salidas asimétricas (`BE >= +1.0R` + `Trailing ATR`)**, la expectativa neta positiva emerge en la zona de **`44%–60% WR`**:

| Estrategia / Filtro (Holdout 30% OOS) | `n` | `WR` | `PF` | `Exp (R)` | Diagnóstico |
| :--- | :---: | :---: | :---: | :---: | :--- |
| `TP = 0.35R` (Alta tasa de acierto) | 850 | **69.3%** | 0.53 | -0.149R | Destrucción de capital por asimetría negativa |
| `Scalping` (Router) | 3 | 0.0% | 0.00 | -0.514R | Fricción M5 mata el edge |
| `Trend Reversal` (Router) | 32 | 31.2% | 0.49 | -0.334R | Contratendencia prematura en Holdout |
| **`Intraday ZBR` (Router)** | 32 | **59.4%** | **1.32** | **+0.146R** | Mejor balance WR / Expectancy |
| **`Trend Following` (Router)** | 39 | **53.8%** | **2.03** | **+0.413R** | Máxima expectativa neta y Profit Factor |
| **`P_Core3` (`USTECm, XAUUSDm, EURJPYm`)** | 76 | **51.3%** | **1.52** | **+0.247R** | Portafolio óptimo verificado en Holdout |
| **`USTECm` aislado (Router Holdout)** | 20 | **60.0%** | **2.38** | **+0.534R** | Mercado líder del sistema |

---

## 4. Validación por Duración Real (Evidencia Causal `V4_BACKTEST_RESULTS.txt`)

El análisis por duración de trade confirma por qué cortar ganancias rápido para inflar el WR destruye el sistema:
- Trades cerrados en `< 15 min`: `WR = 15.0%–20.1%`, `Exp = -0.563R` a `-0.903R`.
- Trades que maduran `2h – 4h`: `WR = 55.9%–68.2%`, `Exp = +0.123R` a `+0.304R`.
- Trades que maduran `4h – 6h`: `WR = 67.4%–75.9%`, **`Exp = +0.375R` a `+0.627R`**.

**Regla de oro:** El único segmento que alcanza `~74%–78% WR` de forma orgánica son los **trades ganadores que sobreviven > 4 horas** gracias a un `BE >= +1.0R` y `Trailing 2.0–2.5 * ATR_M15` — nunca un scalping con TP fijo microscópico.
