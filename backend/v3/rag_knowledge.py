"""V3 RAG Knowledge Intelligence & Offline Continuous Learning Pipeline.

Compatibility shim: la implementación vive en `rag_knowledge_models`,
`rag_knowledge_engine` y `rag_knowledge_pipeline`.

Reglas de diseño e invariantes de seguridad:
1. Separación estricta entre conocimiento técnico verificable (`KnowledgeEntry`)
   y experiencia operativa del bot (`OperationalExperienceRecord`).
2. Las referencias bibliográficas (López de Prado, Chan, Kaufman, Clenow,
   Carver, Murphy) se documentan mediante resúmenes metodológicos públicos y
   fórmulas estándar; nunca se afirma lectura completa de libros no presentes.
3. `RAGKnowledgeIntelligence` tiene CERO autoridad de ejecución de órdenes.
4. `ContinuousLearningPipeline` es estrictamente offline: consolida parciales,
   detecta drift (PSI/AUC), registra candidatos, versiona y soporta rollback,
   pero NUNCA autoedita parámetros ni promueve modelos automáticamente.
"""
from __future__ import annotations

from backend.v3.rag_knowledge_engine import RAGKnowledgeIntelligence
from backend.v3.rag_knowledge_models import (
    HypothesisProposal,
    KnowledgeCitation,
    KnowledgeEntry,
    KnowledgeSearchResult,
    OperationalExperienceRecord,
)
from backend.v3.rag_knowledge_pipeline import (
    ConsolidatedTrade,
    ContinuousLearningPipeline,
    DriftReport,
    ModelCandidate,
    compute_psi,
    compute_roc_auc,
)

__all__ = [
    "ConsolidatedTrade",
    "ContinuousLearningPipeline",
    "DriftReport",
    "HypothesisProposal",
    "KnowledgeCitation",
    "KnowledgeEntry",
    "KnowledgeSearchResult",
    "ModelCandidate",
    "OperationalExperienceRecord",
    "RAGKnowledgeIntelligence",
    "compute_psi",
    "compute_roc_auc",
]
