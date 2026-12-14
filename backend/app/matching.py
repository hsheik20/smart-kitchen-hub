"""Deterministic, quantity-aware recipe matching (SKH-04 / SKH-13 groundwork).

Presence-based `match_pct` is the primary ranking signal; quantity checks are
reported per ingredient. No AI is involved.

"Can't check" (M4.2, ADR-038): a recipe ingredient with no catalog id can only be
checked against an inventory item with exactly the same name. Without one, the hub
cannot tell whether the user has it, so it is reported as `cant_check`, is never
counted as missing, and is left out of `match_pct`. Recipes are ranked by how much
of them could be checked first (see `coverage_group`), so a high percentage over
very few checkable ingredients can't outrank a well-checked recipe.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from .catalog import BY_ID
from .discovery import CUISINES, MEAL_TYPES, name_relevance
from .providers.tinyplates_parse import THERMOMIX_FAMILY
from .inventory import ResolvedInventory, resolve_inventory
from .models import (
    Availability,
    IngredientCheck,
    MatchRequest,
    MatchResponse,
    RankingRule,
    Recipe,
    RecipeIngredient,
    RecipeMatch,
)
from .quantities import clean, comparable, is_known, scale, shortfall

PRESENT = {"have_enough", "have_unknown_amount", "have_insufficient", "have_incompatible_unit", "assumed_staple"}

DATA_NOTE = (
    "Recipes are original sample data written for this project. Inventory is taken "
    "from this request only; nothing is stored. Ratings are unavailable."
)


def scale_factor(servings_wanted: Optional[int], recipe_servings: Optional[int]) -> Optional[Decimal]:
    """servings_wanted / recipe_servings when both are known, else None (amounts as written)."""
    if servings_wanted is None or recipe_servings is None:
        return None
    return Decimal(servings_wanted) / Decimal(recipe_servings)


def check_ingredient(
    ing: RecipeIngredient,
    inventory: ResolvedInventory,
    factor: Optional[Decimal],
    assume_staples: bool,
) -> IngredientCheck:
    required = scale(ing.quantity, factor)
    rec = inventory.find(ing)
    base = {"ingredient_id": ing.ingredient_id, "display_name": ing.display_name, "optional": ing.optional, "required": required}

    conflict = inventory.conflict_for(ing)
    if conflict is not None:
        # Several kitchen items count as this ingredient (ADR-039): presence is known, but no single
        # amount can be compared until the user resolves it in My Kitchen.
        if any(r.availability != Availability.OUT for r in conflict):
            return IngredientCheck(**base, status="have_unknown_amount")
        return IngredientCheck(**base, status="optional_missing" if ing.optional else "missing")
    if rec is None and ing.ingredient_id is None:
        # Not in the catalog and nothing in the inventory by that exact name: unknown, not missing.
        return IngredientCheck(**base, status="cant_check")
    if rec is None or rec.availability == Availability.OUT:
        if ing.optional:
            return IngredientCheck(**base, status="optional_missing")
        staple = ing.ingredient_id is not None and BY_ID[ing.ingredient_id].is_staple
        if assume_staples and staple:
            return IngredientCheck(**base, status="assumed_staple")
        return IngredientCheck(**base, status="missing")

    on_hand = rec.quantity
    if not is_known(required) or not is_known(on_hand):
        return IngredientCheck(**base, status="have_unknown_amount", on_hand=on_hand)
    if not comparable(required, on_hand):
        return IngredientCheck(**base, status="have_incompatible_unit", on_hand=on_hand)
    short = shortfall(required, on_hand)
    if short is None:
        return IngredientCheck(**base, status="have_enough", on_hand=on_hand)
    return IngredientCheck(**base, status="have_insufficient", on_hand=on_hand, shortfall=short)


def _pct(part: int, whole: int) -> Optional[int]:
    """Integer percentage, rounded half up; None when there is nothing to measure."""
    if whole == 0:
        return None
    return (part * 200 + whole) // (2 * whole)


def coverage_group(checkable: int, required: int) -> int:
    """0: at least half of the required ingredients can be checked (or there are none to check);
    1: fewer than half (low coverage); 2: none of them can be checked."""
    if required == 0 or checkable * 2 >= required:
        return 0
    return 1 if checkable > 0 else 2


def match_recipe(
    recipe: Recipe,
    inventory: ResolvedInventory,
    *,
    servings: Optional[int] = None,
    assume_staples: bool = False,
    max_minutes: Optional[int] = None,
    meal_type: Optional[str] = None,
    cuisine: Optional[str] = None,
) -> RecipeMatch:
    factor = scale_factor(servings, recipe.servings)
    checks = [check_ingredient(i, inventory, factor, assume_staples) for i in recipe.ingredients]
    required = [c for c in checks if not c.optional]

    cant = [c.display_name for c in required if c.status == "cant_check"]
    checkable = len(required) - len(cant)
    missing = [c.display_name for c in required if c.status == "missing"]
    shortages = [c.display_name for c in required if c.status == "have_insufficient"]
    cannot = [c.display_name for c in required if c.status in ("have_unknown_amount", "have_incompatible_unit")]
    assumed = [c.display_name for c in required if c.status == "assumed_staple"]
    present = sum(1 for c in required if c.status in PRESENT)
    # Kitchen ingredients actually used (not staples assumed on hand): "substantial" dishes use 2 or more.
    uses = len({c.ingredient_id for c in required if c.ingredient_id and c.status in PRESENT and c.status != "assumed_staple"
                and not (BY_ID.get(c.ingredient_id) and BY_ID[c.ingredient_id].is_staple)})

    reasons: list[str] = []
    rules: list[str] = []

    def add(rule: str, text: str) -> None:
        reasons.append(text)
        rules.append(rule)

    if required and checkable == 0:
        add("coverage", "None of the required ingredients can be checked (not in the ingredient catalog); ranked last")
    elif not missing:
        add("ready", ("All checkable ingredients on hand" if cant else "All required ingredients on hand")
                       + (" (some assumed staples)" if assumed else ""))
    else:
        add("missing", f"Missing {len(missing)} required: {', '.join(missing)}")
    if cant:
        add("coverage", f"Can't check {len(cant)} of {len(required)} (not in the ingredient catalog): {', '.join(cant)}")
    if coverage_group(checkable, len(required)) == 1:
        add("coverage", f"Only {checkable} of {len(required)} required ingredients can be checked; "
                       "ranked after recipes that can be checked more fully")
    if uses == 1 and inventory.kitchen_size >= 2:
        add("kitchen_uses", "Uses only 1 of your ingredients; dishes using more of them are listed first")
    if shortages:
        add("shortfall", f"Not enough: {', '.join(shortages)}")
    if cannot:
        add("info", f"Amount not compared (unknown amount or incompatible units): {', '.join(cannot)}")
    if checkable and not missing and not shortages and not cannot and not assumed and not cant:
        add("shortfall", "Enough of every required ingredient")
    if assumed:
        add("info", f"Assumed pantry staples (not in inventory): {', '.join(assumed)}")
    if meal_type or cuisine:
        picked = [MEAL_TYPES[meal_type] if meal_type else None, CUISINES[cuisine][0] if cuisine else None]
        add("filters", f"Matches your filters: {' · '.join(p for p in picked if p)}")
    if max_minutes is not None:
        if recipe.total_minutes is None:
            add("time_limit", "Total time unknown; not filtered by time limit")
        else:
            add("time_limit", f"Fits {max_minutes}-min limit ({recipe.total_minutes} min)")
    conflicted = [c.display_name for c in required if inventory.conflict_for_id(c.ingredient_id)]
    if conflicted:
        add("info", f"Needs a choice in My Kitchen (several items count as the same ingredient): {', '.join(conflicted)}")
    if servings is not None and factor is None:
        add("info", "Recipe servings unknown; amounts shown as written")
    if recipe.special_equipment:
        add("equipment", f"Needs special equipment: {', '.join(recipe.special_equipment)}")
    if recipe.source.is_sample_data:
        add("info", "Original sample recipe (demo data)")

    return RecipeMatch(
        recipe_id=recipe.id,
        title=recipe.title,
        source_name=recipe.source.name,
        is_sample_data=recipe.source.is_sample_data,
        total_minutes=recipe.total_minutes,
        servings=recipe.servings,
        servings_requested=servings,
        scale_factor=clean(factor) if factor is not None else None,
        checks=checks,
        match_pct=_pct(present, checkable),
        required_count=len(required),
        checkable_count=checkable,
        cant_check=cant,
        optional_cant_check=[c.display_name for c in checks if c.optional and c.status == "cant_check"],
        missing=missing,
        shortages=shortages,
        cannot_compare=cannot,
        assumed_staples=assumed,
        kitchen_uses=uses,
        special_equipment=recipe.special_equipment,
        occasions=recipe.occasions, dishes=recipe.dishes, cuisines=recipe.cuisines,
        rank_reasons=reasons,
        reason_rules=rules,
        rating=recipe.rating,
    )


# The order recipes are listed in (M4.4, SKH-29). Every reason on a card names one of these codes, or
# "info" when it explains the card but doesn't affect the order. Ratings are never used.
RANKING_RULES: list[RankingRule] = [
    RankingRule(code="filters", description="Only recipes of the meal type and cuisine you picked are shown; a recipe whose meal type or cuisine isn't known is left out while that filter is on."),
    RankingRule(code="time_limit", description="Recipes over your time limit are left out; recipes with an unknown time are kept and marked."),
    RankingRule(code="search", description="When you search by name, only recipes whose name contains every word you typed are shown, and the best name matches come first: the exact name, then names starting with your search, then names containing it, then names with all its words. The order below applies within each."),
    RankingRule(code="coverage", description="Recipes whose required ingredients can mostly be checked come before ones with many can't-check ingredients."),
    RankingRule(code="ready", description="Recipes you can cook now (nothing missing or short among the ingredients that can be checked) come first."),
    RankingRule(code="kitchen_uses", description="Among those, dishes that use 2 or more of your own ingredients come before ones that use 0 or 1."),
    RankingRule(code="equipment", description="Standard recipes come before ones that need a Thermomix-style appliance."),
    RankingRule(code="match", description="A higher share of the checkable ingredients on hand ranks higher; fewer can't-check ingredients break ties."),
    RankingRule(code="missing", description="Fewer missing required ingredients ranks higher."),
    RankingRule(code="shortfall", description="Fewer ingredients you don't have enough of ranks higher."),
    RankingRule(code="total_time", description="Shorter total time ranks higher; unknown time comes last."),
    RankingRule(code="title", description="Alphabetical by title, so the order is always the same."),
]


SEARCH_REASONS = {0: "Name matches your search exactly", 1: "Name starts with your search",
                  2: "Name contains your search", 3: "Name contains every word of your search"}


def match_recipes(recipes: list[Recipe], request: MatchRequest) -> MatchResponse:
    inventory = resolve_inventory(request.inventory)
    matches = [
        match_recipe(r, inventory, servings=request.servings, assume_staples=request.assume_staples, max_minutes=request.max_minutes,
                     meal_type=request.meal_type, cuisine=request.cuisine)
        for r in recipes
        if not (request.max_minutes is not None and r.total_minutes is not None and r.total_minutes > request.max_minutes)
        # Meal type and cuisine are hard filters for every source (ADR-048); unknown values don't match.
        and (request.meal_type is None or request.meal_type in r.meal_types)
        and (request.cuisine is None or request.cuisine in r.cuisines)
        and (request.occasion is None or request.occasion in r.occasions)   # ADR-056, same positive membership
        and (request.dish is None or request.dish in r.dishes)
        and (request.query is None or name_relevance(r.title, request.query) is not None)   # ADR-061
    ]
    # Coverage group first (ADR-038); within a group the pre-M4.2 order is kept, with fewer
    # can't-check ingredients breaking ties (a no-op when every ingredient is in the catalog).
    # Within a coverage group, dishes using 2+ of the kitchen's own ingredients come before ones using
    # 0-1 (ADR-042), so "how to cook rice" doesn't crowd out real dishes; nothing is excluded.
    # Within a coverage group: recipes you can cook now (nothing missing or short among the checkable
    # ingredients) first (owner, Dec 3); then, within each, dishes using 2+ of the kitchen's own ingredients.
    def order(m: RecipeMatch) -> tuple:
        return (coverage_group(m.checkable_count, m.required_count),
                0 if not m.missing and not m.shortages else 1,
                0 if m.kitchen_uses >= 2 else 1,
                1 if THERMOMIX_FAMILY & set(m.special_equipment) else 0,   # standard recipes first
                -(m.match_pct if m.match_pct is not None else -1), len(m.cant_check),
                len(m.missing), len(m.shortages),
                m.total_minutes if m.total_minutes is not None else 10**6, m.title)

    if request.query is None:
        matches.sort(key=order)
    else:
        # A name search (ADR-061): the best name matches first, then the usual order within each level.
        relevance = {m.recipe_id: name_relevance(m.title, request.query) for m in matches}
        matches.sort(key=lambda m: (relevance[m.recipe_id], *order(m)))
        matches = [m.model_copy(update={"rank_reasons": [SEARCH_REASONS[relevance[m.recipe_id]], *m.rank_reasons],
                                        "reason_rules": ["search", *m.reason_rules]}) for m in matches]
    return MatchResponse(
        matches=matches,
        unmapped_inventory=inventory.unmapped_names,
        inventory_conflicts=inventory.conflict_summaries(),
        assume_staples=request.assume_staples,
        data_note=DATA_NOTE,
        ranking_rules=RANKING_RULES,
    )
