"""Wikibooks Cookbook page → canonical `Recipe` (SKH-41, ADR-058). Pure: no network, no database.

Content licence: CC BY-SA 4.0 (confirmed from the site's own API, Dec 9). Every recipe keeps its
page id, title, exact revision link, "Wikibooks contributors" as creator and a note of what was adapted;
images are never used (they're licensed separately).

Strict rules, the same as for TheMealDB (ADR-041, ADR-055):
- an ingredient links to the catalog only by an exact lookup of the ingredient's own wording (amount, unit,
  preparation words and anything after a comma removed; with "X or Y" only X), or a wiki link whose visible
  text is the ingredient name itself. Wikibooks links name the base ingredient ("ground ginger" links to the
  Ginger page), so a link never stands in for the wording;
- an amount is kept only for a plain leading "number unit", or "number <the ingredient>" ("4 eggs");
  "1 cup plus 1 Tbsp", ranges, "2 sticks", "1 dash", "to taste" and the like keep their text, amount unknown;
- a catalog ingredient listed twice becomes one line with both measures (merge_lines);
- tags come from Wikibooks' own categories (basis "provider") or the reviewed title rules (classify.py).

Quality gate (page_to_recipe raises RecipeRejected with a reason): not a redirect, a Cookbook recipe page,
an Ingredients section (bulleted, or a wikitable) with at least MIN_INGREDIENTS lines, and at least
MIN_STEPS usable numbered steps. A list shorter than SHORT_LIST ("Two-Ingredient Brownies") is accepted only
when it is a plain bulleted list whose every line became an ingredient, so a partly read page never passes.
"""
from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import quote

from ..catalog import clean_text, lookup_id
from ..classify import baking_title_tags, dedupe, main_dish_occasions, title_tags, values
from ..discovery import cuisines_for
from ..models import Quantity, Recipe, RecipeIngredient, RecipeSource, RecipeStep, RecipeTag
from .ingredient_aliases import PROVIDER_NAMES
from .mealdb_parse import merge_lines, parse_measure

PROVIDER_ID = "wikibooks"
PROVIDER_NAME = "Wikibooks Cookbook"
SITE = "https://en.wikibooks.org"
LICENSE = "CC BY-SA 4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
NAMESPACE = "Cookbook:"
MIN_INGREDIENTS = 2          # 3 until Dec 13; a 2-line list must also pass complete_short_list
SHORT_LIST = 3               # lists shorter than this must be complete, plain bulleted lists
MIN_STEPS = 2
MIN_STEP_CHARS = 12


