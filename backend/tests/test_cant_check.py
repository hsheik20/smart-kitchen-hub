"""M4.2 (SKH-30, ADR-038): expanded catalog and the "can't check" state.

Recipes here are synthetic test fixtures built from a seed recipe's metadata; the four seed
recipes only use catalog ingredients, so unmapped lines are exercised with these.
"""
from app.catalog import BY_ID, INGREDIENTS, lookup_id
from app.data import RECIPES, RECIPES_BY_ID
from app.inventory import resolve_inventory
from app.matching import coverage_group, match_recipe, match_recipes
from app.models import InventoryRecord, MatchRequest, RecipeIngredient, RecipeMatch

BOWL = RECIPES_BY_ID["chicken-rice-bowl"]
QTY = BOWL.ingredients[0].quantity          # any valid quantity; amounts don't matter for presence


def inv(name, availability="available"):
    return InventoryRecord.model_validate({"display_name": name, "availability": availability, "quantity": {"accuracy": "unknown"}})


def recipe(rid, lines, minutes=30):
    """lines: (ingredient_id or None, display_name[, optional])."""
    ings = [RecipeIngredient(ingredient_id=l[0], display_name=l[1], quantity=QTY, optional=len(l) > 2 and l[2]) for l in lines]
    return BOWL.model_copy(update={"id": rid, "title": rid, "ingredients": ings, "total_minutes": minutes})


def run(r, records):
    return match_recipe(r, resolve_inventory(records))


def status(m, name):
    return next(c.status for c in m.checks if c.display_name == name)


# ------------------------------------------------------------------ catalog
def test_catalog_size_and_unique_ids():
    # ~30 since M4.2; 130 since SKH-37b (Dec 6, ADR-055); 142 since SKH-41 (Dec 13, ADR-058).
    assert 120 <= len(INGREDIENTS) <= 150 and len(BY_ID) == len(INGREDIENTS)


def test_requested_aliases_map():
    assert lookup_id("Orange") == "orange" and lookup_id("banana") == "banana"
    assert lookup_id("Purified Water") == "water" and lookup_id("purified  water") == "water"
    assert lookup_id("bottled water") == "water"


def test_plural_fallback_only_maps_exact_singulars():
    assert lookup_id("bananas") == "banana" and lookup_id("tomatoes") == "tomato" and lookup_id("bell peppers") == "bell-pepper"
    assert lookup_id("navel oranges") == "orange" and lookup_id("Apples") == "apple"
    # never fuzzy or partial: ambiguous, unknown, or "-ss" words stay unmapped
    for text in ["pepper", "tofu", "glass", "hummus", "tamarind paste", "orange juice", "s", ""]:
        assert lookup_id(text) is None, text


def test_staples_unchanged_so_nothing_new_is_assumed_on_hand():
    assert {i.id for i in INGREDIENTS if i.is_staple} == {"oil", "salt", "black-pepper", "water"}


def test_new_catalog_items_count_as_inventory_not_unmapped():
    resolved = resolve_inventory([inv("Orange"), inv("bananas"), inv("Purified Water"), inv("tofu")])
    assert set(resolved.by_ingredient_id) == {"orange", "banana", "water"} and resolved.unmapped_names == ["tofu"]


# ------------------------------------------------------------------ all mapped (unchanged behaviour)
def test_all_mapped_recipe_every_line_checkable():
    m = run(BOWL, [inv("chicken"), inv("rice")])
    assert m.required_count == m.checkable_count == 5 and m.cant_check == []
    assert m.match_pct == 40 and len(m.missing) == 3
    assert not any("Can't check" in r for r in m.rank_reasons)


def test_seed_recipes_are_fully_checkable_so_their_order_is_unchanged():
    resp = match_recipes(RECIPES, MatchRequest.model_validate({"inventory": [{"display_name": "zucchini", "quantity": {"accuracy": "unknown"}}]}))
    assert all(m.cant_check == [] and m.checkable_count == m.required_count for m in resp.matches)
    old_order = sorted(resp.matches, key=lambda m: (-m.match_pct, len(m.missing), len(m.shortages), m.total_minutes or 10**6, m.title))
    assert [m.recipe_id for m in resp.matches] == [m.recipe_id for m in old_order]


