"""Wikibooks Cookbook baking provider (SKH-41, ADR-058). No network: importer tests use httpx.MockTransport.

All page text here is synthetic, written in Wikibooks' format for these tests (no CC BY-SA content is
copied into the repository).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from app.classify import baking_title_tags
from app.config import parse_recipe_sources
from app.discovery import BAKING_DISHES, DISHES, DiscoveryFilters
from app.library import RecipeLibrary, SQLiteRecipeRepository, StoredOnlyProvider, derive
from app.library.import_wikibooks import USER_AGENT, fetch_baking
from app.main import app, get_registry
from app.providers import RecipeRegistry, SeedProvider
from app.providers.wikibooks_parse import (RecipeRejected, ingredient_id, minutes, page_to_recipe, quantity,
                                           split_measure)
from app.sidewindow import side_window_page

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)

MUFFINS = """{{recipesummary|category=Muffin recipes|servings=12|time=35 minutes|difficulty=2}}
{{recipe}}
Simple test muffins.

== Ingredients ==
* 2 cups (250 g) [[Cookbook:All-purpose Flour|all-purpose flour]]
* ½ cup [[Cookbook:Sugar|white granulated sugar]]
* 2 tsp [[Cookbook:Baking Powder|baking powder]]
* ½ tsp [[Cookbook:Ginger|ground ginger]]
* 1 cup plus 2 tbsp [[Cookbook:Milk|milk]]
* 2 large [[Cookbook:Egg|eggs]]
* 1 stick [[Cookbook:Butter|butter]], melted
* ½ cup chocolate chips (optional)
* Zest of 1 [[Cookbook:Lemon|lemon]]
* 1 tbsp butter, for greasing

== Procedure ==
# [[Cookbook:Oven|Preheat]] the oven to 200°C.
# Mix the dry ingredients in a large bowl.
## Make a well in the centre.
# Stir in the wet ingredients and fill the muffin tins.
# [[Cookbook:Baking|Bake]] for 20 minutes, until golden.

[[Category:Recipes for muffins]]
"""

TABLE_BREAD = """{{recipesummary|category=Bread recipes|time=2 hours}}
== Ingredients ==
{| class="wikitable"
!Ingredient
!Count
!Volume
!Weight
|-
|colspan=4|Dough
|-
|[[Cookbook:Yeast|Active dry yeast]]
|
|1 tsp
|3 g
|-
|Bread flour
|
|4 cups
|500 g
|-
|Seedless raisins
|
|
|2 oz (57 g)
|-
|Salt
|
|1 tsp
|6 g
|}

