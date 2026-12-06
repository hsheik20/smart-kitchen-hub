"""Scan with phone (ADR-052). No real network: the phone app is driven in-process, except one test that
binds a real local port to check what the listener exposes and that it never stops the main app."""
from __future__ import annotations

import asyncio
import logging
import re
import socket

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app, get_phone_scan
from app.phone_scan import (BAD_CODE_MAX, PhoneScanError, PhoneScanService, PhoneScanSettings, PhoneScanStore,
                            is_trusted_client)
from app.scans import MAX_IMAGE_BYTES, MockVision, VisionError

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200 + b"\xff\xd9"
PHONE_IP = ("192.168.1.20", 51000)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class FailingVision(MockVision):
    simulated = False
    name = "claude"

    def suggest(self, image, media_type):
        raise VisionError(503, "Real AI recognition needs internet.")


def service(provider=None, clock=None, enabled=True, address="192.168.1.50"):
    def provider_for(recognition):
        if recognition == "claude" and provider is None:
            raise HTTPException(status_code=503, detail="Real AI recognition isn't set up on this device.")
        return provider or MockVision()

    svc = PhoneScanService(PhoneScanSettings(enabled=enabled), provider_for=provider_for,
                           store=PhoneScanStore(now=clock or Clock()), lan_address=lambda: address)
    svc.listening = enabled                       # as if the listener had started
    return svc


def phone(svc, ip=PHONE_IP):
    return TestClient(svc.app, client=ip)


def code_of(url):
    return url.rsplit("/p/", 1)[1]


# ------------------------------------------------------------------ codes
def test_codes_are_random_hashed_and_one_at_a_time():
    svc = service()
    a, b = svc.start("mock"), svc.start("mock")
    ca, cb = code_of(a.url), code_of(b.url)
    assert a.url.startswith("http://192.168.1.50:8001/p/") and len(ca) >= 32 and ca != cb and a.expires_in == 600
    assert ca not in repr(svc.store.__dict__) and cb not in repr(svc.store.__dict__)       # stored only as hashes
    assert phone(svc).get(f"/p/{ca}").status_code == 404                                  # replaced: no longer valid
    assert phone(svc).get(f"/p/{cb}").status_code == 200


def test_codes_expire_after_ten_minutes():
    clock = Clock()
    svc = service(clock=clock)
    s = svc.start("mock")
    clock.t += 601
    r = phone(svc).post(f"/p/{code_of(s.url)}/photo", content=JPEG, headers={"content-type": "image/jpeg"})
    assert r.status_code == 410 and "expired" in r.json()["detail"]
    assert svc.store.poll(s.session_id).state == "expired"


def test_cancel_on_the_hub_stops_the_code_at_once():
    svc = service()
    s = svc.start("mock")
    svc.store.cancel(s.session_id)
    r = phone(svc).get(f"/p/{code_of(s.url)}")
    assert r.status_code == 410 and "cancelled" in r.text


# ------------------------------------------------------------------ the full path
def test_one_photo_reaches_the_hub_once_and_the_code_is_used():
    svc = service()
    s = svc.start("mock")
    code = code_of(s.url)
    page = phone(svc).get(f"/p/{code}")
    assert page.status_code == 200 and "Take photo" in page.text and 'capture="environment"' in page.text
    assert svc.store.poll(s.session_id).state == "waiting"
    r = phone(svc).post(f"/p/{code}/photo", content=JPEG, headers={"content-type": "image/jpeg"})
    assert r.status_code == 200 and r.json()["status"] == "done" and r.json()["count"] > 0 and "Hub" in r.json()["message"]
    done = svc.store.poll(s.session_id)
    assert done.state == "done" and done.result.source == "phone" and done.result.simulated is True
    assert done.result.preview_data_url.startswith("data:image/jpeg;base64,")
    again = svc.store.poll(s.session_id)
    assert again.state == "collected" and again.result is None                       # handed over once, then dropped
    assert svc.store._current.result is None
    reuse = phone(svc).post(f"/p/{code}/photo", content=JPEG, headers={"content-type": "image/jpeg"})
    assert reuse.status_code == 410 and reuse.json()["retry"] is False


