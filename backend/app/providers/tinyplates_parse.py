"""Turn Tiny Plates recipe objects into canonical `Recipe`s (M4.3b, ADR-042). Pure, no network.

Rules (same spirit as TheMealDB, ADR-041):
- a recipe is used only if its source URL is on the reviewed allowlist (source_policy.py); its
  licence, conditions and attribution come from that record, never from guesses;
- images (`media`) are never read;
- an ingredient links to the catalog through the catalog lookup or the reviewed alias table, using
  Tiny Plates' canonical English name; anything else stays "can't check";
- an amount is kept only when it is a single number with a unit we know. dl and cl convert exactly
  to ml; ranges ("2–3"), unknown units ("pinch", "head") and missing amounts stay unknown, with the
  source's wording kept as text;
- servings, times and ratings are copied only when the source published them; a rating needs its
  scale ("best"), otherwise it is left out.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from ..catalog import clean_text, lookup_id
from ..models import MAX_AMOUNT, Quantity, Recipe, RecipeIngredient, RecipeRating, RecipeSource, RecipeStep
from .ingredient_aliases import PROVIDER_NAMES
from .source_policy import SourcePolicy

PROVIDER_ID = "tinyplates"
PROVIDER_NAME = "Tiny Plates"
SITE = "https://www.tinyplates.dev"

# Tiny Plates unit → (our unit, exact factor). Only exact conversions; no density guesses.
UNITS: dict[str, tuple[str, Decimal]] = {
    "g": ("g", Decimal(1)), "gram": ("g", Decimal(1)), "kg": ("kg", Decimal(1)),
    "ml": ("ml", Decimal(1)), "l": ("l", Decimal(1)), "liter": ("l", Decimal(1)), "litre": ("l", Decimal(1)),
    "dl": ("ml", Decimal(100)), "cl": ("ml", Decimal(10)),
    "tsp": ("tsp", Decimal(1)), "teaspoon": ("tsp", Decimal(1)),
    "tbsp": ("tbsp", Decimal(1)), "tablespoon": ("tbsp", Decimal(1)),
    "cup": ("cup", Decimal(1)), "oz": ("oz", Decimal(1)), "ounce": ("oz", Decimal(1)),
    "lb": ("lb", Decimal(1)), "pound": ("lb", Decimal(1)), "fl oz": ("fl_oz", Decimal(1)), "fl-oz": ("fl_oz", Decimal(1)),
    "clove": ("clove", Decimal(1)), "can": ("can", Decimal(1)), "tin": ("can", Decimal(1)),
    "slice": ("slice", Decimal(1)), "bunch": ("bunch", Decimal(1)), "package": ("package", Decimal(1)),
    "piece": ("each", Decimal(1)), "each": ("each", Decimal(1)), "whole": ("each", Decimal(1)),
}
_LOCAL_ID = re.compile(r"^[A-Za-z0-9._-]{1,80}$")

# Appliances most kitchens don't have, from Tiny Plates' English `equipment` names (calibrated on live
# results Dec 3) plus title words as a backup. Recipes needing them are labelled; Thermomix-family
# recipes are also ranked after standard ones (owner decision Dec 3).
SPECIAL_EQUIPMENT: dict[str, str] = {
    "thermomix": "Thermomix", "varoma": "Thermomix", "varoma container": "Thermomix",
    "monsieur cuisine": "Thermomix-style food processor",
    "air fryer": "Air fryer", "air fryer basket": "Air fryer",
    "pressure cooker": "Pressure cooker", "instant pot": "Pressure cooker",
    "slow cooker": "Slow cooker", "sous vide": "Sous-vide cooker",
}
_TITLE_EQUIPMENT = [(re.compile(p, re.I), label) for p, label in (
    (r"\bthermomix\b", "Thermomix"), (r"\bmonsieur cuisine\b", "Thermomix-style food processor"),
    (r"\bfreidora de aire\b|\bair fryer\b", "Air fryer"), (r"\bolla (expr[eé]s|a presi[oó]n)\b", "Pressure cooker"))]
THERMOMIX_FAMILY = {"Thermomix", "Thermomix-style food processor"}

# Roundup pages ("Las 16 mejores recetas…", "17 recetas de pollo…", "Seis tapas clásicas…") list many
# dishes, so they aren't single recipes and are left out. Calibrated on live titles Dec 3.
_COUNT = r"(?:\d+|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|quince|veinte|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty)"
_DISHES = r"(?:recetas|platos|tapas|ideas|postres|aperitivos|propuestas|formas|maneras|recipes|dishes|ways|meals)"
_ROUNDUP = re.compile(rf"(?:^|[\s:…,.(¡¿])(?:las |los |the )?{_COUNT}\s+(?:[^\W\d]+\s+){{0,2}}{_DISHES}\b"
                      rf"|\b(?:las|los) mejores recetas\b|\bthe best recipes\b", re.I)


def is_roundup(title: str) -> bool:
    return bool(_ROUNDUP.search(title or ""))


def special_equipment(obj: dict[str, Any]) -> list[str]:
    found: set[str] = set()
    for e in obj.get("equipment") or []:
        name = e if isinstance(e, str) else (e.get("name") or e.get("id") if isinstance(e, dict) else None)
        if isinstance(name, str) and clean_text(name) in SPECIAL_EQUIPMENT:
            found.add(SPECIAL_EQUIPMENT[clean_text(name)])
    for pattern, label in _TITLE_EQUIPMENT:
        if pattern.search(str(obj.get("title") or "")):
            found.add(label)
    return sorted(found)
_EMPHASIS = re.compile(r"(\*\*|__|\*)(?=\S)(.+?)(?<=\S)\1")


def _decimal(value: Any) -> Optional[Decimal]:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def _fmt(d: Decimal) -> str:
    return format(d.normalize(), "f")


def parse_quantity(q: Any) -> Quantity:
    """Our Quantity from a Tiny Plates {value, max, unit}. Never guesses an amount or a unit."""
    if not isinstance(q, dict):
        return Quantity.unknown()
    value, top = _decimal(q.get("value")), _decimal(q.get("max"))
    raw_unit = " ".join(str(q.get("unit") or "").split()).lower()
    unit_key = raw_unit[:-1] if raw_unit.endswith("s") and raw_unit[:-1] in UNITS else raw_unit
    text = None
    if value is not None:
        text = f"{_fmt(value)}{'–' + _fmt(top) if top is not None else ''}{(' ' + raw_unit) if raw_unit else ''}"[:80]
    if value is None or value <= 0:
        return Quantity.unknown(text)
    if top is not None and top != value:
        return Quantity.unknown(text)                       # a range: not one amount
    if not raw_unit:
        unit, factor = "each", Decimal(1)                   # "2 eggs": a count of the ingredient
    elif unit_key in UNITS:
        unit, factor = UNITS[unit_key]
    else:
        return Quantity.unknown(text)                       # pinch, head, sprig …: kept as written
    amount = value * factor
    if amount > MAX_AMOUNT:
        return Quantity.unknown(text)
    return Quantity(amount=amount.normalize(), unit=unit, accuracy="exact", display_text=text)


def map_ingredient(name: str) -> Optional[str]:
    key = clean_text(name)
    return lookup_id(key) or PROVIDER_NAMES.get(key)


def _plain(text: str) -> str:
    """Instruction text without markdown emphasis markers (**bold**, *italic*)."""
    return " ".join(_EMPHASIS.sub(r"\2", text).split())


def _minutes(duration: Any) -> Optional[int]:
    seconds = duration.get("seconds") if isinstance(duration, dict) else None
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or seconds <= 0:
        return None
    return max(1, round(seconds / 60))


def to_recipe(obj: dict[str, Any], policy: SourcePolicy, retrieved_at: Optional[datetime] = None) -> Optional[Recipe]:
    """Canonical recipe, or None when its source isn't allowlisted (not shown at all).
    Raises ValueError for data that can't be trusted."""
    record = policy.record_for(obj.get("url"))
    if record is None:
        return None
    local_id, title = str(obj.get("id") or ""), " ".join(str(obj.get("title") or "").split())
    if not _LOCAL_ID.match(local_id) or not title:
        raise ValueError("recipe without a valid id or title")
    if is_roundup(title):
        raise ValueError("roundup page, not a single recipe")
    language = obj.get("language")
    if record.language and language != record.language:
        raise ValueError("recipe language doesn't match the allowlisted source")

    ingredients: list[RecipeIngredient] = []
    used: set[str] = set()
    for line in obj.get("ingredients") or []:
        if not isinstance(line, dict):
            continue
        name = " ".join(str(line.get("name") or "").split())
        if not name:
            continue
        ingredient_id = map_ingredient(name)
        if ingredient_id in used:
            ingredient_id = None                     # listed twice: later line unlinked, never merged
        if ingredient_id:
            used.add(ingredient_id)
        original = " ".join(str(line.get("original") or line.get("display") or "").split()) or None
        ingredients.append(RecipeIngredient(
            ingredient_id=ingredient_id, display_name=name[:80], quantity=parse_quantity(line.get("quantity")),
            optional=bool(line.get("optional")), group=(str(line["group"])[:60] if line.get("group") else None),
            original_text=original[:200] if original else None))
    if not ingredients:
        raise ValueError("recipe without ingredients")

    steps: list[RecipeStep] = []
    for ins in obj.get("instructions") or []:
        text = _plain(str(ins.get("text") or "")) if isinstance(ins, dict) else ""
        if text:
            dur = ins.get("duration") if isinstance(ins.get("duration"), dict) else {}
            sec = dur.get("seconds")
            timer = int(sec) if isinstance(sec, (int, float)) and not isinstance(sec, bool) and 0 < sec <= 86400 else None
            steps.append(RecipeStep(number=len(steps) + 1, text=text, timer_seconds=timer))
    if not steps:
        raise ValueError("recipe without instructions")

    serv = obj.get("servings") if isinstance(obj.get("servings"), dict) else {}
    sq = _decimal(serv.get("quantity"))
    servings = int(sq) if sq is not None and sq == sq.to_integral() and 1 <= sq <= 100 and serv.get("max") is None else None
    times = obj.get("times") if isinstance(obj.get("times"), dict) else {}

    rating = None
    r = obj.get("rating") if isinstance(obj.get("rating"), dict) else None
    if r and isinstance(r.get("value"), (int, float)) and isinstance(r.get("best"), (int, float)) and r["best"] > 0:
        count = r.get("count")
        rating = RecipeRating(value=float(r["value"]), scale_max=float(r["best"]),
                              review_count=count if isinstance(count, int) and count >= 0 else None,
                              provider=f"{record.domain} via {PROVIDER_NAME}",
                              retrieved_at=retrieved_at or datetime.now(timezone.utc))

    author = obj.get("author") if isinstance(obj.get("author"), dict) else {}
    tags = [str(t) for t in (obj.get("courses") or []) + (obj.get("cuisines") or []) if isinstance(t, str)][:8]
    source = RecipeSource(
        provider=PROVIDER_ID, provider_recipe_id=local_id, name=PROVIDER_NAME,
        url=None,                                    # Tiny Plates has no public page per recipe
        original_url=obj.get("url"),
        creator=(" ".join(str(author.get("name")).split())[:120] if author.get("name") else None),
        publisher=record.publisher,
        license=record.license, license_url=record.license_url,
        license_note=record.conditions,
        instruction_display_allowed=True,
        retrieved_at=retrieved_at or datetime.now(timezone.utc),
        is_sample_data=False,
    )
    return Recipe(id=f"{PROVIDER_ID}:{local_id}", title=title[:120], source=source, servings=servings,
                  prep_minutes=_minutes(times.get("prep")), cook_minutes=_minutes(times.get("cook")),
                  total_minutes=_minutes(times.get("total")), ingredients=ingredients, steps=steps,
                  tags=tags, rating=rating, language=language if isinstance(language, str) else None,
                  special_equipment=special_equipment(obj))
