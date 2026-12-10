"""Split-screen side window (ADR-050). No browser is started: the launcher, /proc and kill are fakes."""
from __future__ import annotations

import shutil
import signal
import socket
import subprocess
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.data import RECIPES
from app.main import app, get_registry, get_side_window
from app.sidewindow import (OFF_MESSAGE, PROFILE_DIRECTORY, SideWindow, SideWindowError, find_wayland, side_window_page,
                            profile_browser_pids, safe_url, side_window_from_env)

URL = "https://www.example-recipes.com/recipes/teriyaki-chicken"


class FakeProc:
    def __init__(self, pid, exits_at_once=False):
        self.pid = pid
        self.code = 0 if exits_at_once else None
        self.terminated = False
        self.killed = False

    def poll(self):
        return self.code

    def terminate(self):
        self.terminated = True
        self.code = -15

    def kill(self):
        self.killed = True
        self.code = -9

    def wait(self, timeout=None):
        return self.code


class Launcher:
    def __init__(self, exits_at_once=False, error=None):
        self.calls = []
        self.procs = []
        self.exits_at_once = exits_at_once
        self.error = error

    def __call__(self, argv, env):
        if self.error:
            raise self.error
        self.calls.append((argv, env))
        self.procs.append(FakeProc(1000 + len(self.procs), self.exits_at_once))
        return self.procs[-1]


def make(tmp_path, launcher=None, *, enabled=True, browser="/usr/bin/chromium", display=("/run/user/1000", "wayland-0"),
         pids=None, killed=None):
    pids = [] if pids is None else pids
    killed = [] if killed is None else killed
    return SideWindow(enabled=enabled, browser=browser, profile_dir=tmp_path / "skh-original", display=display,
                      launcher=launcher or Launcher(), find_pids=lambda: list(pids),
                      kill_pid=lambda pid, sig: killed.append((pid, sig)), sleep=lambda s: None)


# ------------------------------------------------------------------ which addresses may open
@pytest.mark.parametrize("url", [URL, "http://themealdb.com/meal/52772", "https://www.bbcgoodfood.com/recipes/x?y=1#z",
                                 "https://8.8.8.8/recipe"])
def test_public_web_addresses_are_allowed(url):
    assert safe_url(url) == url


@pytest.mark.parametrize("url", [
    "javascript:alert(1)", "file:///etc/passwd", "ftp://example.com/x", "data:text/html,hi", "chrome://settings",
    "http://localhost:8000/", "http://127.0.0.1:8000/api/side-window/close", "http://[::1]/", "http://0.0.0.0/",
    "http://192.168.1.20/", "http://10.0.0.5/", "http://169.254.1.1/", "http://smart-kitchen-hub.local/", "http://intranet/",
    "https://user:pw@example.com/", "https://example.com/a b", "https://example.com/\nx", "https://example.com:99999/",
    "https://example.com/" + "a" * 2100, "", None, "--app=https://example.com",
])
def test_unsafe_or_local_addresses_are_refused(url):
    assert safe_url(url) is None


def _with_source(**changes):
    seed = RECIPES[0]
    return seed.model_copy(update={"source": seed.source.model_copy(update={"is_sample_data": False, **changes})})


def test_sample_recipes_have_no_page():
    assert side_window_page(RECIPES[0]) is None


def test_themealdb_recipes_open_themealdb_own_page_not_the_publisher_link():
    # Dec 6: the publisher link for Chicken Congee had become a parked domain showing an age/gender survey.
    r = _with_source(provider="themealdb", name="TheMealDB", url="https://www.themealdb.com/meal/52956",
                     original_url="https://sueandgambo.com/pages/chicken-congee", creator=None, publisher=None)
    page = side_window_page(r)
    assert page == ("https://www.themealdb.com/meal/52956", "provider", "TheMealDB")
    assert str(r.source.original_url) == "https://sueandgambo.com/pages/chicken-congee"   # attribution untouched


def test_themealdb_without_a_creator_link_also_opens_its_page():
    r = _with_source(provider="themealdb", name="TheMealDB", url="https://www.themealdb.com/meal/52772", original_url=None)
    assert side_window_page(r).url == "https://www.themealdb.com/meal/52772"


@pytest.mark.parametrize("url", ["https://themealdb.com.evil.example/meal/1", "https://evil.example/www.themealdb.com/meal/1",
                                 "http://127.0.0.1/meal/1"])