@pytest.mark.parametrize("body, headers, status", [
    (b"this is not a photo at all" * 4, {"content-type": "image/jpeg"}, 415),
    (b"\xff\xd8\xff\xe0", {"content-type": "image/jpeg"}, 400),
    (b"", {"content-type": "image/jpeg"}, 400),
    (JPEG, {"content-type": "multipart/form-data; boundary=x"}, 415),
    (JPEG, {"content-type": "image/jpeg", "content-length": str(MAX_IMAGE_BYTES + 1)}, 413),
])
def test_a_rejected_photo_keeps_the_code_valid_for_a_retry(body, headers, status):
    svc = service()
    s = svc.start("mock")
    code = code_of(s.url)
    r = phone(svc).post(f"/p/{code}/photo", content=body, headers=headers)
    assert r.status_code == status and r.json()["retry"] is True
    assert svc.store.poll(s.session_id).state == "waiting"
    ok = phone(svc).post(f"/p/{code}/photo", content=JPEG, headers={"content-type": "image/jpeg"})
    assert ok.status_code == 200


def test_an_oversized_stream_is_cut_off():
    svc = service()
    s = svc.start("mock")

    def chunks():
        yield b"\xff\xd8\xff"
        for _ in range(11):
            yield b"\x00" * 1_048_576

    r = phone(svc).post(f"/p/{code_of(s.url)}/photo", content=chunks(), headers={"content-type": "image/jpeg"})
    assert r.status_code == 413 and svc.store.poll(s.session_id).state == "waiting"


def test_an_interrupted_upload_releases_the_code():
    svc = service()
    s = svc.start("mock")
    code = code_of(s.url)
    sent = []

    async def run():
        messages = [{"type": "http.request", "body": JPEG[:50], "more_body": True}, {"type": "http.disconnect"}]

        async def receive():
            return messages.pop(0) if messages else {"type": "http.disconnect"}

        async def send(m):
            sent.append(m)

        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
                 "path": f"/p/{code}/photo", "raw_path": f"/p/{code}/photo".encode(), "query_string": b"",
                 "headers": [(b"content-type", b"image/jpeg"), (b"content-length", str(len(JPEG)).encode())],
                 "client": PHONE_IP, "server": ("192.168.1.50", 8001), "root_path": ""}
        await svc.app(scope, receive, send)

    asyncio.run(run())
    assert svc.store.poll(s.session_id).state == "waiting"                              # not used up
    assert phone(svc).post(f"/p/{code}/photo", content=JPEG, headers={"content-type": "image/jpeg"}).status_code == 200


def test_two_uploads_at_once_and_cancel_during_upload():
    svc = service()
    s = svc.start("mock")
    code = code_of(s.url)
    session = svc.store.begin_upload(code, PHONE_IP[0])
    with pytest.raises(PhoneScanError) as e:
        svc.store.begin_upload(code, PHONE_IP[0])
    assert e.value.status == 409
    svc.store.cancel(s.session_id)
    assert svc.store.consume(session) is False                                          # cancelled meanwhile


def test_recognition_failure_is_reported_on_both_devices():
    svc = service(provider=FailingVision())
    s = svc.start("claude")
    r = phone(svc).post(f"/p/{code_of(s.url)}/photo", content=JPEG, headers={"content-type": "image/jpeg"})
    assert r.status_code == 503 and "internet" in r.json()["detail"] and r.json()["retry"] is False
    p = svc.store.poll(s.session_id)
    assert p.state == "failed" and "internet" in p.message and p.result is None


def test_real_ai_must_be_available_before_a_code_is_made():
    with pytest.raises(HTTPException) as e:
        service().start("claude")
    assert e.value.status_code == 503


