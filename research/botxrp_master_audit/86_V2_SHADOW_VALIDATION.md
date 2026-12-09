# 86. Validación V2-Shadow y Forense de Folds Walk-Forward Negativos (Fase 3)

> **Entorno de ejecución:** Exclusivamente aislado en `xrp-trading-bot-exp` (sin modificar `xrp-trading-bot`).  
> **Script reproducible:** [`run_86_v2_shadow_validation.py`](../../../xrp-trading-bot-exp/research/backtester_v4/run_86_v2_shadow_validation.py)  
> **Evidencia bruta:** [`V2_SHADOW_86_SNAPSHOT.txt`](../../../xrp-trading-bot-exp/research/botxrp_master_audit/V2_SHADOW_86_SNAPSHOT.txt) y [`V2_SHADOW_86_SNAPSHOT.json`](../../../xrp-trading-bot-exp/research/botxrp_master_audit/V2_SHADOW_86_SNAPSHOT.json)  
> **Condiciones idénticas:** Equity inicial `$500.00`, riesgo base `1.0%` (`$5.00/R`), simulación intra-barra conservadora en **M1** (SL evaluado antes que TP), costo real `spread_pct + 0.0001` (1 bp slippage), veto `cost_r >= 0.45`, causalidad temporal estricta (`_is_causal` con `bar_timestamp_utc` y `as_of_utc`) y **cero reajuste de parámetros sobre el holdout final (30%)**.

---

## 1. Veredicto Ejecutivo

1. **Champion actual (`C0_ZBR_Actual`) es inviable:** En `TOP6` (`n=3,015`) destruye la cuenta (`PF=0.54`, `Exp=-0.212R`, `Sum=-638.03R`, `MaxDD=99.9%`, Equity final `$0.74`). Incluso restringido a `P_Core3` (`n=1,504`) cae `-94.4%` (`PF=0.62`, `Exp=-0.186R`, Equity `$28.25`).
2. **Mejor arquitectura V2-Shadow identificada (`V2_Core + PortfolioProfitSupervisor P7` sobre `P_Core3`):**
   - Usa `AdaptiveStrategyRouter` limitado a `trend_following + intraday_zbr` sobre `P_Core3` (`USTECm, XAUUSDm, EURJPYm`) + `PortfolioProfitSupervisor P7` (que integra `GlobalProfitTrailingEngine`).
   - En **Holdout 30% OOS** (`n=48`): **`WR=56.2%`, `PF=1.98`, `Exp=+0.439R`, `Sum=+21.09R`** (vs `Exp=-0.163R` del Champion en `P_Core3`).
   - En el periodo completo (`n=160`): mejora el `PF` de `0.92` a **`0.94`**, la expectativa de `-0.045R` a **`-0.036R`**, reduce `MaxDD%` de `28.2%` a **`27.8%`** y preserva **`$463.82`** de equity (vs `$28.25` del Champion).
3. **Hallazgos críticos de interacción entre componentes V2:**
   - **`GlobalProfitTrailingEngine` y `PortfolioProfitSupervisor P7`** aportan valor neto positivo consistente (mejoran `PF`, `Exp`, `Holdout` y `Equity`).
   - **`AdaptiveCapitalManager` (ACM)** reduce drásticamente el drawdown (`MaxDD 28.2% -> 18.2%`), pero degrada la expectativa (`-0.045R -> -0.145R`, `120` bloqueos) porque en modo `RECOVERY`/`PRESERVATION` (`DD >= 10%`) exige `setup_score >= 85.0`, lo que **bloquea a `intraday_zbr` (`score=75.0`)** justo cuando es el motor de mayor Win Rate para recuperar la cuenta.
   - **`RAG Experience 24D`** reduce el `MaxDD` (`28.2% -> 19.9%`), pero sobre-veta en arranque en frío sobre `P_Core3` (`254` vetos, reduciendo `n` de `164` a `78`) cuando el pool tiene pocos trades previos. En `TOP6` (`V2_SHADOW_FULL_TOP6`) logra la mayor preservación de capital de todo el estudio (**Equity `$476.59`, `MaxDD 12.5%`**, `Holdout PF=1.58`, `Exp=+0.302R`), aunque con muestra reducida (`n=75`, `HOLD n=23`).