def test_only_a_real_themealdb_address_counts_as_its_page(url):
    r = _with_source(provider="themealdb", name="TheMealDB", url=url, original_url=URL)
    page = side_window_page(r)
    assert page is None or page.url != url
    if page:
        assert page == (URL, "original", "example-recipes.com")


def test_other_providers_keep_opening_the_original_page():
    tp = _with_source(provider="tinyplates", name="Tiny Plates", url="https://tinyplates.example/r/9",
                      original_url="https://www.directoalpaladar.com/recetas/x", publisher="Directo al Paladar")
    assert side_window_page(tp) == ("https://www.directoalpaladar.com/recetas/x", "original", "Directo al Paladar")
    no_pub = _with_source(provider="otherdb", name="Other DB", url="https://otherdb.example/r/1", original_url=URL, publisher=None)
    assert side_window_page(no_pub) == (URL, "original", "example-recipes.com")
    page_only = _with_source(provider="otherdb", name="Other DB", url="https://otherdb.example/r/1", original_url=None)
    assert side_window_page(page_only) == ("https://otherdb.example/r/1", "provider", "Other DB")


# ------------------------------------------------------------------ availability
def test_off_unless_configured_and_ready(tmp_path):
    off = make(tmp_path, enabled=False)
    assert off.status().enabled is False and off.status().message == OFF_MESSAGE
    with pytest.raises(SideWindowError) as e:
        off.open("themealdb:1", URL)
    assert e.value.status == 503
    assert "Chromium" in make(tmp_path, browser=None).status().message
    assert "desktop" in make(tmp_path, display=None).status().message


def test_from_env_is_off_by_default(monkeypatch):
    assert side_window_from_env({}).configured is False
    sw = side_window_from_env({"SKH_SPLIT": "on", "XDG_CONFIG_HOME": "/home/pi/.config"})
    assert sw.configured is True and sw.profile_dir == Path("/home/pi/.config/skh-original")


def test_find_wayland_needs_the_session_socket():
    short = Path(tempfile.mkdtemp(prefix="skh", dir="/tmp"))   # Unix socket paths must be short (macOS)
    s = socket.socket(socket.AF_UNIX)
    try:
        assert find_wayland({"XDG_RUNTIME_DIR": str(short)}) is None
        s.bind(str(short / "wayland-0"))
        assert find_wayland({"XDG_RUNTIME_DIR": str(short)}) == (str(short), "wayland-0")
        assert find_wayland({"XDG_RUNTIME_DIR": str(short), "WAYLAND_DISPLAY": "../x"}) is None
    finally:
        s.close()
        shutil.rmtree(short, ignore_errors=True)


def test_desktop_that_starts_after_the_backend_is_found_without_a_restart(tmp_path):
    # Reboot regression (Dec 9): the service started at 22:10:41, the desktop at 22:10:46.
    desktop = {"socket": None}
    launcher = Launcher()
    sw = SideWindow(enabled=True, browser="/usr/bin/chromium", profile_dir=tmp_path / "skh-original", display=None,
                    launcher=launcher, find_pids=lambda: [], kill_pid=lambda pid, sig: None, sleep=lambda s: None,
                    find_display=lambda: desktop["socket"])
    assert sw.status().enabled is False and "desktop" in sw.status().message
    with pytest.raises(SideWindowError) as e:
        sw.open("themealdb:1", URL)
    assert e.value.status == 503 and launcher.calls == []
    desktop["socket"] = ("/run/user/1000", "wayland-0")          # the desktop is up now
    assert sw.status().enabled is True
    assert sw.open("themealdb:1", URL).open is True
    assert launcher.calls[0][1]["WAYLAND_DISPLAY"] == "wayland-0"
    sw.close()
    desktop["socket"] = None                                      # desktop gone again: reported, nothing launched
    assert sw.status().enabled is False


def test_from_env_finds_a_desktop_socket_created_after_startup():
    short = Path(tempfile.mkdtemp(prefix="skh", dir="/tmp"))   # Unix socket paths must be short (macOS)
    s = socket.socket(socket.AF_UNIX)
    try:
        sw = side_window_from_env({"SKH_SPLIT": "on", "XDG_RUNTIME_DIR": str(short), "XDG_CONFIG_HOME": str(short)})
        if sw.browser is None:
            sw.browser = "/usr/bin/chromium"                       # a Mac without Chromium on PATH
        assert sw.status().enabled is False
        s.bind(str(short / "wayland-0"))
        assert sw.status().enabled is True and sw.display == (str(short), "wayland-0")
    finally:
        s.close()
        shutil.rmtree(short, ignore_errors=True)


