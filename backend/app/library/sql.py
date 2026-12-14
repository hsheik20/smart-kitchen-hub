"""SQL for the recipe library, written to run unchanged on SQLite (>= 3.24) and PostgreSQL (ADR-054).

Portability rules (checked by tests/test_library.py):
- standard types only: TEXT and INTEGER. Booleans are 0/1 INTEGER and times are ISO-8601 UTC TEXT,
  so values read back identically on both databases;
- upserts use `INSERT ... ON CONFLICT (...) DO UPDATE`, which both support;
- no FTS5, JSON functions, `INSERT OR ...`, `AUTOINCREMENT`, ROWID or PRAGMA here (SQLite connection
  settings live in sqlite_store.py only);
- child rows are deleted explicitly instead of relying on ON DELETE CASCADE (SQLite needs a PRAGMA for it);
- placeholders are qmark (`?`). A PostgreSQL driver with format placeholders uses `to_format_params()`.
"""
from __future__ import annotations

SCHEMA_VERSION = "4"

SCHEMA: tuple[str, ...] = (
    """CREATE TABLE IF NOT EXISTS library_meta (
        meta_key   TEXT PRIMARY KEY,
        meta_value TEXT NOT NULL
    )""",
    # What a provider returned, unchanged. The source of truth for rebuilding derived rows offline.
    """CREATE TABLE IF NOT EXISTS source_records (
        provider           TEXT NOT NULL,
        provider_recipe_id TEXT NOT NULL,
        payload            TEXT NOT NULL,
        content_hash       TEXT NOT NULL,
        retrieved_at       TEXT NOT NULL,
        PRIMARY KEY (provider, provider_recipe_id)
    )""",
    # Canonical recipes (derived). `document` is the full Recipe JSON; other columns are for search and listing.
    """CREATE TABLE IF NOT EXISTS recipes (
        recipe_id            TEXT PRIMARY KEY,
        provider             TEXT NOT NULL,
        provider_recipe_id   TEXT NOT NULL,
        title                TEXT NOT NULL,
        language             TEXT,
        servings             INTEGER,
        total_minutes        INTEGER,
        instructions_allowed INTEGER NOT NULL,
        provider_url         TEXT,
        original_url         TEXT,
        license              TEXT,
        ingredient_count     INTEGER NOT NULL,
        linked_count         INTEGER NOT NULL,
        distinctive_count    INTEGER NOT NULL DEFAULT 0,
        required_count       INTEGER NOT NULL DEFAULT 0,
        required_linked_count INTEGER NOT NULL DEFAULT 0,
        search_title         TEXT,
        retrieved_at         TEXT NOT NULL,
        document             TEXT NOT NULL,
        UNIQUE (provider, provider_recipe_id)
    )""",
    """CREATE TABLE IF NOT EXISTS recipe_ingredients (
        recipe_id     TEXT NOT NULL REFERENCES recipes (recipe_id),
        position      INTEGER NOT NULL,
        display_name  TEXT NOT NULL,
        ingredient_id TEXT,
        is_staple     INTEGER NOT NULL DEFAULT 0,
        is_optional   INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (recipe_id, position)
    )""",
    "CREATE INDEX IF NOT EXISTS recipe_ingredients_by_ingredient ON recipe_ingredients (ingredient_id, recipe_id)",
    """CREATE TABLE IF NOT EXISTS recipe_tags (
        recipe_id TEXT NOT NULL REFERENCES recipes (recipe_id),
        facet     TEXT NOT NULL,
        tag_value TEXT NOT NULL,
        basis     TEXT NOT NULL,
        PRIMARY KEY (recipe_id, facet, tag_value)
    )""",
    "CREATE INDEX IF NOT EXISTS recipe_tags_by_value ON recipe_tags (facet, tag_value, recipe_id)",
    "CREATE INDEX IF NOT EXISTS recipes_by_provider ON recipes (provider)",
)

