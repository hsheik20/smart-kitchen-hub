"""Gordon, the cooking assistant (ADR-049). The Claude client is a fake: no network, no key."""
from __future__ import annotations

import json
from types import SimpleNamespace as NS

import anthropic
import httpx
import pytest
from fastapi.testclient import TestClient

from app.assistant import (DEFAULT_MODEL, MAX_TOOL_ROUNDS, RATE_DAY_MAX, RATE_WINDOW_MAX, SYSTEM_PROMPT, AssistantRequest,
                           Gordon, RateLimiter, convert_tool, recipe_context_text, simulated_reply, timer_tool)
from app.data import RECIPES
from app.main import app, get_gordon, get_gordon_limits
from app.models import RecipeSource


def text(t, stop="end_turn"):
    return NS(content=[NS(type="text", text=t)], stop_reason=stop, model=DEFAULT_MODEL)


def tool(name, args, tid="t1"):
    return NS(content=[NS(type="tool_use", id=tid, name=name, input=args)], stop_reason="tool_use", model=DEFAULT_MODEL)


class FakeClient:
    def __init__(self, *responses, error=None):
        self.responses = list(responses)
        self.error = error
        self.calls: list[dict] = []
        self.messages = self

    def create(self, **kw):
        self.calls.append(json.loads(json.dumps(kw, default=str)))
        if self.error:
            raise self.error
        return self.responses.pop(0)


def req(q, **kw):
    return AssistantRequest(messages=[{"role": "user", "content": q}], **kw)


# ------------------------------------------------------------------ deterministic tools
@pytest.mark.parametrize("args, result", [
    ((2, "cup", "ml"), "473.176 ml"), ((1, "tbsp", "tsp"), "3 tsp"), ((500, "g", "kg"), "0.5 kg"),
    ((1, "pounds", "grams"), "453.592 g"), ((1, "l", "ml"), "1000 ml"),
])
def test_convert_is_exact_and_local(args, result):
    assert convert_tool(*args).result == result


@pytest.mark.parametrize("args, fragment", [
    ((100, "g", "cup"), "density"), ((1, "cup", "g"), "density"), ((2, "clove", "g"), "count units"),
    ((0, "g", "kg"), "positive"), ((-1, "g", "kg"), "positive"), (("lots", "g", "kg"), "isn't a number"),
    ((1, "smidgen", "g"), "Unknown unit"),
])
def test_convert_refuses_what_it_cannot_do(args, fragment):
    c = convert_tool(*args)
    assert c.result is None and fragment in c.error


def test_timer_bounds():
    assert timer_tool(10, "rice").seconds == 600 and timer_tool(0.5, "").label == "Timer"
    assert timer_tool(0, "x") is None and timer_tool(500, "x") is None and timer_tool("soon", "x") is None


def test_recipe_context_only_for_permitted_recipes():
    r = RECIPES[0]
    ctx = recipe_context_text(r, 2)
    assert r.title in ctx and "Current step 2" in ctx
    external = r.model_copy(update={"steps": [], "source": r.source.model_copy(update={"instruction_display_allowed": False})})
    assert recipe_context_text(external, 1).startswith("not available") and "have not seen" in recipe_context_text(external, 1)
    assert recipe_context_text(None, None).startswith("not available")


def test_system_prompt_guardrails():
    for must in ("NOT seen any recipe website", "call convert_units", "call set_timer", "165°F (74°C)",
                 "Never invent a recipe's quantities", "decline topics unrelated"):
        assert must in SYSTEM_PROMPT


# ------------------------------------------------------------------ real path with a fake client
def test_plain_answer_uses_haiku_and_no_kitchen_tool_by_default():
    fake = FakeClient(text("Use a hot pan and pat the steak dry."))
    out = Gordon(client=fake).reply(req("How do I sear a steak?"), None)
    assert out.mode == "claude" and out.reply.startswith("Use a hot pan") and out.model == "claude-haiku-5-5"
    call = fake.calls[0]
    assert call["model"] == "claude-haiku-5-5" and call["max_tokens"] <= 500
    assert "my_kitchen" not in [t["name"] for t in call["tools"]]


