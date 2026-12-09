# 128 — V3 Continuous Learning (`ContinuousLearningPipeline` Offline)

**Fecha:** 2026-12-04  
**Rama / Repositorio objetivo:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Reutilización de auditorías previas (`00–105`):** [`18_CONTINUOUS_LEARNING.md`](18_CONTINUOUS_LEARNING.md), [`42_CONTINUOUS_LEARNING_ARCHITECTURE.md`](42_CONTINUOUS_LEARNING_ARCHITECTURE.md), [`95_CONTINUOUS_LEARNING_V21.md`](95_CONTINUOUS_LEARNING_V21.md).

---

## 1. Implementación en `backend/v3/rag_knowledge.py`

`ContinuousLearningPipeline` materializa las salvaguardas definidas en [`42_CONTINUOUS_LEARNING_ARCHITECTURE.md`](42_CONTINUOUS_LEARNING_ARCHITECTURE.md) bajo invariantes estrictos (`offline_only = True`, `auto_edit_params = False`, `auto_promote_models = False`):

1. **Consolidación de Parciales (`consolidate_partials`):**
   - Agrupa ejecuciones por `position_id`, suma volumen y PnL neto (incluyendo comisión y swap), calcula `pnl_r` y aplica cuarentena automática ante `trading_mode` mixto, `risk_usd <= 0`, outliers `abs(net_pnl) > 5 * risk_usd` o `close_reason` fuera de `ALLOWED_CLOSE_REASONS` (ej. `exchange_desync_closed`).
2. **Detección de Drift (`detect_drift`):**
   - **Data Drift (PSI):** `compute_psi()` sobre cuantiles del baseline (`< 0.10` `STABLE`, `0.10–0.25` `WARNING`, `> 0.25` `DRIFT_ALERT`).
   - **Concept Drift (ROC-AUC):** `compute_roc_auc()` exacto sin dependencias externas; dispara `CONCEPT_DRIFT` si `current_auc < min_auc_threshold` (`0.52`) o `auc_drop >= auc_drop_threshold` (`0.05`).
   - `auto_applied` es siempre `False`: solo recomienda abrir ticket offline o evaluar `fail_open`.
3. **Registro de Candidatos, Gate Humano y Rollback:**
   - `register_candidate()` registra versiones en `PENDING_HUMAN_REVIEW` con `dataset_sha256` y métricas.
   - `promote_candidate()` exige `human_approved_by` no vacío; de lo contrario lanza `PermissionError`.
   - `rollback()` restaura la versión previa en `_version_history`, marca el candidato anterior como `ROLLED_BACK` y deja traza en `get_audit_trail()`.

---

## 2. Verificación (`pytest`)

Validado en `tests/test_v3_rag_knowledge.py` (`..\xrp-trading-bot\.venv\Scripts\python.exe -m pytest tests/test_v3_rag_knowledge.py -v`): **7/7 pruebas en verde** (consolidación de parciales y cuarentena, detección PSI/AUC, bloqueo de auto-promoción sin operador humano y rollback).
