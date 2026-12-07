"""TheMealDB provider (M4.3, ADR-041). No network: every HTTP call goes to httpx.MockTransport.

Fixture meals are synthetic but shaped like real lookup.php / filter.php responses (checked
against the live API on Dec 3, 2026: filter results carry only idMeal/strMeal/strMealThumb/strArea,
there are no servings, times or ratings, and measures are free text).
"""
from __future__ import annotations

import time
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import parse_recipe_sources
from app.main import app, get_registry
from app.providers import RecipeRegistry, SeedProvider, SourceUnavailable, TheMealDBProvider
from app.providers import themealdb as tm
from app.providers.mealdb_parse import map_ingredient, meal_to_recipe, parse_measure, split_instructions


def meal(meal_id: str, title: str, lines: list[tuple[str, str]], **extra) -> dict:
    m = {"idMeal": meal_id, "strMeal": title, "strCategory": "Chicken", "strArea": "British",
         "strInstructions": "STEP 1\r\nHeat the oil.\r\n\r\n2. Cook the chicken.\r\nServe.",
         "strTags": "Easy,Dinner", "strSource": f"https://example.com/original/{meal_id}", "strYoutube": "",
         "strMealThumb": "https://www.themealdb.com/images/media/meals/x.jpg", "strCreativeCommonsConfirmed": None,
         "dateModified": None}
    for n in range(1, 21):
        name, measure = lines[n - 1] if n <= len(lines) else ("", "")
        m[f"strIngredient{n}"], m[f"strMeasure{n}"] = name, measure
    m.update(extra)
    return m


MEALS = {
    "52001": meal("52001", "Chicken and rice", [("Chicken Breasts", "2"), ("Rice", "1 cup"), ("Olive Oil", "2 tbs"),
                                                 ("Lemon Juice", "500ml"), ("Salt", "Pinch")]),
    "52002": meal("52002", "Chicken soup", [("Chicken", "400g"), ("Carrots", "2 chopped"), ("Thyme", "3 sprigs")]),
    "52003": meal("52003", "Rice pudding", [("Rice", "100g"), ("Milk", "1 litre"), ("Sugar", "50g")]),
}
FILTERS = {"chicken": ["52001", "52002"], "rice": ["52003", "52001"], "chicken_breast": ["52001"]}


class FakeAPI:
    def __init__(self, fail: bool = False, delay: float = 0.0):
        self.calls: list[str] = []
        self.fail, self.delay = fail, delay

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(f"{request.url.path.rsplit('/', 1)[-1]}?{request.url.query.decode()}")
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise httpx.ConnectError("offline", request=request)
        assert request.url.host == "www.themealdb.com" and "/api/json/v1/1/" in request.url.path
        name, value = request.url.path.rsplit("/", 1)[-1], request.url.params["i"]
        if name == "filter.php":
            ids = FILTERS.get(value)
            return httpx.Response(200, json={"meals": [{"idMeal": i, "strMeal": MEALS[i]["strMeal"]} for i in ids] if ids else None})
        if name == "lookup.php":
            return httpx.Response(200, json={"meals": [MEALS[value]] if value in MEALS else None})
        return httpx.Response(404)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def provider(api: FakeAPI, clock=None, budget_s: float = 5.0) -> TheMealDBProvider:
    return TheMealDBProvider(client=httpx.Client(transport=httpx.MockTransport(api.handler)),
                             clock=clock or time.monotonic, budget_s=budget_s)


# ------------------------------------------------------------------ parsing (pure)
@pytest.mark.parametrize("raw, amount, unit, prep", [
    ("3/4 cup", "0.75", "cup", None), ("1 1/2 tsp ", "1.5", "tsp", None), ("400g", "400", "g", None),
    ("1kg", "1", "kg", None), ("200ml", "200", "ml", None), ("4 Tablespoons", "4", "tbsp", None),
    ("2 tbs", "2", "tbsp", None), ("1 litre", "1", "l", None), ("2", "2", "each", None),
    ("2 large", "2", "each", None), ("1 whole", "1", "each", None), ("2 chopped", "2", "each", None),
    ("½ cup", "0.5", "cup", None), ("2 lbs", "2", "lb", None), ("3 cloves", "3", "clove", None),
])
def test_parse_measure_numbers_with_known_units(raw, amount, unit, prep):
    q, p = parse_measure(raw)
    assert (q.amount, q.unit, q.accuracy.value, p) == (Decimal(amount), unit, "exact", prep)
    assert q.display_text == " ".join(raw.split())


