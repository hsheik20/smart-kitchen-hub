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
# Dec 6 (SKH-37c, ADR-056): eight more, chosen from the countries TheMealDB actually lists; the two
# owner-approved groups (Mediterranean, Middle Eastern) are unchanged.
CUISINES: dict[str, tuple[str, list[str], bool]] = {
    "american": ("American", ["United States"], False),
    "british": ("British", ["United Kingdom"], False),
    "chinese": ("Chinese", ["China"], False),
    "french": ("French", ["France"], False),
    "greek": ("Greek", ["Greece"], False),
    "indian": ("Indian", ["India"], False),
    "italian": ("Italian", ["Italy"], False),
    "japanese": ("Japanese", ["Japan"], False),
    "mexican": ("Mexican", ["Mexico"], False),
    "spanish": ("Spanish", ["Spain"], False),
    "thai": ("Thai", ["Thailand"], False),
    "turkish": ("Turkish", ["Turkey"], False),
    "vietnamese": ("Vietnamese", ["Vietnam"], False),
    # Larger groups are ordered by TheMealDB's recipe count (Dec 6): live browsing queries only the first
    # MAX_CUISINE_QUERIES; membership (and the recipe library) uses the whole list.
    "caribbean": ("Caribbean", ["Jamaica", "Dominica", "Cayman Islands", "Barbados", "Cuba", "Aruba",
                                "Antigua and Barbuda", "Bahamas"], True),
    "latin-american": ("Latin American", ["Colombia", "Brazil", "Argentina", "Venezuela", "Uruguay", "Chile",
                                          "Costa Rica", "Mexico", "Cuba"], True),
    "mediterranean": ("Mediterranean", ["Spain", "Turkey", "Italy", "Greece", "Tunisia", "Morocco"], True),
    "middle-eastern": ("Middle Eastern", ["Turkey", "Saudi Arabia", "Egypt", "Syria"], True),
    "southeast-asian": ("Southeast Asian", ["Thailand", "Vietnam", "Cambodia", "Malaysia", "Philippines", "Laos"], True),
}
MAX_CUISINE_QUERIES = 6

# Both spellings TheMealDB uses for each country (adjective form from list.php?a=list).
_ADJECTIVE = {"United States": "American", "Italy": "Italian", "India": "Indian", "Mexico": "Mexican",
              "China": "Chinese", "Japan": "Japanese", "Thailand": "Thai", "Spain": "Spanish", "Turkey": "Turkish",
              "Greece": "Greek", "Tunisia": "Tunisian", "Morocco": "Moroccan", "Saudi Arabia": "Saudi Arabian",
              "Egypt": "Egyptian", "Syria": "Syrian", "United Kingdom": "British", "France": "French",
              "Vietnam": "Vietnamese", "Jamaica": "Jamaican", "Barbados": "Barbadian", "Cayman Islands": "Caymanian",
              "Cuba": "Cuban", "Aruba": "Aruban", "Antigua and Barbuda": "Antiguan", "Bahamas": "Bahamian",
              "Colombia": "Colombian", "Brazil": "Brazilian", "Argentina": "Argentinian", "Venezuela": "Venezuelan",
              "Uruguay": "Uruguayan", "Chile": "Chilean", "Costa Rica": "Costa Rican", "Cambodia": "Cambodian",
              "Malaysia": "Malaysian", "Philippines": "Filipino", "Laos": "Laotian"}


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


def cuisines_for(area: Optional[str], country: Optional[str] = None) -> list[str]:
    """Cuisine ids from the provider's own area and country fields (TheMealDB fills `strCountry` for every
    meal, including the 190 without `strArea`, checked Dec 6). Both are provider metadata; nothing is inferred."""
    return list(dict.fromkeys(cuisines_for_area(area) + cuisines_for_area(country)))


def meal_types_for_category(category: Optional[str]) -> list[str]:
    mt = CATEGORY_MEAL_TYPE.get((category or "").strip())
    return [mt] if mt else []


