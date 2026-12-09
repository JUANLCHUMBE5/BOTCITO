"""V3 RAG Knowledge Intelligence & Offline Continuous Learning Pipeline.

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

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import math
import re
from typing import Any, Iterable, Sequence
import uuid


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _tokenize(text: str) -> set[str]:
    return {tok for tok in re.findall(r"[a-z0-9_]+", (text or "").lower()) if len(tok) >= 2}


def _sha256_payload(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------------------
# Dataclasses: RAG Knowledge Intelligence
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class KnowledgeEntry:
    """Unidad de conocimiento técnico verificable (separada de experiencia operativa)."""

    entry_id: str
    source_id: str
    author: str
    title: str
    year: int
    identifier: str
    access_scope: str  # "public_methodology_summary" | "internal_verified_audit" | "oos_validated_report"
    evidence_tier: str  # "peer_reviewed_methodology" | "internal_verified_audit" | "oos_validated"
    concepts: tuple[str, ...]
    tags: tuple[str, ...]
    markets: tuple[str, ...]
    regimes: tuple[str, ...]
    engines: tuple[str, ...]
    summary: str
    falsifiable_rule: str
    version: str = "1.0.0"
    source_note: str = (
        "Resumen metodológico público y fórmulas estándar; "
        "no implica lectura completa de libro ni PDF local."
    )
    created_at: str = field(default_factory=_utc_now_iso)

    def citation(self) -> "KnowledgeCitation":
        return KnowledgeCitation(
            source_id=self.source_id,
            entry_id=self.entry_id,
            author=self.author,
            title=self.title,
            access_scope=self.access_scope,
            evidence_tier=self.evidence_tier,
            version=self.version,
            formatted=f"[{self.source_id} | {self.entry_id} | {self.access_scope} | v{self.version}]",
        )


@dataclass(frozen=True)
class KnowledgeCitation:
    source_id: str
    entry_id: str
    author: str
    title: str
    access_scope: str
    evidence_tier: str
    version: str
    formatted: str


@dataclass(frozen=True)
class OperationalExperienceRecord:
    """Registro operativo aislado (nunca mezclado en el índice de conocimiento teórico)."""

    record_id: str
    symbol: str
    engine: str
    regime: str
    trading_mode: str
    pnl_r: float
    won: bool
    note: str
    timestamp: str = field(default_factory=_utc_now_iso)


@dataclass(frozen=True)
class KnowledgeSearchResult:
    entry: KnowledgeEntry
    score: float
    matched_tags: tuple[str, ...]
    matched_concepts: tuple[str, ...]
    citation: KnowledgeCitation
    access_disclaimer: str
    has_order_authority: bool = False


@dataclass(frozen=True)
class HypothesisProposal:
    """Hipótesis cuantificable y falsable generada offline (sin autoridad de órdenes)."""

    hypothesis_id: str
    market: str
    regime: str
    engine: str
    condition: str
    target_metric_oos: str
    refutation_criteria: str
    citations: tuple[KnowledgeCitation, ...]
    requires_oos_validation: bool = True
    has_order_authority: bool = False
    execution_allowed: bool = False
    created_at: str = field(default_factory=_utc_now_iso)


def _default_literature_catalog() -> list[KnowledgeEntry]:
    """Catálogo inicial curado con fuentes verificables y alcance explícito."""
    return [
        KnowledgeEntry(
            entry_id="LDP18_META_TRIPLE_BARRIER",
            source_id="LDP18",
            author="Marcos López de Prado",
            title="Advances in Financial Machine Learning",
            year=2018,
            identifier="ISBN 978-1-119-48208-6",
            access_scope="public_methodology_summary",
            evidence_tier="peer_reviewed_methodology",
            concepts=(
                "triple_barrier",
                "meta_labeling",
                "purged_cv",
                "embargo",
                "deflated_sharpe_ratio",
                "fracdiff",
            ),
            tags=("ml", "validation", "overfitting", "labeling", "sizing", "dsr"),
            markets=("ALL", "USTECm", "XAUUSDm", "EURUSDm", "EURJPYm", "US500m", "US30m"),
            regimes=("TREND", "COMPRESSION", "CHOP", "ALL"),
            engines=("trend_following", "momentum_breakout", "trend_reversal", "meta_filter"),
            summary=(
                "Separa la dirección de la señal primaria del modelo secundario de meta-labeling "
                "(decidir si tomar la operación y su tamaño). Exige Purged & Embargoed K-Fold CV "
                "para evitar fuga temporal, Triple Barrier Method para salidas simétricas/asimétricas "
                "y Deflated Sharpe Ratio (DSR) para penalizar múltiples pruebas."
            ),
            falsifiable_rule=(
                "Meta-labeling + Purged CV con embargo >= 90 barras debe mejorar Profit Factor OOS "
                "en >= +0.15 y mantener DSR > 0.50 frente a tomar todas las señales."
            ),
        ),
        KnowledgeEntry(
            entry_id="CHA13_REGIME_TESTS",
            source_id="CHA13",
            author="Ernest P. Chan",
            title="Algorithmic Trading: Winning Strategies and Their Rationale",
            year=2013,
            identifier="ISBN 978-1-118-46014-6",
            access_scope="public_methodology_summary",
            evidence_tier="peer_reviewed_methodology",
            concepts=(
                "hurst_exponent",
                "variance_ratio",
                "adf_stationarity",
                "mean_reversion",
                "momentum_regime",
                "lookahead_bias_prevention",
            ),
            tags=("regime", "mean_reversion", "momentum", "stationarity", "backtesting"),
            markets=("ALL", "EURUSDm", "USTECm", "US30m", "XAUUSDm"),
            regimes=("CHOP", "RANGE", "TREND"),
            engines=("trend_reversal", "trend_following"),
            summary=(
                "Distingue regímenes de tendencia vs reversión a la media mediante pruebas "
                "estadísticas (Hurst exponent, Variance Ratio, Augmented Dickey-Fuller) y exige "
                "backtesting estricto libre de look-ahead y sesgo de supervivencia."
            ),
            falsifiable_rule=(
                "Las estrategias de reversión solo operan cuando el régimen no es tendencial "
                "(ADX_H1 < 25 o estacionariedad local); en régimen tendencial deben vetarse."
            ),
        ),
        KnowledgeEntry(
            entry_id="KAU13_EFFICIENCY_STOPS",
            source_id="KAU13",
            author="Perry J. Kaufman",
            title="Trading Systems and Methods",
            year=2013,
            identifier="ISBN 978-1-118-04356-1",
            access_scope="public_methodology_summary",
            evidence_tier="peer_reviewed_methodology",
            concepts=(
                "kaufman_efficiency_ratio",
                "kama",
                "noise_filter",
                "atr_stops",
                "chandelier_exit",
                "compression_expansion",
            ),
            tags=("efficiency_ratio", "noise", "volatility", "stops", "atr", "breakout"),
            markets=("ALL", "USTECm", "XAUUSDm", "EURJPYm"),
            regimes=("TREND", "COMPRESSION"),
            engines=("trend_following", "momentum_breakout"),
            summary=(
                "Define el Efficiency Ratio (ER) para medir relación señal/ruido de la tendencia, "
                "medias adaptativas (KAMA) y diseño objetivo de stops basados en ATR / Chandelier "
                "para evitar salidas prematuras por ruido intradía."
            ),
            falsifiable_rule=(
                "Filtrar continuaciones con Kaufman ER(10)_H1 >= 0.30 y reemplazar BE ultra-ajustado "
                "por Chandelier/ATR amplia la razón AvgW/|AvgL| OOS."
            ),
        ),
        KnowledgeEntry(
            entry_id="CLE13_TREND_RUNNERS",
            source_id="CLE13",
            author="Andreas F. Clenow",
            title="Following the Trend: Diversified Managed Futures Trading",
            year=2013,
            identifier="ISBN 978-1-118-41085-1",
            access_scope="public_methodology_summary",
            evidence_tier="peer_reviewed_methodology",
            concepts=(
                "trend_following",
                "atr_parity_sizing",
                "right_tail_payoff",
                "low_winrate_high_payoff",
                "no_premature_breakeven",
            ),
            tags=("trend_following", "runners", "payoff", "sizing", "atr_parity"),
            markets=("ALL", "USTECm", "EURJPYm", "XAUUSDm"),
            regimes=("TREND",),
            engines=("trend_following",),
            summary=(
                "Propone reglas parsimoniosas de seguimiento de tendencia con dimensionamiento "
                "inverso a la volatilidad (ATR parity), aceptando Win Rates de 35-45% compensados "
                "por colas derechas largas (AvgW >> |AvgL|)."
            ),
            falsifiable_rule=(
                "Evitar breakeven prematuro antes de +1.2R y permitir runners eleva el porcentaje "
                "de ganadores >= 2.5R manteniendo Expectancy OOS >= +0.15R."
            ),
        ),
        KnowledgeEntry(
            entry_id="CAR15_VOL_TARGET_IDM",
            source_id="CAR15",
            author="Robert Carver",
            title="Systematic Trading",
            year=2015,
            identifier="ISBN 978-0-857-19445-9",
            access_scope="public_methodology_summary",
            evidence_tier="peer_reviewed_methodology",
            concepts=(
                "volatility_targeting",
                "forecast_scaling",
                "idm_diversification",
                "correlation_cluster_cap",
                "handcrafting_anti_overfit",
            ),
            tags=("risk", "portfolio", "correlation", "volatility_targeting", "sizing", "idm"),
            markets=("ALL", "USTECm", "US500m", "US30m", "XAUUSDm", "EURUSDm", "EURJPYm"),
            regimes=("ALL", "TREND", "COMPRESSION", "CHOP"),
            engines=("portfolio_risk", "adaptive_capital", "trend_following"),
            summary=(
                "Estandariza Volatility Targeting, Forecast Scaling, Instrument Diversification "
                "Multiplier (IDM) y control estricto de clústeres correlacionados con aversión al "
                "sobreajuste (handcrafting de pesos)."
            ),
            falsifiable_rule=(
                "Agrupar USTECm+US500m+US30m bajo un tope de clúster correlacionado y normalizar "
                "riesgo por volatilidad reduce MaxDD OOS >= 20% sin degradar Sharpe."
            ),
        ),
        KnowledgeEntry(
            entry_id="MUR99_MTF_STRUCTURE",
            source_id="MUR99",
            author="John J. Murphy",
            title="Technical Analysis of the Financial Markets",
            year=1999,
            identifier="ISBN 978-0-735-20066-1",
            access_scope="public_methodology_summary",
            evidence_tier="peer_reviewed_methodology",
            concepts=(
                "multi_timeframe_hierarchy",
                "htf_bias",
                "breakout_volume_confirmation",
                "momentum_divergence",
                "support_resistance_liquidity",
            ),
            tags=("mtf", "htf_bias", "breakout", "structure", "support_resistance"),
            markets=("ALL", "USTECm", "EURUSDm", "EURJPYm", "XAUUSDm"),
            regimes=("TREND", "COMPRESSION", "RANGE"),
            engines=("trend_following", "momentum_breakout", "trend_reversal"),
            summary=(
                "Establece la jerarquía multitemporal (el timeframe mayor HTF domina al menor LTF), "
                "la confirmación de rupturas mediante expansión y la validez de soportes, resistencias "
                "y divergencias de momentum."
            ),
            falsifiable_rule=(
                "Exigir alineación HTF (H1/H4) antes de disparar entradas M5/M15 elimina pérdidas "
                "sistemáticas contratendencia observadas en índices y oro."
            ),
        ),
    ]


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


ALLOWED_CLOSE_REASONS = frozenset(
    {
        "mt5_stop_loss",
        "mt5_take_profit",
        "trailing_stop",
        "breakeven_stop",
        "structure_exit",
        "profit_lock",
        "manual_close",
    }
)


@dataclass(frozen=True)
class ConsolidatedTrade:
    position_id: str
    symbol: str
    direction: str
    trading_mode: str
    legs_count: int
    total_volume: float
    gross_pnl_usd: float
    net_pnl_usd: float
    risk_usd: float
    pnl_r: float | None
    close_reasons: tuple[str, ...]
    quarantined: bool
    quarantine_reason: str = ""


@dataclass(frozen=True)
class DriftReport:
    psi: float
    psi_status: str  # "STABLE" | "WARNING" | "DRIFT_ALERT"
    baseline_auc: float | None
    current_auc: float | None
    auc_drop: float | None
    auc_status: str  # "NOT_EVALUATED" | "STABLE" | "CONCEPT_DRIFT"
    overall_status: str  # "STABLE" | "WARNING" | "DRIFT_ALERT"
    recommended_action: str
    auto_applied: bool = False


@dataclass(frozen=True)
class ModelCandidate:
    candidate_id: str
    model_version: str
    metrics: dict[str, float]
    dataset_sha256: str
    status: str  # "PENDING_HUMAN_REVIEW" | "ACTIVE_APPROVED" | "ROLLED_BACK"
    parent_version: str | None = None
    approved_by: str | None = None
    created_at: str = field(default_factory=_utc_now_iso)


def compute_psi(expected: Sequence[float], actual: Sequence[float], *, bins: int = 10) -> float:
    """Calcula Population Stability Index (PSI) usando cuantiles del baseline."""
    if len(expected) < 2 or len(actual) < 2:
        raise ValueError("expected y actual requieren al menos 2 muestras para calcular PSI.")
    exp_sorted = sorted(float(x) for x in expected)
    n_bins = max(2, int(bins))

    edges: list[float] = []
    for i in range(1, n_bins):
        idx = min(len(exp_sorted) - 1, int(round(i * (len(exp_sorted) - 1) / n_bins)))
        edges.append(exp_sorted[idx])
    # Deduplicate non-increasing edges
    unique_edges = sorted(set(edges))
    if not unique_edges:
        return 0.0

    def _hist(values: Sequence[float]) -> list[float]:
        counts = [0] * (len(unique_edges) + 1)
        for v in values:
            fv = float(v)
            placed = False
            for idx, edge in enumerate(unique_edges):
                if fv <= edge:
                    counts[idx] += 1
                    placed = True
                    break
            if not placed:
                counts[-1] += 1
        total = max(1, len(values))
        eps = 1e-6
        return [max(eps, c / total) for c in counts]

    p_exp = _hist(expected)
    p_act = _hist(actual)
    psi = sum((a - e) * math.log(a / e) for e, a in zip(p_exp, p_act))
    return round(float(psi), 6)


def compute_roc_auc(y_true: Sequence[int], y_score: Sequence[float]) -> float:
    """Calcula ROC-AUC exacto por rangos promedio (Mann-Whitney U) sin dependencias externas."""
    if len(y_true) != len(y_score) or not y_true:
        raise ValueError("y_true e y_score deben tener la misma longitud > 0.")
    positives = sum(1 for y in y_true if int(y) == 1)
    negatives = len(y_true) - positives
    if positives == 0 or negatives == 0:
        raise ValueError("Se requieren clases positiva y negativa para calcular ROC-AUC.")

    paired = sorted(zip((float(s) for s in y_score), (int(y) for y in y_true)), key=lambda x: x[0])
    # Assign average ranks for ties (1-indexed)
    ranks = [0.0] * len(paired)
    i = 0
    while i < len(paired):
        j = i
        while j + 1 < len(paired) and paired[j + 1][0] == paired[i][0]:
            j += 1
        avg_rank = (i + 1 + j + 1) / 2.0
        for k in range(i, j + 1):
            ranks[k] = avg_rank
        i = j + 1

    sum_pos_ranks = sum(rank for rank, (_, y) in zip(ranks, paired) if y == 1)
    auc = (sum_pos_ranks - positives * (positives + 1) / 2.0) / (positives * negatives)
    return round(float(auc), 6)


class ContinuousLearningPipeline:
    """Pipeline estrictamente offline de consolidación, drift, versionado y rollback.

    Invariantes:
    - `offline_only` es siempre `True`.
    - `auto_edit_params` es siempre `False`.
    - `auto_promote_models` es siempre `False`.
    """

    offline_only: bool = True
    auto_edit_params: bool = False
    auto_promote_models: bool = False

    def __init__(
        self,
        *,
        initial_version: str = "v3.0-baseline",
        psi_warning_threshold: float = 0.10,
        psi_alert_threshold: float = 0.25,
        auc_drop_threshold: float = 0.05,
        min_auc_threshold: float = 0.52,
    ) -> None:
        self.psi_warning_threshold = float(psi_warning_threshold)
        self.psi_alert_threshold = float(psi_alert_threshold)
        self.auc_drop_threshold = float(auc_drop_threshold)
        self.min_auc_threshold = float(min_auc_threshold)

        self._active_version: str = initial_version
        self._version_history: list[str] = [initial_version]
        self._candidates: dict[str, ModelCandidate] = {}
        self._version_to_candidate: dict[str, str] = {}
        self._audit_trail: list[dict[str, Any]] = [
            {
                "event": "PIPELINE_INIT",
                "active_version": initial_version,
                "offline_only": True,
                "auto_edit_params": False,
                "auto_promote_models": False,
                "timestamp": _utc_now_iso(),
            }
        ]

    @property
    def active_version(self) -> str:
        return self._active_version

    def consolidate_partials(self, legs: Iterable[dict[str, Any]]) -> list[ConsolidatedTrade]:
        """Consolida cierres parciales por `position_id` y aplica cuarentena de higiene."""
        grouped: dict[str, list[dict[str, Any]]] = {}
        for leg in legs:
            pos_id = str(leg.get("position_id") or "").strip()
            if not pos_id:
                raise ValueError("Cada ejecución requiere 'position_id' no vacío para consolidar parciales.")
            grouped.setdefault(pos_id, []).append(dict(leg))

        consolidated: list[ConsolidatedTrade] = []
        for pos_id, items in grouped.items():
            symbol = str(items[0].get("symbol") or "")
            direction = str(items[0].get("direction") or "")
            modes = {str(x.get("trading_mode") or "unknown") for x in items}
            trading_mode = next(iter(modes)) if len(modes) == 1 else "MIXED_ERROR"

            total_volume = round(sum(float(x.get("volume") or 0.0) for x in items), 6)
            gross_pnl = round(sum(float(x.get("pnl_usd") or 0.0) for x in items), 6)
            costs = sum(float(x.get("commission_usd") or 0.0) + float(x.get("swap_usd") or 0.0) for x in items)
            net_pnl = round(gross_pnl + costs, 6)
            risk_usd = max((float(x.get("risk_usd") or 0.0) for x in items), default=0.0)
            close_reasons = tuple(str(x.get("close_reason") or "unknown") for x in items)

            quarantine_reasons: list[str] = []
            if len(modes) > 1:
                quarantine_reasons.append("mixed_trading_mode")
            if risk_usd <= 0.0:
                quarantine_reasons.append("invalid_risk_usd")
            elif abs(net_pnl) > 5.0 * risk_usd:
                quarantine_reasons.append("outlier_pnl_gt_5r")
            if any(r not in ALLOWED_CLOSE_REASONS for r in close_reasons):
                quarantine_reasons.append("disallowed_close_reason")

            quarantined = bool(quarantine_reasons)
            pnl_r = round(net_pnl / risk_usd, 4) if risk_usd > 0.0 else None

            consolidated.append(
                ConsolidatedTrade(
                    position_id=pos_id,
                    symbol=symbol,
                    direction=direction,
                    trading_mode=trading_mode,
                    legs_count=len(items),
                    total_volume=total_volume,
                    gross_pnl_usd=gross_pnl,
                    net_pnl_usd=net_pnl,
                    risk_usd=round(risk_usd, 6),
                    pnl_r=pnl_r,
                    close_reasons=close_reasons,
                    quarantined=quarantined,
                    quarantine_reason=",".join(quarantine_reasons),
                )
            )

        self._audit_trail.append(
            {
                "event": "CONSOLIDATE_PARTIALS",
                "positions": len(consolidated),
                "quarantined": sum(1 for c in consolidated if c.quarantined),
                "timestamp": _utc_now_iso(),
            }
        )
        return consolidated

    def detect_drift(
        self,
        expected_scores: Sequence[float],
        actual_scores: Sequence[float],
        *,
        y_true: Sequence[int] | None = None,
        y_score: Sequence[float] | None = None,
        baseline_auc: float | None = None,
        bins: int = 10,
    ) -> DriftReport:
        """Detecta drift estadístico (PSI) y de concepto (AUC) en modo solo-lectura offline."""
        psi = compute_psi(expected_scores, actual_scores, bins=bins)
        if psi > self.psi_alert_threshold:
            psi_status = "DRIFT_ALERT"
        elif psi >= self.psi_warning_threshold:
            psi_status = "WARNING"
        else:
            psi_status = "STABLE"

        current_auc: float | None = None
        auc_drop: float | None = None
        auc_status = "NOT_EVALUATED"
        if y_true is not None and y_score is not None:
            current_auc = compute_roc_auc(y_true, y_score)
            if baseline_auc is not None:
                auc_drop = round(float(baseline_auc) - current_auc, 6)
            if current_auc < self.min_auc_threshold or (
                auc_drop is not None and auc_drop >= self.auc_drop_threshold
            ):
                auc_status = "CONCEPT_DRIFT"
            else:
                auc_status = "STABLE"

        if psi_status == "DRIFT_ALERT" or auc_status == "CONCEPT_DRIFT":
            overall_status = "DRIFT_ALERT"
            recommended_action = (
                "OPEN_OFFLINE_RETRAIN_TICKET_AND_EVALUATE_FAIL_OPEN "
                "(no auto-edit, no auto-promote)"
            )
        elif psi_status == "WARNING":
            overall_status = "WARNING"
            recommended_action = "MONITOR_OFFLINE_NEXT_WINDOW"
        else:
            overall_status = "STABLE"
            recommended_action = "NO_ACTION"

        report = DriftReport(
            psi=psi,
            psi_status=psi_status,
            baseline_auc=baseline_auc,
            current_auc=current_auc,
            auc_drop=auc_drop,
            auc_status=auc_status,
            overall_status=overall_status,
            recommended_action=recommended_action,
            auto_applied=False,
        )
        self._audit_trail.append(
            {
                "event": "DRIFT_CHECK",
                "psi": psi,
                "psi_status": psi_status,
                "current_auc": current_auc,
                "auc_status": auc_status,
                "overall_status": overall_status,
                "timestamp": _utc_now_iso(),
            }
        )
        return report

    def register_candidate(
        self,
        *,
        candidate_id: str,
        model_version: str,
        metrics: dict[str, float],
        dataset_sha256: str,
        parent_version: str | None = None,
    ) -> ModelCandidate:
        if candidate_id in self._candidates:
            raise ValueError(f"Candidato '{candidate_id}' ya registrado.")
        candidate = ModelCandidate(
            candidate_id=candidate_id,
            model_version=model_version,
            metrics=dict(metrics),
            dataset_sha256=dataset_sha256,
            status="PENDING_HUMAN_REVIEW",
            parent_version=parent_version or self._active_version,
        )
        self._candidates[candidate_id] = candidate
        self._version_to_candidate[model_version] = candidate_id
        self._audit_trail.append(
            {
                "event": "CANDIDATE_REGISTERED",
                "candidate_id": candidate_id,
                "model_version": model_version,
                "status": candidate.status,
                "timestamp": _utc_now_iso(),
            }
        )
        return candidate

    def promote_candidate(
        self,
        candidate_id: str,
        *,
        human_approved_by: str | None = None,
        approval_note: str = "",
    ) -> ModelCandidate:
        """Promueve versión en registro offline SOLO con aprobación humana explícita."""
        if not human_approved_by or not str(human_approved_by).strip():
            raise PermissionError(
                "Promoción automática prohibida: se requiere human_approved_by explícito."
            )
        if candidate_id not in self._candidates:
            raise KeyError(f"Candidato '{candidate_id}' no encontrado.")

        prev = self._candidates[candidate_id]
        promoted = ModelCandidate(
            candidate_id=prev.candidate_id,
            model_version=prev.model_version,
            metrics=prev.metrics,
            dataset_sha256=prev.dataset_sha256,
            status="ACTIVE_APPROVED",
            parent_version=prev.parent_version,
            approved_by=str(human_approved_by).strip(),
            created_at=prev.created_at,
        )
        self._candidates[candidate_id] = promoted
        self._active_version = promoted.model_version
        self._version_history.append(promoted.model_version)
        self._audit_trail.append(
            {
                "event": "CANDIDATE_PROMOTED",
                "candidate_id": candidate_id,
                "model_version": promoted.model_version,
                "approved_by": promoted.approved_by,
                "approval_note": approval_note,
                "timestamp": _utc_now_iso(),
            }
        )
        return promoted

    def rollback(self, *, target_version: str | None = None, reason: str = "") -> str:
        """Revierte la versión activa a la anterior o a una versión específica del historial."""
        if target_version is None:
            if len(self._version_history) < 2:
                raise RuntimeError("No existe versión previa para hacer rollback.")
            target = self._version_history[-2]
        else:
            if target_version not in self._version_history:
                raise KeyError(f"Versión '{target_version}' no existe en el historial.")
            target = target_version

        previous_active = self._active_version
        self._active_version = target
        self._version_history.append(target)

        cand_id = self._version_to_candidate.get(previous_active)
        if cand_id and cand_id in self._candidates:
            old_cand = self._candidates[cand_id]
            self._candidates[cand_id] = ModelCandidate(
                candidate_id=old_cand.candidate_id,
                model_version=old_cand.model_version,
                metrics=old_cand.metrics,
                dataset_sha256=old_cand.dataset_sha256,
                status="ROLLED_BACK",
                parent_version=old_cand.parent_version,
                approved_by=old_cand.approved_by,
                created_at=old_cand.created_at,
            )

        self._audit_trail.append(
            {
                "event": "ROLLBACK",
                "from_version": previous_active,
                "to_version": target,
                "reason": reason,
                "timestamp": _utc_now_iso(),
            }
        )
        return target

    def get_candidate(self, candidate_id: str) -> ModelCandidate:
        return self._candidates[candidate_id]

    def get_audit_trail(self) -> list[dict[str, Any]]:
        return list(self._audit_trail)
