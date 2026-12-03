"""M4.1: real ingredient recognition through the Claude API (ADR-037).

Every test uses a fake API client with canned responses: no network, no API key, no cost.
"""
import base64
import builtins
import io
import json
import os
import tempfile
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient

from app import main
from app.scans import NO_FOOD_NOTICE, REAL_NOTICE
from app.vision_claude import MAX_IMAGE_BYTES, OUTPUT_SCHEMA, SYSTEM_PROMPT, ClaudeVision, vision_from_env

class _CurrentApp:
    """A TestClient for whatever `main.app` is now: other test modules reload app.main."""

    def __getattr__(self, name):
        return getattr(TestClient(main.app), name)


client = _CurrentApp()
JPEG = b"\xff\xd8\xff\xe0" + b"\x02" * 300 + b"\xff\xd9"
FAKE_KEY = "sk-ant-test-NOT-A-REAL-KEY-1234"
REQ = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def answer(items=(), food_present=True, conditions=""):
    return json.dumps({"food_present": food_present, "conditions": conditions,
                       "items": [{"name": n, "certainty": c, "evidence": e} for n, c, e in items]})


def reply(text, stop_reason="end_turn", model="claude-opus-5-5"):
    content = [] if text is None else [SimpleNamespace(type="text", text=text)]
    return SimpleNamespace(content=content, stop_reason=stop_reason, model=model)


class FakeClient:
    """Stands in for anthropic.Anthropic(): records each request, returns or raises what it's given."""

    def __init__(self, result=None, error=None):
        self.result, self.error, self.calls = result, error, []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.result


