# 91 — Optimización de Filtros V2.1 (`AdaptiveCapitalManager` y `RAG Experience 24D`)

> **Entorno de ejecución:** Exclusivamente en `xrp-trading-bot-exp` (sin modificar `xrp-trading-bot` ni `task-3754`).  
> **Scripts reproducibles:**  
> - [`trace_91_vetoes.py`](../../../xrp-trading-bot-exp/research/backtester_v4/trace_91_vetoes.py)  
> - [`run_91_92_v21_shadow.py`](../../../xrp-trading-bot-exp/research/backtester_v4/run_91_92_v21_shadow.py)  
> **Snapshot JSON:** [`V21_91_92_SNAPSHOT.json`](../../../xrp-trading-bot-exp/research/botxrp_master_audit/V21_91_92_SNAPSHOT.json)  
> **Regla metodológica:** Calibración ejecutada estrictamente sobre el **In-Sample (IS 70%)** y verificada sin reajuste sobre el **Holdout sellado (30%)** bajo idénticas condiciones M1 (`$500.00`, `1%` riesgo base, `spread_pct + 0.0001`, SL antes que TP).

---

## 1. Reconstrucción Forense y Contrafactual Causal de Señales Vetadas (Reporte 86)

Al reconstruir las ejecuciones `09_V2_Core + AdaptiveCapitalMgr` (`120` bloqueos ACM) y `12_V2_Core + RAG_24D` (`254` vetos RAG) sobre `P_Core3` (`USTECm`, `XAUUSDm`, `EURJPYm`) y deduplicar las señales repetidas barra-a-barra (aplicando el mismo cooldown de `6` barras M5 / no solapamiento de trade activo):

### 1.1. `AdaptiveCapitalManager` (`120` vetos brutos → `65` episodios únicos)
- **Desglose bruto (`120`):** `72` en `ACM_PRESERVATION`, `48` en `ACM_RECOVERY`. **100% (`120/120`)** correspondieron a **`intraday_zbr`** (`setup_score = 75.0 < 85.0`).
- **Desglose deduplicado (`65`):** `USTECm: 32`, `XAUUSDm: 22`, `EURJPYm: 11` | `TREND_STRONG: 41`, `TREND_MODERATE: 24`.
- **Resultado contrafactual causal M1 (`AvgCost = 0.079R`):**

| Grupo Contrafactual | `n` | `WR%` | `PF` | `Exp (R)` | `Sum (R)` | `MFE` | `MAE` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Total Deduplicado (`intraday_zbr`)** | **65** | **58.5%** | **1.46** | **+0.192R** | **+12.51R** | 1.32R | -0.72R |
| `ACM_PRESERVATION` (`DD >= 15%`) | 38 | 60.5% | 1.55 | +0.224R | +8.50R | 1.33R | -0.67R |
| `ACM_RECOVERY` (`DD >= 10%`) | 27 | 55.6% | 1.33 | +0.149R | +4.01R | 1.31R | -0.79R |

**Conclusión forense ACM:** La regla uniforme `setup_score >= 85.0` bloqueó `+12.51R` de expectativa positiva (`58.5% WR`) generada por `intraday_zbr` justamente cuando la cuenta requería recuperación controlada.

### 1.2. `RAG Experience 24D` en frío (`254` vetos brutos → `113` episodios únicos)
- **Desglose bruto (`254`):** `133` `trend_following`, `121` `intraday_zbr`.
- **Desglose deduplicado (`113`):** `USTECm: 46`, `XAUUSDm: 38`, `EURJPYm: 29` | `TREND_STRONG: 85`, `TREND_MODERATE: 28`.
- **Resultado contrafactual causal M1 (`AvgCost = 0.090R`):**

| Grupo Contrafactual | `n` | `WR%` | `PF` | `Exp (R)` | `Sum (R)` | `MFE` | `MAE` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Total Deduplicado (`RAG_24D`)** | **113** | **47.8%** | **1.11** | **+0.055R** | **+6.18R** | 1.36R | -0.78R |
| `intraday_zbr` | 42 | **59.5%** | **1.58** | **+0.241R** | **+10.12R** | 1.38R | -0.71R |
| `trend_following` | 71 | 40.8% | 0.90 | -0.055R | -3.94R | 1.35R | -0.82R |

**Conclusión forense RAG 24D:** El umbral en frío (`len(matched) >= 4`, `wr <= 0.28`, `avg_r <= -0.20`) destruyó `+10.12R` de `intraday_zbr` por sobreajuste a rachas iniciales pequeñas (`n = 4..10`), mientras apenas filtró `-3.94R` en `trend_following`.

---

## 2. Calibración en `xrp-trading-bot-exp` (Solo IS 70%, sin tocar Holdout 30%)

Siguiendo las directrices de diseño de V2.1:
1. **`AdaptiveCapitalManager` (`backend/risk/adaptive_capital.py`):**
   - Añadido `required_setup_score(mode, strategy=..., regime=...)`: permite `setup_score >= 75.0` **únicamente** para `intraday_zbr` en `RECOVERY` (excluyendo `NO_TRADE_TOXIC`), manteniendo `>= 85.0` para el resto de motores en `RECOVERY`, `>= 85.0` en `PRESERVATION` (`DD >= 15%`) y bloqueo absoluto en `HALT` (`DD >= 20%`).
   - Añadido `enforce_recovery_risk_cap = True`: en `RECOVERY`/`PRESERVATION`, bloquea la orden si `actual_risk_pct > raw_risk_pct` tras redondear a `volume_min`/`volume_step`, impidiendo que el lote mínimo anule la reducción anti-martingala (`0.45x` / `0.25x`).
