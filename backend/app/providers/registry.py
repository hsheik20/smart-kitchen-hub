"""One place every endpoint gets recipes from (M4.1a, ADR-040).

Recipe ids are namespaced "<provider>:<local id>". Bare ids from before the registry
("chicken-rice-bowl") are read as seed recipes, so old links and saved browser data keep working.
A provider that fails is reported in `SourceStatus` and skipped; it never breaks the others.
"""
from __future__ import annotations

import logging
import re
from typing import Optional

from ..models import Recipe, SourceStatus
from .base import RecipeProvider, SourceUnavailable

log = logging.getLogger(__name__)

LEGACY_PROVIDER = "seed"
_ID = re.compile(r"^(?:([a-z0-9-]{1,30}):)?([A-Za-z0-9._-]{1,80})$")


def source_key(recipe: Recipe) -> Optional[str]:
    """The original recipe's address (host + path, lower case, no "www.", no query or trailing slash),
    used to drop the same recipe arriving through two providers. None when no original link is known."""
    url = recipe.source.original_url
    if url is None or not url.host:
        return None
    host = url.host.lower().removeprefix("www.")
    return f"{host}{(url.path or '/').rstrip('/').lower()}"


def parse_recipe_id(recipe_id: str) -> Optional[tuple[str, str]]:
    """(provider id, local id), treating a bare id as a legacy seed id; None if malformed."""
    m = _ID.match(recipe_id or "")
    if not m:
        return None
    return (m.group(1) or LEGACY_PROVIDER, m.group(2))


class RecipeRegistry:
    def __init__(self, providers: list[RecipeProvider]):
        ids = [p.id for p in providers]
        if len(ids) != len(set(ids)):
            raise ValueError(f"duplicate provider ids: {ids}")
        self._providers: dict[str, RecipeProvider] = {p.id: p for p in providers}

    @property
    def provider_ids(self) -> list[str]:
        return list(self._providers)

    def get(self, recipe_id: str) -> Optional[Recipe]:
        """The recipe, or None if the id is malformed, the provider unknown or the recipe missing.
        Raises SourceUnavailable if the provider exists but can't answer."""
        parsed = parse_recipe_id(recipe_id)
        if parsed is None or parsed[0] not in self._providers:
            return None
        provider = self._providers[parsed[0]]
        try:
            return provider.get(parsed[1])
        except Exception as exc:   # one provider's failure must not leak or crash the request
            log.warning("recipe provider %s failed on get: %s", provider.id, type(exc).__name__)
            raise SourceUnavailable(provider.name) from None

    def candidates(self, ingredient_ids: list[str], filters=None) -> tuple[list[Recipe], list[SourceStatus]]:
        """Recipes from every provider that answers, plus one status per provider."""
        recipes: list[Recipe] = []
        statuses: list[SourceStatus] = []
        seen: set[str] = set()
        seen_origins: set[str] = set()
        for provider in self._providers.values():
            try:
                status = provider.status()
                found = (provider.candidates(ingredient_ids, filters) if filters is not None else provider.candidates(ingredient_ids)) \
                    if status.state == "ok" else []
            except Exception as exc:
                log.warning("recipe provider %s failed: %s", provider.id, type(exc).__name__)
                statuses.append(SourceStatus(provider=provider.id, name=provider.name, state="unavailable",
                                             message=f"{provider.name} is unavailable right now; showing other sources."))
                continue
            kept = []
            for r in found:
                origin = source_key(r)
                if not r.id.startswith(f"{provider.id}:") or r.id in seen or (origin and origin in seen_origins):
                    continue   # wrong namespace, repeated, or the same original recipe from an earlier source
                kept.append(r)
                seen.add(r.id)
                if origin:
                    seen_origins.add(origin)
            recipes.extend(kept)
            statuses.append(status.model_copy(update={"recipe_count": len(kept)}) if status.state == "ok" else status)
        return recipes, statuses

    def statuses(self) -> list[SourceStatus]:
        out = []
        for provider in self._providers.values():
            try:
                out.append(provider.status())
            except Exception:
                out.append(SourceStatus(provider=provider.id, name=provider.name, state="unavailable",
                                        message=f"{provider.name} is unavailable right now."))
        return out
