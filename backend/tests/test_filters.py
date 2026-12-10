"""Meal-type and cuisine filters (ADR-048). No network: TheMealDB is an httpx.MockTransport.

Fixture shapes follow the live API (checked Dec 4, 2026): filter.php?i=/c=/a= summaries carry idMeal,
strMeal and strArea; strArea is an adjective ("British") or a country ("United States", "India");
area filters work with the country spelling.
"""
from __future__ import annotations

import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app.data import RECIPES
from app.discovery import CUISINES, DiscoveryFilters, cuisines_for_area, meal_types_for_category
from app.main import app, get_registry
from app.matching import match_recipes
from app.models import MatchRequest
from app.providers import RecipeRegistry, SeedProvider, TheMealDBProvider


def meal(mid, title, category, area, lines):
    m = {"idMeal": mid, "strMeal": title, "strCategory": category, "strArea": area, "strInstructions": "Cook.\r\nServe.",
         "strTags": None, "strSource": f"https://example.com/{mid}", "strYoutube": "", "strMealThumb": None}
    for n in range(1, 21):
        name, measure = lines[n - 1] if n <= len(lines) else ("", "")
        m[f"strIngredient{n}"], m[f"strMeasure{n}"] = name, measure
    return m


MEALS = {
    "60001": meal("60001", "Chicken curry", "Chicken", "India", [("Chicken", "400g"), ("Rice", "1 cup"), ("Onion", "1")]),
    "60002": meal("60002", "Chicken pasta", "Pasta", "Italian", [("Chicken", "300g"), ("Spaghetti", "200g")]),
    "60003": meal("60003", "Chicken soup", "Chicken", "British", [("Chicken", "400g"), ("Carrots", "2")]),
    "60004": meal("60004", "Rice pudding", "Dessert", "British", [("Rice", "100g"), ("Milk", "1 litre"), ("Sugar", "50g")]),
    "60005": meal("60005", "Masala omelette", "Breakfast", "Indian", [("Eggs", "3"), ("Onion", "1")]),
    "60006": meal("60006", "Kofta", "Beef", "Turkey", [("Minced Beef", "500g"), ("Onion", "1")]),
    "60007": meal("60007", "Dal", "Vegetarian", "India", [("Onion", "1"), ("Garlic", "2 cloves")]),
    "60008": meal("60008", "Chicken mystery", "Miscellaneous", "British", [("Chicken", "300g")]),
    "60009": meal("60009", "Chicken novelty", "Snacks", "British", [("Chicken", "200g")]),   # category TheMealDB may add
}
BY_ING = {"chicken": ["60001", "60002", "60003", "60008", "60009"], "rice": ["60001", "60004"], "eggs": ["60005"], "beef": ["60006"],
          "onion": ["60001", "60005", "60006", "60007"], "onions": [], "minced_beef": ["60006"], "chicken_breast": []}
BY_CAT = {"Breakfast": ["60005"], "Dessert": ["60004"], "Starter": [], "Side": [], "Miscellaneous": ["60008"],
          "Chicken": ["60001", "60003"], "Beef": ["60006"], "Pasta": ["60002"], "Vegetarian": ["60007"], "Seafood": [],
          "Goat": [], "Lamb": [], "Pork": [], "Vegan": []}
BY_AREA = {"India": ["60001", "60005", "60007"], "Italy": ["60002"], "Turkey": ["60006"], "United States": [],
           "Spain": [], "Greece": [], "Tunisia": [], "Morocco": [], "Saudi Arabia": [], "Egypt": [], "Syria": []}


