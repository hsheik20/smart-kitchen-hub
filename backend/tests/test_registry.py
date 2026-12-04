"""M4.1a (SKH-10a, ADR-040): every recipe endpoint goes through the provider registry.

Namespaced ids, legacy bare ids, unchanged ordering, attribution with unknowns left empty, and a
failing provider that never breaks the others. All providers here are local; nothing uses the network.
"""
import socket

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.data import RECIPES
from app.matching import match_recipes
from app.models import MatchRequest, RecipeSource, SourceStatus
from app.providers import RecipeRegistry, SeedProvider, parse_recipe_id

SEED_IDS = ["seed:chicken-rice-bowl", "seed:sheet-pan-chicken", "seed:zucchini-rice", "seed:sweet-potato-skillet"]
INV = [{"id": "a", "display_name": "chicken breast", "quantity": {"amount": "500", "unit": "g", "accuracy": "exact"}},
       {"id": "b", "display_name": "zucchini", "quantity": {"amount": "3", "unit": "each", "accuracy": "exact"}}]


class BrokenProvider:
    """Fails on everything, with an internal message that must never reach the user."""
    id = "broken"
    name = "Broken test source"

    def status(self):
        return SourceStatus(provider=self.id, name=self.name, state="ok", message="looks fine")

    def candidates(self, ingredient_ids):
        raise RuntimeError("secret-internal-boom")

    def get(self, local_id):
        raise TimeoutError("secret-internal-boom")


class WrongNamespaceProvider:
    id = "other"
    name = "Other test source"

    def status(self):
        return SourceStatus(provider=self.id, name=self.name, state="ok", message="ok")

    def candidates(self, ingredient_ids):
        return [SeedProvider().get("chicken-rice-bowl")]   # claims a seed id: must be ignored

    def get(self, local_id):
        return None


@pytest.fixture
def client():
    app = main_module.app        # other test modules reload app.main; always use the current one
    yield TestClient(app)
    app.dependency_overrides.clear()


def with_registry(client, *providers):
    client.app.dependency_overrides[main_module.get_registry] = lambda: RecipeRegistry(list(providers))


# ------------------------------------------------------------------ ids
def test_ids_are_parsed_and_bare_ids_are_legacy_seed():
    assert parse_recipe_id("seed:chicken-rice-bowl") == ("seed", "chicken-rice-bowl")
    assert parse_recipe_id("themealdb:52772") == ("themealdb", "52772")
    assert parse_recipe_id("chicken-rice-bowl") == ("seed", "chicken-rice-bowl")
    for bad in ["", "../etc/passwd", "seed:", ":x", "a:b:c", "Seed:x", "seed:x y", "x" * 200]:
        assert parse_recipe_id(bad) is None, bad


def test_every_recipe_endpoint_returns_namespaced_ids(client):
    assert [m["recipe_id"] for m in client.post("/api/recipes/match", json={"inventory": INV}).json()["matches"]][:1] == ["seed:chicken-rice-bowl"]
    assert sorted(r["id"] for r in client.get("/api/recipes").json()) == sorted(SEED_IDS)
    full = client.get("/api/recipes/seed:zucchini-rice/full").json()
    assert full["id"] == "seed:zucchini-rice" and full["source"]["provider"] == "seed" and full["source"]["provider_recipe_id"] == "zucchini-rice"
    assert client.get("/api/recipes/seed:zucchini-rice").json()["id"] == "seed:zucchini-rice"
    assert client.post("/api/deductions/preview", json={"recipe_id": "seed:chicken-rice-bowl", "inventory": INV}).json()["recipe_id"] == "seed:chicken-rice-bowl"
    applied = client.post("/api/deductions/apply", json={"recipe_id": "seed:chicken-rice-bowl", "inventory": INV, "include": ["chicken"]}).json()
    assert applied["batch"]["recipe_id"] == "seed:chicken-rice-bowl" and applied["applied"] == ["boneless chicken breast"]


def test_legacy_bare_ids_still_work_everywhere(client):
    assert client.get("/api/recipes/chicken-rice-bowl/full").json()["id"] == "seed:chicken-rice-bowl"
    assert client.get("/api/recipes/chicken-rice-bowl").status_code == 200
    assert client.post("/api/deductions/preview", json={"recipe_id": "chicken-rice-bowl", "inventory": INV}).status_code == 200
    r = client.post("/api/deductions/apply", json={"recipe_id": "chicken-rice-bowl", "inventory": INV, "include": ["chicken"]})
    assert r.status_code == 200 and r.json()["batch"]["recipe_id"] == "seed:chicken-rice-bowl"
    old_batch = {**r.json()["batch"], "recipe_id": "chicken-rice-bowl"}     # undo record saved before M4.1a
    undo = client.post("/api/deductions/undo", json={"batch": old_batch, "inventory": r.json()["inventory"]})
    assert undo.status_code == 200 and undo.json()["restored"] == ["boneless chicken breast"]


