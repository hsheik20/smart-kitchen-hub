"""Live recipes from TheMealDB's free JSON API (M4.3, ADR-041).

Off unless SKH_RECIPE_SOURCES includes "themealdb" (tests, CI and the Render API stay offline).

Bounded work per match request:
- at most MAX_FILTER_CALLS `filter.php?i=` calls for the kitchen's most distinctive ingredients
  (filter results are summaries only: id, name, picture);
- meals found by several of those ingredients rank first; at most MAX_LOOKUPS `lookup.php` calls
  fetch the full recipes, a few at a time;
- every call has a short timeout and the whole request has a time budget; meals that arrive
  late are simply left out.
Results are cached in memory (filters 6 h, meals 24 h, bounded size). After a network failure the
provider reports itself unavailable for COOLDOWN_S, so an offline kiosk shows the sample recipes
immediately instead of waiting on timeouts each time.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone
from typing import Any, Callable, Optional

import httpx

from ..catalog import BY_ID
from ..classify import provider_categories_for
from ..discovery import CATEGORIES_FOR, CUISINES, MAX_CUISINE_QUERIES, DiscoveryFilters, area_matches
from ..models import Recipe, SourceStatus
from .base import SourceUnavailable
from .mealdb_parse import PROVIDER_ID, PROVIDER_NAME, SITE, meal_to_recipe

log = logging.getLogger(__name__)

TEST_KEY = "1"   # TheMealDB's public test key: "during development of your app or for educational use"
MAX_FILTER_CALLS = 4
MAX_LOOKUPS = 8
CALL_TIMEOUT_S = 3.0   # roadmap M4.3: 3 s per call
BUDGET_S = 6.0         # whole request: filters + lookups
COOLDOWN_S = 60.0
FILTER_TTL_S = 6 * 3600
MEAL_TTL_S = 24 * 3600
MAX_CACHED_MEALS = 300
MAX_CACHED_FILTERS = 100

# Catalog id → TheMealDB filter values (underscores for spaces), first is preferred. Checked against
# the live API on Dec 3, 2026; ids without a useful value (apple) and staples are never queried.
FILTER_TERMS: dict[str, list[str]] = {
    "chicken": ["chicken", "chicken_breast"], "beef": ["beef", "minced_beef"], "egg": ["eggs", "egg"],
    "zucchini": ["zucchini"], "sweet-potato": ["sweet_potatoes"], "spinach": ["spinach"],
    "broccoli": ["broccoli"], "mushroom": ["mushrooms"], "bell-pepper": ["red_pepper"],
    "tomato": ["tomatoes", "tomato"], "potato": ["potatoes"], "carrot": ["carrots"],
    "orange": ["orange"], "banana": ["banana"], "lemon": ["lemon"],
    "rice": ["rice"], "pasta": ["spaghetti"], "bread": ["bread"],
    "cheese": ["cheddar_cheese", "cheese"], "milk": ["milk"], "butter": ["butter"],
    "onion": ["onion", "onions"], "garlic": ["garlic"], "flour": ["plain_flour", "flour"], "sugar": ["sugar"],
}
# Distinctive ingredients first: they say more about what to cook than garlic or flour do.
_PRIORITY = {"protein": 0, "produce": 1, "grain": 2, "dairy": 3, "pantry": 4}
_COMMON = {"onion", "garlic"}


def query_terms(ingredient_ids: list[str], max_calls: int = MAX_FILTER_CALLS) -> list[tuple[str, str]]:
    """(catalog id, filter value) pairs to ask TheMealDB for, most distinctive first, bounded."""
    ids = sorted((i for i in set(ingredient_ids) if i in FILTER_TERMS and not BY_ID[i].is_staple),
                 key=lambda i: (i in _COMMON, _PRIORITY.get(BY_ID[i].category or "", 9), i))
    terms = [(i, FILTER_TERMS[i][0]) for i in ids]
    if len(terms) < max_calls:   # room left: second spellings of the top ingredients
        terms += [(i, FILTER_TERMS[i][1]) for i in ids if len(FILTER_TERMS[i]) > 1]
    return terms[:max_calls]


class _TTLCache:
    def __init__(self, ttl: float, size: int, clock: Callable[[], float]):
        self._ttl, self._size, self._clock = ttl, size, clock
        self._data: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> tuple[bool, Any]:
        with self._lock:
            hit = self._data.get(key)
            if hit is None or hit[0] < self._clock():
                self._data.pop(key, None)
                return False, None
            self._data.move_to_end(key)
            return True, hit[1]

    def put(self, key: str, value: Any) -> None:
        with self._lock:
            self._data[key] = (self._clock() + self._ttl, value)
            self._data.move_to_end(key)
            while len(self._data) > self._size:
                self._data.popitem(last=False)


class TheMealDBProvider:
    id = PROVIDER_ID
    name = PROVIDER_NAME

    def __init__(self, *, api_key: str = TEST_KEY, client: Optional[httpx.Client] = None,
                 clock: Callable[[], float] = time.monotonic, budget_s: float = BUDGET_S):
        self._base = f"{SITE}/api/json/v1/{api_key}"
        self._client = client or httpx.Client(timeout=httpx.Timeout(CALL_TIMEOUT_S, connect=3.0),
                                              headers={"User-Agent": "smart-kitchen-hub (student project)"})
        self._clock = clock
        self._budget = budget_s
        self._filters = _TTLCache(FILTER_TTL_S, MAX_CACHED_FILTERS, clock)
        self._meals = _TTLCache(MEAL_TTL_S, MAX_CACHED_MEALS, clock)
        self._down_until = 0.0
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="themealdb")

    # ------------------------------------------------------------------ HTTP
    def _get_json(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        try:
            resp = self._client.get(f"{self._base}/{path}", params=params)
            resp.raise_for_status()
            data = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise SourceUnavailable(self.name) from exc
        if not isinstance(data, dict):
            raise SourceUnavailable(self.name)
        return data

    def _summaries(self, kind: str, value: str) -> list[tuple[str, Optional[str]]]:
        """(meal id, strArea) rows from filter.php?<kind>=<value>; kind is i (ingredient), c (category) or
        a (area). Search summaries include strArea, so cuisine needs no extra lookups (ADR-048)."""
        key = f"{kind}:{value}"
        hit, rows = self._filters.get(key)
        if hit:
            return rows
        meals = self._get_json("filter.php", {kind: value}).get("meals")
        rows = [(str(m["idMeal"]), m.get("strArea") if isinstance(m.get("strArea"), str) else None)
                for m in meals if isinstance(m, dict) and str(m.get("idMeal", "")).isdigit()] \
            if isinstance(meals, list) else []   # "meals": null means no matches
        self._filters.put(key, rows)
        return rows

    def _filter(self, term: str) -> list[str]:
        return [mid for mid, _ in self._summaries("i", term)]

    def _lookup(self, meal_id: str) -> Optional[Recipe]:
        hit, recipe = self._meals.get(meal_id)
        if hit:
            return recipe
        meals = self._get_json("lookup.php", {"i": meal_id}).get("meals")
        recipe = None
        if isinstance(meals, list) and meals and isinstance(meals[0], dict):
            try:
                recipe = meal_to_recipe(meals[0], datetime.now(timezone.utc))
            except ValueError as exc:   # malformed meal: skip it, never crash or guess
                log.warning("themealdb meal %s skipped: %s", meal_id, exc)
        self._meals.put(meal_id, recipe)
        return recipe

    def _start_cooldown(self) -> None:
        self._down_until = self._clock() + COOLDOWN_S

    def _cooling_down(self) -> bool:
        return self._clock() < self._down_until

    # ------------------------------------------------------------------ RecipeProvider
    def candidates(self, ingredient_ids: list[str], filters: Optional[DiscoveryFilters] = None) -> list[Recipe]:
        f = filters or DiscoveryFilters()
        terms = query_terms(ingredient_ids)
        if not terms and not f.active:
            return []                        # empty kitchen and no filter: nothing to search for
        if self._cooling_down():
            raise SourceUnavailable(self.name)
        deadline = self._clock() + self._budget

        def remaining() -> float:
            return max(0.0, deadline - self._clock())

        # Where candidates come from: the kitchen's ingredients, or (empty kitchen) the chosen filter.
        sources: dict = {}
        if terms:
            for ing, term in terms:
                sources[self._pool.submit(self._summaries, "i", term)] = ing
        elif f.cuisine:
            for country in CUISINES[f.cuisine][1][:MAX_CUISINE_QUERIES]:
                sources[self._pool.submit(self._summaries, "a", country)] = "browse"
        elif f.meal_type:
            for cat in CATEGORIES_FOR[f.meal_type]:
                sources[self._pool.submit(self._summaries, "c", cat)] = "browse"
        else:   # occasion / dish (ADR-056): only what TheMealDB's own categories can answer live
            cats = provider_categories_for(f.occasion, f.dish)
            if not cats:
                return []
            for cat in cats[:MAX_CUISINE_QUERIES]:
                sources[self._pool.submit(self._summaries, "c", cat)] = "browse"
        # Meal-type membership: the category lists that make up that type (cached). Positive membership
        # only: a meal from another or unknown category is never treated as part of the type.
        members = {cat: self._pool.submit(self._summaries, "c", cat) for cat in CATEGORIES_FOR[f.meal_type]} if f.meal_type else {}

        wait(list(sources) + list(members.values()), timeout=remaining())
        hits: dict[str, set[str]] = {}
        areas: dict[str, Optional[str]] = {}
        answered = 0
        for fut, label in sources.items():
            if fut.done() and fut.exception() is None:
                answered += 1
                for meal_id, area in fut.result():
                    hits.setdefault(meal_id, set()).add(label)
                    areas.setdefault(meal_id, area)
        if answered == 0:
            self._start_cooldown()
            raise SourceUnavailable(self.name)

        ids = list(hits)
        if f.cuisine:
            ids = [i for i in ids if areas.get(i) is None or area_matches(areas[i], f.cuisine)]
        loaded = {cat: {mid for mid, _ in fut.result()} for cat, fut in members.items() if fut.done() and fut.exception() is None}
        if f.meal_type and loaded:          # lists that didn't arrive: matching's hard filter still applies
            in_type = set().union(*loaded.values())
            if len(loaded) == len(members):
                ids = [i for i in ids if i in in_type]
            else:
                ids = sorted(ids, key=lambda i: i not in in_type)   # partial lists: known members first

        # Meals that use more of the kitchen's queried ingredients first; id breaks ties (stable).
        ranked = sorted(ids, key=lambda mid: (-len(hits[mid]), int(mid)))[:MAX_LOOKUPS]
        lookups = [self._pool.submit(self._lookup, mid) for mid in ranked]
        wait(lookups, timeout=remaining())
        finished = [x for x in lookups if x.done() and x.exception() is None]
        if lookups and not finished:
            self._start_cooldown()
            raise SourceUnavailable(self.name)
        return [x.result() for x in finished if x.result() is not None]   # keeps the ranked order

    def get(self, local_id: str) -> Optional[Recipe]:
        if not local_id.isdigit() or len(local_id) > 10:
            return None
        hit, recipe = self._meals.get(local_id)
        if hit:
            return recipe   # cached recipes stay readable while offline
        if self._cooling_down():
            raise SourceUnavailable(self.name)
        try:
            return self._lookup(local_id)
        except SourceUnavailable:
            self._start_cooldown()
            raise

    def status(self) -> SourceStatus:
        if self._cooling_down():
            return SourceStatus(provider=self.id, name=self.name, state="unavailable", recipe_count=None,
                                message=f"{self.name} is unavailable right now (no internet?); showing other sources.")
        return SourceStatus(provider=self.id, name=self.name, state="ok", recipe_count=None,
                            message="Live recipes from TheMealDB (needs internet)")

