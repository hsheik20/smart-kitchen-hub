"""Camera capture for scans (SKH-07, ADR-032/036).

The backend runs the Raspberry Pi's own `rpicam-still` command and reads the JPEG
from its stdout (`-o -`), so no image file is ever written. No Raspberry Pi Python
package is imported here or in tests; on a Mac, Render or in tests the camera is
simply "not configured" and the UI offers photo upload instead.

Enabled only by `SKH_CAMERA=rpicam` (set in device/skh-backend.service). Captured
bytes go through the same `run_scan` validation and (simulated) recognition as
uploads.
"""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Protocol

from .models import CameraStatus

log = logging.getLogger("skh.camera")


class CameraError(Exception):
    """A capture problem with a user-facing message and the HTTP status to report."""

    status = 502

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class CameraUnavailable(CameraError):
    status = 503


class CameraTimeout(CameraError):
    status = 504


class CameraBusy(CameraError):
    status = 409


class CameraAdapter(Protocol):
    name: str

    async def capture(self) -> bytes: ...

    async def status(self) -> CameraStatus: ...


NOT_CONFIGURED = "No camera is set up on this device. Choose a photo instead."


class NoCamera:
    """Default everywhere except the Pi: capture is unavailable, upload still works."""

    name = "none"

    async def capture(self) -> bytes:
        raise CameraUnavailable(NOT_CONFIGURED)

    async def status(self) -> CameraStatus:
        return CameraStatus(configured=False, available=False, message=NOT_CONFIGURED)


async def _run(argv: list[str], timeout_s: float) -> tuple[int, bytes, bytes]:
    """Run a command without a shell; kill it if it exceeds the timeout."""
    try:
        proc = await asyncio.create_subprocess_exec(*argv, stdin=asyncio.subprocess.DEVNULL,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    except FileNotFoundError:
        raise CameraUnavailable("Camera software (rpicam-still) is not installed on this device.") from None
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout_s)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise CameraTimeout("The camera took too long to respond. Try again; if it keeps happening, restart the hub.") from None
    return proc.returncode or 0, out, err


def _explain_failure(stderr: bytes) -> CameraError:
    text = stderr.decode(errors="replace").lower()
    if "no cameras available" in text:
        return CameraUnavailable("Camera not detected. Check that it's connected, then try again, or choose a photo.")
    if "busy" in text or "in use" in text:
        return CameraBusy("The camera is being used by another program. Close it and try again.")
    return CameraError("The camera couldn't take a photo. Try again, or choose a photo instead.")


class RpicamCamera:
    """Captures with `rpicam-still` to stdout. Settings suit a quick, sharp kitchen snapshot."""

    name = "rpicam"

    def __init__(self, binary: str = "rpicam-still", width: int = 1536, height: int = 864,
                 settle_ms: int = 1500, quality: int = 85, timeout_s: float = 15.0):
        self.binary, self.width, self.height = binary, width, height
        self.settle_ms, self.quality, self.timeout_s = settle_ms, quality, timeout_s

    def argv(self) -> list[str]:
        # -n: no preview window on the kiosk screen; -t: time for exposure/white balance/autofocus to settle;
        # 1536x864 is the IMX708's fast binned mode; --thumb none: no embedded thumbnail; -o -: JPEG to stdout.
        return [self.binary, "-n", "-t", str(self.settle_ms), "--width", str(self.width), "--height", str(self.height),
                "-q", str(self.quality), "--thumb", "none", "-o", "-"]

    async def capture(self) -> bytes:
        code, out, err = await _run(self.argv(), self.timeout_s)
        if code != 0:
            log.warning("rpicam-still exited %s: %s", code, err.decode(errors="replace").strip()[-300:])
            raise _explain_failure(err)
        if not out:
            raise CameraError("The camera returned no image. Try again, or choose a photo instead.")
        return out

    async def status(self) -> CameraStatus:
        try:
            code, out, err = await _run([self.binary, "--list-cameras"], 10.0)
        except CameraError as exc:
            return CameraStatus(configured=True, available=False, message=exc.message)
        listing = (out + err).decode(errors="replace")
        if code == 0 and "available cameras" in listing.lower() and "no cameras available" not in listing.lower():
            return CameraStatus(configured=True, available=True, message="Camera ready.")
        return CameraStatus(configured=True, available=False,
                            message="Camera not detected. Check that it's connected, or choose a photo.")


def camera_from_env(raw: str | None = None) -> CameraAdapter:
    value = (os.environ.get("SKH_CAMERA") if raw is None else raw) or ""
    value = value.strip().lower()
    if value in ("", "off", "none"):
        return NoCamera()
    if value == "rpicam":
        return RpicamCamera()
    raise ValueError(f"SKH_CAMERA {value!r} is not supported; use 'rpicam' or leave it unset")
