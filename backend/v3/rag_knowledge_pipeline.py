"""Pipeline continuo de aprendizaje offline v3 (drift, versionado, rollback)."""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Iterable, Sequence

from backend.v3.rag_knowledge_models import ALLOWED_CLOSE_REASONS, _utc_now_iso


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
