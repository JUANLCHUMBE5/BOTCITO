from unittest.mock import Mock

import pytest

from backend.intelligence.llm_advisor import AdvisorError, review_market


def test_missing_key_never_calls_provider(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(AdvisorError, match="Configura GEMINI_API_KEY"):
        review_market("gemini", "BTCUSDTm", {"price": 10}, {"score": 0})


@pytest.mark.parametrize(
    "provider,key_name",
    [("gemini", "GEMINI_API_KEY"), ("groq", "GROQ_API_KEY"), ("anthropic", "ANTHROPIC_API_KEY")],
)
def test_provider_review_is_advisory_and_context_allowlisted(monkeypatch, provider, key_name):
    monkeypatch.setenv(key_name, "test-only-secret")
    response = Mock()
    if provider == "gemini":
        response.json.return_value = {"candidates": [{"content": {"parts": [{"text": "No hay señal confirmada."}]}}]}
    elif provider == "anthropic":
        response.json.return_value = {"content": [{"type": "text", "text": "No hay señal confirmada."}]}
    else:
        response.json.return_value = {"choices": [{"message": {"content": "No hay señal confirmada."}}]}
    sent = {}
    def post(*args, **kwargs):
        sent.update(kwargs)
        return response
    monkeypatch.setattr("backend.intelligence.llm_advisor.requests.post", post)
    result = review_market(provider, "BTCUSDTm", {"price": 10, "private_account": "DO_NOT_SEND"}, {"score": 0})
    assert result["role"] == "advisory_only"
    assert result["explanation"] == "No hay señal confirmada."
    assert "test-only-secret" not in str(result)
    assert "DO_NOT_SEND" not in str(sent["json"])


def test_provider_error_does_not_expose_secret(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-only-secret")
    def fail(*args, **kwargs):
        raise ValueError("test-only-secret")
    monkeypatch.setattr("backend.intelligence.llm_advisor.requests.post", fail)
    with pytest.raises(AdvisorError) as error:
        review_market("groq", "BTCUSDTm", {}, {})
    assert "test-only-secret" not in str(error.value)
