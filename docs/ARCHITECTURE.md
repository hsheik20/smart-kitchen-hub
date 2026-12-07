# Architecture — v2 (Nov 14, 2026; statuses updated Nov 29)

Status markers: **[built]** exists in code today, **[sim]** simulated stand-in, **[planned]** not yet implemented.

## Context and flow
```
 [Pi camera: rpicam-still → POST /api/scans/capture]  or  [photo upload → POST /api/scans]  or  [manual pick]
                 |  [built]                                         |  [built]
                 +-------------------> run_scan: validate in memory <+
                                        |
                                 [Vision provider]  MockVision [sim, built]; external AI service [planned]
                                        v
                             [Ingredient candidates]
                                        |
                     [User confirms/edits + optional quantity]   exact | estimated | unknown
                                        v
            +---------------------------+-----------------------------+
            v                                                         v
   [Inventory service] <-- transactions log (SQLite)        [Recipe matching & ranking] <-- [Recipe providers]
     |   ^      low-stock check                                       |       seed [built], TheMealDB [built, opt-in], Tiny Plates [built on Mac, opt-in, allowlisted publishers]   (via the provider registry)
     |   |                                                            v
     |   +-- confirm/undo deductions <-- [Recipe completion]   [Full recipe view] + [Guided cooking mode]
     |                                                                |   (same structured Recipe record)
     +-- shortfalls/low stock ------> [Grocery list] <-- missing ingredients
                                              |
                                    [React touchscreen UI]  (Pi kiosk browser / Mac / phone later)
```
On a Mac (or wherever `SKH_CAMERA` is unset) photo upload replaces capture. Recognition is simulated by default everywhere. Real recognition (Claude API, ADR-037) runs only on a device configured with `SKH_VISION=claude` and an API key, and only for scans where the user switched to it.

## Components
- **Camera adapter** [built Nov 25, ADR-032/036] — `backend/app/camera.py` runs the Pi's `rpicam-still` as a subprocess and reads the JPEG from stdout (no file, no Pi Python packages). Enabled only by `SKH_CAMERA=rpicam`; elsewhere it reports "not configured" and the UI offers upload. *(Supersedes the original plan of a separate Picamera2 uploader in `device/`.)* `device/` now holds the Pi deployment files (ADR-031).
- **Backend API** [built] — FastAPI. Validates all inputs with Pydantic, orchestrates adapters, owns all business rules (matching, units, deductions).
- **Scans and vision** [partly built, ADR-035] — `backend/app/scans.py`: `run_scan(image, source, provider)` validates the image by signature and size in memory and asks a `VisionProvider` for labels, mapped to catalog ingredients (unmapped kept). `MockVision` [sim, built] returns a fixed demo list for every photo, with no confidence or quantities. `ClaudeVision` [built Nov 29; tested with mocked responses and with real scans on the Pi] in `backend/app/vision_claude.py` sends one image per scan to the Claude Messages API, with a JSON schema for the output (name, visible/uncertain, evidence; no amounts or confidence). It is off by default and opt-in per request (`recognition=claude`); failures are returned as errors, never replaced by simulated results (ADR-037). Neither provider writes inventory.
- **Recipe providers** [registry built Dec 3, ADR-040] — `backend/app/providers/`: `RecipeProvider` interface returning canonical `Recipe` objects with namespaced ids (`seed:…`). `RecipeRegistry` is the only way endpoints get recipes; it isolates a failing provider and reports a `SourceStatus` per provider. `SeedProvider` [built] wraps the original recipes in `data.py` and works offline. `TheMealDBProvider` [planned, M4.3]. Providers declare instruction-display permission per recipe; attribution keeps creator, publisher and provider separate.
- **Recipe library** [slice 1 on the Mac, Dec 6, ADR-054] — `backend/app/library/`: TheMealDB's full catalog stored on the device. Importer (fetch only) → `derive.py` (pure) → `RecipeRepository` interface (`SQLiteRecipeRepository` today, portable SQL in `sql.py`, PostgreSQL later). `StoredFirstProvider` wraps the live provider under the same id, so the registry, matching and ranking are unchanged. Off unless `SKH_RECIPE_LIBRARY` is set. See docs/RECIPE_LIBRARY.md.
- **Ingredient catalog & normalizer** [built, small] — `catalog.py`: 30 ingredients with aliases and staple flags, plus a narrow plural fallback (SKH-30, ADR-038). Recipe ingredients outside the catalog are reported as "can't check" by `matching.py`, not as missing, and are left out of the match percentage.
- **Unit service** [built] — `units.py`/`quantities.py`: canonical units, same-dimension conversions only (mass, volume; count units match identically).
- **Matcher/ranker** [built] — quantity-aware matching with shortfalls, servings scaling and ranking reasons (`matching.py`); top-N and the "can't check" state are planned (SKH-29/30).
- **Inventory service** [partly built] — deduction preview / apply / undo and low-stock evaluation exist as stateless endpoints over client-supplied inventory (ADR-017, ADR-025). Stored items and the append-only transaction log remain planned with SQLite.
- **Grocery** [built Nov 15 as browser demo data] — items in versioned localStorage; never mutates inventory implicitly. Duplicate amounts are combined only via `POST /api/quantities/combine`. Moving purchased items to My Kitchen uses `POST /api/grocery/transfer` (stateless, Nov 25, ADR-034). A server-side grocery service remains planned with SQLite.
- **Frontend** [built Nov 14: Home, Scan (simulated; photo upload and camera capture with simulated suggestions added Nov 25), My Kitchen, Recipes, Recipe (full view), Cook (guided); Nov 15: Grocery, deduction Review] — React/TS, no router or UI library. Hash routes (`#/scan`, `#/recipe/{id}`, `#/cook/{id}/{step}`). Demo inventory and UI preferences in versioned localStorage (ADR-022). All quantity, matching, scaling and low-stock logic is called from the backend; the browser only formats values. Layout targets 1280×720 and the Pi's 1024×600 (1024×564 app area) and uses CSS container queries so the same breakpoints apply inside the desktop device-preview bezel. `?mode=kiosk` for the Pi (ADR-023).

