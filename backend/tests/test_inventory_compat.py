"""ADR-039: inventory saved before the M4.2 catalog expansion keeps working.

The fixture is shaped exactly like the browser's saved demo data (localStorage v2) and converted the
way `frontend/src/api.ts:toRecord` converts it. Several items now resolve to one ingredient:
"water" + "purified water", and "banana" + "bananas" (different units). Nothing may fail, be merged,
be dropped or be guessed.
"""
import json
from pathlib import Path

from fastapi.testclient import TestClient

from app import main

client = TestClient(main.app)
SAVED = json.loads((Path(__file__).parent / "fixtures" / "saved_state_pre_m42.json").read_text())
RECORD_KEYS = ("id", "ingredient_id", "display_name", "availability", "quantity", "low_stock_threshold")


def records(**overrides):
    """frontend toRecord(): browser-only fields stripped; optional per-id field overrides."""
    out = []
    for item in SAVED["inventory"]:
        rec = {k: item[k] for k in RECORD_KEYS}
        rec.update(overrides.get(item["display_name"], {}))
        out.append(rec)
    return out


def match(inv):
    r = client.post("/api/recipes/match", json={"inventory": inv})
    assert r.status_code == 200, r.text
    return r.json()


def test_old_saved_data_no_longer_breaks_recipe_matching():
    body = match(records())
    conflicts = {c["ingredient_id"]: c["display_names"] for c in body["inventory_conflicts"]}
    assert conflicts == {"banana": ["banana", "bananas"], "water": ["water", "purified water"]}
    assert body["unmapped_inventory"] == ["tofu"]                     # still kept and reported
    assert len(body["matches"]) == 4


def test_items_that_now_map_alone_are_simply_recognised():
    body = match(records())
    assert "orange" not in body["unmapped_inventory"]               # saved unmapped, now a catalog ingredient
    zucchini = [c for m in body["matches"] for c in m["checks"] if c["ingredient_id"] == "zucchini"]
    assert zucchini and all(c["status"] == "have_enough" or c["status"] == "have_insufficient" for c in zucchini)


def test_nothing_is_merged_dropped_or_rewritten_by_matching():
    inv = records()
    before = json.dumps(inv, sort_keys=True)
    match(inv)
    assert json.dumps(inv, sort_keys=True) == before
    r = client.post("/api/inventory/stock-status", json={"inventory": inv})
    assert r.status_code == 200 and len(r.json()) == len(inv)        # every saved item still reported


def test_conflicted_ingredient_counts_as_present_with_amount_not_compared():
    from app.data import RECIPES_BY_ID
    from app.inventory import resolve_inventory
    from app.matching import check_ingredient
    from app.models import InventoryRecord, RecipeIngredient
    resolved = resolve_inventory([InventoryRecord.model_validate(r) for r in records()])
    water = RecipeIngredient(ingredient_id="water", display_name="water", quantity=RECIPES_BY_ID["zucchini-rice"].ingredients[0].quantity)
    c = check_ingredient(water, resolved, None, assume_staples=False)
    assert c.status == "have_unknown_amount" and c.on_hand is None and c.shortfall is None
    out = resolve_inventory([InventoryRecord.model_validate(r) for r in records(**{
        "water": {"availability": "out"}, "purified water": {"availability": "out"}})])
    assert check_ingredient(water, out, None, assume_staples=False).status == "missing"


def test_deduction_preview_never_picks_one_of_several_items():
    r = client.post("/api/deductions/preview", json={"recipe_id": "zucchini-rice", "inventory": records()})
    assert r.status_code == 200
    assert {c["ingredient_id"] for c in r.json()["inventory_conflicts"]} == {"banana", "water"}
    zucchini = next(l for l in r.json()["lines"] if l["ingredient_id"] == "zucchini")
    assert zucchini["status"].startswith("will_deduct")              # unrelated lines unaffected


def test_grocery_transfer_into_a_conflicted_ingredient_asks_first():
    item = {"grocery_id": "g1", "ingredient_id": "banana", "display_name": "banana",
            "quantity": {"amount": "2", "unit": "each", "accuracy": "exact"}, "already_transferred": False}
    r = client.post("/api/grocery/transfer", json={"inventory": records(), "items": [item]})
    assert r.status_code == 422 and "Several items in My Kitchen count as banana" in r.json()["detail"]
    other = {**item, "grocery_id": "g2", "ingredient_id": "orange", "display_name": "orange"}
    ok = client.post("/api/grocery/transfer", json={"inventory": records(), "items": [other]})
    assert ok.status_code == 200 and ok.json()["lines"][0]["status"] == "added"   # 2 each + 2 each, compatible


def test_keep_separate_resolves_the_conflict_without_losing_the_item():
    inv = records(**{"purified water": {"link_to_catalog": False}, "bananas": {"link_to_catalog": False}})
    body = match(inv)
    assert body["inventory_conflicts"] == []
    assert body["unmapped_inventory"] == ["bananas", "purified water", "tofu"]   # kept, just not used for recipes


def test_keep_separate_with_an_ingredient_id_is_rejected():
    inv = records(**{"water": {"link_to_catalog": False}})                    # water has ingredient_id "water"
    assert client.post("/api/recipes/match", json={"inventory": inv}).status_code == 422


def test_combine_preview_refuses_unknown_and_incompatible_amounts():
    by_name = {i["display_name"]: i for i in SAVED["inventory"]}
    r = client.post("/api/quantities/combine", json={"pairs": [
        {"existing": by_name["water"]["quantity"], "incoming": by_name["purified water"]["quantity"]},   # unknown amount
        {"existing": by_name["banana"]["quantity"], "incoming": by_name["bananas"]["quantity"]},         # each vs g
    ]})
    assert r.status_code == 200 and [p["combinable"] for p in r.json()] == [False, False]
