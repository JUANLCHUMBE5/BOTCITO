"""Tests for backend/v3/rag_knowledge.py (RAGKnowledgeIntelligence & ContinuousLearningPipeline)."""

from __future__ import annotations

import inspect
import pytest

import backend.v3.rag_knowledge as rag_knowledge_mod
from backend.v3.rag_knowledge import (
    ContinuousLearningPipeline,
    KnowledgeEntry,
    OperationalExperienceRecord,
    RAGKnowledgeIntelligence,
    compute_psi,
    compute_roc_auc,
)


def test_rag_knowledge_catalog_and_source_disclaimers():
    rag = RAGKnowledgeIntelligence()
    assert rag.knowledge_count == 6
    assert rag.can_execute_orders() is False
    assert rag.has_order_authority is False

    results = rag.search(query="meta labeling triple barrier", top_k=6)
    assert len(results) >= 1
    authors = {r.entry.author for r in rag.search(top_k=10)}
    assert {
        "Marcos López de Prado",
        "Ernest P. Chan",
        "Perry J. Kaufman",
        "Andreas F. Clenow",
        "Robert Carver",
        "John J. Murphy",
    }.issubset(authors)

    for res in results:
        assert res.entry.access_scope == "public_methodology_summary"
        assert "libro completo no presente" in res.access_disclaimer.lower()
        assert res.has_order_authority is False
        assert res.citation.formatted.startswith("[")


def test_rag_knowledge_separates_operational_experience_and_forbids_orders():
    rag = RAGKnowledgeIntelligence()
    rag.record_operational_experience(
        OperationalExperienceRecord(
            record_id="EXP_001",
            symbol="USTECm",
            engine="trend_following",
            regime="TREND",
            trading_mode="demo",
            pnl_r=1.85,
            won=True,
            note="London/NY continuation runner",
        )
    )
    assert rag.experience_count == 1
    assert rag.knowledge_count == 6  # Experience never pollutes knowledge store

    comparison = rag.compare_knowledge_vs_experience(market="USTECm", regime="TREND")
    assert comparison["strictly_separated"] is True
    assert comparison["has_order_authority"] is False
    assert comparison["operational_experience_count"] == 1
    assert comparison["operational_experience_avg_r"] == 1.85
    assert comparison["knowledge_count"] >= 1

    with pytest.raises(PermissionError):
        rag.authorize_order(symbol="USTECm", side="BUY", volume=0.01)


def test_rag_knowledge_search_versioning_rollback_and_hypothesis():
    rag = RAGKnowledgeIntelligence(version="1.0.0")
    custom = KnowledgeEntry(
        entry_id="AUDIT_117_TEST",
        source_id="BOTXRP_AUDIT",
        author="BOTXRP Research",
        title="Audit 117 Rule",
        year=2026,
        identifier="research/botxrp_master_audit/117",
        access_scope="internal_verified_audit",
        evidence_tier="internal_verified_audit",
        concepts=("custom_v3_rule",),
        tags=("v3_test", "ustec"),
        markets=("USTECm",),
        regimes=("TREND",),
        engines=("trend_following",),
        summary="Regla interna de prueba para v3.",
        falsifiable_rule="Expectancy OOS >= +0.15R en USTECm.",
    )
    rag.register_knowledge(custom, new_version="1.1.0")
    rag.create_snapshot("1.1.0", note="Added AUDIT_117_TEST")

    hits = rag.search(tags=["v3_test"], concepts=["custom_v3_rule"], market="USTECm")
    assert len(hits) == 1
    assert hits[0].entry.entry_id == "AUDIT_117_TEST"

    hyp = rag.generate_hypothesis(
        market="USTECm",
        regime="TREND",
        engine="trend_following",
        tags=["v3_test"],
    )
    assert hyp.requires_oos_validation is True
    assert hyp.has_order_authority is False
    assert hyp.execution_allowed is False
    assert len(hyp.citations) >= 1

    rag.rollback_snapshot("1.0.0")
    assert rag.version == "1.0.0"
    assert rag.knowledge_count == 6
    assert rag.search(tags=["v3_test"]) == []


def test_rag_knowledge_module_has_no_execution_imports():
    source = inspect.getsource(rag_knowledge_mod)
    assert "MetaTrader5" not in source
    assert "backend.execution" not in source


