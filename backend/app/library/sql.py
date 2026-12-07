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

SCHEMA_VERSION = "1"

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
        retrieved_at         TEXT NOT NULL,
        document             TEXT NOT NULL,
        UNIQUE (provider, provider_recipe_id)
    )""",
    """CREATE TABLE IF NOT EXISTS recipe_ingredients (
        recipe_id     TEXT NOT NULL REFERENCES recipes (recipe_id),
        position      INTEGER NOT NULL,
        display_name  TEXT NOT NULL,
        ingredient_id TEXT,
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
                 "retrieved_at, document) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)")
INSERT_INGREDIENT = "INSERT INTO recipe_ingredients (recipe_id, position, display_name, ingredient_id) VALUES (?, ?, ?, ?)"
INSERT_TAG = "INSERT INTO recipe_tags (recipe_id, facet, tag_value, basis) VALUES (?, ?, ?, ?)"

GET_DOCUMENT = "SELECT document FROM recipes WHERE recipe_id = ?"
COUNT_SOURCES = "SELECT COUNT(*), MAX(retrieved_at) FROM source_records WHERE provider = ?"
COUNT_RECIPES = "SELECT COUNT(*) FROM recipes WHERE provider = ?"
PROVIDERS = "SELECT DISTINCT provider FROM source_records ORDER BY provider"

_TAG_FILTER = ("EXISTS (SELECT 1 FROM recipe_tags t WHERE t.recipe_id = r.recipe_id "
               "AND t.facet = ? AND t.tag_value = ?)")


def candidates_sql(n_ingredients: int, n_tags: int, require_hit: bool) -> str:
    """Candidate search: recipes of one provider with every required tag; when ingredient ids are given,
    those using more of them first, then those with fewer other checkable ingredients; recipe id breaks ties.
    Parameters, in order: the ingredient ids, the provider, (facet, value) per tag, the limit."""
    where = " AND ".join(["r.provider = ?", *([_TAG_FILTER] * n_tags)])
    if n_ingredients == 0:
        return f"SELECT r.recipe_id FROM recipes r WHERE {where} ORDER BY r.recipe_id LIMIT ?"
    marks = ", ".join(["?"] * n_ingredients)
    having = " HAVING COUNT(ri.ingredient_id) > 0" if require_hit else ""
    return (f"SELECT r.recipe_id FROM recipes r "
            f"LEFT JOIN recipe_ingredients ri ON ri.recipe_id = r.recipe_id AND ri.ingredient_id IN ({marks}) "
            f"WHERE {where} GROUP BY r.recipe_id, r.linked_count{having} "
            f"ORDER BY COUNT(ri.ingredient_id) DESC, r.linked_count - COUNT(ri.ingredient_id) ASC, r.recipe_id ASC "
            f"LIMIT ?")


def to_format_params(sql: str) -> str:
    """qmark → format placeholders (`%s`) for PostgreSQL drivers such as psycopg. Our SQL has no `?`
    or `%` inside string literals, which tests check."""
    return sql.replace("%", "%%").replace("?", "%s")


def all_statements() -> list[str]:
    """Every statement in this module (for the portability test)."""
    fixed = [v for k, v in globals().items() if k.isupper() and isinstance(v, str) and k != "SCHEMA_VERSION"]
    variable = [candidates_sql(n, t, h) for n in (0, 2) for t in (0, 2) for h in (True, False)]
    return [*SCHEMA, *fixed, *variable]
