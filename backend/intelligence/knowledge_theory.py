"""Isolated read-only loader and retriever for the `knowledge_theory` RAG namespace.

Never reads, writes, or mixes with operational `rag_trade_memory.json`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_KNOWLEDGE_PATH = Path("data/memory/knowledge_theory_v1.json")


def load_knowledge_cards(path: Path | str = DEFAULT_KNOWLEDGE_PATH) -> list[dict[str, Any]]:
    """Load all theoretical trader methodology cards from `knowledge_theory_v1.json`."""
    p = Path(path)
    payload = json.loads(p.read_text(encoding="utf-8"))
    if payload.get("namespace") != "knowledge_theory":
        raise ValueError(f"Expected namespace 'knowledge_theory', got {payload.get('namespace')!r}")
    return list(payload.get("cards", []))


def get_card(card_id: str, path: Path | str = DEFAULT_KNOWLEDGE_PATH) -> dict[str, Any] | None:
    """Return a single knowledge card by `id`, or None if not found."""
    for card in load_knowledge_cards(path):
        if card.get("id") == card_id:
            return card
    return None


def query_by_regime_and_timeframe(
    regime: str | None = None,
    timeframe: str | None = None,
    path: Path | str = DEFAULT_KNOWLEDGE_PATH,
) -> list[dict[str, Any]]:
    """Filter knowledge cards deterministically by regime and/or timeframe."""
    reg_norm = regime.upper().strip() if regime else None
    tf_norm = timeframe.upper().strip() if timeframe else None
    results: list[dict[str, Any]] = []
    for card in load_knowledge_cards(path):
        regimes = {str(r).upper() for r in card.get("regimes", [])}
        timeframes = {str(t).upper() for t in card.get("timeframes", [])}
        if reg_norm and "ALL" not in regimes and reg_norm not in regimes:
            continue
        if tf_norm and "ALL" not in timeframes and tf_norm not in timeframes:
            continue
        results.append(card)
    return results
