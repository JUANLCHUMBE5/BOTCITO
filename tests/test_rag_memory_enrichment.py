from __future__ import annotations

from pathlib import Path
from backend.intelligence.rag_memory import RAGMemoryEngine


def test_rag_memory_stores_and_preserves_trade_metrics(tmp_path: Path) -> None:
    store = RAGMemoryEngine(storage_path=str(tmp_path / "rag.json"))
    store.record_trade_outcome(
        symbol="XAUUSDm",
        direction="LONG",
        setup="zone_bos_retest_m15_long",
        feature_vector=[1.0, 0.5, 0.2, 0.8],
        pnl_usd=46.21,
        risk_usd=4.22,
        session="NY_US_SESSION",
        regime="STRONG_TREND_BULLISH",
        trade_metrics={
            "mae_price": 4.221,
            "mae_usd": 4.22,
            "mae_r": 1.0,
            "mfe_price": 49.98,
            "mfe_usd": 49.98,
            "mfe_r": 11.84,
            "duration_minutes": 139.7,
            "break_even_activated": True,
            "trailing_activated": True,
            "close_reason": "TP",
        },
    )
    assert len(store.memory) == 1
    entry = store.memory[0]
    assert entry.trade_metrics is not None
    assert entry.trade_metrics["mae_usd"] == 4.22
    assert entry.trade_metrics["mfe_usd"] == 49.98
    assert entry.trade_metrics["duration_minutes"] == 139.7
    assert entry.trade_metrics["trailing_activated"] is True

    reloaded = RAGMemoryEngine(storage_path=str(tmp_path / "rag.json"))
    assert len(reloaded.memory) == 1
    assert reloaded.memory[0].trade_metrics["close_reason"] == "TP"
