"""Ingredient catalog and deterministic name normalization.

Covers the ingredients used by the original sample recipes plus common
groceries (M4.2, ~30 items) and, since SKH-37b (Dec 6, 2026), the most frequent
ingredients in TheMealDB's catalog (130 items), and since SKH-41 (Dec 13) 12 baking ingredients (142 in total). Unmapped text is reported back to the caller,
never dropped. Matching is exact after cleaning, with one narrow plural
fallback (see `lookup_id`); there is no fuzzy matching.
"""
from __future__ import annotations

from typing import Optional

from .models import Ingredient

INGREDIENTS: list[Ingredient] = [
    Ingredient(id="chicken", name="chicken", aliases=["chicken breast", "chicken breasts", "boneless chicken breast", "chicken thigh", "chicken thighs"], category="protein", default_unit="g"),
    Ingredient(id="rice", name="rice", aliases=["white rice", "long-grain white rice", "long grain rice"], category="grain", default_unit="g"),
    Ingredient(id="zucchini", name="zucchini", aliases=["zucchinis", "courgette", "courgettes"], category="produce", default_unit="each"),
    Ingredient(id="sweet-potato", name="sweet potato", aliases=["sweet potatoes", "yam", "yams"], category="produce", default_unit="each"),
    Ingredient(id="garlic", name="garlic", aliases=["garlic clove", "garlic cloves"], category="produce", default_unit="clove"),
    Ingredient(id="onion", name="onion", aliases=["onions", "yellow onion", "yellow onions"], category="produce", default_unit="each"),
    Ingredient(id="oil", name="oil", aliases=["olive oil", "vegetable oil", "cooking oil", "neutral oil"], category="pantry", default_unit="ml", is_staple=True),
    Ingredient(id="salt", name="salt", aliases=["table salt", "kosher salt", "sea salt"], category="pantry", default_unit="g", is_staple=True),
    Ingredient(id="black-pepper", name="black pepper", aliases=["ground black pepper"], category="pantry", default_unit="g", is_staple=True),
    Ingredient(id="water", name="water", aliases=["purified water", "bottled water", "drinking water", "tap water", "spring water"], category="pantry", default_unit="ml", is_staple=True),
    # M4.2 (Dec 3, 2026): common groceries. None are staples, so none are ever assumed on hand.
    Ingredient(id="orange", name="orange", aliases=["navel orange", "navel oranges", "mandarin orange"], category="produce", default_unit="each"),
    Ingredient(id="banana", name="banana", aliases=[], category="produce", default_unit="each"),
    Ingredient(id="apple", name="apple", aliases=["red apple", "green apple"], category="produce", default_unit="each"),
    Ingredient(id="lemon", name="lemon", aliases=[], category="produce", default_unit="each"),
    Ingredient(id="tomato", name="tomato", aliases=["tomatoes", "roma tomato", "roma tomatoes", "cherry tomatoes"], category="produce", default_unit="each"),
    Ingredient(id="potato", name="potato", aliases=["potatoes", "russet potato", "russet potatoes", "yukon gold potato", "yukon gold potatoes"], category="produce", default_unit="each"),
    Ingredient(id="carrot", name="carrot", aliases=["baby carrots"], category="produce", default_unit="each"),
    Ingredient(id="bell-pepper", name="bell pepper", aliases=["red bell pepper", "green bell pepper", "yellow bell pepper", "sweet pepper"], category="produce", default_unit="each"),
    Ingredient(id="broccoli", name="broccoli", aliases=["broccoli florets"], category="produce", default_unit="g"),
    Ingredient(id="spinach", name="spinach", aliases=["baby spinach"], category="produce", default_unit="g"),
    Ingredient(id="mushroom", name="mushroom", aliases=["white mushroom", "white mushrooms", "button mushroom", "button mushrooms", "cremini mushrooms"], category="produce", default_unit="g"),
    Ingredient(id="egg", name="egg", aliases=["eggs", "large egg", "large eggs"], category="protein", default_unit="each"),
    Ingredient(id="beef", name="beef", aliases=["ground beef", "beef mince", "minced beef"], category="protein", default_unit="g"),
    Ingredient(id="milk", name="milk", aliases=["whole milk", "2% milk", "skim milk"], category="dairy", default_unit="ml"),
    Ingredient(id="butter", name="butter", aliases=["unsalted butter", "salted butter"], category="dairy", default_unit="g"),
    Ingredient(id="cheese", name="cheese", aliases=["cheddar", "cheddar cheese", "shredded cheese", "mozzarella", "mozzarella cheese"], category="dairy", default_unit="g"),
    Ingredient(id="bread", name="bread", aliases=["sliced bread", "white bread", "whole wheat bread"], category="grain", default_unit="slice"),
    Ingredient(id="pasta", name="pasta", aliases=["spaghetti", "penne", "macaroni"], category="grain", default_unit="g"),
    Ingredient(id="flour", name="flour", aliases=["all-purpose flour", "all purpose flour", "plain flour"], category="pantry", default_unit="g"),
    Ingredient(id="sugar", name="sugar", aliases=["white sugar", "granulated sugar", "caster sugar", "golden caster sugar", "superfine sugar"], category="pantry", default_unit="g"),
    # SKH-37b (Dec 6, 2026, ADR-055): ingredients used by at least 10 of TheMealDB's 793 recipes that the
    # catalog lacked, plus three baking basics (baking soda, bread flour, cocoa powder). Aliases are regional names, varieties or colours of the SAME ingredient; products made from
    # an ingredient get their own entry or stay unlinked (see tests/test_catalog_expansion.py for the
    # reviewed must-not-match list). None of these are staples: they are never assumed on hand.
    # Herbs (fresh unless the name says otherwise)
    Ingredient(id="parsley", name="parsley", aliases=["flat-leaf parsley", "flat leaf parsley", "fresh parsley", "italian parsley", "curly parsley"], category="produce", default_unit="bunch"),
    Ingredient(id="coriander", name="coriander", aliases=["cilantro", "coriander leaves", "cilantro leaves", "fresh coriander", "fresh cilantro"], category="produce", default_unit="bunch"),
    Ingredient(id="mint", name="mint", aliases=["fresh mint", "mint leaves"], category="produce", default_unit="bunch"),
    Ingredient(id="basil", name="basil", aliases=["fresh basil", "basil leaves", "sweet basil"], category="produce", default_unit="bunch"),
    Ingredient(id="thyme", name="thyme", aliases=["fresh thyme", "thyme sprigs"], category="produce", default_unit="bunch"),
    Ingredient(id="rosemary", name="rosemary", aliases=["fresh rosemary", "rosemary sprigs"], category="produce", default_unit="bunch"),
    Ingredient(id="dill", name="dill", aliases=["fresh dill"], category="produce", default_unit="bunch"),
    Ingredient(id="chives", name="chives", aliases=["chive", "fresh chives"], category="produce", default_unit="bunch"),
    # Vegetables and fruit
    Ingredient(id="spring-onion", name="spring onion", aliases=["scallion", "scallions", "green onion", "green onions"], category="produce", default_unit="each"),
    Ingredient(id="shallot", name="shallot", aliases=["eschalot", "banana shallot"], category="produce", default_unit="each"),
    Ingredient(id="ginger", name="ginger", aliases=["fresh ginger", "root ginger", "ginger root"], category="produce", default_unit="g"),
    Ingredient(id="chilli", name="chilli", aliases=["red chilli", "green chilli", "chillies", "red chillies", "green chillies", "chilies", "red chili", "green chili", "fresh chilli", "chilli pepper", "chili pepper"], category="produce", default_unit="each"),
    Ingredient(id="lime", name="lime", aliases=[], category="produce", default_unit="each"),
    Ingredient(id="celery", name="celery", aliases=["celery stalk", "celery stalks", "celery stick", "celery sticks"], category="produce", default_unit="each"),
    Ingredient(id="cucumber", name="cucumber", aliases=["english cucumber"], category="produce", default_unit="each"),
    Ingredient(id="cabbage", name="cabbage", aliases=["white cabbage", "green cabbage", "savoy cabbage"], category="produce", default_unit="each"),
    Ingredient(id="leek", name="leek", aliases=[], category="produce", default_unit="each"),
    Ingredient(id="lettuce", name="lettuce", aliases=["iceberg lettuce", "romaine lettuce", "little gem lettuce", "cos lettuce"], category="produce", default_unit="each"),
    Ingredient(id="green-beans", name="green beans", aliases=["french beans", "string beans", "green bean"], category="produce", default_unit="g"),
    Ingredient(id="eggplant", name="eggplant", aliases=["aubergine", "aubergines", "eggplants"], category="produce", default_unit="each"),
    Ingredient(id="avocado", name="avocado", aliases=[], category="produce", default_unit="each"),
    Ingredient(id="peas", name="peas", aliases=["garden peas", "green peas", "frozen peas"], category="produce", default_unit="g"),
    Ingredient(id="sweetcorn", name="sweetcorn", aliases=["sweet corn", "corn kernels"], category="produce", default_unit="g"),
    # Meat, fish, beans
    Ingredient(id="bacon", name="bacon", aliases=["streaky bacon", "back bacon", "smoked bacon", "bacon rashers", "smoked streaky bacon"], category="protein", default_unit="slice"),
    Ingredient(id="chorizo", name="chorizo", aliases=["chorizo sausage"], category="protein", default_unit="g"),
    Ingredient(id="lamb", name="lamb", aliases=["lamb mince", "minced lamb", "ground lamb", "lamb leg", "leg of lamb", "lamb shoulder"], category="protein", default_unit="g"),
    Ingredient(id="pork", name="pork", aliases=["pork mince", "minced pork", "ground pork", "pork shoulder", "pork belly", "pork loin", "pork chops"], category="protein", default_unit="g"),
    Ingredient(id="prawns", name="prawns", aliases=["prawn", "shrimp", "shrimps", "king prawns", "tiger prawns", "raw king prawns", "raw tiger prawns"], category="protein", default_unit="g"),
    Ingredient(id="sausage", name="sausage", aliases=["pork sausage", "pork sausages"], category="protein", default_unit="each"),
    Ingredient(id="chickpeas", name="chickpeas", aliases=["chickpea", "chick peas", "garbanzo beans"], category="protein", default_unit="can"),
    Ingredient(id="kidney-beans", name="kidney beans", aliases=["red kidney beans"], category="protein", default_unit="can"),
    # Dairy
    Ingredient(id="double-cream", name="double cream", aliases=["heavy cream", "heavy whipping cream"], category="dairy", default_unit="ml"),
    Ingredient(id="sour-cream", name="sour cream", aliases=["soured cream"], category="dairy", default_unit="ml"),
    Ingredient(id="creme-fraiche", name="creme fraiche", aliases=["crème fraîche", "creme fraîche"], category="dairy", default_unit="ml"),
    Ingredient(id="yogurt", name="yogurt", aliases=["yoghurt", "natural yogurt", "natural yoghurt", "plain yogurt", "plain yoghurt"], category="dairy", default_unit="g"),
    Ingredient(id="greek-yogurt", name="greek yogurt", aliases=["greek yoghurt", "greek-style yogurt", "greek-style yoghurt"], category="dairy", default_unit="g"),
    Ingredient(id="parmesan", name="parmesan", aliases=["parmesan cheese", "parmigiano reggiano", "parmigiano-reggiano"], category="dairy", default_unit="g"),
    Ingredient(id="feta", name="feta", aliases=["feta cheese"], category="dairy", default_unit="g"),
    Ingredient(id="cream-cheese", name="cream cheese", aliases=["full-fat cream cheese"], category="dairy", default_unit="g"),
    # Stocks, sauces and condiments
    Ingredient(id="chicken-stock", name="chicken stock", aliases=["chicken broth"], category="pantry", default_unit="ml"),
    Ingredient(id="beef-stock", name="beef stock", aliases=["beef broth"], category="pantry", default_unit="ml"),
    Ingredient(id="vegetable-stock", name="vegetable stock", aliases=["vegetable broth", "veg stock"], category="pantry", default_unit="ml"),
    Ingredient(id="soy-sauce", name="soy sauce", aliases=["light soy sauce", "soya sauce"], category="pantry", default_unit="ml"),
    Ingredient(id="fish-sauce", name="fish sauce", aliases=["nam pla"], category="pantry", default_unit="ml"),
    Ingredient(id="oyster-sauce", name="oyster sauce", aliases=[], category="pantry", default_unit="ml"),
    Ingredient(id="worcestershire-sauce", name="worcestershire sauce", aliases=[], category="pantry", default_unit="ml"),
    Ingredient(id="hot-sauce", name="hot sauce", aliases=[], category="pantry", default_unit="ml"),
    Ingredient(id="mayonnaise", name="mayonnaise", aliases=["mayo"], category="pantry", default_unit="g"),
    Ingredient(id="mustard", name="mustard", aliases=["dijon mustard", "wholegrain mustard"], category="pantry", default_unit="g"),
    Ingredient(id="tomato-puree", name="tomato puree", aliases=["tomato paste", "tomato purée"], category="pantry", default_unit="g"),
    Ingredient(id="canned-tomatoes", name="canned tomatoes", aliases=["tinned tomatoes", "chopped tomatoes", "diced tomatoes", "canned chopped tomatoes", "tinned chopped tomatoes"], category="pantry", default_unit="can"),
    Ingredient(id="coconut-milk", name="coconut milk", aliases=["tinned coconut milk", "canned coconut milk"], category="pantry", default_unit="ml"),
    Ingredient(id="red-curry-paste", name="red curry paste", aliases=["thai red curry paste"], category="pantry", default_unit="g"),
    Ingredient(id="sesame-oil", name="sesame oil", aliases=["sesame seed oil", "toasted sesame oil"], category="pantry", default_unit="ml"),
    Ingredient(id="honey", name="honey", aliases=["clear honey", "runny honey"], category="pantry", default_unit="g"),
    Ingredient(id="vinegar", name="vinegar", aliases=["white vinegar", "distilled vinegar"], category="pantry", default_unit="ml"),
    Ingredient(id="white-wine-vinegar", name="white wine vinegar", aliases=[], category="pantry", default_unit="ml"),
    Ingredient(id="red-wine-vinegar", name="red wine vinegar", aliases=[], category="pantry", default_unit="ml"),
    Ingredient(id="rice-vinegar", name="rice vinegar", aliases=["rice wine vinegar"], category="pantry", default_unit="ml"),
    Ingredient(id="cider-vinegar", name="cider vinegar", aliases=["apple cider vinegar"], category="pantry", default_unit="ml"),
    Ingredient(id="white-wine", name="white wine", aliases=["dry white wine"], category="pantry", default_unit="ml"),
    # Spices and dried herbs
    Ingredient(id="paprika", name="paprika", aliases=["sweet paprika"], category="pantry", default_unit="g"),
    Ingredient(id="cumin", name="cumin", aliases=["ground cumin", "cumin powder"], category="pantry", default_unit="g"),
    Ingredient(id="cinnamon", name="cinnamon", aliases=["ground cinnamon", "cinnamon powder"], category="pantry", default_unit="g"),
    Ingredient(id="cinnamon-stick", name="cinnamon stick", aliases=[], category="pantry", default_unit="each"),
    Ingredient(id="nutmeg", name="nutmeg", aliases=["ground nutmeg", "grated nutmeg"], category="pantry", default_unit="g"),
    Ingredient(id="allspice", name="allspice", aliases=["ground allspice"], category="pantry", default_unit="g"),
    Ingredient(id="cardamom", name="cardamom", aliases=["cardamom pods", "green cardamom", "green cardamom pods"], category="pantry", default_unit="each"),
    Ingredient(id="turmeric", name="turmeric", aliases=["ground turmeric", "turmeric powder"], category="pantry", default_unit="g"),
    Ingredient(id="ground-ginger", name="ground ginger", aliases=["ginger powder"], category="pantry", default_unit="g"),
    Ingredient(id="cayenne-pepper", name="cayenne pepper", aliases=["cayenne"], category="pantry", default_unit="g"),
    Ingredient(id="chilli-powder", name="chilli powder", aliases=["chili powder"], category="pantry", default_unit="g"),
    Ingredient(id="chilli-flakes", name="chilli flakes", aliases=["chili flakes", "red pepper flakes", "crushed red pepper", "red chilli flakes", "dried chilli flakes"], category="pantry", default_unit="g"),
    Ingredient(id="curry-powder", name="curry powder", aliases=[], category="pantry", default_unit="g"),
    Ingredient(id="garlic-powder", name="garlic powder", aliases=["granulated garlic"], category="pantry", default_unit="g"),
    Ingredient(id="cloves", name="cloves", aliases=["whole cloves"], category="pantry", default_unit="each"),
    Ingredient(id="saffron", name="saffron", aliases=["saffron threads", "saffron strands"], category="pantry", default_unit="g"),
    Ingredient(id="oregano", name="oregano", aliases=["dried oregano"], category="pantry", default_unit="g"),
    Ingredient(id="bay-leaf", name="bay leaf", aliases=["bay leaves", "dried bay leaves", "dried bay leaf"], category="pantry", default_unit="each"),
    Ingredient(id="sesame-seed", name="sesame seed", aliases=["sesame seeds", "white sesame seeds"], category="pantry", default_unit="g"),
    # Baking
    Ingredient(id="baking-powder", name="baking powder", aliases=[], category="pantry", default_unit="g"),
    Ingredient(id="baking-soda", name="baking soda", aliases=["bicarbonate of soda", "bicarb", "bicarb soda", "sodium bicarbonate"], category="pantry", default_unit="g"),
    Ingredient(id="yeast", name="yeast", aliases=["dried yeast", "dry yeast", "active dry yeast", "instant yeast", "fast action yeast", "fast-action yeast", "easy bake yeast"], category="pantry", default_unit="g"),
    Ingredient(id="self-raising-flour", name="self-raising flour", aliases=["self raising flour", "self-rising flour", "self rising flour"], category="pantry", default_unit="g"),
    Ingredient(id="bread-flour", name="bread flour", aliases=["strong white bread flour", "strong bread flour", "strong white flour", "strong flour"], category="pantry", default_unit="g"),
    Ingredient(id="cornstarch", name="cornstarch", aliases=["cornflour", "corn starch"], category="pantry", default_unit="g"),
    Ingredient(id="brown-sugar", name="brown sugar", aliases=["light brown sugar", "dark brown sugar", "soft brown sugar", "light brown soft sugar", "dark brown soft sugar", "light muscovado sugar", "dark muscovado sugar", "muscovado sugar"], category="pantry", default_unit="g"),
    Ingredient(id="icing-sugar", name="icing sugar", aliases=["powdered sugar", "confectioners sugar", "confectioners' sugar"], category="pantry", default_unit="g"),
    Ingredient(id="vanilla-extract", name="vanilla extract", aliases=["vanilla essence", "pure vanilla extract"], category="pantry", default_unit="ml"),
    Ingredient(id="cocoa-powder", name="cocoa powder", aliases=["cocoa", "unsweetened cocoa powder"], category="pantry", default_unit="g"),
    Ingredient(id="dark-chocolate", name="dark chocolate", aliases=["plain chocolate", "bittersweet chocolate"], category="pantry", default_unit="g"),
    Ingredient(id="condensed-milk", name="condensed milk", aliases=["sweetened condensed milk"], category="pantry", default_unit="can"),
    Ingredient(id="raisins", name="raisins", aliases=["raisin"], category="pantry", default_unit="g"),
    Ingredient(id="almonds", name="almonds", aliases=["almond", "whole almonds", "blanched almonds"], category="pantry", default_unit="g"),
    Ingredient(id="walnuts", name="walnuts", aliases=["walnut", "walnut halves"], category="pantry", default_unit="g"),
    Ingredient(id="peanuts", name="peanuts", aliases=["peanut", "roasted peanuts", "unsalted peanuts"], category="pantry", default_unit="g"),
    Ingredient(id="breadcrumbs", name="breadcrumbs", aliases=["bread crumbs", "dried breadcrumbs", "panko", "panko breadcrumbs"], category="pantry", default_unit="g"),
    # SKH-41 (Dec 13, 2026, ADR-058): the baking ingredients most often left unlinked in the Wikibooks baking
    # recipes. Same alias rule. Kept unlinked on purpose: plain "oats" and "oatmeal" (rolled, quick, steel-cut
    # or ground), quick or instant oats, white/milk/dark chocolate chips, sour milk, lard, black treacle,
    # corn syrup, polenta, self-rising cornmeal, and "vanilla" without its form. Yolks and whites are their own
    # ingredients: whole eggs never count as them, and they never count as eggs.
    Ingredient(id="buttermilk", name="buttermilk", aliases=["cultured buttermilk"], category="dairy", default_unit="ml"),
    Ingredient(id="shortening", name="shortening", aliases=["vegetable shortening", "white vegetable shortening", "solid vegetable shortening"], category="pantry", default_unit="g"),
    Ingredient(id="margarine", name="margarine", aliases=["hard margarine", "soft margarine", "baking margarine"], category="dairy", default_unit="g"),
    Ingredient(id="chocolate-chips", name="chocolate chips", aliases=["chocolate chip", "semi-sweet chocolate chips", "semisweet chocolate chips", "semi sweet chocolate chips", "mini chocolate chips", "mini-chocolate chips", "miniature chocolate chips", "chocolate morsels", "semi-sweet chocolate morsels"], category="pantry", default_unit="g"),
    Ingredient(id="rolled-oats", name="rolled oats", aliases=["rolled oat", "old-fashioned oats", "old fashioned oats", "old-fashioned rolled oats", "jumbo oats"], category="grain", default_unit="g"),
    Ingredient(id="cornmeal", name="cornmeal", aliases=["corn meal", "yellow cornmeal", "white cornmeal", "yellow corn meal", "white corn meal", "fine cornmeal", "fine yellow cornmeal"], category="pantry", default_unit="g"),
    Ingredient(id="molasses", name="molasses", aliases=["light molasses", "dark molasses", "unsulphured molasses", "unsulfured molasses"], category="pantry", default_unit="ml"),
    Ingredient(id="cream-of-tartar", name="cream of tartar", aliases=[], category="pantry", default_unit="g"),
    Ingredient(id="pecans", name="pecans", aliases=["pecan", "pecan halves", "pecan pieces", "pecan nuts"], category="pantry", default_unit="g"),
    Ingredient(id="golden-syrup", name="golden syrup", aliases=[], category="pantry", default_unit="ml"),
    Ingredient(id="egg-yolk", name="egg yolk", aliases=["egg yolks", "yolk", "yolks"], category="protein", default_unit="each"),
    Ingredient(id="egg-white", name="egg white", aliases=["egg whites"], category="protein", default_unit="each"),
    # Grains and pastry
    Ingredient(id="rice-noodles", name="rice noodles", aliases=["rice stick noodles", "flat rice noodles"], category="grain", default_unit="g"),
    Ingredient(id="puff-pastry", name="puff pastry", aliases=["ready-rolled puff pastry", "all-butter puff pastry"], category="grain", default_unit="g"),
    Ingredient(id="pita-bread", name="pita bread", aliases=["pitta bread", "pita", "pitta"], category="grain", default_unit="each"),
]

