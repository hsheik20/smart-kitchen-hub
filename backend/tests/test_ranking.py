"""Explainable ranking (M4.4, SKH-29): deterministic order, every reason maps to a rule, ratings unused."""
from __future__ import annotations

import random
from datetime import datetime, timezone

import pytest

from app.data import RECIPES
from app.matching import RANKING_RULES, match_recipes
from app.models import MatchRequest, RecipeRating

CODES = {r.code for r in RANKING_RULES}


def inv(*ids, out=()):
    return [{"id": i, "ingredient_id": i, "display_name": i, "availability": "out" if i in out else "available",
             "quantity": {"amount": None, "unit": None, "accuracy": "unknown"}, "low_stock_threshold": None} for i in ids]


KITCHENS = [inv(), inv("chicken", "rice"), inv("chicken", "rice", "zucchini", "garlic", "onion", "sweet-potato"),
            inv("garlic", "zucchini", out=("zucchini",))]


@pytest.mark.parametrize("kitchen", KITCHENS)
@pytest.mark.parametrize("staples", [True, False])
def test_every_reason_names_a_rule(kitchen, staples):
    res = match_recipes(RECIPES, MatchRequest(inventory=kitchen, assume_staples=staples, max_minutes=40, servings=2))
    for m in res.matches:
        assert len(m.reason_rules) == len(m.rank_reasons) > 0
        assert set(m.reason_rules) <= CODES | {"info"}


def test_rules_are_published_in_order_and_ratings_are_not_among_them():
    res = match_recipes(RECIPES, MatchRequest(inventory=inv("chicken"), assume_staples=True))
    assert [r.code for r in res.ranking_rules] == ["filters", "time_limit", "search", "coverage", "ready", "kitchen_uses", "equipment", "match",
                                                   "missing", "shortfall", "total_time", "title"]
    assert not any("rating" in r.description.lower() for r in res.ranking_rules)


@pytest.mark.parametrize("kitchen", KITCHENS)
def test_order_does_not_depend_on_input_order(kitchen):
    req = MatchRequest(inventory=kitchen, assume_staples=True)
    expected = [m.recipe_id for m in match_recipes(RECIPES, req).matches]
    for seed in range(5):
        shuffled = RECIPES[:]
        random.Random(seed).shuffle(shuffled)
        assert [m.recipe_id for m in match_recipes(shuffled, req).matches] == expected


@pytest.mark.parametrize("kitchen", KITCHENS)
def test_ratings_never_change_the_order(kitchen):
    req = MatchRequest(inventory=kitchen, assume_staples=True)
    plain = [m.recipe_id for m in match_recipes(RECIPES, req).matches]
    now = datetime.now(timezone.utc)
    rated = [r.model_copy(update={"rating": RecipeRating(value=float(i + 1), scale_max=5, review_count=1000 * i,
                                                          provider="test", retrieved_at=now)})
             for i, r in enumerate(reversed(RECIPES))]
    assert [m.recipe_id for m in match_recipes(rated, req).matches] == plain


def test_time_limit_is_a_hard_filter_with_a_reason():
    res = match_recipes(RECIPES, MatchRequest(inventory=inv("chicken"), assume_staples=True, max_minutes=30))
    assert all(m.total_minutes is None or m.total_minutes <= 30 for m in res.matches)
    assert len(res.matches) < len(RECIPES)
    for m in res.matches:
        assert "time_limit" in m.reason_rules


# ------------------------------------------------------------------ cookable first (owner, Dec 3)
from app.models import Quantity, Recipe, RecipeIngredient, RecipeSource  # noqa: E402


def _r(rid, ids):
    src = RecipeSource(provider="seed", name="test", instruction_display_allowed=True)
    return Recipe(id=f"seed:{rid}", title=rid, source=src, steps=[],
                  ingredients=[RecipeIngredient(ingredient_id=i, display_name=i, quantity=Quantity.unknown()) for i in ids])


def test_recipes_you_can_cook_now_come_first_then_substantial_ones():
    simple_ready = _r("a-rice-only", ["rice", "salt"])                 # ready, uses 1 kitchen item
    big_ready = _r("b-chicken-rice", ["chicken", "rice", "onion"])     # ready, uses 3
    big_missing = _r("c-chicken-carrot", ["chicken", "onion", "carrot"])  # uses 2, missing carrot
    res = match_recipes([big_missing, simple_ready, big_ready],
                        MatchRequest(inventory=inv("chicken", "rice", "onion"), assume_staples=True))
    assert [m.recipe_id for m in res.matches] == ["seed:b-chicken-rice", "seed:a-rice-only", "seed:c-chicken-carrot"]
    assert res.matches[0].reason_rules[0] == "ready" and "missing" in res.matches[2].reason_rules


def test_items_marked_out_count_as_missing():
    res = match_recipes([_r("x", ["chicken", "rice"])], MatchRequest(inventory=inv("chicken", "rice", out=("rice",)), assume_staples=True))
    assert res.matches[0].missing == ["rice"] and res.matches[0].kitchen_uses == 1
