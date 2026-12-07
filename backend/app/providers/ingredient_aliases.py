"""Reviewed provider ingredient names that mean a catalog ingredient (M4.3 ADR-041, M4.3b ADR-042).

Shared by every external provider. Reviewed by hand and kept narrow on purpose: a name is added only
when it is the same ingredient a cook would use interchangeably (a cut, colour or variety), never a
product made from it. Not added to the catalog itself, so typed kitchen names and the frontend
parity cases are unchanged. Look-alikes stay unlinked and show as "can't check": chicken stock,
lemon juice, egg noodles, egg yolk, brown rice … Since SKH-37b (Dec 6) several former look-alikes
(garlic powder, red pepper flakes, tomato puree, coconut milk, peanut butter, spring onion, parmesan,
chicken stock) are catalog ingredients of their own; they still never count as the ingredient they
are made from.
"""
from __future__ import annotations

PROVIDER_NAMES: dict[str, str] = {
    # TheMealDB spellings (Dec 3, ADR-041)
    "chicken legs": "chicken", "chicken drumsticks": "chicken", "chicken wings": "chicken",
    "minced garlic": "garlic", "garlic cloves, chopped": "garlic",
    "chopped onion": "onion", "red onion": "onion", "red onions": "onion",
    "extra virgin olive oil": "oil", "sunflower oil": "oil", "canola oil": "oil", "rapeseed oil": "oil",
    "pepper": "black-pepper",
    "cold water": "water", "warm water": "water", "boiling water": "water",
    "free-range egg, beaten": "egg", "free-range eggs, beaten": "egg", "free-range eggs": "egg",
    "basmati rice": "rice", "jasmine rice": "rice",
    "floury potatoes": "potato", "red potatoes": "potato", "small potatoes": "potato",
    "red pepper": "bell-pepper", "green pepper": "bell-pepper", "yellow pepper": "bell-pepper",
    "semi-skimmed milk": "milk",
    "penne pasta": "pasta",
    # TheMealDB spellings, preparation forms and cuts (Dec 6, SKH-37b, ADR-055). Same ingredient only.
    "melted butter": "butter", "softened butter": "butter", "chopped parsley": "parsley",
    "freshly chopped parsley": "parsley", "tinned tomatos": "canned-tomatoes", "challots": "shallot",
    "egg plants": "eggplant", "hotsauce": "hot-sauce", "roasted peanut": "peanuts",
    "peanut oil": "oil", "groundnut oil": "oil", "ground nut oil": "oil",
    "new potatoes": "potato", "baby new potatoes": "potato", "jersey royal potatoes": "potato",
    "beef brisket": "beef", "sirloin steak": "beef", "beef fillet": "beef", "beef shin": "beef",
    "lamb loin chops": "lamb", "pork belly slices": "pork",
    # Tiny Plates canonical English names (Dec 3 trial, ADR-042)
    "chicken leg": "chicken", "chicken drumstick": "chicken", "chicken wing": "chicken",
    "chicken tenderloin": "chicken", "chicken fillet": "chicken",
    "cherry tomato": "tomato", "plum tomato": "tomato",
    "white onion": "onion", "sweet onion": "onion",
    "long-grain rice": "rice",
    "brown button mushroom": "mushroom", "cremini mushroom": "mushroom",
    "new potato": "potato", "baby potato": "potato",
}
