"""Tiny Plates provider and source policy (M4.3b, ADR-042). No network: httpx.MockTransport only.

Fixtures are synthetic, shaped like the published OpenAPI schema (api.tinyplates.dev/openapi.json,
checked Dec 3, 2026): /pantry returns full recipe objects plus coverage; ingredient lines carry a
canonical English `name`, the source's `original` line and a {value, max, unit} quantity.
The recipe text below is invented for the tests; it is not copied from any publisher.
"""
from __future__ import annotations

import json
import logging
import time
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import parse_recipe_sources
from app.main import app, get_registry
from app.matching import match_recipes
from app.models import MatchRequest, Quantity, Recipe, RecipeIngredient, RecipeSource
from app.providers import RecipeRegistry, SeedProvider, SourceUnavailable, TinyPlatesProvider
from app.providers import tinyplates as tp
from app.providers.registry import source_key
from app.providers.source_policy import SourcePolicy, SourceRecord, domain_of
from app.providers.tinyplates_parse import parse_quantity, to_recipe

POLICY = SourcePolicy.load()
KEY = "rd_test_key_not_real_000000000000"
DAP = "https://www.directoalpaladar.com/recetas-de-carnes-y-aves/"


def line(name, value=None, unit=None, top=None, original=None, optional=False):
    q = {} if value is None else {"value": value, **({"unit": unit} if unit else {}), **({"max": top} if top else {})}
    return {"name": name, "display": original or name, "original": original or name, "optional": optional,
            **({"quantity": q} if q else {})}


def recipe(rid, title, lines, url=None, language="es", **extra):
    r = {"id": rid, "title": title, "url": url or f"{DAP}{rid}", "language": language,
         "author": {"name": "Autora de prueba"},
         "servings": {"quantity": 4, "original": "4 raciones"},
         "times": {"prep": {"seconds": 600}, "cook": {"seconds": 1500}, "total": {"seconds": 2100}},
         "ingredients": lines,
         "instructions": [{"step": 1, "text": "Cortamos el **pollo** en dados.", "duration": {"seconds": 300}},
                          {"step": 2, "text": "Salteamos *todo* junto."}],
         "media": [{"role": "hero", "type": "image", "url": "https://img.example.com/photo.jpg"}],
         "rating": {"value": 4.5, "best": 5, "count": 12},
         "courses": ["dinner", "main-course"], "cuisines": ["spanish"],
         "coverage": 0.8, "matchedIngredients": [], "missingIngredients": [], "assumedIngredients": []}
    r.update(extra)
    return r


POLLO = recipe("pollo-arroz", "Arroz con pollo", [
    line("chicken breast", 500, "g", original="500 g de pechuga de pollo"),
    line("rice", 2, "dl", original="2 dl de arroz"),
    line("onion", 1, original="1 cebolla"),
    line("garlic", 2, "clove", top=3, original="2-3 dientes de ajo"),
    line("annatto", 1, "pinch", original="1 pizca de achiote"),   # not in the catalog
    line("salt", original="sal"),
])
SOLO_ARROZ = recipe("arroz-blanco", "Arroz blanco", [line("rice", 200, "g"), line("water", 4, "dl")],
                    courses=["side-dish"])
SKINNY = recipe("blocked-1", "Blocked dish", [line("chicken", 1)], url="https://www.skinnytaste.com/x/")
UNKNOWN = recipe("unknown-1", "Unknown site dish", [line("chicken", 1)], url="https://www.onceuponachef.com/y/")
POSTRE = recipe("flan", "Flan", [line("egg", 4), line("milk", 5, "dl"), line("sugar", 100, "g")], courses=["dessert"])


class FakeTP:
    def __init__(self, recipes=None, status=200, fail=False, delay=0.0, retry_after=None):
        self.recipes = recipes if recipes is not None else [SOLO_ARROZ, POLLO, SKINNY, UNKNOWN, POSTRE]
        self.status, self.fail, self.delay, self.retry_after = status, fail, delay, retry_after
        self.calls: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise httpx.ConnectError("offline", request=request)
        assert request.url.host == "api.tinyplates.dev"
        if self.status != 200:
            headers = {"retry-after": str(self.retry_after)} if self.retry_after else {}
            return httpx.Response(self.status, headers=headers, json={"error": {"code": "daily_limit_reached"}})
        if request.url.path == "/pantry":
            return httpx.Response(200, json={"recipes": self.recipes, "pagination": {"total": len(self.recipes)}})
        if request.url.path.startswith("/recipes/"):
            rid = request.url.path.rsplit("/", 1)[-1]
            found = next((r for r in self.recipes if r["id"] == rid), None)
            return httpx.Response(200, json={"recipe": found}) if found else httpx.Response(404, json={"error": {"code": "not_found"}})
        return httpx.Response(404)


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


