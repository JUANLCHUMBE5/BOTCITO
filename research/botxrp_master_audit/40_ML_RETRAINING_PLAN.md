# 40. ML Retraining Plan — Arquitectura, Validación Causal y Calibración

> **Alcance:** Plan integral de reentrenamiento ML para BOTXRP alineado con [`12_AUDITORIA_MACHINE_LEARNING.md`](12_AUDITORIA_MACHINE_LEARNING.md), [`33_STRATEGY_ROUTER.md`](33_STRATEGY_ROUTER.md), [`35_BTC_EXPERIMENTAL.md`](35_BTC_EXPERIMENTAL.md) y [`39_TRAINING_DATASET_V4.md`](39_TRAINING_DATASET_V4.md).
> **Restricción:** Documento de diseño y planificación. No modifica modelos en `data/models/`, código operativo ni configuración.

---

## 1. Hallazgos Verificados

- **Estado actual en `data/models/` (`12_AUDITORIA_MACHINE_LEARNING.md`):**
  - `4 / 6` modelos (`global`, `indices`, `gold`, `crypto`) están deshabilitados (`approved_for_filter: false`) con `Test AUC` entre `0.4831` y `0.5218`.
  - `energy` (`USOILm`) tiene `approved_for_filter: true` pero sus folds 3–5 de Purged CV caen a `AUC = 0.447–0.469` (inestabilidad temporal) y el símbolo está apagado.
  - `forex` (`EURUSDm`, `EURJPYm`) es el único modelo activo en el Top 6 (`Test AUC = 0.5614`, `threshold = 0.57`), pero `config/settings.json` fija `minimum_probability = 0.35` y `ml_filter.py:546-548` sobrescribe `0.57` con `0.35`, destruyendo su selectividad.
- **Causa raíz:** Todos los modelos actuales fueron entrenados en **M1** sobre setups sintéticos con barrera fija 1:2, generando *covariate shift* y *concept shift* totales frente a `zone_bos_retest` (M5/M15) y los 5 motores del `StrategyRouter`.

---

## 2. Hipótesis

- **H1 (Simplicidad sobre complejidad en muestras finitas):** Con `N = 300–2,000` señales limpias por familia/motor en Dataset v4, modelos de baja varianza (**Logistic Regression L2/ElasticNet** y **CatBoost superficial**) calibrados superan consistentemente OOS a `HistGradientBoosting` o `LightGBM` sin regularización extrema.
- **H2 (Separación de 3 objetivos):** Dividir el problema en **Calidad de Entrada**, **Gestión de Salida** y **Abstención** evita sobrecargar un único clasificador binario y permite modular riesgo y salidas por motor.
- **H3 (Embargo ligado al horizonte real):** Usar `Purged K-Fold CV` con embargo igual al `max_horizon_bars` de cada motor elimina la fuga por autocorrelación de etiquetas solapadas.

---

## 3. Diseño Propuesto

### 3.1 Comparativa de Algoritmos

| Modelo | Sesgo / Varianza | Calibración Nativa | Riesgo Overfitting (`N < 5k`) | Categóricas (`symbol`, `session`, `regime`) | Rol en el Plan |
| :--- | :---: | :---: | :---: | :--- | :--- |
| **Logistic Regression (L2 / ElasticNet)** | Alto / **Muy baja** | **Excelente** | **Mínimo** | One-hot compacto | **Campeón inicial obligatorio** (`N < 1,500`) y baseline de referencia. |
| **CatBoost (profundidad 3–4)** | Bajo / **Media-baja** (árboles simétricos) | Buena | **Moderado-bajo** | **Nativa** (ordered target stats) | **Retador principal** cuando `N >= 1,500` señales limpias. |
| **HistGradientBoosting** (actual) | Bajo / Alta | Pobre (requiere Platt/Isotonic) | Alto sin podado fuerte | Soporta nativas | Solo candidato secundario con `max_depth <= 3` y `min_samples_leaf >= 100`. |
| **LightGBM** | Bajo / **Muy alta** (leaf-wise) | Pobre sin calibrar | **Muy alto** en `N < 5k` | Soporta nativas | **Descartado en Fase 1** hasta superar `N >= 5,000` señales reales OOS. |

