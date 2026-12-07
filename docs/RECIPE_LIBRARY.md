# Recipe library

Recipes stored on the device so discovery can search a provider's whole catalog, including offline. Decision record: ADR-054. Backlog: SKH-37a.

**Status (Dec 6, 2026):** slice 1 is implemented and tested on the Mac. It is **not on the Pi**. It stores TheMealDB's full catalog (793 recipes) in SQLite.

Planned next slices:
- **Slice 2:** a bigger ingredient catalog for matching.
- **Slice 3:** separate meal-occasion, cuisine and dish-category filters.

## What it changes
| | Before (live TheMealDB, ADR-041) | With the library |
|---|---|---|
| Recipes considered per search | At most 8 (4 ingredient searches, 8 lookups) | All 793 stored recipes, of which the best 60 are passed to matching |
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

## Schema (version 1)
| Table | Key | Purpose |
|---|---|---|
| `library_meta` | `meta_key` | `schema_version`; `derived:<provider>`, a fingerprint of the rules the derived rows were built with |
| `source_records` | `(provider, provider_recipe_id)` | The provider's record unchanged (`payload` JSON text), plus `content_hash` and `retrieved_at`. The source of truth |
| `recipes` | `recipe_id` (`provider:id`), unique `(provider, provider_recipe_id)` | Derived canonical recipe. `document` is the full `Recipe` JSON (see DATA_MODELS.md); the other columns are search and listing copies: title, language, servings, total minutes, `instructions_allowed`, provider and original URLs, licence, ingredient count, linked count |
| `recipe_ingredients` | `(recipe_id, position)` | Display name and catalog `ingredient_id` (NULL means "can't check"; never guessed). Indexed by `ingredient_id` |
| `recipe_tags` | `(recipe_id, facet, tag_value)` | `facet` is `meal_type` or `cuisine` (slice 3 adds `occasion` and `dish`). `basis` is `provider` (the provider's own classification) or `rule` (a documented rule). No tag means unknown |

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