@pytest.mark.parametrize("raw", ["Pinch", "to taste", "1 (12 oz.)", "3 sprigs", "Chopped", "2 free-range",
                                 "1/0 cup", "0", "", None, "a handful", "2-3 cups", "99999999 g"])
def test_parse_measure_never_invents_an_amount(raw):
    q, p = parse_measure(raw)
    assert q.amount is None and q.unit is None and q.accuracy.value == "unknown" and p is None
    assert q.display_text == ((" ".join(raw.split()) or None) if raw else None)


@pytest.mark.parametrize("name, expected", [
    ("Chicken Breasts", "chicken"), ("Chicken", "chicken"), ("Minced Garlic", "garlic"), ("Garlic Clove", "garlic"),
    ("Olive Oil", "oil"), ("Extra Virgin Olive Oil", "oil"), ("Eggs", "egg"), ("Courgettes", "zucchini"),
    ("Carrots", "carrot"), ("Red Pepper", "bell-pepper"), ("Plain Flour", "flour"), ("Basmati Rice", "rice"),
    ("Water", "water"), ("Cold Water", "water"),
])
def test_map_ingredient_links_known_names(name, expected):
    assert map_ingredient(name) == expected


# Look-alikes never count as the ingredient they're made from. Since SKH-37b (Dec 6) some are catalog
# ingredients of their own (second value); the rest stay unlinked ("can't check").
@pytest.mark.parametrize("name,own,never", [
    ("Chicken Stock", "chicken-stock", "chicken"), ("Lemon Juice", None, "lemon"), ("Garlic Powder", "garlic-powder", "garlic"),
    ("Red Pepper Flakes", "chilli-flakes", "bell-pepper"), ("Tomato Puree", "tomato-puree", "tomato"),
    ("Coconut Milk", "coconut-milk", "milk"), ("Peanut Butter", None, "butter"), ("Egg Noodles", None, "egg"),
    ("Onion Salt", None, "onion"), ("Brown Rice", None, "rice"), ("Self-raising Flour", "self-raising-flour", "flour"),
    ("Thyme", "thyme", None), ("Parmesan Cheese", "parmesan", "cheese"), ("Chicken Stock Cube", None, "chicken-stock"),
])
def test_map_ingredient_never_links_look_alikes_to_their_base(name, own, never):
    assert map_ingredient(name) == own and map_ingredient(name) != never


def test_split_instructions_drops_headers_and_numbering():
    text = "STEP 1\r\nPreheat the oven.\r\n\r\nstep 2\r\n2. Mix  well.\r\n3) Bake.\r\nServe at 350° F."
    assert split_instructions(text) == ["Preheat the oven.", "Mix well.", "Bake.", "Serve at 350° F."]
    assert split_instructions(None) == []


def test_meal_to_recipe_keeps_unknowns_unknown_and_attributes_the_source():
    r = meal_to_recipe(MEALS["52001"])
    assert r.id == "themealdb:52001" and r.title == "Chicken and rice"
    assert (r.servings, r.total_minutes, r.prep_minutes, r.cook_minutes, r.rating) == (None, None, None, None, None)
    s = r.source
    assert (s.provider, s.provider_recipe_id, s.name) == ("themealdb", "52001", "TheMealDB")
    assert str(s.url) == "https://www.themealdb.com/meal/52001"
    assert str(s.original_url) == "https://example.com/original/52001"
    assert s.creator is None and s.publisher is None and s.is_sample_data is False
    assert s.instruction_display_allowed and "TheMealDB" in s.license_note
    by_name = {i.display_name: i for i in r.ingredients}
    assert by_name["Chicken Breasts"].ingredient_id == "chicken"
    assert by_name["Lemon Juice"].ingredient_id is None            # can't check, never "lemon"
    assert by_name["Salt"].quantity.accuracy.value == "unknown" and by_name["Salt"].quantity.display_text == "Pinch"
    assert [st.text for st in r.steps] == ["Heat the oil.", "Cook the chicken.", "Serve."]
    assert r.tags == ["Chicken", "British", "Easy", "Dinner"]


