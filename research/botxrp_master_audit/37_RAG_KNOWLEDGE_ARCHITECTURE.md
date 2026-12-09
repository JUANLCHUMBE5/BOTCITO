# 37. Arquitectura de `RAG Knowledge` Independiente de `RAG Experience` (`37_RAG_KNOWLEDGE_ARCHITECTURE.md`)

> **Alcance:** Diseño técnico de `RAG Knowledge` (conocimiento cuantitativo y documental curado) como sistema **estrictamente separado** de `RAG Experience` (`RAGMemoryEngine` en [`backend/intelligence/rag_memory.py`](../../backend/intelligence/rag_memory.py)), incluyendo ingesta, chunking, embeddings, búsqueda híbrida BM25+vector, metadatos, reranking, citación obligatoria, versionamiento, detección de contradicciones y guardarraíles duros de ejecución.
> **Reutilización de auditorías previas:** [`11_AUDITORIA_RAG.md`](11_AUDITORIA_RAG.md), [`RAG_ABLATION_SNAPSHOT.txt`](RAG_ABLATION_SNAPSHOT.txt) y [`36_TRADING_KNOWLEDGE_BASE.md`](36_TRADING_KNOWLEDGE_BASE.md).

---

## 1. Hallazgos Verificados (Por Qué Separar `RAG Experience` de `RAG Knowledge`)

De [`11_AUDITORIA_RAG.md`](11_AUDITORIA_RAG.md) y [`backend/intelligence/rag_memory.py`](../../backend/intelligence/rag_memory.py):
1. `RAGMemoryEngine` almacena **568 entradas numéricas** (`427` en `59D`, `141` en `69D`) en `data/memory/rag_trade_memory.json` con outcome real (`pnl_usd`, `won`, `pnl_r`, `session`, `regime`).
2. Su función es **memoria episódica cuantitativa** (similitud de estado numérico entre el setup actual y trades históricos cerrados del propio bot), la cual estuvo inoperante en `zone_bos_retest` (`0/68` accionables) por z-score en `69D` y mapeo vacío en `canonical_setup_name()`.
3. Mezclar reglas textuales de libros/auditorías dentro de `rag_trade_memory.json` contaminaría la estadística empírica (`win_rate`, `average_pnl_r`, `effective_samples`) con priors teóricos no ejecutados en Exness.

---

## 2. Hipótesis de Arquitectura Dual

- **H-RAG-1 (Separación de dominios):** Mantener `RAG Experience` (vectores numéricos `14D–24D` de trades propios) y `RAG Knowledge` (corpus documental híbrido `BM25 + Dense` con citas) en almacenes, esquemas y pipelines independientes evita fuga de priors teóricos hacia el score de ejecución en vivo.
- **H-RAG-2 (Recuperación híbrida con metadatos duros):** Combinar filtrado determinista por metadatos `(market, strategy_engine, regime)` + búsqueda híbrida `BM25 + Vector (RRF)` + reranking reduce alucinaciones y recuperaciones fuera de contexto frente a búsqueda vectorial pura.

---

## 3. Diseño Propuesto: `RAG Knowledge` vs `RAG Experience`

| Dimensión | `RAG Experience` (Existente -> v3) | `RAG Knowledge` (Nuevo, Independiente) |
| :--- | :--- | :--- |
| **Propósito** | Medir si un patrón numérico ya funcionó o falló en BOTXRP. | Proveer reglas cuantitativas, hipótesis, vetos de régimen y post-mortems citables. |
| **Unidad almacenada** | `TradeMemoryEntry` (vector `14D–24D`, `pnl_r`, `close_reason`, `mode`). | `KnowledgeChunk` (texto estructurado + metadatos + hash + `source_id`). |
| **Almacenamiento** | `data/memory/rag_trade_memory.json` (o tabla PostgreSQL). | `data/knowledge/index/` (BM25 + índice vectorial + manifiesto SQLite/JSON). |
| **Uso en Runtime** | Solo Shadow (`200+` trades) o ajuste acotado de score (`delta`). | **SOLO OFFLINE / INVESTIGACIÓN / EXPLICABILIDAD.** **Cero acceso a ejecución de órdenes.** |

### 3.1 Pipeline Completo de `RAG Knowledge`