class RecipeRejected(ValueError):
    """The page isn't a usable recipe; `reason` is a short, stable code for the import report."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# Wikibooks' baking categories → our baking dish values (ADR-058). Pages found through a subcategory
# ("Recipes for banana bread") carry the parent's value via `baking_types` in the stored record.
BAKING_CATEGORIES: dict[str, str] = {
    "Recipes for bread": "bread", "Recipes for flatbread": "bread",
    "Recipes for cake": "cake", "Recipes for cupcakes": "cake", "Recipes for cheesecake": "cake",
    "Recipes for cookies": "cookies",
    "Recipes for pastries": "pastry",
    "Recipes for pies and tarts": "pie",
    "Recipes for muffins": "muffins", "Recipes for scones": "muffins",
    "Recipes for brownies": "brownies", "Recipes for bars": "brownies",
}
# Reviewed Dec 13: Wikibooks files pancakes, waffles and crêpes under its flatbread category, and lists fried,
# deep-fried and steamed dishes under its baking categories. Under our "Baking" dish filters these would mislead,
# so, using Wikibooks' own categories (never title guesses), a page in a BATTER category doesn't get "bread"
# unless it is filed directly under bread or flatbread too (dosa, lahoh, lefse), and a page in a NOT_BAKED
# category gets no baking dish at all unless Wikibooks also lists it as baked (börek, pasties). The categories
# themselves stay in the stored record; nothing is added in their place.
BATTER_CATEGORIES = {"Recipes for pancakes", "Recipes for waffles", "Recipes for crêpes"}
NOT_BAKED_CATEGORIES = {"Deep fried recipes", "Fried recipes", "Recipes for fritters", "Steamed recipes"}
DIRECT_BREAD = {"Recipes for bread", "Recipes for flatbread"}
BAKED = "Baked recipes"
# Other Wikibooks categories that are our own vocabulary (checked to exist, Dec 10).
CATEGORY_TAGS: dict[str, list[tuple[str, str]]] = {
    "Breakfast recipes": [("occasion", "breakfast")], "Snack recipes": [("occasion", "snack")],
    "Recipes for dessert": [("dish", "dessert")], "Dessert recipes": [("dish", "dessert")],
    "Vegetarian recipes": [("dish", "vegetarian")], "Vegan recipes": [("dish", "vegan"), ("dish", "vegetarian")],
    "Appetizer recipes": [("dish", "starter")], "Side dish recipes": [("dish", "side")],
    "Caribbean recipes": [("cuisine", "caribbean")], "Middle Eastern recipes": [("cuisine", "middle-eastern")],
    "Mediterranean recipes": [("cuisine", "mediterranean")],
}
# National cuisine categories → the country our cuisine vocabulary uses (groups follow via cuisines_for).
CUISINE_COUNTRY: dict[str, str] = {
    "Italian recipes": "Italy", "Mexican recipes": "Mexico", "Indian recipes": "India", "Chinese recipes": "China",
    "Japanese recipes": "Japan", "Thai recipes": "Thailand", "French recipes": "France", "Greek recipes": "Greece",
    "Spanish recipes": "Spain", "Turkish recipes": "Turkey", "Vietnamese recipes": "Vietnam",
    "English recipes": "United Kingdom", "British recipes": "United Kingdom", "United States recipes": "United States",
    "American recipes": "United States", "Brazilian recipes": "Brazil", "Jamaican recipes": "Jamaica",
}
MAIN_COURSE = "Main course recipes"

# Reviewed Wikibooks phrasings of catalog ingredients (same rule as ingredient_aliases.py: same ingredient only).
WIKIBOOKS_NAMES: dict[str, str] = {
    "white granulated sugar": "sugar", "granulated white sugar": "sugar", "all purpose flour": "flour",
    "plain white flour": "flour", "white flour": "flour", "whole eggs": "egg", "salt to taste": "salt",
    "kosher salt": "salt",
}

_FRAC = "½¼¾⅓⅔⅛"
_NUM = rf"(?:\d+(?:[.,]\d+)?|[{_FRAC}])(?:\s*(?:\d+/\d+|[{_FRAC}]))?(?:\s*/\s*\d+)?"
_PREP = {"chopped", "diced", "minced", "grated", "melted", "softened", "sifted", "beaten", "lightly", "finely", "roughly",
         "fresh", "freshly", "cold", "warm", "tepid", "boiling", "room", "temperature", "packed", "large", "medium", "small",
         "extra-large", "shredded", "sliced", "peeled", "cooked", "frozen", "standard", "ea.", "of", "a", "an",
         "very", "cool", "lukewarm", "unbleached", "bleached", "uncooked", "unsalted", "salted", "finely-chopped",
         "thinly-sliced", "well", "ripe"}
_UNITS = {"cup", "cups", "c.", "tbsp", "tbsps", "tbs", "tablespoon", "tablespoons", "tsp", "tsps", "teaspoon", "teaspoons",
          "g", "gram", "grams", "kg", "ml", "l", "dl", "oz", "ounce", "ounces", "lb", "lbs", "pound", "pounds", "can", "cans",
          "tin", "tins", "stick", "sticks", "pinch", "pinches", "dash", "dashes", "strip", "strips", "package", "packages",
          "packet", "packets", "clove", "cloves", "slice", "slices", "bunch", "handful", "scoop", "scoops", "jar", "jars",
          "drop", "drops", "sprig", "sprigs", "envelope", "envelopes", "qt", "quart", "quarts", "pint", "pints",
          "tbl", "tbls", "fluid", "fl", "gallon", "gallons", "part", "parts"}
_UNIT_SYNONYMS = {"tbl": "tbsp", "tbls": "tbsp"}
_JOINERS = {"plus", "+", "to", "x", "-", "–"}


# ---------------------------------------------------------------- wikitext helpers
def strip_markup(text: str) -> str:
    t = re.sub(r"\[\[(?:File|Image):[^\]]*\]\]", "", text, flags=re.I)
    t = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", t, flags=re.S | re.I)
    t = re.sub(r"\{\{convert\|([\d.]+)\|([^|}]+)[^}]*\}\}", r"\1 \2", t, flags=re.I)
    t = re.sub(r"\{\{frac\|(\d+)\|(\d+)\|(\d+)\}\}", r"\1 \2/\3", t, flags=re.I)
    t = re.sub(r"\{\{frac\|(\d+)\|(\d+)\}\}", r"\1/\2", t, flags=re.I)
    for _ in range(3):
        t = re.sub(r"\{\{[^{}]*\}\}", "", t)
    t = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", t)
    t = re.sub(r"\[https?://\S+\s+([^\]]+)\]", r"\1", t)
    t = re.sub(r"\[https?://\S+\]", "", t)
    t = re.sub(r"'{2,}", "", t)
    t = re.sub(r"<[^>]+>", "", t)
    return " ".join(html.unescape(t).split())


def _section(text: str, names: str) -> list[str]:
    m = re.search(rf"^==\s*(?:{names})[^=\n]*==\s*$(.*?)(?=^==[^=]|\Z)", text, re.M | re.S | re.I)
    return m.group(1).splitlines() if m else []


def summary(text: str) -> dict[str, str]:
    m = re.search(r"\{\{\s*recipe ?summary(.*?)\}\}", text, re.S | re.I)
    if not m:
        return {}
    return {k.strip().lower(): strip_markup(v) for k, v in re.findall(r"\|\s*([^=|]+?)\s*=\s*([^|]*)", m.group(1))}


def minutes(value: str) -> Optional[int]:
    """"30 minutes", "1 hour", "1 hour 15 minutes"; anything else (ranges, "overnight") stays unknown."""
    m = re.fullmatch(r"\s*(?:(\d+)\s*(?:hours?|hrs?|h))?\s*(?:(\d+)\s*(?:minutes?|mins?|m))?\s*", (value or "").lower())
    if not m or not (m.group(1) or m.group(2)):
        return None
    total = int(m.group(1) or 0) * 60 + int(m.group(2) or 0)
    return total if 0 < total <= 2880 else None


# ---------------------------------------------------------------- ingredients
def name_of(plain: str) -> str:
    """The ingredient's own words: no amount, unit, parentheses, preparation words, or text after a comma;
    with "X or Y" only X (the first option)."""
    t = _no_parens(plain).split(",")[0]
    t = re.sub(r"\d+\s*°\s*[CF]\b|\d+\s*degrees\s*[CF]?\b", " ", t, flags=re.I)        # "warm water 45 °C"
    t = re.split(r"\s+(?:or|and/or)\s+", t)[0]
    t = re.split(r"\s+for\s+", t)[0]                                   # "vegetable oil for brushing the grill"
    words = clean_text(t).split()
    while words and (re.fullmatch(rf"[\d/.\-–{_FRAC}]+", words[0]) or words[0] in _UNITS or words[0] in _PREP
                     or words[0] in _JOINERS):
        words.pop(0)
    return " ".join(words)


def _no_parens(text: str) -> str:
    """Remove parenthesised parts, innermost first ("sugar (3 oz (85 g))" → "sugar")."""
    prev = None
    while prev != text:
        prev, text = text, re.sub(r"\([^()]*\)", " ", text)
    return text.replace("(", " ").replace(")", " ")


def split_measure(plain: str) -> tuple[Optional[str], str]:
    """("1 cup plus 2 tbsp", "flour, sifted") from "1 cup plus 2 tbsp flour, sifted": the leading amount words
    (numbers, ranges, units, "plus", and a parenthesis right after them) and the rest. (None, line) when the
    line doesn't start with an amount."""
    rest = plain.strip()
    taken: list[str] = []
    while rest:
        m = (re.match(rf"^({_NUM}(?:\s*[-–]\s*{_NUM})?)(?=\s|$|[a-zA-Z(])\s*", rest)
             or (re.match(r"^(\([^()]*(?:\([^()]*\)[^()]*)*\))\s*", rest) if taken else None)
             or (re.match(r"^([A-Za-z.+–-]+)\s*", rest) if taken else None))
        if not m:
            break
        tok = m.group(1)
        if taken and not tok.startswith("(") and not re.match(rf"^{_NUM}", tok) \
                and tok.lower().rstrip(".") not in _UNITS | _JOINERS | {"ea", "fl. oz"} and tok.lower() != "ea.":
            break
        taken.append(tok)
        rest = rest[m.end():]
    if not taken:
        return None, plain
    rest = re.sub(r"^of\s+", "", rest.strip())
    return " ".join(taken)[:80], (rest or plain)[:80]


