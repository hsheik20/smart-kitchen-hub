"""Turn TheMealDB meal JSON into canonical `Recipe` objects (M4.3, ADR-041). Pure, no network.

Everything here is deterministic and conservative:
- an ingredient links to the catalog only through the catalog's own lookup or the short reviewed
  table below; anything else stays unlinked and shows as "can't check" (never guessed);
- a catalog ingredient listed twice becomes one line with both measures (`merge_lines`);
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
from .ingredient_aliases import PROVIDER_NAMES
from .source_policy import SourcePolicy, domain_of
from ..classify import classify_mealdb, values
from ..discovery import meal_types_for_category
from ..models import MAX_AMOUNT, Quantity, Recipe, RecipeIngredient, RecipeSource, RecipeStep
from ..quantities import amount_in, clean, combine_accuracy, comparable, is_known

PROVIDER_ID = "themealdb"
PROVIDER_NAME = "TheMealDB"
SITE = "https://www.themealdb.com"
LICENSE_NOTE = (
    "Recipe data from TheMealDB's free API (test key, educational use). TheMealDB's terms allow "
    "content returned by its official API to be copied and modified; the original recipe is linked "
    "where TheMealDB lists one."
)

# Reviewed provider spellings, shared with Tiny Plates (ingredient_aliases.py).
MEALDB_NAMES = PROVIDER_NAMES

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


def _measure_text(q: Quantity) -> str:
    return q.display_text or "amount not given"


def merge_lines(first: RecipeIngredient, name: str, quantity: Quantity) -> RecipeIngredient:
    """One recipe line for a catalog ingredient the provider listed twice. Both names and both measures
    stay visible. The amounts are added only when both are known and their units convert exactly (same
    dimension, never mass↔volume); otherwise the total is unknown. Nothing is estimated."""
    names = first.display_name if clean_text(name) == clean_text(first.display_name) else f"{first.display_name} and {name}"
    text = f"{_measure_text(first.quantity)} + {_measure_text(quantity)}"[:80]
    total = None
    if is_known(first.quantity) and is_known(quantity) and comparable(first.quantity, quantity):
        amount = clean(first.quantity.amount + amount_in(quantity, first.quantity.unit))   # type: ignore[operator,arg-type]
        if amount <= MAX_AMOUNT:
            total = Quantity(amount=amount, unit=first.quantity.unit,
                             accuracy=combine_accuracy(first.quantity.accuracy, quantity.accuracy), display_text=text)
    return first.model_copy(update={"display_name": names[:80], "preparation": None,
                                    "quantity": total or Quantity.unknown(text)})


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


def _text(value: Any) -> Optional[str]:
    return " ".join(value.split())[:60] or None if isinstance(value, str) else None


def _http_url(value: Any) -> Optional[str]:
    if isinstance(value, str) and re.match(r"^https?://[^\s]{1,500}$", value.strip()):
        return value.strip()
    return None


_POLICY: Optional[SourcePolicy] = None


def _policy() -> SourcePolicy:
    global _POLICY
    if _POLICY is None:
        _POLICY = SourcePolicy.load()
    return _POLICY


def meal_to_recipe(meal: dict[str, Any], retrieved_at: Optional[datetime] = None,
                   policy: Optional[SourcePolicy] = None) -> Recipe:
    """Canonical recipe from one lookup.php meal. Raises ValueError on data that can't be trusted."""
    meal_id = str(meal.get("idMeal") or "")
    title = " ".join(str(meal.get("strMeal") or "").split())
    if not _MEAL_ID.match(meal_id) or not title:
        raise ValueError("meal without a valid id or title")

    ingredients: list[RecipeIngredient] = []
    by_id: dict[str, int] = {}
    for n in range(1, 21):
        name = " ".join(str(meal.get(f"strIngredient{n}") or "").split())
        if not name:
            continue
        quantity, prep = parse_measure(meal.get(f"strMeasure{n}"))
        ingredient_id = map_ingredient(name)
        if ingredient_id in by_id:
            # The same catalog ingredient listed twice ("Butter" for frying and "Butter" for the sauce,
            # SKH-37b): one checked line that keeps both measures (merge_lines), instead of a second line
            # shown as "can't check". Amounts are added only when both are exact and convertible.
            i = by_id[ingredient_id]
            ingredients[i] = merge_lines(ingredients[i], name, quantity)
            continue
        if ingredient_id:
            by_id[ingredient_id] = len(ingredients)
        ingredients.append(RecipeIngredient(ingredient_id=ingredient_id, display_name=name[:80],   # provider's wording
                                            quantity=quantity, preparation=prep))
    if not ingredients:
        raise ValueError("meal without ingredients")

    original_url = _http_url(meal.get("strSource"))
    # Option (b), owner Dec 3 (docs/SOURCE_RIGHTS.md): when the original publisher is on our blocklist, the
    # steps are not shown (link-only); listing, ingredients and matching are unchanged.
    blocked = (policy or _policy()).is_blocked(original_url)
    steps = [] if blocked else [RecipeStep(number=i, text=t) for i, t in enumerate(split_instructions(meal.get("strInstructions")), 1)]
    tags = [t for t in (meal.get("strCategory"), meal.get("strArea")) if isinstance(t, str) and t.strip()]
    tags += [t.strip() for t in str(meal.get("strTags") or "").split(",") if t.strip() and t.strip() not in tags]

    source = RecipeSource(
        provider=PROVIDER_ID,
        provider_recipe_id=meal_id,
        name=PROVIDER_NAME,
        url=f"{SITE}/meal/{meal_id}",
        original_url=original_url,
        creator=None,      # TheMealDB doesn't name who wrote a recipe
        publisher=None,    # nor who first published it; the original link is kept instead
        license_note=(f"Steps not shown: the original publisher ({domain_of(original_url)}) doesn't permit reuse of its "
                      f"recipes. Open the original to cook it. {LICENSE_NOTE}") if blocked else LICENSE_NOTE,
        instruction_display_allowed=not blocked,
        retrieved_at=retrieved_at or datetime.now(timezone.utc),
        is_sample_data=False,
    )
    tags_ = classify_mealdb(title, _text(meal.get("strCategory")), _text(meal.get("strArea")), _text(meal.get("strCountry")))
    return Recipe(id=f"{PROVIDER_ID}:{meal_id}", title=title[:120], source=source, servings=None,
                  prep_minutes=None, cook_minutes=None, total_minutes=None, ingredients=ingredients,
                  steps=steps, tags=tags[:8], rating=None,
                  meal_types=meal_types_for_category(meal.get("strCategory")),
                  cuisines=values(tags_, "cuisine"), occasions=values(tags_, "occasion"), dishes=values(tags_, "dish"),
                  classifications=tags_)