1. **Ingesta y Cuarentena de Fuentes Autorizadas:**
   - **Permitidas:** (a) Fichas metodológicas verificadas de [`36_TRADING_KNOWLEDGE_BASE.md`](36_TRADING_KNOWLEDGE_BASE.md) (`LDP18`, `CHA13`, `KAU13`, `CLE13`, `CAR15`, `MUR99`); (b) Auditorías internas verificadas (`research/botxrp_master_audit/*.md`); (c) Reportes OOS de `Champion-Challenger`.
   - **Prohibidas:** Blogs anónimos, señales de redes sociales, PDFs sin trazabilidad o notas sin distinción entre hecho e hipótesis.
   - Cada documento ingresa con manifiesto: `source_id`, `title`, `author`, `year`, `identifier` (ISBN/DOI/path), `access_scope` (`public_methodology_summary` | `internal_verified_audit`), `sha256`.

2. **Chunking Estructural y Semántico:**
   - Tamaño objetivo: **`300–512` tokens** con **overlap de `64` tokens**.
   - **Regla de integridad:** Corte respetando límites de sección Markdown (`##`, `###`), tablas completas y bloques de fórmula/regla. Nunca partir una condición de veto o una tabla de parámetros a la mitad.
   - Prefijo contextual inyectado en cada chunk: `[source_id | section | market | engine | regime]`.

3. **Embeddings y Espacio Vectorial:**
   - Modelo denso fijo y versionado (ej. `intfloat/multilingual-e5-small` o `BAAI/bge-small-en-v1.5`, `384D`, ejecución local CPU sin dependencia de API externa en runtime).
   - Normalización L2 obligatoria para similitud coseno estable. Si se cambia de modelo de embeddings, **re-indexación completa obligatoria** bajo nueva `embedding_model_id`.

4. **Búsqueda Híbrida (`BM25 + Vector`) con Pre-filtrado de Metadatos:**
   - **Paso 1 (Pre-filtro duro):** Filtrar chunks por metadatos compatibles (`market IN [target_market, "ALL"]`, `engine`, `regime`).
   - **Paso 2 (Dual Retrieval):** Top-30 por `BM25` (captura términos exactos como `ADX_H1 >= 22`, `PDH/PDL`, `USTECm`, `Chandelier`) + Top-30 por `Dense Cosine` (captura semántica como "atrapar cuchillos cayendo").
   - **Paso 3 (Fusión RRF):** Reciprocal Rank Fusion: `score_rrf(d) = 1/(60 + rank_bm25(d)) + 1/(60 + rank_dense(d))`.

5. **Esquema Obligatorio de Metadatos por Chunk:**
   ```json
   {
     "chunk_id": "KAU13_CH04_002",
     "source_id": "KAU13",
     "knowledge_index_version": "1.0.0",
     "market": ["USTECm", "XAUUSDm", "EURJPYm"],
     "asset_family": ["indices", "gold", "forex"],
     "strategy_engine": "trend_following",
     "regime": ["trending", "compression"],
     "timeframe": ["H1", "M15", "M5"],
     "evidence_tier": "peer_reviewed_methodology",
     "polarity": "pro_trend_continuation",
     "created_at": "2026-12-04T00:00:00Z",
     "source_sha256": "<sha256>"
   }
   ```

6. **Reranking y Selección Final:**
   - Sobre el Top-20 fusionado por RRF, aplicar reranker ligero (cross-encoder local `ms-marco-MiniLM-L-6-v2` o reranker heurístico ponderado por `evidence_tier`: `internal_verified_audit = 1.15x`, `oos_validated = 1.20x`, `peer_reviewed_methodology = 1.00x`, `untested_hypothesis = 0.75x`).
   - Entregar **Top-5 chunks** con score normalizado y umbral mínimo de relevancia (`min_rerank_score`). Si `< 2` chunks superan el umbral, responder `"SIN_EVIDENCIA_SUFICIENTE"`.

7. **Citación Obligatoria:**
   - Todo resumen, diagnóstico o propuesta generada desde `RAG Knowledge` debe adjuntar cita estructurada por afirmación:
     `[source_id | chunk_id | evidence_tier | market/regime]`.
   - Cualquier afirmación sin `chunk_id` verificable es rechazada por el validador de salida.

