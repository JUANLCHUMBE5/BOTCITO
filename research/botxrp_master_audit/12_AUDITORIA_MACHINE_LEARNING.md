# 12. Auditoría de Machine Learning (`EntryQualityModel`)

**Alcance:** Auditoría completa de los 6 artefactos en `data/models/`, `backend/intelligence/ml_filter.py`, `scripts/train_entry_quality_model.py` y `config/settings.json`.  
**Veredicto Ejecutivo:** **EL FILTRO ML ACTUAL NO APORTA EDGE CONFIABLE AL BOT ACTIVO Y PRESENTA DESALINEACIÓN ESTRUCTURAL.** Cuatro de seis modelos están deshabilitados por `approved_for_filter: false`; el único modelo activo en el universo Top 6 (`forex`) tiene su umbral calibrado (`0.57`) sobrescrito por `minimum_probability = 0.35`, y todos los modelos fueron entrenados en **M1** sobre setups heredados que no corresponden a `zone_bos_retest` (M5/M15).

---

## 1. Auditoría Real de los 6 Artefactos en `data/models/`

Todos los artefactos son `HistGradientBoostingClassifier`. Resumen verificado contra cada `*_report.json` y `.joblib`:

| Artefacto | Versión | Features | `approved_for_filter` | Threshold Entrenado | Train Rows | Val AUC | Test AUC | Test Gross Exp (R) | Test Baseline (R) | Purged CV (5 folds) AUC | Estado en Top 6 Actual |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `entry_quality.joblib` (Global) | v1 | 59D | **`false`** | 0.58 | 52,242 | 0.5551 | 0.5193 | `-0.2020R` | `-0.3281R` | N/A | Inactivo (solo auditoría) |
| `entry_quality_indices.joblib` | v3 | 75D | **`false`** | 0.52 | 79,733 | 0.4627 | 0.4861 | `-0.0679R` | `+0.0284R` | 0.498 – 0.525 | Inactivo (`USTECm`, `US500m`, `US30m`) |
| `entry_quality_gold.joblib` | v3 | 75D | **`false`** | 0.51 | 31,187 | 0.4976 | 0.4831 | `+0.0794R` | `+0.0298R` | 0.480 – 0.515 | Inactivo (`XAUUSDm`) |
| `entry_quality_forex.joblib` | v3 | 75D | **`true`** | **0.57** | 72,120 | 0.5240 | **0.5614** | `+0.0995R` | `+0.0369R` | 0.512 – 0.548 | **ACTIVO** (`EURUSDm`, `EURJPYm`) con umbral roto `0.35` |
| `entry_quality_crypto.joblib` | v3 | 75D | **`false`** | 0.56 | 69,266 | 0.5146 | 0.5218 | `+0.0371R` | `+0.0334R` | 0.518 – 0.559 | Inactivo (Crypto apagado en Top 6) |
| `entry_quality_energy.joblib` | v2 | 69D | **`true`** | **0.67** | 8,979 | 0.5876 | 0.5285 | `+0.1361R` | `-0.0244R` | 0.447 – 0.515 | Símbolo `USOILm` apagado en Top 6 |

### Hallazgos Críticos de los Artefactos
1. **4 de 6 modelos son peores o indistinguibles del azar (`AUC <= 0.52`):** `indices` (`test AUC = 0.4861`, empeora el baseline de `+0.0284R` a `-0.0679R`) y `gold` (`test AUC = 0.4831`, `val AUC = 0.4976`). El mecanismo `approved_for_filter: false` funcionó correctamente como freno de seguridad para evitar que degraden la operativa (`ml_filter.py:506-507`).
2. **Falsa aprobación en `energy`:** A pesar de tener `approved_for_filter: true`, sus folds 3, 4 y 5 de Purged CV tienen `AUC = 0.465, 0.469, 0.447` y expectativa negativa (`-0.074R` a `-0.109R`), mostrando fuerte inestabilidad temporal.
3. **Bug crítico de sobrescritura con `minimum_probability = 0.35`:**
   - En `config/settings.json`: `"ml_filter": {"enabled": true, "minimum_probability": 0.35, "fail_open": true}`.
   - En `backend/intelligence/ml_filter.py:546-548`:
     ```python
     trained_threshold = float(metadata.get("threshold", 0.5))
     threshold = self.minimum_probability if self.minimum_probability > 0 else trained_threshold
     ```
   - **Consecuencia:** Como `0.35 > 0`, el runtime **ignora** el umbral calibrado `0.57` de `forex` (donde `coverage = 13.7%`, `precision = 55.6%`, `gross_expectancy = +0.0995R`) y aprueba casi cualquier señal con probabilidad `>= 35%`, destruyendo la selectividad estadística del único modelo aprobado del Top 6.