def ingredient_id(raw: str, plain: str) -> Optional[str]:
    name = name_of(plain)
    hit = lookup_id(name) or PROVIDER_NAMES.get(name) or WIKIBOOKS_NAMES.get(name)
    if hit:
        return hit
    for m in re.findall(r"\[\[([^\]]+)\]\]", re.split(r"\s+or\s+", raw)[0]):
        target, _, shown = m.partition("|")
        target = target.removeprefix(NAMESPACE).strip()
        if name and clean_text(shown or target) == clean_text(target) == name:
            return lookup_id(name)
    return None


def quantity(plain: str, iid: Optional[str]) -> Quantity:
    m = re.match(rf"^\s*({_NUM})\s+(.*)$", plain)
    if not m or re.match(r"\s*[-–]", plain[m.end(1):]):
        return Quantity.unknown(split_measure(plain)[0])
    number, rest = m.group(1), re.sub(r"\(.*?\)", " ", m.group(2)).strip()
    words = rest.split()
    word = (words[0] if words else "").lower().rstrip(".")
    after = (words[1] if len(words) > 1 else "").lower()
    if re.match(r"(plus|\+|to|or)$", after) or after in _UNITS:
        return Quantity.unknown(split_measure(plain)[0])          # "1 cup plus 1 Tbsp", "1 large cup"
    measure = split_measure(plain)[0] or plain[:80]
    q, _ = parse_measure(f"{number} {_UNIT_SYNONYMS.get(word, word)}")
    if q.amount is not None and q.unit != "each":
        return q.model_copy(update={"display_text": measure})
    if iid and word not in _UNITS and (lookup_id(name_of(rest)) == iid or word in ("large", "medium", "small")):
        q, _ = parse_measure(number)
        if q.amount is not None:
            return q.model_copy(update={"display_text": measure})
    return Quantity.unknown(measure if split_measure(plain)[0] else None)


