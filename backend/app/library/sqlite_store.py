"""SQLite implementation of `RecipeRepository` (ADR-054). Python's built-in sqlite3, no extra dependency.

Only connection settings here are SQLite-specific (WAL journal, busy timeout); every statement comes
from sql.py, which also runs on PostgreSQL. The file path comes from the operator's environment
(SKH_RECIPE_LIBRARY), never from a request.
"""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Iterable, Iterator, Optional

from . import sql
from .repository import CandidateQuery, DerivedRecipe, LibrarySummary, SaveResult, SourceRecord

MAX_LIMIT = 500


class SQLiteRecipeRepository:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=10)
        self._lock = threading.RLock()
        with self._lock:
            if self.path != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=10000")
            with self._tx() as cur:
                for stmt in sql.SCHEMA:
                    cur.execute(stmt)
                found = cur.execute(sql.GET_META, ("schema_version",)).fetchone()
                if found is None:
                    cur.execute(sql.PUT_META, ("schema_version", sql.SCHEMA_VERSION))
                else:
                    self._upgrade(cur, found[0])

    @staticmethod
    def _upgrade(cur: sqlite3.Cursor, version: str) -> None:
        """Apply sql.MIGRATIONS up to the current version, then force a rebuild of derived rows."""
        if version == sql.SCHEMA_VERSION:
            return
        while version != sql.SCHEMA_VERSION:
            if version not in sql.MIGRATIONS:
                raise RuntimeError(f"recipe library schema {version} is not supported (expected {sql.SCHEMA_VERSION})")
            for stmt in sql.MIGRATIONS[version]:
                cur.execute(stmt)
            version = str(int(version) + 1)
        cur.execute(sql.SET_SCHEMA_VERSION, (sql.SCHEMA_VERSION, "schema_version"))
        cur.execute(sql.CLEAR_DERIVED_FINGERPRINTS, ("derived:%",))

    # -------------------------------------------------------------- helpers
    class _Tx:
        def __init__(self, conn: sqlite3.Connection):
            self.conn = conn

        def __enter__(self) -> sqlite3.Cursor:
            self.conn.execute("BEGIN")
            self.cur = self.conn.cursor()
            return self.cur

        def __exit__(self, exc_type, exc, tb) -> None:
            self.conn.execute("ROLLBACK" if exc_type else "COMMIT")

    def _tx(self) -> "SQLiteRecipeRepository._Tx":
        return SQLiteRecipeRepository._Tx(self._conn)

    # -------------------------------------------------------------- RecipeRepository
    def save_source_records(self, provider: str, records: Iterable[SourceRecord], *, remove_missing: bool) -> SaveResult:
        added = updated = unchanged = removed = 0
        with self._lock, self._tx() as cur:
            known = dict(cur.execute(sql.SOURCE_HASHES, (provider,)).fetchall())
            seen: set[str] = set()
            for rec in records:
                if rec.provider != provider:
                    raise ValueError(f"record for {rec.provider!r} saved under {provider!r}")
                seen.add(rec.provider_recipe_id)
                old = known.get(rec.provider_recipe_id)
                if old == rec.content_hash:
                    cur.execute(sql.TOUCH_SOURCE, (rec.retrieved_at, provider, rec.provider_recipe_id))
                    unchanged += 1
                    continue
                cur.execute(sql.UPSERT_SOURCE, (provider, rec.provider_recipe_id, rec.payload, rec.content_hash, rec.retrieved_at))
                if old is None:
                    added += 1
                else:
                    updated += 1
            if remove_missing:
                for local_id in sorted(set(known) - seen):
                    recipe_id = f"{provider}:{local_id}"
                    cur.execute(sql.DELETE_TAGS_OF_RECIPE, (recipe_id,))
                    cur.execute(sql.DELETE_INGREDIENTS_OF_RECIPE, (recipe_id,))
                    cur.execute(sql.DELETE_RECIPE, (recipe_id,))
                    cur.execute(sql.DELETE_SOURCE, (provider, local_id))
                    removed += 1
        return SaveResult(added=added, updated=updated, unchanged=unchanged, removed=removed)

    def iter_source_records(self, provider: str) -> Iterator[SourceRecord]:
        with self._lock:
            rows = self._conn.execute(sql.ITER_SOURCES, (provider,)).fetchall()
        for row in rows:
            yield SourceRecord(*row)

    def replace_derived(self, provider: str, recipes: Iterable[DerivedRecipe], fingerprint: str) -> int:
        n = 0
        with self._lock, self._tx() as cur:
            cur.execute(sql.DELETE_TAGS_OF_PROVIDER, (provider,))
            cur.execute(sql.DELETE_INGREDIENTS_OF_PROVIDER, (provider,))
            cur.execute(sql.DELETE_RECIPES_OF_PROVIDER, (provider,))
            for r in recipes:
                if r.provider != provider or r.recipe_id != f"{provider}:{r.provider_recipe_id}":
                    raise ValueError(f"derived recipe {r.recipe_id!r} doesn't belong to {provider!r}")
                cur.execute(sql.INSERT_RECIPE, (
                    r.recipe_id, r.provider, r.provider_recipe_id, r.title, r.language, r.servings, r.total_minutes,
                    1 if r.instructions_allowed else 0, r.provider_url, r.original_url, r.license,
                    len(r.ingredients), r.linked_count, r.distinctive_count, r.required_count, r.required_linked_count,
                    r.search_title, r.retrieved_at, r.document))
                cur.executemany(sql.INSERT_INGREDIENT, [(r.recipe_id, i.position, i.display_name, i.ingredient_id,
                                                         1 if i.is_staple else 0, 1 if i.optional else 0)
                                                        for i in r.ingredients])
                cur.executemany(sql.INSERT_TAG, [(r.recipe_id, t.facet, t.value, t.basis) for t in r.tags])
                n += 1
            cur.execute(sql.PUT_META, (f"derived:{provider}", fingerprint))
        return n

    def derived_fingerprint(self, provider: str) -> Optional[str]:
        with self._lock:
            row = self._conn.execute(sql.GET_META, (f"derived:{provider}",)).fetchone()
        return row[0] if row else None

    def get_document(self, recipe_id: str) -> Optional[str]:
        with self._lock:
            row = self._conn.execute(sql.GET_DOCUMENT, (recipe_id,)).fetchone()
        return row[0] if row else None

    def find_candidates(self, query: CandidateQuery) -> list[str]:
        limit = max(1, min(int(query.limit), MAX_LIMIT))
        ids = sorted(set(query.ingredient_ids))
        tags = sorted(set(query.tags))
        terms = [t for t in query.terms if t.isalnum()]                     # search words are letters and digits only
        stmt = sql.candidates_sql(len(ids), len(tags), query.require_ingredient_hit, query.count_staples, len(terms))
        params: list = [*ids, query.provider]
        for facet, value in tags:
            params += [facet, value]
        params += [f"% {t}%" for t in terms]
        params.append(limit)
        with self._lock:
            return [row[0] for row in self._conn.execute(stmt, params).fetchall()]

    def summary(self, provider: str) -> LibrarySummary:
        with self._lock:
            n_src, last = self._conn.execute(sql.COUNT_SOURCES, (provider,)).fetchone()
            (n_rec,) = self._conn.execute(sql.COUNT_RECIPES, (provider,)).fetchone()
        return LibrarySummary(provider=provider, source_records=n_src, recipes=n_rec, last_retrieved=last,
                              derived_with=self.derived_fingerprint(provider))

    def providers(self) -> list[str]:
        with self._lock:
            return [row[0] for row in self._conn.execute(sql.PROVIDERS).fetchall()]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
