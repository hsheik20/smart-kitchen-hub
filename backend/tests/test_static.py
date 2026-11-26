"""SKH_STATIC_DIR: optional same-origin frontend serving for the Pi kiosk (ADR-031)."""
import importlib

import pytest
from fastapi.testclient import TestClient

from app.config import parse_static_dir


@pytest.fixture
def built(tmp_path):
    """A minimal stand-in for frontend/dist."""
    (tmp_path / "index.html").write_text("<!doctype html><title>SKH</title><div id=root></div>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log('skh')")
    return tmp_path


def _client(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("SKH_STATIC_DIR", raising=False)
    else:
        monkeypatch.setenv("SKH_STATIC_DIR", str(value))
    import app.main as main
    return TestClient(importlib.reload(main).app)


@pytest.fixture(autouse=True)
def _restore_app(monkeypatch):
    yield
    # Leave app.main as the default (API-only) module for the other test files.
    monkeypatch.delenv("SKH_STATIC_DIR", raising=False)
    import app.main as main
    importlib.reload(main)


def test_unset_or_blank_means_api_only():
    assert parse_static_dir(None) is None
    assert parse_static_dir("   ") is None


def test_rejects_missing_dir_and_dir_without_index(tmp_path):
    with pytest.raises(ValueError):
        parse_static_dir(str(tmp_path / "nope"))
    with pytest.raises(ValueError):
        parse_static_dir(str(tmp_path))  # exists, but no index.html


def test_default_serves_api_only(monkeypatch):
    client = _client(monkeypatch, None)
    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 404


def test_serves_index_and_assets_when_set(monkeypatch, built):
    client = _client(monkeypatch, built)
    root = client.get("/")
    assert root.status_code == 200 and "<title>SKH</title>" in root.text
    assert client.get("/?mode=kiosk").status_code == 200
    assert client.get("/assets/app.js").text == "console.log('skh')"


def test_api_routes_take_precedence_over_frontend(monkeypatch, built):
    client = _client(monkeypatch, built)
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.post("/api/recipes/match", json={"inventory": []}).status_code == 200


def test_no_path_traversal_outside_static_dir(monkeypatch, built):
    (built.parent / "secret.txt").write_text("do not serve")
    client = _client(monkeypatch, built)
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"):
        response = client.get(path)
        assert "do not serve" not in response.text


def test_invalid_static_dir_fails_at_startup(monkeypatch, tmp_path):
    with pytest.raises(ValueError):
        _client(monkeypatch, tmp_path / "missing")
