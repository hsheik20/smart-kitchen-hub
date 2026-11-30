"""SKH-07 / M3.3: camera capture through the shared scan path (ADR-032, ADR-036). No real camera used."""
import asyncio
import base64
import builtins
import io
import os
import stat
import sys
import tempfile

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.camera import (CameraBusy, CameraError, CameraTimeout, CameraUnavailable, NoCamera, RpicamCamera,
                        camera_from_env)
from app.models import CameraStatus

JPEG = b"\xff\xd8\xff\xe0" + b"\x01" * 300 + b"\xff\xd9"
client = TestClient(main.app)


class FakeCamera:
    name = "fake"

    def __init__(self, data=JPEG, error=None, delay=0.0):
        self.data, self.error, self.delay, self.calls = data, error, delay, 0

    async def capture(self):
        self.calls += 1
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return self.data

    async def status(self):
        return CameraStatus(configured=True, available=True, message="Camera ready.")


@pytest.fixture
def camera():
    def use(cam):
        main.app.dependency_overrides[main.get_camera] = lambda: cam
        return cam
    yield use
    main.app.dependency_overrides.clear()


# ------------------------------------------------------------------ configuration
def test_camera_off_by_default_and_upload_offered():
    assert isinstance(camera_from_env(""), NoCamera) and isinstance(camera_from_env("off"), NoCamera)
    assert isinstance(camera_from_env("RPICAM"), RpicamCamera)
    with pytest.raises(ValueError):
        camera_from_env("webcam")
    assert client.get("/api/camera").json() == {"configured": False, "available": False, "busy": False,
                                                 "message": "No camera is set up on this device. Choose a photo instead."}
    r = client.post("/api/scans/capture")
    assert r.status_code == 503 and "Choose a photo" in r.json()["detail"]


def test_no_pi_packages_imported():
    assert not any(m.startswith(("picamera2", "libcamera")) for m in sys.modules)


def test_rpicam_command_writes_to_stdout_without_preview():
    argv = RpicamCamera().argv()
    assert argv[0] == "rpicam-still" and argv[argv.index("-o") + 1] == "-" and "-n" in argv
    assert argv[argv.index("--width") + 1] == "1536" and argv[argv.index("--thumb") + 1] == "none"


# ------------------------------------------------------------------ capture → shared scan path
def test_capture_runs_through_same_scan_path_with_preview(camera):
    cam = camera(FakeCamera())
    r = client.post("/api/scans/capture")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "camera" and body["simulated"] is True and "not analysed" in body["notice"]
    upload = client.post("/api/scans", content=JPEG, headers={"Content-Type": "image/jpeg"}).json()
    assert body["candidates"] == upload["candidates"]                       # identical recognition path
    assert body["image"] == {"media_type": "image/jpeg", "size_bytes": len(JPEG)}
    prefix = "data:image/jpeg;base64,"
    assert body["preview_data_url"].startswith(prefix) and base64.b64decode(body["preview_data_url"][len(prefix):]) == JPEG
    assert cam.calls == 1


def test_unusable_capture_is_502(camera):
    camera(FakeCamera(data=b"definitely not a jpeg" * 10))
    r = client.post("/api/scans/capture")
    assert r.status_code == 502 and "unusable image" in r.json()["detail"]


@pytest.mark.parametrize("error,status", [
    (CameraUnavailable("Camera not detected."), 503),
    (CameraTimeout("too long"), 504),
    (CameraBusy("in use"), 409),
    (CameraError("couldn't"), 502),
])
def test_capture_errors_map_to_status(camera, error, status):
    camera(FakeCamera(error=error))
    r = client.post("/api/scans/capture")
    assert r.status_code == status and r.json()["detail"] == error.message


def test_overlapping_captures_refused_and_lock_released(camera):
    cam = camera(FakeCamera(delay=0.3))

    async def two_at_once():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://t") as c:
            first = asyncio.create_task(c.post("/api/scans/capture"))
            await asyncio.sleep(0.05)
            busy_status = (await c.get("/api/camera")).json()
            second = await c.post("/api/scans/capture")
            return (await first).status_code, second.status_code, busy_status
    a, b, busy = asyncio.run(two_at_once())
    assert (a, b) == (200, 409) and busy["busy"] is True and cam.calls == 1
    cam.error, cam.delay = CameraTimeout("too long"), 0
    assert client.post("/api/scans/capture").status_code == 504              # lock released after success
    cam.error = None
    assert client.post("/api/scans/capture").status_code == 200              # ...and after a failure


def test_capture_writes_nothing_to_disk(camera, monkeypatch):
    camera(FakeCamera())

    def forbid(*a, **k):
        raise AssertionError("capture tried to touch the filesystem")
    for mod, name in [(builtins, "open"), (io, "open"), (os, "open"), (tempfile, "NamedTemporaryFile"),
                      (tempfile, "SpooledTemporaryFile"), (tempfile, "mkstemp")]:
        monkeypatch.setattr(mod, name, forbid)
    assert client.post("/api/scans/capture").status_code == 200


# ------------------------------------------------------------------ RpicamCamera against stand-in commands
def fake_rpicam(tmp_path, body: str):
    path = tmp_path / "rpicam-still"
    path.write_text(f"#!{sys.executable}\nimport sys, time\n{body}\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


def capture(binary, **kw):
    return asyncio.run(RpicamCamera(binary=binary, **kw).capture())


def test_rpicam_success_reads_stdout(tmp_path):
    binary = fake_rpicam(tmp_path, f"sys.stderr.write('Still capture image received\\n'); sys.stdout.buffer.write({JPEG!r})")
    assert capture(binary) == JPEG
    assert sorted(p.name for p in tmp_path.iterdir()) == ["rpicam-still"]   # no image file created


@pytest.mark.parametrize("stderr,exc,phrase", [
    ("ERROR: *** no cameras available ***", CameraUnavailable, "not detected"),
    ("failed to acquire camera: Device or resource busy", CameraBusy, "another program"),
    ("something unexpected", CameraError, "couldn't take a photo"),
])
def test_rpicam_failures_explained(tmp_path, stderr, exc, phrase):
    binary = fake_rpicam(tmp_path, f"sys.stderr.write({stderr!r}); sys.exit(255)")
    with pytest.raises(exc) as e:
        capture(binary)
    assert type(e.value) is exc and phrase in e.value.message


def test_rpicam_empty_output_is_error(tmp_path):
    with pytest.raises(CameraError, match="no image"):
        capture(fake_rpicam(tmp_path, "pass"))


def test_rpicam_timeout_kills_process(tmp_path):
    marker = tmp_path / "finished"
    binary = fake_rpicam(tmp_path, f"time.sleep(3); open({str(marker)!r}, 'w').write('x')")
    with pytest.raises(CameraTimeout):
        capture(binary, timeout_s=0.3)
    import time
    time.sleep(3.2)
    assert not marker.exists()                                               # killed, didn't run to completion


def test_rpicam_missing_binary_is_unavailable():
    with pytest.raises(CameraUnavailable, match="not installed"):
        capture("/nonexistent/rpicam-still")


def test_rpicam_status_detects_camera(tmp_path):
    ok = fake_rpicam(tmp_path, "print('Available cameras\\n-----------------\\n0 : imx708 [4608x2592]')")
    assert asyncio.run(RpicamCamera(binary=ok).status()).available is True
    none = tmp_path / "none"
    none.mkdir()
    missing = fake_rpicam(none, "sys.stderr.write('No cameras available!'); sys.exit(0)")
    st = asyncio.run(RpicamCamera(binary=missing).status())
    assert st.configured is True and st.available is False and "not detected" in st.message