# Schema upgrades, from version → statements that reach the next version. Derived rows are rebuilt after
# any upgrade (their fingerprints are cleared), so only columns need adding; source records are untouched.
MIGRATIONS: dict[str, tuple[str, ...]] = {
    "1": ("ALTER TABLE recipes ADD COLUMN distinctive_count INTEGER NOT NULL DEFAULT 0",          # v2, Dec 6 (SKH-37b)
          "ALTER TABLE recipe_ingredients ADD COLUMN is_staple INTEGER NOT NULL DEFAULT 0"),
    "2": ("ALTER TABLE recipes ADD COLUMN required_count INTEGER NOT NULL DEFAULT 0",              # v3, Dec 13 (ADR-059)
          "ALTER TABLE recipes ADD COLUMN required_linked_count INTEGER NOT NULL DEFAULT 0",
          "ALTER TABLE recipe_ingredients ADD COLUMN is_optional INTEGER NOT NULL DEFAULT 0"),
    "3": ("ALTER TABLE recipes ADD COLUMN search_title TEXT",),                   # v4, Dec 14 (ADR-061)
}
CLEAR_DERIVED_FINGERPRINTS = "DELETE FROM library_meta WHERE meta_key LIKE ?"
SET_SCHEMA_VERSION = "UPDATE library_meta SET meta_value = ? WHERE meta_key = ?"

GET_META = "SELECT meta_value FROM library_meta WHERE meta_key = ?"
PUT_META = ("INSERT INTO library_meta (meta_key, meta_value) VALUES (?, ?) "
            "ON CONFLICT (meta_key) DO UPDATE SET meta_value = excluded.meta_value")

SOURCE_HASHES = "SELECT provider_recipe_id, content_hash FROM source_records WHERE provider = ?"
UPSERT_SOURCE = ("INSERT INTO source_records (provider, provider_recipe_id, payload, content_hash, retrieved_at) "
                 "VALUES (?, ?, ?, ?, ?) "
                 "ON CONFLICT (provider, provider_recipe_id) DO UPDATE SET payload = excluded.payload, "
                 "content_hash = excluded.content_hash, retrieved_at = excluded.retrieved_at")
TOUCH_SOURCE = "UPDATE source_records SET retrieved_at = ? WHERE provider = ? AND provider_recipe_id = ?"
DELETE_SOURCE = "DELETE FROM source_records WHERE provider = ? AND provider_recipe_id = ?"
ITER_SOURCES = ("SELECT provider, provider_recipe_id, payload, content_hash, retrieved_at FROM source_records "
                "WHERE provider = ? ORDER BY provider_recipe_id")

DELETE_TAGS_OF_PROVIDER = "DELETE FROM recipe_tags WHERE recipe_id IN (SELECT recipe_id FROM recipes WHERE provider = ?)"
DELETE_INGREDIENTS_OF_PROVIDER = ("DELETE FROM recipe_ingredients WHERE recipe_id IN "
                                  "(SELECT recipe_id FROM recipes WHERE provider = ?)")
DELETE_RECIPES_OF_PROVIDER = "DELETE FROM recipes WHERE provider = ?"
DELETE_TAGS_OF_RECIPE = "DELETE FROM recipe_tags WHERE recipe_id = ?"
DELETE_INGREDIENTS_OF_RECIPE = "DELETE FROM recipe_ingredients WHERE recipe_id = ?"
DELETE_RECIPE = "DELETE FROM recipes WHERE recipe_id = ?"