def test_duplicate_catalog_lines_merge_into_one_checked_line_without_inventing_a_total():
    # SKH-37b: was "second line left unlinked" (shown as can't check). Units that don't convert: total unknown.
    r = meal_to_recipe(meal("52009", "Garlic twice", [("Garlic", "2 cloves"), ("Minced Garlic", "1 tsp")]))
    assert [(i.display_name, i.ingredient_id) for i in r.ingredients] == [("Garlic and Minced Garlic", "garlic")]
    q = r.ingredients[0].quantity
    assert q.amount is None and q.accuracy.value == "unknown" and q.display_text == "2 cloves + 1 tsp"


def test_duplicate_lines_with_convertible_units_are_added_exactly():
    r = meal_to_recipe(meal("52010", "Butter twice", [("Butter", "25g"), ("Butter", "1 kg"), ("Sugar", "100g")]))
    butter = r.ingredients[0]
    assert (butter.display_name, butter.ingredient_id) == ("Butter", "butter")
    assert (butter.quantity.amount, butter.quantity.unit, butter.quantity.accuracy.value) == (Decimal("1025"), "g", "exact")
    assert butter.quantity.display_text == "25g + 1 kg" and [i.display_name for i in r.ingredients] == ["Butter", "Sugar"]


def test_duplicate_lines_never_add_mass_to_volume():
    r = meal_to_recipe(meal("52011", "Mixed units", [("Butter", "50g"), ("Melted Butter", "2 tbsp")]))
    q = r.ingredients[0].quantity
    assert r.ingredients[0].display_name == "Butter and Melted Butter" and q.amount is None and q.display_text == "50g + 2 tbsp"


@pytest.mark.parametrize("bad", [{"idMeal": "../etc"}, {"idMeal": ""}, {"strMeal": ""}])
def test_meal_to_recipe_rejects_untrustworthy_meals(bad):
    with pytest.raises(ValueError):
        meal_to_recipe({**MEALS["52001"], **bad})


def test_non_http_original_links_are_dropped():
    r = meal_to_recipe({**MEALS["52001"], "strSource": "javascript:alert(1)"})
    assert r.source.original_url is None


# ------------------------------------------------------------------ bounded querying
def test_query_terms_are_bounded_distinctive_first_and_skip_staples():
    terms = tm.query_terms(["salt", "oil", "water", "garlic", "onion", "rice", "chicken", "apple", "flour", "milk"])
    assert len(terms) == tm.MAX_FILTER_CALLS
    assert terms[0] == ("chicken", "chicken")
    assert not {i for i, _ in terms} & {"salt", "oil", "water", "apple"}
    assert tm.query_terms(["salt", "water"]) == [] and tm.query_terms([]) == []
    assert tm.query_terms(["chicken"]) == [("chicken", "chicken"), ("chicken", "chicken_breast")]


def test_candidates_rank_shared_meals_first_and_bound_requests():
    api = FakeAPI()
    found = provider(api).candidates(["chicken", "rice"])
    assert [r.id for r in found][0] == "themealdb:52001"          # found by both chicken and rice
    assert {r.id for r in found} == {"themealdb:52001", "themealdb:52002", "themealdb:52003"}
    filters = [c for c in api.calls if c.startswith("filter")]
    lookups = [c for c in api.calls if c.startswith("lookup")]
    assert len(filters) <= tm.MAX_FILTER_CALLS and len(lookups) <= tm.MAX_LOOKUPS


def test_lookups_are_capped(monkeypatch):
    monkeypatch.setattr(tm, "MAX_LOOKUPS", 2)
    api = FakeAPI()
    assert len(provider(api).candidates(["chicken", "rice"])) == 2
    assert len([c for c in api.calls if c.startswith("lookup")]) == 2


def test_results_are_cached():
    api = FakeAPI()
    p = provider(api)
    first = p.candidates(["chicken"])
    n = len(api.calls)
    assert p.candidates(["chicken"]) == first and len(api.calls) == n
    assert p.get("52001") is not None and len(api.calls) == n


