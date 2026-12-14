"""Recipe-name search in Find recipes (Dec 14, ADR-061): matching rules, the request field, the library query and
the API. Synthetic data only (no CC BY-SA text); the real-library checks are in the journal."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.data import RECIPES as SEED_RECIPES
from app.discovery import DiscoveryFilters, name_relevance, search_key, search_words
from app.library import RecipeLibrary, SQLiteRecipeRepository, StoredOnlyProvider, derive, sql
from app.main import app, get_registry
from app.matching import match_recipes
from app.models import MatchRequest
from app.providers import RecipeRegistry, SeedProvider

T0 = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
# The owner's touchscreen kitchen (Dec 14), as the frontend sends it.
KITCHEN = [("chicken", "chicken"), ("rice", "rice"), ("oil", "oil"), ("zucchini", "zucchini"), ("onion", "onion"),
           ("bell pepper", None), ("garlic", "garlic"), ("black pepper", "black-pepper")]


def inventory():
    return [{"id": f"i{n}", "ingredient_id": iid, "display_name": name, "availability": "available",
             "quantity": {"amount": None, "unit": None, "accuracy": "unknown"}, "low_stock_threshold": None}
            for n, (name, iid) in enumerate(KITCHEN)]


# ---------------------------------------------------------------- matching rules
def test_words_ignore_case_accents_and_punctuation():
    assert search_words("Crêpes II") == ["crepes", "ii"]
    assert search_words("  ENGLISH   muffins!! ") == ["english", "muffins"]
    assert search_words("Æbleskiver (Danish Spherical Pancakes)") == ["æbleskiver", "danish", "spherical", "pancakes"]
    assert search_key("Two-Ingredient Brownies") == " two ingredient brownies "


@pytest.mark.parametrize("title,query,expected", [
    ("English Muffins", "English Muffins", 0), ("English Muffins", "english  muffins", 0),
    ("English Muffins", "english muffin", 1), ("English Muffins", "muffins", 2),
    ("Banana Muffins (English style)", "english muffins", 3), ("Crêpes I", "crepes", 1),
    ("English Muffins", "muffin english", 3),
    ("Pancakes", "cakes", None),                 # a word must start a title word: no match inside a word
    ("English Muffins", "english scones", None),  # every word must be present
    ("English Muffins", "", None), ("English Muffins", "  ", None),
])
def test_name_relevance(title, query, expected):
    assert name_relevance(title, query) == expected


def test_a_blank_query_is_no_query_and_long_ones_are_refused():
    assert MatchRequest(query="   ").query is None
    assert MatchRequest(query="  english   muffins ").query == "english muffins"
    client = TestClient(app)
    assert client.post("/api/recipes/match", json={"query": "x" * 61}).status_code == 422


def test_search_narrows_and_orders_by_name_first_then_the_usual_order():
    req = MatchRequest(inventory=inventory(), assume_staples=True, query="rice")
    res = match_recipes(SEED_RECIPES, req)
    titles = [m.title for m in res.matches]
    assert set(titles) == {"Garlic Zucchini Rice", "Simple Chicken & Vegetable Rice Bowl"}   # both "contain" rice: usual order between them
    assert all(m.reason_rules[0] == "search" for m in res.matches)
    assert match_recipes(SEED_RECIPES, MatchRequest(inventory=inventory(), query="Sweet Potato Skillet")).matches[0].rank_reasons[0] \
        == "Name matches your search exactly"


def test_without_a_search_matching_is_unchanged():
    req = MatchRequest(inventory=inventory(), assume_staples=True)
    res = match_recipes(SEED_RECIPES, req)
    assert len(res.matches) == len(SEED_RECIPES) and not any("search" in m.reason_rules for m in res.matches)


# ---------------------------------------------------------------- library
def page(pageid, title, lines, categories=("Recipes for bread",)):
    text = "== Ingredients ==\n" + "\n".join(f"* {ln}" for ln in lines) + \
           "\n== Procedure ==\n# Mix everything together well.\n# Cook it until it is done.\n"
    return {"pageid": pageid, "title": f"Cookbook:{title}", "revid": 5000 + pageid, "categories": list(categories),
            "baking_types": [], "wikitext": text}


@pytest.fixture
def library(tmp_path):
    pages = [page(1, "English Muffins", ["4 cups flour", "1 cup milk", "1 tbsp yeast"]),
             page(2, "Banana Muffins (English style)", ["2 cups flour", "2 bananas", "2 eggs"], ("Recipes for muffins", "Breakfast recipes")),
             page(3, "Blueberry Muffins", ["2 cups flour", "1 cup blueberries", "2 eggs"], ("Recipes for muffins",)),
             page(4, "Crêpes I", ["1 cup flour", "1 cup milk", "2 eggs"]),
             page(5, "Garlic Bread", ["2 cups flour", "4 garlic cloves", "1 cup milk"]),
             page(6, "Zucchini Bread", ["2 cups flour", "1 cup zucchini", "2 eggs"], ("Recipes for cake",))]
    lib = RecipeLibrary(SQLiteRecipeRepository(tmp_path / "search.sqlite3"))
    lib.import_records("wikibooks", [derive.source_record("wikibooks", str(p["pageid"]), p, T0) for p in pages], complete=True)
    yield lib
    lib.repo.close()


def titles(recipes):
    return sorted(r.title for r in recipes)


KITCHEN_IDS = ["chicken", "rice", "oil", "zucchini", "onion", "bell-pepper", "garlic", "black-pepper"]


def test_search_covers_the_whole_library_whatever_the_kitchen_holds(library):
    # No recipe here uses the kitchen except Garlic Bread and Zucchini Bread; the search still finds the muffins.
    got = library.candidates("wikibooks", KITCHEN_IDS, DiscoveryFilters(query="muffins"))
    assert titles(got) == ["Banana Muffins (English style)", "Blueberry Muffins", "English Muffins"]
    assert titles(library.candidates("wikibooks", [], DiscoveryFilters(query="english muffins"))) == [
        "Banana Muffins (English style)", "English Muffins"]


def test_search_ignores_accents_and_matches_word_starts_only(library):
    assert titles(library.candidates("wikibooks", [], DiscoveryFilters(query="crepes"))) == ["Crêpes I"]
    assert titles(library.candidates("wikibooks", [], DiscoveryFilters(query="CRÊPE"))) == ["Crêpes I"]
    assert library.candidates("wikibooks", [], DiscoveryFilters(query="uffins")) == []


def test_search_works_alongside_the_filters(library):
    assert titles(library.candidates("wikibooks", KITCHEN_IDS, DiscoveryFilters(query="muffins", occasion="breakfast"))) == [
        "Banana Muffins (English style)"]
    assert library.candidates("wikibooks", KITCHEN_IDS, DiscoveryFilters(query="muffins", dish="cake")) == []


def test_without_a_search_the_kitchen_search_is_unchanged(library):
    assert titles(library.candidates("wikibooks", KITCHEN_IDS, DiscoveryFilters())) == ["Garlic Bread", "Zucchini Bread"]


def test_search_sql_is_portable_and_uses_one_placeholder_per_word():
    s = sql.candidates_sql(2, 1, False, True, 3)
    assert s.count("r.search_title LIKE ?") == 3 and "'" not in s and s.count("?") == 2 + 1 + 2 + 3 + 1


# ---------------------------------------------------------------- API, as the touchscreen calls it
def test_english_muffins_comes_first_through_the_api(library):
    registry = RecipeRegistry([SeedProvider(), StoredOnlyProvider("wikibooks", "Wikibooks Cookbook", library)])
    app.dependency_overrides[get_registry] = lambda: registry
    try:
        client = TestClient(app)
        body = {"inventory": inventory(), "assume_staples": True, "servings": 1}
        found = client.post("/api/recipes/match", json={**body, "query": "English Muffins"}).json()["matches"]
        plain = client.post("/api/recipes/match", json=body).json()["matches"]
    finally:
        app.dependency_overrides.clear()
    assert [m["title"] for m in found] == ["English Muffins", "Banana Muffins (English style)"]
    assert found[0]["recipe_id"] == "wikibooks:1" and found[0]["rank_reasons"][0] == "Name matches your search exactly"
    # Ordinary discovery: the four sample recipes plus the two stored recipes using the kitchen, no search reasons.
    assert {m["title"] for m in plain} >= {"Garlic Bread", "Zucchini Bread", "Garlic Zucchini Rice"}
    assert not any(m["title"].endswith("Muffins") for m in plain) and not any("search" in m["reason_rules"] for m in plain)