# ------------------------------------------------------------------ some unmapped
MIXED = recipe("mixed", [("chicken", "chicken breast"), ("rice", "white rice"), (None, "tamarind paste"), (None, "lemongrass")])


def test_unmapped_lines_are_cant_check_not_missing():
    m = run(MIXED, [inv("chicken breast")])
    assert status(m, "tamarind paste") == "cant_check" and status(m, "lemongrass") == "cant_check"
    assert m.missing == ["white rice"] and m.cant_check == ["tamarind paste", "lemongrass"]
    assert "tamarind paste" not in m.missing and "lemongrass" not in m.missing


def test_percentage_and_counts_use_checkable_lines_only():
    m = run(MIXED, [inv("chicken breast")])
    assert (m.required_count, m.checkable_count, m.match_pct) == (4, 2, 50)       # 1 of 2 checkable, not 1 of 4
    assert "Can't check 2 of 4 (not in the ingredient catalog): tamarind paste, lemongrass" in m.rank_reasons
    full = run(MIXED, [inv("chicken breast"), inv("rice")])
    assert full.match_pct == 100 and full.missing == []
    assert full.rank_reasons[0] == "All checkable ingredients on hand"            # not "all required"
    assert "Enough of every required ingredient" not in full.rank_reasons


def test_cant_check_lines_never_reach_grocery_or_shortage_lists():
    m = run(MIXED, [])
    assert m.missing == ["chicken breast", "white rice"] and m.shortages == [] and m.cannot_compare == []


def test_exact_name_inventory_item_makes_an_unmapped_line_checkable():
    m = run(MIXED, [inv("Tamarind  Paste")])
    assert status(m, "tamarind paste") == "have_unknown_amount" and m.cant_check == ["lemongrass"]
    assert (m.checkable_count, m.match_pct) == (3, 33)
    out = run(MIXED, [inv("tamarind paste", availability="out")])
    assert status(out, "tamarind paste") == "missing"                                  # known to be out → genuinely missing


def test_optional_unmapped_line_is_shown_but_not_counted():
    r = recipe("opt", [("rice", "rice"), (None, "fresh basil", True)])
    m = run(r, [inv("rice")])
    assert status(m, "fresh basil") == "cant_check"
    assert (m.required_count, m.checkable_count, m.match_pct, m.cant_check) == (1, 1, 100, [])


# ------------------------------------------------------------------ zero checkable
NONE_CHECKABLE = recipe("none-checkable", [(None, "tamarind paste"), (None, "lemongrass"), (None, "galangal")])


def test_zero_checkable_has_no_percentage_and_nothing_missing():
    m = run(NONE_CHECKABLE, [inv("chicken")])
    assert m.match_pct is None and m.checkable_count == 0 and m.required_count == 3
    assert m.missing == [] and len(m.cant_check) == 3
    assert m.rank_reasons[0].startswith("None of the required ingredients can be checked")
    assert not any(r.startswith("All") for r in m.rank_reasons)
    assert RecipeMatch.model_validate(m.model_dump()).model_dump(mode="json")["match_pct"] is None


# ------------------------------------------------------------------ ranking
def test_coverage_groups():
    assert [coverage_group(c, r) for c, r in [(5, 5), (2, 4), (1, 4), (0, 4), (0, 0)]] == [0, 0, 1, 2, 0]


def test_low_coverage_cannot_outrank_a_well_checked_recipe():
    well = recipe("well-checked", [("chicken", "chicken"), ("rice", "rice"), ("zucchini", "zucchini"), ("onion", "onion"), ("garlic", "garlic")])
    low = recipe("low-coverage", [("chicken", "chicken"), (None, "tamarind paste"), (None, "lemongrass"), (None, "galangal")])
    resp = match_recipes([NONE_CHECKABLE, low, well], MatchRequest.model_validate(
        {"inventory": [{"display_name": n, "quantity": {"accuracy": "unknown"}} for n in ["chicken", "rice", "zucchini", "onion"]]}))
    by_id = {m.recipe_id: m for m in resp.matches}
    assert (by_id["well-checked"].match_pct, by_id["low-coverage"].match_pct) == (80, 100)
    assert [m.recipe_id for m in resp.matches] == ["well-checked", "low-coverage", "none-checkable"]
    assert any(r.startswith("Only 1 of 4 required ingredients can be checked") for r in by_id["low-coverage"].rank_reasons)


