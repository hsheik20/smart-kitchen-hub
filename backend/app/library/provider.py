"""A recipe provider that answers from the recipe library first (ADR-054).

Wraps a live provider with the same id, so recipe ids ("themealdb:52956") and everything built on them
(links, Gordon, split screen, deductions) are unchanged. When the library holds this provider's recipes,
discovery searches all of them, offline; a recipe that isn't stored is still fetched live. When the
library is empty for this provider, the live provider answers exactly as before.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from ..discovery import DiscoveryFilters
from ..models import Recipe, SourceStatus
from .service import RecipeLibrary


def _date(iso: Optional[str]) -> str:
    try:
        d = datetime.fromisoformat(iso or "").astimezone()   # the Hub's local date
        return f"{d:%b} {d.day}, {d.year}"
    except ValueError:
        return "an unknown date"


class StoredFirstProvider:
    def __init__(self, live, library: RecipeLibrary):
        self.id = live.id
        self.name = live.name
        self._live = live
        self._library = library

    def _stored(self) -> bool:
        return self._library.has(self.id)

    def candidates(self, ingredient_ids: list[str], filters: Optional[DiscoveryFilters] = None) -> list[Recipe]:
        if self._stored():
            return self._library.candidates(self.id, ingredient_ids, filters)
        return self._live.candidates(ingredient_ids, filters)

    def get(self, local_id: str) -> Optional[Recipe]:
        recipe = self._library.get(f"{self.id}:{local_id}")
        return recipe if recipe is not None else self._live.get(local_id)

    def status(self) -> SourceStatus:
        if not self._stored():
            return self._live.status()
        s = self._library.summary(self.id)
        return SourceStatus(provider=self.id, name=self.name, state="ok", recipe_count=s.recipes,
                            message=f"{s.recipes} {self.name} recipes stored on this Hub (work offline), "
                                    f"downloaded {_date(s.last_retrieved)}")


class StoredOnlyProvider:
    """A source the Hub only ever reads from the recipe library (Wikibooks, ADR-058): no live API calls while
    cooking. Off (with a reason) when there is no library or nothing has been downloaded."""

    def __init__(self, provider_id: str, name: str, library: Optional[RecipeLibrary]):
        self.id, self.name, self._library = provider_id, name, library

    def _stored(self) -> bool:
        return self._library is not None and self._library.has(self.id)

    def candidates(self, ingredient_ids: list[str], filters: Optional[DiscoveryFilters] = None) -> list[Recipe]:
        return self._library.candidates(self.id, ingredient_ids, filters) if self._stored() else []   # type: ignore[union-attr]

    def get(self, local_id: str) -> Optional[Recipe]:
        return self._library.get(f"{self.id}:{local_id}") if self._library is not None else None

    def status(self) -> SourceStatus:
        if self._library is None:
            return SourceStatus(provider=self.id, name=self.name, state="off",
                                message=f"{self.name} needs the recipe library on this Hub (SKH_RECIPE_LIBRARY).")
        if not self._stored():
            return SourceStatus(provider=self.id, name=self.name, state="off",
                                message=f"No {self.name} recipes are stored on this Hub yet.")
        s = self._library.summary(self.id)
        return SourceStatus(provider=self.id, name=self.name, state="ok", recipe_count=s.recipes,
                            message=f"{s.recipes} {self.name} recipes stored on this Hub (work offline), "
                                    f"downloaded {_date(s.last_retrieved)}")
