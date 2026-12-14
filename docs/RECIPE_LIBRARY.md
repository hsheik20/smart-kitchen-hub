# Recipe library

Recipes stored on the device so discovery can search a provider's whole catalog, including offline. Decision record: ADR-054. Backlog: SKH-37a.

**Status (Dec 6, 2026):** slices 1–3 are implemented and tested on the Mac. They are **not on the Pi**. Slice 1 stores TheMealDB's full catalog (793 recipes) in SQLite. Slice 2 (ADR-055) adds a 130-ingredient catalog, schema version 2, and a preselection that follows matching's order. Slice 3 (ADR-056) adds occasion, cuisine and dish tags, each stored with its basis.


## What it changes
| | Before (live TheMealDB, ADR-041) | With the library |
|---|---|---|
| Recipes considered per search | At most 8 (4 ingredient searches, 8 lookups) | All 793 stored recipes. The best 60, in matching's own order, are passed to matching; with an empty kitchen and a filter, the whole filter (up to 200) |
| Cuisine or meal-type browse, empty kitchen | Live category or area lists | The same filters, answered from storage |
| Offline | Only sample recipes, plus recipes cached in memory | Every stored recipe: discovery, recipe page, guided cooking |
| Recipe ids | `themealdb:52956` | Unchanged |

Unchanged:
- cookable-first ranking and ingredient matching (`matching.py`);
- the source policy (blocked publishers stay link-only);
- Gordon, split screen and phone scanning.

## Layers
```
import_themealdb.py   fetch from the official API → SourceRecord (raw JSON, hash, time)   no database
derive.py             SourceRecord → Recipe (existing parser) → DerivedRecipe rows         pure
repository.py         RecipeRepository interface + plain records                         no SQL
sqlite_store.py       SQLite implementation (only file that imports sqlite3)
sql.py                every SQL statement, portable to PostgreSQL
service.py            RecipeLibrary: import, rebuild, candidates, get (uses the interface only)
provider.py           StoredFirstProvider: library first, live provider as fallback
```

How a search flows: discovery calls `RecipeRegistry.candidates()`, then `StoredFirstProvider`, then `RecipeLibrary.candidates()`, then `RecipeRepository.find_candidates()`. That returns ids, which are loaded as `Recipe` objects, and `matching.py` ranks them. The database only preselects candidates. It never decides the final order.

