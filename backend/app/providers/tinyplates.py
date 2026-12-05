"""Recipes from allowlisted publishers via the Tiny Plates API (M4.3b, ADR-042).

Off unless SKH_RECIPE_SOURCES includes "tinyplates" and TINYPLATES_API_KEY is set (environment only;
the key is never logged or returned). Free plan only: 50 requests a day, 300 a week.

Per match request: one authenticated `/pantry` call per allowlisted language (one today: Spanish,
Directo al Paladar). It returns full recipe objects, so no further lookups are needed. Recipes from
domains that aren't allowlisted are dropped before parsing; images are never read.

Limits and failure isolation:
- 8 s per call (the trial saw 6.5 s on a cold first search), 10 s per request;
- in-memory cache: searches 24 h, recipes 3 days (the terms welcome caching what users request and
  suggest refreshing every few weeks); nothing is written to disk;
- a local request counter stays under the free plan (40 a day, 250 a week; Tiny Plates counts every
  request, errors included). It resets when the service restarts, so Tiny Plates' own limit (HTTP 429)
  is honoured too, using its Retry-After;
- after a failure the source is reported unavailable for 60 s (or the Retry-After) and makes no calls.
"""
from __future__ import annotations

import logging
import os
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable, Optional

import httpx

from ..catalog import BY_ID
from ..models import Recipe, SourceStatus
from .base import SourceUnavailable
from .source_policy import SourcePolicy
from .themealdb import _TTLCache
from .tinyplates_parse import PROVIDER_ID, PROVIDER_NAME, THERMOMIX_FAMILY, _LOCAL_ID, to_recipe

log = logging.getLogger(__name__)

BASE_URL = "https://api.tinyplates.dev"
CALL_TIMEOUT_S = 8.0
BUDGET_S = 10.0
COOLDOWN_S = 60.0
MAX_RETRY_AFTER_S = 24 * 3600
SEARCH_TTL_S = 24 * 3600
RECIPE_TTL_S = 3 * 24 * 3600
PANTRY_LIMIT = 50          # recipes asked for per search
MAX_RESULTS = 12           # recipes passed on to matching per search
MAX_PANTRY_INGREDIENTS = 20
DAILY_LIMIT, WEEKLY_LIMIT = 40, 250   # below the free plan's 50 / 300


class QuotaTracker:
    """Requests sent in the current UTC day and the last 7 days (wall clock)."""

    def __init__(self, daily: int = DAILY_LIMIT, weekly: int = WEEKLY_LIMIT, now: Callable[[], float] = time.time):
        self.daily, self.weekly, self._now = daily, weekly, now
        self._sent: deque[float] = deque()

    def _trim(self) -> None:
        week_ago = self._now() - 7 * 86400
        while self._sent and self._sent[0] < week_ago:
            self._sent.popleft()

    def used_today(self) -> int:
        self._trim()
        day_start = self._now() - (self._now() % 86400)       # midnight UTC
        return sum(1 for t in self._sent if t >= day_start)

    def used_week(self) -> int:
        self._trim()
        return len(self._sent)

    def available(self) -> bool:
        return self.used_today() < self.daily and self.used_week() < self.weekly

    def record(self) -> None:
        self._sent.append(self._now())


