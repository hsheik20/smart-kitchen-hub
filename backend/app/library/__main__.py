"""Recipe library command line (ADR-054). Run from backend/ with the same environment as the service:

    SKH_RECIPE_LIBRARY=~/.local/share/smart-kitchen-hub/recipes.sqlite3 python -m app.library sync themealdb
    ... python -m app.library status
    ... python -m app.library rebuild themealdb      # re-derive offline after a matching-rule change

`--db PATH` overrides SKH_RECIPE_LIBRARY. Prints counts only; never recipe text.
"""
from __future__ import annotations

import argparse
import sys

from ..config import parse_library_path
from . import derive
from .import_themealdb import fetch_catalog
from .import_wikibooks import fetch_baking
from .service import ImportRefused, RecipeLibrary
from .sqlite_store import SQLiteRecipeRepository

FETCHERS = {"themealdb": fetch_catalog, "wikibooks": fetch_baking}


def main(argv: list[str] | None = None) -> int:
    import os
    p = argparse.ArgumentParser(prog="python -m app.library", description="Smart Kitchen Hub recipe library")
    p.add_argument("--db", help="SQLite file (default: SKH_RECIPE_LIBRARY)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sync", help="download a provider's catalog through its official API and store it")
    s.add_argument("provider", choices=sorted(FETCHERS))
    s.add_argument("--dry-run", action="store_true", help="download and check, store nothing; print counts")
    s.add_argument("--limit", type=int, help="wikibooks: fetch at most N listed pages (incomplete by design)")
    s.add_argument("--titles-file", help="wikibooks: fetch only the page titles listed in this file, one per line")
    r = sub.add_parser("rebuild", help="re-derive stored recipes with the current matching rules (offline)")
    r.add_argument("provider", choices=sorted(derive.PARSERS))
    sub.add_parser("status", help="show what is stored")
    args = p.parse_args(argv)

    try:
        path = parse_library_path(args.db or os.environ.get("SKH_RECIPE_LIBRARY"))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    if path is None:
        print("Set SKH_RECIPE_LIBRARY or pass --db /absolute/path/recipes.sqlite3", file=sys.stderr)
        return 2
    library = RecipeLibrary(SQLiteRecipeRepository(path))

    if args.cmd == "sync":
        if args.provider == "wikibooks":
            titles = None
            if args.titles_file:
                with open(args.titles_file, encoding="utf-8") as fh:
                    titles = [ln.strip() for ln in fh if ln.strip()]
            result = fetch_baking(limit=args.limit, titles=titles)
            print(f"listed {result.listed} baking pages; downloaded {len(result.records)} in {result.requests} requests; "
                  f"problems: {'; '.join(result.problems) or 'none'}")
        else:
            result = FETCHERS[args.provider]()
            print(f"downloaded {len(result.records)} records ({result.extra_found} found only through category lists); "
                  f"invalid ids {result.invalid}; failed requests "
                  f"{', '.join(result.failed_letters + result.failed_categories) or 'none'}")
        if args.dry_run:
            report = library.check_records(args.provider, result.records)
            print(f"dry run (nothing stored): usable {report['usable']}, rejected {report['rejected']} "
                  f"{dict(sorted(report['reasons'].items()))}")
            return 0
        try:
            rep = library.import_records(args.provider, result.records, complete=result.complete)
        except ImportRefused as exc:
            print(f"refused: {exc}", file=sys.stderr)
            return 1
        print(f"saved: added {rep.saved.added}, updated {rep.saved.updated}, unchanged {rep.saved.unchanged}, "
              f"removed {rep.saved.removed}{'' if rep.removed_allowed else ' (removal skipped: download incomplete)'}; "
              f"rejected {rep.rejected}; {rep.recipes} recipes stored")
        return 0 if result.complete else 1
    if args.cmd == "rebuild":
        print(f"{library.rebuild(args.provider)} recipes rebuilt")
        return 0
    library.ensure_current()
    for provider in library.repo.providers() or []:
        s = library.summary(provider)
        print(f"{provider}: {s.recipes} recipes from {s.source_records} records; last download {s.last_retrieved}; "
              f"rules {'current' if s.derived_with == derive.fingerprint() else 'outdated'}")
    if not library.repo.providers():
        print("empty")
    return 0


if __name__ == "__main__":
    sys.exit(main())
