# 18. Arquitectura de Aprendizaje Continuo Controlado (`Continuous Learning`)

**Alcance:** Diseño operativo y de gobernanza para evolucionar los filtros RAG/ML y parámetros de `BOTXRP` a partir de datos reales sin fuga temporal, sin degradación silenciosa y con **prohibición absoluta de auto-modificación del bot activo**.

---

## 1. Principio Rector: Prohibición Estricta de Auto-Modificación en Vivo

> **REGLA INQUEBRANTABLE:** Ningún proceso de aprendizaje continuo, script nocturno, agente ni módulo RAG/ML puede modificar automáticamente `config/settings.json`, sobrescribir artefactos en `data/models/*.joblib`, alterar `trading_mode` (`demo` -> `real`), ni cambiar límites de riesgo/lotaje/estrategia en el bot en ejecución.

Toda mejora sigue un ciclo **Offline-First + Shadow Mode + Gate Cuantitativo + Aprobación Humana Explícita**:

```
[Bot Activo (Solo Lectura / Telemetría)]
        │
        ▼ (Trades limpios + contexto + costes reales; separados por modo demo/paper/real)
[1. Monitor de Drift] ──► Alerta temprana (Data Drift / Concept Drift / Execution Drift)
        │
        ▼
[2. Generador de Hipótesis] ──► Registro versionado de hipótesis falsables
        │
        ▼
[3. Pipeline Offline de Candidatos] ──► Purged CV + Embargo + Walk-Forward OOS + Ablación C1–C4
        │
        ▼
[4. Registro Inmutable + Shadow Mode] ──► Inferencia paralela sin tocar ejecución (>= 100 trades)
        │
        ▼ (Aprobación humana explícita + checklist SRE/Riesgo)
[5. Promoción Controlada (Demo -> Canary -> Producción) con Rollback 1-Click]
```

---

## 2. Detección de Drift (Data, Concept y Execution Drift)

El monitor corre de forma asíncrona sobre snapshots de PostgreSQL y logs estructurados, **siempre segmentado por `trading_mode` (`demo`, `paper`, `real`), `asset_family` y `symbol`**:

| Tipo de Drift | Qué Mide | Métricas y Umbrales de Alerta | Acción Automática Permitida (Solo Defensiva / Informativa) |
| :--- | :--- | :--- | :--- |
| **Data Drift (Covariate)** | Cambio en la distribución de features de entrada (volatilidad `atr_ratio_20`, `adx_scaled`, `spread_atr`, rango por sesión) respecto al set de entrenamiento | **PSI (Population Stability Index):** `0.10–0.25` aviso, **`> 0.25`** alerta crítica.<br>**KS-Test** (`p < 0.01` sostenido en ventana de 100 señales). | Emitir alerta y etiquetar el modelo activo como `drift_warning`; abrir ticket de reentrenamiento offline. |
| **Concept Drift (Relación X -> Y)** | Degradación de la relación entre señal/probabilidad y resultado real (`pnl_r_neto`) | **Rolling Expectancy (30 trades):** `< 0.0R` en 2 ventanas consecutivas.<br>**Brier Score OOS** > baseline naive (`p*(1-p)`).<br>**Page-Hinkley / CUSUM** sobre residuos `(y - p_hat)`. | **No reentrenar en caliente.** Recomendar paso a `fail_open` (solo reglas C1) o pausar familia afectada previa revisión humana. |
| **Execution Drift** | Deterioro de fricción de mercado que invalida supuestos del modelo | `slippage_pct` P90 `> 1.5x` límite, tasa de `exchange_desync_closed > 1%`, o `spread_atr` fuera de banda histórica. | **Cuarentena inmediata de ingesta:** bloquear entrada de esos trades al dataset de entrenamiento y a la memoria RAG. |

---

## 3. Generación Estructurada de Hipótesis

Ningún reentrenamiento se dispara "porque sí" ni por sobreoptimización ciega. Cada ciclo nace de una **ficha de hipótesis** almacenada en `research/hypotheses/`:

1. **Disparador cuantitativo:** Drift detectado, anomalía forense (ej. `US500m PF=0.42` en ZBR o `USTECm SHORT PF=0.20`), o acumulación de `>= 250` nuevos trades limpios por familia.
2. **Enunciado falsable:** *"Reemplazar HistGradientBoosting 75D M1 por Logistic Regression L2 16D entrenado en señales `zone_bos_retest` M5/M15 mejora la Expectancy OOS de `forex` en `>= +0.04R` manteniendo cobertura `>= 40%`."*
3. **Aislamiento de variables:** Cambiar **una sola dimensión** por experimento (features, etiquetado, modelo o umbral) para garantizar atribución causal.
4. **Criterio de rechazo previo (Pre-registro):** Si el candidato no supera a C1 (reglas puras) ni al campeón vigente en OOS neto de costes, se archiva como `REJECTED` sin ajustar umbrales a posteriori sobre el set de test.