def test_off_setting_never_looks_for_a_desktop():
    assert side_window_from_env({"SKH_SPLIT": "off"})._find_display is None


# ------------------------------------------------------------------ opening
def test_open_uses_a_fixed_argument_list_and_a_minimal_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-should-not-leak")
    monkeypatch.setenv("TINYPLATES_API_KEY", "secret-should-not-leak")
    launcher = Launcher()
    sw = make(tmp_path, launcher)
    st = sw.open("themealdb:52772", URL)
    assert st.open and st.recipe_id == "themealdb:52772" and st.url == URL
    argv, env = launcher.calls[0]
    assert argv == ["/usr/bin/chromium", "--ozone-platform=wayland", f"--user-data-dir={tmp_path / 'skh-original'}",
                    f"--profile-directory={PROFILE_DIRECTORY}", "--no-first-run", "--noerrdialogs", "--password-store=basic",
                    f"--app={URL}"]
    assert {"PATH", "HOME", "LANG", "XDG_RUNTIME_DIR", "WAYLAND_DISPLAY", "XDG_SESSION_TYPE"} <= set(env) <= {
        "PATH", "HOME", "LANG", "XDG_RUNTIME_DIR", "WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "DBUS_SESSION_BUS_ADDRESS"}
    assert "secret" not in repr(env)
    assert (tmp_path / "skh-original").is_dir() and ((tmp_path / "skh-original").stat().st_mode & 0o777) == 0o700


def test_open_refuses_an_unsafe_address_without_launching(tmp_path):
    launcher = Launcher()
    with pytest.raises(SideWindowError) as e:
        make(tmp_path, launcher).open("x:1", "http://127.0.0.1:8000/")
    assert e.value.status == 409 and launcher.calls == []


def test_only_one_window_at_a_time(tmp_path):
    launcher = Launcher()
    sw = make(tmp_path, launcher)
    sw.open("themealdb:1", URL)
    sw.open("themealdb:2", "https://example.org/b")
    assert launcher.procs[0].terminated and not launcher.procs[1].terminated
    assert sw.status().recipe_id == "themealdb:2"


@pytest.mark.parametrize("launcher, fragment", [(Launcher(exits_at_once=True), "closed straight away"),
                                                (Launcher(error=FileNotFoundError("chromium")), "couldn't be opened")])
def test_a_browser_that_does_not_start_is_reported(tmp_path, launcher, fragment):
    sw = make(tmp_path, launcher)
    with pytest.raises(SideWindowError) as e:
        sw.open("themealdb:1", URL)
    assert e.value.status == 502 and fragment in e.value.message and sw.status().open is False


# ------------------------------------------------------------------ closing
def test_close_stops_only_the_side_window(tmp_path):
    launcher, killed = Launcher(), []
    sw = make(tmp_path, launcher, killed=killed)
    sw.open("themealdb:1", URL)
    st = sw.close()
    assert launcher.procs[0].terminated and st.open is False and st.recipe_id is None and killed == []
    assert sw.close().open is False                       # closing twice is fine


def test_closed_with_the_title_bar_x_is_noticed(tmp_path):
    launcher = Launcher()
    sw = make(tmp_path, launcher)
    sw.open("themealdb:1", URL)
    launcher.procs[0].code = 0                            # the user tapped × on the window
    assert sw.status().open is False


def test_a_browser_that_ignores_terminate_is_killed(tmp_path):
    class Stubborn(FakeProc):
        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            if not self.killed:
                raise subprocess.TimeoutExpired("chromium", timeout)
            return -9

    p = Stubborn(7)
    sw = make(tmp_path, launcher=lambda argv, env: p)
    sw.open("themealdb:1", URL)
    sw.close()
    assert p.terminated and p.killed


def test_window_left_from_before_a_restart_is_reported_and_closed(tmp_path):
    pids, killed = [4147], []
    sw = make(tmp_path, pids=pids, killed=killed)
    assert sw.status().open is True and sw.status().recipe_id is None
    sw.close()
    assert killed == [(4147, signal.SIGTERM)]


def _fake_proc(root: Path, pid: int, argv: list[str]):
    d = root / str(pid)
    d.mkdir()
    (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")


def test_profile_matching_never_includes_the_kiosk(tmp_path):
    root, prof = tmp_path / "proc", tmp_path / "skh-original"
    root.mkdir()
    _fake_proc(root, 3050, ["/usr/lib/chromium/chromium", "--app=http://127.0.0.1:8000/?mode=kiosk", "--start-maximized"])
    _fake_proc(root, 4147, ["/usr/lib/chromium/chromium", f"--user-data-dir={prof}", f"--app={URL}"])
    _fake_proc(root, 4172, ["/usr/lib/chromium/chromium", "--type=zygote", f"--user-data-dir={prof}"])
    _fake_proc(root, 4200, ["/usr/lib/chromium/chromium", f"--user-data-dir={prof}-test", f"--app={URL}"])
    _fake_proc(root, 5000, ["bash", "-c", f"echo --user-data-dir={prof}"])
    (root / "self").mkdir()
    assert profile_browser_pids(prof, root) == [4147]
    assert profile_browser_pids(prof, tmp_path / "no-proc") == []


# ------------------------------------------------------------------ API
class OneRecipeRegistry:
    def __init__(self, recipe):
        self.recipe = recipe

    def get(self, recipe_id):
        return self.recipe if recipe_id == self.recipe.id else None


def _external():
    seed = RECIPES[0]
    return seed.model_copy(update={"id": "themealdb:52772", "source": seed.source.model_copy(update={
        "provider": "themealdb", "name": "TheMealDB", "is_sample_data": False, "url": "https://www.themealdb.com/meal/52772",
        "original_url": URL})})


def test_api_is_off_by_default():
    c = TestClient(app)
    st = c.get("/api/side-window").json()
    assert st["enabled"] is False and st["open"] is False and "QR code" in st["message"]
    assert c.post("/api/side-window/open", json={"recipe_id": "seed:zucchini-rice"}).status_code == 503
    assert c.post("/api/side-window/close").json()["open"] is False


def test_api_opens_only_known_recipes_at_their_own_address(tmp_path):
    launcher = Launcher()
    sw = make(tmp_path, launcher)
    app.dependency_overrides[get_side_window] = lambda: sw
    app.dependency_overrides[get_registry] = lambda: OneRecipeRegistry(_external())
    try:
        c = TestClient(app)
        assert c.post("/api/side-window/open", json={"recipe_id": "themealdb:999"}).status_code == 404
        assert c.post("/api/side-window/open", json={"recipe_id": "themealdb:52772", "url": "https://evil.example"}).status_code == 422
        assert c.post("/api/side-window/open", json={"recipe_id": ""}).status_code == 422
        r = c.post("/api/side-window/open", json={"recipe_id": "themealdb:52772"})
        mdb = "https://www.themealdb.com/meal/52772"
        assert r.status_code == 200 and r.json()["open"] and r.json()["url"] == mdb
        assert r.json()["showing"] == "provider" and r.json()["site_name"] == "TheMealDB"
        assert launcher.calls[-1][0][-1] == f"--app={mdb}"                  # not the publisher link
        st = c.get("/api/side-window").json()
        assert st["recipe_id"] == "themealdb:52772" and st["site_name"] == "TheMealDB"
        assert c.post("/api/side-window/close").json()["open"] is False and launcher.procs[-1].terminated
    finally:
        app.dependency_overrides.clear()


def test_api_sample_recipe_has_nothing_to_open(tmp_path):
    app.dependency_overrides[get_side_window] = lambda: make(tmp_path)
    try:
        r = TestClient(app).post("/api/side-window/open", json={"recipe_id": "seed:zucchini-rice"})
        assert r.status_code == 409 and "no original web page" in r.json()["detail"]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("headers", [{"Origin": "https://www.themealdb.com"}, {"Sec-Fetch-Site": "cross-site"},
                                     {"Origin": "null"}])
def test_a_website_cannot_open_or_close_the_window(tmp_path, headers):
    launcher = Launcher()
    sw = make(tmp_path, launcher)
    app.dependency_overrides[get_side_window] = lambda: sw
    app.dependency_overrides[get_registry] = lambda: OneRecipeRegistry(_external())
    try:
        c = TestClient(app)
        assert c.post("/api/side-window/open", json={"recipe_id": "themealdb:52772"}, headers=headers).status_code == 403
        assert c.post("/api/side-window/close", headers=headers).status_code == 403
        assert launcher.calls == []
        ok = c.post("/api/side-window/open", json={"recipe_id": "themealdb:52772"},
                    headers={"Origin": "http://testserver", "Sec-Fetch-Site": "same-origin"})
        assert ok.status_code == 200
    finally:
        app.dependency_overrides.clear()
