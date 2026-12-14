"""The storage interface of the recipe library (ADR-054). No database code lives here.

Three layers are kept apart so the database can change (SQLite today, PostgreSQL later) without
touching discovery, filtering, matching or ranking:

1. **Importers** (`import_themealdb.py`) fetch a provider's data and return `SourceRecord`s. They
   never touch the database.
2. **Derivation** (`derive.py`) turns a source record into a canonical `Recipe` and the flat
   `DerivedRecipe` row set used for searching. Pure functions, no I/O.
3. **A repository** (this interface; `sqlite_store.py` implements it) persists source records and
   derived rows and answers `CandidateQuery`. It knows nothing about recipes beyond these plain
   records, so a PostgreSQL implementation only has to implement the same methods.

Recipe ids are stable and portable: "<provider>:<provider's own id>", e.g. "themealdb:52956",
the same ids the live providers use (ADR-040), so links, Gordon and split screen keep working.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Iterator, Optional, Protocol


@dataclass(frozen=True)
class SourceRecord:
    """One provider record exactly as the provider returned it (JSON text), kept so derived rows can
    be rebuilt offline when the matching rules change, without fetching anything again."""
    provider: str
    provider_recipe_id: str
    payload: str          # canonical JSON text (sorted keys)
    content_hash: str     # sha256 of payload
    retrieved_at: str     # ISO-8601 UTC


@dataclass(frozen=True)
class DerivedIngredient:
    position: int
    display_name: str
    ingredient_id: Optional[str]   # catalog id, or None ("can't check"); never guessed
    is_staple: bool = False        # a pantry staple in the catalog (oil, salt, pepper, water)
    optional: bool = False         # an optional line: matching.py never counts it (schema v3, Dec 13)


@dataclass(frozen=True)
class DerivedTag:
    facet: str     # "meal_type" | "cuisine" (slice 3 adds "occasion" and "dish")
    value: str
    basis: str     # "provider": the provider's own classification; "rule": a documented, reviewed rule


@dataclass(frozen=True)
class DerivedRecipe:
    """A canonical recipe flattened for storage and search. `document` is the full `Recipe` as JSON;
    the other fields are copies used for searching and listing."""
    recipe_id: str
    provider: str
    provider_recipe_id: str
    title: str
    language: Optional[str]
    servings: Optional[int]
    total_minutes: Optional[int]
    instructions_allowed: bool
    provider_url: Optional[str]
    original_url: Optional[str]
    license: Optional[str]
    retrieved_at: str
    document: str
    ingredients: tuple[DerivedIngredient, ...] = ()
    tags: tuple[DerivedTag, ...] = ()
    distinctive_count: int = 0     # linked ingredients that aren't pantry staples (never assumed on hand)

    @property
    def linked_count(self) -> int:
        return sum(1 for i in self.ingredients if i.ingredient_id)

    @property
    def search_title(self) -> str:
        """The title as searched (ADR-061): accent- and case-folded words between spaces."""
        from ..discovery import search_key
        return search_key(self.title)

    @property
    def required_count(self) -> int:
        """Required (non-optional) lines: the lines matching.py counts."""
        return sum(1 for i in self.ingredients if not i.optional)

    @property
    def required_linked_count(self) -> int:
        """Required lines linked to the catalog: the lines matching.py can check."""
        return sum(1 for i in self.ingredients if i.ingredient_id and not i.optional)


@dataclass(frozen=True)
class CandidateQuery:
    """Which stored recipes are worth matching. Hard filters only; the final, cookable-first order is
    decided by matching.py, never by the database.

    - `ingredient_ids`: the kitchen's catalog ids (staples included). The order follows matching.py's
      first keys: enough checkable lines, nothing missing, kitchen ingredients used, share on hand.
    - `require_ingredient_hit`: leave out recipes that use none of the kitchen's non-staple ingredients.
    - `count_staples`: staples the kitchen lacks count as missing ("assume pantry staples" is off).
    - `tags`: (facet, value) pairs a recipe must all have (positive membership: an unknown tag never matches).
    - `terms`: recipe-name search words (discovery.search_words); each must begin a word of the title (ADR-061).
    """
    provider: str
    ingredient_ids: tuple[str, ...] = ()
    tags: tuple[tuple[str, str], ...] = ()
    terms: tuple[str, ...] = ()
    require_ingredient_hit: bool = True
    count_staples: bool = True
    limit: int = 60


@dataclass(frozen=True)
class SaveResult:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0


@dataclass(frozen=True)
class LibrarySummary:
    provider: str
    source_records: int
    recipes: int
    last_retrieved: Optional[str]
    derived_with: Optional[str] = None


class RecipeRepository(Protocol):
    """Persistence for the recipe library. Every method is a short transaction; implementations must be
    safe to call from several threads (FastAPI runs sync endpoints in a thread pool)."""

    def save_source_records(self, provider: str, records: Iterable[SourceRecord], *, remove_missing: bool) -> SaveResult:
        """Insert or update records by (provider, provider_recipe_id). With `remove_missing`, records of this
        provider that aren't in `records` are deleted, with their derived rows."""
        ...

    def iter_source_records(self, provider: str) -> Iterator[SourceRecord]:
        ...

    def replace_derived(self, provider: str, recipes: Iterable[DerivedRecipe], fingerprint: str) -> int:
        """Replace every derived row of `provider` in one transaction and remember `fingerprint`."""
        ...

    def derived_fingerprint(self, provider: str) -> Optional[str]:
        ...

    def get_document(self, recipe_id: str) -> Optional[str]:
        """The stored `Recipe` JSON, or None."""
        ...

    def find_candidates(self, query: CandidateQuery) -> list[str]:
        """Recipe ids for `query`, best first, at most `query.limit`."""
        ...

    def summary(self, provider: str) -> LibrarySummary:
        ...

    def providers(self) -> list[str]:
        """Providers that have source records."""
        ...

    def close(self) -> None:
        ...