def test_kitchen_names_are_sent_only_when_shared():
    fake = FakeClient(text("ok"))
    Gordon(client=fake).reply(req("What can I make?"), None)
    assert "chicken" not in json.dumps(fake.calls[0]).lower()
    fake2 = FakeClient(tool("my_kitchen", {}), text("Try a stir-fry."))
    out = Gordon(client=fake2).reply(req("What can I make?", kitchen=["chicken", "rice"]), None)
    assert "my_kitchen" in [t["name"] for t in fake2.calls[0]["tools"]]
    assert "chicken, rice" in json.dumps(fake2.calls[1]) and out.reply == "Try a stir-fry."


def test_timer_and_conversion_tools_return_device_actions():
    fake = FakeClient(tool("set_timer", {"minutes": 12, "label": "rice"}),
                      tool("convert_units", {"amount": 2, "from_unit": "cup", "to_unit": "ml"}, "t2"),
                      text("Timer set, and 2 cups is about 473 ml."))
    out = Gordon(client=fake).reply(req("Set a 12 minute rice timer and convert 2 cups to ml"), None)
    assert [(t.seconds, t.label) for t in out.timers] == [(720, "rice")]
    assert out.conversions[0].result == "473.176 ml"
    assert "473.176 ml" in json.dumps(fake.calls[2])          # the model got our number back


def test_weight_to_volume_is_refused_to_the_model():
    fake = FakeClient(tool("convert_units", {"amount": 100, "from_unit": "g", "to_unit": "cup"}), text("It depends on density."))
    out = Gordon(client=fake).reply(req("100 g flour in cups?"), None)
    assert out.conversions[0].result is None and "density" in json.dumps(fake.calls[1])


def test_external_recipe_context_says_not_seen():
    r = RECIPES[0]
    external = r.model_copy(update={"steps": [], "source": r.source.model_copy(update={"instruction_display_allowed": False})})
    fake = FakeClient(tool("recipe_context", {}), text("I haven't seen that page; what does it say?"))
    Gordon(client=fake).reply(req("How long do I bake it?", recipe_id="themealdb:1"), external)
    assert "have not seen" in json.dumps(fake.calls[1])


def test_tool_rounds_are_bounded():
    fake = FakeClient(*[tool("set_timer", {"minutes": 1, "label": "x"}, f"t{i}") for i in range(MAX_TOOL_ROUNDS + 1)])
    out = Gordon(client=fake).reply(req("loop"), None)
    assert len(fake.calls) == MAX_TOOL_ROUNDS + 1 and "too many steps" in out.reply


def _req():
    return httpx.Request("POST", "https://api.anthropic.com/v1/messages")


@pytest.mark.parametrize("error, status, fragment", [
    (anthropic.APITimeoutError(request=_req()), 504, "too long"),
    (anthropic.APIConnectionError(request=_req()), 503, "needs internet"),
])
def test_network_problems_are_friendly(error, status, fragment):
    from app.assistant import AssistantError
    with pytest.raises(AssistantError) as e:
        Gordon(client=FakeClient(error=error)).reply(req("hi"), None)
    assert e.value.status == status and fragment in e.value.message


def test_refusal_and_cut_off_answers():
    assert "can't help" in Gordon(client=FakeClient(text("", stop="refusal"))).reply(req("x"), None).reply
    assert Gordon(client=FakeClient(text("Long", stop="max_tokens"))).reply(req("x"), None).reply.endswith("(answer cut short)")


