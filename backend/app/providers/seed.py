"""The project's original sample recipes as a provider (M4.1a, ADR-040). Works offline."""
from __future__ import annotations

from typing import Optional

from ..data import RECIPES
from ..models import Recipe, SourceStatus


def _namespaced(recipe: Recipe) -> Recipe:
    source = recipe.source.model_copy(update={"provider": SeedProvider.id, "provider_recipe_id": recipe.id})
    return recipe.model_copy(update={"id": f"{SeedProvider.id}:{recipe.id}", "source": source})


class SeedProvider:
    id = "seed"
    name = "Smart Kitchen Hub sample recipes"   # also the attribution source name in data.py

    def __init__(self, recipes: Optional[list[Recipe]] = None):
        self._by_local: dict[str, Recipe] = {r.id: _namespaced(r) for r in (RECIPES if recipes is None else recipes)}

    def candidates(self, ingredient_ids: list[str], filters=None) -> list[Recipe]:
        return list(self._by_local.values())   # only four recipes: always match against all of them

    def get(self, local_id: str) -> Optional[Recipe]:
        return self._by_local.get(local_id)

    def status(self) -> SourceStatus:
        n = len(self._by_local)
        return SourceStatus(provider=self.id, name=self.name, state="ok", recipe_count=n,
                            message=f"{n} sample recipes, available offline")
