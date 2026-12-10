"""Side window for "Cook from the original" (split-screen cooking, ADR-050).

On the Raspberry Pi the backend can open a recipe's original web page in a second Chromium window.
The labwc window rule for the browser profile directory "SKHOriginal" snaps that window to the
right half of the screen and keeps it above the kiosk (device/README.md); the Hub lays itself out
in the left half while it is open.

Safety rules (owner, Dec 4–5):
- Off unless SKH_SPLIT=on, and only where a browser and the desktop's Wayland display exist. On a
  Mac, in tests, CI and on Render it is simply unavailable and the app keeps the QR code.
- Only a recipe the registry knows can be opened, and only at the address its provider gave
  (the same address the QR code shows). Nothing in a request is used as a URL, path or argument.
- http(s) only, no credentials in the address, never this device or the local network.
- No shell: a fixed argument list. The browser gets a minimal environment, so no API keys reach it.
- One side window at a time, with its own private profile folder on the device.
- Closing stops only processes this module started, or browser processes running with this module's
  own profile folder. The kiosk (default profile) is never matched, so it is never stopped.
"""
from __future__ import annotations

import ipaddress
import logging
import os
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, Literal, NamedTuple, Optional, Protocol
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from .models import Recipe

log = logging.getLogger("skh.sidewindow")

PROFILE_DIRECTORY = "SKHOriginal"     # labwc matches the window's app_id "chrome-<site>-SKHOriginal"
MAX_URL_LENGTH = 2048
CLOSE_WAIT_S = 3.0
START_CHECK_S = 0.4                   # a browser that exits this fast did not open a window

OFF_MESSAGE = "Split-screen cooking isn't turned on on this device. Scan the QR code to open the original on your phone."


class SideWindowStatus(BaseModel):
    enabled: bool                     # this device can open a side window right now
    open: bool
    recipe_id: Optional[str] = None
    url: Optional[str] = None
    showing: Optional[Literal["provider", "original"]] = None   # the recipe source's own page, or the creator's site
    site_name: Optional[str] = None                              # the website shown on the right, e.g. "TheMealDB"
    message: str


class SideWindowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipe_id: str = Field(min_length=1, max_length=200)


class SideWindowError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def safe_url(raw: Optional[str]) -> Optional[str]:
    """The address if it is a public http(s) web address the side window may open, else None."""
    if not raw or len(raw) > MAX_URL_LENGTH or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in raw):
        return None
    try:
        parts = urlsplit(raw)
        host = parts.hostname
        _ = parts.port                  # raises ValueError for a malformed port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host or parts.username is not None or parts.password is not None:
        return None
    host = host.lower().rstrip(".")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan")) or ("." not in host and ":" not in host):
        return None
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return raw
    return None if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_unspecified or ip.is_multicast) else raw


class SidePage(NamedTuple):
    url: str
    showing: Literal["provider", "original"]
    site_name: str


THEMEALDB_HOSTS = ("themealdb.com",)


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def side_window_page(recipe: Recipe) -> Optional[SidePage]:
    """Which page the side window shows for a recipe. Sample recipes have none.

    TheMealDB recipes (ADR-053): TheMealDB's own page for the meal, which always opens straight to the
    recipe. Its "source" links point at publishers' sites that may have expired, moved or put a consent
    wall or survey first (Dec 6: one had become a parked domain serving an age/gender survey). The
    creator's address stays in the attribution and the QR code. Only a themealdb.com address qualifies.
    Other providers: the original page the provider names, else the provider's own page (ADR-050)."""
    src = recipe.source
    if src.is_sample_data:
        return None
    if src.provider == "themealdb" and src.url:
        page = safe_url(str(src.url))
        if page and any(_host(page) == h or _host(page).endswith("." + h) for h in THEMEALDB_HOSTS):
            return SidePage(page, "provider", "TheMealDB")
    raw = src.original_url or src.url
    page = safe_url(str(raw)) if raw else None
    if page is None:
        return None
    if src.original_url and raw == src.original_url:
        return SidePage(page, "original", src.publisher or _host(page).removeprefix("www."))
    return SidePage(page, "provider", src.name)


class Proc(Protocol):
    pid: int

    def poll(self) -> Optional[int]: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...

    def wait(self, timeout: Optional[float] = None) -> int: ...


Launcher = Callable[[list[str], dict[str, str]], Proc]


def _popen(argv: list[str], env: dict[str, str]) -> Proc:
    # No shell; own session so it outlives nothing it shouldn't and never shares our terminal.
    return subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)


def profile_browser_pids(profile_dir: Path, proc_root: Path = Path("/proc")) -> list[int]:
    """Main browser processes (not helpers) of this user running with exactly our profile folder.
    Linux only; elsewhere there is no /proc and the list is empty."""
    flag = f"--user-data-dir={profile_dir}".encode()
    pids: list[int] = []
    if not proc_root.is_dir():
        return pids
    uid = os.getuid() if hasattr(os, "getuid") else None
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            if uid is not None and entry.stat().st_uid != uid:
                continue
            argv = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if flag in argv and not any(a.startswith(b"--type=") for a in argv):
            pids.append(int(entry.name))
    return pids


def find_wayland(env: dict[str, str]) -> Optional[tuple[str, str]]:
    """(XDG_RUNTIME_DIR, WAYLAND_DISPLAY) of the desktop session, found the same way as device/kiosk.sh."""
    if not hasattr(os, "getuid"):
        return None
    runtime = env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    display = env.get("WAYLAND_DISPLAY") or "wayland-0"
    if "/" in display:
        return None
    return (runtime, display) if Path(runtime, display).is_socket() else None


