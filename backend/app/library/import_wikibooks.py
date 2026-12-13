"""Download Wikibooks Cookbook baking recipes through the official MediaWiki API (SKH-41, ADR-058).

Fetching only: no database here. Follows Wikimedia's API etiquette:
- a descriptive User-Agent with the project's public repository as contact (owner-approved, Dec 10);
- one request at a time with a pause between them, `maxlag=5`, and no retry loop: a busy server,
  an HTTP error or an API error stops the run and the result is marked incomplete (nothing is removed);
- batches of at most 50 pages per content request.
Content is CC BY-SA 4.0. The raw page text is kept on this device only (the library file is git-ignored).
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Iterable, Optional

import httpx

from ..providers.wikibooks_parse import BAKING_CATEGORIES, NAMESPACE, PROVIDER_ID
from .derive import source_record
from .repository import SourceRecord

log = logging.getLogger(__name__)

API = "https://en.wikibooks.org/w/api.php"
USER_AGENT = (f"SmartKitchenHub/0.6 (https://github.com/hsheik20/smart-kitchen-hub; student project; "
              f"recipe importer) httpx/{httpx.__version__}")
PAUSE_S = 1.5
TIMEOUT_S = 20.0
BATCH = 50
COOKBOOK_NS = 102
CATEGORY_NS = 14
MAX_PAGES = 2000          # far above the ~600 baking pages; protects against a runaway crawl
MAX_REQUESTS = 200


class StopFetch(Exception):
    """Wikibooks asked us to slow down or answered with an error: stop here, keep what we have."""


@dataclass
class WikibooksFetch:
    records: list[SourceRecord] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    listed: int = 0                     # distinct recipe pages found in the baking categories
    requests: int = 0

    @property
    def complete(self) -> bool:
        return not self.problems


class _Client:
    def __init__(self, client: Optional[httpx.Client], pause_s: float, sleep: Callable[[float], None]):
        self._own = client is None
        self.http = client or httpx.Client(timeout=TIMEOUT_S, headers={"User-Agent": USER_AGENT})
        self.pause_s, self.sleep, self.calls = pause_s, sleep, 0

    def get(self, params: dict[str, str]) -> dict:
        if self.calls >= MAX_REQUESTS:
            raise StopFetch("request limit reached")
        if self.calls:
            self.sleep(self.pause_s)
        self.calls += 1
        try:
            resp = self.http.get(API, params={**params, "format": "json", "formatversion": "2", "maxlag": "5"},
                                 headers={"User-Agent": USER_AGENT})
        except httpx.HTTPError as exc:
            raise StopFetch(f"network error ({type(exc).__name__})") from None
        if resp.status_code in (429, 503) or resp.headers.get("retry-after"):
            raise StopFetch(f"server busy (HTTP {resp.status_code})")
        if resp.status_code != 200:
            raise StopFetch(f"HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError:
            raise StopFetch("answer was not JSON") from None
        if isinstance(data, dict) and "error" in data:
            raise StopFetch(f"API error {data['error'].get('code', '?')}")
        return data

    def close(self) -> None:
        if self._own:
            self.http.close()


def _members(c: _Client, category: str, namespace: int) -> list[dict]:
    out, cont = [], {}
    while True:
        data = c.get({"action": "query", "list": "categorymembers", "cmtitle": f"Category:{category}",
                      "cmnamespace": str(namespace), "cmlimit": "500", **cont})
        out += data.get("query", {}).get("categorymembers", [])
        if "continue" not in data or len(out) > MAX_PAGES:
            return out
        cont = {k: str(v) for k, v in data["continue"].items()}


def list_baking_pages(c: _Client, categories: Iterable[str]) -> dict[str, list[tuple[str, str]]]:
    """Recipe page title → [(baking value, category it was found in)], from each baking category and its
    direct subcategories (one level)."""
    found: dict[str, list[tuple[str, str]]] = {}
    for cat in categories:
        value = BAKING_CATEGORIES[cat]
        cats = [cat] + [m["title"].removeprefix("Category:") for m in _members(c, cat, CATEGORY_NS)]
        for sub in cats:
            for m in _members(c, sub, COOKBOOK_NS):
                pairs = found.setdefault(m["title"], [])
                if (value, cat) not in pairs:
                    pairs.append((value, cat))
    return found


def fetch_pages(c: _Client, titles: list[str]) -> list[dict]:
    """Current revision text, ids, URL and categories for up to BATCH titles (follows category continuation)."""
    pages: dict[int, dict] = {}
    cont: dict[str, str] = {}
    while True:
        data = c.get({"action": "query", "titles": "|".join(titles), "prop": "revisions|info|categories",
                      "rvprop": "content|ids|timestamp", "rvslots": "main", "inprop": "url", "cllimit": "max",
                      "clshow": "!hidden", **cont})
        for p in data.get("query", {}).get("pages", []):
            if "missing" in p or "pageid" not in p:
                continue
            page = pages.setdefault(p["pageid"], {"pageid": p["pageid"], "title": p["title"], "categories": []})
            page["categories"] += [x["title"].removeprefix("Category:") for x in p.get("categories", [])]
            if p.get("revisions"):
                rev = p["revisions"][0]
                page.update(revid=rev.get("revid"), rev_timestamp=rev.get("timestamp"),
                            wikitext=rev.get("slots", {}).get("main", {}).get("content", ""), fullurl=p.get("fullurl"))
        if "continue" not in data:
            return list(pages.values())
        cont = {k: str(v) for k, v in data["continue"].items()}


def fetch_baking(client: Optional[httpx.Client] = None, *, categories: Optional[Iterable[str]] = None,
                 limit: Optional[int] = None, titles: Optional[list[str]] = None, pause_s: float = PAUSE_S,
                 sleep: Callable[[float], None] = time.sleep, now: Optional[datetime] = None) -> WikibooksFetch:
    """Baking recipe pages as source records. `titles` fetches just those pages (for a reviewed sample);
    `limit` caps how many listed pages are fetched (the result is then incomplete by design)."""
    c = _Client(client, pause_s, sleep)
    out = WikibooksFetch()
    when = now or datetime.now(timezone.utc)
    try:
        listing = list_baking_pages(c, categories or list(BAKING_CATEGORIES))
        out.listed = len(listing)
        wanted = [t for t in (titles if titles is not None else sorted(listing)) if t.startswith(NAMESPACE)]
        if limit is not None and len(wanted) > limit:
            wanted = wanted[:limit]
            out.problems.append(f"limited to {limit} pages")
        for i in range(0, len(wanted), BATCH):
            for page in fetch_pages(c, wanted[i:i + BATCH]):
                if not isinstance(page.get("revid"), int):
                    continue
                page["baking_types"] = listing.get(page["title"], [])
                out.records.append(source_record(PROVIDER_ID, str(page["pageid"]), page, when))
    except StopFetch as exc:
        log.warning("wikibooks fetch stopped: %s", exc)
        out.problems.append(str(exc))
    finally:
        out.requests = c.calls
        c.close()
    return out


def payload_of(record: SourceRecord) -> dict:
    return json.loads(record.payload)