def test_cache_expires():
    api, clock = FakeAPI(), Clock()
    p = provider(api, clock)
    p.candidates(["chicken"])
    n = len(api.calls)
    clock.now += tm.MEAL_TTL_S + 1
    p.candidates(["chicken"])
    assert len(api.calls) > n


def test_offline_raises_then_cools_down_without_more_calls():
    api, clock = FakeAPI(fail=True), Clock()
    p = provider(api, clock)
    with pytest.raises(SourceUnavailable):
        p.candidates(["chicken"])
    n = len(api.calls)
    assert p.status().state == "unavailable"
    with pytest.raises(SourceUnavailable):
        p.candidates(["chicken"])
    assert len(api.calls) == n                                      # no waiting on timeouts again
    clock.now += tm.COOLDOWN_S + 1
    api.fail = False
    assert p.status().state == "ok" and p.candidates(["chicken"])


def test_cached_recipe_still_opens_while_offline():
    api, clock = FakeAPI(), Clock()
    p = provider(api, clock)
    p.candidates(["chicken"])
    api.fail = True
    assert p.get("52001").title == "Chicken and rice"
    with pytest.raises(SourceUnavailable):
        p.get("52003")                                              # never fetched


def test_get_rejects_malformed_ids_without_calling_out():
    api = FakeAPI()
    p = provider(api)
    for bad in ["abc", "52001/../x", "1" * 11, ""]:
        assert p.get(bad) is None
    assert api.calls == []
    assert p.get("99999") is None                                   # "meals": null → not found


def test_slow_api_stays_within_the_time_budget():
    api = FakeAPI(delay=0.4)
    p = provider(api, budget_s=0.6)
    started = time.monotonic()
    with pytest.raises(SourceUnavailable):                          # filters answer, lookups too late
        p.candidates(["chicken"])
    assert time.monotonic() - started < 1.0


