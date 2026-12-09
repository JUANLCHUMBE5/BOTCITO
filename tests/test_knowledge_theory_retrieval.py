from backend.intelligence.knowledge_theory import (
    get_card,
    load_knowledge_cards,
    query_by_regime_and_timeframe,
)

REQUIRED_FIELDS = {
    "id",
    "author",
    "source_url",
    "evidence_date",
    "timeframes",
    "regimes",
    "buy_conditions",
    "sell_conditions",
    "confirmations",
    "invalidation",
    "exit_management",
    "no_trade_conditions",
    "author_original_rules",
    "interpretations",
    "botxrp_adaptations",
}


def test_all_12_cards_loaded_with_required_fields():
    cards = load_knowledge_cards()
    assert len(cards) >= 12
    for card in cards:
        assert REQUIRED_FIELDS.issubset(card.keys())
        assert str(card["source_url"]).startswith("https://")
        assert len(card["author_original_rules"]) >= 1
        assert len(card["interpretations"]) >= 1
        assert len(card["botxrp_adaptations"]) >= 1


def test_query_by_regime_and_timeframe_deterministic():
    chop_cards = query_by_regime_and_timeframe(regime="NOISY_CHOP", timeframe="M15")
    ids = {c["id"] for c in chop_cards}
    assert "perry_kaufman" in ids
    assert "marcos_lopez_de_prado" in ids


def test_get_card_by_id():
    kaufman = get_card("perry_kaufman")
    assert kaufman is not None
    assert kaufman["author"] == "Perry Kaufman"
    assert get_card("non_existent_trader") is None
