"""Meal-type and cuisine filters (Dec 4, ADR-048). Pure vocabulary and mapping, no network.

TheMealDB facts checked live on Dec 4, 2026:
- its categories are Beef, Breakfast, Chicken, Dessert, Goat, Lamb, Miscellaneous, Pasta, Pork,
  Seafood, Side, Starter, Vegan, Vegetarian (list.php?c=list);
- a meal's cuisine (`strArea`) is written either as an adjective ("British", "Thai") or as a country
  ("United States", "India"); filter.php?a= works reliably with the COUNTRY spelling from
  list.php?a=list ("American" and "Indian" return nothing, "United States" and "India" do);
- search summaries (filter.php?i= / ?c=) already include `strArea`, so cuisine needs no extra calls.
"""
from __future__ import annotations

from typing import Literal, Optional

MealType = Literal["breakfast", "main", "dessert", "starter", "side"]
MEAL_TYPES: dict[str, str] = {"breakfast": "Breakfast & brunch", "main": "Mains", "dessert": "Desserts",
                              "starter": "Starters & snacks", "side": "Sides"}

# TheMealDB category → our meal type. Miscellaneous has no meal type (shown under "All" only).
CATEGORY_MEAL_TYPE: dict[str, str] = {
    "Breakfast": "breakfast", "Dessert": "dessert", "Starter": "starter", "Side": "side",
    "Beef": "main", "Chicken": "main", "Goat": "main", "Lamb": "main", "Pasta": "main", "Pork": "main",
    "Seafood": "main", "Vegan": "main", "Vegetarian": "main",
}
# The categories that make up each meal type (positive membership only, owner Dec 4): a meal from any
# other or unknown category is left unclassified, never counted as a main by elimination.
CATEGORIES_FOR: dict[str, list[str]] = {}
for _cat, _mt in CATEGORY_MEAL_TYPE.items():
    CATEGORIES_FOR.setdefault(_mt, []).append(_cat)

# Our cuisine → (label, TheMealDB country filter values in query order, is a regional group).
# Groups list their members; a member country may belong to a group and its own chip (Italy).
CUISINES: dict[str, tuple[str, list[str], bool]] = {
    "american": ("American", ["United States"], False),
    "italian": ("Italian", ["Italy"], False),
    "indian": ("Indian", ["India"], False),
    "mexican": ("Mexican", ["Mexico"], False),
    "chinese": ("Chinese", ["China"], False),
    "japanese": ("Japanese", ["Japan"], False),
    "thai": ("Thai", ["Thailand"], False),
    "mediterranean": ("Mediterranean", ["Spain", "Turkey", "Italy", "Greece", "Tunisia", "Morocco"], True),
    "middle-eastern": ("Middle Eastern", ["Turkey", "Saudi Arabia", "Egypt", "Syria"], True),
}
MAX_CUISINE_QUERIES = 6

# Both spellings TheMealDB uses for each country (adjective form from list.php?a=list).
_ADJECTIVE = {"United States": "American", "Italy": "Italian", "India": "Indian", "Mexico": "Mexican",
              "China": "Chinese", "Japan": "Japanese", "Thailand": "Thai", "Spain": "Spanish", "Turkey": "Turkish",
              "Greece": "Greek", "Tunisia": "Tunisian", "Morocco": "Moroccan", "Saudi Arabia": "Saudi Arabian",
              "Egypt": "Egyptian", "Syria": "Syrian"}


def cuisines_for_area(area: Optional[str]) -> list[str]:
    """Our cuisine ids (specific and group) for a TheMealDB strArea, in either spelling."""
    if not area:
        return []
    a = area.strip().lower()
    out = []
    for cid, (_, countries, _) in CUISINES.items():
        names = {c.lower() for c in countries} | {_ADJECTIVE[c].lower() for c in countries if c in _ADJECTIVE}
        if a in names:
            out.append(cid)
    return out


def meal_types_for_category(category: Optional[str]) -> list[str]:
    mt = CATEGORY_MEAL_TYPE.get((category or "").strip())
    return [mt] if mt else []


def area_matches(area: Optional[str], cuisine: str) -> bool:
    return cuisine in cuisines_for_area(area)


from dataclasses import dataclass  # noqa: E402


@dataclass(frozen=True)
class DiscoveryFilters:
    """What the user narrowed discovery to. Hard filters: recipes outside them are left out."""
    meal_type: Optional[str] = None
    cuisine: Optional[str] = None
    # Not a filter: how matching will treat pantry staples, so a source that preselects candidates (the
    # recipe library, ADR-054) can order them as matching will. Doesn't make the filters "active".
    assume_staples: bool = False

    @property
    def active(self) -> bool:
        return bool(self.meal_type or self.cuisine)