== Procedure ==
# Dissolve the yeast in warm water and wait ten minutes.
# Knead the dough until smooth, then let it rise for an hour.
# Bake at 220°C for 30 minutes.
"""


def page(wikitext=MUFFINS, title="Cookbook:Test Muffins", pageid=9001, revid=123456, categories=None, baking=None):
    return {"pageid": pageid, "title": title, "revid": revid, "rev_timestamp": "2026-12-01T00:00:00Z",
            "fullurl": f"https://en.wikibooks.org/wiki/{title.replace(' ', '_')}",
            "categories": ["Recipes for muffins", "Breakfast recipes"] if categories is None else categories,
            "baking_types": baking or [], "wikitext": wikitext}


def ing(recipe, startswith):
    return next(i for i in recipe.ingredients if i.display_name.lower().startswith(startswith.lower()))


# ---------------------------------------------------------------- parser: attribution and identity
def test_recipe_identity_attribution_and_licence():
    r = page_to_recipe(page(), T0)
    s = r.source
    assert r.id == "wikibooks:9001" and r.title == "Test Muffins" and r.language == "en"
    assert (s.provider, s.provider_recipe_id, s.name) == ("wikibooks", "9001", "Wikibooks Cookbook")
    assert str(s.url) == "https://en.wikibooks.org/w/index.php?title=Cookbook:Test_Muffins&oldid=123456"
    assert (s.creator, s.publisher, s.license) == ("Wikibooks contributors", "Wikibooks", "CC BY-SA 4.0")
    assert str(s.license_url) == "https://creativecommons.org/licenses/by-sa/4.0/"
    assert "action=history" in s.license_note and "revision 123456" in s.license_note
    assert "Adapted" in s.license_note and "images not used" in s.license_note and "shared under CC BY-SA 4.0" in s.license_note
    assert s.instruction_display_allowed is True and s.original_url is None
    assert (r.servings, r.total_minutes, r.rating) == (12, 35, None)


def test_no_images_are_kept():
    r = page_to_recipe(page(MUFFINS.replace("Simple", "[[File:Muffins.jpg|thumb|Muffins]] Simple")), T0)
    assert "jpg" not in r.model_dump_json().lower()


# ---------------------------------------------------------------- parser: strict ingredient rules
def test_strict_ingredient_lines():
    r = page_to_recipe(page(), T0)
    flour = ing(r, "all-purpose flour")
    assert (flour.ingredient_id, flour.quantity.amount, flour.quantity.unit, flour.quantity.display_text) == \
        ("flour", Decimal("2"), "cup", "2 cups (250 g)")
    assert ing(r, "white granulated sugar").ingredient_id == "sugar"
    assert ing(r, "ground ginger").ingredient_id == "ground-ginger"            # never the Ginger link target
    milk = ing(r, "milk")
    assert milk.ingredient_id == "milk" and milk.quantity.amount is None and milk.quantity.display_text == "1 cup plus 2 tbsp"
    eggs = ing(r, "large eggs")
    assert (eggs.ingredient_id, eggs.quantity.amount, eggs.quantity.unit) == ("egg", Decimal("2"), "each")
    assert ing(r, "zest of 1 lemon").ingredient_id is None                     # zest is not the lemon
    chips = ing(r, "chocolate chips")
    assert chips.optional and chips.ingredient_id == "chocolate-chips"        # a catalog ingredient since Dec 13


def test_repeated_ingredient_merges_without_inventing_a_total():
    butter = ing(page_to_recipe(page(), T0), "butter")
    assert butter.ingredient_id == "butter" and butter.quantity.amount is None      # "1 stick" is never "1 each"
    assert butter.quantity.display_text == "1 stick + 1 tbsp" and butter.display_name.startswith("Butter, melted and")


@pytest.mark.parametrize("line,iid,amount,unit,measure", [
    ("2 sticks (1 cup) butter, softened", "butter", None, None, "2 sticks (1 cup)"),
    ("1 dash of pepper", "black-pepper", None, None, "1 dash"),
    ("2 strips bacon", "bacon", None, None, "2 strips"),
    ("1 large cup self-raising flour", "self-raising-flour", None, None, "1"),
    ("3 tbl Cocoa Powder", "cocoa-powder", Decimal("3"), "tbsp", "3 tbl"),
    ("1 Tbsp + ½ tsp Active dry yeast (14 g)", "yeast", None, None, "1 Tbsp + ½ tsp"),
    ("2–3 cups (250–375 g) flour", "flour", None, None, "2–3 cups (250–375 g)"),
    ("White granulated sugar (3 oz (85 g))", "sugar", None, None, None),
    ("1 ½ cups Warm water 45 °C", "water", Decimal("1.5"), "cup", "1 ½ cups"),
    ("½ tsp almond extract or ½ cup chopped almonds", None, Decimal("0.5"), "tsp", "½ tsp"),
    ("2 cups fine cassava flour or tapioca flour", None, Decimal("2"), "cup", "2 cups"),
    ("1 can (12 fl oz) evaporated milk", None, Decimal("1"), "can", "1 can (12 fl oz)"),
    ("½ cup milk chocolate chips", None, Decimal("0.5"), "cup", "½ cup"),
    ("½ cup vanilla soy yogurt", None, Decimal("0.5"), "cup", "½ cup"),
    ("Chopped nuts (e.g. almonds, walnuts)", None, None, None, None),
    ("Salt to taste", "salt", None, None, None),
    ("Vegetable oil for brushing the grill", "oil", None, None, None),
    ("3 ripe bananas, mashed", "banana", Decimal("3"), "each", "3"),
    ("2 cups white flour", "flour", Decimal("2"), "cup", "2 cups"),
    ("1 cup hot sauce", "hot-sauce", Decimal("1"), "cup", "1 cup"),
])
def test_line_rules(line, iid, amount, unit, measure):
    got_id = ingredient_id(line, line)
    q = quantity(line, got_id)
    assert got_id == iid and q.amount == amount and q.unit == unit
    assert split_measure(line)[0] == measure or (measure is None and q.display_text is None)


def test_merged_lines_never_add_mass_to_volume():
    text = MUFFINS.replace("* 1 tbsp butter, for greasing", "* 8 oz [[Cookbook:Flour|flour]]")
    flour = ing(page_to_recipe(page(text), T0), "all-purpose flour")
    assert flour.quantity.amount is None and flour.quantity.display_text == "2 cups (250 g) + 8 oz"


# ---------------------------------------------------------------- parser: tables, groups, steps
def test_table_ingredients_with_groups_and_weight_only_when_it_is_the_only_amount():
    r = page_to_recipe(page(TABLE_BREAD, title="Cookbook:Test Loaf", categories=["Recipes for bread"]), T0)
    yeast = ing(r, "active dry yeast")
    assert yeast.group == "Dough" and yeast.ingredient_id == "yeast" and (yeast.quantity.amount, yeast.quantity.unit) == (Decimal("1"), "tsp")
    flour = ing(r, "bread flour")
    assert flour.ingredient_id == "bread-flour" and flour.quantity.unit == "cup"          # volume, not the weight column
    raisins = ing(r, "seedless raisins")
    assert (raisins.quantity.amount, raisins.quantity.unit) == (Decimal("2"), "oz")        # the row's only amount
    assert not any(i.display_name == "Dough" for i in r.ingredients) and r.total_minutes == 120


def test_steps_keep_substeps_and_drop_markup():
    r = page_to_recipe(page(), T0)
    assert [s.number for s in r.steps] == [1, 2, 3, 4]
    assert r.steps[0].text == "Preheat the oven to 200°C."
    assert r.steps[1].text == "Mix the dry ingredients in a large bowl. Make a well in the centre."


def test_bulleted_steps_used_only_when_there_are_no_numbered_ones():
    text = MUFFINS.replace("# [[", "* [[").replace("# Mix", "* Mix").replace("## Make", "** Make").replace(
        "# Stir", "* Stir").replace("# [[Cookbook:Baking", "* [[Cookbook:Baking")
    assert len(page_to_recipe(page(text), T0).steps) == 4


# ---------------------------------------------------------------- quality gate
@pytest.mark.parametrize("change,reason", [
    (lambda p: {**p, "wikitext": "#REDIRECT [[Cookbook:Other]]"}, "redirect"),
    (lambda p: {**p, "title": "Cookbook:Muffins/Variations"}, "not-a-recipe-page"),
    (lambda p: {**p, "title": "Muffins"}, "not-a-recipe-page"),
    (lambda p: {**p, "pageid": "x"}, "bad-ids"),
    (lambda p: {**p, "wikitext": MUFFINS.split("== Ingredients ==")[0] + "== Ingredients ==\n* flour\n== Procedure ==\n# Mix it all together.\n# Bake until done please."}, "too-few-ingredients"),
    (lambda p: {**p, "wikitext": MUFFINS.split("== Procedure ==")[0] + "== Procedure ==\n# Bake everything well."}, "too-few-steps"),
])
def test_unusable_pages_are_rejected_with_a_reason(change, reason):
    with pytest.raises(RecipeRejected) as e:
        page_to_recipe(change(page()), T0)
    assert e.value.reason == reason


SHORT = MUFFINS.split("== Ingredients ==")[0] + """== Ingredients ==
* 4 [[Cookbook:Egg|eggs]]
* 1 cup chocolate hazelnut spread
%s
== Procedure ==
# Beat the eggs for five minutes.
# Beat in the spread and bake for 25 minutes.
"""


def test_a_complete_two_ingredient_list_is_a_recipe():
    r = page_to_recipe(page(SHORT % ""), T0)
    assert [i.display_name for i in r.ingredients] == ["Eggs", "Chocolate hazelnut spread"] and len(r.steps) == 2


@pytest.mark.parametrize("extra", [
    "Use any amount of flour and water.",                                  # prose: the list isn't the whole section
    '{| class="wikitable"\n! Ingredient !! Volume\n|-\n| Flour || 2 cups\n|}',  # a table alongside the bullets
    "* ",                                                                   # a bullet that didn't become a line
])
def test_a_two_line_list_with_anything_left_unread_is_rejected(extra):
    with pytest.raises(RecipeRejected) as e:
        page_to_recipe(page(SHORT % extra), T0)
    assert e.value.reason == "too-few-ingredients"


def test_a_table_whose_header_follows_a_row_marker_and_several_tables_are_read():
    text = MUFFINS.split("== Ingredients ==")[0] + """== Ingredients ==