def provider(api: FakeTP, clock=None, quota=None, key=KEY) -> TinyPlatesProvider:
    client = httpx.Client(base_url=tp.BASE_URL, transport=httpx.MockTransport(api.handler))
    return TinyPlatesProvider(api_key=key, policy=POLICY, client=client, clock=clock or time.monotonic, quota=quota)


# ------------------------------------------------------------------ source policy
def test_policy_allows_only_reviewed_domains():
    rec = POLICY.record_for(DAP + "x")
    assert rec is not None and rec.license == "CC BY-NC 3.0 ES" and rec.language == "es"
    assert "nofollow" in rec.conditions and rec.evidence_url.startswith("https://")
    assert POLICY.record_for("https://www.skinnytaste.com/a/") is None and POLICY.is_blocked("https://skinnytaste.com/a")
    assert POLICY.record_for("https://www.onceuponachef.com/a/") is None              # unknown = not shown
    assert POLICY.record_for("https://evil.directoalpaladar.com.example.org/") is None
    assert POLICY.record_for("https://sub.directoalpaladar.com/x") is None             # no subdomain inheritance
    assert POLICY.record_for("javascript:alert(1)") is None and POLICY.record_for(None) is None
    assert POLICY.allowed_domains == ["directoalpaladar.com"] and POLICY.allowed_languages == ["es"]
    for blocked in ("recipetineats.com", "pinchofyum.com", "emmikochteinfach.de", "thewoksoflife.com", "kingarthurbaking.com"):
        assert POLICY.is_blocked(f"https://www.{blocked}/r") and POLICY.record_for(f"https://{blocked}/r") is None


def test_policy_rejects_allow_records_without_evidence(tmp_path):
    with pytest.raises(ValueError):
        SourcePolicy([SourceRecord(domain="example.com", status="allow", license="CC BY")])
    with pytest.raises(ValueError):
        SourcePolicy([SourceRecord(domain="a.com", status="block"), SourceRecord(domain="a.com", status="block")])
    p = tmp_path / "policy.json"
    p.write_text(json.dumps({"sources": [{"domain": "a.com", "status": "block", "reason": "test"}]}))
    assert SourcePolicy.load(p).allowed_domains == []


def test_domain_of():
    assert domain_of("https://WWW.Example.com/x") == "example.com"
    assert domain_of("ftp://example.com") is None and domain_of("") is None


# ------------------------------------------------------------------ quantities: numbers never change
@pytest.mark.parametrize("q, amount, unit, text", [
    ({"value": 500, "unit": "g"}, "500", "g", "500 g"),
    ({"value": 2, "unit": "dl"}, "200", "ml", "2 dl"),          # exact: 1 dl = 100 ml
    ({"value": 5, "unit": "cl"}, "50", "ml", "5 cl"),           # exact: 1 cl = 10 ml
    ({"value": 1.5, "unit": "teaspoons"}, "1.5", "tsp", "1.5 teaspoons"),
    ({"value": 2, "unit": "tablespoon"}, "2", "tbsp", "2 tablespoon"),
    ({"value": 3}, "3", "each", "3"),
    ({"value": 0.25, "unit": "cup"}, "0.25", "cup", "0.25 cup"),
])
def test_parse_quantity_keeps_numbers_exact(q, amount, unit, text):
    out = parse_quantity(q)
    assert (out.amount, out.unit, out.accuracy.value, out.display_text) == (Decimal(amount), unit, "exact", text)


@pytest.mark.parametrize("q, text", [
    ({"value": 2, "max": 3, "unit": "clove"}, "2–3 clove"),     # a range is not one amount
    ({"value": 1, "unit": "pinch"}, "1 pinch"), ({"value": 1, "unit": "head"}, "1 head"),
    ({"value": 2, "unit": "sprig"}, "2 sprig"), ({"value": 0, "unit": "g"}, "0 g"),
    ({"value": 5000000, "unit": "kg"}, "5000000 kg"),
    ({}, None), (None, None), ({"value": True, "unit": "g"}, None), ({"value": "abc", "unit": "g"}, None),
])
def test_parse_quantity_never_guesses(q, text):
    out = parse_quantity(q)
    assert out.amount is None and out.unit is None and out.accuracy.value == "unknown" and out.display_text == text


