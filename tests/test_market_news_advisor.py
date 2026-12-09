from datetime import datetime, timezone
import json
from threading import Event
from unittest.mock import Mock

from backend.config import load_config
from backend.services import market_news_advisor
from backend.services.news_service import NewsItem, NewsSnapshot


def test_new_headline_uses_closed_candles_only_for_fresh_markets(monkeypatch):
    config = load_config()
    config.symbols = ["EURUSDm", "US30m"]
    queries = Mock()
    queries.market.side_effect = lambda symbol: {
        "snapshot": {"last_tick_age_seconds": 1 if symbol == "EURUSDm" else 15000, "price": 1.1},
    }
    queries.candles.return_value = {"candles": [{"time": 63, "close": 1.0}, {"time": 123, "close": 1.1}]}
    advisor = market_news_advisor.MarketNewsAdvisor(config, queries, Event())
    now = datetime.now(timezone.utc)
    headline = NewsItem("Federal Reserve statement", "https://example.com/news", "Fed", now.isoformat(), 0, "")
    advisor.news = Mock()
    advisor.news.get_snapshot.return_value = NewsSnapshot(now, [headline], 0, False, "")
    review = Mock(return_value={"explanation": "Datos recientes en EURUSD."})
    monkeypatch.setattr(market_news_advisor, "request_review_text", review)

    advisor.refresh()
    advisor.refresh()

    review.assert_called_once()
    context = json.loads(review.call_args.args[1].split("\n", 1)[1])
    fresh, stale = context["markets"]
    assert fresh["1m"][-1]["close"] == 1.1
    assert stale["fresh_quote"] is False
    assert "price" not in stale
    assert len(queries.candles.call_args_list) == 3
    assert all(call.kwargs["include_current"] is False for call in queries.candles.call_args_list)
    assert advisor.status()["headlines"][0]["source"] == "Fed"
    assert round(advisor.status()["markets"][0]["change_pct"], 2) == 10
    assert advisor.status()["markets"][1]["change_pct"] is None
    assert advisor.status()["explanation"] == "Datos recientes en EURUSD."