---

## 2. Desalineación Estructural: Entrenamiento M1 vs Estrategia `zone_bos_retest` (M5/M15)

Existe una ruptura total de distribución (*covariate shift* + *concept shift*) entre el pipeline de entrenamiento (`scripts/train_entry_quality_model.py`) y el bot en producción (`strategy_mode = "zone_bos_retest"`):

| Dimensión | Pipeline de Entrenamiento Actual | Operativa Real (`zone_bos_retest`) | Impacto |
| :--- | :--- | :--- | :--- |
| **Timeframe de señal** | Barras **M1** (25k–200k filas) con contexto MTF resampleado | Zonas de oferta/demanda + BOS + Retest en **M5 y M15** | Patrones de velas, lags 1–10 y momentum reflejan micro-ruido M1, no estructura M5/M15. |
| **Contrato de Setup** | 9 `SETUP_NAMES` sintéticos (`ema_cross`, `breakout`, `pullback_rejection`, etc.) | `zone_bos_retest_m5/m15_long/short` -> `canonical_setup_name()` devuelve `""` | Las 9 columnas `setup_*` llegan en **`0.0`** en inferencia (dominio fuera de entrenamiento). |
| **Etiquetado (Target)** | Barrera fija `stop_pct` / `target_pct` (1:2 fijo) a `horizon_bars` (60–180 min) sin costes de ejecución ni trailing | Stops dinámicos + `breakeven_trigger_pct` + `trailing` + `profit_lock` + spread/slippage real | El modelo predice una variable objetivo que no coincide con el `pnl_r` real del bot. |
| **Universo / Ventana** | Datos hasta `2026-12-01` (v3) o `2026-10-02` (v1/v2) | Régimen activo Dic 2026 con sesiones filtradas (`blocked_utc_hours`) | Desfase de volatilidad y estructura intradía. |

---

## 3. Comparativa de Modelos para Datos Tabulares Financieros

Con el volumen real de señales ZBR limpias (`~300–1,500` trades/año por familia tras backtest histórico M5/M15), la complejidad del modelo debe controlarse estrictamente:

| Modelo | Sesgo / Varianza | Calibración Probabilística | Riesgo de Overfitting (N < 5k) | Interpretabilidad | Recomendación BOTXRP |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Logistic Regression (L2 / ElasticNet)** | Alto sesgo / **Baja varianza** | **Excelente** (nativa) | **Muy bajo** | Máxima (coeficientes directos) | **Baseline obligatorio** y primer candidato en producción con `N < 1,500`. |
| **Random Forest** | Medio / Media | Regular (requiere Platt/Isotonic) | Moderado | Media (importancia permutada) | Útil solo como benchmark secundario; suele subestimar extremos. |
| **HistGradientBoosting** (actual) | Bajo / **Alta varianza** | Pobre sin calibración | **Alto** con 75 features ruidosas | Media (SHAP) | Mantener solo si se reduce a 15–20 features + regularización fuerte (`min_samples_leaf >= 100`, `max_depth <= 3`). |
| **XGBoost** | Bajo / Alta | Requiere calibración | Alto sin `reg_lambda`/`colsample` | Alta (TreeSHAP) | Viable cuando `N >= 3,000` señales ZBR reales por familia. |
| **LightGBM** | Bajo / Muy alta (leaf-wise) | Requiere calibración | **Muy alto** en muestras pequeñas | Alta (TreeSHAP) | **No recomendado** hasta superar `N >= 5,000` muestras efectivas. |
| **CatBoost** | Bajo / **Media-baja** (árboles simétricos) | Buena (menos sobreconfianza) | **Moderado-bajo** | Alta (SHAP) | **Mejor candidato GBDT** para meta-labeling con variables categóricas (`symbol`, `session`, `tf`, `regime`). |