@pytest.fixture
def real(monkeypatch):
    """Configure real recognition with a fake client; returns a function taking the fake."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)

    def use(fake, **kw):
        provider = ClaudeVision(client=fake, **kw)
        main.app.dependency_overrides[main.get_real_vision] = lambda: provider
        return fake
    yield use
    main.app.dependency_overrides.clear()


def scan(recognition="claude", data=JPEG):
    return client.post(f"/api/scans?recognition={recognition}", content=data, headers={"Content-Type": "image/jpeg"})


# ------------------------------------------------------------------ successful recognition
def test_real_scan_maps_catalog_keeps_unmapped_and_separates_uncertain(real):
    fake = real(FakeClient(reply(answer([
        ("chicken breast", "visible", "raw chicken on a plate"),
        ("zucchini", "visible", "green squash"),
        ("dragon fruit", "uncertain", "pink fruit, partly hidden"),
    ]), model="claude-opus-5-5")))
    r = scan()
    assert r.status_code == 200
    body = r.json()
    assert body["simulated"] is False and body["provider"] == "claude" and body["model"] == "claude-opus-5-5"
    assert body["food_detected"] is True and body["notice"] == REAL_NOTICE
    got = [(c["display_name"], c["ingredient_id"], c["in_catalog"], c["certainty"]) for c in body["candidates"]]
    assert got == [("chicken", "chicken", True, "visible"), ("zucchini", "zucchini", True, "visible"),
                   ("dragon fruit", None, False, "uncertain")]           # not in catalog: kept and marked
    assert body["candidates"][0]["evidence"] == "raw chicken on a plate"
    assert len(fake.calls) == 1                                          # one request, one provider


def test_request_sends_one_image_with_schema_and_no_quantity_fields(real):
    fake = real(FakeClient(reply(answer([("onion", "visible", "onion")]))))
    scan()
    call = fake.calls[0]
    assert call["model"] == "claude-opus-5-5"
    image, text = call["messages"][0]["content"]
    assert image["type"] == "image" and image["source"]["media_type"] == "image/jpeg"
    assert base64.b64decode(image["source"]["data"]) == JPEG
    assert call["output_config"]["format"] == {"type": "json_schema", "schema": OUTPUT_SCHEMA}
    item_fields = set(OUTPUT_SCHEMA["properties"]["items"]["items"]["properties"])
    assert item_fields == {"name", "certainty", "evidence"}              # nothing for amounts or scores
    assert "Do not estimate quantities" in SYSTEM_PROMPT and "numeric confidence" in SYSTEM_PROMPT
    assert FAKE_KEY not in json.dumps(call, default=str)                 # the key is never in the request body


def test_model_reported_is_the_one_that_answered(real):
    real(FakeClient(reply(answer([("onion", "visible", "x")]), model="claude-opus-5")))   # e.g. after a fallback
    assert scan().json()["model"] == "claude-opus-5"


def test_uncertain_only_and_conditions_note(real):
    real(FakeClient(reply(answer([("mushrooms", "uncertain", "brown shapes in a dark bag")],
                                 conditions="The photo is dark."))))
    body = scan().json()
    assert [c["certainty"] for c in body["candidates"]] == ["uncertain"]
    assert body["conditions_note"] == "The photo is dark."


def test_duplicate_names_merge_and_visible_wins(real):
    real(FakeClient(reply(answer([("chicken thigh", "uncertain", "a"), ("chicken breast", "visible", "b")]))))
    cands = scan().json()["candidates"]
    assert len(cands) == 1 and cands[0]["ingredient_id"] == "chicken" and cands[0]["certainty"] == "visible"


# ------------------------------------------------------------------ non-food images
def test_non_food_image_returns_no_suggestions(real):
    real(FakeClient(reply(answer([], food_present=False))))
    body = scan().json()
    assert body["candidates"] == [] and body["food_detected"] is False and body["notice"] == NO_FOOD_NOTICE


def test_contradictory_answer_keeps_items(real):
    real(FakeClient(reply(answer([("apple", "visible", "red fruit")], food_present=False))))
    body = scan().json()
    assert body["food_detected"] is True and [c["display_name"] for c in body["candidates"]] == ["apple"]


# ------------------------------------------------------------------ invalid responses
@pytest.mark.parametrize("text", [
    "Sure! I can see chicken.",                                                      # not JSON
    json.dumps({"food_present": True, "items": [{"name": "rice", "certainty": "visible"}], "conditions": ""}),
    json.dumps({"food_present": True, "conditions": "",
                "items": [{"name": "rice", "certainty": "visible", "evidence": "x", "quantity": "500 g"}]}),
    json.dumps({"food_present": True, "conditions": "",
                "items": [{"name": "rice", "certainty": 0.92, "evidence": "x"}]}),     # numeric confidence
    json.dumps(["rice"]),
])
def test_invalid_answers_are_rejected_not_repaired(real, text):
    real(FakeClient(reply(text)))
    r = scan()
    assert r.status_code == 502 and "couldn't read" in r.json()["detail"]


@pytest.mark.parametrize("result,phrase", [
    (reply(None, stop_reason="refusal"), "declined"),
    (reply('{"food_present": tr', stop_reason="max_tokens"), "cut off"),
    (reply(None), "no answer"),
])
def test_refusal_truncation_and_empty_answers(real, result, phrase):
    real(FakeClient(result))
    r = scan()
    assert r.status_code == 502 and phrase in r.json()["detail"]


# ------------------------------------------------------------------ failures
def _status_error(cls, code):
    return cls("boom " + FAKE_KEY, response=httpx2.Response(code, request=REQ), body=None)


@pytest.mark.parametrize("error,status,phrase", [
    (anthropic.APITimeoutError(request=REQ), 504, "too long"),
    (anthropic.APIConnectionError(request=REQ), 503, "internet connection"),
    (_status_error(anthropic.AuthenticationError, 401), 502, "API key"),
    (_status_error(anthropic.PermissionDeniedError, 403), 502, "API key"),
    (_status_error(anthropic.RateLimitError, 429), 503, "busy"),
    (_status_error(anthropic.InternalServerError, 500), 502, "(500)"),
    (_status_error(anthropic.BadRequestError, 400), 502, "(400)"),
])
def test_api_failures_map_to_plain_messages_without_secrets(real, error, status, phrase):
    real(FakeClient(error=error))
    r = scan()
    assert r.status_code == status and phrase in r.json()["detail"]
    assert FAKE_KEY not in r.text and "boom" not in r.text


def test_oversized_image_refused_before_any_request(real):
    fake = real(FakeClient(reply(answer())))
    big = b"\xff\xd8\xff" + b"\x00" * (MAX_IMAGE_BYTES + 1)
    r = scan(data=big)
    assert r.status_code == 413 and fake.calls == []


def test_bad_image_still_rejected_before_any_request(real):
    fake = real(FakeClient(reply(answer())))
    assert scan(data=b"definitely not an image" * 10).status_code == 415 and fake.calls == []


# ------------------------------------------------------------------ separation from the simulated mode
def test_default_is_simulated_even_when_real_is_configured(real):
    fake = real(FakeClient(reply(answer([("onion", "visible", "x")]))))
    body = client.post("/api/scans", content=JPEG, headers={"Content-Type": "image/jpeg"}).json()
    assert body["simulated"] is True and body["provider"] == "mock" and fake.calls == []
    assert scan(recognition="mock").json()["simulated"] is True and fake.calls == []


def test_real_requested_but_not_configured_is_refused_not_simulated():
    main.app.dependency_overrides[main.get_real_vision] = lambda: None
    try:
        r = scan()
        assert r.status_code == 503 and "isn't set up" in r.json()["detail"]
    finally:
        main.app.dependency_overrides.clear()


def test_configured_without_key_is_unavailable(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    main.app.dependency_overrides[main.get_real_vision] = lambda: ClaudeVision()
    try:
        status = client.get("/api/scans/recognition").json()
        assert status["configured"] is True and status["available"] is False and "no API key" in status["message"]
        assert scan().status_code == 503
    finally:
        main.app.dependency_overrides.clear()


def test_unknown_recognition_value_rejected():
    assert scan(recognition="gpt").status_code == 422


def test_status_endpoint_never_calls_api_or_reveals_key(real):
    fake = real(FakeClient(reply(answer())))
    r = client.get("/api/scans/recognition")
    body = r.json()
    assert body["available"] is True and body["provider"] == "claude" and body["model"] == "claude-opus-5-5"
    assert "Anthropic" in body["message"] and FAKE_KEY not in r.text and fake.calls == []


def test_status_when_not_configured():
    main.app.dependency_overrides[main.get_real_vision] = lambda: None
    try:
        body = client.get("/api/scans/recognition").json()
        assert body["configured"] is False and body["available"] is False
    finally:
        main.app.dependency_overrides.clear()


# ------------------------------------------------------------------ camera uses the same path
def test_camera_capture_with_real_recognition(real):
    from tests.test_camera import FakeCamera
    fake = real(FakeClient(reply(answer([("bottled water", "visible", 'label reads "Purified Water"')]))))
    cam = FakeCamera()
    main.app.dependency_overrides[main.get_camera] = lambda: cam
    body = client.post("/api/scans/capture?recognition=claude").json()
    assert body["source"] == "camera" and body["simulated"] is False and body["preview_data_url"].startswith("data:image/jpeg")
    assert body["candidates"][0]["display_name"] == "water" and body["candidates"][0]["in_catalog"] is True   # M4.2 alias
    assert len(fake.calls) == 1


def test_camera_not_used_when_real_not_set_up():
    from tests.test_camera import FakeCamera
    cam = FakeCamera()
    main.app.dependency_overrides[main.get_camera] = lambda: cam
    main.app.dependency_overrides[main.get_real_vision] = lambda: None
    try:
        assert client.post("/api/scans/capture?recognition=claude").status_code == 503 and cam.calls == 0
    finally:
        main.app.dependency_overrides.clear()


# ------------------------------------------------------------------ privacy and configuration
def test_real_scan_writes_nothing_to_disk(real, monkeypatch):
    real(FakeClient(reply(answer([("onion", "visible", "x")]))))

    def forbid(*a, **k):
        raise AssertionError("scan tried to touch the filesystem")
    for mod, name in [(builtins, "open"), (io, "open"), (os, "open"), (tempfile, "NamedTemporaryFile"),
                      (tempfile, "TemporaryFile"), (tempfile, "SpooledTemporaryFile"), (tempfile, "mkstemp")]:
        monkeypatch.setattr(mod, name, forbid)
    assert scan().status_code == 200


def test_vision_from_env(monkeypatch):
    monkeypatch.delenv("SKH_VISION", raising=False)
    assert vision_from_env() is None
    monkeypatch.setenv("SKH_VISION", "claude")
    v = vision_from_env()
    assert v.model == "claude-opus-5-5" and v.effort == "low"
    monkeypatch.setenv("SKH_VISION_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("SKH_VISION_EFFORT", "medium")
    v = vision_from_env()
    assert v.model == "claude-haiku-5-5" and v.effort == "medium"
