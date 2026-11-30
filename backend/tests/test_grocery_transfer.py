"""UX-03: purchased grocery items → My Kitchen (ADR-034)."""
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.apply import apply_deduction, undo_deduction
from app.data import RECIPES, RECIPES_BY_ID
from app.main import app
from app.matching import match_recipes
from app.models import GroceryTransferRequest, InventoryRecord, MatchRequest, Quantity
from app.transfer import TransferInputError, plan_transfer

client = TestClient(app)
BOWL = RECIPES_BY_ID["chicken-rice-bowl"]   # 2 servings: chicken 300 g, rice 150 g, zucchini 1, oil 1 tbsp, salt to taste


def q(amount=None, unit=None, accuracy="exact"):
    if amount is None:
        return {"accuracy": "unknown"}
    return {"amount": amount, "unit": unit, "accuracy": accuracy}


def rec(rid, name, amount=None, unit=None, accuracy="exact", **kw):
    return InventoryRecord.model_validate({"id": rid, "display_name": name, "quantity": q(amount, unit, accuracy), **kw})


def item(gid, name, amount=None, unit=None, accuracy="exact", **kw):
    return {"grocery_id": gid, "display_name": name, "quantity": q(amount, unit, accuracy), **kw}


def plan(inventory, items, choices=None):
    return plan_transfer(GroceryTransferRequest.model_validate(
        {"inventory": [r.model_dump(mode="json") for r in inventory], "items": items, "choices": choices or {}}))


def by_name(records):
    return {r.display_name: r for r in records}


def check(records, ingredient_id):
    m = next(m for m in match_recipes(RECIPES, MatchRequest(inventory=records)).matches if m.recipe_id == BOWL.id)
    return next(c for c in m.checks if c.ingredient_id == ingredient_id), m


# ------------------------------------------------------------------ new / prepopulated
def test_new_item_takes_purchased_name_quantity_and_unit():
    res = plan([], [item("g1", "garlic", "6", "clove")])
    [line] = res.lines
    assert line.status == "new" and line.after == Quantity(amount=Decimal(6), unit="clove", accuracy="exact")
    [new] = res.inventory
    assert new.id == line.inventory_item_id and new.ingredient_id == "garlic" and new.availability == "available"


def test_alias_resolves_to_catalog_ingredient():
    res = plan([], [item("g1", "White Rice", "1", "kg")])
    assert res.inventory[0].ingredient_id == "rice" and res.inventory[0].display_name == "rice"


def test_unknown_purchased_amount_stays_unknown():
    res = plan([], [item("g1", "zucchini")])
    assert res.inventory[0].quantity.amount is None and res.inventory[0].quantity.accuracy == "unknown"


# ------------------------------------------------------------------ merging
def test_compatible_amounts_are_added_in_kitchen_unit_with_least_certain_accuracy():
    res = plan([rec("r", "rice", "100", "g", accuracy="estimated")], [item("g1", "rice", "0.5", "kg")])
    [line] = res.lines
    assert line.status == "added"
    assert res.inventory == [rec("r", "rice", "600", "g", accuracy="estimated")]   # one record, not two


def test_incompatible_units_are_never_converted_default_keeps_kitchen_amount():
    kitchen = [rec("r", "rice", "2", "cup")]
    res = plan(kitchen, [item("g1", "rice", "500", "g")])
    assert res.lines[0].status == "conflict" and "can't be combined" in res.lines[0].reason
    assert res.inventory[0].quantity == kitchen[0].quantity
    replaced = plan(kitchen, [item("g1", "rice", "500", "g")], {"g1": "replace"})
    assert replaced.inventory[0].quantity.unit == "g" and replaced.inventory[0].quantity.amount == Decimal(500)
    assert len(replaced.inventory) == 1


def test_unknown_purchase_onto_known_amount_is_a_choice_not_a_guess():
    res = plan([rec("c", "chicken", "200", "g")], [item("g1", "chicken")])
    assert res.lines[0].status == "conflict" and "unknown" in res.lines[0].reason
    assert res.inventory[0].quantity.amount == Decimal(200)


def test_used_up_item_is_restocked_with_purchased_amount():
    out = rec("z", "zucchini", availability="out")
    res = plan([out], [item("g1", "zucchini", "2", "each")])
    assert res.lines[0].status == "restock" and res.lines[0].before_availability == "out"
    assert res.inventory[0].availability == "available" and res.inventory[0].quantity.amount == Decimal(2)


def test_two_purchases_of_same_ingredient_make_one_record():
    res = plan([], [item("g1", "garlic", "3", "clove"), item("g2", "garlic cloves", "2", "clove")])
    assert [l.status for l in res.lines] == ["new", "added"]
    assert len(res.inventory) == 1 and res.inventory[0].quantity.amount == Decimal(5)


