"""Scan with phone (ADR-052): the phone is a wireless camera for the Hub.

The kiosk asks the local-only API for a pairing code and shows it as a QR code. The phone opens a small
page from a second, narrowly scoped listener (port 8001 by default), takes one photo and uploads it. The
photo goes through the same `run_scan` validation and recognition as every other scan, and the result is
collected by the kiosk, which shows it in the existing confirmation list. Nothing reaches My Kitchen
until the user confirms there.

Owner rules (Dec 6):
- Off unless SKH_PHONE_SCAN=on. The main backend stays on 127.0.0.1; only this listener is on the network,
  and it serves exactly two routes: the phone page and one photo upload for a valid code.
- Codes are random (192-bit), expire after 10 minutes, are single-use, and only one is active at a time.
  An interrupted or rejected upload releases the code for a retry; only a received, valid photo uses it.
- Requests from outside private (trusted local) networks are refused. Plain HTTP: other devices on the
  same network could see a photo in transit, so use a trusted home network or a personal hotspot.
- Photos stay in memory. Codes, photos and ingredient names are never logged; the listener's access log
  is off because request paths contain the code.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import ipaddress
import logging
import os
import secrets
import socket
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Optional

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .models import ScanResult
from .scans import MAX_IMAGE_BYTES, ScanInputError, VisionError, VisionProvider, run_scan, validate_image

log = logging.getLogger("skh.phone_scan")

DEFAULT_PORT = 8001
CODE_TTL_S = 600
BAD_CODE_WINDOW_S, BAD_CODE_MAX = 600, 20
MAX_PREVIEW_BYTES = 2 * 1024 * 1024        # the phone sends ~0.3-0.8 MB; bigger photos get no preview

State = Literal["waiting", "receiving", "recognising", "done", "failed", "expired", "cancelled", "collected"]
MESSAGES: dict[str, str] = {
    "waiting": "Waiting for your phone…",
    "receiving": "Receiving the photo…",
    "recognising": "Photo received. Recognising ingredients…",
    "done": "Ingredients found. Check them below.",
    "expired": "This code has expired. Make a new one.",
    "cancelled": "Cancelled.",
    "collected": "Already shown on the Hub.",
}


class PhoneScanError(Exception):
    def __init__(self, status: int, message: str, retry: bool = False):
        super().__init__(message)
        self.status, self.message, self.retry = status, message, retry


# ------------------------------------------------------------------ API models (kiosk side)
class PhoneScanStatus(BaseModel):
    enabled: bool
    message: str


class PhoneScanStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recognition: Literal["mock", "claude"] = "mock"


class PhoneScanSessionOut(BaseModel):
    session_id: str
    url: str                          # holds the code: shown only as a QR code
    expires_in: int


class PhoneScanPoll(BaseModel):
    state: State
    message: str
    expires_in: int
    result: Optional[ScanResult] = None


# ------------------------------------------------------------------ sessions
def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


@dataclass
class _Session:
    id: str
    code_hash: str
    recognition: str
    expires_at: float
    state: State = "waiting"
    result: Optional[ScanResult] = None
    error: Optional[str] = None


@dataclass
class PhoneScanStore:
    """At most one active session. Codes are kept only as hashes."""
    now: Callable[[], float] = time.monotonic
    ttl: float = CODE_TTL_S
    _current: Optional[_Session] = None
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _bad: dict[str, list[float]] = field(default_factory=dict)

    def create(self, recognition: str) -> tuple[_Session, str]:
        code = secrets.token_urlsafe(24)                     # 192 bits
        with self._lock:
            if self._current and self._current.state in ("waiting", "receiving", "recognising", "done", "failed"):
                self._current.state, self._current.result = "cancelled", None
            self._current = _Session(id=uuid.uuid4().hex, code_hash=_hash(code), recognition=recognition,
                                     expires_at=self.now() + self.ttl)
            return self._current, code

    def _expire(self, s: _Session) -> None:
        if s.state == "waiting" and self.now() >= s.expires_at:
            s.state = "expired"

    def expires_in(self, s: _Session) -> int:
        return max(0, int(s.expires_at - self.now()))

    # -- kiosk
    def poll(self, session_id: str) -> PhoneScanPoll:
        with self._lock:
            s = self._current
            if s is None or s.id != session_id:
                raise PhoneScanError(404, "This phone scan isn't active any more. Make a new code.")
            self._expire(s)
            out = PhoneScanPoll(state=s.state, message=s.error if s.state == "failed" else MESSAGES[s.state],
                                expires_in=self.expires_in(s), result=s.result if s.state == "done" else None)
            if s.state == "done":                            # handed over once, then dropped
                s.state, s.result = "collected", None
            return out

    def cancel(self, session_id: str) -> None:
        with self._lock:
            s = self._current
            if s is not None and s.id == session_id and s.state not in ("collected",):
                s.state, s.result = "cancelled", None

    # -- phone
    def check_rate(self, client: str) -> None:
        t = self.now()
        with self._lock:
            hits = [h for h in self._bad.get(client, []) if t - h < BAD_CODE_WINDOW_S]
            self._bad[client] = hits
            if len(hits) >= BAD_CODE_MAX:
                raise PhoneScanError(429, "Too many attempts. Wait a few minutes, then scan a new code.")

    def _find(self, code: str, client: str) -> _Session:
        s = self._current
        if s is None or not secrets.compare_digest(s.code_hash, _hash(code)):
            self._bad.setdefault(client, []).append(self.now())
            raise PhoneScanError(404, "This code isn't valid. Tap “Scan with phone” on the Hub for a new one.")
        self._expire(s)
        if s.state == "expired":
            raise PhoneScanError(410, "This code has expired. Tap “Scan with phone” on the Hub for a new one.")
        if s.state == "cancelled":
            raise PhoneScanError(410, "This scan was cancelled on the Hub. Tap “Scan with phone” for a new code.")
        return s

    def page_state(self, code: str, client: str) -> State:
        with self._lock:
            return self._find(code, client).state

    def begin_upload(self, code: str, client: str) -> _Session:
        with self._lock:
            s = self._find(code, client)
            if s.state == "receiving":
                raise PhoneScanError(409, "A photo is already being sent with this code.")
            if s.state != "waiting":
                raise PhoneScanError(410, "This code has already been used. Tap “Scan with phone” on the Hub for a new one.")
            s.state = "receiving"
            return s

    def release(self, s: _Session) -> None:
        """An upload that was interrupted or rejected before a valid photo arrived: the code can be retried."""
        with self._lock:
            if s is self._current and s.state == "receiving":
                s.state = "waiting"

    def consume(self, s: _Session) -> bool:
        """A valid photo arrived: the code is used from now on. False if the Hub cancelled meanwhile."""
        with self._lock:
            if s is self._current and s.state == "receiving":
                s.state = "recognising"
                return True
            return False

    def finish(self, s: _Session, result: Optional[ScanResult], error: Optional[str] = None) -> None:
        with self._lock:
            if s is self._current and s.state == "recognising":
                s.state, s.result, s.error = ("done", result, None) if result else ("failed", None, error)


# ------------------------------------------------------------------ settings
def is_trusted_client(host: Optional[str]) -> bool:
    """Private (home, hotspot) or link-local addresses only; never the open internet."""
    try:
        ip = ipaddress.ip_address(host or "")
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return (ip.is_private or ip.is_link_local) and not ip.is_unspecified


def lan_ipv4() -> Optional[str]:
    """This device's address on its local network (no packet is sent), if it is a private address."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))                      # TEST-NET-1; UDP connect only picks a route
            ip = s.getsockname()[0]
    except OSError:
        return None
    addr = ipaddress.ip_address(ip)
    return ip if addr.is_private and not addr.is_loopback else None


