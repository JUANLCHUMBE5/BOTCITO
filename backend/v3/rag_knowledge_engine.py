"""Motor RAGKnowledgeIntelligence v3 (búsqueda y citas de conocimiento)."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Sequence
import uuid

from backend.v3.rag_knowledge_models import (
    HypothesisProposal,
    KnowledgeEntry,
    KnowledgeSearchResult,
    OperationalExperienceRecord,
    _default_literature_catalog,
    _sha256_payload,
    _tokenize,
    _utc_now_iso,
)


class RAGKnowledgeIntelligence:
    """Motor independiente de conocimiento técnico verificable (sin autoridad de órdenes)."""

    has_order_authority: bool = False

    def __init__(
        self,
        *,
        version: str = "1.0.0",
        load_default_catalog: bool = True,
    ) -> None:
        self._version = version
        self._knowledge_entries: dict[str, KnowledgeEntry] = {}
        self._experience_records: list[OperationalExperienceRecord] = []
        self._snapshots: dict[str, dict[str, Any]] = {}

        if load_default_catalog:
            for entry in _default_literature_catalog():
                self._knowledge_entries[entry.entry_id] = entry

        self.create_snapshot(self._version, note="Initial catalog snapshot")

    @property
    def version(self) -> str:
        return self._version

    @property
    def knowledge_count(self) -> int:
        return len(self._knowledge_entries)

    @property
    def experience_count(self) -> int:
        return len(self._experience_records)

    def can_execute_orders(self) -> bool:
        return False

    def authorize_order(self, *args: Any, **kwargs: Any) -> None:
        raise PermissionError(
            "RAGKnowledgeIntelligence tiene autoridad de ejecución = False; "
            "prohibido generar o autorizar órdenes."
        )

    def register_knowledge(
        self,
        entry: KnowledgeEntry,
        *,
        new_version: str | None = None,
    ) -> KnowledgeEntry:
        """Registra una entrada verificable en el almacén de conocimiento (nunca en experiencia)."""
        if not entry.source_id or not entry.access_scope:
            raise ValueError("KnowledgeEntry requiere source_id y access_scope explícitos.")
        if new_version:
            self._version = new_version
            entry = KnowledgeEntry(
                **{**asdict(entry), "version": new_version}
            )
        self._knowledge_entries[entry.entry_id] = entry
        return entry

    def record_operational_experience(self, record: OperationalExperienceRecord) -> OperationalExperienceRecord:
        """Registra experiencia operativa en almacenamiento separado del conocimiento técnico."""
        self._experience_records.append(record)
        return record

    def create_snapshot(self, version: str, *, note: str = "") -> dict[str, Any]:
        entries_dump = [asdict(e) for e in self._knowledge_entries.values()]
        snapshot = {
            "version": version,
            "created_at": _utc_now_iso(),
            "note": note,
            "entry_count": len(entries_dump),
            "content_sha256": _sha256_payload(entries_dump),
            "entries": entries_dump,
        }
        self._snapshots[version] = snapshot
        self._version = version
        return snapshot

    def list_versions(self) -> list[str]:
        return list(self._snapshots.keys())

    def rollback_snapshot(self, target_version: str) -> dict[str, Any]:
        if target_version not in self._snapshots:
            raise KeyError(f"Versión de conocimiento '{target_version}' no encontrada.")
        snap = self._snapshots[target_version]
        restored: dict[str, KnowledgeEntry] = {}
        for item in snap["entries"]:
            restored[item["entry_id"]] = KnowledgeEntry(
                entry_id=item["entry_id"],
                source_id=item["source_id"],
                author=item["author"],
                title=item["title"],
                year=int(item["year"]),
                identifier=item["identifier"],
                access_scope=item["access_scope"],
                evidence_tier=item["evidence_tier"],
                concepts=tuple(item["concepts"]),
                tags=tuple(item["tags"]),
                markets=tuple(item["markets"]),
                regimes=tuple(item["regimes"]),
                engines=tuple(item["engines"]),
                summary=item["summary"],
                falsifiable_rule=item["falsifiable_rule"],
                version=item["version"],
                source_note=item["source_note"],
                created_at=item["created_at"],
            )
        self._knowledge_entries = restored
        self._version = target_version
        return snap

    def search(
        self,
        query: str = "",
        *,
        tags: Sequence[str] | None = None,
        concepts: Sequence[str] | None = None,
        market: str | None = None,
        regime: str | None = None,
        engine: str | None = None,
        top_k: int = 5,
    ) -> list[KnowledgeSearchResult]:
        """Busca únicamente en conocimiento técnico verificable por tags/conceptos/metadatos."""
        req_tags = {t.lower() for t in (tags or ())}
        req_concepts = {c.lower() for c in (concepts or ())}
        q_tokens = _tokenize(query)

        results: list[KnowledgeSearchResult] = []
        for entry in self._knowledge_entries.values():
            if market and "ALL" not in entry.markets and market not in entry.markets:
                continue
            if regime and "ALL" not in entry.regimes and regime.upper() not in {r.upper() for r in entry.regimes}:
                continue
            if engine and engine not in entry.engines:
                continue

            entry_tags = {t.lower() for t in entry.tags}
            entry_concepts = {c.lower() for c in entry.concepts}
            matched_tags = tuple(sorted(req_tags & entry_tags))
            matched_concepts = tuple(sorted(req_concepts & entry_concepts))

            if req_tags and not matched_tags and req_concepts and not matched_concepts:
                continue
            if req_tags and not req_tags & entry_tags and not req_concepts:
                continue
            if req_concepts and not req_concepts & entry_concepts and not req_tags:
                continue

            doc_tokens = _tokenize(
                f"{entry.title} {entry.author} {entry.summary} {entry.falsifiable_rule} "
                f"{' '.join(entry.tags)} {' '.join(entry.concepts)}"
            )
            overlap = len(q_tokens & doc_tokens) if q_tokens else 0
            text_score = overlap / max(1, len(q_tokens)) if q_tokens else 0.25
            tag_boost = 0.35 * len(matched_tags)
            concept_boost = 0.45 * len(matched_concepts)
            tier_mult = 1.15 if entry.evidence_tier == "internal_verified_audit" else 1.0
            score = round((text_score + tag_boost + concept_boost) * tier_mult, 4)

            if q_tokens and overlap == 0 and not matched_tags and not matched_concepts:
                continue

            disclaimer = (
                "Fuente documentada mediante resumen metodológico público (libro completo no presente)."
                if entry.access_scope == "public_methodology_summary"
                else f"Fuente verificada ({entry.access_scope})."
            )
            results.append(
                KnowledgeSearchResult(
                    entry=entry,
                    score=score,
                    matched_tags=matched_tags,
                    matched_concepts=matched_concepts,
                    citation=entry.citation(),
                    access_disclaimer=disclaimer,
                    has_order_authority=False,
                )
            )

        results.sort(key=lambda r: r.score, reverse=True)
        return results[: max(1, int(top_k))]

    def compare_knowledge_vs_experience(
        self,
        *,
        market: str,
        regime: str | None = None,
    ) -> dict[str, Any]:
        """Devuelve conocimiento teórico y experiencia operativa en compartimentos separados."""
        knowledge = self.search(market=market, regime=regime, top_k=10)
        experience = [
            rec
            for rec in self._experience_records
            if rec.symbol == market and (regime is None or rec.regime.upper() == regime.upper())
        ]
        return {
            "market": market,
            "regime": regime,
            "knowledge_citations": [item.citation.formatted for item in knowledge],
            "knowledge_count": len(knowledge),
            "operational_experience_count": len(experience),
            "operational_experience_avg_r": (
                round(sum(r.pnl_r for r in experience) / len(experience), 4) if experience else None
            ),
            "strictly_separated": True,
            "has_order_authority": False,
        }

    def generate_hypothesis(
        self,
        *,
        market: str,
        regime: str,
        engine: str = "",
        objective: str = "",
        tags: Sequence[str] | None = None,
        concepts: Sequence[str] | None = None,
    ) -> HypothesisProposal:
        """Genera una hipótesis falsable para backtesting OOS (nunca para ejecución directa)."""
        matches = self.search(
            query=objective,
            tags=tags,
            concepts=concepts,
            market=market,
            regime=regime,
            engine=engine or None,
            top_k=3,
        )
        if not matches:
            matches = self.search(query=objective, market=market, top_k=2)
        if not matches:
            raise ValueError(f"Sin evidencia en RAGKnowledgeIntelligence para {market}/{regime}.")

        citations = tuple(m.citation for m in matches)
        primary = matches[0].entry
        hyp_id = f"HYP_{market}_{regime.upper()}_{uuid.uuid4().hex[:8].upper()}"
        condition = (
            f"[{market} | {regime.upper()} | {engine or primary.engines[0]}] "
            f"Aplicar regla derivada de {primary.source_id}: {primary.falsifiable_rule}"
        )
        return HypothesisProposal(
            hypothesis_id=hyp_id,
            market=market,
            regime=regime.upper(),
            engine=engine or primary.engines[0],
            condition=condition,
            target_metric_oos="Expectancy OOS >= +0.15R, Profit Factor >= 1.30, DSR > 0.50",
            refutation_criteria="Refutar si Expectancy OOS < +0.10R o PF < 1.15 en Purged WFO.",
            citations=citations,
            requires_oos_validation=True,
            has_order_authority=False,
            execution_allowed=False,
        )


# ---------------------------------------------------------------------------
# Dataclasses & Helpers: Offline Continuous Learning Pipeline
# ---------------------------------------------------------------------------