---

## 4. Entrenamiento y Validación de Candidatos Sin Fuga Temporal

Para evitar el sobreajuste observado en los modelos actuales (donde `energy` pasa de `val AUC 0.5876` a folds CV de `0.447`), todo candidato debe pasar este protocolo sin excepciones:

### 4.1 Higiene de Datos y Etiquetado
- **Separación estricta de entornos:** Prohibido mezclar `real`, `demo` y `paper` sin bandera explícita; nunca entrenar con registros `exchange_desync_closed`, cierres manuales o `risk_usd <= 0`.
- **Target alineado al bot:** Etiquetar sobre simulador fiel a `zone_bos_retest` (SL, BE, trailing, profit-lock) descontando **spread real MT5 + slippage empírico**.
- **Sin fuga de futuro (Look-ahead):** Resampling MTF estrictamente causal (`available_at = timestamp + tf_minutes`, `merge_asof(direction="backward")`), scalers/imputers ajustados **solo dentro de cada fold de entrenamiento** (`sklearn.pipeline.Pipeline`).

### 4.2 Esquema de Validación Temporal
1. **Purged K-Fold Cross-Validation + Embargo:**
   - Purgar todas las observaciones de entrenamiento cuya ventana de resolución (`entry_ts` a `exit_ts`) se solape con el fold de validación.
   - Aplicar **embargo posterior** `>= max(horizon_bars, 90 barras)` por símbolo.
2. **Walk-Forward Expanding/Rolling Window (Holdout Final Intocable):**
   - Reservar el último bloque cronológico (`20%` más reciente, mínimo 4 semanas) como **Test Lockbox** que solo se evalúa **una vez** al final.
3. **Calibración Out-of-Fold:**
   - Ajustar calibración (Platt / Sigmoid preferida sobre Isotonic en muestras `< 2,000`) exclusivamente en predicciones OOF; fijar `threshold` maximizando `Expectancy_neta * sqrt(N_selected)` sujeto a `coverage >= 25%`.
4. **Prueba de Ablación Obligatoria (C1 vs C2 vs C3 vs C4):**
   - El candidato debe demostrar ganancia estadística (bootstrap 2,000 iteraciones, `P(Exp_candidato > Exp_campeón) >= 90%`) frente al baseline C1 y al modelo campeón vigente.

---

## 5. Versionado Inmutable, Shadow Mode y Promoción

### 5.1 Contrato de Versionado (`data/models/registry_manifest.json` propuesto)
Cada candidato aprobado offline se empaqueta de forma inmutable (`models/candidates/<family>_v<semver>_<date>/`) con:
- `model.joblib` + `scaler` dentro del mismo `Pipeline` (cero dependencia de escalado ad-hoc).
- `report.json`: métricas Purged CV, Walk-Forward OOS, Brier Score, `threshold` calibrado, `approved_for_filter`, matriz de ablación C1–C4.
- `lineage.json`: `git_commit_sha`, `dataset_sha256`, `feature_schema_version`, rango de fechas UTC, `strategy_mode` compatible (`zone_bos_retest`), y `expires_at_utc` (caducidad máxima 60 días sin revalidación).

### 5.2 Despliegue en 3 Etapas (Con Rollback en 1 Paso)
1. **Stage 1 — Shadow Mode (`demo`, mínimo 100 trades o 14 días):** El candidato evalúa cada señal en vivo y registra su `probability` y decisión hipotética en `audit_events` **sin bloquear ni modificar órdenes**. Se verifica que la distribución de probabilidades en vivo coincida con OOS (`PSI < 0.15`) y que el rendimiento hipotético supere a C1.
2. **Stage 2 — Promoción Humana a `demo` Activo:** Solo tras revisión humana del reporte Shadow, se actualiza el puntero de versión activa en `config/` bajo control de versiones Git. El artefacto anterior permanece intacto para rollback inmediato.
3. **Stage 3 — Elegibilidad para `real`:** Requiere estabilidad demostrada en `demo` + cumplimiento de todos los gates de riesgo (`MaxDD`, `PF`, cero errores de ejecución/desync) + autorización explícita del operador.

---

## 6. Controles de Seguridad y Salvaguardas Anti-Regresión

- **Caducidad automática (*Model TTL*):** Si un modelo supera su fecha `expires_at_utc` sin revalidación offline, `EntryQualityModel` debe degradar a modo seguro (`fail_open = True`, solo reglas C1) y emitir alerta, nunca seguir filtrando a ciegas.
- **Bloqueo de sobrescritura de umbral:** Prohibir que `minimum_probability` en configuración global sea menor que `trained_threshold` (o eliminar el override global para evitar la regresión `0.35` vs `0.57` detectada en la auditoría).
- **Auditoría de cambios:** Todo ascenso o rollback de modelo/RAG genera un registro inmutable con autor humano, motivo, métricas antes/después y hash del artefacto.