# ------------------------------------------------------------------ recipe mapping
def test_allowlisted_recipe_maps_with_full_attribution_and_no_images():
    r = to_recipe(POLLO, POLICY)
    assert r.id == "tinyplates:pollo-arroz" and r.language == "es" and r.servings == 4
    assert (r.prep_minutes, r.cook_minutes, r.total_minutes) == (10, 25, 35)
    s = r.source
    assert (s.provider, s.name, s.creator, s.publisher) == ("tinyplates", "Tiny Plates", "Autora de prueba",
                                                             "Directo al Paladar (Webedia España)")
    assert str(s.original_url) == DAP + "pollo-arroz" and s.url is None
    assert s.license == "CC BY-NC 3.0 ES" and str(s.license_url).startswith("https://creativecommons.org/licenses/by-nc/3.0/es")
    assert "Non-commercial" in s.license_note and s.instruction_display_allowed and not s.is_sample_data
    assert "img.example.com" not in r.model_dump_json()                                 # images never carried
    by = {i.display_name: i for i in r.ingredients}
    assert by["chicken breast"].ingredient_id == "chicken" and by["chicken breast"].original_text == "500 g de pechuga de pollo"
    assert (by["rice"].quantity.amount, by["rice"].quantity.unit, by["rice"].quantity.display_text) == (Decimal(200), "ml", "2 dl")
    assert by["garlic"].quantity.amount is None and by["garlic"].quantity.display_text == "2–3 clove"
    assert by["annatto"].ingredient_id is None                                          # can't check
    assert by["salt"].quantity.accuracy.value == "unknown"
    assert [st.text for st in r.steps] == ["Cortamos el pollo en dados.", "Salteamos todo junto."]
    assert r.steps[0].timer_seconds == 300 and r.steps[1].timer_seconds is None
    assert r.rating.value == 4.5 and r.rating.scale_max == 5 and r.rating.provider == "directoalpaladar.com via Tiny Plates"
    assert r.tags == ["dinner", "main-course", "spanish"]


def test_rating_without_a_scale_is_left_out_and_odd_servings_unknown():
    r = to_recipe({**POLLO, "rating": {"value": 4.5, "count": 3}, "servings": {"quantity": 4, "max": 6, "original": "4-6"}}, POLICY)
    assert r.rating is None and r.servings is None


@pytest.mark.parametrize("obj", [SKINNY, UNKNOWN, {**POLLO, "url": "javascript:x"}, {**POLLO, "url": None}])
def test_non_allowlisted_recipes_are_not_shown(obj):
    assert to_recipe(obj, POLICY) is None


@pytest.mark.parametrize("bad", [{"id": "../x"}, {"title": ""}, {"language": "en"}, {"instructions": []},
                                 {"ingredients": []}])
def test_untrustworthy_recipes_raise(bad):
    with pytest.raises(ValueError):
        to_recipe({**POLLO, **bad}, POLICY)


def test_duplicate_catalog_lines_stay_unlinked():
    r = to_recipe(recipe("dup", "Dup", [line("onion", 1), line("red onion", 1)]), POLICY)
    assert [(i.display_name, i.ingredient_id) for i in r.ingredients] == [("onion", "onion"), ("red onion", None)]


# ------------------------------------------------------------------ provider
def test_pantry_request_is_authenticated_bounded_and_filtered(caplog):
    api = FakeTP()
    with caplog.at_level(logging.DEBUG):
        found = provider(api).candidates(["chicken", "rice", "onion", "salt", "oil"])
    req = api.calls[0]
    assert len(api.calls) == 1 and req.url.path == "/pantry"
    assert req.headers["authorization"] == f"Bearer {KEY}"
    assert req.url.params["language"] == "es" and req.url.params["limit"] == "50"
    assert req.url.params["ingredients"] == "chicken,onion,rice"                       # staples aren't sent
    ids = [r.id for r in found]
    assert "tinyplates:blocked-1" not in ids and "tinyplates:unknown-1" not in ids
    assert ids[0] == "tinyplates:pollo-arroz"                                           # uses 3 kitchen items
    assert "tinyplates:arroz-blanco" in ids and "tinyplates:flan" in ids               # simpler dishes kept
    assert KEY not in caplog.text