def test_unmapped_names_merge_by_cleaned_name():
    res = plan([rec("t", "Tofu", "1", "package")], [item("g1", "  tofu ", "2", "package")])
    assert res.lines[0].status == "added" and len(res.inventory) == 1 and res.inventory[0].quantity.amount == Decimal(3)


def test_other_records_order_and_threshold_preserved_inputs_unchanged():
    kitchen = [rec("o", "onion", "1", "each"),
               rec("r", "rice", "100", "g", low_stock_threshold={"amount": "200", "unit": "g", "accuracy": "exact"})]
    snapshot = [r.model_copy(deep=True) for r in kitchen]
    res = plan(kitchen, [item("g1", "rice", "100", "g")])
    assert [r.id for r in res.inventory] == ["o", "r"]
    assert res.inventory[0] == kitchen[0] and res.inventory[1].low_stock_threshold == kitchen[1].low_stock_threshold
    assert kitchen == snapshot


# ------------------------------------------------------------------ double counting
def test_already_transferred_items_are_skipped():
    kitchen = [rec("g", "garlic", "6", "clove")]
    res = plan(kitchen, [item("g1", "garlic", "6", "clove", already_transferred=True)])
    assert res.lines[0].status == "already_transferred" and res.lines[0].after is None
    assert res.inventory == kitchen


def test_repeating_a_transfer_does_not_double_count():
    first = plan([], [item("g1", "garlic", "6", "clove")])
    again = plan(first.inventory, [item("g1", "garlic", "6", "clove", already_transferred=True)])
    assert again.inventory == first.inventory and again.inventory[0].quantity.amount == Decimal(6)


def test_same_grocery_item_twice_in_one_request_is_rejected():
    with pytest.raises(TransferInputError):
        plan([], [item("g1", "garlic", "1", "clove"), item("g1", "garlic", "1", "clove")])


# ------------------------------------------------------------------ recipe availability
def test_transfer_updates_recipe_availability_present_vs_enough():
    kitchen = [rec("c", "chicken", "300", "g"), rec("r", "rice", "150", "g"), rec("o", "oil", "15", "ml")]
    assert check(kitchen, "zucchini")[0].status == "missing"
    res = plan(kitchen, [item("g1", "zucchini", "1", "each")])
    status, m = check(res.inventory, "zucchini")
    assert status.status == "have_enough" and "zucchini" not in m.missing

    unknown = plan(kitchen, [item("g1", "zucchini")])
    status, m = check(unknown.inventory, "zucchini")
    assert status.status == "have_unknown_amount"            # present, but not assumed to be enough
    assert "zucchini" in m.cannot_compare and "zucchini" not in m.missing


def test_too_little_purchased_is_a_shortage_not_enough():
    res = plan([], [item("g1", "chicken", "100", "g")])
    status, m = check(res.inventory, "chicken")
    assert status.status == "have_insufficient" and status.shortfall.amount == Decimal(200)


def test_transfer_then_cook_then_undo_round_trip():
    res = plan([], [item("g1", "chicken", "500", "g"), item("g2", "rice", "1", "kg"),
                    item("g3", "zucchini", "2", "each"), item("g4", "oil", "500", "ml")])
    applied = apply_deduction(BOWL, res.inventory, 2, ["chicken", "rice", "zucchini", "oil"])
    after = by_name(applied.inventory)
    assert after["chicken"].quantity.amount == Decimal(200) and after["rice"].quantity == Quantity(amount=Decimal("0.85"), unit="kg", accuracy="exact")
    assert after["zucchini"].quantity.amount == Decimal(1)
    restored, _ = undo_deduction(applied.batch, applied.inventory)
    assert restored == res.inventory


# ------------------------------------------------------------------ API
def test_endpoint_returns_plan_and_validates():
    body = {"inventory": [], "items": [item("g1", "garlic", "6", "clove")]}
    r = client.post("/api/grocery/transfer", json=body)
    assert r.status_code == 200 and r.json()["lines"][0]["status"] == "new"
    dup_inventory = {"inventory": [{"id": "a", "display_name": "rice"}, {"id": "b", "display_name": "white rice"}],
                     "items": [item("g1", "rice", "1", "kg")]}
    assert client.post("/api/grocery/transfer", json=dup_inventory).status_code == 422
    assert client.post("/api/grocery/transfer", json={"inventory": [], "items": [item("g1", "rice")],
                                                      "choices": {"nope": "keep"}}).status_code == 422
    assert client.post("/api/grocery/transfer", json={"inventory": [], "items": []}).status_code == 422
    bad_unit = {"inventory": [], "items": [item("g1", "rice", "1", "bucket")]}
    assert client.post("/api/grocery/transfer", json=bad_unit).status_code == 422
