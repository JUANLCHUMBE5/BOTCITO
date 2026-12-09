import tempfile
from pathlib import Path
import numpy as np
import pytest

from backend.intelligence.rag_memory import RAGMemoryEngine, TradeMemoryEntry


def test_rag_memory_veto_on_losing_patterns():
    with tempfile.TemporaryDirectory() as tmp_dir:
        storage_file = Path(tmp_dir) / "test_rag.json"
        engine = RAGMemoryEngine(storage_path=storage_file, min_samples=3, k_neighbors=10)

        # Base vector
        vec = [1.0, 0.5, 0.2, -0.1, 0.8]

        # Insertar 3 trades perdedores idénticos (winrate 0%)
        for i in range(3):
            engine.record_trade_outcome(
                symbol="XAUUSDm",
                direction="SHORT",
                setup="gold_ema_pullback_short",
                feature_vector=vec,
                pnl_usd=-2.50,
                timestamp=f"2026-09-10T12:0{i}:00Z",
            )

        assert len(engine.memory) == 3

        # Consultar con vector análogo
        insight = engine.query_similarity(
            symbol="XAUUSDm",
            direction="SHORT",
            current_features=vec,
            setup="gold_ema_pullback_short",
        )

        assert insight.available is True
        assert insight.samples_found == 3
        assert insight.win_rate == 0.0
        assert insight.confidence_delta <= -12.0
        assert "ALERTA TRAMPA" in insight.reason


def test_rag_memory_boost_on_winning_patterns():
    with tempfile.TemporaryDirectory() as tmp_dir:
        storage_file = Path(tmp_dir) / "test_rag.json"
        engine = RAGMemoryEngine(storage_path=storage_file, min_samples=3, k_neighbors=10)

        vec = [2.0, 1.5, 0.8, 0.4, 1.2]

        # Insertar 3 trades ganadores (winrate 100%)
        for i in range(3):
            engine.record_trade_outcome(
                symbol="BTCUSDTm",
                direction="SHORT",
                setup="btc_trend_short",
                feature_vector=vec,
                pnl_usd=3.50,
                timestamp=f"2026-09-10T12:0{i}:00Z",
            )

        insight = engine.query_similarity(
            symbol="BTCUSDTm",
            direction="SHORT",
            current_features=vec,
            setup="btc_trend_short",
        )

        assert insight.available is True
        assert insight.samples_found == 3
        assert insight.win_rate == 1.0
        assert insight.confidence_delta >= 6.0
        assert "ganadores" in insight.reason


def test_rag_memory_insufficient_samples():
    with tempfile.TemporaryDirectory() as tmp_dir:
        storage_file = Path(tmp_dir) / "test_rag.json"
        engine = RAGMemoryEngine(storage_path=storage_file, min_samples=3, k_neighbors=10)

        vec = [1.0, 0.0, 0.0]

        # Solo 2 trades (menos de min_samples=3)
        engine.record_trade_outcome("ETHUSDm", "LONG", "breakout", vec, -1.0)
        engine.record_trade_outcome("ETHUSDm", "LONG", "breakout", vec, -1.0)

        insight = engine.query_similarity("ETHUSDm", "LONG", vec, setup="breakout")
        assert insight.samples_found == 2
        assert insight.confidence_delta == 0.0
        assert "muestras insuficientes" in insight.reason


def test_rag_memory_prune_and_normalized_similarity(tmp_path):
    storage_file = tmp_path / "rag_norm.json"
    engine = RAGMemoryEngine(storage_path=storage_file, min_samples=3, k_neighbors=10)

    # Legacy 5-dim entry should be pruned against 10-dim entries
    engine.record_trade_outcome("EURUSDm", "LONG", "legacy", [1.0] * 5, -1.0)
    # 3 entries with large constant scale in col 0 and opposite signs in col 1..2
    base_win = [500.0, 2.0, 2.0, 1.0, 0.5, 0.2, 0.1, 0.0, 0.0, 1.0]
    for idx in range(3):
        vec = list(base_win)
        vec[1] += idx * 0.05
        engine.record_trade_outcome("EURUSDm", "LONG", "forex_htf_trend_pullback_long", vec, 2.5)

    opposite_loss = [500.0, -2.0, -2.0, -1.0, -0.5, -0.2, -0.1, 0.0, 0.0, 1.0]
    for idx in range(3):
        vec = list(opposite_loss)
        vec[1] -= idx * 0.05
        engine.record_trade_outcome("EURUSDm", "LONG", "forex_htf_trend_pullback_long", vec, -1.5)

    removed = engine.prune_incompatible_entries(10)
    assert removed == 1
    assert len(engine.memory) == 6

    # Query matching the winning cluster (and using canonical setup family)
    query = [500.0, 2.05, 2.0, 1.0, 0.5, 0.2, 0.1, 0.0, 0.0, 1.0]
    insight = engine.query_similarity("EURUSDm", "LONG", query, setup="pullback_rejection")
    assert insight.available is True
    assert insight.samples_found >= 3
    assert insight.win_rate == 1.0
    assert insight.confidence_delta > 0.0