def test_continuous_learning_consolidate_partials_and_quarantine():
    pipeline = ContinuousLearningPipeline()
    assert pipeline.offline_only is True
    assert pipeline.auto_edit_params is False
    assert pipeline.auto_promote_models is False

    legs = [
        # Valid 2-leg partial close
        {
            "position_id": "POS-100",
            "symbol": "USTECm",
            "direction": "BUY",
            "trading_mode": "demo",
            "volume": 0.01,
            "pnl_usd": 6.0,
            "commission_usd": -0.2,
            "swap_usd": 0.0,
            "risk_usd": 5.0,
            "close_reason": "mt5_take_profit",
        },
        {
            "position_id": "POS-100",
            "symbol": "USTECm",
            "direction": "BUY",
            "trading_mode": "demo",
            "volume": 0.01,
            "pnl_usd": 9.2,
            "commission_usd": -0.2,
            "swap_usd": 0.0,
            "risk_usd": 5.0,
            "close_reason": "trailing_stop",
        },
        # Desync close -> must be quarantined
        {
            "position_id": "POS-200",
            "symbol": "EURUSDm",
            "direction": "SELL",
            "trading_mode": "demo",
            "volume": 0.01,
            "pnl_usd": -4.0,
            "commission_usd": -0.1,
            "swap_usd": 0.0,
            "risk_usd": 5.0,
            "close_reason": "exchange_desync_closed",
        },
        # Outlier > 5R -> must be quarantined
        {
            "position_id": "POS-300",
            "symbol": "XAUUSDm",
            "direction": "BUY",
            "trading_mode": "demo",
            "volume": 0.01,
            "pnl_usd": 40.0,
            "commission_usd": 0.0,
            "swap_usd": 0.0,
            "risk_usd": 5.0,
            "close_reason": "mt5_take_profit",
        },
    ]

    consolidated = {c.position_id: c for c in pipeline.consolidate_partials(legs)}
    pos_100 = consolidated["POS-100"]
    assert pos_100.legs_count == 2
    assert pos_100.total_volume == 0.02
    assert pos_100.net_pnl_usd == 14.8
    assert pos_100.pnl_r == 2.96
    assert pos_100.quarantined is False

    assert consolidated["POS-200"].quarantined is True
    assert "disallowed_close_reason" in consolidated["POS-200"].quarantine_reason
    assert consolidated["POS-300"].quarantined is True
    assert "outlier_pnl_gt_5r" in consolidated["POS-300"].quarantine_reason


def test_continuous_learning_drift_psi_and_auc():
    pipeline = ContinuousLearningPipeline()
    expected = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0] * 10
    stable_report = pipeline.detect_drift(
        expected,
        expected,
        y_true=[0, 0, 1, 1, 0, 1, 0, 1],
        y_score=[0.1, 0.2, 0.8, 0.9, 0.3, 0.85, 0.15, 0.95],
        baseline_auc=0.95,
    )
    assert stable_report.psi == 0.0
    assert stable_report.psi_status == "STABLE"
    assert stable_report.auc_status == "STABLE"
    assert stable_report.overall_status == "STABLE"
    assert stable_report.auto_applied is False

    shifted = [0.95, 0.96, 0.97, 0.98, 0.99] * 20
    drift_report = pipeline.detect_drift(
        expected,
        shifted,
        y_true=[1, 1, 0, 0, 1, 0],
        y_score=[0.1, 0.2, 0.8, 0.9, 0.15, 0.85],
        baseline_auc=0.72,
    )
    assert drift_report.psi > 0.25
    assert drift_report.psi_status == "DRIFT_ALERT"
    assert drift_report.auc_status == "CONCEPT_DRIFT"
    assert drift_report.overall_status == "DRIFT_ALERT"
    assert drift_report.auto_applied is False
    assert compute_psi(expected, expected) == 0.0
    assert compute_roc_auc([0, 1], [0.1, 0.9]) == 1.0


def test_continuous_learning_candidate_human_gate_and_rollback():
    pipeline = ContinuousLearningPipeline(initial_version="v3.0-champ")
    pipeline.register_candidate(
        candidate_id="CAND_01",
        model_version="v3.1-challenger",
        metrics={"expectancy_r": 0.22, "pf": 1.48, "auc": 0.64},
        dataset_sha256="abc123",
    )
    assert pipeline.active_version == "v3.0-champ"

    # Automatic promotion without human_approved_by must fail
    with pytest.raises(PermissionError):
        pipeline.promote_candidate("CAND_01")

    promoted = pipeline.promote_candidate(
        "CAND_01",
        human_approved_by="operator_leonc",
        approval_note="Passed 20-session shadow check",
    )
    assert promoted.status == "ACTIVE_APPROVED"
    assert pipeline.active_version == "v3.1-challenger"

    restored = pipeline.rollback(reason="Canary DD > 8%")
    assert restored == "v3.0-champ"
    assert pipeline.active_version == "v3.0-champ"
    assert pipeline.get_candidate("CAND_01").status == "ROLLED_BACK"
    assert any(e["event"] == "ROLLBACK" for e in pipeline.get_audit_trail())
