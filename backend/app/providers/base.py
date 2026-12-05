"""The interface every recipe provider implements (M4.1a, ADR-040).

A provider returns canonical `Recipe` objects whose `id` is namespaced with the provider id
("seed:chicken-rice-bowl", later "themealdb:52772") and whose `source.provider` is that id.
Providers never invent attribution, ratings, times or amounts; unknown values stay None.
"""
from __future__ import annotations

from typing import Optional, Protocol

from ..discovery import DiscoveryFilters
from ..models import Recipe, SourceStatus


class SourceUnavailable(Exception):
    """A provider could not answer (network, timeout, bad data). Carries a user-safe message only."""

    def __init__(self, provider_name: str):
        super().__init__(f"{provider_name} is unavailable right now. Try again, or use another source.")
        self.provider_name = provider_name


class RecipeProvider(Protocol):
    id: str     # namespace: lowercase letters, digits and hyphens
    name: str   # display name

    def candidates(self, ingredient_ids: list[str], filters: Optional[DiscoveryFilters] = None) -> list[Recipe]:
        """Recipes worth matching against these catalog ingredient ids (a provider may return all it has).
        `filters` (meal type, cuisine) lets an online provider search more precisely; matching applies them
        as hard filters to every source anyway (ADR-048)."""
        ...

    def get(self, local_id: str) -> Optional[Recipe]:
        """One recipe by the provider's own id (without the namespace), or None if it doesn't exist."""
        ...

    def status(self) -> SourceStatus:
        """Configuration and health, without making a slow call."""
        ...