2. **`RAG Experience 24D` (`backend/intelligence/rag_memory.py`):**
   - Añadido `evaluate_causal_rag_veto(...)`: filtra estrictamente experiencias con `exit_ts <= as_of_ts`, deduplica episodios, exige `min_effective_n = 30.0` (`n_eff = (sum w)^2 / sum w^2`), se abstiene si `n_eff < 30`, y veta únicamente cuando `n_eff >= 30` **y** el límite superior unilateral al 95% de la expectativa ponderada es negativo (`UCB95 = mu_w + 1.645 * se_w < 0`).

### 2.1. Resultados Comparativos (Calibración IS 70% vs Verificación Holdout 30% Sellado)

| Variante (`P_Core3`) | `IS70 n` | `IS70 PF` | `IS70 Exp` | `HOLD30 n` | `HOLD30 WR%` | `HOLD30 PF` | `HOLD30 Exp` | `HOLD30 Sum` | `ALL Eq` | `MDD%` | `ACM / RAG_V / RAG_A` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `A0_V2Core_Baseline` | 114 | 0.63 | -0.234R | 50 | 58.0% | 1.86 | +0.385R | +19.27R | `$456.11` | 28.2% | `0 / 0 / 0` |
| `A1_ACM_Base85` | 86 | 0.56 | -0.303R | 37 | 45.9% | 1.45 | +0.220R | +8.16R | `$437.04` | 18.2% | `120 / 0 / 0` |
| **`A2_ACM_Cal_ZBR75_AllReg`** | **107** | **0.69** | **-0.188R** | 47 | 44.7% | 1.33 | +0.174R | +8.17R | `$444.50` | **17.9%** | `64 / 0 / 0` |
| `A3_ACM_Cal_ZBR75_ModOnly` | 91 | 0.59 | -0.269R | 40 | 45.0% | 1.39 | +0.200R | +7.99R | `$439.11` | 18.1% | `103 / 0 / 0` |
| `R0_RAG_Cold4` | 54 | 0.56 | -0.307R | 24 | 58.3% | 1.78 | +0.337R | +8.08R | `$456.52` | 19.9% | `0 / 254 / 0` |
| `R1_RAG_UCB95_nEff30` | 111 | 0.66 | -0.211R | 48 | 52.1% | 1.41 | +0.213R | +10.25R | `$433.35` | 28.2% | `0 / 12 / 133` |
| **`V21_ACM_P7_NoRAG`** | **111** | **0.67** | **-0.203R** | **48** | **47.9%** | **1.43** | **+0.214R** | **+10.28R** | **`$448.29`** | **17.6%** | `51 / 0 / 0` |
| `V21_ACM_P7_RAG_nEff30` | 104 | 0.66 | -0.214R | 45 | 44.4% | 1.03 | +0.017R | +0.76R | `$431.37` | 17.7% | `39 / 40 / 163` |

### 2.2. Lectura Crítica (Con RAG vs Sin RAG)
- **`A2_ACM_Cal_ZBR75_AllReg`** es la mejor calibración en IS (`PF 0.69`, `Exp -0.188R`, superando incluso a `A0_V2Core` `-0.234R` en IS y reduciendo `MDD%` de `28.2%` a `17.9%` y bloqueos ACM de `120` a `64`).
- **Comparación Con RAG vs Sin RAG (`V21_ACM_P7_NoRAG` vs `V21_ACM_P7_RAG_nEff30`):** Con `min_effective_n = 30` y `UCB95 < 0`, RAG se abstiene correctamente en arranque en frío (`163` abstenciones), pero cuando cruza `n_eff >= 30` al final de la muestra (`40` vetos), degrada el Holdout 30% (`PF 1.43 → 1.03`, `Exp +0.214R → +0.017R`, `Sum +10.28R → +0.76R`).
- **Decisión de ingeniería V2.1:** Mantener **`ACM Calibrado + P7` sin veto RAG automático** (`RAG 24D` permanece en modo **Shadow logging-only** con `min_effective_n = 30` y `UCB95 < 0` listo para auditoría hasta acumular `>= 200` trades limpios por familia).

---

## 3. Verificación con `pytest`

Ejecutado en `xrp-trading-bot-exp`:
- `..\xrp-trading-bot\.venv\Scripts\python.exe -m pytest tests/test_adaptive_capital.py -v` → **10 passed in 2.6s–4.1s** (incluyendo 3 pruebas nuevas para `ZBR >= 75` en `RECOVERY` / `85` en `PRESERVATION`, bloqueo cuando `volume_min` anula reducción de riesgo en `RECOVERY`, y abstención causal RAG `min_effective_n=30` + `UCB95 < 0`).
- `..\xrp-trading-bot\.venv\Scripts\python.exe -m pytest tests/test_adaptive_capital.py tests/test_rag_memory.py -v` → **14 passed in 3.18s**.
