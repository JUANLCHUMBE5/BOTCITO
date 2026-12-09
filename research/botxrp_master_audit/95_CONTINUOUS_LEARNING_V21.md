# 95 — Continuous Learning Offline Audit (`RAG 24D` y `ML v4` — BOTXRP V2.1)

**Fecha:** 2026-12-04 (America/Lima)  
**Entorno evaluado:** `xrp-trading-bot-exp` (modo **offline / read-only**; sin modificar `xrp-trading-bot` ni `task-3754`)  
**Dataset causal:** `data/training/raw/{USTECm,US500m,US30m,XAUUSDm,EURUSDm,EURJPYm}_M1.csv.gz` (`99,999` velas M1/símbolo, `2026-08-19 18:31:00` → `2026-12-01 00:31:00`)  
**Motores base evaluados (V2 Core):** `C1_ZBR_Optimized` (`n=2,520`) + `TrendFollowing` (`n=2,331`) = **`4,851` trades causales**

---

## 1. Separación Conocimiento vs Experiencia e Inventario Actual

El repositorio `xrp-trading-bot-exp` mantiene una separación explícita entre **conocimiento estático/curado** y **experiencia empírica adaptativa**:

| Capa | Tipo | Artefacto / Módulo | Estado Actual en `xrp-trading-bot-exp` |
| :--- | :--- | :--- | :--- |
| **Conocimiento (Reglas / Guardrails)** | Determinístico / Offline | `data/audit/loss_learning_policy.json` (`LossPatternGuard` en `loss_learning.py`) + `AdaptiveStrategyRouter` | `3` reglas bloqueadas (`paper_only`); reglas de sesión/régimen separadas de la memoria. |
| **Experiencia Legacy (59D/69D)** | Memoria episódica | `data/memory/rag_trade_memory.json` (`version=2`) | `568` registros (`427` en `59D`, `141` en `69D`, `115` con `pnl_r`). Mezcla dimensional heredada de V1. |
| **Experiencia V2 (`RAG 24D`)** | Memoria causal 24D | `compute_24d_features_for_df` (`run_86_v2_shadow_validation.py`) | `24` features causales (tendencia M5/M15/H1, ADX, CHOP, ER20, ATR ratio, BB, RSI, spread/ATR, hora sin/cos). Solo ingiere trades cerrados (`exit_ts <= entry_ts`). |
| **Modelos `ML v4` (`entry_quality`)** | Supervisado Offline | `data/models/entry_quality*_report.json` (`HistGradientBoostingClassifier` / `LR`) | `4/6` modelos con `approved_for_filter: false`; solo `energy` (`v=2`) y `forex` (`v=3`) aprobados en sus reportes previos. |

### Estado de los Reportes `ML` en `data/models/`

