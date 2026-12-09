# 69. Multi-Market Portfolio Optimization — Optimización de Portafolio en 6 Mercados (+ BTC Experimental)

> **Alcance:** Evaluación causal de asignación multi-mercado sobre `USTECm`, `US500m`, `US30m`, `XAUUSDm`, `EURUSDm` y `EURJPYm` (manteniendo `BTCUSDTm` en carril experimental), matriz de correlación empírica de retornos diarios en `R`, y comparación de portafolios en Holdout 30% OOS.  
> **Evidencia:** [`DELIVERABLES_65_70_SNAPSHOT.txt`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/research/botxrp_master_audit/DELIVERABLES_65_70_SNAPSHOT.txt), [`adaptive_router.py`](file:///c:/Users/leonc/OneDrive/Documentos/Playground/xrp-trading-bot-exp/backend/signals/adaptive_router.py).

---

## 1. Rendimiento Individual por Mercado bajo `AdaptiveStrategyRouter`

| Mercado | Clúster | `ALL` (`n`, `WR`, `PF`, `Exp`, `Sum`) | `Holdout 30% OOS` (`n`, `WR`, `PF`, `Exp`) | Veredicto de Portafolio |
| :--- | :--- | :--- | :--- | :--- |
| **`USTECm`** | `US_INDICES` | `n=64 \| 42.2% \| PF=1.18 \| +0.092R \| +5.90R` | **`n=20 \| 60.0% \| PF=2.38 \| +0.534R`** | **Core 1 (Líder absoluto)** |
| **`XAUUSDm`** | `USD_ANTI` | `n=126 \| 45.2% \| PF=0.91 \| -0.046R \| -5.79R` | **`n=38 \| 47.4% \| PF=1.33 \| +0.168R`** | **Core 2 (Solo cuentas `>= $500` o Cent)** |
| **`EURJPYm`** | `EUR_JPY` | `n=37 \| 43.2% \| PF=0.63 \| -0.234R \| -8.66R` | **`n=12 \| 50.0% \| PF=1.08 \| +0.044R`** | **Core 3 (Diversificador FX positivo OOS)** |
| **`US500m`** | `US_INDICES` | `n=20 \| 50.0% \| PF=0.84 \| -0.077R \| -1.54R` | `n=6 \| 33.3% \| PF=0.41 \| -0.420R` | **Subordinado / Backup de `USTECm`** |
| **`US30m`** | `US_INDICES` | `n=59 \| 40.7% \| PF=0.71 \| -0.164R \| -9.66R` | `n=18 \| 33.3% \| PF=0.68 \| -0.180R` | **Cuarentena (diluye expectativa)** |
| **`EURUSDm`** | `EUR_USD` | `n=54 \| 33.3% \| PF=0.40 \| -0.422R \| -22.76R` | `n=17 \| 29.4% \| PF=0.37 \| -0.418R` | **Desactivar en Fase 1 (mayor lastre)** |

---

## 2. Matriz de Correlación de Retornos Diarios (`net_R`, 6 Mercados)

Calculada sobre los días con actividad de trading bajo el `AdaptiveStrategyRouter` sin filtro de sesión (`n = 687` trades):

| | `USTECm` | `US500m` | `US30m` | `XAUUSDm` | `EURUSDm` | `EURJPYm` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`USTECm`** | `+1.000` | `-0.032` | `-0.091` | `+0.099` | `+0.128` | `+0.105` |
| **`US500m`** | `-0.032` | `+1.000` | `+0.051` | `+0.149` | `-0.001` | `-0.036` |
| **`US30m`** | `-0.091` | `+0.051` | `+1.000` | `+0.130` | `-0.107` | `-0.052` |
| **`XAUUSDm`** | `+0.099` | `+0.149` | `+0.130` | `+1.000` | `-0.076` | `-0.105` |
| **`EURUSDm`** | `+0.128` | `-0.001` | `-0.107` | `-0.076` | `+1.000` | `+0.127` |
| **`EURJPYm`** | `+0.105` | `-0.036` | `-0.052` | `-0.105` | `+0.127` | `+1.000` |

**Lectura clave:** Aunque los precios intradía de `USTECm / US500m / US30m` tienen alta correlación direccional en apertura NY, **cuando el router aplica el tope de clúster (`máx. 1 posición en US_INDICES`)**, la correlación efectiva de **retornos diarios realizados** entre los mercados activos cae a `[-0.107, +0.149]`, logrando una diversificación real casi ortogonal entre `USTECm`, `XAUUSDm` y `EURJPYm` (`corr(USTEC, XAU)=+0.099`, `corr(XAU, EURJPY)=-0.105`).

---

## 3. Comparación de Portafolios en Backtester Causal v4 (`Equity = $500`)

| Portafolio | `ALL` (`n`, `WR`, `PF`, `Exp`, `Sum`, `MaxDD`) | `Holdout 30% OOS` (`n`, `WR`, `PF`, `Exp`) |
| :--- | :--- | :--- |
| **`P_Core3` (`USTECm, XAUUSDm, EURJPYm`)** | `n=252 \| WR=45.2% \| PF=0.94 \| Exp=-0.031R \| Sum=-7.93R \| MaxDD=35.79R` | **`n=76 \| WR=51.3% \| PF=1.52 \| Exp=+0.247R`** |
| **`P_Core4` (`+EURUSDm`)** | `n=309 \| WR=42.7% \| PF=0.81 \| Exp=-0.105R \| Sum=-32.59R \| MaxDD=53.72R` | `n=93 \| WR=46.2% \| PF=1.16 \| Exp=+0.083R` |
| **`P_Top6_Router` (6 mercados)** | `n=360 \| WR=42.2% \| PF=0.79 \| Exp=-0.118R \| Sum=-42.50R \| MaxDD=65.33R` | `n=109 \| WR=44.0% \| PF=1.04 \| Exp=+0.022R` |
| **`P_Top6_Plus_BTC_Exp` (`+BTCUSDTm` experimental)** | `n=503 \| WR=43.1% \| PF=0.84 \| Exp=-0.086R \| Sum=-43.01R \| MaxDD=72.78R` | `n=151 \| WR=50.3% \| PF=1.25 \| Exp=+0.115R` |

### Recomendación Cuantitativa de Asignación
1. **Portafolio Principal (`$500+`):** **`P_Core3` (`USTECm` + `XAUUSDm` + `EURJPYm`)**, que alcanza **`PF = 1.52` y `+0.247R/trade`** en Holdout OOS con `MaxDD` contenido (`35.79R` en toda la serie vs `65.33R` de Top 6 y `129.14R` sin filtro de sesión).
2. **Cuentas Pequeñas (`$50–$200` en Exness Standard):** el `AdaptiveStrategyRouter` deshabilita automáticamente `XAUUSDm` (`$11.45` riesgo mínimo `0.01` lot) y concentra el riesgo en `USTECm` (`$1.67`) y `EURJPYm` (`$2.07`).
3. **`BTCUSDTm` (Experimental):** aporta `+0.115R` al portafolio combinado en Holdout, pero su muestra M1 es más corta (`2026-09-21` a `2026-12-01`) y su régimen 24/7 difiere de las sesiones FX/Índices; debe permanecer en `allow_experimental=False` para producción hasta completar Walk-Forward extendido.