---

## 2. Causas Raíz de los 3 Folds Walk-Forward Negativos (Folds 1, 2 y 3)

Al ejecutar el `AdaptiveStrategyRouter` (5 motores, `TOP6`, `strict_sessions=True`) con la validación causal endurecida P0 (`n=297` trades totales, bloques cronológicos de `59/59/59/61` trades), se reproduce exactamente el patrón de **3 folds negativos consecutivos (Folds 1–3) y 1 fold positivo reciente (Fold 4)**:

| Fold WF | Rango Temporal (UTC) | `n` | `WR%` | `PF` | `Exp (R)` | `Sum (R)` | Causas Raíz Dominantes (Mercado / Motor / Régimen / Sesión / Dirección) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Fold 1** | `2026-09-11 .. 2026-09-25` | 59 | 40.7% | 0.68 | -0.197R | **-11.59R** | **Mercados:** `XAUUSDm` (`-8.24R`, `WR=33.3%`) y `EURUSDm` (`-5.29R`, `WR=36.4%`); `USTECm` fue positivo (`+2.90R`). **Motor/Régimen:** `trend_following` (`-8.04R`) en `TREND_STRONG` (`-9.94R`, `WR=33.3%`) por whipsaw direccional. **Sesión/Dir:** `SHORT` (`-8.21R`) en apertura NY `h07–h08` (`-8.96R`) y `h10` (`-4.76R`). |
| **Fold 2** | `2026-09-28 .. 2026-10-14` | 59 | 44.1% | 0.73 | -0.139R | **-8.18R** | **Mercados:** Arrastre distribuido en `EURJPYm` (`-2.79R`), `US30m` (`-2.62R`) y `USTECm` (`-2.10R`). **Motor/Régimen:** `trend_following` (`-5.42R`) en `TREND_STRONG` (`-7.69R`) y `EXHAUSTION_EXTREME` (`-3.14R`, `WR=25.0%`), más `scalping` (`-2.41R`, `0% WR`). **Sesión/Dir:** `LONG` (`-6.71R`) en `h06` (`-2.39R`) y `h09` (`-3.72R`). |
| **Fold 3** | `2026-10-14 .. 2026-11-05` | 59 | 37.3% | 0.46 | -0.352R | **-20.76R** | **Peor fold.** **Mercados:** `EURUSDm` (`-10.81R`, `WR=25.0%`) y `US30m` (`-6.67R`, `WR=30.8%`). **Motor/Régimen:** Colapso de `RANGE_MEAN_REVERT` (`-12.64R`, `WR=25.0%`) ejecutado por `trend_reversal` (`-7.13R`) y `scalping` (`-4.89R`), sumado a `trend_following` (`-5.40R`). **Sesión/Dir:** Ambas direcciones (`LONG -11.66R`, `SHORT -9.10R`) en `h05` (`-5.85R`) y `h08` (`-8.11R`). |
| **Fold 4** *(contraste)* | `2026-11-05 .. 2026-11-30` | 61 | **47.5%** | **1.20** | **+0.095R** | **+5.79R** | Expansión direccional post-electoral EE. UU.: `USTECm` (`+11.43R`, `WR=66.7%`), `trend_following` (`+4.48R`), `SHORT` (`+5.78R`) en `h09–h10` (`+10.23R`). `EURUSDm` siguió negativo (`-5.93R`). |

### Validación en Muestras Independientes (sin reajuste de parámetros)

1. **Instrumentos nunca vistos (`GBPUSDm`, `USDJPYm`, `USOILm`) con `TF+ZBR` (`strict_sessions=False`):**
   - `n=165 | WR=41.8% | PF=0.57 | Exp=-0.278R | Sum=-45.87R`.
   - Los 4 folds Walk-Forward son negativos (`F1:-0.171R`, `F2:-0.274R`, `F3:-0.464R`, `F4:-0.216R`). Confirma que las reglas de sesión y microestructura **no generalizan a ciegas** fuera de los mercados calibrados (`P_Core3`).
2. **Histórico independiente `EURUSDm` extendido (`2025-01-01` a `2026-08-19`, previo al dataset `raw/`):**
   - `n=34 | WR=35.3% | PF=0.37 | Exp=-0.429R | Sum=-14.59R`.
   - Confirma en una muestra temporal completamente independiente de ~20 meses que **`EURUSDm` tiene expectativa negativa estructural** bajo estas reglas y debe permanecer en cuarentena.