INSERT_RECIPE = ("INSERT INTO recipes (recipe_id, provider, provider_recipe_id, title, language, servings, total_minutes, "
                 "instructions_allowed, provider_url, original_url, license, ingredient_count, linked_count, "
                 "distinctive_count, required_count, required_linked_count, search_title, retrieved_at, document) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
INSERT_INGREDIENT = ("INSERT INTO recipe_ingredients (recipe_id, position, display_name, ingredient_id, is_staple, is_optional) "
                     "VALUES (?, ?, ?, ?, ?, ?)")
INSERT_TAG = "INSERT INTO recipe_tags (recipe_id, facet, tag_value, basis) VALUES (?, ?, ?, ?)"

GET_DOCUMENT = "SELECT document FROM recipes WHERE recipe_id = ?"
COUNT_SOURCES = "SELECT COUNT(*), MAX(retrieved_at) FROM source_records WHERE provider = ?"
COUNT_RECIPES = "SELECT COUNT(*) FROM recipes WHERE provider = ?"
PROVIDERS = "SELECT DISTINCT provider FROM source_records ORDER BY provider"

_TAG_FILTER = ("EXISTS (SELECT 1 FROM recipe_tags t WHERE t.recipe_id = r.recipe_id "
               "AND t.facet = ? AND t.tag_value = ?)")


# Coverage group as matching.py computes it from the required catalog-linked lines (ADR-038): 0 = at least half
# checkable (or nothing required), 1 = some, 2 = none. Exact names in the kitchen can make a few more lines checkable
# at match time, which can only move a recipe up, never out of the candidates it already qualified for.
_GROUP = ("CASE WHEN r.required_linked_count * 2 >= r.required_count THEN 0 "
          "WHEN r.required_linked_count > 0 THEN 1 ELSE 2 END")


def candidates_sql(n_ingredients: int, n_tags: int, require_hit: bool, count_staples: bool = True, n_terms: int = 0) -> str:
    """Candidate search, ordered by matching.py's own sort key so the limit never cuts off a better match
    (SKH-37b; required lines only and the full key since Dec 13, ADR-059): coverage group; nothing checkable
    missing; uses 2+ of the kitchen's own (non-staple) ingredients; match % (integer, rounded half up, as
    matching._pct); fewer can't-check lines; fewer missing; shorter total time, unknown last; title; recipe id.
    Optional lines never count, as in matching.py. Not known here, so not ordered on: amounts (shortages),
    special equipment (no stored recipe has any) and kitchen items matched by exact name at match time.
    `count_staples`: staples the kitchen lacks count as missing ("assume pantry staples" off).
    `require_hit`: at least one non-staple kitchen ingredient is used, optional lines included (as the live
    providers search). `n_terms`: recipe-name search words; each is a `LIKE '% word%'` on `search_title`, so it
    must begin a title word (ADR-061; the words are letters and digits only, so no LIKE escaping is needed).
    Parameters, in order: the kitchen's ingredient ids, the provider, (facet, value) per tag, a pattern per
    term, the limit."""
    where = " AND ".join(["r.provider = ?", *([_TAG_FILTER] * n_tags), *(["r.search_title LIKE ?"] * n_terms)])
    checkable = "r.required_linked_count"
    needed = checkable if count_staples else "r.distinctive_count"
    if n_ingredients == 0:
        have, own, source, grouping = "0", "0", "FROM recipes r", ""
    else:
        marks = ", ".join(["?"] * n_ingredients)
        required = "ri.is_optional = 0"
        own_lines = f"SUM(CASE WHEN {required} AND ri.is_staple = 0 THEN 1 ELSE 0 END)"
        own = f"COUNT(DISTINCT CASE WHEN {required} AND ri.is_staple = 0 THEN ri.ingredient_id END)"
        have = f"SUM(CASE WHEN {required} THEN 1 ELSE 0 END)" if count_staples else own_lines
        source = (f"FROM recipes r LEFT JOIN recipe_ingredients ri "
                  f"ON ri.recipe_id = r.recipe_id AND ri.ingredient_id IN ({marks})")
        hit = " HAVING SUM(CASE WHEN ri.is_staple = 0 THEN 1 ELSE 0 END) > 0" if require_hit else ""
        grouping = (" GROUP BY r.recipe_id, r.required_count, r.required_linked_count, r.distinctive_count, "
                    f"r.total_minutes, r.title{hit}")
    missing = f"({needed} - {have})"
    pct = f"CASE WHEN {checkable} = 0 THEN -1 ELSE (({checkable} - {missing}) * 200 + {checkable}) / (2 * {checkable}) END"
    order = (f"{_GROUP}, CASE WHEN {missing} = 0 THEN 0 ELSE 1 END, CASE WHEN {own} >= 2 THEN 0 ELSE 1 END, "
             f"{pct} DESC, (r.required_count - {checkable}), {missing}, "
             f"CASE WHEN r.total_minutes IS NULL THEN 1 ELSE 0 END, r.total_minutes, r.title, r.recipe_id")
    return f"SELECT r.recipe_id {source} WHERE {where}{grouping} ORDER BY {order} LIMIT ?"


def to_format_params(sql: str) -> str:
    """qmark → format placeholders (`%s`) for PostgreSQL drivers such as psycopg. Our SQL has no `?`
    or `%` inside string literals, which tests check."""
    return sql.replace("%", "%%").replace("?", "%s")


def all_statements() -> list[str]:
    """Every statement in this module (for the portability test)."""
    fixed = [v for k, v in globals().items() if k.isupper() and isinstance(v, str) and k not in ("SCHEMA_VERSION", "_GROUP")]
    fixed += [stmt for stmts in MIGRATIONS.values() for stmt in stmts]
    variable = [candidates_sql(n, t, h, c, w) for n in (0, 2) for t in (0, 2) for h in (True, False) for c in (True, False)
                for w in (0, 2)]
    return [*SCHEMA, *fixed, *variable]
