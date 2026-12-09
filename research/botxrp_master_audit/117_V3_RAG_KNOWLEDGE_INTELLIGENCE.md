# 117 — V3 RAG Knowledge Intelligence (`backend/v3/rag_knowledge.py`)

**Fecha:** 2026-12-04  
**Rama / Repositorio objetivo:** `xrp-trading-bot-exp` (`v3.0-unified`)  
**Reutilización de auditorías previas (`00–105`):** [`36_TRADING_KNOWLEDGE_BASE.md`](36_TRADING_KNOWLEDGE_BASE.md), [`37_RAG_KNOWLEDGE_ARCHITECTURE.md`](37_RAG_KNOWLEDGE_ARCHITECTURE.md), [`11_AUDITORIA_RAG.md`](11_AUDITORIA_RAG.md).

---

## 1. Objetivo y Alcance

Consolidar en `backend/v3/rag_knowledge.py` el motor `RAGKnowledgeIntelligence` como repositorio **offline e independiente** de conocimiento técnico verificable, estrictamente separado de la memoria episódica operativa (`RAGMemoryEngine` en `backend/intelligence/rag_memory.py` y `OperationalExperienceRecord`).

---

## 2. Arquitectura Implementada (`RAGKnowledgeIntelligence`)

1. **Catálogo Curado con Trazabilidad Explícita:**
   - Precarga 6 fichas metodológicas (`LDP18` López de Prado, `CHA13` Chan, `KAU13` Kaufman, `CLE13` Clenow, `CAR15` Carver, `MUR99` Murphy).
   - Cada entrada declara `access_scope="public_methodology_summary"` y `source_note` explícita indicando que corresponde a **resúmenes metodológicos públicos y fórmulas estándar** (sin afirmar lectura completa de libros no presentes localmente).
2. **Separación Estricta Conocimiento vs Experiencia:**
   - `_knowledge_entries` (reglas verificables e hipótesis) y `_experience_records` (resultados operativos reales por `symbol`, `engine`, `regime`, `trading_mode`) residen en compartimentos separados.
   - `compare_knowledge_vs_experience()` expone ambos lados para análisis offline (`strictly_separated=True`) sin contaminar métricas empíricas ni scores en vivo.
3. **Búsqueda por Tags, Conceptos y Metadatos:**
   - `search(query, tags, concepts, market, regime, engine, top_k)` filtra por compatibilidad de mercado/régimen/motor y puntúa coincidencia textual + boost por tags/conceptos y `evidence_tier`, devolviendo citas estructuradas `[source_id | entry_id | access_scope | vX.Y.Z]`.
4. **Versionado y Rollback:**
   - `register_knowledge()`, `create_snapshot()` con `content_sha256`, `list_versions()` y `rollback_snapshot()`.
5. **Generación de Hipótesis sin Autoridad de Órdenes:**
   - `generate_hypothesis()` emite `HypothesisProposal` con `requires_oos_validation=True`, `has_order_authority=False` y `execution_allowed=False`.
   - `can_execute_orders()` retorna `False` y `authorize_order()` lanza `PermissionError`. El módulo no importa `MetaTrader5` ni `backend.execution`.

---

## 3. Verificación (`pytest`)

Validado en `tests/test_v3_rag_knowledge.py` (`..\xrp-trading-bot\.venv\Scripts\python.exe -m pytest tests/test_v3_rag_knowledge.py -v`): **7/7 pruebas en verde**, cubriendo catálogo de 6 autores, aislamiento de experiencia operativa, búsqueda por tags/conceptos, snapshots/rollback, generación de hipótesis sin autoridad de órdenes y ausencia de imports de ejecución.