### 3.2 Granularidad: Global vs 3 Familias vs 6 Mercados vs Por Estrategia

| Granularidad | Muestra Estimada (3.4–6 meses) | Veredicto por Tamaño Muestral |
| :--- | :---: | :--- |
| **Global (6 símbolos juntos)** | `~2,500 – 4,500` señales | **Descartado como modelo único:** mezcla dinámica incompatible de índices NY, oro y FX. |
| **Por Estrategia/Motor × 3 Familias (`indices`, `gold`, `forex`)** | `~600 – 1,800` por celda | **Óptimo recomendado:** separa la física de cada motor (`Trend Following` vs `Breakout` vs `ZBR`) y agrupa símbolos afines (`USTECm/US500m/US30m`, `EURUSDm/EURJPYm`) usando `symbol` como feature categórica/efecto fijo. |
| **Por Estrategia × 6 Mercados Individuales** | `~150 – 500` por celda | **Prematuro para árboles:** solo viable para `Logistic Regression` con regularización fuerte o *hierarchical pooling* cuando un símbolo supere `N >= 800` señales limpias. |

### 3.3 Los 3 Objetivos Diferenciados (Meta-Labeling + Gestión + Abstención)

1. **Objetivo 1 — Calidad de Entrada (*Meta-Labeling*):**
   - La regla determinística del motor (`StrategyRouter` + señal) define **dirección y timing**.
   - El modelo predice `P(y_win = 1 | X_pre_trade)` donde `y_win = 1[pnl_r_neto > 0]` bajo el simulador real del motor.
   - **Uso:** Si `P < threshold_calibrado`, la entrada se veta; si pasa, permite modular tamaño (`0.5x` vs `1.0x`) de forma conservadora.
2. **Objetivo 2 — Gestión de Salida (*Exit Management*):**
   - Modelo auxiliar separado que predice `P(mfe_r >= 2.5 | X_pre_trade)` (probabilidad de expansión tendencial) condicionada a entradas aprobadas.
   - **Uso:** Permite distinguir entre escenarios donde conviene proteger en `BE +1.0R` y tomar TP1 `1.5R` vs dejar correr `Chandelier 2.5*ATR` hasta `3R–5R`. *(Solo se activa en Fase 2 tras validar Objetivo 1).*
3. **Objetivo 3 — Abstención (*Reject Option / Incertidumbre*):**
   - Banda de abstención alrededor de la frontera de decisión (ej. `P in [0.45, 0.55]` cuando `threshold = 0.55`) o detección de *Out-of-Distribution* (distancia Mahalanobis / densidad en el espacio 24D).
   - **Uso:** Si una señal cae en zona ambigua o régimen anómalo no visto en `Train`, el bot **se abstiene (`NO_TRADE`)** en lugar de forzar una apuesta de baja convicción.

### 3.4 Etiquetado Triple Barrier, Purged CV y Embargo por Horizonte Real
- **Triple Barrier por Motor:**
  - Barrera superior: `TP` del motor (o `trailing/profit_lock` activado).
  - Barrera inferior: `SL` inicial (o `BE` tras activación).
  - Barrera vertical: `max_horizon_bars` propio del motor (`20 min` Scalping, `60 min` Breakout, `90 min` ZBR, `120 min` Reversal, `360 min` Trend Following).
- **Purged K-Fold CV + Embargo:**
  - Cada fold purga las muestras de entrenamiento cuyo intervalo `[t_entry, t_exit]` se solapa con el fold de validación.
  - El **embargo** post-validación se fija exactamente en `max(max_horizon_bars)` del motor evaluado (ej. `360 min` = `6h` para `Trend Following`, `90 min` para `ZBR`), evitando cualquier fuga serial.