def area_matches(area: Optional[str], cuisine: str) -> bool:
    return cuisine in cuisines_for_area(area)


# Meal occasions and dish categories (Dec 6, SKH-37c, ADR-056). How recipes get them: classify.py.
OCCASIONS: dict[str, str] = {"breakfast": "Breakfast", "lunch": "Lunch", "dinner": "Dinner", "snack": "Snack"}
DISHES: dict[str, str] = {
    "pasta": "Pasta", "noodles": "Noodles", "rice": "Rice", "soup": "Soup", "salad": "Salad", "curry": "Curry",
    "chicken": "Chicken", "beef": "Beef", "lamb": "Lamb", "pork": "Pork", "seafood": "Seafood",
    "vegetarian": "Vegetarian", "vegan": "Vegan", "dessert": "Dessert", "side": "Sides", "starter": "Starters",
    # Baking (SKH-41, ADR-058): shown under a "Baking" heading in the same Dish filter.
    "bread": "Bread", "cake": "Cake", "cookies": "Cookies", "pastry": "Pastries", "pie": "Pies & Tarts",
    "muffins": "Muffins & Scones", "brownies": "Brownies & Bars",
}
BAKING_DISHES = ["bread", "cake", "cookies", "pastry", "pie", "muffins", "brownies"]

from dataclasses import dataclass  # noqa: E402
import re  # noqa: E402
import unicodedata  # noqa: E402

# ---------------------------------------------------------------- recipe name search (Dec 14, ADR-061)
SEARCH_MAX_CHARS = 60
SEARCH_MAX_WORDS = 8


def search_words(text: str) -> list[str]:
    """Lower-case words without accents or punctuation: "Crêpes II" -> ["crepes", "ii"]. Letters and digits of any
    script are kept; everything else separates words. The library stores titles in the same form (search_key)."""
    folded = unicodedata.normalize("NFKD", (text or "").casefold())
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", folded)


def search_key(title: str) -> str:
    """A title as stored for searching: its words, space-separated, with a space before and after, so a query word
    matches the START of a title word (" muffin" is in " english muffins ")."""
    return f" {' '.join(search_words(title))} "


def name_relevance(title: str, query: Optional[str]) -> Optional[int]:
    """How well a recipe name matches a search, lower is better; None when it doesn't match. Every query word must
    begin a word of the name (any order). 0: the whole name; 1: the name starts with the query; 2: the name
    contains the query as a phrase; 3: the name contains all its words."""
    words = search_words(query or "")[:SEARCH_MAX_WORDS]
    if not words:
        return None
    key = search_key(title)
    if not all(f" {w}" in key for w in words):
        return None
    phrase = " ".join(words)
    if key.strip() == phrase:
        return 0
    if key.startswith(f" {phrase}"):
        return 1
    return 2 if f" {phrase}" in key else 3


@dataclass(frozen=True)
class DiscoveryFilters:
    """What the user narrowed discovery to. Hard filters: recipes outside them are left out."""
    meal_type: Optional[str] = None     # ADR-048, kept for older clients
    cuisine: Optional[str] = None
    occasion: Optional[str] = None      # ADR-056
    dish: Optional[str] = None
    # Not a filter: how matching will treat pantry staples, so a source that preselects candidates (the
    # recipe library, ADR-054) can order them as matching will. Doesn't make the filters "active".
    assume_staples: bool = False
    # A recipe-name search (ADR-061). A hard filter like the others, but kept out of `active`, which means the meal,
    # cuisine and dish categories (live TheMealDB browses by those).
    query: Optional[str] = None

    @property
    def query_words(self) -> list[str]:
        return search_words(self.query or "")[:SEARCH_MAX_WORDS]

    @property
    def active(self) -> bool:
        return bool(self.meal_type or self.cuisine or self.occasion or self.dish)