@dataclass
class PhoneScanSettings:
    enabled: bool = False
    port: int = DEFAULT_PORT
    host_override: Optional[str] = None                     # the address put in the QR code, if set

    @classmethod
    def from_env(cls, env: Optional[dict[str, str]] = None) -> "PhoneScanSettings":
        env = dict(os.environ if env is None else env)
        enabled = env.get("SKH_PHONE_SCAN", "").strip().lower() == "on"
        raw_port = env.get("SKH_PHONE_SCAN_PORT", "").strip()
        port = int(raw_port) if raw_port.isdigit() and 1024 <= int(raw_port) <= 65535 else DEFAULT_PORT
        host = env.get("SKH_PHONE_SCAN_HOST", "").strip() or None
        if host and not is_trusted_client(host):
            raise ValueError("SKH_PHONE_SCAN_HOST must be a private network address")
        return cls(enabled=enabled, port=port, host_override=host)


class PhoneScanService:
    """Ties the settings, the session store, the listener and the recognition provider together."""

    def __init__(self, settings: PhoneScanSettings, provider_for: Callable[[str], VisionProvider],
                 store: Optional[PhoneScanStore] = None, lan_address: Callable[[], Optional[str]] = lan_ipv4):
        self.settings = settings
        self.provider_for = provider_for
        self.store = store or PhoneScanStore()
        self._lan = lan_address
        self.listening = False
        self.app = build_phone_app(self)

    def address(self) -> Optional[str]:
        return self.settings.host_override or self._lan()

    def status(self) -> PhoneScanStatus:
        if not self.settings.enabled:
            return PhoneScanStatus(enabled=False, message="Scan with phone isn't turned on on this device.")
        if not self.listening:
            return PhoneScanStatus(enabled=False, message="Scan with phone couldn't start on this device.")
        if not self.address():
            return PhoneScanStatus(enabled=False, message="This device isn't connected to a local network, so a phone can't reach it.")
        return PhoneScanStatus(enabled=True, message="Scan the code with a phone on the same Wi-Fi or hotspot.")

    def start(self, recognition: str) -> PhoneScanSessionOut:
        st = self.status()
        if not st.enabled:
            raise PhoneScanError(503, st.message)
        self.provider_for(recognition)                       # refuse now if real AI isn't available
        s, code = self.store.create(recognition)
        return PhoneScanSessionOut(session_id=s.id, url=f"http://{self.address()}:{self.settings.port}/p/{code}",
                                   expires_in=self.store.expires_in(s))

    # ---------------------------------------------------------- listener lifecycle
    @contextlib.asynccontextmanager
    async def running(self):
        """Run the phone listener next to the main app while it is up. Does nothing when turned off.
        Never stops the main app: a busy port or a startup problem only turns the feature off."""
        if not self.settings.enabled:
            yield
            return
        import uvicorn

        class _QuietServer(uvicorn.Server):
            def capture_signals(self):                       # the main server owns signal handling
                return contextlib.nullcontext()

        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("0.0.0.0", self.settings.port))
        except OSError as exc:
            log.warning("phone scan listener not started: port %s unavailable (%s)", self.settings.port, exc.__class__.__name__)
            if sock:
                sock.close()
            yield
            return
        config = uvicorn.Config(self.app, lifespan="off", access_log=False, log_level="warning", server_header=False,
                                proxy_headers=False, limit_concurrency=8, timeout_keep_alive=5)
        server = _QuietServer(config)

        async def serve():
            try:
                await server.serve(sockets=[sock])
            except (SystemExit, Exception) as exc:           # noqa: BLE001 - must never take the main app down
                log.warning("phone scan listener stopped: %s", exc.__class__.__name__)
            finally:
                self.listening = False

        task = asyncio.create_task(serve())
        self.listening = True
        try:
            yield
        finally:
            server.should_exit = True
            with contextlib.suppress(Exception):
                await asyncio.wait_for(task, timeout=5)
            sock.close()