### 3.5 Calibración y Métricas de Aprobación Económica
Un modelo **NO** se aprueba solo por `ROC-AUC`. Debe superar **4 compuertas conjuntas** en `Purged CV` y en `Holdout 20%`:
1. **Calibración (`Brier Score`):** `Brier_model < Brier_climatology` (menor error cuadrático de probabilidad que predecir la tasa base constante), usando **Platt Scaling** out-of-fold.
2. **Discriminación bajo desbalance (`PR-AUC`):** `PR-AUC > tasa_base_positiva + 0.05`.
3. **Contribución Económica Neta:** `Net Expectancy (R) > Baseline C1 (sin ML)` y `Delta MaxDD <= 0` tras descontar spread/slippage reales y respetando `minimum_probability = 0.0` (nunca sobrescribir `trained_threshold`).
4. **Estabilidad entre Folds:** Expectativa positiva sobre el baseline `C1` en al menos **`4 / 5` folds** de Purged CV.

### 3.6 Política Explícita para `BTCUSDTm` (Solo Experimental)
- Conforme a [`35_BTC_EXPERIMENTAL.md`](35_BTC_EXPERIMENTAL.md), `BTCUSDTm` presenta expectativa negativa histórica en todos los modos (`-$71.15` en `n=469`) y `execution_enabled: false`.
- **Regla del plan:** `BTCUSDTm` se entrena y evalúa **exclusivamente en un sandbox experimental aislado** (nunca dentro del modelo `crypto` de producción ni mezclado con el Top 6). Solo podría optar a `paper` aislado si supera el `Holdout 20%` con `PF >= 1.35`, `Net Exp >= +0.15R` y capital mínimo `>= $200–$350`.

---

## 4. Implementación Experimental y Resultados Reproducibles

- **Implementación experimental (Matriz C1–C4):**
  - `C1`: Sin RAG / Sin ML (baseline puro del motor).
  - `C2`: C1 + RAG v3 (24D).
  - `C3`: C1 + Meta-Labeling ML v4 (`minimum_probability = 0.0`).
  - `C4`: C1 + RAG v3 + ML v4 (consenso sin doble penalización).
- **Resultados reproducibles verificados hasta hoy:** Únicamente los `6` artefactos legacy en `data/models/` (`12_AUDITORIA_MACHINE_LEARNING.md`), donde solo `forex` muestra señal (`Test AUC = 0.5614`, `+0.0995R` bruto vs `+0.0369R` baseline) pero permanece roto en runtime por el override `0.35`.

---

## 5. Limitaciones y Trabajo Pendiente

- **Limitaciones:**
  - Sin Dataset v4 generado aún (`39_TRAINING_DATASET_V4.md`), no existen métricas reales de `Logistic Regression` ni `CatBoost` sobre los 5 motores en M5/M15/H1.
  - Con `~3.4` meses de datos actuales, `Holdout 20%` equivale a ~20 días de mercado; es sensible a un solo evento macro si no se amplía la historia a `6–12` meses.
- **Trabajo pendiente:**
  1. Corregir en `config/settings.json` el bug `minimum_probability: 0.35 -> 0.0` (o mantener `ml_filter.enabled: false` hasta completar el reentrenamiento v4).
  2. Construir Dataset v4 y ejecutar el benchmark `Logistic Regression L2` vs `CatBoost` por `motor × familia` con `Purged CV (5 folds)` + `Holdout 20%`.
  3. Evaluar **Objetivo 1 (Entrada)** + **Objetivo 3 (Abstención)** en la matriz `C1–C4`; solo si `C3` o `C4` superan `C1` en `>= 4/5` folds y en `Holdout 20%`, promover a **Shadow Mode** antes de `approved_for_filter: true`.
