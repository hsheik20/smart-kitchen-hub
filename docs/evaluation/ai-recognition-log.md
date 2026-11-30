# AI ingredient recognition — test log (M4.1)

Records what real AI recognition (ADR-037) gets right and wrong on actual photos taken with the Smart Kitchen Hub. **Only record real observations from physical tests.** Don't enter simulated results here (the "Simulated demo" mode doesn't look at the photo), and leave a row out rather than estimating it.

## How to run a test
1. On the Pi: Add ingredients → **From a photo** → switch **Recognition** to **Real AI (Claude)**.
2. Place the items, then **Take photo**. You can use **Choose photo** instead; if you do, write "upload" in the Source column.
3. Copy the **AI RESULTS** box into the row: every item, whether it's marked *seen* or *unsure*, and any photo note.
4. Compare with what was really in the photo, then fill in the last columns. Saving to My Kitchen is optional and doesn't affect the log.

## What the columns mean
- **Actually in the photo:** every food item that was visible, named the way you'd say it.
- **AI: seen / AI: unsure:** items exactly as the app listed them, split by the app's label.
- **Correct:** AI items that match something really in the photo. A reasonable equivalent name counts, such as "courgette" for "zucchini" or "bottled water" for a water bottle. Mark *(unsure)* after a correct item the AI flagged as unsure.
- **Missed:** items really in the photo that the AI didn't list at all.
- **False:** AI items that weren't in the photo, or that name the wrong food (for example "lemon" for a lime). Mark *(unsure)* where it applies.
- **Conditions:** lighting (daylight, overhead light, dim), distance, angle, glare, clutter, packaging vs. loose produce, and the app's photo note if it showed one.

Model and effort come from the results box header and the device setup (default `claude-opus-5-5`, effort `low`). Record them if they change between tests.

## Log

| # | Date | Source (camera / upload) | Actually in the photo | AI: seen | AI: unsure | Correct | Missed | False | Conditions | Notes |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Nov 29, 2026 | Not recorded | Kirkland purified water bottle | Returned **purified water** (seen/unsure label not recorded) | — | purified water | None reported | None reported | Some blurriness | Shown as "not in catalog": the catalog has no water entry, so the name was kept unmapped as designed |
| 2 | Nov 29, 2026 | Not recorded | Orange | Returned **orange** (seen/unsure label not recorded) | — | orange | None reported | None reported | Motion blur, glare, close-up framing | Correct despite the blur and glare |
| 3 | Nov 29, 2026 | Not recorded | Orange and banana | Not recorded | Not recorded | Not recorded | Not recorded | Not recorded | Not recorded | Tested, but the AI's output wasn't recorded, so no accuracy result is claimed. Repeat and record it |
| 4 |  |  |  |  |  |  |  |  |  |  |
| 5 |  |  |  |  |  |  |  |  |  |  |

Suggested set for a first round: a single packaged item with a readable label, a single loose produce item, three or four mixed items together, the same mix in dim light, and a photo with no food in it.

## Summary (first round, Nov 29, 2026; owner-reported)
Device: Raspberry Pi 5 touchscreen app, Real AI (Claude) mode, model `claude-opus-5-5`, effort `low` (the default setup).

- Photos tested: 3 (results recorded for 2).
- Single-item scans:
  - The water bottle (row 1) was identified correctly despite some blur.
  - The orange (row 2) was identified correctly despite motion blur, glare and close-up framing.
  - For both, the seen/unsure label and any other listed items weren't recorded. No missed or false items were reported.
- Mixed scan: orange and banana (row 3) was tested, but no result was recorded. **No accuracy figure is claimed for it.**
- Not yet tested: a readable packaged label beyond the water bottle, three or four mixed items, dim light, and a photo with no food.
- Patterns: too few recorded scans to draw conclusions. A total and a percentage will only be added once more rows are complete.
- Errors or failed scans: none reported.
