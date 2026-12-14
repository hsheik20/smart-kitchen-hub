"""Recipe library (ADR-054): storage interface, portable SQL, derivation, importer and provider wiring.
No network: the importer runs against httpx.MockTransport; databases are temporary files."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import parse_library_path
from app.discovery import DiscoveryFilters
from app.library import RecipeLibrary, SQLiteRecipeRepository, StoredFirstProvider, StoredOnlyProvider, library_from_env
from app.library import derive, sql
from app.library.__main__ import main as cli
from app.library.import_themealdb import fetch_catalog
from app.library.repository import CandidateQuery
from app.library.service import ImportRefused
from app.main import app, get_registry
from app.models import SourceStatus
from app.providers import RecipeRegistry, SeedProvider, SourceUnavailable
from app.providers.mealdb_parse import meal_to_recipe

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def meal(meal_id: str, title: str, ingredients: list[str], category: str = "Chicken", area: str = "British",
         source: str | None = None) -> dict:
    m = {"idMeal": meal_id, "strMeal": title, "strCategory": category, "strArea": area,
         "strInstructions": "Heat the pan.\r\nCook everything.", "strTags": None,
         "strSource": source or f"https://example.com/r/{meal_id}", "strYoutube": "", "strMealThumb": None}
    for n in range(1, 21):
        m[f"strIngredient{n}"] = ingredients[n - 1] if n <= len(ingredients) else ""
        m[f"strMeasure{n}"] = "1" if n <= len(ingredients) else ""
    return m


MEALS = [
    meal("100", "Chicken Rice", ["Chicken", "Rice", "Onion", "Salt"]),
    meal("101", "Chicken Spinach Rice", ["Chicken", "Rice", "Spinach", "Garlic"]),
    meal("102", "Spinach Omelette", ["Eggs", "Spinach", "Butter"], category="Breakfast", area="French"),
    meal("103", "Beef Tacos", ["Beef", "Tomatoes", "Onion", "Lime"], category="Beef", area="Mexican"),
    meal("104", "Mystery Bake", ["Flour", "Sugar", "Mystery Powder"], category="Miscellaneous", area="Unknown"),
    meal("105", "Pasta Pomodoro", ["Spaghetti", "Tomatoes", "Garlic"], category="Pasta", area="Italian"),
]


def records(meals=MEALS, when=T0):
    return [derive.source_record("themealdb", m["idMeal"], m, when) for m in meals]


@pytest.fixture
def lib(tmp_path):
    library = RecipeLibrary(SQLiteRecipeRepository(tmp_path / "recipes.sqlite3"))
    library.import_records("themealdb", records(), complete=True)
    yield library
    library.repo.close()


# ---------------------------------------------------------------- portable SQL
FORBIDDEN = [r"\bFTS\d?\b", r"\bMATCH\b", r"\bjson_\w+", r"\bINSERT\s+OR\b", r"\bREPLACE\s+INTO\b", r"\bAUTOINCREMENT\b",
             r"\bROWID\b", r"\bPRAGMA\b", r"\bGLOB\b", r"\bWITHOUT\s+ROWID\b", r"\bDATETIME\(", r"\bIFNULL\(", r"\bBOOLEAN\b",
             r"\bBLOB\b", r"\bREAL\b", r"ON\s+DELETE\s+CASCADE", r"\bLIMIT\s+\d+\s*,"]


@pytest.mark.parametrize("stmt", sql.all_statements())
def test_sql_uses_only_portable_constructs(stmt):
    for pattern in FORBIDDEN:
        assert not re.search(pattern, stmt, re.I), f"{pattern} in {stmt}"
    assert "'" not in stmt and '"' not in stmt   # no string literals, so placeholder translation is safe


def test_placeholders_translate_for_postgres():
    s = sql.candidates_sql(2, 1, True)
    pg = sql.to_format_params(s)
    assert "?" not in pg and pg.count("%s") == s.count("?") == 2 + 1 + 2 + 1


def test_sqlite_specific_code_is_confined_to_the_sqlite_store():
    from pathlib import Path
    pkg = Path(derive.__file__).parent
    for f in pkg.glob("*.py"):
        if f.name in ("sqlite_store.py", "__init__.py"):
            continue
        text = f.read_text()
        assert not re.search(r"^\s*(import sqlite3|from sqlite3)|sqlite3\.connect", text, re.M), f.name


# ---------------------------------------------------------------- repository
def test_schema_is_created_once_and_versioned(tmp_path):
    path = tmp_path / "r.sqlite3"
    SQLiteRecipeRepository(path).close()
    repo = SQLiteRecipeRepository(path)   # reopening is fine
    assert repo.providers() == []
    repo.close()


def test_newer_schema_is_refused(tmp_path):
    import sqlite3
    path = tmp_path / "r.sqlite3"
    SQLiteRecipeRepository(path).close()
    con = sqlite3.connect(path)
    con.execute("UPDATE library_meta SET meta_value = '99' WHERE meta_key = 'schema_version'")
    con.commit()
    con.close()
    with pytest.raises(RuntimeError, match="schema 99"):
        SQLiteRecipeRepository(path)


def test_import_stores_every_valid_recipe_with_stable_ids(lib):
    s = lib.summary("themealdb")
    assert (s.source_records, s.recipes) == (6, 6)
    r = lib.get("themealdb:101")
    assert r is not None and r.id == "themealdb:101" and r.source.provider == "themealdb"
    # Identical to what the live provider builds from the same meal.
    assert r == meal_to_recipe(MEALS[1], T0)


def test_unknown_recipe_is_none(lib):
    assert lib.get("themealdb:999") is None


def test_reimport_counts_unchanged_and_updated(lib):
    changed = [dict(m) for m in MEALS]
    changed[0]["strMeal"] = "Chicken Rice Bowl"
    rep = lib.import_records("themealdb", records(changed), complete=True)
    assert (rep.saved.added, rep.saved.updated, rep.saved.unchanged, rep.saved.removed) == (0, 1, 5, 0)
    assert lib.get("themealdb:100").title == "Chicken Rice Bowl"


def test_removed_upstream_recipes_are_deleted_only_after_a_complete_download(lib):
    seven = MEALS + [meal("106", "Extra", ["Chicken"])]
    for i in range(7, 20):
        seven.append(meal(str(100 + i), f"Extra {i}", ["Rice"]))
    lib.import_records("themealdb", records(seven), complete=True)
    keep = seven[1:]   # one meal gone upstream (under 10% of the library)
    rep = lib.import_records("themealdb", records(keep), complete=False)
    assert rep.saved.removed == 0 and lib.get("themealdb:100") is not None
    rep = lib.import_records("themealdb", records(keep), complete=True)
    assert rep.saved.removed == 1 and lib.get("themealdb:100") is None
    assert lib.repo.find_candidates(CandidateQuery("themealdb", ("chicken",))).count("themealdb:100") == 0


def test_a_download_much_smaller_than_the_library_never_wipes_it(lib):
    rep = lib.import_records("themealdb", records(MEALS[:2]), complete=True)
    assert rep.saved.removed == 0 and not rep.removed_allowed
    assert lib.summary("themealdb").recipes == 6


def test_empty_or_invalid_download_is_refused_and_changes_nothing(lib):
    with pytest.raises(ImportRefused):
        lib.import_records("themealdb", [], complete=True)
    bad = derive.source_record("themealdb", "200", {"idMeal": "200", "strMeal": "", "strIngredient1": "Salt"}, T0)
    with pytest.raises(ImportRefused):
        lib.import_records("themealdb", [bad], complete=True)
    assert lib.summary("themealdb").recipes == 6


def test_invalid_records_are_rejected_not_stored(lib):
    bad = derive.source_record("themealdb", "201", {"idMeal": "201", "strMeal": "No ingredients"}, T0)
    rep = lib.import_records("themealdb", records() + [bad], complete=False)
    assert rep.rejected == 1 and lib.get("themealdb:201") is None


def test_providers_whose_terms_forbid_storage_are_refused(tmp_path):
    library = RecipeLibrary(SQLiteRecipeRepository(tmp_path / "r.sqlite3"))
    rec = derive.source_record("tinyplates", "1", {"id": 1}, T0)
    with pytest.raises(ImportRefused, match="may not be stored"):
        library.import_records("tinyplates", [rec], complete=True)
    assert library.repo.providers() == []


def test_record_id_must_match_payload(tmp_path):
    library = RecipeLibrary(SQLiteRecipeRepository(tmp_path / "r.sqlite3"))
    mismatched = derive.source_record("themealdb", "999", MEALS[0], T0)
    with pytest.raises(ImportRefused):
        library.import_records("themealdb", [mismatched], complete=True)


# ---------------------------------------------------------------- derivation and rebuild
def test_tags_come_only_from_the_provider(lib):
    rows = {r.recipe_id: r for r in (derive.derive(x) for x in records())}
    assert {(t.facet, t.value, t.basis) for t in rows["themealdb:103"].tags} == {
        ("meal_type", "main", "provider"), ("cuisine", "mexican", "provider"), ("cuisine", "latin-american", "provider"),
        ("dish", "beef", "provider"), ("occasion", "lunch", "rule"), ("occasion", "dinner", "rule")}   # ADR-056
    assert rows["themealdb:104"].tags == ()   # Miscellaneous / Unknown: no tag, nothing guessed


def test_rules_change_triggers_an_offline_rebuild(lib, monkeypatch):
    lib.repo.replace_derived("themealdb", [], "old-fingerprint")
    assert lib.summary("themealdb").recipes == 0
    lib.ensure_current()
    s = lib.summary("themealdb")
    assert s.recipes == 6 and s.derived_with == derive.fingerprint()


def test_rebuild_is_skipped_when_rules_are_current(lib, monkeypatch):
    calls = []
    monkeypatch.setattr(lib, "rebuild", lambda p: calls.append(p))
    lib.ensure_current()
    assert calls == []


def test_fingerprint_covers_the_matching_rules():
    assert "catalog.py" in derive._INPUTS and "providers/ingredient_aliases.py" in derive._INPUTS
    assert re.fullmatch(r"[0-9a-f]{16}", derive.fingerprint())


# ---------------------------------------------------------------- candidates
def ids(recipes):
    return [r.id for r in recipes]


def test_candidates_rank_by_kitchen_ingredients_used(lib):
    got = ids(lib.candidates("themealdb", ["chicken", "rice", "spinach"]))
    assert got[0] == "themealdb:101"            # uses all three
    assert set(got) == {"themealdb:100", "themealdb:101", "themealdb:102"}


def test_fewer_other_checkable_ingredients_break_ties(lib):
    # 100 and 101 both use chicken+rice; 100 has one other checkable (onion), 101 has two (spinach, garlic).
    assert ids(lib.candidates("themealdb", ["chicken", "rice"]))[:2] == ["themealdb:100", "themealdb:101"]


def test_staples_alone_find_nothing(lib):
    assert lib.candidates("themealdb", ["salt", "oil"]) == []


def test_empty_kitchen_without_filters_finds_nothing(lib):
    assert lib.candidates("themealdb", []) == []


def test_filters_are_hard_with_positive_membership(lib):
    assert ids(lib.candidates("themealdb", ["spinach"], DiscoveryFilters(meal_type="breakfast"))) == ["themealdb:102"]
    assert ids(lib.candidates("themealdb", [], DiscoveryFilters(cuisine="mexican"))) == ["themealdb:103"]
    assert ids(lib.candidates("themealdb", [], DiscoveryFilters(cuisine="italian", meal_type="main"))) == ["themealdb:105"]
    # Since Dec 14 a filter searches the whole category, even when the recipe uses nothing from the kitchen.
    assert ids(lib.candidates("themealdb", ["chicken"], DiscoveryFilters(cuisine="mexican"))) == ["themealdb:103"]
    assert lib.candidates("themealdb", ["chicken"], DiscoveryFilters(cuisine="japanese")) == []


def test_limit_is_respected(lib):
    assert len(lib.candidates("themealdb", ["chicken", "rice", "spinach", "onion", "garlic"], limit=2)) == 2


def test_other_providers_rows_are_not_returned(lib):
    assert lib.repo.find_candidates(CandidateQuery("tinyplates", ("chicken",))) == []


# ---------------------------------------------------------------- importer (no network)
def mock_api(pages: dict[str, object], calls: list, categories: dict[str, object] | None = None,
             lookups: dict[str, dict] | None = None):
    categories = categories if categories is not None else {}
    lookups = lookups or {}

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url)
        assert req.url.host == "www.themealdb.com" and req.url.path.startswith("/api/json/v1/1/")
        path, q = req.url.path.rsplit("/", 1)[1], req.url.params
        if path == "search.php":
            page = pages.get(q["f"], {"meals": None})
        elif path == "list.php":
            page = {"meals": [{"strCategory": c} for c in categories]}
        elif path == "filter.php":
            page = categories[q["c"]]
        elif path == "lookup.php":
            page = {"meals": [lookups[q["i"]]] if q["i"] in lookups else None}
        else:
            raise AssertionError(f"unexpected endpoint {path}")
        if isinstance(page, int):
            return httpx.Response(page)
        return httpx.Response(200, json=page)
    return httpx.Client(transport=httpx.MockTransport(handler))


def summaries(*meals):
    return {"meals": [{"idMeal": m["idMeal"], "strMeal": m["strMeal"]} for m in meals]}


def test_fetch_uses_only_official_api_endpoints_politely():
    calls, pauses = [], []
    client = mock_api({"c": {"meals": [MEALS[0], MEALS[1]]}, "s": {"meals": [MEALS[2], MEALS[1]]}}, calls,
                      categories={"Chicken": summaries(MEALS[0], MEALS[1])})
    result = fetch_catalog(client, sleep=pauses.append, now=T0)
    assert len(calls) == 26 + 2 and len(pauses) == len(calls) - 1 and all(p > 0 for p in pauses)
    assert {c.path.rsplit("/", 1)[1] for c in calls} == {"search.php", "list.php", "filter.php"}
    assert result.complete and [r.provider_recipe_id for r in result.records] == ["100", "101", "102"]   # deduplicated
    assert json.loads(result.records[0].payload)["strMeal"] == "Chicken Rice"


def test_meals_the_letter_search_misses_are_found_through_category_lists():
    odd = meal("53120", "\u00c6bleskiver", ["Eggs", "Flour"], category="Dessert")
    calls = []
    client = mock_api({"c": {"meals": [MEALS[0]]}}, calls,
                      categories={"Chicken": summaries(MEALS[0]), "Dessert": summaries(odd)}, lookups={"53120": odd})
    result = fetch_catalog(client, sleep=lambda s: None, now=T0)
    assert result.complete and result.extra_found == 1
    assert [r.provider_recipe_id for r in result.records] == ["100", "53120"]
    assert sum(1 for c in calls if c.path.endswith("lookup.php")) == 1   # only the missing meal is looked up


def test_fetch_reports_failed_requests_as_incomplete():
    calls = []
    client = mock_api({"a": 500, "b": {"meals": [{"idMeal": "../x"}, MEALS[0]]}, "c": {"meals": "nope"}}, calls,
                      categories={"Chicken": 503})
    result = fetch_catalog(client, sleep=lambda s: None, now=T0)
    assert result.failed_letters == ["a", "c"] and result.failed_categories == ["Chicken"] and not result.complete
    assert result.invalid == 1 and [r.provider_recipe_id for r in result.records] == ["100"]


def test_category_failure_alone_makes_the_download_incomplete():
    result = fetch_catalog(mock_api({"c": {"meals": [MEALS[0]]}}, [], categories={"Chicken": 500}), sleep=lambda s: None, now=T0)
    assert result.failed_letters == [] and not result.complete


def test_cli_sync_status_and_rebuild(tmp_path, monkeypatch, capsys):
    from app.library import __main__ as cli_mod
    pages = {"c": {"meals": MEALS[:2]}, "s": {"meals": MEALS[2:]}}
    monkeypatch.setattr(cli_mod, "FETCHERS", {"themealdb": lambda: fetch_catalog(mock_api(pages, [], categories={}), sleep=lambda s: None, now=T0)})
    db = str(tmp_path / "lib.sqlite3")
    assert cli(["--db", db, "sync", "themealdb"]) == 0
    out = capsys.readouterr().out
    assert "added 6" in out and "6 recipes stored" in out and "Chicken" not in out   # counts only, no recipe text
    assert cli(["--db", db, "status"]) == 0 and "themealdb: 6 recipes" in capsys.readouterr().out
    assert cli(["--db", db, "rebuild", "themealdb"]) == 0
    assert cli(["--db", "relative.sqlite3", "status"]) == 2


# ---------------------------------------------------------------- configuration
def test_library_path_validation(tmp_path):
    assert parse_library_path(None) is None and parse_library_path("  ") is None
    assert parse_library_path(str(tmp_path / "x.sqlite3")) == tmp_path / "x.sqlite3"
    for bad in ("x.sqlite3", str(tmp_path / "x.db"), str(tmp_path)):
        with pytest.raises(ValueError):
            parse_library_path(bad)


def test_library_from_env_off_by_default(monkeypatch):
    monkeypatch.delenv("SKH_RECIPE_LIBRARY", raising=False)
    assert library_from_env() is None


def test_unreadable_library_is_left_out_not_fatal(tmp_path, monkeypatch):
    path = tmp_path / "broken.sqlite3"
    path.write_bytes(b"this is not a database" * 100)
    monkeypatch.setenv("SKH_RECIPE_LIBRARY", str(path))
    assert library_from_env() is None


# ---------------------------------------------------------------- provider wiring
class FakeLive:
    id, name = "themealdb", "TheMealDB"

    def __init__(self, online=True):
        self.online, self.calls = online, []

    def candidates(self, ingredient_ids, filters=None):
        self.calls.append("candidates")
        if not self.online:
            raise SourceUnavailable(self.name)
        return [meal_to_recipe(meal("900", "Live Only", ["Chicken"]), T0)]

    def get(self, local_id):
        self.calls.append(f"get:{local_id}")
        if not self.online:
            raise SourceUnavailable(self.name)
        return meal_to_recipe(meal(local_id, "Live Only", ["Chicken"]), T0) if local_id == "900" else None

    def status(self):
        return SourceStatus(provider=self.id, name=self.name, state="ok", message="live")


def test_stored_recipes_answer_offline(lib):
    live = FakeLive(online=False)
    p = StoredFirstProvider(live, lib)
    assert ids(p.candidates(["chicken"]))[:1] == ["themealdb:100"] and live.calls == []
    assert p.get("101").title == "Chicken Spinach Rice"
    st = p.status()
    assert st.state == "ok" and st.recipe_count == 6 and "stored on this Hub" in st.message and "Dec 6, 2026" in st.message   # 12:00 UTC is Dec 6 in every US time zone


def test_unstored_recipe_falls_back_to_live(lib):
    live = FakeLive()
    assert StoredFirstProvider(live, lib).get("900").title == "Live Only" and live.calls == ["get:900"]


def test_empty_library_behaves_like_the_live_provider(tmp_path):
    live = FakeLive()
    p = StoredFirstProvider(live, RecipeLibrary(SQLiteRecipeRepository(tmp_path / "e.sqlite3")))
    assert ids(p.candidates(["chicken"])) == ["themealdb:900"] and p.status().message == "live"


def test_match_endpoint_ranks_stored_recipes_cookable_first(lib):
    registry = RecipeRegistry([SeedProvider(recipes=[]), StoredFirstProvider(FakeLive(online=False), lib)])
    app.dependency_overrides[get_registry] = lambda: registry
    try:
        client = TestClient(app)
        inv = [{"id": n, "ingredient_id": n, "display_name": n, "availability": "available",
                "quantity": {"amount": None, "unit": None, "accuracy": "unknown"}, "low_stock_threshold": None}
               for n in ("chicken", "rice", "onion")]
        r = client.post("/api/recipes/match", json={"inventory": inv, "assume_staples": True})
        assert r.status_code == 200
        body = r.json()
        assert body["matches"][0]["recipe_id"] == "themealdb:100"   # every checkable ingredient on hand
        themealdb = next(s for s in body["sources"] if s["provider"] == "themealdb")
        assert themealdb["state"] == "ok" and themealdb["recipe_count"] == len(body["matches"])
        # Recipe pages, Gordon and split screen read the same id.
        assert client.get("/api/recipes/themealdb:100/full").json()["title"] == "Chicken Rice"
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------- SKH-37b: preselection follows matching's order
def _many(prefix: str, n: int, ingredients: list[str]):
    return [meal(f"{prefix}{k:02d}", f"Busy {prefix}{k}", ingredients) for k in range(n)]


@pytest.mark.parametrize("assume_staples", [False, True])
def test_limit_never_cuts_off_a_cookable_recipe(tmp_path, assume_staples):
    # 70 recipes use four kitchen ingredients but also need two the kitchen lacks; one recipe uses only three
    # but needs nothing else. Ordering by "most kitchen ingredients used" (slice 1) would cut it off at 60.
    busy = _many("3", 70, ["Chicken", "Rice", "Onion", "Garlic", "Lime", "Ginger"])
    cookable = meal("200", "Simple Egg Rice", ["Eggs", "Rice", "Onion", "Salt"])
    library = RecipeLibrary(SQLiteRecipeRepository(tmp_path / "busy.sqlite3"))
    library.import_records("themealdb", records(busy + [cookable]), complete=True)
    kitchen = ["chicken", "rice", "onion", "garlic", "egg"] + ([] if assume_staples else ["salt"])
    got = ids(library.candidates("themealdb", kitchen, DiscoveryFilters(assume_staples=assume_staples), limit=60))
    assert got[0] == "themealdb:200" and len(got) == 60


def test_missing_staples_count_when_staples_are_not_assumed(tmp_path):
    a = meal("300", "Needs salt", ["Chicken", "Rice", "Salt"])           # staple the kitchen lacks
    b = meal("301", "No staples", ["Chicken", "Rice", "Lime"])           # distinctive item the kitchen lacks
    library = RecipeLibrary(SQLiteRecipeRepository(tmp_path / "s.sqlite3"))
    library.import_records("themealdb", records([a, b]), complete=True)
    assumed = ids(library.candidates("themealdb", ["chicken", "rice"], DiscoveryFilters(assume_staples=True)))
    assert assumed[0] == "themealdb:300"            # salt assumed on hand: cookable
    counted = ids(library.candidates("themealdb", ["chicken", "rice"], DiscoveryFilters(assume_staples=False)))
    assert set(counted) == {"themealdb:300", "themealdb:301"}   # both miss one checkable line; neither dropped


def test_staples_alone_never_qualify_a_recipe(lib):
    assert lib.candidates("themealdb", ["salt", "oil", "water"], DiscoveryFilters(assume_staples=False)) == []


def test_browse_returns_the_whole_filter(tmp_path):
    desserts = [meal(f"4{k:02d}", f"Dessert {k}", ["Sugar", "Flour"], category="Dessert") for k in range(80)]
    library = RecipeLibrary(SQLiteRecipeRepository(tmp_path / "d.sqlite3"))
    library.import_records("themealdb", records(desserts), complete=True)
    assert len(library.candidates("themealdb", [], DiscoveryFilters(meal_type="dessert"))) == 80


# ---------------------------------------------------------------- schema upgrades (v1 → v2 → v3)
V1_RECIPES = """CREATE TABLE recipes (recipe_id TEXT PRIMARY KEY, provider TEXT NOT NULL, provider_recipe_id TEXT NOT NULL,
    title TEXT NOT NULL, language TEXT, servings INTEGER, total_minutes INTEGER, instructions_allowed INTEGER NOT NULL,
    provider_url TEXT, original_url TEXT, license TEXT, ingredient_count INTEGER NOT NULL, linked_count INTEGER NOT NULL,
    retrieved_at TEXT NOT NULL, document TEXT NOT NULL, UNIQUE (provider, provider_recipe_id))"""
V1_INGREDIENTS = """CREATE TABLE recipe_ingredients (recipe_id TEXT NOT NULL, position INTEGER NOT NULL,
    display_name TEXT NOT NULL, ingredient_id TEXT, PRIMARY KEY (recipe_id, position))"""


def test_version_1_library_upgrades_in_place_and_rebuilds(tmp_path):
    import sqlite3
    path = tmp_path / "v1.sqlite3"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE library_meta (meta_key TEXT PRIMARY KEY, meta_value TEXT NOT NULL)")
    con.execute("INSERT INTO library_meta VALUES ('schema_version', '1'), ('derived:themealdb', 'old')")
    con.execute("CREATE TABLE source_records (provider TEXT NOT NULL, provider_recipe_id TEXT NOT NULL, payload TEXT NOT NULL, "
                "content_hash TEXT NOT NULL, retrieved_at TEXT NOT NULL, PRIMARY KEY (provider, provider_recipe_id))")
    con.execute(V1_RECIPES)
    con.execute(V1_INGREDIENTS)
    for r in records():
        con.execute("INSERT INTO source_records VALUES (?, ?, ?, ?, ?)",
                    (r.provider, r.provider_recipe_id, r.payload, r.content_hash, r.retrieved_at))
    con.commit()
    con.close()
    library = RecipeLibrary(SQLiteRecipeRepository(path))
    assert library.repo.derived_fingerprint("themealdb") is None      # upgrade forces a rebuild
    library.ensure_current()
    assert library.summary("themealdb").recipes == 6
    assert ids(library.candidates("themealdb", ["chicken", "rice", "spinach"]))[0] == "themealdb:101"
    con = sqlite3.connect(path)
    assert con.execute("SELECT meta_value FROM library_meta WHERE meta_key = 'schema_version'").fetchone()[0] == sql.SCHEMA_VERSION


def test_version_2_library_upgrades_to_the_current_schema_and_keeps_its_source_records(tmp_path):
    # The Pi's library (Dec 9) is version 2. Opening it adds the required-line columns, clears the derived
    # fingerprints so derived rows are rebuilt from the stored records, and never touches those records.
    import sqlite3
    path = tmp_path / "v2.sqlite3"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE library_meta (meta_key TEXT PRIMARY KEY, meta_value TEXT NOT NULL)")
    con.execute("INSERT INTO library_meta VALUES ('schema_version', '2'), ('derived:themealdb', 'old')")
    con.execute("CREATE TABLE source_records (provider TEXT NOT NULL, provider_recipe_id TEXT NOT NULL, payload TEXT NOT NULL, "
                "content_hash TEXT NOT NULL, retrieved_at TEXT NOT NULL, PRIMARY KEY (provider, provider_recipe_id))")
    con.execute(V1_RECIPES.replace("linked_count INTEGER NOT NULL,", "linked_count INTEGER NOT NULL, distinctive_count INTEGER NOT NULL DEFAULT 0,"))
    con.execute(V1_INGREDIENTS.replace("ingredient_id TEXT,", "ingredient_id TEXT, is_staple INTEGER NOT NULL DEFAULT 0,"))
    for r in records():
        con.execute("INSERT INTO source_records VALUES (?, ?, ?, ?, ?)",
                    (r.provider, r.provider_recipe_id, r.payload, r.content_hash, r.retrieved_at))
    con.commit()
    before = con.execute("SELECT * FROM source_records ORDER BY provider_recipe_id").fetchall()
    con.close()
    library = RecipeLibrary(SQLiteRecipeRepository(path))
    assert library.repo.derived_fingerprint("themealdb") is None
    library.ensure_current()
    assert library.summary("themealdb").recipes == 6
    assert ids(library.candidates("themealdb", ["chicken", "rice", "spinach"]))[0] == "themealdb:101"
    con = sqlite3.connect(path)
    assert con.execute("SELECT meta_value FROM library_meta WHERE meta_key = 'schema_version'").fetchone()[0] == sql.SCHEMA_VERSION
    assert con.execute("SELECT * FROM source_records ORDER BY provider_recipe_id").fetchall() == before
    assert con.execute("SELECT required_count, required_linked_count FROM recipes WHERE recipe_id = 'themealdb:100'").fetchone() == (4, 4)
    assert con.execute("SELECT search_title FROM recipes WHERE recipe_id = 'themealdb:100'").fetchone()[0] == " chicken rice "   # v4


# ---------------------------------------------------------------- SKH-37c: occasion and dish filters from storage
def test_occasion_and_dish_filters_answer_from_storage(lib):
    dinner = ids(lib.candidates("themealdb", [], DiscoveryFilters(occasion="dinner")))
    assert set(dinner) == {"themealdb:100", "themealdb:101", "themealdb:103", "themealdb:105"}   # main-dish categories only
    assert ids(lib.candidates("themealdb", [], DiscoveryFilters(occasion="breakfast"))) == ["themealdb:102"]
    assert ids(lib.candidates("themealdb", [], DiscoveryFilters(dish="rice"))) == ["themealdb:100", "themealdb:101"]   # title rule
    assert ids(lib.candidates("themealdb", [], DiscoveryFilters(dish="pasta", cuisine="italian"))) == ["themealdb:105"]
    assert lib.candidates("themealdb", [], DiscoveryFilters(occasion="snack")) == []


def test_stored_tags_keep_their_basis(lib):
    import sqlite3
    con = sqlite3.connect(lib.repo.path)
    rows = set(con.execute("SELECT facet, tag_value, basis FROM recipe_tags WHERE recipe_id = 'themealdb:101'").fetchall())
    assert {("dish", "chicken", "provider"), ("dish", "rice", "rule"), ("occasion", "dinner", "rule")} <= rows


# ---------------------------------------------------------------- Dec 13: preselection uses matching's full order
def _inv(ids_):
    return [{"id": i, "ingredient_id": i, "display_name": i, "availability": "available",
             "quantity": {"amount": None, "unit": None, "accuracy": "unknown"}, "low_stock_threshold": None} for i in ids_]


def _top(recipes, kitchen, assume_staples, n=10):
    from app.matching import match_recipes
    from app.models import MatchRequest
    req = MatchRequest(inventory=_inv(kitchen), assume_staples=assume_staples)
    return [m.recipe_id for m in match_recipes(recipes, req).matches[:n]]


@pytest.mark.parametrize("assume_staples", [False, True])
def test_limit_never_cuts_off_a_fully_checkable_recipe(tmp_path, assume_staples):
    # 70 cookable recipes each with one line outside the catalog, and one cookable recipe whose every line can be
    # checked. matching.py ranks the fully checkable one first (fewer can't-check lines); before Dec 13 the
    # preselection broke this tie by "most kitchen ingredients used" and cut it off (Biscuits II, Shortbread).
    busy = _many("5", 70, ["Chicken", "Rice", "Onion", "Garlic", "Dragon Fruit Paste"])
    full = meal("600", "Plain Chicken Rice", ["Chicken", "Rice", "Onion"])
    library = RecipeLibrary(SQLiteRecipeRepository(tmp_path / "full.sqlite3"))
    library.import_records("themealdb", records(busy + [full]), complete=True)
    kitchen = ["chicken", "rice", "onion", "garlic"]
    got = library.candidates("themealdb", kitchen, DiscoveryFilters(assume_staples=assume_staples), limit=60)
    assert "themealdb:600" in ids(got) and _top(got, kitchen, assume_staples, 1) == ["themealdb:600"]


def _wikibooks_page(pageid: int, title: str, lines: list[str], categories: tuple[str, ...] = ("Recipes for bread",)) -> dict:
    text = "== Ingredients ==\n" + "\n".join(f"* {ln}" for ln in lines) + \
           "\n== Procedure ==\n# Mix everything together well.\n# Cook it until it is done.\n"
    return {"pageid": pageid, "title": f"Cookbook:{title}", "revid": 1000 + pageid, "categories": list(categories),
            "baking_types": [], "wikitext": text}


@pytest.mark.parametrize("assume_staples", [False, True])
def test_optional_lines_do_not_count_in_the_preselection(tmp_path, assume_staples):
    # 70 recipes miss nothing required but each has an optional garnish the kitchen lacks; one recipe needs a
    # required item the kitchen lacks. matching.py ignores optional lines, so the 70 are all cookable.
    pages = [_wikibooks_page(700 + k, f"Garnished {k:02d}", ["2 cups flour", "1 cup milk", "2 eggs", "1 tbsp butter (optional)"])
             for k in range(70)]
    pages.append(_wikibooks_page(100, "Needs Sugar", ["2 cups flour", "1 cup milk", "2 eggs", "1 cup sugar"]))
    library = RecipeLibrary(SQLiteRecipeRepository(tmp_path / "opt.sqlite3"))
    library.import_records("wikibooks", [derive.source_record("wikibooks", str(p["pageid"]), p, T0) for p in pages], complete=True)
    got = ids(library.candidates("wikibooks", ["flour", "milk", "egg"], DiscoveryFilters(assume_staples=assume_staples), limit=60))
    assert len(got) == 60 and "wikibooks:100" not in got     # its id sorts first: only the order keeps it out


def _varied_meals():
    """A deterministic mix of ties: shared ingredients, lines outside the catalog, staples, both orders of titles."""
    import random
    rng = random.Random(13)
    pool = ["Chicken", "Rice", "Onion", "Garlic", "Eggs", "Milk", "Butter", "Flour", "Sugar", "Tomato", "Spinach", "Carrot",
            "Potato", "Beef", "Cheese", "Lemon", "Salt", "Olive Oil", "Water", "Pepper"]
    unknown = ["Dragon Fruit Paste", "Yuzu Kosho", "Cake Mix", "Sumac Dust", "Gochugaru Flakes"]
    out = []
    for k in range(160):
        lines = rng.sample(pool, rng.randint(2, 6)) + rng.sample(unknown, rng.choice([0, 0, 1, 2]))
        out.append(meal(f"8{k:03d}", f"{rng.choice('ABCDE')} Dish {k:03d}", lines))
    return out


@pytest.mark.parametrize("kitchen", [
    ["chicken", "rice", "onion", "garlic"], ["egg", "milk", "butter", "flour", "sugar"], ["tomato", "spinach", "cheese"],
    ["beef", "potato", "carrot", "onion", "salt", "oil"], ["lemon", "chicken"],
])
@pytest.mark.parametrize("assume_staples", [False, True])
def test_the_limited_preselection_gives_the_same_top_ten_as_matching_everything(tmp_path, kitchen, assume_staples):
    library = RecipeLibrary(SQLiteRecipeRepository(tmp_path / "varied.sqlite3"))
    library.import_records("themealdb", records(_varied_meals()), complete=True)
    f = DiscoveryFilters(assume_staples=assume_staples)
    limited = library.candidates("themealdb", kitchen, f, limit=10)       # exactly the ten shown first
    everything = library.candidates("themealdb", kitchen, f, limit=10_000)
    assert len(everything) > 20
    assert _top(limited, kitchen, assume_staples) == _top(everything, kitchen, assume_staples)


# ---------------------------------------------------------------- Dec 14: a category filter searches the whole category
# The owner's touchscreen kitchen on Dec 14, exactly as the frontend sends it (bell pepper saved without a catalog id).
OWNER_KITCHEN = [("chicken", "chicken"), ("rice", "rice"), ("oil", "oil"), ("zucchini", "zucchini"), ("onion", "onion"),
                 ("bell pepper", None), ("garlic", "garlic"), ("black pepper", "black-pepper")]
CAKE, BREAKFAST = ("Recipes for cake",), ("Recipes for cake", "Breakfast recipes")


def _owner_inventory():
    return [{"id": f"i{n}", "ingredient_id": iid, "display_name": name, "availability": "available",
             "quantity": {"amount": None, "unit": None, "accuracy": "unknown"}, "low_stock_threshold": None}
            for n, (name, iid) in enumerate(OWNER_KITCHEN)]


@pytest.fixture
def cakes(tmp_path):
    pages = [_wikibooks_page(1, "Zucchini Bread", ["2 cups flour", "1 cup zucchini", "2 eggs"], CAKE),
             _wikibooks_page(2, "Chocolate Zucchini Cake", ["2 cups flour", "1 cup zucchini", "1 cup sugar", "2 eggs"], CAKE)]
    pages += [_wikibooks_page(10 + k, f"Plain Cake {k}", ["2 cups flour", "1 cup sugar", "2 eggs"], CAKE) for k in range(20)]
    pages += [_wikibooks_page(40 + k, f"Breakfast Cake {k}", ["2 cups flour", "1 cup milk", "2 eggs"], BREAKFAST) for k in range(7)]
    pages += [_wikibooks_page(60 + k, f"Garlic Bread {k}", ["2 cups flour", "2 garlic cloves", "1 cup milk"]) for k in range(3)]
    library = RecipeLibrary(SQLiteRecipeRepository(tmp_path / "cakes.sqlite3"))
    library.import_records("wikibooks", [derive.source_record("wikibooks", str(p["pageid"]), p, T0) for p in pages], complete=True)
    yield library
    library.repo.close()


def _owner_match(library, **filters):
    from app.matching import match_recipes
    from app.models import MatchRequest
    req = MatchRequest(inventory=_owner_inventory(), assume_staples=True, servings=1, **filters)
    kitchen = ["chicken", "rice", "oil", "zucchini", "onion", "bell-pepper", "garlic", "black-pepper"]   # as main.py resolves it
    found = library.candidates("wikibooks", kitchen, DiscoveryFilters(assume_staples=True, **filters))
    return [m.title for m in match_recipes(found, req).matches]


def test_a_dish_filter_returns_the_whole_category_with_kitchen_matches_first(cakes):
    titles = _owner_match(cakes, dish="cake")
    assert len(titles) == 29                                           # every cake, not just the 2 using zucchini
    assert set(titles[:2]) == {"Zucchini Bread", "Chocolate Zucchini Cake"}   # what the kitchen has comes first


def test_cake_and_breakfast_returns_the_category_even_when_no_recipe_uses_the_kitchen(cakes):
    assert sorted(_owner_match(cakes, dish="cake", occasion="breakfast")) == [f"Breakfast Cake {k}" for k in range(7)]


def test_without_a_filter_only_recipes_using_the_kitchen_are_searched(cakes):
    # Unchanged ingredient-based discovery: no filter, so recipes must use a non-staple kitchen ingredient.
    assert sorted(_owner_match(cakes)) == ["Chocolate Zucchini Cake", "Garlic Bread 0", "Garlic Bread 1", "Garlic Bread 2",
                                           "Zucchini Bread"]


def test_a_filtered_search_through_the_api_uses_the_whole_category(cakes):
    registry = RecipeRegistry([SeedProvider(), StoredOnlyProvider("wikibooks", "Wikibooks Cookbook", cakes)])
    app.dependency_overrides[get_registry] = lambda: registry
    try:
        client = TestClient(app)
        body = {"inventory": _owner_inventory(), "assume_staples": True, "servings": 1}
        cake = client.post("/api/recipes/match", json={**body, "dish": "cake"}).json()["matches"]
        both = client.post("/api/recipes/match", json={**body, "dish": "cake", "occasion": "breakfast"}).json()["matches"]
        plain = client.post("/api/recipes/match", json=body).json()["matches"]
    finally:
        app.dependency_overrides.clear()
    assert len([m for m in cake if m["recipe_id"].startswith("wikibooks:")]) == 29
    assert len(both) == 7 and all("breakfast" in m["occasions"] and "cake" in m["dishes"] for m in both)
    assert not any(m["title"].startswith(("Plain Cake", "Breakfast Cake")) for m in plain)
