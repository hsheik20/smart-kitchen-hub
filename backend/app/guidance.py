"""Beginner / Experienced cooking guidance (M4.5, SKH-28, ADR-047).

Hub content only: tips are shown beside the creator's steps and never change them. Selection is
deterministic: words in a step (English and Spanish) and the recipe's catalog ingredients decide
which tips apply, and each tip appears once, at the first step it fits.

Rules (tested in tests/test_guidance.py):
- tips and checklist lines contain no amounts, times or temperatures: no digits, number words,
  units or degree signs. Numbers belong to the creator's recipe, never to hub text. The one exception
  (owner, Dec 4) is a verified food-safety temperature from SAFETY_TEMPERATURES, and only in a
  safety tip;
- safety tips are shown at both levels;
- Beginner explains the technique and why it works; Experienced is a short technical reminder.

TIP WORDING IS A DRAFT FOR THE OWNER TO EDIT AND APPROVE (SKH-28 asks for owner-written tips).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal, Optional

from pydantic import BaseModel

from .catalog import BY_ID
from .models import Recipe

Level = Literal["beginner", "experienced"]

# Verified food-safety temperatures that safety tips may state (owner decision, Dec 4). Each has its
# source; nothing recipe-specific (cooking times, oven settings, amounts) is ever allowed.
SAFETY_TEMPERATURES: dict[str, str] = {
    "165°F (74°C)": "USDA FSIS, Safe Minimum Internal Temperature Chart: poultry (whole or ground) 165°F; "
                    "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/safe-temperature-chart",
}


@dataclass(frozen=True)
class Tip:
    id: str
    title: str
    beginner: str
    experienced: str
    safety: bool = False
    step_words: tuple[str, ...] = ()        # any of these in a step's text (accent-insensitive, whole words)
    ingredients: tuple[str, ...] = ()       # catalog ids; the tip needs one of them in the recipe
    near_words: tuple[str, ...] = ()        # ingredient tips: prefer a step that mentions the ingredient and one of these
    avoid_words: tuple[str, ...] = ()       # not shown when the recipe says any of these (its advice would contradict it)


TIPS: list[Tip] = [
    Tip("knife", "Knife safety and even pieces",
        "Curl the fingertips of your holding hand under, like a claw, so the blade rests against your knuckles "
        "instead of your fingertips. Rock the knife forward rather than pressing straight down. Cutting pieces to a "
        "similar size matters more than speed: similar pieces cook evenly, so none burn while others stay raw.",
        "Claw grip, sharp blade, even dice for even cooking. Keep the board steady on a damp towel.",
        safety=True,
        step_words=("chop", "chopped", "dice", "diced", "mince", "minced", "slice", "sliced", "cut",
                    "picar", "picamos", "pica", "cortar", "cortamos", "corta", "trocear", "troceamos")),
    Tip("saute", "Sautéing: hot pan, room to move",
        "Let the pan and oil heat before the food goes in; a piece dropped in should sizzle right away. Leave some "
        "room in the pan: when it's packed so full that the food covers the whole surface in a heap, the moisture "
        "it releases can't escape, so it steams and turns pale instead of browning. Cook in batches if the pan is "
        "crowded, and stir only now and then so each side has time to brown.",
        "Preheat the pan, don't crowd it, batch if needed; let a crust form before stirring. Pan handles turned inward.",
        step_words=("saute", "sauteed", "sauté", "fry", "fried", "brown", "browned", "sear", "seared",
                    "sofreir", "sofreimos", "freir", "freimos", "dorar", "doramos", "saltear", "salteamos")),
    Tip("garlic", "Garlic burns quickly",
        "Garlic turns bitter if it browns too far, and it cooks much faster than onion. Add it once the onion or "
        "other vegetables have softened, stir it often, and move on as soon as it smells fragrant.",
        "Add garlic late and keep it moving; pull back the heat at the first sign of darkening.",
        ingredients=("garlic",), near_words=("saute", "sauté", "fry", "cook", "add", "brown", "sofreir", "freir", "anadir",
                                             "anadimos", "dorar", "doramos")),
    Tip("simmer", "Simmer or boil?",
        "A boil is big, rolling bubbles across the whole surface; a simmer is small bubbles breaking gently, mostly "
        "at the edges. When a recipe says to simmer, bring the liquid up to a boil, then turn the heat down until it "
        "just simmers. Gentler bubbling is less likely to make a sauce catch on the bottom of the pan or reduce "
        "faster than the recipe expects.",
        "Bring up to a boil, then hold a gentle simmer when the recipe calls for it; stir the bottom so nothing catches.",
        step_words=("simmer", "simmering", "boil", "boiling", "hervir", "hierva", "herviremos", "cocer", "cocemos",
                    "fuego lento", "fuego suave")),
    Tip("rice", "Fluffy rice",
        "For many plain white-rice dishes, rinsing the rice until the water runs clearer washes off loose starch, "
        "which is what makes grains sticky, so they cook up separate. Some dishes rely on that starch, such as "
        "risotto, paella and sticky or sushi rice, so follow the recipe there. Once a covered pot is cooking, resist "
        "lifting the lid: the trapped steam is doing the work.",
        "For separate grains in plain white rice: rinse, keep the lid on, rest before fluffing. Skip rinsing for "
        "risotto, paella or sticky rice.",
        ingredients=("rice",), near_words=("cook", "simmer", "boil", "rinse", "cocer", "hervir", "lavar"),
        avoid_words=("risotto", "arborio", "carnaroli", "paella", "bomba", "sushi", "sticky", "glutinous",
                     "don't rinse", "do not rinse", "no lavar", "sin lavar", "no laves")),
    Tip("chicken", "Raw chicken safety",
        "Raw chicken can carry bacteria. Use a separate board and knife for it (or wash them in hot soapy water "
        "before touching anything else), wash your hands after handling it, and don't rinse it under the tap; that "
        "splashes bacteria around the sink. Colour and clear juices aren't reliable signs that it's safe. Push a food "
        "thermometer into the thickest part, away from any bone: chicken is safe once it reads 165°F (74°C).",
        "Separate board and knife, wash hands, don't rinse raw chicken. Safe at 165°F (74°C) in the thickest part; "
        "use a thermometer, not colour.",
        safety=True, ingredients=("chicken",)),
    Tip("oven", "Preheating and oven safety",
        "When the recipe says to preheat, switch the oven on early enough that it's fully heated when the food goes "
        "in; many ovens show a light or signal when they're ready. Use oven gloves, and open the door away from "
        "your face so the hot air escapes past you.",
        "Preheat fully when the recipe calls for it; oven gloves, and open the door away from your face.",
        safety=True, step_words=("preheat", "preheated", "oven", "bake", "baked", "roast", "roasted", "precalentar",
                                 "precalentamos", "horno", "hornear", "hornea", "asar"),
        avoid_words=("cold oven", "horno frio", "horno en frio", "without preheating", "sin precalentar")),
    Tip("season", "Season and taste as you go",
        "Add salt in small amounts at different stages rather than all at the end, then taste near the finish and "
        "adjust. Flavours concentrate as liquids reduce, so seasoning a sauce early and heavily can leave it too salty.",
        "Season in layers and adjust at the end; account for reduction.",
        step_words=("season", "seasoning", "salt", "taste", "sazonar", "salpimentar", "salpimentamos", "al gusto")),
]

BEFORE_YOU_START = [
    "Read the whole recipe once before you start, so nothing surprises you halfway through.",
    "Get everything out first: measure and prepare the ingredients listed below before you turn on the heat.",
    "Clear some counter space and keep a towel and a bin or bowl for scraps nearby.",
]
EXPERIENCED_START = ["Mise en place before heat."]


class GuidanceTip(BaseModel):
    id: str
    title: str
    text: str
    safety: bool
    step_number: Optional[int]          # None: applies to the recipe as a whole


class Guidance(BaseModel):
    recipe_id: str
    level: Level
    hub_content_note: str
    before_you_start: list[str]
    tips: list[GuidanceTip]
    safety_notes: list[str]
    directions_shown: bool
    original_url: Optional[str]


def _fold(text: str) -> str:
    """Lower case without accents, so 'sofreír' matches 'sofreir'."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


