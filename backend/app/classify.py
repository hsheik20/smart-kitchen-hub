"""Meal occasion, cuisine and dish-category tags (Dec 6, SKH-37c, ADR-056). Pure and deterministic.

Every tag says where it came from (`RecipeTag.basis` + `detail`):
- "provider": the source's own structured field: TheMealDB's category, area or country;
- "rule": one of the reviewed rules below, applied to the title or to another tag.
Anything the rules don't cover stays unknown (no tag); a recipe with no tag never matches that filter.

Rules (owner-approved Dec 6, conservative):
- Breakfast: the provider's Breakfast category, or a title that clearly names a breakfast dish
  (BREAKFAST_WORDS). Pancakes, waffles, omelettes and crêpes are left out: they're as often dessert or lunch.
- Lunch and dinner: main dishes (provider categories Beef, Chicken, Goat, Lamb, Pasta, Pork, Seafood,
  Vegetarian, Vegan; or a source's own "main" meal type) get both, unless they're breakfast dishes.
- Snack: a title that clearly names a snack (SNACK_WORDS). TheMealDB's free-form tags are not used for
  occasions: on Dec 6 they called cookies and cheesecake "Breakfast" and a lamb fast-food dish "Snack".
- Cuisine: only the provider's area or country field (discovery.cuisines_for).
- Dish categories: the provider's category (Pasta, Chicken, Beef, Lamb, Pork, Seafood, Vegetarian, Vegan,
  Dessert, Side, Starter; a vegan dish is also vegetarian), plus title rules for pasta, noodles, rice, soup,
  salad and curry (DISH_WORDS, with exclusions), and baking types (BAKING_WORDS, SKH-41, ADR-058). Protein categories and vegetarian/vegan come only from the
  provider, never from a title or the ingredient list (the ingredient list can't prove a dish is meat-free).
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

from .discovery import CATEGORY_MEAL_TYPE, cuisines_for
from .models import RecipeTag

BREAKFAST_WORDS = ["breakfast", "porridge", "granola", "muesli", "eggs benedict", "french toast"]
SNACK_WORDS = ["snack", "popcorn", "nachos", "crisps", "dip", "bites"]

# Dish category → (title words, exclusions). Word-boundary matches on the lower-cased title.
DISH_WORDS: dict[str, tuple[list[str], list[str]]] = {
    "pasta": (["pasta", "spaghetti", "lasagne", "lasagna", "penne", "fettuccine", "fettucine", "linguine",
               "tagliatelle", "macaroni", "ravioli", "cannelloni", "carbonara", "orzo", "rigatoni", "fusilli",
               "tortellini", "pappardelle"], []),
    "noodles": (["noodle", "noodles", "pho", "ramen", "udon", "soba", "pad thai", "chow mein", "lo mein", "laksa"], []),
    "rice": (["rice", "risotto", "paella", "biryani", "pilaf", "pilau", "plov", "jambalaya", "congee", "kedgeree",
              "nasi"], ["rice noodle", "rice noodles", "rice paper", "rice flour"]),
    "soup": (["soup", "chowder", "bisque", "gazpacho", "minestrone", "borscht", "pho", "laksa"], []),
    "salad": (["salad"], []),
    "curry": (["curry", "curried"], ["kebab", "kebabs"]),
}

# Provider category → dish categories (positive membership; Breakfast and Miscellaneous have none).
CATEGORY_DISHES: dict[str, list[str]] = {
    "Pasta": ["pasta"], "Chicken": ["chicken"], "Beef": ["beef"], "Lamb": ["lamb"], "Pork": ["pork"],
    "Seafood": ["seafood"], "Vegetarian": ["vegetarian"], "Vegan": ["vegan", "vegetarian"], "Dessert": ["dessert"],
    "Side": ["side"], "Starter": ["starter"],
}
MAIN_CATEGORIES = {c for c, mt in CATEGORY_MEAL_TYPE.items() if mt == "main"}


def _words(title: str, words: Iterable[str]) -> Optional[str]:
    t = " ".join(title.lower().replace("&", " and ").split())
    for w in words:
        if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", t):
            return w
    return None


# Baking dish values from titles (SKH-41, ADR-058). Words that also name savoury dishes ("fish cake", "fish pie",
# "cookies" as a garnish) count only when the source already calls the recipe a dessert (`dessert_only`).
# Reviewed against all 793 TheMealDB titles on Dec 10 (tests/test_wikibooks.py pins the exclusions).
BAKING_WORDS: dict[str, tuple[list[str], list[str], bool]] = {
    "bread": (["bread", "breads", "loaf", "focaccia", "brioche", "bagel", "bagels", "naan", "flatbread", "flatbreads",
               "cornbread", "buns"],
              ["tomato bread", "bread omelette", "bread and butter", "bread sauce", "breadcrumbs", "bread pudding",
               "wrapped in", "with bread", "bread with", "toasted flatbread", "pork buns", "steamed buns"], False),
    "cake": (["cake", "cakes", "cheesecake", "cupcake", "cupcakes", "gateau", "gâteau", "torte"],
             ["fish cake", "fish cakes", "crab cake", "crab cakes", "potato cake", "potato cakes", "rice cake"], True),
    "cookies": (["cookie", "cookies", "shortbread", "biscotti", "snickerdoodles", "macaroons"],
                ["cookie crust", "cookie base", "cookie crumbs"], True),
    "pastry": (["pastry", "pastries", "croissant", "croissants", "strudel", "baklava", "eclair", "eclairs", "éclair",
                "profiteroles", "turnover", "turnovers", "empanada", "empanadas"], [], False),
    "pie": (["pie", "pies", "tart", "tarts", "tarte", "galette"], [], True),
    "muffins": (["muffin", "muffins", "scone", "scones"], [], False),
    "brownies": (["brownie", "brownies", "blondie", "blondies", "flapjack", "flapjacks", "traybake", "bars"], [], True),
}


def baking_title_tags(title: str, dessert: bool) -> list[RecipeTag]:
    tags = []
    for dish, (words, exclude, dessert_only) in BAKING_WORDS.items():
        if dessert_only and not dessert:
            continue
        if (w := _words(title, words)) and not _words(title, exclude):
            tags.append(RecipeTag(facet="dish", value=dish, basis="rule", detail=f'title says "{w}"'))
    return tags


def title_tags(title: str) -> list[RecipeTag]:
    """Rule-based tags from a title alone: breakfast/snack occasions and dish categories."""
    tags: list[RecipeTag] = []
    if (w := _words(title, BREAKFAST_WORDS)):
        tags.append(RecipeTag(facet="occasion", value="breakfast", basis="rule", detail=f'title says "{w}"'))
    if (w := _words(title, SNACK_WORDS)):
        tags.append(RecipeTag(facet="occasion", value="snack", basis="rule", detail=f'title says "{w}"'))
    for dish, (words, exclude) in DISH_WORDS.items():
        if (w := _words(title, words)) and not _words(title, exclude):
            tags.append(RecipeTag(facet="dish", value=dish, basis="rule", detail=f'title says "{w}"'))
    return tags


def main_dish_occasions(tags: list[RecipeTag], why: str) -> list[RecipeTag]:
    """Lunch and dinner for a main dish, unless it's already a breakfast dish."""
    if any(t.facet == "occasion" and t.value == "breakfast" for t in tags):
        return []
    return [RecipeTag(facet="occasion", value=v, basis="rule", detail=f"main dish ({why})") for v in ("lunch", "dinner")]