# ------------------------------------------------------------------ simulated mode
@pytest.mark.parametrize("q, check", [
    ("Set a timer for 10 minutes", lambda r: r.timers[0].seconds == 600),
    ("set a timer for 30 seconds please", lambda r: r.timers[0].seconds == 30),
    ("convert 2 cups to ml", lambda r: r.conversions[0].result == "473.176 ml"),
    ("how many cups in 200 g?", lambda r: True),
    ("What can I use instead of buttermilk?", lambda r: "lemon juice" in r.reply),
    ("Tell me a joke", lambda r: "demo version" in r.reply),
])
def test_simulated_mode_is_labelled_and_deterministic(q, check):
    r = simulated_reply(req(q))
    assert r.mode == "simulated" and r.model is None and r.reply.startswith("(Simulated)") and "Simulated" in r.notice
    assert check(r)


# ------------------------------------------------------------------ rate limits
def test_rate_limits_per_device():
    clock = [1000.0]
    lim = RateLimiter(now=lambda: clock[0])
    for _ in range(RATE_WINDOW_MAX):
        assert lim.check("kiosk") is None
    assert "short break" in lim.check("kiosk") and lim.check("phone") is None
    clock[0] += 601
    assert lim.check("kiosk") is None
    lim2 = RateLimiter(now=lambda: clock[0])
    for i in range(RATE_DAY_MAX):
        clock[0] += 60
        assert lim2.check("k") is None
    assert "today's maximum" in lim2.check("k")


# ------------------------------------------------------------------ API
def test_api_defaults_to_labelled_simulation_without_a_key():
    c = TestClient(app)
    st = c.get("/api/assistant/status").json()
    assert st["real_available"] is False and "Simulated" in st["message"]
    r = c.post("/api/assistant/chat", json={"messages": [{"role": "user", "content": "set a timer for 5 minutes"}]})
    assert r.status_code == 200 and r.json()["mode"] == "simulated" and r.json()["timers"][0]["seconds"] == 300


def test_api_validates_requests():
    c = TestClient(app)
    for bad in [{"messages": []}, {"messages": [{"role": "assistant", "content": "hi"}]},
                {"messages": [{"role": "user", "content": "x" * 501}]},
                {"messages": [{"role": "user", "content": "hi"}] * 9},
                {"messages": [{"role": "user", "content": "hi"}], "kitchen": [""]},
                {"messages": [{"role": "user", "content": "hi"}], "extra": 1}]:
        assert c.post("/api/assistant/chat", json=bad).status_code == 422