| Reporte | Versión | Aprobado | Train Rows | Val AUC | Test AUC | Test Exp (`R`) | Base Exp (`R`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `entry_quality_crypto_report.json` | 3 | `False` | 69,266 | 0.515 | 0.522 | `+0.037R` | `+0.033R` |
| `entry_quality_energy_report.json` | 2 | `True` | 8,979 | 0.588 | 0.528 | `+0.136R` | `-0.024R` |
| `entry_quality_forex_report.json` | 3 | `True` | 72,120 | 0.524 | 0.561 | `+0.099R` | `+0.037R` |
| `entry_quality_gold_report.json` | 3 | `False` | 31,187 | 0.498 | 0.483 | `+0.079R` | `+0.030R` |
| `entry_quality_indices_report.json` | 3 | `False` | 79,733 | 0.463 | 0.486 | `-0.068R` | `+0.028R` |
| `entry_quality_report.json` (General) | 1 | `False` | 52,242 | 0.555 | 0.519 | `-0.202R` | `-0.328R` |

---

## 2. Verificación de Causalidad (Zero Lookahead)

1. **Indicadores HTF (`M15`, `H1`, `H4`):** Resampleo `label="right", closed="right"` y `shift(1)` obligatorio antes de `merge_asof(..., direction="backward")` sobre `M5`.
2. **Ejecución M1:** Entrada en `idx = searchsorted(m1_ts, entry_ts, side="right")` con spread real y desempate conservador SL-primero.
3. **Alineación `RAG 24D`:** Vector `f24` extraído de la última barra M5 cerrada (`searchsorted(m5_ts, entry_ts, side="right") - 1`) y banco de memoria actualizado **únicamente** cuando `exit_ts <= entry_ts`.
4. **Purge & Embargo:** `embargo = 15` trades entre entrenamiento y evaluación en todos los folds Walk-Forward y en el Holdout OOS.

---

## 3. Evaluación Walk-Forward Offline (5 Folds Expansivos, Embargo = 15)

| Fold | `n_train` | `n_test` | WR Test | `HGB AUC` | `LR AUC` | Brier (HGB) | Base Exp (PF) | RAG 24D Exp (`n`) | ML HGB Exp (`n`) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Fold 1** | 793 | 808 | 41.8% | 0.582 | 0.557 | 0.257 | `-0.160R` (`0.75`) | `-0.118R` (`615`) | `+0.061R` (`186`) |
| **Fold 2** | 1,601 | 808 | 39.6% | 0.557 | 0.555 | 0.250 | `-0.294R` (`0.56`) | `-0.288R` (`650`) | `-0.236R` (`247`) |
| **Fold 3** | 2,409 | 808 | 40.0% | 0.542 | 0.530 | 0.244 | `-0.270R` (`0.58`) | `-0.244R` (`638`) | `-0.181R` (`247`) |
| **Fold 4** | 3,217 | 808 | 47.6% | 0.523 | 0.523 | 0.269 | `-0.054R` (`0.90`) | `-0.059R` (`658`) | `-0.070R` (`206`) |
| **Fold 5** | 4,025 | 811 | 43.4% | 0.521 | 0.520 | 0.253 | `-0.059R` (`0.90`) | `-0.087R` (`676`) | `-0.099R` (`224`) |

### Agregado Walk-Forward OOS (Folds 1–5)

| Configuración | `n` | WR (%) | PF | Exp (`R`) | Sum (`R`) | MaxDD (`R`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `WF_Base (Sin RAG, Sin ML)` | 4,043 | 42.5% | 0.73 | `-0.167R` | `-675.50R` | `675.50R` |
| `WF_RAG_24D (Con RAG, Sin ML)` | 3,237 | 43.5% | 0.74 | `-0.158R` | `-512.56R` | `513.73R` |
| `WF_ML_v4_HGB (Sin RAG, Con ML)` | 1,110 | 47.7% | 0.80 | `-0.116R` | `-128.28R` | `148.73R` |
| `WF_ML_v4_LR (Sin RAG, Con ML)` | 868 | 46.2% | 0.82 | `-0.104R` | `-89.90R` | `119.55R` |
| `WF_RAG+ML_HGB (Con RAG, Con ML)` | 989 | 48.1% | 0.82 | `-0.104R` | `-102.53R` | `125.21R` |

---

## 4. Detección de Drift (Train `0–50%` vs Holdout `70–100%`)

1. **Feature Drift (`RAG 24D`, PSI):**
   - Estables (`PSI < 0.10`): **`21 / 24`** dimensiones.
   - Moderado (`0.10 <= PSI <= 0.25`): **`1 / 24`** (`dim_9` — H1 ADX/100: `0.1111`).
   - Drift severo (`PSI > 0.25`): **`2 / 24`** (`dim_21` — spread/ATR: `0.4881`; `dim_14` — BB width %: `0.3236`).
2. **Feature Drift (`ML v4 14D`, PSI):**
   - Estables (`PSI < 0.10`): **`11 / 14`** features.
   - Moderado (`0.10 <= PSI <= 0.25`): **`2 / 14`** (`feat_2` — `(h1_e20-h1_e50)/atr`: `0.2103`; `feat_3` — `h1_adx`: `0.1114`).
   - Drift severo (`PSI > 0.25`): **`1 / 14`** (`feat_8` — `cost_r`: `0.3640`).
3. **Label Drift:** Win Rate pasó de **`39.0%`** en Train (`0–50%`) a **`44.9%`** en Holdout (`70–100%`) (**`+5.9 pp`**).
4. **Concept Drift (Degradación temporal de `HGB AUC`):**
   - Folds 1 → 5: **`0.582 → 0.557 → 0.542 → 0.523 → 0.521`** (`media = 0.545`, `std = 0.023`). La capacidad discriminativa decae de forma monotónica hacia ruido aleatorio (`~0.52`) conforme avanza el periodo.

---

## 5. Matriz de Ablación 2×2 (`con/sin RAG 24D`, `con/sin ML v4`) en Holdout OOS

Evaluado sobre el mismo Holdout cronológico (`70%–100%` tras `embargo=15`, **`n = 1,441`**; `HGB AUC = 0.517`, `Brier = 0.260`; `LR AUC = 0.519`, `Brier = 0.254`):

| Configuración | RAG 24D | ML v4 | `n` | WR (%) | PF | Exp (`R`) | Sum (`R`) | MaxDD (`R`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **A0: Base** | No | No | 1,441 | 44.9% | **0.87** | **`-0.074R`** | `-106.63R` | `130.06R` |
| **A1: + RAG 24D** | Sí | No | 1,185 | 45.3% | 0.85 | `-0.088R` | `-104.30R` | `125.23R` |
| **A2: + ML v4 (HGB >= 0.45)** | No | HGB | 391 | 46.3% | 0.85 | `-0.084R` | `-32.87R` | `44.16R` |
| **A2b: + ML v4 (LR >= 0.45)** | No | LR | 246 | 48.0% | 0.84 | `-0.090R` | `-22.08R` | `28.07R` |
| **A3: + RAG 24D + ML v4 (HGB)** | Sí | HGB | 347 | 46.4% | 0.85 | `-0.082R` | `-28.39R` | `44.89R` |
| **A3b: + RAG 24D + ML v4 (LR)** | Sí | LR | 224 | 47.8% | 0.82 | `-0.097R` | `-21.79R` | `27.15R` |

---

## 6. Veredicto y Reglas de Gobernanza

1. **NO promover `ML v4` ni `RAG 24D` a filtro bloqueante en vivo:** En Holdout OOS (`n=1,441`), `HGB AUC = 0.517` y `LR AUC = 0.519` no superan el umbral mínimo (`AUC >= 0.55`), y ninguna combinación (`A1`–`A3b`) mejora el Profit Factor (`0.82–0.85` vs `0.87` base) ni alcanza expectancia positiva.
2. **NO autoeditar parámetros:** Los parámetros de `AdaptiveStrategyRouter`, `RAG 24D` (`sim_th=0.42`, `wr<=0.28`, `avg_r<=-0.20`) y umbrales ML permanecen congelados.
3. **Acción recomendada:** Mantener `RAG 24D` y `ML v4` estrictamente en **observación offline / Shadow logging**, limpiar `rag_trade_memory.json` de mezcla `59D/69D` en futuras versiones V2.1 y monitorear PSI de `spread/ATR` (`0.4881`) y `cost_r` (`0.3640`).
