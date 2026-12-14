"""Source record → canonical Recipe → searchable rows (ADR-054). Pure: no network, no database.

Derived rows depend on the ingredient catalog, the provider parsers, the source policy and the filter
vocabulary. `fingerprint()` hashes those files, so when any of them changes (for example a bigger
ingredient catalog) the library rebuilds its derived rows from the stored source records at startup,
offline, and nothing is fetched again.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from ..catalog import BY_ID
from ..models import Recipe
from ..providers.mealdb_parse import PROVIDER_ID as MEALDB, meal_to_recipe
from ..providers.wikibooks_parse import PROVIDER_ID as WIKIBOOKS, page_to_recipe
from .repository import DerivedIngredient, DerivedRecipe, DerivedTag, SourceRecord

DERIVATION_VERSION = "1"
_APP = Path(__file__).resolve().parent.parent
_INPUTS = ("catalog.py", "classify.py", "discovery.py", "models.py", "providers/ingredient_aliases.py", "providers/mealdb_parse.py",
           "providers/wikibooks_parse.py",
           "providers/source_policy.py", "providers/source_policy.json", "library/derive.py")


def fingerprint() -> str:
    h = hashlib.sha256(DERIVATION_VERSION.encode())
    for rel in _INPUTS:
        h.update(rel.encode())
        h.update((_APP / rel).read_bytes())
    return h.hexdigest()[:16]


def canonical_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def source_record(provider: str, provider_recipe_id: str, payload: dict[str, Any],
                  retrieved_at: Optional[datetime] = None) -> SourceRecord:
    text = canonical_json(payload)
    when = (retrieved_at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")
    return SourceRecord(provider=provider, provider_recipe_id=provider_recipe_id, payload=text,
                        content_hash=hashlib.sha256(text.encode()).hexdigest(), retrieved_at=when)


def _themealdb(record: SourceRecord) -> Recipe:
    meal = json.loads(record.payload)
    if str(meal.get("idMeal")) != record.provider_recipe_id:
        raise ValueError("stored meal id doesn't match its record")
    return meal_to_recipe(meal, datetime.fromisoformat(record.retrieved_at))


def _wikibooks(record: SourceRecord) -> Recipe:
    page = json.loads(record.payload)
    if str(page.get("pageid")) != record.provider_recipe_id:
        raise ValueError("stored page id doesn't match its record")
    return page_to_recipe(page, datetime.fromisoformat(record.retrieved_at))


# Providers whose data may be stored on disk (their terms allow it; ADR-054, ADR-058). Tiny Plates is not
# here: its terms ask not to keep cached recipes forever.
PARSERS: dict[str, Callable[[SourceRecord], Recipe]] = {MEALDB: _themealdb, WIKIBOOKS: _wikibooks}


def to_recipe(record: SourceRecord) -> Recipe:
    """Canonical recipe for a stored record. Raises ValueError for data that can't be trusted."""
    parser = PARSERS.get(record.provider)
    if parser is None:
        raise ValueError(f"no stored-data parser for provider {record.provider!r}")
    recipe = parser(record)
    if recipe.id != f"{record.provider}:{record.provider_recipe_id}" or recipe.source.provider != record.provider:
        raise ValueError("derived recipe id doesn't match its record")
    return recipe


def tags_for(recipe: Recipe) -> tuple[DerivedTag, ...]:
    """Searchable tags: the recipe's classifications (ADR-056) with their basis, plus the legacy meal types
    (ADR-048). Nothing is inferred here; a recipe with no classification simply has no tag."""
    tags = [DerivedTag("meal_type", m, "provider") for m in recipe.meal_types]
    tags += [DerivedTag(t.facet, t.value, t.basis) for t in recipe.classifications]
    tags += [DerivedTag("cuisine", c, "provider") for c in recipe.cuisines]   # no-op when classified
    out: dict[tuple[str, str], DerivedTag] = {}
    for t in tags:
        out.setdefault((t.facet, t.value), t)
    return tuple(out.values())


def derive(record: SourceRecord) -> DerivedRecipe:
    recipe = to_recipe(record)
    src = recipe.source
    return DerivedRecipe(
        recipe_id=recipe.id, provider=src.provider, provider_recipe_id=record.provider_recipe_id,
        title=recipe.title, language=recipe.language, servings=recipe.servings, total_minutes=recipe.total_minutes,
        instructions_allowed=src.instruction_display_allowed,
        provider_url=str(src.url) if src.url else None, original_url=str(src.original_url) if src.original_url else None,
        license=src.license, retrieved_at=record.retrieved_at, document=recipe.model_dump_json(),
        ingredients=tuple(DerivedIngredient(n, i.display_name, i.ingredient_id,
                                            bool(i.ingredient_id and BY_ID[i.ingredient_id].is_staple), i.optional)
                          for n, i in enumerate(recipe.ingredients, 1)),
        tags=tags_for(recipe),
        distinctive_count=sum(1 for i in recipe.ingredients
                              if i.ingredient_id and not i.optional and not BY_ID[i.ingredient_id].is_staple),
    )