def _cells(line: str) -> list[str]:
    """Cells of one wikitable row line ("| a || b"), links flattened first so their "|" can't split a cell;
    a cell's leading attributes ("style=... |") are dropped."""
    flat = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", line.strip()[1:])
    out = []
    for cell in flat.split("||"):
        cell = re.sub(r'^\s*[a-z-]+\s*=\s*(?:"[^"]*"|[^\s|"]+)(?:\s+[a-z-]+\s*=\s*(?:"[^"]*"|[^\s|"]+))*\s*\|', "", cell)
        out.append(strip_markup(cell))
    return out


def table_lines(lines: list[str]) -> list[str]:
    """Ingredient lines from a wikitable (Ingredient / Count / Volume / Weight / Baker's % columns, as many
    Wikibooks bread pages use). The amount is the page's own Count or Volume (the original recipe text); the
    Weight column, which these pages say they converted, is kept in the text and used as the amount only when
    the row states no count or volume (then it is the page's only amount, not a conversion)."""
    out: list[str] = []
    header: list[str] = []
    rows: list[list[str]] = []
    row: Optional[list[str]] = None
    for ln in lines:
        t = ln.strip()
        heading = re.match(r"^(={3,})(.*?)\1$", t)
        if t.startswith("{|"):                     # each table has its own header (a page may have several)
            header, rows, row = [], [], None
        elif heading and row is None:              # a sub-heading between tables names the next group
            out.append(f"=== {strip_markup(heading.group(2))} ===")
        elif t.startswith("!") and not row:       # header cells, also when written after a "|-" line
            header += [strip_markup(re.sub(r"<ref.*?(</ref>|/>)", "", c)).lower() for c in t[1:].split("!!")]
        elif t.startswith("|-") or t.startswith("|}"):
            if row:
                rows.append(row)
            row = [] if t.startswith("|-") else None
            if t.startswith("|}"):
                out += _table_rows(header, rows)
        elif t.startswith("|") and row is not None:
            row += _cells(t)
    return out


def _table_rows(header: list[str], rows: list[list[str]]) -> list[str]:
    col = {name: i for i, name in enumerate(header)}
    ing = next((i for n, i in col.items() if n.startswith("ingredient")), None)
    if ing is None:
        return []
    def cell(r: list[str], name: str) -> str:
        i = next((j for n, j in col.items() if n.startswith(name)), None)
        return r[i].strip() if i is not None and i < len(r) else ""
    out = []
    for r in rows:
        if len([c for c in r if c.strip()]) == 1 and r[0].strip():     # a "Dough" / "Boiling" row spanning the table
            out.append(f"=== {r[0].strip()} ===")
            continue
        name = r[ing].strip() if ing < len(r) else ""
        if not name or name.lower().startswith("total"):
            continue
        amount = cell(r, "count") or cell(r, "volume")
        weight = cell(r, "weight")
        if not amount and weight:      # the page's only stated amount for this row (not a conversion of ours)
            amount, weight = weight, ""
        out.append(" ".join(x for x in (amount, name) if x) + (f" ({weight})" if weight else ""))
    return out


