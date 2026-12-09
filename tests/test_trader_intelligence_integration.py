import pytest
from unittest.mock import MagicMock
from backend.intelligence.rag_memory import RAGMemoryEngine
from backend.risk.setup_circuit_breaker import SetupCircuitBreaker


def test_rag_and_circuit_breaker_workflow(tmp_path):
    # Simular ciclo de trading:
    # 1. Setup perdedor recurrente en Oro
    rag = RAGMemoryEngine(storage_path=tmp_path / "rag.json", min_samples=3, k_neighbors=10)
    breaker = SetupCircuitBreaker()

    vec = [0.1, 0.2, 0.3, 0.4, 0.5]
    symbol = "XAUUSDm"
    setup = "gold_ema_pullback_short"
    direction = "SHORT"

    # Inicialmente el setup no está bloqueado ni tiene RAG alerta
    blocked, _ = breaker.is_blocked(symbol, setup, direction)
    assert blocked is False

    # Registramos 3 pérdidas consecutivas en ambos sistemas
    for _ in range(3):
        rag.record_trade_outcome(symbol, direction, setup, vec, pnl_usd=-2.80)
        breaker.record_outcome(symbol, setup, direction, won=False, pnl_usd=-2.80)

    # 1. RAG debe emitir ALERTA TRAMPA y delta <= -12.0
    insight = rag.query_similarity(symbol, direction, vec, setup=setup)
    assert insight.samples_found >= 3
    assert insight.confidence_delta <= -12.0
    assert "ALERTA TRAMPA" in insight.reason

    # 2. Circuit Breaker debe tenerlo bloqueado
    blocked, reason = breaker.is_blocked(symbol, setup, direction)
    assert blocked is True
    assert "3 pérdidas consecutivas" in reason
