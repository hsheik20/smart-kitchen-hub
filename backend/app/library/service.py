"""The recipe library: stored recipes, independent of which database holds them (ADR-054).

`RecipeLibrary` works only through `RecipeRepository`, so swapping SQLite for PostgreSQL (or keeping
SQLite as the offline copy of a hosted database) doesn't change discovery, filtering, matching or ranking.
"""
from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Iterable, Optional

from ..catalog import BY_ID
from ..discovery import DiscoveryFilters
from ..models import Recipe
from . import derive
from .repository import CandidateQuery, LibrarySummary, RecipeRepository, SaveResult, SourceRecord

log = logging.getLogger(__name__)

CANDIDATE_LIMIT = 60     # kitchen search: recipes handed to matching per request; matching decides the final order
BROWSE_LIMIT = 500       # any filter (with or without a kitchen, Dec 14): the whole filter (largest on the Pi, Dec 13: Dinner, 479)
CACHE_SIZE = 400         # parsed recipes kept in memory
MIN_KEEP_SHARE = 0.9     # an import that would remove more than 10% of stored recipes is refused


class ImportRefused(Exception):
    """An import looked incomplete or wrong; nothing was changed."""


@dataclass(frozen=True)
class ImportReport:
    provider: str
    fetched: int
    rejected: int
    saved: SaveResult
    removed_allowed: bool
    recipes: int


class RecipeLibrary:
    def __init__(self, repo: RecipeRepository):
        self.repo = repo
        self._cache: OrderedDict[str, Recipe] = OrderedDict()
        self._lock = threading.Lock()
        self._rejected: dict[str, int] = {}

    # ------------------------------------------------------------------ derived rows
    def rebuild(self, provider: str) -> int:
        """Re-derive every recipe of `provider` from its stored source records (offline)."""
        rows, rejected = [], 0
        for rec in self.repo.iter_source_records(provider):
            try:
                rows.append(derive.derive(rec))
            except ValueError as exc:   # malformed record: skipped and counted, never guessed
                rejected += 1
                log.warning("recipe library: %s:%s skipped: %s", provider, rec.provider_recipe_id, exc)
        n = self.repo.replace_derived(provider, rows, derive.fingerprint())
        self._rejected[provider] = rejected
        self._clear_cache()
        return n

    def ensure_current(self) -> None:
        """Rebuild derived rows of any provider whose rules changed since they were built."""
        current = derive.fingerprint()
        for provider in self.repo.providers():
            if provider in derive.PARSERS and self.repo.derived_fingerprint(provider) != current:
                log.info("recipe library: rebuilding %s (matching rules changed)", provider)
                self.rebuild(provider)

    # ------------------------------------------------------------------ importing
    def import_records(self, provider: str, records: Iterable[SourceRecord], *, complete: bool) -> ImportReport:
        """Store a provider's records and rebuild its derived rows.

        Records that don't derive into a valid recipe are refused before anything is saved. Recipes the
        provider no longer lists are removed only when the fetch was `complete` and kept at least
        MIN_KEEP_SHARE of what was stored, so a partial or empty answer can't wipe the library."""
        if provider not in derive.PARSERS:
            raise ImportRefused(f"{provider} data may not be stored")
        good, rejected = [], 0
        for rec in records:
            try:
                derive.derive(rec)
                good.append(rec)
            except ValueError:
                rejected += 1
        stored = self.repo.summary(provider).source_records
        if not good:
            raise ImportRefused(f"{provider}: no valid recipes in the download; nothing changed")
        allow_remove = complete and len(good) >= MIN_KEEP_SHARE * stored
        saved = self.repo.save_source_records(provider, good, remove_missing=allow_remove)
        n = self.rebuild(provider)
        return ImportReport(provider=provider, fetched=len(good) + rejected, rejected=rejected, saved=saved,
                            removed_allowed=allow_remove, recipes=n)

    def check_records(self, provider: str, records: Iterable[SourceRecord]) -> dict:
        """Dry run: how many records would be stored, and why the others would be rejected. Stores nothing."""
        usable, reasons = 0, {}
        for rec in records:
            try:
                derive.derive(rec)
                usable += 1
            except ValueError as exc:
                code = getattr(exc, "reason", "invalid")
                reasons[code] = reasons.get(code, 0) + 1
        return {"usable": usable, "rejected": sum(reasons.values()), "reasons": reasons}

    # ------------------------------------------------------------------ reading
    def has(self, provider: str) -> bool:
        return self.repo.summary(provider).recipes > 0

    def summary(self, provider: str) -> LibrarySummary:
        return self.repo.summary(provider)

    def get(self, recipe_id: str) -> Optional[Recipe]:
        with self._lock:
            hit = self._cache.get(recipe_id)
            if hit is not None:
                self._cache.move_to_end(recipe_id)
                return hit
        doc = self.repo.get_document(recipe_id)
        if doc is None:
            return None
        recipe = Recipe.model_validate_json(doc)
        with self._lock:
            self._cache[recipe_id] = recipe
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
        return recipe

    def candidates(self, provider: str, ingredient_ids: list[str], filters: Optional[DiscoveryFilters] = None,
                   limit: Optional[int] = None) -> list[Recipe]:
        """Stored recipes worth matching. With a meal, cuisine or dish filter: every recipe in that filter, whether
        or not it uses the kitchen (Dec 14, owner: a filter means "show me cakes", not "cakes using my kitchen"), still
        ordered by the kitchen so the most cookable come first. Without a filter: recipes using the kitchen's
        distinctive (non-staple) ingredients, as before. With neither, none. Filters are hard filters with positive
        membership. A name search (ADR-061) works like a filter: every recipe whose title has all its words, whatever
        the kitchen holds. The limit is applied in matching.py's own order (see sql.candidates_sql), including
        `f.assume_staples`, so it never cuts off a better match."""
        f = filters or DiscoveryFilters()
        kitchen = tuple(sorted({i for i in ingredient_ids if i in BY_ID}))
        distinctive = [i for i in kitchen if not BY_ID[i].is_staple]
        terms = tuple(f.query_words)
        browse = f.active or bool(terms)         # a category filter or a name search covers the whole library (ADR-060/061)
        if not distinctive and not browse:
            return []
        if limit is None:
            limit = CANDIDATE_LIMIT if distinctive and not browse else BROWSE_LIMIT
        tags = tuple((facet, value) for facet, value in (("meal_type", f.meal_type), ("cuisine", f.cuisine),
                                                         ("occasion", f.occasion), ("dish", f.dish)) if value)
        ids = self.repo.find_candidates(CandidateQuery(provider=provider, ingredient_ids=kitchen if distinctive else (),
                                                       tags=tags, terms=terms, require_ingredient_hit=bool(distinctive) and not browse,
                                                       count_staples=not f.assume_staples, limit=limit))
        return [r for i in ids if (r := self.get(i)) is not None]

    def _clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()