def _has_word(text: str, words: tuple[str, ...]) -> bool:
    folded = _fold(text)
    return any(re.search(rf"(?<![a-z]){re.escape(_fold(w))}(?![a-z])", folded) for w in words)


def _mentions(text: str, ingredient_id: str) -> bool:
    ing = BY_ID.get(ingredient_id)
    names = (ing.name, *ing.aliases) if ing else (ingredient_id,)
    spanish = {"chicken": ("pollo",), "garlic": ("ajo", "ajos"), "rice": ("arroz",)}.get(ingredient_id, ())
    return _has_word(text, tuple(names) + spanish)


def guidance_for(recipe: Recipe, level: Level) -> Guidance:
    ids = {i.ingredient_id for i in recipe.ingredients if i.ingredient_id}
    shown = recipe.source.instruction_display_allowed and bool(recipe.steps)
    tips: list[GuidanceTip] = []
    recipe_text = " ".join([recipe.title, *(s.text for s in recipe.steps),
                            *(f"{i.display_name} {i.preparation or ''} {i.original_text or ''}" for i in recipe.ingredients)])
    for tip in TIPS:
        if tip.ingredients and not (ids & set(tip.ingredients)):
            continue
        if tip.avoid_words and _has_word(recipe_text, tip.avoid_words):
            continue                         # the recipe says otherwise: don't contradict it
        step_no: Optional[int] = None
        if shown:
            if tip.step_words:
                hits = [s.number for s in recipe.steps if _has_word(s.text, tip.step_words)]
            else:
                mentions = [s for s in recipe.steps if any(_mentions(s.text, i) for i in tip.ingredients)]
                near = [s for s in mentions if tip.near_words and _has_word(s.text, tip.near_words)]
                hits = [s.number for s in (near or mentions)]
            step_no = hits[0] if hits else None
            if tip.step_words and step_no is None and not tip.ingredients:
                continue                     # a technique tip only when a step uses that technique
        elif tip.step_words and not tip.ingredients:
            continue                         # no steps to match against: keep ingredient tips only
        if level == "experienced" and not tip.safety and step_no is None:
            continue                         # experienced: no general (unanchored) non-safety tips
        tips.append(GuidanceTip(id=tip.id, title=tip.title, safety=tip.safety, step_number=step_no,
                                text=tip.beginner if level == "beginner" else tip.experienced))

    start = list(BEFORE_YOU_START) if level == "beginner" else list(EXPERIENCED_START)
    for item in recipe.special_equipment:
        start.append(f"This recipe needs a special appliance: {item}.")
    if not shown:
        start.append("The steps for this recipe aren't shown here. Open the original recipe (on the kiosk, scan the "
                     "QR code with your phone) and use these tips alongside it.")
    safety = [t.text for t in tips if t.safety]
    return Guidance(
        recipe_id=recipe.id, level=level,
        hub_content_note="Smart Kitchen Hub tips: written for this hub, shown beside the creator's steps, which are unchanged.",
        before_you_start=start, tips=tips, safety_notes=safety, directions_shown=shown,
        original_url=str(recipe.source.original_url) if recipe.source.original_url else None)
