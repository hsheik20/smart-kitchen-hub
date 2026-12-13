"""Recipe library: recipes stored on the device (ADR-054). See docs/RECIPE_LIBRARY.md.

Off unless SKH_RECIPE_LIBRARY names a SQLite file. Fill it with `python -m app.library sync themealdb`.
"""
from __future__ import annotations

import logging
from typing import Optional

from ..config import library_path
from .provider import StoredFirstProvider, StoredOnlyProvider
from .repository import RecipeRepository
from .service import ImportRefused, RecipeLibrary
from .sqlite_store import SQLiteRecipeRepository

log = logging.getLogger(__name__)

__all__ = ["ImportRefused", "RecipeLibrary", "RecipeRepository", "SQLiteRecipeRepository", "StoredFirstProvider", "StoredOnlyProvider",
           "library_from_env"]


def library_from_env() -> Optional[RecipeLibrary]:
    """The configured library, brought up to date with the current matching rules; None when it's off.
    A library that can't be opened is logged and left out, so the app still starts with live sources."""
    path = library_path()   # a malformed value fails startup loudly, like the other settings
    if path is None:
        return None
    try:
        library = RecipeLibrary(SQLiteRecipeRepository(path))
        library.ensure_current()
        return library
    except Exception as exc:   # corrupt or unreadable file: run without it
        log.error("recipe library unavailable (%s); using live sources only", type(exc).__name__)
        return None