# ------------------------------------------------------------------ what the listener exposes
@pytest.mark.parametrize("method, path", [
    ("GET", "/"), ("GET", "/api/health"), ("GET", "/api/recipes"), ("POST", "/api/recipes/match"),
    ("GET", "/api/assistant/status"), ("POST", "/api/assistant/chat"), ("GET", "/api/side-window"),
    ("POST", "/api/side-window/open"), ("POST", "/api/scans"), ("GET", "/api/phone-scan"),
    ("POST", "/api/phone-scan/sessions"), ("GET", "/docs"), ("GET", "/openapi.json"), ("GET", "/redoc"),
    ("GET", "/p/"), ("PUT", "/p/abc/photo"), ("DELETE", "/p/abc"),
])
def test_the_listener_serves_only_the_phone_page_and_upload(method, path):
    r = phone(service()).request(method, path)
    assert r.status_code == 404 and r.headers["cache-control"] == "no-store"


def test_unknown_codes_are_refused_and_guessing_is_limited():
    svc = service()
    s = svc.start("mock")
    for _ in range(BAD_CODE_MAX):
        assert phone(svc).get("/p/not-a-real-code").status_code == 404
    assert phone(svc).get(f"/p/{code_of(s.url)}").status_code == 429                    # even with the right code
    assert phone(svc, ip=("192.168.1.21", 1)).get(f"/p/{code_of(s.url)}").status_code == 200   # other devices unaffected


@pytest.mark.parametrize("ip", [("8.8.8.8", 1), ("testclient", 1), ("2001:4860::1", 1)])
def test_only_trusted_local_networks_can_connect(ip):
    svc = service()
    s = svc.start("mock")
    assert phone(svc, ip=ip).get(f"/p/{code_of(s.url)}").status_code == 403


@pytest.mark.parametrize("host, ok", [("192.168.1.20", True), ("10.0.0.5", True), ("172.20.10.3", True),
                                      ("fe80::1", True), ("fd7e::1", True), ("127.0.0.1", True), ("8.8.8.8", False),
                                      ("2001:4860::1", False), ("::ffff:192.168.1.2", True), ("0.0.0.0", False), (None, False)])
def test_trusted_addresses(host, ok):
    assert is_trusted_client(host) is ok


def test_phone_page_is_locked_down():
    svc = service()
    s = svc.start("mock")
    r = phone(svc).get(f"/p/{code_of(s.url)}")
    csp = r.headers["content-security-policy"]
    nonce = re.search(r"'nonce-([^']+)'", csp).group(1)
    assert "default-src 'none'" in csp and "connect-src 'self'" in csp and "frame-ancestors 'none'" in csp
    assert f'<script nonce="{nonce}">' in r.text and "http://" not in r.text and "https://" not in r.text
    for h, v in {"cache-control": "no-store", "referrer-policy": "no-referrer", "x-frame-options": "DENY",
                 "x-content-type-options": "nosniff"}.items():
        assert r.headers[h] == v
    assert "server" not in {k.lower() for k in r.headers}


def test_nothing_private_is_logged(caplog):
    svc = service()
    s = svc.start("mock")
    code = code_of(s.url)
    with caplog.at_level(logging.DEBUG):
        phone(svc).get(f"/p/{code}")
        phone(svc).post(f"/p/{code}/photo", content=JPEG, headers={"content-type": "image/jpeg"})
        result = svc.store.poll(s.session_id).result
    text = " ".join(r.getMessage() for r in caplog.records if not r.name.startswith(("httpx", "httpcore")))  # not the test client
    assert code not in text and "base64" not in text
    assert not any(c.display_name in text for c in result.candidates)


# ------------------------------------------------------------------ kiosk API on the local-only backend
def test_kiosk_api_is_off_by_default():
    c = TestClient(app)
    assert c.get("/api/phone-scan").json()["enabled"] is False
    assert c.post("/api/phone-scan/sessions", json={"recognition": "mock"}).status_code == 503