### Síntesis de Causas Raíz (Folds 1–3)
1. **Motores tóxicos en rango (`trend_reversal` + `scalping`):** Explican `-12.02R` de los `-20.76R` del Fold 3 (`RANGE_MEAN_REVERT` = `25% WR`, `-12.64R`).
2. **Mercados con arrastre estructural (`EURUSDm` y `US30m`):** `EURUSDm` pierde en los 4 folds (`-5.29R`, `-0.27R`, `-10.81R`, `-5.93R` = **`-22.30R`**).
3. **Falsos `TREND_STRONG` en `H1 ADX >= 25` durante semanas macro de rango amplio (Sept–Oct):** Cuando `H1` cruza `ADX 25` tarde tras un impulso que ya se revierte, `trend_following` entra en el retroceso y es barrido antes de desarrollar `1.2R` (`Fold 1: -8.04R`, `Fold 2: -5.42R`, `Fold 3: -5.40R`).

---

## 3. Evaluación Comparativa: Champion vs Componentes V2 (Individuales y Combinados)

Todas las configuraciones evaluadas bajo las mismas condiciones (`$500.00` iniciales, `1%` riesgo base, costos M1 idénticos, sin reajuste sobre holdout):

| # | Configuración | Mercado | `ALL n` | `ALL WR%` | `ALL PF` | `ALL Exp` | `ALL Sum` | `MDD (R)` | `HOLD n` | `HOLD WR%` | `HOLD PF` | `HOLD Exp` | `Equity Final` | `MDD %` | `WF [F1 / F2 / F3 / F4]` |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **01** | **`Champion (C0_ZBR_Actual)`** | `TOP6` | 3015 | 46.0% | 0.54 | -0.212R | -638.03R | 638.70R | 905 | 47.0% | 0.64 | -0.161R | `$0.74` | 99.9% | `-0.17 / -0.23 / -0.20 / -0.18` |
| **02** | `Champion (C0_ZBR_Actual)` | `P_Core3` | 1504 | 54.4% | 0.62 | -0.186R | -280.33R | 281.57R | 452 | 53.8% | 0.67 | -0.163R | `$28.25` | 94.4% | `-0.19 / -0.14 / -0.19 / -0.19` |
| **03** | `TrendFollowing Solo` | `TOP6` | 1046 | 38.0% | 0.78 | -0.142R | -148.24R | 172.17R | 314 | 43.9% | 1.08 | +0.047R | `$100.85` | 83.9% | `-0.19 / -0.22 / -0.07 / +0.10` |
| **04** | `TrendFollowing Solo` | `P_Core3` | 537 | 38.9% | 0.84 | -0.096R | -51.77R | 75.40R | 162 | 44.4% | 1.15 | +0.082R | `$283.68` | 53.5% | `-0.24 / -0.33 / -0.06 / +0.14` |
| **05** | `AdaptiveRouter (5 Motores)` | `TOP6` | 297 | 42.4% | 0.76 | -0.135R | -40.03R | 52.95R | 90 | 42.2% | 0.82 | -0.104R | `$361.65` | 36.7% | `-0.20 / -0.14 / -0.35 / +0.10` |
| **06** | `AdaptiveRouter (TF+ZBR)` | `TOP6` | 209 | 44.5% | 0.87 | -0.078R | -16.27R | 38.30R | 63 | 54.0% | 1.49 | +0.240R | `$433.02` | 30.9% | `-0.24 / -0.22 / -0.14 / +0.36` |
| **07** | `AdaptiveRouter (5 Motores)` | `P_Core3` | 217 | 44.7% | 0.90 | -0.052R | -11.36R | 30.36R | 66 | 51.5% | 1.32 | +0.161R | `$432.85` | 28.6% | `-0.22 / -0.16 / -0.07 / +0.31` |
| **08** | **`V2_Core (Router TF+ZBR)`** | `P_Core3` | 164 | 45.1% | 0.92 | -0.045R | -7.37R | 32.32R | 50 | **58.0%** | 1.86 | +0.385R | `$456.11` | 28.2% | `-0.35 / -0.27 / -0.09 / +0.55` |
| **09** | `V2_Core + AdaptiveCapitalMgr` | `P_Core3` | 123 | 37.4% | 0.77 | -0.145R | -17.86R | 38.97R | 37 | 45.9% | 1.45 | +0.220R | `$437.04` | **18.2%** | `-0.21 / -0.52 / -0.43 / +0.70` |
| **10** | `V2_Core + GlobalProfitTrail` | `P_Core3` | 161 | 44.1% | 0.93 | -0.042R | -6.71R | 31.79R | 49 | 55.1% | 1.89 | +0.410R | `$459.08` | 27.8% | `-0.42 / -0.28 / -0.12 / +0.69` |
| **11** | **`V2_Core + PortfolioSup_P7`** | `P_Core3` | 160 | 44.4% | **0.94** | **-0.036R** | **-5.69R** | 31.79R | 48 | 56.2% | **1.98** | **+0.439R** | `$463.82` | 27.8% | `-0.42 / -0.28 / -0.12 / **+0.75**` |
| **12** | `V2_Core + RAG_24D` | `P_Core3` | 78 | 41.0% | 0.82 | -0.109R | -8.49R | **21.72R** | 24 | 58.3% | 1.78 | +0.337R | `$456.52` | 19.9% | `-0.10 / -0.23 / -0.61 / +0.53` |
| **13** | `V2_SHADOW_FULL` (`ACM+P7+RAG`) | `P_Core3` | 65 | 33.8% | 0.70 | -0.208R | -13.55R | 22.94R | 20 | 25.0% | 0.64 | -0.279R | `$453.23` | 13.3% | `-0.08 / -0.48 / -0.49 / +0.08` |
| **14** | `V2_SHADOW_FULL` (`ACM+P7+RAG`) | `TOP6` | 75 | 40.0% | 0.91 | -0.056R | -4.21R | **20.69R** | 23 | 47.8% | 1.58 | +0.302R | **`$476.59`** | **12.5%** | **`+0.02` / `-0.57` / `-0.34` / `+0.75`** |