Schemas for all of the above: [DATA_MODELS.md](DATA_MODELS.md).

## Planned code layout
Created only when the corresponding backlog item starts (no empty placeholder files):
```
backend/app/
  main.py              app factory, router registration
  schemas/             quantity.py, recipe.py, scan.py, inventory.py, grocery.py
  services/            normalize.py, units.py, matching.py, inventory.py, grocery.py
  providers/           base.py, seed.py, registry.py [built]; themealdb.py + mealdb_parse.py [built Dec 3, M4.3]; tinyplates.py + tinyplates_parse.py, source_policy.py/.json, ingredient_aliases.py [Mac, Dec 3, M4.3b]
  library/             repository.py, sql.py, sqlite_store.py, derive.py, service.py, provider.py, import_themealdb.py, __main__.py [Mac, Dec 6, ADR-054]
  vision/              base.py, mock.py, <service>.py
  routers/             recipes.py, scans.py, inventory.py, grocery.py
  db.py                SQLite connection/migrations (P1)
backend/tests/         one test module per service + API tests
device/                capture.py, upload.py (Pi only; not imported by backend)
frontend/src/          (as built Nov 14)
  api.ts, types.ts     typed fetch client + API types
  state.tsx, storage.ts  app state; versioned localStorage (demo inventory, prefs)
  router.ts, hooks.ts  hash router; data hooks (match, recipe)
  screens/             Home, Scan, Kitchen, Recipes, Recipe, Cook (+ recipeParts)
  components/          NavRail, DeviceFrame, QuantityEditor, ui primitives, Icon
```

## Deployment (prepared Nov 15, not yet live)
Render static site (`frontend/`, `npm ci && npm run build`, publish `dist`) calling a Render web service (`backend/`, `uvicorn app.main:app --host 0.0.0.0 --port $PORT`). The API origin is baked in with `VITE_API_BASE_URL`; the backend allows only the origins in `CORS_ORIGINS` (ADR-028). The backend stays stateless, so restarts and free-tier sleep lose nothing. Details and dashboard settings: README “Deploying to Render”.

**Raspberry Pi (prepared Nov 25, not yet run on the device; ADR-031):** one `uvicorn` process on 127.0.0.1:8000, started by a systemd user service, serves `/api` and — because `SKH_STATIC_DIR` points at `frontend/dist` — the built frontend from the same origin. API routes are registered before the static mount. Chromium opens `/?mode=kiosk` from the labwc autostart file. Setup: [device/README.md](../device/README.md).