def test_kiosk_api_pairs_polls_and_cancels():
    svc = service()
    app.dependency_overrides[get_phone_scan] = lambda: svc
    try:
        c = TestClient(app)
        assert c.get("/api/phone-scan").json()["enabled"] is True
        assert c.post("/api/phone-scan/sessions", json={"recognition": "mock", "extra": 1}).status_code == 422
        assert c.post("/api/phone-scan/sessions", json={"recognition": "mock"},
                      headers={"Origin": "https://www.themealdb.com"}).status_code == 403
        s = c.post("/api/phone-scan/sessions", json={"recognition": "mock"}).json()
        assert s["url"].startswith("http://192.168.1.50:8001/p/")
        assert c.get(f"/api/phone-scan/sessions/{s['session_id']}").json()["state"] == "waiting"
        assert c.get("/api/phone-scan/sessions/unknown").status_code == 404
        phone(svc).post(f"/p/{code_of(s['url'])}/photo", content=JPEG, headers={"content-type": "image/jpeg"})
        got = c.get(f"/api/phone-scan/sessions/{s['session_id']}").json()
        assert got["state"] == "done" and got["result"]["source"] == "phone" and len(got["result"]["candidates"]) > 0
        s2 = c.post("/api/phone-scan/sessions", json={"recognition": "mock"}).json()
        assert c.post(f"/api/phone-scan/sessions/{s2['session_id']}/cancel").status_code == 200
        assert c.get(f"/api/phone-scan/sessions/{s2['session_id']}").json()["state"] == "cancelled"
    finally:
        app.dependency_overrides.clear()


def test_status_explains_why_it_is_unavailable():
    assert "isn't turned on" in service(enabled=False).status().message
    no_lan = service(address=None)
    assert no_lan.status().enabled is False and "local network" in no_lan.status().message
    stopped = service()
    stopped.listening = False
    assert "couldn't start" in stopped.status().message


def test_settings_from_env():
    assert PhoneScanSettings.from_env({}).enabled is False
    s = PhoneScanSettings.from_env({"SKH_PHONE_SCAN": "on", "SKH_PHONE_SCAN_PORT": "8001", "SKH_PHONE_SCAN_HOST": "192.168.1.50"})
    assert s.enabled and s.port == 8001 and s.host_override == "192.168.1.50"
    assert PhoneScanSettings.from_env({"SKH_PHONE_SCAN": "on", "SKH_PHONE_SCAN_PORT": "80"}).port == 8001
    with pytest.raises(ValueError):
        PhoneScanSettings.from_env({"SKH_PHONE_SCAN_HOST": "8.8.8.8"})


# ------------------------------------------------------------------ the real listener on a local port
def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_real_listener_exposes_only_phone_routes_and_stops_cleanly():
    port = _free_port()
    svc = PhoneScanService(PhoneScanSettings(enabled=True, port=port), provider_for=lambda r: MockVision(),
                           lan_address=lambda: "192.168.1.50")

    async def run():
        async with svc.running():
            assert svc.listening
            for _ in range(50):
                try:
                    async with httpx.AsyncClient() as c:
                        r = await c.get(f"http://127.0.0.1:{port}/api/health")
                    break
                except httpx.ConnectError:
                    await asyncio.sleep(0.05)
            async with httpx.AsyncClient() as c:
                s = svc.start("mock")
                page = await c.get(f"http://127.0.0.1:{port}/p/{code_of(s.url)}")
                docs = await c.get(f"http://127.0.0.1:{port}/docs")
            return r.status_code, page.status_code, docs.status_code
        # unreachable

    health, page, docs = asyncio.run(run())
    assert (health, page, docs) == (404, 200, 404)
    assert svc.listening is False
    with socket.socket() as s:                                                          # the port is free again
        s.bind(("0.0.0.0", port))


def test_listener_off_by_default_and_a_busy_port_never_breaks_the_app():
    off = PhoneScanService(PhoneScanSettings(enabled=False), provider_for=lambda r: MockVision())

    async def run_off():
        async with off.running():
            return off.listening

    assert asyncio.run(run_off()) is False
    port = _free_port()
    blocker = socket.socket()
    blocker.bind(("0.0.0.0", port))
    blocker.listen()
    try:
        busy = PhoneScanService(PhoneScanSettings(enabled=True, port=port), provider_for=lambda r: MockVision())

        async def run_busy():
            async with busy.running():
                return busy.listening, busy.status().enabled

        assert asyncio.run(run_busy()) == (False, False)
    finally:
        blocker.close()