def test_results_are_capped(monkeypatch):
    monkeypatch.setattr(tp, "MAX_RESULTS", 1)
    assert len(provider(FakeTP()).candidates(["chicken", "rice"])) == 1


def test_search_and_recipe_cache():
    api = FakeTP()
    p = provider(api)
    first = p.candidates(["chicken", "rice"])
    assert p.candidates(["rice", "chicken"]) == first and len(api.calls) == 1
    assert p.get("pollo-arroz").title == "Arroz con pollo" and len(api.calls) == 1
    api.fail = True
    assert p.get("pollo-arroz") is not None                                            # offline, from cache


def test_get_fetches_live_and_applies_the_policy():
    api = FakeTP()
    p = provider(api)
    assert p.get("flan").title == "Flan"
    assert p.get("blocked-1") is None and p.get("nope") is None
    assert all(c.headers["authorization"] == f"Bearer {KEY}" for c in api.calls)
    n = len(api.calls)
    assert p.get("../etc") is None and p.get("") is None and len(api.calls) == n


def test_no_key_means_off_and_no_calls():
    api = FakeTP()
    p = provider(api, key="")
    assert p.status().state == "off" and p.candidates(["chicken"]) == [] and api.calls == []


def test_empty_kitchen_makes_no_call():
    api = FakeTP()
    assert provider(api).candidates([]) == [] and provider(api).candidates(["salt", "water"]) == [] and api.calls == []


def test_offline_cools_down_without_more_calls():
    api, clock = FakeTP(fail=True), Clock()
    p = provider(api, clock)
    with pytest.raises(SourceUnavailable):
        p.candidates(["chicken"])
    assert p.status().state == "unavailable"
    with pytest.raises(SourceUnavailable):
        p.candidates(["rice"])
    assert len(api.calls) == 1
    clock.now += tp.COOLDOWN_S + 1
    api.fail = False
    assert p.status().state == "ok" and p.candidates(["chicken"])


def test_rate_limit_honours_retry_after():
    api, clock = FakeTP(status=429, retry_after=3600), Clock()
    p = provider(api, clock)
    with pytest.raises(SourceUnavailable):
        p.candidates(["chicken"])
    st = p.status()
    assert st.state == "unavailable" and "limit" in st.message
    clock.now += 120                                     # past the normal cool-down, still inside Retry-After
    assert p.status().state == "unavailable"
    clock.now += 3600
    assert p.status().state == "ok"


def test_local_quota_stops_before_the_free_plan_limit():
    wall = Clock(now=86400 * 100 + 3600)                 # 01:00 UTC
    quota = tp.QuotaTracker(daily=2, weekly=5, now=wall)
    api = FakeTP()
    p = provider(api, quota=quota)
    p.candidates(["chicken"])
    p.candidates(["rice"])
    assert len(api.calls) == 2 and p.status().state == "unavailable" and "limit" in p.status().message
    with pytest.raises(SourceUnavailable):
        p.candidates(["egg"])
    assert len(api.calls) == 2
    wall.now += 86400                                    # next UTC day
    assert quota.available() and quota.used_week() == 2


def test_quota_week_window():
    wall = Clock(now=86400 * 100)
    q = tp.QuotaTracker(daily=100, weekly=3, now=wall)
    for _ in range(3):
        q.record()
        wall.now += 86400
    assert not q.available()
    wall.now += 6 * 86400
    assert q.available()


def test_http_errors_and_bad_json_are_unavailable():
    for handler in (lambda r: httpx.Response(500), lambda r: httpx.Response(200, text="<html>")):
        p = TinyPlatesProvider(api_key=KEY, policy=POLICY,
                               client=httpx.Client(base_url=tp.BASE_URL, transport=httpx.MockTransport(handler)))
        with pytest.raises(SourceUnavailable):
            p.candidates(["chicken"])


def test_malformed_recipes_are_skipped():
    api = FakeTP(recipes=[{"id": "x"}, "nonsense", {**POLLO, "instructions": []}, POLLO])
    assert [r.id for r in provider(api).candidates(["chicken"])] == ["tinyplates:pollo-arroz"]


# ------------------------------------------------------------------ registry: duplicates across providers
def _mk(provider_id, local, url):
    src = RecipeSource(provider=provider_id, name=provider_id, instruction_display_allowed=True, original_url=url)
    return Recipe(id=f"{provider_id}:{local}", title=local, source=src,
                  ingredients=[RecipeIngredient(ingredient_id="rice", display_name="rice", quantity=Quantity.unknown())], steps=[])