def test_api_real_path_rate_limit_and_errors(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-real-key")
    fake = FakeClient(*[text(f"answer {i}") for i in range(30)])
    lim = RateLimiter()
    app.dependency_overrides[get_gordon] = lambda: Gordon(client=fake)
    app.dependency_overrides[get_gordon_limits] = lambda: lim
    try:
        c = TestClient(app)
        body = {"messages": [{"role": "user", "content": "How do I dice an onion?"}], "recipe_id": "seed:zucchini-rice", "step": 2}
        r = c.post("/api/assistant/chat", json=body)
        assert r.status_code == 200 and r.json()["mode"] == "claude" and "can be wrong" in r.json()["notice"]
        assert c.post("/api/assistant/chat", json={**body, "mode": "simulated"}).json()["mode"] == "simulated"
        for _ in range(RATE_WINDOW_MAX - 1):
            c.post("/api/assistant/chat", json=body)
        r = c.post("/api/assistant/chat", json=body)
        assert r.status_code == 429 and "short break" in r.json()["detail"]
        app.dependency_overrides[get_gordon] = lambda: Gordon(client=FakeClient(error=anthropic.APIConnectionError(request=_req())))
        app.dependency_overrides[get_gordon_limits] = lambda: RateLimiter()
        r = c.post("/api/assistant/chat", json=body)
        assert r.status_code == 503 and "needs internet" in r.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_api_converter_endpoint():
    c = TestClient(app)
    assert c.post("/api/assistant/convert", json={"amount": "2", "from_unit": "cup", "to_unit": "ml"}).json()["result"] == "473.176 ml"
    assert "density" in c.post("/api/assistant/convert", json={"amount": "1", "from_unit": "cup", "to_unit": "g"}).json()["error"]


# ------------------------------------------------------------------ Dec 5 regression: thinking block before a tool call
# On the Pi, Haiku 5.5 answered "Convert 2 cups to ml" with [thinking, tool_use]. The old loop rebuilt the turn and
# turned the thinking block into an empty text block; the real API rejected the next request with HTTP 400
# ("messages: text content blocks must be non-empty"). StrictClient applies that same rule.
def _bad_request(msg):
    return anthropic.BadRequestError(msg, response=httpx.Response(400, request=_req()),
                                     body={"type": "error", "error": {"type": "invalid_request_error", "message": msg}})


class StrictClient(FakeClient):
    def __init__(self, *responses):
        super().__init__(*responses)
        self.raw: list[dict] = []

    def create(self, **kw):
        self.raw.append(kw)
        for m in kw["messages"]:
            for b in (m["content"] if isinstance(m["content"], list) else []):
                kind = b.get("type") if isinstance(b, dict) else getattr(b, "type", None)
                txt = b.get("text") if isinstance(b, dict) else getattr(b, "text", None)
                if kind == "text" and not txt:
                    raise _bad_request("messages: text content blocks must be non-empty")
        return super().create(**kw)


def thinking_then_tool(name, args, tid="t1"):
    return NS(content=[NS(type="thinking", thinking="", signature="sig-abc"), NS(type="tool_use", id=tid, name=name, input=args)],
              stop_reason="tool_use", model=DEFAULT_MODEL)


def test_thinking_block_before_a_tool_call_is_sent_back_unchanged():
    first = thinking_then_tool("convert_units", {"amount": 2, "from_unit": "cup", "to_unit": "ml"})
    fake = StrictClient(first, text("2 cups is about 473 ml."))
    out = Gordon(client=fake).reply(req("Convert 2 cups to ml"), None)
    assert out.mode == "claude" and out.reply == "2 cups is about 473 ml." and out.conversions[0].result == "473.176 ml"
    assistant_turn = fake.raw[1]["messages"][1]
    assert assistant_turn["role"] == "assistant" and assistant_turn["content"] is first.content   # same blocks, same order
    assert assistant_turn["content"][0].type == "thinking" and assistant_turn["content"][0].signature == "sig-abc"


def test_thinking_block_with_a_timer_and_text_preamble():
    resp = NS(content=[NS(type="thinking", thinking="", signature="s"), NS(type="text", text="Starting it now."),
                       NS(type="tool_use", id="t1", name="set_timer", input={"minutes": 12, "label": "rice"})],
              stop_reason="tool_use", model=DEFAULT_MODEL)
    out = Gordon(client=StrictClient(resp, text("The rice timer is running."))).reply(req("12 minute rice timer"), None)
    assert [(t.seconds, t.label) for t in out.timers] == [(720, "rice")] and out.reply == "The rice timer is running."


def test_api_400_is_friendly_and_logged_without_the_question(caplog):
    fake = FakeClient(error=_bad_request("messages: text content blocks must be non-empty"))
    from app.assistant import AssistantError
    with caplog.at_level("WARNING", logger="app.assistant"), pytest.raises(AssistantError) as e:
        Gordon(client=fake).reply(req("Convert 2 cups to ml, my secret question"), None)
    assert e.value.status == 502 and "(400)" in e.value.message
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "status=400" in logged and "invalid_request_error" in logged and "secret question" not in logged


def test_weight_to_volume_refusal_tells_the_model_not_to_estimate():
    fake = FakeClient(thinking_then_tool("convert_units", {"amount": 100, "from_unit": "g", "to_unit": "cup"}),
                      text("The app can't convert grams to cups. Weigh the flour instead."))
    out = Gordon(client=fake).reply(req("How many cups is 100 g of flour?"), None)
    assert out.conversions[0].result is None and "density" in out.conversions[0].error
    sent = json.dumps(fake.calls[1])
    assert "do not estimate" in sent and "weighing" in sent
    for must in ("including weight to volume", "no verified", "Never give approximate weight-to-volume equivalents",
                 "about N grams per cup"):
        assert must in SYSTEM_PROMPT