BY_ID: dict[str, Ingredient] = {i.id: i for i in INGREDIENTS}


def clean_text(value: str) -> str:
    """Lowercase and collapse whitespace."""
    return " ".join(value.strip().lower().split())


def _build_lookup() -> dict[str, str]:
    lookup: dict[str, str] = {}
    for ing in INGREDIENTS:
        for key in [ing.id, ing.name, *ing.aliases]:
            k = clean_text(key)
            if k in lookup and lookup[k] != ing.id:
                raise ValueError(f"catalog alias '{k}' maps to both {lookup[k]} and {ing.id}")
            lookup[k] = ing.id
            lookup[k.replace("-", " ")] = ing.id
    return lookup


_LOOKUP = _build_lookup()


def _singular_forms(word: str) -> list[str]:
    """Candidate singulars for the last word only: berries→berry, tomatoes→tomato, bananas→banana."""
    forms = []
    if word.endswith("ies") and len(word) > 4:
        forms.append(word[:-3] + "y")
    if word.endswith("oes") and len(word) > 4:
        forms.append(word[:-2])
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        forms.append(word[:-1])
    return forms


def lookup_id(text: str) -> Optional[str]:
    """Map free text to a catalog id, or None if unmapped.

    Exact match on the cleaned text first. Otherwise, if the last word looks plural, its singular
    is tried; it maps only when that singular is *exactly* a catalog name or alias, so this can
    never produce a fuzzy or partial match.
    """
    key = clean_text(text)
    if key in _LOOKUP:
        return _LOOKUP[key]
    head, _, last = key.rpartition(" ")
    for form in _singular_forms(last):
        hit = _LOOKUP.get(f"{head} {form}" if head else form)
        if hit is not None:
            return hit
    return None


def is_known_id(ingredient_id: str) -> bool:
    return ingredient_id in BY_ID
