"""Turn TheMealDB meal JSON into canonical `Recipe` objects (M4.3, ADR-041). Pure, no network.

Everything here is deterministic and conservative:
- an ingredient links to the catalog only through the catalog's own lookup or the short reviewed
  table below; anything else stays unlinked and shows as "can't check" (never guessed);
- a measure becomes an amount only when it is a plain number with an optional known unit;
  everything else ("Pinch", "1 (12 oz.)", "3 sprigs") keeps its text with the amount unknown;
- TheMealDB has no servings, times or ratings, so those stay None.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from ..catalog import clean_text, lookup_id
from ..models import MAX_AMOUNT, Quantity, Recipe, RecipeIngredient, RecipeSource, RecipeStep

PROVIDER_ID = "themealdb"
PROVIDER_NAME = "TheMealDB"
SITE = "https://www.themealdb.com"
LICENSE_NOTE = (
    "Recipe data from TheMealDB's free API (test key, educational use). TheMealDB's terms allow "
    "content returned by its official API to be copied and modified; the original recipe is linked "
    "where TheMealDB lists one."
)

# TheMealDB ingredient names that mean a catalog ingredient but aren't catalog aliases. Reviewed by
# hand; kept narrow on purpose. Not added to the catalog itself, so typed kitchen names (and the
# frontend parity cases) are unchanged. Look-alikes stay unlinked: chicken stock, lemon juice,
# garlic powder, red pepper flakes, tomato puree, coconut milk, peanut butter, egg noodles …
MEALDB_NAMES: dict[str, str] = {
    "chicken legs": "chicken", "chicken drumsticks": "chicken", "chicken wings": "chicken",
    "minced garlic": "garlic", "garlic cloves, chopped": "garlic",
    "chopped onion": "onion", "red onion": "onion", "red onions": "onion",
    "extra virgin olive oil": "oil", "sunflower oil": "oil", "canola oil": "oil", "rapeseed oil": "oil",
    "pepper": "black-pepper",
    "cold water": "water", "warm water": "water", "boiling water": "water",
    "free-range egg, beaten": "egg", "free-range eggs, beaten": "egg", "free-range eggs": "egg",
    "basmati rice": "rice", "jasmine rice": "rice",
    "floury potatoes": "potato", "red potatoes": "potato", "small potatoes": "potato",
    "red pepper": "bell-pepper", "green pepper": "bell-pepper", "yellow pepper": "bell-pepper",
    "semi-skimmed milk": "milk",
    "penne pasta": "pasta",
}

_UNIT_WORDS: dict[str, str] = {}
for _code, _words in {
    "g": ["g", "gr", "gm", "gram", "grams"],
    "kg": ["kg", "kgs", "kilogram", "kilograms"],
    "ml": ["ml", "millilitre", "millilitres", "milliliter", "milliliters"],
    "l": ["l", "litre", "litres", "liter", "liters"],
    "tsp": ["tsp", "tsps", "teaspoon", "teaspoons"],
    "tbsp": ["tbsp", "tbsps", "tbs", "tbls", "tblsp", "tablespoon", "tablespoons"],
    "cup": ["cup", "cups"],
    "oz": ["oz", "ounce", "ounces"],
    "lb": ["lb", "lbs", "pound", "pounds"],
    "fl_oz": ["fl oz", "fl. oz"],
    "clove": ["clove", "cloves"],
    "can": ["can", "cans", "tin", "tins"],
    "slice": ["slice", "slices"],
    "bunch": ["bunch", "bunches"],
    # Size words and "whole" describe a count of the ingredient itself ("2 large" eggs).
    "each": ["small", "medium", "large", "whole"],
}.items():
    for _w in _words:
        _UNIT_WORDS[_w] = _code

# "2 chopped" onions: a count of the ingredient plus a preparation word.
_PREP_WORDS = {"chopped", "sliced", "diced", "minced", "grated", "beaten", "crushed", "finely chopped",
               "finely sliced", "thinly sliced", "peeled", "halved"}

_FRACTIONS = {"½": " 1/2", "¼": " 1/4", "¾": " 3/4", "⅓": " 1/3", "⅔": " 2/3", "⅛": " 1/8"}
_NUMBER = r"(\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)"
_MEASURE = re.compile(rf"^{_NUMBER}\s*([a-z][a-z .]*?)?\.?$")
_STEP_HEADER = re.compile(r"^(?:step\s*)?\d+\s*[.):-]?$", re.I)
_STEP_PREFIX = re.compile(r"^(?:step\s*)?\d+\s*[.):-]\s+", re.I)
_MEAL_ID = re.compile(r"^\d{1,10}$")


def _number(text: str) -> Optional[Decimal]:
    try:
        parts = text.split()
        total = Decimal(0)
        for part in parts:
            if "/" in part:
                num, den = part.split("/")
                if Decimal(den) == 0:
                    return None
                total += Decimal(num) / Decimal(den)
            else:
                total += Decimal(part)
        return total.quantize(Decimal("0.001")).normalize()
    except (InvalidOperation, ValueError):
        return None


def parse_measure(raw: Optional[str]) -> tuple[Quantity, Optional[str]]:
    """(quantity, preparation) from a TheMealDB measure. Unparseable → amount unknown, text kept."""
    text = " ".join((raw or "").split())
    if not text:
        return Quantity.unknown(), None
    display = text[:80]
    norm = text.lower()
    for sym, repl in _FRACTIONS.items():
        norm = norm.replace(sym, repl)
    norm = norm.strip()
    m = _MEASURE.match(norm)
    if m:
        amount = _number(m.group(1))
        word = (m.group(2) or "").strip().rstrip(".")
        unit: Optional[str] = None
        prep: Optional[str] = None
        if not word:
            unit = "each"
        elif word in _UNIT_WORDS:
            unit = _UNIT_WORDS[word]
        elif word in _PREP_WORDS:
            unit = "each"   # the measure text already shows the preparation; not repeated
        if unit is not None and amount is not None and 0 < amount <= MAX_AMOUNT:
            return Quantity(amount=amount, unit=unit, accuracy="exact", display_text=display), prep
    return Quantity(amount=None, unit=None, accuracy="unknown", display_text=display), None


def map_ingredient(name: str) -> Optional[str]:
    """Catalog id for a TheMealDB ingredient name, or None (shown as "can't check")."""
    key = clean_text(name)
    return lookup_id(key) or MEALDB_NAMES.get(key)


def split_instructions(text: Optional[str]) -> list[str]:
    """One step per non-empty line, dropping "STEP 1" header lines and leading "2." numbering."""
    steps = []
    for line in (text or "").replace("\r", "\n").split("\n"):
        line = " ".join(line.split())
        if not line or _STEP_HEADER.match(line):
            continue
        line = _STEP_PREFIX.sub("", line)
        if line:
            steps.append(line)
    return steps


def _http_url(value: Any) -> Optional[str]:
    if isinstance(value, str) and re.match(r"^https?://[^\s]{1,500}$", value.strip()):
        return value.strip()
    return None


def meal_to_recipe(meal: dict[str, Any], retrieved_at: Optional[datetime] = None) -> Recipe:
    """Canonical recipe from one lookup.php meal. Raises ValueError on data that can't be trusted."""
    meal_id = str(meal.get("idMeal") or "")
    title = " ".join(str(meal.get("strMeal") or "").split())
    if not _MEAL_ID.match(meal_id) or not title:
        raise ValueError("meal without a valid id or title")

    ingredients: list[RecipeIngredient] = []
    used_ids: set[str] = set()
    for n in range(1, 21):
        name = " ".join(str(meal.get(f"strIngredient{n}") or "").split())
        if not name:
            continue
        quantity, prep = parse_measure(meal.get(f"strMeasure{n}"))
        ingredient_id = map_ingredient(name)
        if ingredient_id in used_ids:
            # A recipe may list one catalog ingredient twice ("Garlic" and "Minced Garlic"). The first
            # line is checked; later ones are left unlinked rather than merged by guessing.
            ingredient_id = None
        if ingredient_id:
            used_ids.add(ingredient_id)
        ingredients.append(RecipeIngredient(ingredient_id=ingredient_id, display_name=name[:80],   # provider's wording
                                            quantity=quantity, preparation=prep))
    if not ingredients:
        raise ValueError("meal without ingredients")

    steps = [RecipeStep(number=i, text=t) for i, t in enumerate(split_instructions(meal.get("strInstructions")), 1)]
    tags = [t for t in (meal.get("strCategory"), meal.get("strArea")) if isinstance(t, str) and t.strip()]
    tags += [t.strip() for t in str(meal.get("strTags") or "").split(",") if t.strip() and t.strip() not in tags]

    source = RecipeSource(
        provider=PROVIDER_ID,
        provider_recipe_id=meal_id,
        name=PROVIDER_NAME,
        url=f"{SITE}/meal/{meal_id}",
        original_url=_http_url(meal.get("strSource")),
        creator=None,      # TheMealDB doesn't name who wrote a recipe
        publisher=None,    # nor who first published it; the original link is kept instead
        license_note=LICENSE_NOTE,
        instruction_display_allowed=True,
        retrieved_at=retrieved_at or datetime.now(timezone.utc),
        is_sample_data=False,
    )
    return Recipe(id=f"{PROVIDER_ID}:{meal_id}", title=title[:120], source=source, servings=None,
                  prep_minutes=None, cook_minutes=None, total_minutes=None, ingredients=ingredients,
                  steps=steps, tags=tags[:8], rating=None)
