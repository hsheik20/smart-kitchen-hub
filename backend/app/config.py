"""Deployment settings read from environment variables (no secrets live here).

CORS_ORIGINS — comma-separated list of browser origins allowed to call the API,
e.g. "https://your-frontend.onrender.com". When unset, only the local Vite dev
and preview origins are allowed. A wildcard ("*") is refused so a production
deployment can't accidentally accept every origin (ADR-028).

SKH_STATIC_DIR — optional path to the built frontend (frontend/dist). When set,
the backend also serves the frontend from the same origin, as on the Raspberry Pi
kiosk (ADR-031). Unset = API only, as in development, tests and on Render.
"""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit

DEV_ORIGINS = [
    "http://localhost:5173", "http://127.0.0.1:5173",   # npm run dev
    "http://localhost:4173", "http://127.0.0.1:4173",   # npm run preview
]


def parse_origins(raw: str | None) -> list[str]:
    """Parse CORS_ORIGINS. Empty/unset → local dev origins. Raises ValueError on '*' or malformed values."""
    if raw is None or not raw.strip():
        return list(DEV_ORIGINS)
    origins: list[str] = []
    for item in raw.split(","):
        origin = item.strip().rstrip("/")
        if not origin:
            continue
        if origin == "*":
            raise ValueError("CORS_ORIGINS must list explicit origins; '*' is not allowed")
        parts = urlsplit(origin)
        if parts.scheme not in ("http", "https") or not parts.netloc or parts.path or parts.query or parts.fragment:
            raise ValueError(f"CORS_ORIGINS entry {item.strip()!r} must look like https://host[:port] with no path")
        if origin not in origins:
            origins.append(origin)
    return origins


def cors_origins() -> list[str]:
    return parse_origins(os.environ.get("CORS_ORIGINS"))


def parse_static_dir(raw: str | None) -> Path | None:
    """Parse SKH_STATIC_DIR (ADR-031). Empty/unset → None (API only, the default).

    When set, it must be an existing directory containing index.html (a production
    `npm run build` output); otherwise startup fails loudly instead of serving nothing.
    The value comes from the operator's environment, never from a request.
    """
    if raw is None or not raw.strip():
        return None
    path = Path(raw.strip()).expanduser().resolve()
    if not path.is_dir():
        raise ValueError(f"SKH_STATIC_DIR {raw.strip()!r} is not a directory")
    if not (path / "index.html").is_file():
        raise ValueError(f"SKH_STATIC_DIR {raw.strip()!r} has no index.html — run `npm run build` and copy frontend/dist")
    return path


def static_dir() -> Path | None:
    return parse_static_dir(os.environ.get("SKH_STATIC_DIR"))


KNOWN_RECIPE_SOURCES = {"themealdb", "tinyplates", "wikibooks"}   # wikibooks: library only (ADR-058)


def parse_recipe_sources(raw: str | None) -> list[str]:
    """Parse SKH_RECIPE_SOURCES (ADR-041/042): comma-separated online recipe sources to turn on.

    Empty/unset → none: only the offline sample recipes, as in tests, CI and on Render. The sample
    recipes are always on. Unknown names fail startup loudly instead of being silently ignored.
    """
    sources: list[str] = []
    for item in (raw or "").split(","):
        name = item.strip().lower()
        if not name:
            continue
        if name not in KNOWN_RECIPE_SOURCES:
            raise ValueError(f"SKH_RECIPE_SOURCES: unknown source {item.strip()!r}; known: {sorted(KNOWN_RECIPE_SOURCES)}")
        if name not in sources:
            sources.append(name)
    return sources


def recipe_sources() -> list[str]:
    return parse_recipe_sources(os.environ.get("SKH_RECIPE_SOURCES"))


def parse_library_path(raw: str | None) -> Path | None:
    """Parse SKH_RECIPE_LIBRARY (ADR-054): the recipe library's SQLite file. Empty/unset → no library
    (tests, CI, Render). It must be an absolute path ending in .sqlite3 (after expanding ~), so a typo
    can't write a database somewhere unexpected. Comes from the operator's environment, never a request."""
    if raw is None or not raw.strip():
        return None
    path = Path(raw.strip()).expanduser()
    if not path.is_absolute() or path.suffix != ".sqlite3":
        raise ValueError(f"SKH_RECIPE_LIBRARY {raw.strip()!r} must be an absolute path ending in .sqlite3")
    if path.exists() and not path.is_file():
        raise ValueError(f"SKH_RECIPE_LIBRARY {raw.strip()!r} is not a file")
    return path


def library_path() -> Path | None:
    return parse_library_path(os.environ.get("SKH_RECIPE_LIBRARY"))
