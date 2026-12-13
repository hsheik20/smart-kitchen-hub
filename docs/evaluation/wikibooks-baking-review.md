# Wikibooks baking recipes: manual review (SKH-41, ADR-058)

**Reviewed Dec 10, 2026.** 40 recipes: 5 from each baking type and 5 in table layout, chosen with a fixed random seed (20261210) from the 636 usable pages of the dry run.

**Method:**
- I read every ingredient line (catalog link, amount, unit, measure text), the tags and their sources, the step count and the attribution.
- Findings were fixed in the parser, and all 40 were re-checked with the final code.
- I also checked all 636 automatically, flagging any linked line whose name contains a word that often means a different product (juice, zest, extract, powder, stock, syrup, soy, buttermilk…). **No false link was found** in the review or the sweep.

**Results:** 40/40 parse. 347 ingredient lines, of which 237 (68%) are linked to the catalog and 281 (81%) have an exact amount. Every recipe has steps.

| Type | Recipe | Lines | Linked | Amounts | Steps | Findings |
|---|---|---:|---:|---:|---:|---|
| bread | Stollen | 16 | 10 | 14 | 19 | Found nested brackets breaking links ("sugar (3 oz (85 g))") and weight-only rows left without amounts. Both fixed. |
| bread | Masa (Hausa Rice Pancake) | 6 | 6 | 4 | 8 | "uncooked rice" did not link. Fixed ("uncooked" is a preparation word). |
| bread | Dhokla (Steamed Black Gram Bread) | 11 | 7 | 9 | 12 | "finely-chopped coriander" did not link. Fixed. "soda bicarbonate" stays unlinked (unusual wording). |
| bread | Lahoh (Spongy Flatbread) I | 6 | 2 | 5 | 9 | Lukewarm and cold water lines merge to 3½ cups (correct). Wheat or sorghum flour stays unlinked (correct). |
| bread | Kesra (Algerian Semolina Flatbread) | 4 | 3 | 4 | 8 | OK. Semolina is not in the catalog. |
| cake | Holland Tea Cakes | 6 | 5 | 3 | 6 | "1 stick butter" kept unknown (correct). The title rule adds Cake to Wikibooks' Cookies; acceptable. |
| cake | Chocolate Marmalade Layer Cake | 8 | 7 | 6 | 11 | OK. |
| cake | Oatmeal Stout Brownies | 13 | 7 | 12 | 9 | "unsalted room temperature butter" did not link. Fixed. "Superfine or granulated sugar" stays unlinked (first-option rule). |
| cake | Lolly Cake | 6 | 3 | 4 | 9 | OK. "120 g (1.5 sticks) butter" gives 120 g. |
| cake | Honey Mug Cake | 10 | 4 | 3 | 6 | Two honey lines (one without an amount) merge with the total unknown (correct). |
| cookies | Cake Mix Cookies | 4 | 2 | 1 | 4 | OK. The butter-or-oil range stays unknown. |
| cookies | Vanillekipferl (Almond Crescent Cookies) | 8 | 5 | 5 | 10 | Icing sugar 100 g + 60 g = 160 g (correct). Ground almonds stay unlinked, as for TheMealDB. |
| cookies | Hermits | 12 | 9 | 12 | 8 | OK. Ground cloves stay unlinked (the catalog's cloves are whole cloves). |
| cookies | Oatmeal Chocolate Chip Cookies III | 10 | 8 | 8 | 8 | OK. "1 cup plus 2 tbsp flour" is linked, amount unknown. |
| cookies | Soft Spice Cookie | 13 | 8 | 10 | 7 | "tbl" was not read as tablespoon. Fixed. "2–3 cups flour" stays unknown. |
| pastry | Chess Pie | 6 | 4 | 4 | 6 | OK. |
| pastry | Potato Pie | 6 | 6 | 3 | 5 | OK (savoury pie, listed under pies and pastries by Wikibooks). |
| pastry | Rice Modak (Coconut Pastries) II | 10 | 4 | 8 | 10 | The title rule adds Rice to a rice-flour dumpling. Minor, left as a known limitation. |
| pastry | Sunglow Motel-Cafe Pickle Pie | 10 | 5 | 8 | 4 | OK. "1 cup + 2 tbsp light cream" stays unknown. |
| pastry | Sopaipillas (Latin American Fried Dough) | 6 | 5 | 5 | 6 | OK. Fried, but listed under pastries by Wikibooks. |
| pie | Chocolate Pecan Pie | 9 | 5 | 8 | 20 | OK (table layout). |
| pie | Simple Chocolate Cheese Pie | 5 | 3 | 4 | 5 | OK. |
| pie | Sugar Pie | 7 | 5 | 5 | 5 | OK. Whipping cream stays unlinked (not double cream). |
| pie | Zucchini Pie | 14 | 13 | 14 | 7 | Two "½ tsp salt" lines merge to 1 tsp (correct). Mozzarella is cheese. |
| pie | Apple Pie II | 11 | 7 | 7 | 16 | 8 oz flour + ¼ cup flour stays unknown (no mass↔volume). Water 2 tbsp + 2 cups = 34 tbsp: correct but in an awkward unit. |
| muffins | Orange Chocolate Chip Muffins | 9 | 5 | 9 | 5 | "Milk chocolate chips" is not milk (correct). |
| muffins | Oatmeal Muffins | 10 | 6 | 10 | 6 | OK. Buttermilk and coconut stay unlinked. |
| muffins | Yogurt Cupcakes (Vegan) | 16 | 9 | 11 | 7 | "Vanilla soy yogurt" is not yogurt, and soy milk is not milk (correct). Vegan and vegetarian come from Wikibooks. |
| muffins | Plain Scones | 8 | 6 | 6 | 7 | OK. The heavy-cream range stays unknown; cake flour stays unlinked. |
| muffins | Banana Chip Muffins | 8 | 6 | 8 | 4 | OK. |
| brownies | Cherry Brownies | 11 | 7 | 11 | 9 | Eggs 2 + 1 = 3 (correct). |
| brownies | Flapjacks (Lower-sugar) | 5 | 3 | 5 | 6 | OK. Golden syrup and rolled oats stay unlinked. |
| brownies | Cake Brownies | 9 | 8 | 9 | 5 | OK. |
| brownies | Flapjacks | 4 | 1 | 4 | 7 | OK. Listed under cookies by Wikibooks; the title rule adds Brownies & Bars. |
| brownies | Egg White Carrot Brownies | 9 | 7 | 7 | 5 | OK. Egg whites stay unlinked. |
| table layout | Slow Cooker Soda Bread with Spring Herbs | 10 | 8 | 9 | 12 | OK (table). "1 cup plus 2 tablespoons buttermilk" stays unknown. |
| table layout | Banana Bread I | 9 | 8 | 9 | 5 | OK (table). Listed under cake by Wikibooks, plus Bread from the title. |
| table layout | Oven Pancakes | 9 | 8 | 9 | 5 | OK (table). Listed under bread by Wikibooks. |
| table layout | Italian Bread | 8 | 7 | 6 | 16 | OK (table). A "14 g g" typo comes from the page itself. |
| table layout | Plain Bagels | 5 | 5 | 2 | 6 | Section rows ("Dough", "Boiling") were read as ingredients, and "+" and temperatures blocked links. All fixed. |

**Fixed during the review:**
1. Nested brackets.
2. Weight-only table rows.
3. Section rows in tables.
4. Unquoted table cell attributes.
5. Preparation words: "uncooked", "unsalted", "finely-chopped", "very", "cool", "lukewarm", "unbleached", "ripe".
6. Units: "tbl", "fluid", "gallon", "parts".
7. "+" and "plus" in amounts.
8. Trailing temperatures.
9. "… for brushing".
10. Amounts were repeated inside ingredient names; name and measure are now separate, as for TheMealDB.

Earlier, on the prototype, the review also caught the most important rule: Wikibooks' ingredient links name the base ingredient ("ground ginger" links to *Ginger*), so links never decide the match.

**Known limitations, all conservative (unknown rather than wrong):**
- "X or Y" lines link only the first option, so "superfine or granulated sugar" stays unlinked.
- Merged amounts are expressed in the first line's unit (34 tbsp).
- Title rules can over-tag in rare cases (Rice Modak).
- ~~Wikibooks' own categories are used as given (pancakes under bread, fried sopaipillas under pastries).~~ Addressed on Dec 13; see below.


## Follow-up review (Dec 13, owner decisions)
Checked against all 647 downloaded pages (stored locally, not in the repository).

**Short recipes (ingredient minimum 3 → 2, complete lists only):**
- **Admitted (2):**
  - Two-Ingredient Brownies: eggs and chocolate hazelnut spread, 8 steps.
  - Marshmallow Rice Squares I: marshmallows and puffed cereal, 4 steps.

  Both lists are complete and the instructions usable.
- **Still rejected (6):**
  - an index page ("Chocolate Chip Cookies") and a menu page ("Perfect Three Course Dinner"), with no ingredient list;
  - Banana Bread III, whose ingredients are under a "Procedures" heading on the page itself;
  - Matzo, which gives only a flour-to-water ratio in prose;
  - Meringue Cookies II, with one line ("meringue, as needed");
  - Pineapple Upside-Down Cake I, which has no steps.
- **Recovered by the table fix (3):** Linzer Torte Bar Cookies and Rich Biscuits (header row after `|-`), and Black Forest Cake II (several tables under sub-headings).

**New catalog entries:** every ingredient line they link (273 Wikibooks lines and 80 TheMealDB lines in the Mac library) was listed and read.
- No false links.
- Examples that link correctly: "margarine or butter" → margarine, "cultured buttermilk" → buttermilk, "chopped pecans" → pecans, "semi-sweet chocolate morsels or chocolate chips" → chocolate chips, "large yolks (reserve whites for meringue)" → egg yolk.
- Examples that stay unlinked as intended: "vanilla" (43 lines), "vanilla sugar", "oatmeal", "quick-cooking oats", "white chocolate chips", "black treacle", "pomegranate molasses", "sour milk or buttermilk" (first option only).

**Category review:** Wikibooks' categories were compared with the titles of every page under a baking type.
- **Changes (by Wikibooks' own categories only):**
  - 60+ pancakes, waffles and crêpes no longer appear under Bread;
  - deep-fried, fried, fritter and steamed dishes no longer appear under any Baking filter. Examples: sopaipillas, buñuelos, doughnuts, oliebollen, crullers, fried apple pies, fry bread, puri, bhatoora, dhokla, idli-style steamed breads.
- **Exceptions:**
  - pages Wikibooks also files directly under bread or flatbread keep Bread: dosa, lahoh, lefse, appam, baghrir, mhadjeb;
  - pages it also lists as baked keep their type: börek and pasties.
- **Accepted trade-off:** a few dishes that are pastries by name (Empanada, Cannoli, Fleischkrapfen) are only listed as fried on Wikibooks, so they leave Pastries.
- **Left as given:** "no-bake" and microwave cakes and cookies stay under Cake and Cookies, because they are cakes and cookies.
