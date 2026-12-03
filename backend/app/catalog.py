"""Ingredient catalog and deterministic name normalization.

Covers the ingredients used by the original sample recipes plus common
groceries (M4.2, ~30 items). Unmapped text is reported back to the caller,
never dropped. Matching is exact after cleaning, with one narrow plural
fallback (see `lookup_id`); there is no fuzzy matching.
"""
from __future__ import annotations

from typing import Optional

from .models import Ingredient

INGREDIENTS: list[Ingredient] = [
    Ingredient(id="chicken", name="chicken", aliases=["chicken breast", "chicken breasts", "boneless chicken breast", "chicken thigh", "chicken thighs"], category="protein", default_unit="g"),
    Ingredient(id="rice", name="rice", aliases=["white rice", "long-grain white rice", "long grain rice"], category="grain", default_unit="g"),
    Ingredient(id="zucchini", name="zucchini", aliases=["zucchinis", "courgette", "courgettes"], category="produce", default_unit="each"),
    Ingredient(id="sweet-potato", name="sweet potato", aliases=["sweet potatoes", "yam", "yams"], category="produce", default_unit="each"),
    Ingredient(id="garlic", name="garlic", aliases=["garlic clove", "garlic cloves"], category="produce", default_unit="clove"),
    Ingredient(id="onion", name="onion", aliases=["onions", "yellow onion", "yellow onions"], category="produce", default_unit="each"),
    Ingredient(id="oil", name="oil", aliases=["olive oil", "vegetable oil", "cooking oil", "neutral oil"], category="pantry", default_unit="ml", is_staple=True),
    Ingredient(id="salt", name="salt", aliases=["table salt", "kosher salt", "sea salt"], category="pantry", default_unit="g", is_staple=True),
    Ingredient(id="black-pepper", name="black pepper", aliases=["ground black pepper"], category="pantry", default_unit="g", is_staple=True),
    Ingredient(id="water", name="water", aliases=["purified water", "bottled water", "drinking water", "tap water", "spring water"], category="pantry", default_unit="ml", is_staple=True),
    # M4.2 (Dec 3, 2026): common groceries. None are staples, so none are ever assumed on hand.
    Ingredient(id="orange", name="orange", aliases=["navel orange", "navel oranges", "mandarin orange"], category="produce", default_unit="each"),
    Ingredient(id="banana", name="banana", aliases=[], category="produce", default_unit="each"),
    Ingredient(id="apple", name="apple", aliases=["red apple", "green apple"], category="produce", default_unit="each"),
    Ingredient(id="lemon", name="lemon", aliases=[], category="produce", default_unit="each"),
    Ingredient(id="tomato", name="tomato", aliases=["tomatoes", "roma tomato", "roma tomatoes", "cherry tomatoes"], category="produce", default_unit="each"),
    Ingredient(id="potato", name="potato", aliases=["potatoes", "russet potato", "russet potatoes", "yukon gold potato", "yukon gold potatoes"], category="produce", default_unit="each"),
    Ingredient(id="carrot", name="carrot", aliases=["baby carrots"], category="produce", default_unit="each"),
    Ingredient(id="bell-pepper", name="bell pepper", aliases=["red bell pepper", "green bell pepper", "yellow bell pepper", "sweet pepper"], category="produce", default_unit="each"),
    Ingredient(id="broccoli", name="broccoli", aliases=["broccoli florets"], category="produce", default_unit="g"),
    Ingredient(id="spinach", name="spinach", aliases=["baby spinach"], category="produce", default_unit="g"),
    Ingredient(id="mushroom", name="mushroom", aliases=["white mushroom", "white mushrooms", "button mushroom", "button mushrooms", "cremini mushrooms"], category="produce", default_unit="g"),
    Ingredient(id="egg", name="egg", aliases=["eggs", "large egg", "large eggs"], category="protein", default_unit="each"),
    Ingredient(id="beef", name="beef", aliases=["ground beef", "beef mince", "minced beef"], category="protein", default_unit="g"),
    Ingredient(id="milk", name="milk", aliases=["whole milk", "2% milk", "skim milk"], category="dairy", default_unit="ml"),
    Ingredient(id="butter", name="butter", aliases=["unsalted butter", "salted butter"], category="dairy", default_unit="g"),
    Ingredient(id="cheese", name="cheese", aliases=["cheddar", "cheddar cheese", "shredded cheese", "mozzarella", "mozzarella cheese"], category="dairy", default_unit="g"),
    Ingredient(id="bread", name="bread", aliases=["sliced bread", "white bread", "whole wheat bread"], category="grain", default_unit="slice"),
    Ingredient(id="pasta", name="pasta", aliases=["spaghetti", "penne", "macaroni"], category="grain", default_unit="g"),
    Ingredient(id="flour", name="flour", aliases=["all-purpose flour", "all purpose flour", "plain flour"], category="pantry", default_unit="g"),
    Ingredient(id="sugar", name="sugar", aliases=["white sugar", "granulated sugar"], category="pantry", default_unit="g"),
]

BY_ID: dict[str, Ingredient] = {i.id: i for i in INGREDIENTS}


def clean_text(value: str) -> str:
    """Lowercase and collapse whitespace."""
    return " ".join(value.strip().lower().split())


def _build_lookup() -> dict[str, str]:
    lookup: dict[str, str] = {}
    for ing in INGREDIENTS:
        for key in [ing.id, ing.name, *ing.aliases]:
            k = clean_text(key)
            if k in lookup and lookup[k] != ing.id:
                raise ValueError(f"catalog alias '{k}' maps to both {lookup[k]} and {ing.id}")
            lookup[k] = ing.id
            lookup[k.replace("-", " ")] = ing.id
    return lookup


_LOOKUP = _build_lookup()


def _singular_forms(word: str) -> list[str]:
    """Candidate singulars for the last word only: berries→berry, tomatoes→tomato, bananas→banana."""
    forms = []
    if word.endswith("ies") and len(word) > 4:
        forms.append(word[:-3] + "y")
    if word.endswith("oes") and len(word) > 4:
        forms.append(word[:-2])
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        forms.append(word[:-1])
    return forms


def lookup_id(text: str) -> Optional[str]:
    """Map free text to a catalog id, or None if unmapped.

    Exact match on the cleaned text first. Otherwise, if the last word looks plural, its singular
    is tried; it maps only when that singular is *exactly* a catalog name or alias, so this can
    never produce a fuzzy or partial match.
    """
    key = clean_text(text)
    if key in _LOOKUP:
        return _LOOKUP[key]
    head, _, last = key.rpartition(" ")
    for form in _singular_forms(last):
        hit = _LOOKUP.get(f"{head} {form}" if head else form)
        if hit is not None:
            return hit
    return None


def is_known_id(ingredient_id: str) -> bool:
    return ingredient_id in BY_ID
