# 119 — V3 Machine Learning Intelligence (`backend/ml/` + Meta-Labeling)

**Fecha:** 2026-12-04  
**Rama / Repositorio objetivo:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Reutilización de auditorías previas (`00–105`):** [`12_AUDITORIA_MACHINE_LEARNING.md`](12_AUDITORIA_MACHINE_LEARNING.md), [`39_TRAINING_DATASET_V4.md`](39_TRAINING_DATASET_V4.md), [`40_ML_RETRAINING_PLAN.md`](40_ML_RETRAINING_PLAN.md), [`41_AI_ABLATION_RESULTS.md`](41_AI_ABLATION_RESULTS.md).

---

## 1. Brechas Heredadas Documentadas en `00–105`

De [`12_AUDITORIA_MACHINE_LEARNING.md`](12_AUDITORIA_MACHINE_LEARNING.md) y [`40_ML_RETRAINING_PLAN.md`](40_ML_RETRAINING_PLAN.md):
- Los modelos v3 heredados fueron entrenados sobre velas M1 genéricas y no sobre setups `zone_bos_retest` (M5/M15), además de que el runtime llegó a sobrescribir `trained_threshold` con `minimum_probability = 0.35`.
- La falta de consolidación de parciales y cuarentena de `exchange_desync_closed` impedía etiquetar limpiamente el outcome en `R` neto.

---

## 2. Arquitectura V3 (`backend/ml/` y `backend/v3/`)

- **Estructura modular en `xrp-trading-bot-exp/backend/ml/`:** Separa `data`, `features`, `feedback`, `registry` y `serving`.
- **Protocolo cuantitativo en `RAGKnowledgeIntelligence` (`LDP18`):**
  - Meta-labeling sobre señal estructural primaria (filtrar/dimensionar en lugar de predecir dirección cruda).
  - Purged & Embargoed K-Fold CV (`embargo >= 90` barras) + Test Lockbox (`20%`) + Deflated Sharpe Ratio (`DSR > 0.50`).
- **Gobernanza en `ContinuousLearningPipeline`:**
  - Todo candidato entrenado offline se registra con `dataset_sha256` y métricas OOS en estado `PENDING_HUMAN_REVIEW`.
  - Bloqueo por código contra auto-promoción (`PermissionError` si falta `human_approved_by`).

---

## 3. Criterio de Validación Antes de Producción

Ningún modelo ML V3 se promueve a ejecución en Demo/Real sin superar las ablaciones `C1–C5` ([`41_AI_ABLATION_RESULTS.md`](41_AI_ABLATION_RESULTS.md)), mostrar paridad en Shadow Mode (`shadow_lab`) y contar con aprobación humana explícita.
