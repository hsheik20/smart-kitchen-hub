"""Download TheMealDB's catalog through its official API (ADR-054). Fetching only: no database here.

TheMealDB's terms (read Dec 6, 2026; last updated 01/07/2025): "You can scrape, copy and modify any
content returned from the API, as long as you use the official end points. Please do not scrape our
website." So only official API endpoints are called, one at a time with a pause between them, and the
website is never fetched:
1. `search.php?f=<letter>` for a–z returns almost every meal in full (26 requests);
2. `list.php?c=list` and `filter.php?c=<category>` list every meal id (15 requests), which finds the few
   meals whose titles don't start with a–z ("15-minute…", "Æbleskiver", a leading space);
3. `lookup.php?i=<id>` fetches just those (a handful of requests, capped). The downloaded data stays
on this device and is never committed or redistributed.
"""
from __future__ import annotations

import logging
import string
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Optional

import httpx

from ..providers.mealdb_parse import PROVIDER_ID, SITE
from ..providers.themealdb import TEST_KEY
from .derive import source_record
from .repository import SourceRecord

log = logging.getLogger(__name__)

LETTERS = string.ascii_lowercase
PAUSE_S = 0.5
TIMEOUT_S = 15.0
MAX_MEALS_PER_LETTER = 500   # far above the real maximum (~70); protects against a runaway answer
MAX_EXTRA_LOOKUPS = 50       # meals found only through the category lists (3 on Dec 6, 2026)


@dataclass
class FetchResult:
    records: list[SourceRecord] = field(default_factory=list)
    failed_letters: list[str] = field(default_factory=list)
    failed_categories: list[str] = field(default_factory=list)
    extra_found: int = 0          # meals the letter search missed, fetched by id
    invalid: int = 0

    @property
    def complete(self) -> bool:
        return not self.failed_letters and not self.failed_categories


def fetch_catalog(client: Optional[httpx.Client] = None, *, api_key: str = TEST_KEY, letters: str = LETTERS,
                  categories: bool = True, pause_s: float = PAUSE_S, sleep: Callable[[float], None] = time.sleep,
                  now: Optional[datetime] = None) -> FetchResult:
    """Every meal TheMealDB lists, as source records. A request that fails is reported, not retried in a loop;
    the result is then incomplete, so nothing is removed from the library."""
    own = client is None
    client = client or httpx.Client(timeout=TIMEOUT_S, headers={"User-Agent": "smart-kitchen-hub (student project)"})
    when = now or datetime.now(timezone.utc)
    base = f"{SITE}/api/json/v1/{api_key}"
    out = FetchResult()
    seen: set[str] = set()
    calls = 0

    def get(path: str, params: dict[str, str]):
        """`meals` from one API call; raises ValueError/HTTPError on a bad answer."""
        nonlocal calls
        if calls:
            sleep(pause_s)
        calls += 1
        resp = client.get(f"{base}/{path}", params=params)
        resp.raise_for_status()
        meals = resp.json().get("meals")
        if meals is not None and (not isinstance(meals, list) or len(meals) > MAX_MEALS_PER_LETTER):
            raise ValueError("unexpected answer")
        return meals or []   # "meals": null means none

    def valid_id(meal) -> str:
        meal_id = str(meal.get("idMeal", "")) if isinstance(meal, dict) else ""
        return meal_id if meal_id.isdigit() and len(meal_id) <= 10 else ""

    def keep(meal) -> None:
        meal_id = valid_id(meal)
        if not meal_id:
            out.invalid += 1
        elif meal_id not in seen:
            seen.add(meal_id)
            out.records.append(source_record(PROVIDER_ID, meal_id, meal, when))

    try:
        for letter in letters:
            try:
                for meal in get("search.php", {"f": letter}):
                    keep(meal)
            except (httpx.HTTPError, ValueError, AttributeError) as exc:
                log.warning("themealdb letter %s failed: %s", letter, type(exc).__name__)
                out.failed_letters.append(letter)
        if not categories:
            return out
        listed: list[str] = []
        try:
            names = [c.get("strCategory") for c in get("list.php", {"c": "list"}) if isinstance(c, dict)]
        except (httpx.HTTPError, ValueError, AttributeError):
            out.failed_categories.append("(list)")
            return out
        for name in names:
            if not isinstance(name, str) or not name.strip():
                continue
            try:
                listed += [i for m in get("filter.php", {"c": name}) if (i := valid_id(m))]
            except (httpx.HTTPError, ValueError, AttributeError):
                out.failed_categories.append(name)
        for meal_id in [i for i in dict.fromkeys(listed) if i not in seen][:MAX_EXTRA_LOOKUPS]:
            try:
                found = get("lookup.php", {"i": meal_id})
            except (httpx.HTTPError, ValueError, AttributeError):
                out.failed_categories.append(f"lookup {meal_id}")
                continue
            if found and valid_id(found[0]) == meal_id:
                keep(found[0])
                out.extra_found += 1
    finally:
        if own:
            client.close()
    return out