class SideWindow:
    def __init__(self, *, enabled: bool, browser: Optional[str], profile_dir: Path,
                 display: Optional[tuple[str, str]], launcher: Launcher = _popen,
                 find_pids: Optional[Callable[[], list[int]]] = None,
                 kill_pid: Callable[[int, int], None] = os.kill, sleep: Callable[[float], None] = time.sleep,
                 find_display: Optional[Callable[[], Optional[tuple[str, str]]]] = None):
        self.configured = enabled
        self.browser = browser
        self.profile_dir = profile_dir
        self.display = display
        # Looks for the desktop again whenever split screen is checked or opened (Dec 9). After a reboot the
        # backend service starts a few seconds before the desktop, so a startup-only check left split screen
        # off until the backend was restarted by hand.
        self._find_display = find_display
        self._launch = launcher
        self._find_pids = find_pids or (lambda: profile_browser_pids(profile_dir))
        self._kill_pid = kill_pid
        self._sleep = sleep
        self._lock = threading.Lock()
        self._proc: Optional[Proc] = None
        self._recipe_id: Optional[str] = None
        self._url: Optional[str] = None
        self._page: tuple[Optional[str], Optional[str]] = (None, None)   # (showing, site_name)

    # ------------------------------------------------------------ state
    def _unavailable_reason(self) -> Optional[str]:
        if not self.configured:
            return OFF_MESSAGE
        if not self.browser:
            return "Split-screen cooking needs Chromium, which wasn't found on this device."
        if self._find_display is not None:
            self.display = self._find_display()      # one socket check; follows the desktop starting or stopping
        if not self.display:
            return "Split-screen cooking needs the touchscreen desktop, which isn't running."
        return None

    def _alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def status(self) -> SideWindowStatus:
        with self._lock:
            return self._status()

    def _status(self) -> SideWindowStatus:
        reason = self._unavailable_reason()
        if reason:
            return SideWindowStatus(enabled=False, open=False, message=reason)
        if self._alive():
            return SideWindowStatus(enabled=True, open=True, recipe_id=self._recipe_id, url=self._url,
                                    showing=self._page[0], site_name=self._page[1],
                                    message="The original recipe is open on the right.")
        self._proc = self._recipe_id = self._url = None
        if self._find_pids():           # left over from before a backend restart
            return SideWindowStatus(enabled=True, open=True, message="A website window is open on the right.")
        return SideWindowStatus(enabled=True, open=False, message="No website is open.")

    # ------------------------------------------------------------ actions
    def open(self, recipe_id: str, url: str, showing: Literal["provider", "original"] = "original",
             site_name: Optional[str] = None) -> SideWindowStatus:
        address = safe_url(url)
        if address is None:
            raise SideWindowError(409, "This recipe's address can't be opened here.")
        with self._lock:
            reason = self._unavailable_reason()
            if reason:
                raise SideWindowError(503, reason)
            self._close()                            # one window at a time
            runtime, display = self.display          # type: ignore[misc]
            self.profile_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            argv = [self.browser, "--ozone-platform=wayland", f"--user-data-dir={self.profile_dir}",  # type: ignore[list-item]
                    f"--profile-directory={PROFILE_DIRECTORY}", "--no-first-run", "--noerrdialogs",
                    "--password-store=basic", f"--app={address}"]
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", ""),
                   "LANG": os.environ.get("LANG", "C.UTF-8"), "XDG_RUNTIME_DIR": runtime,
                   "WAYLAND_DISPLAY": display, "XDG_SESSION_TYPE": "wayland"}
            if os.environ.get("DBUS_SESSION_BUS_ADDRESS"):     # the desktop's message bus (not a secret)
                env["DBUS_SESSION_BUS_ADDRESS"] = os.environ["DBUS_SESSION_BUS_ADDRESS"]
            try:
                proc = self._launch(argv, env)
            except OSError as exc:
                log.warning("side window did not start: %s", exc.__class__.__name__)
                raise SideWindowError(502, "The website window couldn't be opened.") from None
            self._sleep(START_CHECK_S)
            if proc.poll() is not None:
                raise SideWindowError(502, "The website window closed straight away. Try again, or scan the QR code.")
            self._proc, self._recipe_id, self._url, self._page = proc, recipe_id, address, (showing, site_name)
            return self._status()

    def close(self) -> SideWindowStatus:
        with self._lock:
            self._close()
            return self._status()

    def _close(self) -> None:
        proc, self._proc, self._recipe_id, self._url = self._proc, None, None, None
        self._page = (None, None)
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=CLOSE_WAIT_S)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=CLOSE_WAIT_S)
        own = proc.pid if proc is not None else None
        for pid in self._find_pids():                # e.g. a window left from before a restart
            if pid != own:
                try:
                    self._kill_pid(pid, signal.SIGTERM)
                except OSError:
                    pass


def side_window_from_env(env: Optional[dict[str, str]] = None) -> SideWindow:
    env = dict(os.environ if env is None else env)
    enabled = env.get("SKH_SPLIT", "").strip().lower() == "on"
    browser = (shutil.which("chromium") or shutil.which("chromium-browser")) if enabled else None
    config_home = Path(env.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return SideWindow(enabled=enabled, browser=browser, profile_dir=config_home / "skh-original",
                      display=find_wayland(env) if enabled else None,
                      find_display=(lambda: find_wayland(env)) if enabled else None)