## Schema (version 4)
| Table | Key | Purpose |
|---|---|---|
| `library_meta` | `meta_key` | `schema_version`; `derived:<provider>`, a fingerprint of the rules the derived rows were built with |
| `source_records` | `(provider, provider_recipe_id)` | The provider's record unchanged (`payload` JSON text), plus `content_hash` and `retrieved_at`. The source of truth |
| `recipes` | `recipe_id` (`provider:id`), unique `(provider, provider_recipe_id)` | Derived canonical recipe. `document` is the full `Recipe` JSON (see DATA_MODELS.md); the other columns are search and listing copies: title, language, servings, total minutes, `instructions_allowed`, provider and original URLs, licence, ingredient count, linked count, `distinctive_count` (linked non-staple required lines, v2), `required_count` and `required_linked_count` (non-optional lines, and those linked to the catalog; v3), `search_title` (the title folded for name search, v4) |
| `recipe_ingredients` | `(recipe_id, position)` | Display name, catalog `ingredient_id` (NULL means "can't check"; never guessed) `is_staple` (v2) and `is_optional` (v3). Indexed by `ingredient_id` |
| `recipe_tags` | `(recipe_id, facet, tag_value)` | `facet` is `meal_type`, `cuisine`, `occasion` or `dish` (ADR-056). `basis` is `provider` (the provider's own classification) or `rule` (a documented rule). No tag means unknown |

**Upgrades:** `sql.MIGRATIONS` maps a schema version to the portable statements that reach the next one (v1 → v2 and v2 → v3: `ALTER TABLE … ADD COLUMN … DEFAULT 0`; v3 → v4: `ALTER TABLE recipes ADD COLUMN search_title TEXT`). After an upgrade, derived rows are rebuilt offline; source records are never touched.

**Which recipes are candidates:**
- **With a meal, cuisine or dish filter** (since Dec 14, ADR-060): every recipe in the filter, up to 500 per source, whether or not it uses My Kitchen.
- **With a name search** (since Dec 14, ADR-061): every recipe whose `search_title` contains each search word at the start of a word, up to 500 per source, whatever My Kitchen holds.
- **Without a filter or search:** only recipes that use at least one non-staple kitchen ingredient, up to 60 per source.

Either way they are ordered as below.

**Candidate order:** the database preselects in matching.py's own sort key, so the limit can't drop a better match. Only required lines count; optional lines are ignored, as in matching:
1. coverage group;
2. cookable now (staples count unless "assume pantry staples" is on);
3. uses 2+ kitchen ingredients;
4. match %, a whole number rounded half up, as matching computes it;
5. fewer can't-check lines;
6. fewer missing;
7. shorter total time, unknown last;
8. title, then recipe id.

The database can't know three things, so it doesn't order on them: amounts (shortages), special equipment (no stored recipe has any) and kitchen items matched by exact name at match time.

Since Dec 13 (ADR-059) the top 10 shown is identical to matching every stored recipe in 16 test kitchen scenarios. Before then, the last keys differed ("most kitchen ingredients used" instead of 5–8, with optional lines counted), and in a baking kitchen the four best ready-to-cook recipes were cut off.

**Types:**
- Only `TEXT` and `INTEGER` are used.
- Booleans are 0 or 1.
- Times are ISO-8601 UTC text.

**Derived rows are rebuilt automatically.** `derive.fingerprint()` hashes the files that decide matching and tags: the catalog, aliases, parser, source policy, filter vocabulary and models. When any of them changes, the backend rebuilds the derived rows from `source_records` at startup. This happens offline and fetches nothing. You can also run it by hand with `python -m app.library rebuild themealdb`.

## Running it
| | |
|---|---|
| Setting | `SKH_RECIPE_LIBRARY=/absolute/path/recipes.sqlite3`: absolute and ending in `.sqlite3`. Unset means off: tests, CI and Render are unchanged. TheMealDB must also be in `SKH_RECIPE_SOURCES` |
| Fill or refresh | `cd backend && SKH_RECIPE_LIBRARY=… .venv/bin/python -m app.library sync themealdb`. On Dec 6 this took about 30 s: 26 letter searches, 15 category requests and 3 lookups, 0.5 s apart. It prints counts only |
| Check | `… python -m app.library status` |
| Pi location (proposed) | `~/.local/share/smart-kitchen-hub/recipes.sqlite3` (about 8.5 MB). Back it up with the other Pi backups. It can always be downloaded again |

**Safety rules:**
- A record that doesn't parse into a valid recipe is rejected before anything is saved.
- An empty download changes nothing.
- Recipes TheMealDB no longer lists are removed only after a complete download that keeps at least 90% of the library.
- Tiny Plates may not be stored (its terms ask for limited caching), so the import refuses it.
- A database file that can't be opened is logged and left out: the app starts with live sources.

**Rights:**
- TheMealDB's terms (read Dec 6, last updated 01/07/2025) say: "You can scrape, copy and modify any content returned from the API, as long as you use the official end points. Please do not scrape our website."
- Only official API endpoints are called.
- The database file stays on the device. `*.sqlite3` and its WAL files are git-ignored, and the file is never redistributed.
- Attribution is unchanged: the provider page and the original source link.

## Wikibooks Cookbook (ADR-058; imported on the Mac Dec 13, not on the Pi)
- **Source:** baking recipes, **CC BY-SA 4.0**. Stored as raw page records: page id, title, revision, categories, wikitext and the baking category each was found through. Recipes are derived offline, like TheMealDB's.
- **IDs:** `wikibooks:<pageid>`. The source link is the exact revision; the licence note names "Wikibooks contributors" and links the page history. Images are never used.
- **Check before importing:** `python -m app.library --db … sync wikibooks --dry-run` downloads through the official API and prints the usable count and rejection reasons, storing nothing.
  - `--limit N` and `--titles-file F` fetch only part of the set; such a download is marked incomplete.
  - Without `--dry-run`, the recipes are stored.
- **Turn on:** add `wikibooks` to `SKH_RECIPE_SOURCES`. Without the library, or before a download, the source reports "off" with the reason.
- **Mac library (Dec 13):** `~/.local/share/smart-kitchen-hub/recipes.sqlite3`, the same path as on the Pi. It holds 1,434 recipes (TheMealDB 793, Wikibooks 641) in 16.6 MB. The full `sync wikibooks` took 2 min 8 s: 647 pages in 76 requests, 641 stored, 6 rejected.
- **Quality gate:** at least 2 usable steps, and at least 3 ingredient lines, or 2 when the Ingredients section is a complete bulleted list.
- **Baking types:** come from Wikibooks' categories, except that pancakes, waffles and crêpes are not shown under Bread, and fried or steamed dishes are not shown under any Baking filter, unless Wikibooks also files them as bread or as baked (ADR-058).

## Moving to PostgreSQL later (Supabase or Neon)
Nothing in discovery, filtering, matching or ranking changes. Steps:
1. **Write a second repository.** Add `PostgresRecipeRepository` implementing `RecipeRepository`, for example with psycopg.
   - **SQL:** reuse `sql.SCHEMA` and the statements as they are, converting placeholders with `sql.to_format_params()`.
   - **Already portable:** the statements use `ON CONFLICT … DO UPDATE`, explicit child deletes, and no FTS5, JSON functions, PRAGMA or ROWID. `tests/test_library.py` enforces this.
   - **Optional upgrades:** change `document` and `payload` to `JSONB`, `retrieved_at` to `TIMESTAMPTZ`, and `instructions_allowed` to `BOOLEAN`. The repository converts values, so the records stay the same.
2. **Run the shared tests against it.** Run the repository tests in `tests/test_library.py` against a disposable PostgreSQL database. Parametrize the `lib` fixture over both implementations.
3. **Copy the data.** Read `iter_source_records()` from SQLite and call `save_source_records()` on PostgreSQL, then `rebuild()`. Recipe ids are portable (`provider:id`), so saved links, the cook-progress keys in browser storage, and Gordon's context keep working.
4. **Switch the setting.** Select the repository by configuration, for example `SKH_RECIPE_DB=postgres://…`, with the URL held in a secret environment file and never committed. The Hub needs internet for discovery then, unless step 5 is done.
5. **Keep SQLite as the offline cache.** Keep the SQLite repository on the Pi as a read replica:
   - when the Hub is online, it copies changed `source_records` (by `content_hash`) from PostgreSQL into SQLite;
   - discovery always reads SQLite.
   Because both stores take the same records, the cloud store doesn't change the app logic.

**Before any hosted or multi-device setup:**
- **Authentication comes first** (CLAUDE.md rule 10).
- **Hosting limits to plan around** (checked Dec 6, 2026):
  - Supabase's free plan pauses a project after about a week of low activity.
  - Neon's free plan sleeps after 5 minutes idle and wakes on the next query.
