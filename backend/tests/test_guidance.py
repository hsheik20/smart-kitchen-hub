"""Beginner / Experienced guidance (M4.5, SKH-28, ADR-047)."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from app.data import RECIPES
from app.guidance import BEFORE_YOU_START, EXPERIENCED_START, SAFETY_TEMPERATURES, TIPS, guidance_for
from app.main import app
from app.models import Quantity, Recipe, RecipeIngredient, RecipeSource, RecipeStep

client = TestClient(app)

# No amounts, times or temperatures in hub text: digits, number words (English/Spanish), fractions, units, degrees.
NUMBERISH = re.compile(
    r"\d|[½¼¾⅓⅔]|°|\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|"
    r"sixty|hundred|half|quarter|dozen|uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|media|medio)\b|"
    r"\b(minutes?|mins?|seconds?|secs?|hours?|hrs?|degrees?|celsius|fahrenheit|cups?|tsp|tbsp|teaspoons?|tablespoons?|"
    r"grams?|kg|ml|litres?|liters?|ounces?|oz|lbs?|pounds?|inch(es)?|cm|mm|minutos|segundos|grados|gramos)\b",
    re.I)

ALL_HUB_TEXT = [t.beginner for t in TIPS] + [t.experienced for t in TIPS] + [t.title for t in TIPS] + BEFORE_YOU_START + EXPERIENCED_START


def _without_safety_temps(text: str) -> str:
    for temp in SAFETY_TEMPERATURES:
        text = text.replace(temp, "")
    return text


@pytest.mark.parametrize("text", ALL_HUB_TEXT)
def test_hub_text_has_no_amounts_times_or_temperatures(text):
    """Only verified food-safety temperatures are allowed (owner, Dec 4); everything else stays number-free."""
    rest = _without_safety_temps(text)
    assert not NUMBERISH.search(rest), NUMBERISH.search(rest).group(0)


def test_safety_temperatures_only_in_safety_tips_and_sourced():
    for t in TIPS:
        for temp in SAFETY_TEMPERATURES:
            if temp in t.beginner or temp in t.experienced:
                assert t.safety, f"{t.id} states {temp} but isn't a safety tip"
    for temp, source in SAFETY_TEMPERATURES.items():
        assert source.startswith("USDA") and "https://www.fsis.usda.gov/" in source
    for text in BEFORE_YOU_START + EXPERIENCED_START:
        assert not any(temp in text for temp in SAFETY_TEMPERATURES)


def test_chicken_tip_states_the_safe_temperature_and_rejects_colour_checks():
    chicken = next(t for t in TIPS if t.id == "chicken")
    for text in (chicken.beginner, chicken.experienced):
        assert "165°F (74°C)" in text and "thermometer" in text
    assert "aren't reliable" in chicken.beginner and "not colour" in chicken.experienced


def test_an_unlisted_temperature_is_still_rejected():
    assert NUMBERISH.search(_without_safety_temps("Roast at 200°C until golden"))
    assert NUMBERISH.search(_without_safety_temps("Chicken is safe at 160°F"))


def test_number_rule_catches_what_it_should():
    for bad in ["Cook for 5 minutes", "about two cups", "at 180°", "una pizca durante diez minutos", "½ tsp", "heat to 350 F"]:
        assert NUMBERISH.search(bad), bad


def test_between_six_and_eight_tips_with_both_levels():
    assert 6 <= len(TIPS) <= 8
    assert len({t.id for t in TIPS}) == len(TIPS)
    for t in TIPS:
        assert t.beginner and t.experienced and len(t.experienced) < len(t.beginner)
        assert t.step_words or t.ingredients


def _recipe(steps, ingredients, allowed=True, **kw):
    src = RecipeSource(provider="seed", name="test", instruction_display_allowed=allowed,
                       original_url="https://example.com/r" if not allowed else None)
    return Recipe(id="seed:t", title="t", source=src,
                  ingredients=[RecipeIngredient(ingredient_id=i, display_name=i, quantity=Quantity.unknown()) for i in ingredients],
                  steps=[RecipeStep(number=n, text=s) for n, s in enumerate(steps, 1)] if allowed else [], **kw)


def test_tips_attach_to_the_first_matching_step_once():
    r = _recipe(["Dice the onion.", "Heat oil and sauté the onion, then add the garlic.", "Add the rice and simmer.",
                 "Season with salt to taste."], ["onion", "garlic", "rice", "oil", "salt"])
    g = guidance_for(r, "beginner")
    at = {t.id: t.step_number for t in g.tips}
    assert at == {"knife": 1, "saute": 2, "garlic": 2, "simmer": 3, "rice": 3, "season": 4}
    assert len(g.tips) == len(set(at))


def test_garlic_tip_goes_where_garlic_is_cooked_not_chopped():
    r = _recipe(["Mince the garlic.", "Sauté the zucchini, then add the garlic."], ["garlic", "zucchini"])
    assert {t.id: t.step_number for t in guidance_for(r, "beginner").tips}["garlic"] == 2


def test_spanish_steps_and_accents_match():
    r = _recipe(["Picamos la cebolla y el ajo.", "Sofreímos todo a fuego lento.", "Añadimos el pollo y salpimentamos."],
                ["onion", "garlic", "chicken"])
    at = {t.id: t.step_number for t in guidance_for(r, "beginner").tips}
    assert at["knife"] == 1 and at["saute"] == 2 and at["simmer"] == 2 and at["chicken"] == 3 and at["season"] == 3


def test_safety_tips_appear_at_both_levels():
    r = _recipe(["Cut the chicken.", "Roast in the oven."], ["chicken"])
    for level in ("beginner", "experienced"):
        g = guidance_for(r, level)
        ids = {t.id for t in g.tips if t.safety}
        assert {"knife", "chicken", "oven"} <= ids and len(g.safety_notes) == len(ids)


def test_experienced_is_shorter_and_has_no_overview():
    r = RECIPES[0]
    b, e = guidance_for(r, "beginner"), guidance_for(r, "experienced")
    assert len(b.before_you_start) > len(e.before_you_start) and e.before_you_start[0] == "Mise en place before heat."
    assert sum(len(t.text) for t in e.tips) < sum(len(t.text) for t in b.tips)


def test_technique_tips_need_the_technique():
    g = guidance_for(_recipe(["Mix everything in a bowl."], ["egg"]), "beginner")
    assert g.tips == []


def test_link_only_recipe_gets_checklist_and_source():
    g = guidance_for(_recipe([], ["chicken", "rice"], allowed=False), "beginner")
    assert g.directions_shown is False and g.original_url == "https://example.com/r"
    assert any("aren't shown here" in s for s in g.before_you_start)
    assert {t.id for t in g.tips} == {"chicken", "rice"} and all(t.step_number is None for t in g.tips)


def test_special_equipment_is_in_the_checklist():
    g = guidance_for(_recipe(["Cook."], ["rice"], special_equipment=["Thermomix"]), "experienced")
    assert "This recipe needs a special appliance: Thermomix." in g.before_you_start


@pytest.mark.parametrize("recipe", RECIPES, ids=[r.id for r in RECIPES])
def test_sample_recipes_get_guidance_and_creator_steps_stay_unchanged(recipe):
    before = [s.text for s in recipe.steps]
    g = guidance_for(recipe, "beginner")
    assert g.tips and g.directions_shown
    assert [s.text for s in recipe.steps] == before
    for t in g.tips:
        assert t.step_number is None or 1 <= t.step_number <= len(recipe.steps)


def test_guidance_endpoint():
    r = client.get("/api/recipes/seed:chicken-rice-bowl/guidance", params={"level": "experienced"})
    assert r.status_code == 200 and r.json()["level"] == "experienced"
    assert client.get("/api/recipes/seed:chicken-rice-bowl/guidance").json()["level"] == "beginner"
    assert client.get("/api/recipes/seed:chicken-rice-bowl/guidance", params={"level": "expert"}).status_code == 422
    assert client.get("/api/recipes/seed:nope/guidance").status_code == 404


# ------------------------------------------------------------------ tips never contradict the recipe (owner, Dec 4)
@pytest.mark.parametrize("steps, ingredients_lines", [
    (["Toast the rice, then add stock a ladle at a time for a creamy risotto."], None),
    (["Cook the rice."], "arborio rice"),
    (["Do not rinse the rice; the starch keeps it creamy.", "Cook gently."], None),
    (["Para la paella, no lavar el arroz.", "Cocer a fuego medio."], None),
    (["Soak and steam the glutinous rice."], None),
])
def test_rice_tip_is_hidden_when_the_recipe_relies_on_starch(steps, ingredients_lines):
    r = _recipe(steps, ["rice"])
    if ingredients_lines:
        r = r.model_copy(update={"ingredients": [r.ingredients[0].model_copy(update={"display_name": ingredients_lines})]})
    assert "rice" not in {t.id for t in guidance_for(r, "beginner").tips}


def test_rice_tip_shows_for_plain_rice():
    assert "rice" in {t.id for t in guidance_for(_recipe(["Cook the rice and fluff it."], ["rice"]), "beginner").tips}


@pytest.mark.parametrize("steps", [["Put the dish into a cold oven, then turn it on."], ["Hornear sin precalentar el horno."]])
def test_oven_tip_is_hidden_when_the_recipe_starts_cold(steps):
    assert "oven" not in {t.id for t in guidance_for(_recipe(steps, ["chicken"]), "beginner").tips}


def test_oven_tip_needs_an_oven_step_and_follows_the_recipe():
    tips = {t.id: t for t in guidance_for(_recipe(["Preheat the oven.", "Roast the vegetables."], ["carrot"]), "beginner").tips}
    assert tips["oven"].step_number == 1 and "When the recipe says to preheat" in tips["oven"].text
    assert "oven" not in {t.id for t in guidance_for(_recipe(["Fry the onion."], ["onion"]), "beginner").tips}