def test_fewer_cant_check_lines_break_a_tie():
    a = recipe("a-two-unchecked", [("rice", "rice"), ("chicken", "chicken"), (None, "x1"), (None, "x2")])
    b = recipe("b-one-unchecked", [("rice", "rice"), ("chicken", "chicken"), (None, "x1")])
    resp = match_recipes([a, b], MatchRequest.model_validate(
        {"inventory": [{"display_name": n, "quantity": {"accuracy": "unknown"}} for n in ["rice", "chicken"]]}))
    assert [m.recipe_id for m in resp.matches] == ["b-one-unchecked", "a-two-unchecked"]


# ------------------------------------------------------------------ owner-approved demo line (Dec 3): optional basil
ZUCCHINI_RICE = RECIPES_BY_ID["zucchini-rice"]


def test_basil_is_an_optional_uncatalogued_garnish_with_no_invented_amount():
    basil = next(i for i in ZUCCHINI_RICE.ingredients if i.display_name == "fresh basil")
    # The sample recipe keeps this line deliberately unlinked (owner, Dec 3) even though basil joined the
    # catalog in SKH-37b (Dec 6), so the recipe still demonstrates "can't check".
    assert basil.ingredient_id is None and basil.optional is True and lookup_id("fresh basil") == "basil"
    assert basil.quantity.amount is None and basil.quantity.accuracy.value == "unknown"
    assert "torn basil if using" in ZUCCHINI_RICE.steps[-1].text


def test_optional_basil_changes_no_count_percentage_missing_or_grocery_line():
    without = recipe("same-without-basil", [(i.ingredient_id, i.display_name, i.optional)
                                            for i in ZUCCHINI_RICE.ingredients if i.display_name != "fresh basil"])
    for stock in ([], [inv("rice"), inv("zucchini")], [inv(n) for n in ["rice", "zucchini", "garlic", "oil", "salt"]]):
        a, b = run(ZUCCHINI_RICE, stock), run(without, stock)
        assert (a.match_pct, a.required_count, a.checkable_count, a.missing, a.shortages, a.cant_check) == \
               (b.match_pct, b.required_count, b.checkable_count, b.missing, b.shortages, b.cant_check)
        assert a.optional_cant_check == ["fresh basil"] and b.optional_cant_check == []
        assert status(a, "fresh basil") == "cant_check" and "fresh basil" not in a.missing


def test_seed_order_is_unchanged_by_the_basil_line():
    resp = match_recipes(RECIPES, MatchRequest.model_validate({"inventory": [{"display_name": "garlic", "quantity": {"accuracy": "unknown"}}]}))
    old_order = sorted(resp.matches, key=lambda m: (-m.match_pct, len(m.missing), len(m.shortages), m.total_minutes or 10**6, m.title))
    assert [m.recipe_id for m in resp.matches] == [m.recipe_id for m in old_order]


def test_basil_is_never_deducted_or_sent_to_grocery():
    from fastapi.testclient import TestClient
    from app import main
    client = TestClient(main.app)
    r = client.post("/api/deductions/preview", json={"recipe_id": "zucchini-rice", "inventory": []})
    basil = next(l for l in r.json()["lines"] if l["display_name"] == "fresh basil")
    assert basil["include"] is False and basil["status"] == "skip_not_in_inventory"
    body = client.post("/api/recipes/match", json={"inventory": []}).json()
    zr = next(m for m in body["matches"] if m["recipe_id"] == "seed:zucchini-rice")
    grocery_candidates = [c["display_name"] for c in zr["checks"] if c["status"] == "missing"]   # what the UI offers
    assert "fresh basil" not in grocery_candidates and zr["required_count"] == 5