=== Dough ===
{| class="wikitable" | style="background: none;"
|-
! Ingredient !! Volume !! Weight
|-
| [[Cookbook:Flour|Flour]]|| 2 cups|| 250 g
|-
|[[Cookbook:Butter|Butter]]
|½ cup
|115 g
|}
=== Filling ===
{| class="wikitable"
!Ingredient
!Weight
|-
|[[Cookbook:Sugar|Sugar]]
|200 g
|}
== Procedure ==
# Rub the butter into the flour.
# Fill with the sugar and bake for 30 minutes.
"""
    r = page_to_recipe(page(text), T0)
    got = [(i.ingredient_id, i.group, i.quantity.amount, i.quantity.unit) for i in r.ingredients]
    assert got == [("flour", "Dough", Decimal("2"), "cup"), ("butter", "Dough", Decimal("0.5"), "cup"),
                   ("sugar", "Filling", Decimal("200"), "g")]


def test_a_slash_inside_parentheses_is_a_recipe_not_a_subpage():
    assert page_to_recipe(page(title="Cookbook:Palatschinken (Czech/Austrian Crepes)"), T0).title.startswith("Palatschinken")


# ---------------------------------------------------------------- classification
def test_tags_come_from_wikibooks_categories_and_parent_categories():
    r = page_to_recipe(page(categories=["Recipes for banana bread", "Italian recipes", "Vegan recipes", "Main course recipes"],
                            baking=[["bread", "Recipes for bread"]]), T0)
    by = {(t.facet, t.value): (t.basis, t.detail) for t in r.classifications}
    assert by[("dish", "bread")] == ("provider", 'Wikibooks category "Recipes for bread"')
    assert {"italian", "mediterranean"} <= set(r.cuisines) and {"vegan", "vegetarian"} <= set(r.dishes)
    assert {"lunch", "dinner"} <= set(r.occasions) and by[("occasion", "lunch")][0] == "rule"


BAKING = {"bread", "cake", "cookies", "pastry", "pie", "muffins", "brownies"}


@pytest.mark.parametrize("categories,baking,expected", [
    # Pancakes reach "bread" only through Wikibooks' flatbread parent: not shown under Bread
    (["Recipes for pancakes", "Breakfast recipes"], [["bread", "Recipes for flatbread"]], set()),
    (["Recipes for waffles"], [["bread", "Recipes for flatbread"]], set()),
    # ...unless the page is filed directly under flatbread as well (dosa, lahoh)
    (["Recipes for pancakes", "Recipes for flatbread"], [["bread", "Recipes for flatbread"]], {"bread"}),
    # Fried and steamed dishes leave every baking filter...
    (["Recipes for pastries", "Deep fried recipes"], [], set()),
    (["Recipes for bread", "Steamed recipes"], [], set()),
    (["Recipes for pastries", "Recipes for pies and tarts", "Fried recipes"], [], set()),
    # ...unless Wikibooks lists them as baked too (either method)
    (["Recipes for pastries", "Deep fried recipes", "Baked recipes"], [], {"pastry"}),
    # Ordinary baked pages are unchanged
    (["Recipes for cake", "Recipes for pancakes"], [], {"cake"}),
])
def test_misleading_wikibooks_baking_categories_are_withheld_not_replaced(categories, baking, expected):
    r = page_to_recipe(page(title="Cookbook:Test Dish", categories=categories, baking=baking), T0)
    assert set(r.dishes) & BAKING == expected
    assert "breakfast" not in r.dishes and all(t.value not in {"fried", "pancake"} for t in r.classifications)


def test_baking_values_are_grouped_in_the_dish_vocabulary():
    assert BAKING_DISHES == ["bread", "cake", "cookies", "pastry", "pie", "muffins", "brownies"]
    assert [DISHES[d] for d in BAKING_DISHES] == ["Bread", "Cake", "Cookies", "Pastries", "Pies & Tarts",
                                                  "Muffins & Scones", "Brownies & Bars"]


@pytest.mark.parametrize("title,dessert,expected", [
    ("Bakewell tart", True, {"pie"}), ("Carrot Cake", True, {"cake"}), ("Chelsea Buns", True, {"bread"}),
    ("Rye bread", False, {"bread"}), ("Beef Empanadas", False, {"pastry"}), ("Nanaimo Bars", True, {"brownies"}),
    # Reviewed exclusions (Dec 10, all 793 TheMealDB titles)
    ("Fish cakes", False, set()), ("Fish pie", False, set()), ("Barbecue pork buns", False, set()),
    ("Roast aubergine with goat's cheese & toasted flatbread", False, set()),
    ("Pa Amb Tomaquet (Bread with Tomato)", False, set()), ("Bread and Butter Pudding", True, set()),
    ("Dulce de Leche Cheesecake with a Maria Cookie Crust", True, {"cake"}),
    ("Vietnamese Grilled Pork (bun-thit-nuong)", False, set()),
])
def test_baking_title_rules(title, dessert, expected):
    assert {t.value for t in baking_title_tags(title, dessert)} == expected


@pytest.mark.parametrize("text,expected", [("35 minutes", 35), ("1 hour", 60), ("1 hour 15 minutes", 75), ("2 hours", 120),
                                           ("overnight", None), ("30-40 minutes", None), ("", None)])
def test_minutes(text, expected):
    assert minutes(text) == expected


# ---------------------------------------------------------------- importer (no network)
def api(pages: dict[str, dict], cats: dict[str, dict], calls: list, fail_after: int | None = None):
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        assert req.url.host == "en.wikibooks.org" and req.url.path == "/w/api.php"
        q = req.url.params
        assert q["maxlag"] == "5" and q["format"] == "json"
        if fail_after is not None and len(calls) > fail_after:
            return httpx.Response(429, headers={"retry-after": "5"})
        if q.get("list") == "categorymembers":
            entry = cats.get(q["cmtitle"].removeprefix("Category:"), {})
            members = entry.get(int(q["cmnamespace"]), [])
            if "cmcontinue" not in q and len(members) > 1 and q["cmnamespace"] == "102":   # first page of two
                return httpx.Response(200, json={"continue": {"cmcontinue": "next", "continue": "-||"},
                                                 "query": {"categorymembers": members[:1]}})
            rest = members[1:] if "cmcontinue" in q else members
            return httpx.Response(200, json={"query": {"categorymembers": rest}})
        titles = q["titles"].split("|")
        assert len(titles) <= 50
        out = [{**pages[t], "revisions": [{"revid": pages[t]["revid"], "timestamp": "2026-12-01T00:00:00Z",
                                           "slots": {"main": {"content": pages[t]["wikitext"]}}}],
                "categories": [{"title": f"Category:{c}"} for c in pages[t]["categories"]]} for t in titles if t in pages]
        return httpx.Response(200, json={"query": {"pages": out}})
    return httpx.Client(transport=httpx.MockTransport(handler))


PAGES = {
    "Cookbook:Test Muffins": page(),
    "Cookbook:Banana Loaf": page(TABLE_BREAD, title="Cookbook:Banana Loaf", pageid=9002, categories=["Recipes for banana bread"]),
    "Cookbook:Muffin Index": page("No recipe here.", title="Cookbook:Muffin Index", pageid=9003, categories=["Recipes for muffins"]),
}
CATS = {
    "Recipes for muffins": {102: [{"title": "Cookbook:Test Muffins"}, {"title": "Cookbook:Muffin Index"}], 14: []},
    "Recipes for bread": {102: [], 14: [{"title": "Category:Recipes for banana bread"}]},
    "Recipes for banana bread": {102: [{"title": "Cookbook:Banana Loaf"}]},
}


def test_importer_is_polite_and_follows_continuation_and_subcategories():
    calls, pauses = [], []
    r = fetch_baking(api(PAGES, CATS, calls), categories=["Recipes for muffins", "Recipes for bread"],
                     sleep=pauses.append, now=T0)
    assert r.complete and r.listed == 3 and len(r.records) == 3
    assert all(c.headers["user-agent"] == USER_AGENT for c in calls)
    assert "https://github.com/hsheik20/smart-kitchen-hub" in USER_AGENT
    assert len(pauses) == len(calls) - 1 and all(p >= 1.5 for p in pauses)
    loaf = json.loads(next(x for x in r.records if x.provider_recipe_id == "9002").payload)
    assert loaf["baking_types"] == [["bread", "Recipes for bread"]] and loaf["revid"] == 123456


def test_a_busy_server_stops_the_run_without_retrying():
    calls = []
    r = fetch_baking(api(PAGES, CATS, calls, fail_after=2), categories=["Recipes for muffins"], sleep=lambda s: None, now=T0)
    assert not r.complete and "busy" in r.problems[0] and len(calls) == 3


def test_limit_marks_the_download_incomplete():
    r = fetch_baking(api(PAGES, CATS, []), categories=["Recipes for muffins"], limit=1, sleep=lambda s: None, now=T0)
    assert len(r.records) == 1 and not r.complete


# ---------------------------------------------------------------- library, API, split screen
@pytest.fixture
def lib(tmp_path):
    records = fetch_baking(api(PAGES, CATS, []), categories=["Recipes for muffins", "Recipes for bread"],
                           sleep=lambda s: None, now=T0).records
    library = RecipeLibrary(SQLiteRecipeRepository(tmp_path / "lib.sqlite3"))
    rep = library.import_records("wikibooks", records, complete=True)
    assert (rep.recipes, rep.rejected) == (2, 1)                    # the index page is rejected
    yield library
    library.repo.close()


def test_dry_run_reports_reasons_and_stores_nothing(tmp_path):
    records = fetch_baking(api(PAGES, CATS, []), categories=["Recipes for muffins"], sleep=lambda s: None, now=T0).records
    library = RecipeLibrary(SQLiteRecipeRepository(tmp_path / "dry.sqlite3"))
    assert library.check_records("wikibooks", records) == {"usable": 1, "rejected": 1, "reasons": {"too-few-ingredients": 1}}
    assert library.repo.providers() == []


def test_stored_only_provider(lib, tmp_path):
    p = StoredOnlyProvider("wikibooks", "Wikibooks Cookbook", lib)
    assert p.status().state == "ok" and p.status().recipe_count == 2
    assert p.get("9001").title == "Test Muffins" and p.get("404") is None
    assert [r.id for r in p.candidates([], DiscoveryFilters(dish="muffins"))] == ["wikibooks:9001"]
    assert [r.id for r in p.candidates([], DiscoveryFilters(dish="bread"))] == ["wikibooks:9002"]
    off = StoredOnlyProvider("wikibooks", "Wikibooks Cookbook", None).status()
    assert off.state == "off" and "SKH_RECIPE_LIBRARY" in off.message
    empty = StoredOnlyProvider("wikibooks", "Wikibooks Cookbook", RecipeLibrary(SQLiteRecipeRepository(tmp_path / "e.sqlite3")))
    assert empty.status().state == "off" and empty.candidates(["flour"]) == []


def test_match_filters_attribution_and_split_screen_through_the_api(lib):
    registry = RecipeRegistry([SeedProvider(recipes=[]), StoredOnlyProvider("wikibooks", "Wikibooks Cookbook", lib)])
    app.dependency_overrides[get_registry] = lambda: registry
    try:
        c = TestClient(app)
        inv = [{"id": n, "ingredient_id": n, "display_name": n, "availability": "available",
                "quantity": {"amount": None, "unit": None, "accuracy": "unknown"}, "low_stock_threshold": None}
               for n in ("flour", "sugar", "egg", "milk", "baking-powder", "butter")]
        body = c.post("/api/recipes/match", json={"inventory": inv, "assume_staples": True}).json()
        assert body["matches"][0]["recipe_id"] == "wikibooks:9001"
        assert c.post("/api/recipes/match", json={"inventory": [], "dish": "muffins"}).json()["matches"][0]["recipe_id"] == "wikibooks:9001"
        assert c.post("/api/recipes/match", json={"inventory": [], "dish": "cake"}).json()["matches"] == []
        full = c.get("/api/recipes/wikibooks:9001/full").json()
        assert full["source"]["license"] == "CC BY-SA 4.0" and full["source"]["creator"] == "Wikibooks contributors"
        assert len(full["steps"]) == 4 and any(t["detail"] == 'Wikibooks category "Recipes for muffins"' for t in full["classifications"])
        guide = c.get("/api/recipes/wikibooks:9001/guidance").json()          # guided cooking works on it
        assert guide["recipe_id"] == "wikibooks:9001" and guide["directions_shown"] is True
    finally:
        app.dependency_overrides.clear()
    side = side_window_page(lib.get("wikibooks:9001"))
    assert side.showing == "provider" and side.site_name == "Wikibooks Cookbook" and "oldid=123456" in side.url


def test_wikibooks_is_a_known_source():
    assert parse_recipe_sources("themealdb,wikibooks") == ["themealdb", "wikibooks"]