8. **Versionamiento y Reproducibilidad:**
   - Cada snapshot del índice guarda `knowledge_index_version`, `chunking_spec_version`, `embedding_model_id`, lista de `source_sha256` y fecha de build.
   - Permite rollback instantáneo si una nueva ingesta degrada la precisión en consultas de evaluación (*golden queries*).

9. **Detección y Resolución de Contradicciones:**
   - **Detección automática:** Antes de devolver el Top-5, un detector compara `(market, strategy_engine, regime, polarity)` entre los chunks recuperados (ej. `pro_reversal` vs `veto_countertrend` en `USTECm` con `ADX_H1 >= 28`).
   - **Si hay conflicto:** Se etiqueta `CONFLICT_DETECTED` y se resuelve estrictamente por la **Jerarquía de Autoridad de BOTXRP**:
     1. `Hard Risk / Capital Guard` (límites de pérdida, correlación, lote mínimo)
     2. `Evidencia Empírica OOS Verificada de BOTXRP` (ej. `USTECm SHORT PF=0.20`)
     3. `Regla Específica de Motor & Mercado`
     4. `Teoría General de Literatura`

---

## 4. Regla Dura de Seguridad (Hard Guardrail de Ejecución)

> **REGLA INVIOLABLE:**
> **Ningún libro, chunk de `RAG Knowledge` ni LLM puede generar órdenes de trading directamente, modificar `lot_size`, anular vetos de `RiskManager` ni cambiar `trading_mode` (`demo` -> `real`).**

- `RAG Knowledge` **no tiene interfaz hacia `MT5`, `trader.py` ni el router de órdenes**.
- Su único consumidor permitido es la **capa de investigación y orquestación offline**:
  - Proponer hipótesis parametrizadas para backtesting OOS (`Champion-Challenger`).
  - Explicar post-hoc por qué un régimen falló o qué filtro teórico aplica a un mercado.
  - Auditar contradicciones entre reglas propuestas antes de que un humano o `trading-orchestrator` apruebe código determinista en Python.

---

## 5. Implementación Experimental (No Productiva)

1. Construir un prototipo en `research/` (sin tocar `backend/`) ingiriendo `36_TRADING_KNOWLEDGE_BASE.md` y `27`–`30` (~40–60 chunks).
2. Definir **15 Golden Queries** de evaluación (ej. *"¿Cuándo vetar reversión en USTECm?"*, *"¿Por qué falla BE temprano en tendencias 1h–6h+?"*) y medir `Recall@5`, `MRR` y `100%` de cumplimiento de citas y detección de conflictos.
3. Verificar que el módulo no importa ni referencia ningún cliente de ejecución (`mt5`, `trader`, `orders`).

---

## 6. Resultados Reproducibles (Línea Base Relacionada)

- En el dominio hermano `RAG Experience`, [`RAG_ABLATION_SNAPSHOT.txt`](RAG_ABLATION_SNAPSHOT.txt) ya demostró sobre `n=68` que pasar de un espacio ruidoso (`69D` con z-score, `0/68` accionables) a un esquema compacto y alineado (`RAG_v3_24D`) habilita `14/68` consultas accionables y eleva el retorno retenido de `+1.56R` a `+1.72R`.
- Para `RAG Knowledge`, no existen aún métricas de `Recall@5` ejecutadas (pendiente de creación del índice experimental).

---

## 7. Limitaciones y Trabajo Pendiente

- **Limitaciones:**
  1. `RAG Knowledge` depende de la calidad del corpus curado; si el corpus inicial es pequeño, la cobertura fuera de los 6 mercados y 3 motores será limitada.
  2. La detección automática de contradicciones por `polarity` requiere etiquetado consistente durante la ingesta.
- **Trabajo pendiente:**
  1. Implementar el script experimental de ingesta + índice híbrido `BM25 + Dense` en `research/` y correr las 15 *Golden Queries*.
  2. Integrar el manifiesto de versionamiento y validador de citas obligatorias.
  3. Mantener `RAG Experience` (Shadow `200+` trades ZBR) y `RAG Knowledge` (Offline Research) estrictamente desacoplados en el roadmap de arquitectura.
