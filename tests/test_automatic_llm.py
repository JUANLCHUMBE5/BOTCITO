import pytest

from backend.intelligence.automatic_llm import AutomaticLLM


def context():
    return {"entry_plan": dict(direction="LONG", entry_price=100.0, stop_loss_price=99.0,
        take_profit_price=102.0, quantity_lots=0.01, risk_usd=1.0, risk_budget_usd=2.0,
        margin_usd=3.0, estimated_open_fee_usd=0.01, exit_policy="fixed_tp_and_trailing",
        trailing_activation_pct=0.01, trailing_distance_pct=0.005, breakeven_trigger_pct=0.005)}


class ImmediateThread:
    def __init__(self, target, args, daemon):
        self.target, self.args = target, args

    def start(self):
        self.target(*self.args)


def configured(monkeypatch, response):
    monkeypatch.setenv("GEMINI_API_KEY", "test-placeholder")
    monkeypatch.setattr("backend.intelligence.automatic_llm.threading.Thread", ImmediateThread)
    now = [100.0]
    engine = AutomaticLLM(True, request=lambda *_: {"explanation": response}, clock=lambda: now[0])
    return engine, now


def test_missing_key_cannot_approve_entry(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    engine = AutomaticLLM(True, request=lambda *_: pytest.fail("must not call provider"))
    assert engine.evaluate("entry", "signal", {}, 100)["action"] == "WAIT"
    assert not engine.status()["configured"]


def test_approval_expires_and_is_bound_to_signal_and_price(monkeypatch):
    engine, now = configured(monkeypatch, '{"action":"ALLOW","reason":"Confluencia válida"}')
    assert engine.evaluate("entry", "candle1-long", context(), 100)["action"] == "WAIT"
    assert engine.evaluate("entry", "candle1-long", context(), 100)["action"] == "ALLOW"
    assert engine.evaluate("entry", "candle1-short", {}, 100)["action"] == "WAIT"
    assert engine.evaluate("entry", "candle1-long", {}, 101)["action"] == "WAIT"
    now[0] += 21
    assert engine.evaluate("entry", "candle1-long", context(), 100)["action"] == "WAIT"


@pytest.mark.parametrize("field,value", [("quantity_lots", 0.02), ("stop_loss_price", 98.0),
    ("risk_usd", 1.5), ("take_profit_price", 0.0), ("risk_budget_usd", 0.5)])
def test_approval_cannot_be_reused_for_changed_plan(monkeypatch, field, value):
    engine, _ = configured(monkeypatch, '{"action":"ALLOW","reason":"Plan completo"}')
    engine.evaluate("entry", "signal", context(), 100)
    changed = context()
    changed["entry_plan"][field] = value
    assert engine.evaluate("entry", "signal", changed, 100)["action"] == "WAIT"


def test_context_plan_is_allowlisted():
    from backend.intelligence.automatic_llm import review_context
    plan = context()["entry_plan"] | {"api_key": "secret", "account": "private"}
    payload = review_context("XAUUSDm", {}, {}, "LONG", entry_plan=plan)
    assert payload["entry_plan"] == context()["entry_plan"]


def test_execution_metrics_use_price_distances_not_whole_percent():
    from backend.intelligence.automatic_llm import review_context
    payload = review_context("XAUUSDm", {}, {}, "LONG", entry_plan=context()["entry_plan"],
        spread_fraction=0.001, slippage_fraction=0.002)
    metrics = payload["execution_metrics"]
    assert metrics["spread_price_distance"] == pytest.approx(0.1)
    assert metrics["estimated_slippage_price_distance"] == pytest.approx(0.2)
    assert metrics["gross_reward_risk_ratio"] == 2


@pytest.mark.parametrize("response", ['not json', '{"action":"CLOSE","reason":"close now"}', '{"action":"ALLOW"}'])
def test_invalid_provider_response_never_approves(monkeypatch, response):
    engine, _ = configured(monkeypatch, response)
    engine.evaluate("entry", "signal", context(), 100)
    assert engine.evaluate("entry", "signal", context(), 100)["action"] == "WAIT"
    assert engine.status()["reviews"][0]["state"] == "error"


def test_exit_recommendation_cannot_approve_an_entry(monkeypatch):
    engine, _ = configured(monkeypatch, '{"action":"REVIEW_EXIT","reason":"Impulso debilitado"}')
    engine.evaluate("exit", "ticket1", {}, 100)
    assert engine.evaluate("exit", "ticket1", {}, 100)["action"] == "REVIEW_EXIT"
    assert engine.evaluate("entry", "signal", {}, 100)["action"] == "WAIT"
