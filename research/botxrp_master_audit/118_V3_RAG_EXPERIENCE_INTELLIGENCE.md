# 118 — V3 RAG Experience Intelligence (`RAGMemoryEngine` vs `RAGKnowledgeIntelligence`)

**Fecha:** 2026-12-04  
**Rama / Repositorio objetivo:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Reutilización de auditorías previas (`00–105`):** [`11_AUDITORIA_RAG.md`](11_AUDITORIA_RAG.md), [`38_RAG_EXPERIENCE_V3.md`](38_RAG_EXPERIENCE_V3.md), [`RAG_ABLATION_SNAPSHOT.txt`](RAG_ABLATION_SNAPSHOT.txt), [`105_V21_PROMOTION_READINESS.md`](105_V21_PROMOTION_READINESS.md).

---

## 1. Hallazgos Reutilizados (Sin Repetir Auditoría)

1. En [`11_AUDITORIA_RAG.md`](11_AUDITORIA_RAG.md) y [`RAG_ABLATION_SNAPSHOT.txt`](RAG_ABLATION_SNAPSHOT.txt) se demostró que `RAG_v2_actual_69D` tuvo `0/68` decisiones accionables en `zone_bos_retest` por z-score en alta dimensión y mapeo vacío en `canonical_setup_name()`, mientras que el esquema compacto `RAG_v3_24D` elevó las consultas accionables a `14/68` y el retorno retenido de `+1.56R` a `+1.72R` (`WR = 57.1%`).
2. [`38_RAG_EXPERIENCE_V3.md`](38_RAG_EXPERIENCE_V3.md) estableció la separación de `trading_mode` (`demo`/`paper`/`real`), vector compacto `14D–24D` y decaimiento temporal.

---

## 2. Integración en V3

- **Memoria Episódica (`backend/intelligence/rag_memory.py`):** Mantiene `RAGMemoryEngine` con `TradeMemoryEntry` (`symbol`, `direction`, `setup`, `features`, `pnl_usd`, `won`, `risk_usd`, `pnl_r`, `asset_family`, `session`, `regime`) y `RAGMemoryInsight` usando pesos por similitud, tamaño efectivo de muestra (`effective_samples`) y shrinkage `Beta(1, 1)`.
- **Frontera V3 (`backend/v3/rag_knowledge.py`):** `RAGKnowledgeIntelligence` mantiene `OperationalExperienceRecord` estrictamente aislado del corpus bibliográfico/técnico, evitando que reglas teóricas no ejecutadas contaminen el cálculo de `win_rate` o `average_pnl_r` de `RAG Experience`.

---

## 3. Estado de Promoción y Guardarraíles

- Conforme a [`105_V21_PROMOTION_READINESS.md`](105_V21_PROMOTION_READINESS.md), la variante `V21_Calibrated_NoRAG` sigue bajo evaluación prospectiva post-freeze (`48–72h` de mercado) antes de autorizar cambios en ejecución activa.
- Toda ingesta futura de experiencia operativa en `v3.0-unified` debe pasar previamente por `ContinuousLearningPipeline.consolidate_partials()` para excluir `exchange_desync_closed` y outliers `> 5R`.