## Data strategy
- Weeks 1–2: in-memory seed data; no database.
- SQLite (single local file, git-ignored) for inventory items, inventory transactions, grocery items, and cached provider recipes (within provider terms) — **deferred past the Dec 7 demo** (ADR-030; originally Week 3). Stdlib `sqlite3` or SQLModel — decide when SKH-12 starts.
- Scan sessions keep candidates only; images are discarded after recognition unless the user opts in.
- Recipe ingestion keeps source links, attribution, and permission status. No scraping without access/use review.

## API roadmap
Implemented:
- `GET /api/health`
- `GET /api/recipes?ingredients=&max_minutes=&servings=` (presence-based match)
- `GET /api/recipes/{id}`
- `GET /api/ingredients` (Nov 14)
- `POST /api/recipes/match` — quantity-aware matching; inventory in request body, stateless (ADR-017) (Nov 14)
- `POST /api/deductions/preview` — deduction preview; inventory in request body, writes nothing (Nov 14).
- `GET /api/recipes/{id}/full` — structured `Recipe` (Nov 14, Phase 3)
- `GET /api/units` — unit codes + dimension (Nov 14, Phase 3)
- `POST /api/inventory/stock-status` — derived low-stock status; stateless (Nov 14, Phase 3)
- `POST /api/deductions/apply`, `POST /api/deductions/undo` — confirmed deduction and exact undo; stateless (Nov 15, ADR-025)
- `POST /api/quantities/combine` — compatible-only quantity sums for grocery merges (Nov 15, ADR-026)
- `POST /api/grocery/transfer` — purchased items → My Kitchen plan + resulting inventory; stateless (Nov 25, ADR-034)
- `POST /api/scans` — photo as the raw request body; validated in memory; simulated suggestions (Nov 25, ADR-035)
- `POST /api/scans/capture`, `GET /api/camera` — Pi camera capture through the same scan path; camera status (Nov 25, ADR-036)
- `?recognition=mock|claude` on both scan endpoints, and `GET /api/scans/recognition` — real AI recognition, opt-in (Nov 29, ADR-037)

(`POST /api/deductions/preview` replaced the planned `POST /api/recipes/{id}/deduction-preview` path.)

Planned (shape may change; see DATA_MODELS.md):
| Method & path | Purpose | Priority |
|---|---|---|
| `GET /api/scans/{id}`, `POST /api/scans/{id}/confirm` | Stored scan sessions — not needed while scans are stateless and confirmation saves to browser demo inventory; revisit with SQLite | P1 |
| `GET /api/recipes` (extended) | Matching using inventory or explicit list, filters, ranking reasons | P0/P1 |
| `GET/POST/PATCH/DELETE /api/inventory[/{id}]` | Inventory items (every change writes a transaction) | P1 |
| `GET /api/inventory/transactions` | Change history | P1 |
| `POST /api/deductions/preview` (persisted inventory) | Read inventory from SQLite instead of the request body | P1 |
| `POST /api/inventory/deductions` | Confirm a proposal (atomic batch) | P1 |
| `POST /api/inventory/deductions/{batch_id}/undo` | Reverse a batch | P1 |
| `GET/POST/PATCH/DELETE /api/grocery[/{id}]` | Grocery items | P1 |
| `POST /api/grocery/from-recipe/{id}` | Add missing (and optionally short) ingredients | P1 |
| `GET /api/providers/status` | Provider availability | P2 |

## Operational risks
- Vision false predictions → mandatory confirmation; candidates never saved directly
- Wrong or rough quantities → accuracy flag on every quantity; deductions previewed, confirmed, undoable
- Unit mismatch (e.g. "1 cup rice" vs "500 g rice") → skip and show "can't compare", never guess density
- Recipe API unavailable/rate limited → seed fallback; cache only under provider terms
- Copyrighted steps → display only when permitted; otherwise link to the source
- No provider ratings → show "unavailable", never zero or invented
- Pi touchscreen orientation/cable fit → test before enclosure work
- Hardware late → Mac upload/simulation keeps the demo working
- Expanded scope vs 50-hour budget → P0 freeze before P1; P1 may ship partial and labelled
- API credentials/cost → server-side secrets, request caps

## Security
Private-by-default uploads; cap size and allowed MIME types; strip metadata; no user-supplied file paths. Bind to localhost/LAN only; no public unauthenticated endpoints. Phone/multi-device access (P2) requires authentication and HTTPS before it is enabled. Sanitize logs (no images, no keys).
