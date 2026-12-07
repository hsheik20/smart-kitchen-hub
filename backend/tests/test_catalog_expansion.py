"""Catalog expansion (SKH-37b, ADR-055): what now links, what must never link, and catalog invariants.

The rule (ingredient_aliases.py): an alias is a regional name, variety or colour of the SAME ingredient;
anything made from an ingredient is its own entry or stays unlinked ("can't check"), never the base.
"""
from __future__ import annotations

import pytest

from app.catalog import BY_ID, INGREDIENTS, lookup_id
from app.providers.mealdb_parse import map_ingredient
from app.units import UNITS

ORIGINAL_STAPLES = {"oil", "salt", "black-pepper", "water"}


@pytest.mark.parametrize("name,expected", [
    # Regional names and varieties of the same ingredient
    ("Cilantro", "coriander"), ("Coriander Leaves", "coriander"), ("Aubergine", "eggplant"), ("Egg Plants", "eggplant"),
    ("Scallions", "spring-onion"), ("Spring Onions", "spring-onion"), ("Heavy Cream", "double-cream"),
    ("Cornflour", "cornstarch"), ("Corn Starch", "cornstarch"), ("Bicarbonate Of Soda", "baking-soda"),
    ("Icing Sugar", "icing-sugar"), ("Powdered Sugar", "icing-sugar"), ("Caster Sugar", "sugar"),
    ("Dark Brown Soft Sugar", "brown-sugar"), ("Tomato Paste", "tomato-puree"), ("Chopped Tomatoes", "canned-tomatoes"),
    ("Tinned Tomatos", "canned-tomatoes"), ("Red Chilli", "chilli"), ("Green Chillies", "chilli"), ("Chillies", "chilli"),
    ("Shrimp", "prawns"), ("King Prawns", "prawns"), ("Greek Yoghurt", "greek-yogurt"), ("Natural Yoghurt", "yogurt"),
    ("Ground Cumin", "cumin"), ("Ground Cinnamon", "cinnamon"), ("Bay Leaves", "bay-leaf"), ("Sesame Seed Oil", "sesame-oil"),
    ("Vegetable Broth", "vegetable-stock"), ("Rice Wine Vinegar", "rice-vinegar"), ("Apple Cider Vinegar", "cider-vinegar"),
    ("Melted Butter", "butter"), ("Unsalted Butter", "butter"), ("Fast Action Yeast", "yeast"),
    ("Strong White Bread Flour", "bread-flour"), ("Plain Chocolate", "dark-chocolate"), ("Pitta Bread", "pita-bread"),
    ("Cloves", "cloves"), ("Garlic Cloves", "garlic"), ("Sweet Potatoes", "sweet-potato"), ("Potatoes", "potato"),
])
def test_variants_link_to_the_same_ingredient(name, expected):
    assert map_ingredient(name) == expected


@pytest.mark.parametrize("name", [
    # Made from an ingredient, or a different ingredient that looks similar
    "Lemon Juice", "Lime Juice", "Lemon Zest", "Egg Yolks", "Egg White", "Brown Rice", "Egg Noodles",
    "Chicken Stock Cube", "Vegetable Stock Cube", "Onion Salt", "Peanut Butter",
    # Ambiguous names: "corn flour" means cornstarch in the UK but finely ground cornmeal in the US;
    # "plum tomatoes" may be fresh or tinned; "vanilla" may be extract or a pod; "chili" may be the spice.
    "Corn Flour", "Plum Tomatoes", "Vanilla", "Chili", "Tomato Sauce",
    # Different strength, heat or form: not interchangeable
    "Scotch Bonnet", "Jalapeno", "Single Cream", "Whipping Cream", "Dried Mint", "Ground Cardamom", "Cumin Seeds",
    "Red Cabbage", "Smoked Paprika", "English Mustard", "Desiccated Coconut", "Ground Almonds", "Flaked Almonds",
])
def test_look_alikes_and_ambiguous_names_stay_unlinked(name):
    assert map_ingredient(name) is None


@pytest.mark.parametrize("name,never", [
    ("Coconut Milk", "milk"), ("Sesame Oil", "oil"), ("Rice Vinegar", "rice"), ("Rice Noodles", "rice"),
    ("Chicken Stock", "chicken"), ("Beef Stock", "beef"), ("Garlic Powder", "garlic"), ("Ground Ginger", "ginger"),
    ("Cinnamon Stick", "cinnamon"), ("Self-raising Flour", "flour"), ("Bread Flour", "flour"), ("Icing Sugar", "sugar"),
    ("Brown Sugar", "sugar"), ("Spring Onion", "onion"), ("Tomato Puree", "tomato"), ("Canned Tomatoes", "tomato"),
    ("Chilli Flakes", "chilli"), ("Chilli Powder", "chilli"), ("Red Pepper Flakes", "bell-pepper"), ("Cayenne Pepper", "black-pepper"),
    ("Greek Yogurt", "yogurt"), ("Parmesan", "cheese"), ("Cream Cheese", "cheese"), ("Condensed Milk", "milk"),
    ("White Wine Vinegar", "white-wine"), ("Sour Cream", "double-cream"), ("Pita Bread", "bread"),
])
def test_products_never_count_as_their_base_ingredient(name, never):
    got = map_ingredient(name)
    assert got is not None and got != never


def test_new_entries_are_never_staples():
    assert {i.id for i in INGREDIENTS if i.is_staple} == ORIGINAL_STAPLES


def test_every_entry_has_a_known_unit_and_category():
    for i in INGREDIENTS:
        assert i.default_unit in UNITS, i.id
        assert i.category in {"protein", "produce", "grain", "dairy", "pantry"}, i.id


def test_every_alias_resolves_to_its_own_entry():
    for ing in INGREDIENTS:
        for key in [ing.id, ing.name, *ing.aliases]:
            assert lookup_id(key) == ing.id, key


def test_catalog_ids_are_stable_slugs():
    import re
    assert all(re.fullmatch(r"[a-z]+(-[a-z]+)*", i) for i in BY_ID)