**Recomendación técnica:** Usar **Meta-Labeling** (López de Prado): la regla `zone_bos_retest` define dirección y timing; un clasificador regularizado (**Logistic Regression L2** como campeón inicial, **CatBoost** superficial como retador con `N >= 2,000`) predice únicamente `P(pnl_r_neto > 0)` para **dimensionar riesgo o vetar extremos**, calibrado con Platt Scaling out-of-fold.

---

## 4. Segmentación: Global vs 3 Familias vs 6 Modelos Individuales

Con la evidencia del snapshot (`DATA_SNAPSHOT.txt`: 68 trades ZBR en 2 días; 328 trades Top 6 en 8 días):

| Esquema | Granularidad | Muestra Estimada (6 meses ZBR) | Veredicto |
| :--- | :--- | :---: | :--- |
| **1 Modelo Global** | 6 símbolos juntos | ~3,000 – 4,500 señales | **No óptimo solo:** mezcla dinámica de índices NY (`USTECm`, `US500m`, `US30m`), oro (`XAUUSDm`) y FX (`EURUSDm`, `EURJPYm`). |
| **3 Familias (Recomendado)** | `indices` (3), `gold` (1), `forex` (2) | ~800 – 2,000 por familia | **Óptimo actual:** coincide con `ASSET_FAMILIES`, preserva física de mercado y alcanza masa crítica para Purged CV sin sobreajuste. |
| **6 Modelos Individuales** | 1 por símbolo Top 6 | ~300 – 700 por símbolo | **Prematuro:** insuficiente para árboles profundos; solo viable más adelante con modelos lineales regularizados o *hierarchical pooling* (features de símbolo dentro del modelo de familia). |

---

## 5. Matriz de Ablación Obligatoria (4 Configuraciones)

Antes de habilitar cualquier capa de IA en producción, el bot debe evaluarse en un backtest walk-forward idéntico (mismos costes, spreads reales MT5 y lógica `zone_bos_retest` M5/M15) bajo 4 configuraciones estrictas:

| Configuración | Descripción | Estado Verificado Hoy (Dic 2026) | Métricas de Corte para Aprobación OOS |
| :--- | :--- | :--- | :--- |
| **C1: Sin RAG / Sin ML** | Reglas puras `zone_bos_retest` + filtros de sesión/dirección/riesgo | **Línea base real efectiva** en 4 de 6 símbolos (`indices`, `gold`) | `Expectancy >= +0.15R`, `PF >= 1.30`, `MaxDD <= 12%` |
| **C2: Solo RAG** | C1 + RAG v3 (espacio 14–16D, sin z-score intra-grupo, mapeo ZBR) | Hoy **0/68 accionables** (idéntico a C1) | Mejora `Expectancy >= +0.03R` sobre C1 y reduce `MaxDD` sin cortar `>35%` de trades ganadores |
| **C3: Solo ML** | C1 + Meta-Labeling ZBR (M5/M15, umbral calibrado, `minimum_probability=0` para respetar `trained_threshold`) | Hoy solo activo en `forex` con umbral roto `0.35` (casi passthrough) | `Test AUC >= 0.56`, `Brier Score < baseline`, `Net Exp(R) > C1` en >= 4/5 folds Purged CV |
| **C4: RAG + ML** | C1 + Meta-Labeling ML + RAG v3 (consenso sin doble conteo) | **No validado** | Debe superar estrictamente a `max(C2, C3)` en Sharpe/Expectancy ajustada por cobertura; si no, descartar complejidad y quedarse con el ganador más simple |

---

## 6. Acciones Inmediatas (Sin Tocar Producción Hasta Validar)

1. **Corregir la política de umbral:** Poner `minimum_probability = 0.0` (o desactivar `ml_filter.enabled` hasta reentrenar en ZBR) para que nunca se sobrescriba un `trained_threshold` calibrado con `0.35`.
2. **Construir dataset etiquetado nativo de `zone_bos_retest` (M5/M15)** usando el simulador exacto de salidas del bot (SL, BE, trailing, spread real) como target `y = 1[pnl_r_neto > 0]`.
3. **Reducir de 75D a 15–20 features de estructura M5/M15 + volatilidad + sesión** y añadir `zone_bos_retest` al contrato canónico.
4. **Ejecutar la matriz de ablación C1–C4** en walk-forward con Purged K-Fold + Embargo antes de cambiar `approved_for_filter` a `true`.