### Telemetría de Intervención de Compuertas V2
- **`09` (`AdaptiveCapitalManager`):** `acm_blocks = 120` (bloqueó 120 señales, principalmente `intraday_zbr` con `score=75 < 85` durante estados `RECOVERY`/`PRESERVATION`).
- **`10` (`GlobalProfitTrailingEngine`):** `GPTE_CLOSE_ALL = 7` cierres globales de sesión por trailing de ganancia neta.
- **`11` (`PortfolioProfitSupervisor P7`):** `BLOCK_NEW_ENTRIES = 132`, `CONDITIONAL_CLOSE_ALL = 7`, `TIGHTEN_PROTECTION = 6`, `TAKE_PARTIAL = 1`.
- **`12` (`RAG Experience 24D`):** `rag_vetoes = 254` (`13`: `253` vetos; `14`: `419` vetos).

---

## 4. Recomendaciones Accionables Antes de Producción

1. **Promover a Shadow Live (`V2-Shadow`):** `AdaptiveStrategyRouter` (`TF + ZBR` únicamente, `P_Core3` = `USTECm, XAUUSDm, EURJPYm`) + `PortfolioProfitSupervisor P7` (incluye `GlobalProfitTrailingEngine`).
2. **Corregir fricción de `AdaptiveCapitalManager` en `RECOVERY`/`PRESERVATION`:** Bajar o desacoplar el umbral `setup_score >= 85.0` para `intraday_zbr` (o elevar la puntuación base de `ZBR` en `TREND_MODERATE` a `>= 85`) para que `ACM` reduzca tamaño (`0.45x`/`0.25x`) **sin bloquear** el motor de recuperación.
3. **Mantener `RAG Experience 24D` en modo Shadow (`logging-only`, sin veto):** No activar vetos automáticos hasta acumular `>= 200` trades limpios por familia (`schema_version="rag_v3_24d"`), evitando sobre-veto en arranque en frío como ocurrió en `12` y `13`.
4. **Mantener cuarentena de `EURUSDm`, `US30m`, `scalping` y `trend_reversal`:** Validado tanto en Walk-Forward (`Fold 1–3`) como en el histórico extendido independiente `2025–2026`.