class _Static:
    def __init__(self, pid, recipes):
        self.id, self.name, self._r = pid, pid, recipes

    def candidates(self, ids):
        return self._r

    def get(self, local):
        return None

    def status(self):
        from app.models import SourceStatus
        return SourceStatus(provider=self.id, name=self.name, state="ok", message="")


def test_same_original_recipe_from_two_providers_is_listed_once():
    a = _Static("themealdb", [_mk("themealdb", "1", "https://www.Example.com/r/paella/")])
    b = _Static("tinyplates", [_mk("tinyplates", "x", "https://example.com/r/paella"), _mk("tinyplates", "y", "https://example.com/r/other")])
    recipes, statuses = RecipeRegistry([a, b]).candidates(["rice"])
    assert [r.id for r in recipes] == ["themealdb:1", "tinyplates:y"]
    assert {s.provider: s.recipe_count for s in statuses} == {"themealdb": 1, "tinyplates": 1}
    assert source_key(_mk("t", "z", None)) is None


# ------------------------------------------------------------------ ranking: substantial dishes first
def test_dishes_using_more_kitchen_items_rank_first_without_excluding_simple_ones():
    inv = [{"id": i, "ingredient_id": i, "display_name": i, "availability": "available",
            "quantity": {"amount": None, "unit": None, "accuracy": "unknown"}, "low_stock_threshold": None}
           for i in ("chicken", "rice", "onion", "garlic")]
    recipes = [to_recipe(SOLO_ARROZ, POLICY), to_recipe(POLLO, POLICY)]
    res = match_recipes(recipes, MatchRequest(inventory=inv, assume_staples=True))
    order = [m.recipe_id for m in res.matches]
    assert order.index("tinyplates:pollo-arroz") < order.index("tinyplates:arroz-blanco")   # both ready: substantial first
    without_garlic = [x for x in inv if x["id"] != "garlic"]
    res2 = match_recipes(recipes, MatchRequest(inventory=without_garlic, assume_staples=True))
    assert [m.recipe_id for m in res2.matches][0] == "tinyplates:arroz-blanco"           # cookable now beats missing garlic
    solo = next(m for m in res.matches if m.recipe_id == "tinyplates:arroz-blanco")
    assert solo.kitchen_uses == 1 and any("Uses only 1" in r for r in solo.rank_reasons)


# ------------------------------------------------------------------ through the API
INVENTORY = [{"id": i, "ingredient_id": i, "display_name": i, "availability": "available",
              "quantity": {"amount": "500", "unit": "g", "accuracy": "exact"} if i == "chicken" else
                          {"amount": None, "unit": None, "accuracy": "unknown"}, "low_stock_threshold": None}
             for i in ("chicken", "rice", "onion")]


@pytest.fixture
def client_with(request):
    api = request.param
    registry = RecipeRegistry([SeedProvider(), provider(api)])
    app.dependency_overrides[get_registry] = lambda: registry
    yield TestClient(app), api
    app.dependency_overrides.clear()


@pytest.mark.parametrize("client_with", [FakeTP()], indirect=True)
def test_match_and_full_recipe_through_the_api(client_with):
    client, _ = client_with
    body = client.post("/api/recipes/match", json={"inventory": INVENTORY, "assume_staples": True}).json()
    sources = {s["provider"]: s for s in body["sources"]}
    assert sources["tinyplates"]["state"] == "ok" and sources["tinyplates"]["recipe_count"] == 3
    m = {x["recipe_id"]: x for x in body["matches"]}
    pollo = m["tinyplates:pollo-arroz"]
    assert pollo["source_name"] == "Tiny Plates" and pollo["servings"] == 4 and "annatto" in pollo["cant_check"]
    checks = {c["display_name"]: c["status"] for c in pollo["checks"]}
    assert checks["chicken breast"] == "have_enough"                    # 500 g needed (×scale) vs 500 g
    full = client.get("/api/recipes/tinyplates%3Apollo-arroz/full").json()
    assert full["source"]["license"] == "CC BY-NC 3.0 ES" and full["language"] == "es"
    assert full["ingredients"][0]["original_text"] == "500 g de pechuga de pollo"
    assert client.get("/api/recipes/tinyplates%3Ablocked-1/full").status_code == 404


