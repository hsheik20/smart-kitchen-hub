"""Occasion, cuisine and dish classification (SKH-37c, ADR-056). Titles are real TheMealDB titles (Dec 6)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.classify import classify_generic, classify_mealdb, provider_categories_for, values
from app.discovery import CUISINES, DISHES, OCCASIONS
from app.main import app
from app.providers import SeedProvider


def tags(title, category=None, area=None, country=None):
    t = classify_mealdb(title, category, area, country)
    return {f: set(values(t, f)) for f in ("occasion", "dish", "cuisine")}, t


@pytest.mark.parametrize("title,category,occasions,dishes", [
    # Lunch and dinner only for main-dish categories, never for breakfasts, desserts, sides or starters
    ("Spaghetti Bolognese", "Beef", {"lunch", "dinner"}, {"beef", "pasta"}),
    ("Chicken Congee", "Chicken", {"lunch", "dinner"}, {"chicken", "rice"}),
    ("Beef pho", "Beef", {"lunch", "dinner"}, {"beef", "noodles", "soup"}),
    ("Mediterranean Pasta Salad", "Seafood", {"lunch", "dinner"}, {"seafood", "pasta", "salad"}),
    ("Roast fennel and aubergine paella", "Vegan", {"lunch", "dinner"}, {"vegan", "vegetarian", "rice"}),
    ("Creamy Tomato Soup", "Starter", set(), {"starter", "soup"}),          # starter: occasion unknown
    ("Classic Potato Salad", "Side", set(), {"side", "salad"}),
    ("Pancakes", "Dessert", set(), {"dessert"}),                           # pancakes: not "clearly" breakfast
    ("Full English Breakfast", "Breakfast", {"breakfast"}, set()),
    ("Boxty Breakfast", "Pork", {"breakfast"}, {"pork"}),                  # breakfast dish: no lunch/dinner
    ("Jamaican Cornmeal Porridge", "Breakfast", {"breakfast"}, set()),
    ("Avocado dip with new potatoes", "Vegetarian", {"snack", "lunch", "dinner"}, {"vegetarian"}),
    ("Clear Soup with Semolina Dumplings", "Miscellaneous", set(), {"soup"}),
    ("Ramen Noodles with Boiled Egg", "Miscellaneous", set(), {"noodles"}),
    ("Syrian Rice with Meat", "Miscellaneous", set(), {"rice"}),
])
def test_occasions_and_dishes(title, category, occasions, dishes):
    got, _ = tags(title, category)
    assert got["occasion"] == occasions and got["dish"] == dishes


@pytest.mark.parametrize("title,category,not_dish", [
    ("Thai rice noodle salad", "Vegetarian", "rice"),          # rice noodles aren't a rice dish
    ("Rice paper dumplings", "Pork", "rice"),
    ("Handesh – Bangladeshi rice flour and date molasses cakes", "Dessert", "rice"),
    ("Pad Thai", "Seafood", "pasta"),                          # Asian noodles aren't pasta
    ("Singapore Noodles with Shrimp", "Seafood", "pasta"),
    ("Red curry chicken kebabs", "Chicken", "curry"),          # kebabs, not a curry
    ("Pan-fried hake, white bean & chorizo broth", "Seafood", "soup"),   # "broth" is ambiguous: no rule
    ("Chicken Fried Steak", None, "chicken"),                  # protein categories never come from titles
    ("Vegetable Curry", None, "vegetarian"),                   # nor does vegetarian
])
def test_reviewed_false_positives_stay_out(title, category, not_dish):
    got, _ = tags(title, category)
    assert not_dish not in got["dish"]


def test_every_tag_says_where_it_came_from():
    _, t = tags("Thai Green Curry", "Chicken", "Thai", "Thailand")
    by = {(x.facet, x.value): (x.basis, x.detail) for x in t}
    assert by[("dish", "chicken")] == ("provider", 'TheMealDB category "Chicken"')
    assert by[("cuisine", "thai")] == ("provider", 'TheMealDB area "Thai"')
    assert by[("dish", "curry")] == ("rule", 'title says "curry"')
    assert by[("occasion", "dinner")] == ("rule", 'main dish (TheMealDB category "Chicken")')


def test_provider_classification_wins_over_a_rule_saying_the_same():
    _, t = tags("Lasagne", "Pasta")
    pasta = [x for x in t if x.facet == "dish" and x.value == "pasta"]
    assert len(pasta) == 1 and pasta[0].basis == "provider"


def test_cuisine_uses_the_country_when_the_area_is_missing():
    got, t = tags("Ajiaco", "Chicken", None, "Colombia")
    assert got["cuisine"] == {"latin-american"}
    assert [x.detail for x in t if x.facet == "cuisine"] == ['TheMealDB country "Colombia"']


def test_unknown_stays_unknown():
    got, t = tags("Mystery Bake", "Miscellaneous", None, "Andorra")
    assert got == {"occasion": set(), "dish": set(), "cuisine": set()} and t == []


def test_sample_recipes_get_lunch_and_dinner_from_their_authored_meal_type_and_no_cuisine():
    recipes = {r.id: r for r in SeedProvider().candidates([])}
    rice = recipes["seed:zucchini-rice"]
    assert set(rice.occasions) == {"lunch", "dinner"} and "rice" in rice.dishes and rice.cuisines == []
    assert all(t.basis == "rule" for r in recipes.values() for t in r.classifications)
    assert classify_generic("Fruit salad", []) and values(classify_generic("Fruit salad", []), "occasion") == []


def test_live_browse_categories():
    assert provider_categories_for("breakfast", None) == ["Breakfast"]
    assert "Beef" in provider_categories_for("dinner", None) and "Dessert" not in provider_categories_for("dinner", None)
    assert provider_categories_for(None, "vegetarian") == ["Vegan", "Vegetarian"]
    assert provider_categories_for(None, "soup") == [] and provider_categories_for("snack", None) == []
    assert provider_categories_for("dinner", "dessert") == []


# ---------------------------------------------------------------- API
def test_unknown_occasion_or_dish_is_rejected():
    c = TestClient(app)
    assert c.post("/api/recipes/match", json={"inventory": [], "occasion": "brunch"}).status_code == 422
    assert c.post("/api/recipes/match", json={"inventory": [], "dish": "pizza"}).status_code == 422


def test_filters_through_the_api_use_positive_membership():
    c = TestClient(app)
    body = c.post("/api/recipes/match", json={"inventory": [], "occasion": "dinner"}).json()
    assert body["matches"] and all("dinner" in m["occasions"] for m in body["matches"])
    assert c.post("/api/recipes/match", json={"inventory": [], "occasion": "breakfast"}).json()["matches"] == []
    rice = c.post("/api/recipes/match", json={"inventory": [], "dish": "rice"}).json()["matches"]
    assert rice and all("rice" in m["dishes"] for m in rice)


# ---------------------------------------------------------------- frontend mirror
def test_frontend_filter_vocabulary_matches_the_backend():
    ts = (Path(__file__).resolve().parents[2] / "frontend" / "src" / "discovery.ts").read_text()

    def ids(const):
        block = re.search(rf"export const {const}[^=]*=\s*\[(.*?)\n\]", ts, re.S).group(1)
        return re.findall(r"id: '([a-z-]+)'", block)
    assert ids("OCCASIONS") == list(OCCASIONS)
    assert ids("DISHES") == list(DISHES)
    assert ids("CUISINES") == list(CUISINES)