def test_bad_json_and_http_errors_are_unavailable_not_crashes():
    def handler(request):
        return httpx.Response(200, text="<html>oops</html>") if "filter" in request.url.path else httpx.Response(500)
    p = TheMealDBProvider(client=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(SourceUnavailable):
        p.candidates(["chicken"])


def test_malformed_meal_is_skipped():
    MEALS["52077"] = {"idMeal": "52077", "strMeal": ""}
    FILTERS["banana"] = ["52077", "52003"]
    try:
        found = provider(FakeAPI()).candidates(["banana"])
        assert [r.id for r in found] == ["themealdb:52003"]
    finally:
        del MEALS["52077"], FILTERS["banana"]


# ------------------------------------------------------------------ through the API
INVENTORY = [
    {"id": "a", "ingredient_id": "chicken", "display_name": "chicken", "availability": "available",
     "quantity": {"amount": "500", "unit": "g", "accuracy": "exact"}, "low_stock_threshold": None},
    {"id": "b", "ingredient_id": "rice", "display_name": "rice", "availability": "available",
     "quantity": {"amount": None, "unit": None, "accuracy": "unknown"}, "low_stock_threshold": None},
    {"id": "c", "ingredient_id": "milk", "display_name": "milk", "availability": "out",
     "quantity": {"amount": None, "unit": None, "accuracy": "unknown"}, "low_stock_threshold": None},
]


@pytest.fixture
def client_with(request):
    api = request.param
    registry = RecipeRegistry([SeedProvider(), provider(api)])
    app.dependency_overrides[get_registry] = lambda: registry
    yield TestClient(app), api
    app.dependency_overrides.clear()


@pytest.mark.parametrize("client_with", [FakeAPI()], indirect=True)
def test_match_mixes_sources_with_cant_check_and_status(client_with):
    client, api = client_with
    body = client.post("/api/recipes/match", json={"inventory": INVENTORY, "assume_staples": True}).json()
    sources = {s["provider"]: s for s in body["sources"]}
    assert sources["seed"]["state"] == "ok" and sources["themealdb"]["state"] == "ok"
    assert sources["themealdb"]["recipe_count"] == 3
    assert not any("milk" in c for c in api.calls)                  # items marked out aren't searched
    m = {x["recipe_id"]: x for x in body["matches"]}
    stock = m["themealdb:52001"]
    assert stock["source_name"] == "TheMealDB" and stock["servings"] is None and stock["rating"] is None
    assert "Lemon Juice" in stock["cant_check"]
    checks = {c["display_name"]: c["status"] for c in stock["checks"]}
    assert checks["Chicken Breasts"] == "have_incompatible_unit"   # 2 (each) vs 500 g: not compared
    assert checks["Salt"] == "assumed_staple"
    full = client.get("/api/recipes/themealdb:52001/full").json()
    assert full["source"]["original_url"] == "https://example.com/original/52001" and full["steps"]


@pytest.mark.parametrize("client_with", [FakeAPI(fail=True)], indirect=True)
def test_offline_falls_back_to_sample_recipes(client_with):
    client, _ = client_with
    body = client.post("/api/recipes/match", json={"inventory": INVENTORY, "assume_staples": True}).json()
    sources = {s["provider"]: s for s in body["sources"]}
    assert sources["themealdb"]["state"] == "unavailable" and sources["seed"]["state"] == "ok"
    assert len(body["matches"]) == 4 and all(x["recipe_id"].startswith("seed:") for x in body["matches"])
    r = client.get("/api/recipes/themealdb:52001/full")
    assert r.status_code == 503 and "TheMealDB" in r.json()["detail"]
    assert client.get("/api/recipes/seed:chicken-rice-bowl/full").status_code == 200


@pytest.mark.parametrize("client_with", [FakeAPI()], indirect=True)
def test_deduction_preview_works_for_a_mealdb_recipe(client_with):
    client, _ = client_with
    r = client.post("/api/deductions/preview", json={"recipe_id": "themealdb:52002", "inventory": INVENTORY})
    assert r.status_code == 200
    lines = {l["display_name"]: l["status"] for l in r.json()["lines"]}
    assert lines["Thyme"] in ("skip_not_in_inventory", "skip_recipe_amount_unknown")


# ------------------------------------------------------------------ configuration
def test_recipe_sources_config():
    assert parse_recipe_sources(None) == [] and parse_recipe_sources(" ") == []
    assert parse_recipe_sources("TheMealDB, themealdb") == ["themealdb"]
    with pytest.raises(ValueError):
        parse_recipe_sources("spoonacular")


def test_default_app_registry_is_offline_sample_only():
    assert get_registry().provider_ids == ["seed"]


# ------------------------------------------------------------------ option (b): blocked publishers are link-only (Dec 3)
@pytest.mark.parametrize("source", ["https://www.recipetineats.com/chicken-x/", "https://skinnytaste.com/y/"])
def test_meal_from_a_blocked_publisher_hides_steps_only(source):
    r = meal_to_recipe({**MEALS["52001"], "strSource": source})
    assert r.steps == [] and r.source.instruction_display_allowed is False
    assert "doesn't permit reuse" in r.source.license_note and str(r.source.original_url) == source
    assert [i.display_name for i in r.ingredients] == [i.display_name for i in meal_to_recipe(MEALS["52001"]).ingredients]
    assert r.title == "Chicken and rice" and r.servings is None


@pytest.mark.parametrize("source", ["https://www.bbcgoodfood.com/recipes/x", None, "", "https://directoalpaladar.com/z"])
def test_other_meals_keep_their_steps(source):
    r = meal_to_recipe({**MEALS["52001"], "strSource": source})
    assert r.steps and r.source.instruction_display_allowed is True and "doesn't permit" not in r.source.license_note


def test_blocked_meal_still_matches_through_the_api():
    MEALS["52088"] = {**meal("52088", "Blocked chicken", [("Chicken", "400g"), ("Rice", "1 cup")]), "strSource": "https://www.pinchofyum.com/z"}
    FILTERS["chicken"].append("52088")
    try:
        registry = RecipeRegistry([SeedProvider(), provider(FakeAPI())])
        app.dependency_overrides[get_registry] = lambda: registry
        client = TestClient(app)
        body = client.post("/api/recipes/match", json={"inventory": INVENTORY, "assume_staples": True}).json()
        assert any(m["recipe_id"] == "themealdb:52088" for m in body["matches"])
        full = client.get("/api/recipes/themealdb:52088/full").json()
        assert full["steps"] == [] and full["source"]["instruction_display_allowed"] is False
    finally:
        app.dependency_overrides.clear()
        del MEALS["52088"]
        FILTERS["chicken"].remove("52088")