def parse_ingredients(text: str) -> list[RecipeIngredient]:
    out: list[RecipeIngredient] = []
    by_id: dict[str, int] = {}
    group: Optional[str] = None
    section = _section(text, "Ingredients")
    if not any(re.match(r"^\s*\*", ln) for ln in section) and any(ln.strip().startswith("{|") for ln in section):
        section = [ln if ln.startswith("===") else "* " + ln for ln in table_lines(section)]
    for line in section:
        heading = re.match(r"^\s*(={3,})(.*?)\1\s*$", line) or re.match(r"^\s*;\s*(.+)$", line)
        if heading:
            group = strip_markup(heading.groups()[-1])[:60] or None
            continue
        if not re.match(r"^\s*\*", line):
            continue
        raw = line.lstrip("*: ").strip()
        plain = strip_markup(raw)
        if not plain or len(plain) < 2:
            continue
        optional = bool(re.search(r"\(\s*optional\s*\)|,\s*optional\b|\boptional\)", plain, re.I))
        iid = ingredient_id(raw, plain)
        q = quantity(plain, iid)
        name = split_measure(plain)[1].lstrip("–-— ").strip() or plain[:80]
        name = name[:1].upper() + name[1:]
        if iid in by_id:
            out[by_id[iid]] = merge_lines(out[by_id[iid]], name, q)
            continue
        if iid:
            by_id[iid] = len(out)
        out.append(RecipeIngredient(ingredient_id=iid, display_name=name, quantity=q, optional=optional, group=group))
    return out


def complete_short_list(text: str, parsed: int) -> bool:
    """True when the Ingredients section is only bullet lines (blank lines, sub-headings and images aside) and
    each became one ingredient: nothing in a table, prose or an unread line was left out."""
    content = [ln.strip() for ln in _section(text, "Ingredients")
               if ln.strip() and not re.match(r"^\s*(={3,}.*={3,}|;.*|\[\[(?:File|Image):.*\]\])\s*$", ln, re.I)]
    return bool(content) and all(ln.startswith("*") for ln in content) and len(content) == parsed


def parse_steps(text: str) -> list[str]:
    """Numbered steps from the method section; a sub-step ("##") stays with its step; a sub-heading prefixes
    the next step. Bulleted steps are used only when a page has no numbered ones."""
    lines = _section(text, "Procedure|Directions|Method|Instructions|Preparation")
    steps: list[str] = []
    prefix = ""
    numbered = any(re.match(r"^\s*#(?![#:*])", ln) for ln in lines)
    marker = r"^\s*#(?![#:*])" if numbered else r"^\s*\*(?![*:])"
    for ln in lines:
        heading = re.match(r"^\s*(={3,})(.*?)\1\s*$", ln)
        if heading:
            prefix = strip_markup(heading.group(2))
            continue
        if re.match(marker, ln):
            t = strip_markup(ln.lstrip("#* "))
            if t:
                steps.append(f"{prefix}: {t}" if prefix else t)
                prefix = ""
        elif re.match(r"^\s*(##|\*\*|#\*|#:)", ln) and steps:
            t = strip_markup(ln.lstrip("#*: "))
            if t:
                steps[-1] = f"{steps[-1]} {t}"
    return [s for s in steps if len(s) >= MIN_STEP_CHARS]