# ------------------------------------------------------------------ the phone listener
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
}


def _json(status: int, body: dict[str, Any]) -> JSONResponse:
    return JSONResponse(body, status_code=status, headers=SECURITY_HEADERS)


def build_phone_app(service: PhoneScanService) -> FastAPI:
    phone = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    store = service.store

    @phone.middleware("http")
    async def guard(request: Request, call_next):
        client = request.client.host if request.client else None
        if not is_trusted_client(client):
            return _json(403, {"detail": "Scan with phone works only on a trusted local network."})
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        return response

    @phone.exception_handler(404)
    async def not_found(request: Request, exc):
        return _json(404, {"detail": "Not found."})

    @phone.exception_handler(405)
    async def not_allowed(request: Request, exc):
        return _json(404, {"detail": "Not found."})

    @phone.get("/p/{code}", response_class=HTMLResponse)
    async def page(code: str, request: Request):
        client = request.client.host if request.client else ""
        nonce = secrets.token_urlsafe(12)
        headers = {**SECURITY_HEADERS, "Content-Security-Policy": (
            f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; img-src blob:; "
            "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")}
        try:
            store.check_rate(client)
            state = store.page_state(code, client)
            problem = None if state == "waiting" else ("This code has already been used. Tap “Scan with phone” on the Hub for a new one."
                                                        if state != "receiving" else "A photo is already being sent with this code.")
        except PhoneScanError as exc:
            return HTMLResponse(phone_page(nonce, exc.message), status_code=exc.status, headers=headers)
        return HTMLResponse(phone_page(nonce, problem), status_code=200 if problem is None else 410, headers=headers)

    @phone.post("/p/{code}/photo")
    async def upload(code: str, request: Request):
        client = request.client.host if request.client else ""
        try:
            store.check_rate(client)
            session = store.begin_upload(code, client)
        except PhoneScanError as exc:
            return _json(exc.status, {"detail": exc.message, "retry": exc.retry})
        try:
            content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type.startswith("multipart/"):
                raise ScanInputError(415, "Send the photo itself, not a form.")
            declared = request.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > MAX_IMAGE_BYTES:
                raise ScanInputError(413, f"Photo is too large. The limit is {MAX_IMAGE_BYTES // 1_048_576} MB.")
            body = bytearray()
            async for chunk in request.stream():
                body += chunk
                if len(body) > MAX_IMAGE_BYTES:
                    raise ScanInputError(413, f"Photo is too large. The limit is {MAX_IMAGE_BYTES // 1_048_576} MB.")
            data = bytes(body)
            media_type = validate_image(data)
        except ScanInputError as exc:
            store.release(session)                           # not a usable photo: the code stays valid
            return _json(exc.status, {"detail": str(exc), "retry": True})
        except ClientDisconnect:
            store.release(session)                           # interrupted upload: the code stays valid
            return _json(400, {"detail": "The upload was interrupted. Try again.", "retry": True})
        except BaseException:
            store.release(session)
            raise
        if not store.consume(session):
            return _json(410, {"detail": "This scan was cancelled on the Hub.", "retry": False})
        try:
            provider = service.provider_for(session.recognition)
            result = await run_in_threadpool(run_scan, data, "phone", provider)
        except VisionError as exc:
            store.finish(session, None, exc.message)
            return _json(exc.status, {"detail": exc.message, "retry": False})
        except Exception as exc:                             # noqa: BLE001 - e.g. real AI turned off meanwhile
            message = getattr(exc, "detail", None) or "Recognition isn't available right now."
            store.finish(session, None, str(message))
            log.warning("phone scan recognition failed: %s", exc.__class__.__name__)
            return _json(503, {"detail": str(message), "retry": False})
        if len(data) <= MAX_PREVIEW_BYTES:
            result.preview_data_url = f"data:{media_type};base64,{base64.b64encode(data).decode()}"
        store.finish(session, result)
        count = len(result.candidates)
        return _json(200, {"status": "done", "count": count, "simulated": result.simulated,
                           "message": (f"{count} ingredient{'s' if count != 1 else ''} found. Check them on the Hub."
                                       if count else "No ingredients were recognised. Check the Hub.")})

    return phone