@pytest.mark.parametrize("client_with", [FakeTP(fail=True)], indirect=True)
def test_offline_keeps_the_sample_recipes(client_with):
    client, _ = client_with
    body = client.post("/api/recipes/match", json={"inventory": INVENTORY, "assume_staples": True}).json()
    sources = {s["provider"]: s for s in body["sources"]}
    assert sources["tinyplates"]["state"] == "unavailable" and sources["seed"]["state"] == "ok"
    assert len(body["matches"]) == 4


def test_config_knows_tinyplates_and_default_stays_offline():
    assert parse_recipe_sources("themealdb,tinyplates") == ["themealdb", "tinyplates"]
    assert get_registry().provider_ids == ["seed"]


# ------------------------------------------------------------------ roundups and special equipment (Dec 3)
from app.providers.tinyplates_parse import is_roundup, special_equipment  # noqa: E402

# Title shapes seen in live results on Dec 3 (short titles only; no recipe content).
ROUNDUPS = ["Las 51 mejores recetas sin huevo (pero que parece que lo llevan)", "Las 16 mejores recetas de la cocina aragonesa",
            "Quemullars: tres recetas de los típicos bollos mallorquines", "17 recetas de pollo con Thermomix para hacer",
            "15 recetas real food para las que no necesitas comprar ningún libro", "Recetas para niños: 85 platos fáciles, sanos y sencillos",
            "Gambas, gulas, conejo, pollo… Las 13 mejores recetas al ajillo", "Seis tapas clásicas con patata para un picoteo",
            "The 12 best recipes for weeknights", "10 easy dinner ideas"]
SINGLE = ["La mejor receta de nuggets de pollo caseros", "Cómo hacer bagels caseros en freidora de aire con solo dos ingredientes",
          "Tortilla de patatas: receta con Thermomix", "Receta de huevos rellenos de guacamole para el aperitivo",
          "Sopa de espárragos verdes, un plato saludable", "Alitas en adobo de chile chipotle. Receta mexicana", "Arroz con pollo"]


@pytest.mark.parametrize("title", ROUNDUPS)
def test_roundup_pages_are_detected(title):
    assert is_roundup(title)


@pytest.mark.parametrize("title", SINGLE)
def test_single_recipes_are_not_roundups(title):
    assert not is_roundup(title)


def test_roundup_pages_are_left_out_of_results():
    api = FakeTP(recipes=[recipe("lista", "Las 16 mejores recetas de pollo", [line("chicken", 1)]), POLLO])
    assert [r.id for r in provider(api).candidates(["chicken"])] == ["tinyplates:pollo-arroz"]


def test_special_equipment_from_equipment_list_and_title():
    assert special_equipment({"title": "Arroz", "equipment": ["bowl", "thermomix", "varoma container"]}) == ["Thermomix"]
    assert special_equipment({"title": "Empanadillas en freidora de aire", "equipment": []}) == ["Air fryer"]
    assert special_equipment({"title": "Guiso", "equipment": ["pressure cooker", "oven", "skillet"]}) == ["Pressure cooker"]
    assert special_equipment({"title": "Pollo al horno", "equipment": ["oven", "food processor", "blender"]}) == []


def test_thermomix_recipes_are_labelled_and_ranked_after_standard_ones():
    thermo = recipe("thermo", "Pollo con arroz en Thermomix", POLLO["ingredients"], equipment=["thermomix"])
    standard = recipe("estandar", "Pollo con arroz al horno", [line("chicken", 400, "g"), line("rice", 200, "g")], equipment=["oven"])
    api = FakeTP(recipes=[thermo, standard])
    found = provider(api).candidates(["chicken", "rice", "onion"])
    assert [r.id for r in found] == ["tinyplates:estandar", "tinyplates:thermo"]       # standard fills slots first
    assert found[1].special_equipment == ["Thermomix"] and found[0].special_equipment == []
    inv = [{"id": i, "ingredient_id": i, "display_name": i, "availability": "available",
            "quantity": {"amount": None, "unit": None, "accuracy": "unknown"}, "low_stock_threshold": None}
           for i in ("chicken", "rice", "onion")]
    res = match_recipes(found, MatchRequest(inventory=inv, assume_staples=True))
    by = {m.recipe_id: m for m in res.matches}
    assert [m.recipe_id for m in res.matches] == ["tinyplates:estandar", "tinyplates:thermo"]
    assert by["tinyplates:thermo"].kitchen_uses > by["tinyplates:estandar"].kitchen_uses   # still ranked after
    assert any("Needs special equipment: Thermomix" in r for r in by["tinyplates:thermo"].rank_reasons)