# ---------------------------------------------------------------- classification
def classify_wikibooks(title: str, categories: list[str], baking_types: list[str]) -> list[RecipeTag]:
    tags: list[RecipeTag] = []
    cats = set(categories)
    for cat in categories:
        if cat in BAKING_CATEGORIES:
            tags.append(RecipeTag(facet="dish", value=BAKING_CATEGORIES[cat], basis="provider", detail=f'Wikibooks category "{cat}"'))
    for value, cat in baking_types:       # found through a subcategory of a baking category
        tags.append(RecipeTag(facet="dish", value=value, basis="provider", detail=f'Wikibooks category "{cat}"'[:80]))
    for cat in categories:
        for facet, value in CATEGORY_TAGS.get(cat, []):
            tags.append(RecipeTag(facet=facet, value=value, basis="provider", detail=f'Wikibooks category "{cat}"'))
        if cat in CUISINE_COUNTRY:
            for c in cuisines_for(None, CUISINE_COUNTRY[cat]):
                tags.append(RecipeTag(facet="cuisine", value=c, basis="provider", detail=f'Wikibooks category "{cat}"'))
    tags += title_tags(title)
    tags += baking_title_tags(title, dessert=any(t.facet == "dish" and t.value == "dessert" for t in tags))
    baking = set(BAKING_CATEGORIES.values())
    if cats & NOT_BAKED_CATEGORIES and BAKED not in cats:
        tags = [t for t in tags if not (t.facet == "dish" and t.value in baking)]
    elif cats & BATTER_CATEGORIES and not cats & DIRECT_BREAD:
        tags = [t for t in tags if not (t.facet == "dish" and t.value == "bread")]
    if MAIN_COURSE in cats:
        tags += main_dish_occasions(tags, f'Wikibooks category "{MAIN_COURSE}"')
    return dedupe(tags)


# ---------------------------------------------------------------- page → recipe
def page_url(title: str) -> str:
    return f"{SITE}/wiki/{quote(title.replace(' ', '_'), safe=':/()_,')}"


def revision_url(title: str, revid: int) -> str:
    return f"{SITE}/w/index.php?title={quote(title.replace(' ', '_'), safe=':/()_,')}&oldid={revid}"


def page_to_recipe(page: dict[str, Any], retrieved_at: Optional[datetime] = None) -> Recipe:
    """`page` is the stored record: pageid, title, revid, categories, baking_types, wikitext."""
    pageid, revid = page.get("pageid"), page.get("revid")
    title = str(page.get("title") or "")
    text = str(page.get("wikitext") or "")
    if not isinstance(pageid, int) or not isinstance(revid, int) or pageid <= 0 or revid <= 0:
        raise RecipeRejected("bad-ids")
    if not title.startswith(NAMESPACE) or "/" in re.sub(r"\(.*?\)", "", title):     # subpages, not "(Czech/Austrian)"
        raise RecipeRejected("not-a-recipe-page")
    if re.match(r"\s*#redirect", text, re.I):
        raise RecipeRejected("redirect")
    ingredients = parse_ingredients(text)
    if len(ingredients) < MIN_INGREDIENTS or (len(ingredients) < SHORT_LIST and not complete_short_list(text, len(ingredients))):
        raise RecipeRejected("too-few-ingredients")
    steps = parse_steps(text)
    if len(steps) < MIN_STEPS:
        raise RecipeRejected("too-few-steps")
    name = title.removeprefix(NAMESPACE)
    s = summary(text)
    categories = [str(c) for c in page.get("categories") or []]
    baking = [(v, c) for v, c in (page.get("baking_types") or []) if v in set(BAKING_CATEGORIES.values())]
    tags = classify_wikibooks(name, categories, baking)
    servings = int(s["servings"]) if re.fullmatch(r"\d{1,2}", s.get("servings", "")) and int(s["servings"]) > 0 else None
    source = RecipeSource(
        provider=PROVIDER_ID, provider_recipe_id=str(pageid), name=PROVIDER_NAME,
        url=revision_url(title, revid), original_url=None,
        creator="Wikibooks contributors", publisher="Wikibooks", license=LICENSE, license_url=LICENSE_URL,
        license_note=(f'"{name}" from the Wikibooks Cookbook by Wikibooks contributors (authors: '
                      f'{page_url(title)}?action=history), revision {revid}, licensed {LICENSE}. Adapted by Smart '
                      "Kitchen Hub: wiki formatting removed, amounts read where certain, repeated ingredients combined; "
                      f"images not used. This adapted version is shared under {LICENSE}."),
        instruction_display_allowed=True, retrieved_at=retrieved_at or datetime.now(timezone.utc), is_sample_data=False)
    return Recipe(
        id=f"{PROVIDER_ID}:{pageid}", title=name[:120], source=source, servings=servings,
        total_minutes=minutes(s.get("time", "")), ingredients=ingredients,
        steps=[RecipeStep(number=i, text=t) for i, t in enumerate(steps, 1)], language="en",
        tags=[c.removesuffix(" recipes") for c in categories if c in BAKING_CATEGORIES or c in CUISINE_COUNTRY][:8],
        occasions=values(tags, "occasion"), dishes=values(tags, "dish"), cuisines=values(tags, "cuisine"),
        classifications=tags)