# ------------------------------------------------------------------ the phone page (no external files)
def phone_page(nonce: str, problem: Optional[str]) -> str:
    import html
    problem_html = f'<p class="msg err" id="msg" role="alert">{html.escape(problem)}</p>' if problem else ""
    controls = "" if problem else """
  <p class="lead">Take one photo of your ingredients. They'll appear on the Hub for you to check.</p>
  <label class="btn primary" id="take"><input type="file" accept="image/*" capture="environment" id="cam">Take photo</label>
  <label class="btn" id="pick"><input type="file" accept="image/*" id="lib">Choose from photos</label>
  <img id="preview" alt="Your photo" hidden>
  <button class="btn primary" id="send" hidden>Send to the Hub</button>
  <progress id="bar" max="100" value="0" hidden></progress>
  <p class="msg" id="msg" role="status" aria-live="polite"></p>"""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>Smart Kitchen Hub · Scan with phone</title>
<style nonce="{nonce}">
:root {{ color-scheme: light; --olive:#3d4a2a; --cream:#f6f1e7; --ink:#24261f; --muted:#6b6b5f; --warn:#8a3b12; }}
* {{ box-sizing: border-box; }}
[hidden] {{ display: none !important; }}
body {{ margin:0; font-family: system-ui, -apple-system, "Segoe UI", sans-serif; background:var(--cream); color:var(--ink); }}
main {{ max-width: 480px; margin: 0 auto; padding: 20px 16px 32px; display:flex; flex-direction:column; gap:14px; }}
h1 {{ font-size: 1.4rem; margin: 4px 0 0; }}
.eyebrow {{ text-transform: uppercase; letter-spacing: .12em; font-size: .75rem; font-weight: 700; color: var(--muted); margin:0; }}
.lead {{ margin: 0; color: var(--muted); }}
.btn {{ display:flex; align-items:center; justify-content:center; min-height:56px; border-radius:14px; border:1px solid #c9c2b2;
        background:#fff; font-size:1.1rem; font-weight:650; color:var(--ink); cursor:pointer; width:100%; }}
.btn.primary {{ background:var(--olive); color:#fff; border-color:var(--olive); }}
.btn[disabled] {{ opacity:.55; }}
.btn input {{ position:absolute; opacity:0; width:1px; height:1px; }}
img {{ width:100%; max-height:46vh; object-fit:contain; border-radius:12px; background:#fff; }}
progress {{ width:100%; height:14px; }}
.msg {{ margin:0; font-size:1.05rem; min-height:1.4em; }}
.msg.err {{ color: var(--warn); font-weight:600; }}
.msg.ok {{ color: var(--olive); font-weight:700; }}
.note {{ font-size:.8rem; color:var(--muted); margin:0; }}
</style></head>
<body><main>
  <p class="eyebrow">Smart Kitchen Hub</p>
  <h1>Scan with phone</h1>
  {problem_html}{controls}
  <p class="note">The photo goes only to your Hub on this network, is checked there, and isn't saved.</p>
</main>
<script nonce="{nonce}">
(() => {{
  const $ = (id) => document.getElementById(id);
  const cam = $('cam'); if (!cam) return;
  const lib = $('lib'), preview = $('preview'), send = $('send'), bar = $('bar'), msg = $('msg');
  let blob = null, busy = false, finished = false;
  const say = (text, kind) => {{ msg.textContent = text; msg.className = 'msg' + (kind ? ' ' + kind : ''); }};
  const MAX_EDGE = 1568;
  async function shrink(file) {{
    const bmp = await createImageBitmap(file);
    const scale = Math.min(1, MAX_EDGE / Math.max(bmp.width, bmp.height));
    const c = document.createElement('canvas');
    c.width = Math.round(bmp.width * scale); c.height = Math.round(bmp.height * scale);
    c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
    bmp.close && bmp.close();
    const out = await new Promise((res) => c.toBlob(res, 'image/jpeg', 0.85));
    if (!out) throw new Error('encode');
    return out;
  }}
  async function chosen(e) {{
    const file = e.target.files && e.target.files[0]; e.target.value = '';
    if (!file || busy || finished) return;
    say('Preparing the photo…');
    try {{ blob = await shrink(file); }}
    catch {{ blob = null; preview.hidden = true; send.hidden = true; say("This photo couldn't be read. Take it again, or choose a JPEG.", 'err'); return; }}
    preview.src = URL.createObjectURL(blob); preview.hidden = false; send.hidden = false; send.disabled = false;
    say('Looks good? Send it to the Hub.');
  }}
  cam.addEventListener('change', chosen); lib.addEventListener('change', chosen);
  send.addEventListener('click', () => {{
    if (!blob || busy || finished) return;
    busy = true; send.disabled = true; $('take').hidden = true; $('pick').hidden = true;
    bar.hidden = false; bar.value = 0; say('Sending…');
    const xhr = new XMLHttpRequest();
    xhr.open('POST', location.pathname.replace(/\\/$/, '') + '/photo');
    xhr.setRequestHeader('Content-Type', 'image/jpeg');
    xhr.timeout = 90000;
    xhr.upload.onprogress = (ev) => {{ if (ev.lengthComputable) bar.value = Math.round(ev.loaded / ev.total * 100); }};
    xhr.upload.onload = () => {{ bar.value = 100; say('Sent. The Hub is recognising your ingredients…'); }};
    const retry = (text) => {{ busy = false; bar.hidden = true; send.disabled = false; $('take').hidden = false; $('pick').hidden = false; say(text, 'err'); }};
    xhr.onload = () => {{
      let body = {{}}; try {{ body = JSON.parse(xhr.responseText); }} catch {{}}
      if (xhr.status === 200) {{ finished = true; busy = false; bar.hidden = true; send.hidden = true; say('Done. ' + (body.message || 'Check the Hub.'), 'ok'); return; }}
      if (body.retry) return retry(body.detail || 'That photo didn\\'t work. Try another one.');
      finished = true; busy = false; bar.hidden = true; send.hidden = true;
      say((body.detail || 'Something went wrong.') + ' Tap “Scan with phone” on the Hub to try again.', 'err');
    }};
    xhr.onerror = () => retry('The upload was interrupted. Check you are on the same Wi-Fi as the Hub, then tap Send again.');
    xhr.ontimeout = () => retry('The Hub took too long to answer. Tap Send to try again.');
    xhr.send(blob);
  }});
}})();
</script>
</body></html>"""