class FakeAPI:
    def __init__(self, fail=False):
        self.calls: list[str] = []
        self.fail = fail

    def handler(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        params = dict(request.url.params)
        self.calls.append(f"{name}?{'&'.join(f'{k}={v}' for k, v in params.items())}")
        if self.fail:
            raise httpx.ConnectError("offline", request=request)
        if name == "filter.php":
            (kind, value), = params.items()
            ids = {"i": BY_ING, "c": BY_CAT, "a": BY_AREA}[kind].get(value, [])
            return httpx.Response(200, json={"meals": [{"idMeal": i, "strMeal": MEALS[i]["strMeal"], "strArea": MEALS[i]["strArea"]}
                                                       for i in ids] or None})
        if name == "lookup.php":
            i = params["i"]
            return httpx.Response(200, json={"meals": [MEALS[i]] if i in MEALS else None})
        return httpx.Response(404)

    def count(self, prefix):
        return sum(1 for c in self.calls if c.startswith(prefix))


def provider(api):
    return TheMealDBProvider(client=httpx.Client(transport=httpx.MockTransport(api.handler)), budget_s=5.0)


def inv(*ids):
    return [{"id": i, "ingredient_id": i, "display_name": i, "availability": "available",
             "quantity": {"amount": None, "unit": None, "accuracy": "unknown"}, "low_stock_threshold": None} for i in ids]


# ------------------------------------------------------------------ vocabulary
@pytest.mark.parametrize("area, expected", [
    ("India", ["indian"]), ("Indian", ["indian"]), ("United States", ["american"]), ("American", ["american"]),
    ("Italian", ["italian", "mediterranean"]), ("Italy", ["italian", "mediterranean"]),
    ("Turkish", ["turkish", "mediterranean", "middle-eastern"]), ("Saudi Arabia", ["middle-eastern"]),
    ("British", ["british"]), ("United Kingdom", ["british"]), ("Jamaican", ["caribbean"]), ("Cuba", ["caribbean", "latin-american"]),
    ("Vietnam", ["vietnamese", "southeast-asian"]), (None, []), ("", []), ("Lebanese", []), ("Polish", []),
])
def test_area_maps_to_cuisines_in_either_spelling(area, expected):
    assert cuisines_for_area(area) == expected


def test_category_maps_to_meal_type():
    assert meal_types_for_category("Breakfast") == ["breakfast"] and meal_types_for_category("Seafood") == ["main"]
    assert meal_types_for_category("Miscellaneous") == [] and meal_types_for_category(None) == []


def test_live_browse_queries_at_most_six_countries_per_cuisine():
    import httpx
    from app.discovery import DiscoveryFilters, MAX_CUISINE_QUERIES
    from app.providers import TheMealDBProvider
    assert MAX_CUISINE_QUERIES == 6
    # The owner-approved groups (Dec 4) are unchanged; larger groups (Dec 6) are cut to six for live queries.
    assert CUISINES["mediterranean"][1] == ["Spain", "Turkey", "Italy", "Greece", "Tunisia", "Morocco"]
    assert CUISINES["middle-eastern"][1] == ["Turkey", "Saudi Arabia", "Egypt", "Syria"]
    for cuisine, (_, countries, _) in CUISINES.items():
        calls = []
        def handler(req):
            calls.append(req.url.params.get("a"))
            return httpx.Response(200, json={"meals": None})
        p = TheMealDBProvider(client=httpx.Client(transport=httpx.MockTransport(handler)))
        p.candidates([], DiscoveryFilters(cuisine=cuisine))
        # Queries run in parallel threads, so only which countries are asked (not their order) is fixed.
        asked = [c for c in calls if c]
        assert sorted(asked) == sorted(countries[:6]) and len(asked) == len(set(asked)), cuisine


def test_unknown_cuisine_is_rejected_at_the_api():
    r = TestClient(app).post("/api/recipes/match", json={"inventory": [], "cuisine": "klingon"})
    assert r.status_code == 422
    r = TestClient(app).post("/api/recipes/match", json={"inventory": [], "meal_type": "brunchy"})
    assert r.status_code == 422


# ------------------------------------------------------------------ matching: hard filters for every source
def test_sample_recipes_are_mains_with_unknown_cuisine():
    req = lambda **kw: MatchRequest(inventory=inv("chicken"), assume_staples=True, **kw)
    assert len(match_recipes(RECIPES, req(meal_type="main")).matches) == 4
    assert match_recipes(RECIPES, req(meal_type="breakfast")).matches == []
    assert match_recipes(RECIPES, req(cuisine="indian")).matches == []          # cuisine not guessed
    m = match_recipes(RECIPES, req(meal_type="main")).matches[0]
    assert "filters" in m.reason_rules and any("Matches your filters: Mains" in r for r in m.rank_reasons)


# ------------------------------------------------------------------ TheMealDB: with ingredients
def test_cuisine_filter_needs_no_extra_calls_with_a_kitchen():
    api = FakeAPI()
    found = provider(api).candidates(["chicken", "rice"], DiscoveryFilters(cuisine="indian"))
    assert [r.id for r in found] == ["themealdb:60001"]
    assert api.count("filter.php?a=") == 0 and api.count("filter.php?c=") == 0
    assert api.count("lookup.php") == 1                                          # only the matching meal is fetched


def test_meal_type_uses_cached_non_main_lists():
    api = FakeAPI()
    p = provider(api)
    mains = p.candidates(["chicken", "rice"], DiscoveryFilters(meal_type="main"))
    assert {r.id for r in mains} == {"themealdb:60001", "themealdb:60002", "themealdb:60003"}   # pudding excluded
    assert "themealdb:60008" not in {r.id for r in mains} and "themealdb:60009" not in {r.id for r in mains}
    desserts = p.candidates(["chicken", "rice"], DiscoveryFilters(meal_type="dessert"))
    assert [r.id for r in desserts] == ["themealdb:60004"]
    assert api.count("filter.php?c=") == 9 + 1                                   # 9 main lists + Dessert, each once
    assert all(r.meal_types == ["main"] for r in mains)


def test_unknown_or_miscellaneous_categories_stay_unclassified():
    found = provider(FakeAPI()).candidates(["chicken"])
    by = {r.id: r for r in found}
    assert by["themealdb:60008"].meal_types == [] and by["themealdb:60009"].meal_types == []
    res = match_recipes(found, MatchRequest(inventory=inv("chicken"), meal_type="main"))
    assert not {"themealdb:60008", "themealdb:60009"} & {m.recipe_id for m in res.matches}
    assert {"themealdb:60008", "themealdb:60009"} <= {m.recipe_id for m in match_recipes(found, MatchRequest(inventory=inv("chicken"))).matches}


def test_combined_filters_with_a_kitchen():
    api = FakeAPI()
    found = provider(api).candidates(["chicken", "rice", "onion"], DiscoveryFilters(meal_type="main", cuisine="indian"))
    assert [r.id for r in found] == ["themealdb:60001", "themealdb:60007"]      # curry (3 hits) before dal (1)


# ------------------------------------------------------------------ TheMealDB: browsing an empty kitchen
def test_browse_by_cuisine_with_an_empty_kitchen_uses_country_spelling():
    api = FakeAPI()
    found = provider(api).candidates([], DiscoveryFilters(cuisine="indian"))
    assert {r.id for r in found} == {"themealdb:60001", "themealdb:60005", "themealdb:60007"}
    assert api.calls[0] == "filter.php?a=India" and api.count("filter.php?i=") == 0


def test_browse_group_cuisine_queries_its_member_countries():
    api = FakeAPI()
    found = provider(api).candidates([], DiscoveryFilters(cuisine="middle-eastern"))
    assert [r.id for r in found] == ["themealdb:60006"]
    assert api.count("filter.php?a=") == len(CUISINES["middle-eastern"][1])


def test_browse_by_meal_type_with_an_empty_kitchen():
    api = FakeAPI()
    assert [r.id for r in provider(api).candidates([], DiscoveryFilters(meal_type="breakfast"))] == ["themealdb:60005"]
    api2 = FakeAPI()
    mains = provider(api2).candidates([], DiscoveryFilters(meal_type="main"))
    assert {r.id for r in mains} == {"themealdb:60001", "themealdb:60002", "themealdb:60003", "themealdb:60006", "themealdb:60007"}


def test_empty_kitchen_without_filters_makes_no_calls():
    api = FakeAPI()
    assert provider(api).candidates([], DiscoveryFilters()) == [] and provider(api).candidates([]) == [] and api.calls == []


def test_repeat_searches_are_cached():
    api = FakeAPI()
    p = provider(api)
    p.candidates([], DiscoveryFilters(cuisine="indian", meal_type="main"))
    n = len(api.calls)
    p.candidates([], DiscoveryFilters(cuisine="indian", meal_type="main"))
    assert len(api.calls) == n


# ------------------------------------------------------------------ through the API: ranking and offline
@pytest.fixture
def client_with(request):
    api = request.param
    registry = RecipeRegistry([SeedProvider(), provider(api)])
    app.dependency_overrides[get_registry] = lambda: registry
    yield TestClient(app), api
    app.dependency_overrides.clear()


@pytest.mark.parametrize("client_with", [FakeAPI()], indirect=True)
def test_filters_and_ranking_through_the_api(client_with):
    client, _ = client_with
    body = client.post("/api/recipes/match", json={"inventory": inv("chicken", "rice", "onion"), "assume_staples": True,
                                                  "meal_type": "main", "cuisine": "indian"}).json()
    ids = [m["recipe_id"] for m in body["matches"]]
    assert ids == ["themealdb:60001", "themealdb:60007"]                         # seed recipes have no cuisine
    assert body["matches"][0]["missing"] == [] and body["ranking_rules"][0]["code"] == "filters"
    body = client.post("/api/recipes/match", json={"inventory": inv("chicken", "rice"), "assume_staples": True,
                                                  "meal_type": "main"}).json()
    order = [m["recipe_id"] for m in body["matches"]]
    assert {"seed:chicken-rice-bowl", "themealdb:60001"} <= set(order) and "themealdb:60004" not in order
    ready = [m for m in body["matches"] if not m["missing"] and not m["shortages"]]
    assert order[:len(ready)] == [m["recipe_id"] for m in ready]                 # cookable first, still


@pytest.mark.parametrize("client_with", [FakeAPI()], indirect=True)
def test_browsing_with_an_empty_kitchen_through_the_api(client_with):
    client, _ = client_with
    body = client.post("/api/recipes/match", json={"inventory": [], "cuisine": "indian"}).json()
    assert {m["recipe_id"] for m in body["matches"]} == {"themealdb:60001", "themealdb:60005", "themealdb:60007"}


@pytest.mark.parametrize("client_with", [FakeAPI(fail=True)], indirect=True)
def test_offline_filters_apply_to_the_sample_recipes(client_with):
    client, _ = client_with
    body = client.post("/api/recipes/match", json={"inventory": inv("chicken"), "meal_type": "main"}).json()
    assert {s["provider"]: s["state"] for s in body["sources"]} == {"seed": "ok", "themealdb": "unavailable"}
    assert len(body["matches"]) == 4
    body = client.post("/api/recipes/match", json={"inventory": inv("chicken"), "cuisine": "indian"}).json()
    assert body["matches"] == []