def classify_mealdb(title: str, category: Optional[str], area: Optional[str], country: Optional[str]) -> list[RecipeTag]:
    """All tags for one TheMealDB meal, provider tags first."""
    cat = (category or "").strip()
    tags: list[RecipeTag] = []
    if cat == "Breakfast":
        tags.append(RecipeTag(facet="occasion", value="breakfast", basis="provider", detail='TheMealDB category "Breakfast"'))
    for dish in CATEGORY_DISHES.get(cat, []):
        tags.append(RecipeTag(facet="dish", value=dish, basis="provider", detail=f'TheMealDB category "{cat}"'))
    for c in cuisines_for(area, country):
        tags.append(RecipeTag(facet="cuisine", value=c, basis="provider",
                              detail=f'TheMealDB area "{area}"' if area else f'TheMealDB country "{country}"'))
    tags += title_tags(title)
    tags += baking_title_tags(title, dessert=cat == "Dessert")
    if cat in MAIN_CATEGORIES:
        tags += main_dish_occasions(tags, f'TheMealDB category "{cat}"')
    return dedupe(tags)


def classify_generic(title: str, meal_types: list[str]) -> list[RecipeTag]:
    """Tags for a recipe without provider categories (the sample recipes): title rules, and lunch/dinner
    for a recipe its author marked as a main."""
    tags = title_tags(title)
    if "main" in meal_types:
        tags += main_dish_occasions(tags, "marked as a main")
    return dedupe(tags)


def provider_categories_for(occasion: Optional[str], dish: Optional[str]) -> list[str]:
    """TheMealDB categories worth browsing live for an occasion or dish filter. Tags that come only from
    title rules (rice, soup, salad …) or snack can't be browsed live: [] (the recipe library covers them).
    Matching still applies the filter to every recipe, so a wider list never lets a wrong recipe through."""
    cats: Optional[set[str]] = None
    if occasion == "breakfast":
        cats = {"Breakfast"}
    elif occasion in ("lunch", "dinner"):
        cats = set(MAIN_CATEGORIES)
    elif occasion is not None:
        cats = set()
    if dish is not None:
        by_dish = {c for c, dishes in CATEGORY_DISHES.items() if dish in dishes}
        cats = by_dish if cats is None else cats & by_dish
    return sorted(cats or [])


def dedupe(tags: list[RecipeTag]) -> list[RecipeTag]:
    """First tag wins per (facet, value), so a provider tag is kept over a rule saying the same thing."""
    seen, out = set(), []
    for t in tags:
        if (t.facet, t.value) not in seen:
            seen.add((t.facet, t.value))
            out.append(t)
    return out


def values(tags: list[RecipeTag], facet: str) -> list[str]:
    return [t.value for t in tags if t.facet == facet]