class TinyPlatesProvider:
    id = PROVIDER_ID
    name = PROVIDER_NAME

    def __init__(self, *, api_key: Optional[str] = None, policy: Optional[SourcePolicy] = None,
                 client: Optional[httpx.Client] = None, clock: Callable[[], float] = time.monotonic,
                 quota: Optional[QuotaTracker] = None):
        key = api_key if api_key is not None else os.environ.get("TINYPLATES_API_KEY", "")
        self._configured = bool(key.strip())
        self._policy = policy or SourcePolicy.load()
        self._client = client or httpx.Client(
            base_url=BASE_URL, timeout=httpx.Timeout(CALL_TIMEOUT_S, connect=3.0),
            headers={"User-Agent": "smart-kitchen-hub (student project)"})
        self._auth = {"Authorization": f"Bearer {key.strip()}"} if self._configured else {}
        self._clock = clock
        self._quota = quota or QuotaTracker()
        self._searches = _TTLCache(SEARCH_TTL_S, 100, clock)
        self._recipes = _TTLCache(RECIPE_TTL_S, 500, clock)
        self._down_until = 0.0
        self._down_reason = ""

    # ------------------------------------------------------------------ HTTP
    def _get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        if not self._configured:
            raise SourceUnavailable(self.name)
        if not self._quota.available():
            raise SourceUnavailable(self.name)
        self._quota.record()   # Tiny Plates counts every request, errors included
        try:
            resp = self._client.get(path, params=params, headers=self._auth)
        except httpx.HTTPError as exc:
            self._cool_down(COOLDOWN_S, "no connection")
            log.warning("tinyplates request failed: %s", type(exc).__name__)
            raise SourceUnavailable(self.name) from None
        if resp.status_code == 429:
            try:
                wait = float(resp.headers.get("retry-after", COOLDOWN_S))
            except ValueError:
                wait = COOLDOWN_S
            self._cool_down(min(max(wait, COOLDOWN_S), MAX_RETRY_AFTER_S), "request limit reached")
            raise SourceUnavailable(self.name)
        if resp.status_code == 404:
            return {}                              # that recipe doesn't exist: not an outage
        if resp.status_code != 200:
            self._cool_down(COOLDOWN_S, f"error {resp.status_code}")
            log.warning("tinyplates %s returned %s", path.split("/")[1], resp.status_code)
            raise SourceUnavailable(self.name)
        try:
            data = resp.json()
        except ValueError:
            self._cool_down(COOLDOWN_S, "unreadable reply")
            raise SourceUnavailable(self.name) from None
        if not isinstance(data, dict):
            raise SourceUnavailable(self.name)
        return data

    def _cool_down(self, seconds: float, reason: str) -> None:
        self._down_until = self._clock() + seconds
        self._down_reason = reason

    def _cooling_down(self) -> bool:
        return self._clock() < self._down_until

    def _parse(self, obj: Any) -> Optional[Recipe]:
        if not isinstance(obj, dict):
            return None
        try:
            return to_recipe(obj, self._policy, datetime.now(timezone.utc))
        except ValueError as exc:   # untrustworthy recipe: skipped, never guessed
            log.warning("tinyplates recipe skipped: %s", exc)
            return None

    # ------------------------------------------------------------------ RecipeProvider
    def pantry_terms(self, ingredient_ids: list[str]) -> list[str]:
        """Catalog names of the kitchen's non-staple ingredients, bounded and in a stable order."""
        ids = sorted(i for i in set(ingredient_ids) if i in BY_ID and not BY_ID[i].is_staple)
        return [BY_ID[i].name for i in ids][:MAX_PANTRY_INGREDIENTS]

    def candidates(self, ingredient_ids: list[str], filters=None) -> list[Recipe]:
        names = self.pantry_terms(ingredient_ids)
        languages = self._policy.allowed_languages
        if not names or not languages or not self._configured:
            return []
        kitchen = {i for i in ingredient_ids if i in BY_ID and not BY_ID[i].is_staple}
        found: dict[str, Recipe] = {}
        deadline = self._clock() + BUDGET_S
        for language in languages:
            key = f"{language}|{','.join(names)}"
            hit, recipes = self._searches.get(key)
            if not hit:
                if self._cooling_down() or self._clock() > deadline:
                    raise SourceUnavailable(self.name)
                data = self._get("/pantry", {"ingredients": ",".join(names), "language": language,
                                             "limit": str(PANTRY_LIMIT), "staples": "true"})
                raw = data.get("recipes") if isinstance(data.get("recipes"), list) else []
                recipes = [r for r in (self._parse(o) for o in raw) if r is not None]
                self._searches.put(key, recipes)
                for r in recipes:
                    self._recipes.put(r.source.provider_recipe_id, r)
            for r in recipes:
                found.setdefault(r.id, r)

        # Standard recipes before Thermomix-family ones, then substantial dishes (more of the kitchen's own
        # non-staple ingredients), then fewer can't-check lines, then a stable id. Nothing is excluded by type.
        def uses(r: Recipe) -> int:
            return len({i.ingredient_id for i in r.ingredients if i.ingredient_id in kitchen and not i.optional})
        ranked = sorted(found.values(), key=lambda r: (bool(THERMOMIX_FAMILY & set(r.special_equipment)), -uses(r),
                                                       sum(1 for i in r.ingredients if not i.ingredient_id), r.id))
        return ranked[:MAX_RESULTS]

    def get(self, local_id: str) -> Optional[Recipe]:
        if not _LOCAL_ID.match(local_id or ""):
            return None
        hit, recipe = self._recipes.get(local_id)
        if hit:
            return recipe                     # cached recipes stay readable offline (until restart)
        if self._cooling_down():
            raise SourceUnavailable(self.name)
        data = self._get(f"/recipes/{local_id}", {})
        recipe = self._parse(data.get("recipe"))
        if recipe is not None:
            self._recipes.put(local_id, recipe)
        return recipe                         # None: not found, or not from an allowlisted publisher

    def status(self) -> SourceStatus:
        if not self._configured:
            return SourceStatus(provider=self.id, name=self.name, state="off", recipe_count=None,
                                message="Tiny Plates is turned on but no API key is configured.")
        if self._cooling_down():
            reason = "free-plan request limit reached" if "limit" in self._down_reason else "no internet?"
            return SourceStatus(provider=self.id, name=self.name, state="unavailable", recipe_count=None,
                                message=f"{self.name} is unavailable right now ({reason}); showing other sources.")
        if not self._quota.available():
            return SourceStatus(provider=self.id, name=self.name, state="unavailable", recipe_count=None,
                                message=f"{self.name}: today's free-plan request limit is used up; showing other sources.")
        pubs = ", ".join(self._policy.allowed_domains) or "none"
        return SourceStatus(provider=self.id, name=self.name, state="ok", recipe_count=None,
                            message=f"Recipes from permitted publishers ({pubs}) via Tiny Plates (needs internet)")