def test_url_encoded_and_malformed_ids(client):
    assert client.get("/api/recipes/seed%3Achicken-rice-bowl/full").status_code == 200
    for bad in ["nope:chicken-rice-bowl", "seed:does-not-exist", "seed%3A", "..%2F..%2Fetc"]:
        assert client.get(f"/api/recipes/{bad}/full").status_code == 404, bad
    assert client.post("/api/deductions/preview", json={"recipe_id": "nope:x", "inventory": []}).status_code == 404


# ------------------------------------------------------------------ behaviour unchanged
@pytest.mark.parametrize("inventory", [[], INV, [{"display_name": n} for n in ["rice", "zucchini", "garlic", "oil", "salt"]]])
def test_ordering_and_scores_are_unchanged(client, inventory):
    body = client.post("/api/recipes/match", json={"inventory": inventory, "servings": 2}).json()
    direct = match_recipes(RECIPES, MatchRequest.model_validate({"inventory": inventory, "servings": 2}))   # pre-registry path
    assert [m["title"] for m in body["matches"]] == [m.title for m in direct.matches]
    assert [m["match_pct"] for m in body["matches"]] == [m.match_pct for m in direct.matches]
    assert [m["recipe_id"] for m in body["matches"]] == [f"seed:{m.recipe_id}" for m in direct.matches]


def test_works_with_all_network_access_blocked(client, monkeypatch):
    def no_network(*a, **k):
        raise OSError("network blocked by test")
    monkeypatch.setattr(socket.socket, "connect", no_network)
    body = client.post("/api/recipes/match", json={"inventory": INV}).json()
    assert len(body["matches"]) == 4 and body["sources"][0]["state"] == "ok"
    assert client.get("/api/recipes/seed:chicken-rice-bowl/full").status_code == 200


# ------------------------------------------------------------------ failing providers
def test_a_failing_provider_never_breaks_the_others(client):
    with_registry(client, SeedProvider(), BrokenProvider())
    r = client.post("/api/recipes/match", json={"inventory": INV})
    assert r.status_code == 200 and len(r.json()["matches"]) == 4
    sources = {s["provider"]: s for s in r.json()["sources"]}
    assert sources["seed"]["state"] == "ok" and sources["seed"]["recipe_count"] == 4
    assert sources["broken"]["state"] == "unavailable" and sources["broken"]["recipe_count"] is None
    assert "secret-internal-boom" not in r.text
    detail = client.get("/api/recipes/broken:123/full")
    assert detail.status_code == 503 and "unavailable" in detail.json()["detail"] and "secret" not in detail.text
    assert client.get("/api/recipes/seed:chicken-rice-bowl/full").status_code == 200
    assert {s["provider"] for s in client.get("/api/providers").json()} == {"seed", "broken"}


def test_recipes_claiming_another_providers_namespace_are_ignored(client):
    with_registry(client, SeedProvider(), WrongNamespaceProvider())
    body = client.post("/api/recipes/match", json={"inventory": []}).json()
    assert sorted(m["recipe_id"] for m in body["matches"]) == sorted(SEED_IDS)
    assert {s["provider"]: s["recipe_count"] for s in body["sources"]} == {"seed": 4, "other": 0}


def test_duplicate_provider_ids_are_rejected():
    with pytest.raises(ValueError):
        RecipeRegistry([SeedProvider(), SeedProvider()])


def test_source_label_is_the_same_in_status_and_attribution(client):
    status = client.get("/api/providers").json()[0]["name"]
    assert status == client.get("/api/recipes/seed:chicken-rice-bowl/full").json()["source"]["name"] == "Smart Kitchen Hub sample recipes"


def test_providers_endpoint_reports_seed(client):
    assert client.get("/api/providers").json() == [
        {"provider": "seed", "name": "Smart Kitchen Hub sample recipes", "state": "ok", "recipe_count": 4,
         "message": "4 sample recipes, available offline"}]


# ------------------------------------------------------------------ attribution
def test_attribution_roles_are_separate_and_unknowns_stay_empty(client):
    src = client.get("/api/recipes/seed:zucchini-rice/full").json()["source"]
    assert src["creator"] == "Smart Kitchen Hub project (sample data)" and src["publisher"] is None
    assert src["name"] == "Smart Kitchen Hub sample recipes" and "author" not in src
    assert client.get("/api/recipes/seed:zucchini-rice").json()["author"] == src["creator"]   # legacy flat contract


def test_old_author_key_is_still_accepted_as_creator():
    old = RecipeSource.model_validate({"provider": "seed", "name": "x", "author": "Someone", "instruction_display_allowed": True})
    assert old.creator == "Someone" and old.publisher is None and "author" not in old.model_dump()
    new = RecipeSource.model_validate({"provider": "seed", "name": "x", "creator": "Someone", "instruction_display_allowed": True})
    assert new.creator == "Someone"
