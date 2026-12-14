# Smart Kitchen Hub — TCSS 490 Artifact 5 (Moonshot)

**Project:** A Raspberry Pi–powered cooking assistant that combines camera-based ingredient recognition, recipe discovery, guided cooking, kitchen inventory, and grocery planning.

**Current state (Nov 29, 2026, end of Week 3):** the app runs on the Raspberry Pi 5 with the Eyoyo 7-inch 1024×600 touchscreen and the Arducam IMX708 camera. One local process on the Pi serves the API and the interface. The app opens at login, works by touch with swipe scrolling and the on-screen keyboard, and survives reboots.

The Scan screen can:
- **take a real photo** with the Pi camera, or
- **upload a photo**, or
- let you pick ingredients by hand.

**Ingredient recognition is simulated by default:** photo suggestions are a fixed demo list, the same for every photo, and are clearly labelled. The user corrects them, enters amounts and saves.

**Real AI recognition (Week 4, M4.1), implemented and tested on the Pi:**
- An optional **Real AI (Claude)** mode sends the photo to Anthropic's Claude API and lists the food it sees, marked *seen* or *unsure*.
- It appears only on a device set up with an API key, and each scan starts in simulated mode.
- Automated tests use mocked API responses. On Nov 29, genuine scans on the Pi touchscreen correctly identified a water bottle and an orange. That's a small first round; see [docs/evaluation/ai-recognition-log.md](docs/evaluation/ai-recognition-log.md).

Also working:
- recipe matching, the full recipe view and guided cooking;
- kitchen inventory with deductions and Undo;
- a grocery list that can move purchased items into My Kitchen.

Inventory and groceries are **demo data stored only in the browser** (localStorage), and recipes are original sample data.

**Planned, not built:**
- external recipe providers (TheMealDB first, Week 4);
- the "Hey Kitchen" voice assistant (backlog only);
- server-side persistence (SQLite, deferred past the Dec 7 demo).

**Progress by week:**
- **Week 1:** scope, scaffold and the simulated five-area demo.
- **Week 2:** hardware acquired and set up; the camera captured a test image after ribbon-cable troubleshooting.
- **Week 3:**
  - Scope refined to v3: *discover recipes from real creators, learn to cook them your way* ([PROJECT_SCOPE](docs/PROJECT_SCOPE.md), ADR-030).
  - M3.1 deployed the app on the Pi.
  - M3.2 added photo upload with simulated suggestions.
  - M3.3 added camera capture in the app.
  - M3.4 fixed touch scrolling, the on-screen keyboard and the layout.
  - UX-03 added grocery → My Kitchen on purchase.

  Details: [ROADMAP](docs/ROADMAP.md#week-3-status-recorded-nov-29-2026), [journal](docs/journal/week-3.md).

## Product areas
1. **Ingredient scanning** — Pi camera capture or photo upload, AI recognition (a core goal; a labelled mock stands in until real recognition is configured, consented to and tested), user confirms/corrects results, then optionally enters an exact quantity, an estimate, or skips quantity.
2. **Recipe discovery** — original sample recipes plus authorized external providers behind one registry (TheMealDB first); creator, publisher and provider attribution; *permitted* sources only. Ranked by available/missing ingredients, time, servings, and preferences, with source attribution and only provider-verified ratings.
3. **Recipe viewing & cooking** — full recipe view (ingredients, quantities, directions, notes, substitutions, safety cautions) and a separate step-by-step cooking mode, both rendered from the same structured recipe record. Timers are an enhancement.
4. **Kitchen inventory** — confirmed ingredients saved with exact/estimated/unknown quantities and units; recipe-completion deductions proposed, confirmed, and undoable; low-stock indicators.
5. **Grocery list** — missing recipe ingredients and manual items, purchased status, optional quantities; kept separate from owned inventory. Phone access later.

Priorities: **P0** end-to-end scan → confirm → match → full recipe view → guided cooking (simulated scan allowed before hardware). **P1** grocery list, quantity-aware inventory, deductions with undo, low-stock, better filtering. **P2** voice, personalization, multi-provider discovery, advanced substitutions, sensors, multi-device sync. Full detail: [docs/PROJECT_SCOPE.md](docs/PROJECT_SCOPE.md).

## Feature status
**Implemented** = working code with tests. **Simulated** = works, but stands in for a real capability and is labelled as demo in the UI. **Partial** = some acceptance criteria met. **Planned** = no code yet.

| Area | Capability | Status | Notes |
|---|---|---|---|
| Scanning | Pick ingredients by hand | Implemented | Scan → "Pick from list": tap catalog items (`GET /api/ingredients`), type free text, or load a fixed "sample suggestions" list (labelled as not recognition) |
| Scanning | Photo upload | Implemented | Scan → "From a photo" → Choose photo: preview on screen; `POST /api/scans` checks the real file type (JPEG/PNG/WebP) and size (≤10 MB) in memory; nothing is stored (ADR-035) |
| Scanning | Pi camera capture | Implemented (on the Pi) | Scan → "From a photo" → **Take photo**: `rpicam-still` capture (~2 s, 1536×864) read from stdout, no file written; one capture at a time; clear errors if the camera is missing, busy or slow; hidden where no camera is configured (ADR-036). Owner-verified: readable close-up of a product label, minor glare |
| Scanning | Ingredient recognition (default) | **Simulated** | `MockVision` returns the same 4 suggestions for every photo (one not in the catalog), with no confidence or amounts; labelled "SIMULATED RESULTS — not detected from your photo" and "demo suggestion" |
| Scanning | Real AI recognition (Claude API) | **Implemented; tested on the Pi with real scans (small first round)** | Only on a device with `SKH_VISION=claude` and an API key, and only after switching **Recognition → Real AI (Claude)** (a notice says the photo is sent to Anthropic). Items are marked *seen* or *unsure*; unsure items are added only if tapped; no amounts or confidence scores; unmapped names kept as "not in catalog"; errors are shown, never replaced by simulated results (ADR-037). Automated tests use mocked responses; real scans are recorded in `docs/evaluation/ai-recognition-log.md` |
| Scanning | Scan with phone | Deployed to the Pi (Dec 6), turned on temporarily (`SKH_PHONE_SCAN=on`); port 8001 checked: only the phone page and upload. **Real-phone test not done yet** | Scan → "From a photo" → **Scan with phone**: a single-use QR code (10 minutes) opens a small page on a phone on the same Wi-Fi or hotspot; one photo is sent to the Hub, checked and recognised like any other photo, and shown in the usual confirmation list (nothing is added to My Kitchen until you save). Off unless `SKH_PHONE_SCAN=on`; only the phone page and upload are reachable on the network (port 8001), the rest of the API stays local. Plain HTTP: use a trusted network or your own hotspot. Photos aren't saved (ADR-052) |
| Scanning | Correct, verify + quantity entry | Implemented (UI) | Remove wrong suggestions, add missing items by typing; per item exact / estimate / unknown, amount + unit; unknown is saved as `null`, never 0; explicit "Save to My Kitchen" |
| Discovery | Curated demo recipes | Implemented (sample data) | 4 **original sample recipes** in `backend/app/data.py` with structured quantities, notes, substitutions, safety cautions, provenance; quantities are illustrative, not kitchen-tested; labelled "Sample recipe" in the UI |
| Discovery | Quantity-aware matching | Implemented | UI calls `POST /api/recipes/match` with the demo inventory: match % over checkable ingredients, missing, not enough, amount not checked, can't check, assumed staples, ranking reasons |
| Discovery | Top 5 / Top 10 / All with explained order | Deployed to the Pi (Dec 4); touch check pending | Numbered cards and "Showing N of M" with the active filters. "How recipes are ordered" lists the deterministic rules: time limit, coverage, ready to cook now, dishes using 2+ kitchen ingredients, standard before Thermomix-style, share on hand, missing, shortfalls, time, title. Every reason on a card names its rule. Ratings are never used (ADR-044) |
| Discovery | Meal, cuisine and dish filters | **Deployed to the Pi (Dec 9)**; checked through the API on the Pi; touch check pending | Meal chips (Any meal, Breakfast, Lunch, Dinner, Snack), plus Cuisine (17 cuisines and regions) and Dish (16 types, plus 7 baking types under a Baking heading since Dec 10: Bread, Cake, Cookies, Pastries, Pies & Tarts, Muffins & Scones, Brownies & Bars; ADR-058) sheets. Hard filters: a recipe whose meal, cuisine or dish isn't known is left out, never guessed. Since Dec 14 a filter searches the whole category, not only recipes using My Kitchen, still ranked by what's in My Kitchen; with no filter, discovery is ingredient-based as before (ADR-060). Each tag comes from the recipe source's own category, area or country, or from a documented title rule (for example "soup"), and the recipe page shows which. Lunch and dinner go to main dishes; breakfast and snack only to clearly breakfast or snack dishes. Vegetarian and vegan are the source's labels. Rules and measurements: ADR-056 |
| Discovery | Clear filters | **Deployed to the Pi and touch-checked by the owner (Dec 14)** | In Find recipes, a **Clear filters (n)** button appears beside Cuisine and Dish whenever a filter is on. One tap resets meal, cuisine, dish and time limit, and results update at once. Servings, "Assume pantry staples", Top 5/10/All, My Kitchen and the grocery list are not changed |
| Discovery | Search recipes by name | Implemented (Dec 14, ADR-061) | A search field at the top of Find recipes. Ignores case and accents ("crepes" finds Crêpes); every word must begin a word of the name. It searches the whole local library whatever is in My Kitchen, and works with the meal, cuisine, dish and time filters. Best name matches come first, then the usual kitchen-based order. A ✕ button and Clear filters empty it; with an empty field, nothing changes |
| Cooking | Beginner / Experienced guidance | Implemented on the Mac; tips approved (Dec 4); not on the Pi | A switch on the recipe page and in guided cooking. Beginner adds a "Before you start" checklist and tips that explain the technique; Experienced gives short technical reminders. Safety tips appear at both levels. Tips are hub content in labelled boxes beside the creator's unchanged steps, matched deterministically to steps (English/Spanish words and ingredients), and contain no amounts, times or temperatures (tested), except verified food-safety temperatures in safety tips: the chicken tip says to check 165°F (74°C) with a thermometer (USDA). Recipes whose steps can't be shown get the checklist plus the source link or QR code (ADR-047) |
| Cooking | Gordon, cooking assistant + local timers | Deployed; AI mode live on the Pi. The chat-conversion fix and the no-density-estimates rule (ADR-051) were redeployed and verified live on Dec 6 | "Ask Gordon" screen (navigation), plus buttons on the recipe page and in guided cooking. Cooking questions, substitutions, measurements, timers. Conversions and timers come from the app's own code, not the AI (weight↔volume refused, with no approximate densities). Kitchen sharing off by default (names only). Never claims to have read a recipe website; sees recipe details only for recipes the app may display. Chat history only in memory for the session. 20 questions per 10 min and 100 per day per device; 15 s timeout. AI only with `SKH_ASSISTANT=on` and the device's API key (model `claude-haiku-5-5`, adjustable with `SKH_ASSISTANT_MODEL`); otherwise a clearly labelled simulated mode. Timers keep counting across screens and without a network (ADR-049) |
| Cooking | "Cook from the original" (split screen) | Deployed to the Pi with `SKH_SPLIT=on`; the owner's five touch checks passed (Dec 6). Since Dec 9 it no longer needs a backend restart after a reboot (ADR-057; reboot check pending). The labwc window rule and the setting are still temporary | Kiosk only, off unless `SKH_SPLIT=on`. Opens a known recipe's page in a separate browser window on the right half: TheMealDB's own page for TheMealDB recipes, clearly named as such, with the original source kept in the attribution (ADR-053); otherwise the original page its provider names; the Hub moves to the left half with attribution, timers, a compact Gordon and a large Close website button. Closing by the window's × is noticed and the Hub returns to full width; "Close and choose another recipe" goes to the recommendations. Never closes the kiosk; a website can't open or close windows. Elsewhere the QR code stays the way to open the original (ADR-050) |
| Discovery | Filters: servings, time, pantry staples | Implemented | Servings scale amounts (backend); time limit chips; opt-in "assume pantry staples" toggle |
| Discovery | Ingredient catalog | Implemented; **142 ingredients deployed to the Pi (Dec 13)** | `GET /api/ingredients`; 142 ingredients with reviewed aliases and staple flags (M4.2 ADR-038; SKH-37b ADR-055; SKH-41 ADR-058): every ingredient used by 10+ of TheMealDB's 793 recipes, plus baking basics (buttermilk, shortening, margarine, chocolate chips, rolled oats, cornmeal, molasses, cream of tartar, pecans, golden syrup, egg yolk, egg white). Aliases are only regional names, varieties or colours of the same ingredient; products made from one (stock, juice, powder) are their own entries or stay "can't check"; ambiguous names ("corn flour", "plum tomatoes", "vanilla", plain "oats") stay unlinked; egg yolks and whites never count as eggs. 81% of TheMealDB ingredient lines are now checkable (was 41%) |
| Discovery | "Can't check" ingredients | Implemented; verified by touch on the Pi (Dec 3) | Recipe ingredients outside the catalog are shown as **Can't check**, never as missing; the match % uses only checkable ingredients, and each card says how many ("Match based on 2 of 4 required ingredients"). Garlic Zucchini Rice has an optional garnish outside the catalog (fresh basil, amount not stated), shown as "Optional · can't check"; it never changes counts, the %, missing items or grocery suggestions |
| My Kitchen | Items saved before the catalog grew | Implemented; verified on the Pi (Dec 3) | Old items that now count as the same ingredient (e.g. "water" + "purified water") no longer break recipes. My Kitchen asks you to **Combine** (only when both amounts are known and compatible) or **Keep separate**; nothing changes until you confirm (ADR-039) |
| Discovery | Recipe provider registry | Implemented; verified on the Pi touchscreen (Dec 3) | All recipe endpoints go through one registry; ids are namespaced (`seed:…`; old bare ids still work); a failing source never breaks the others; the Recipes screen shows a quiet "Recipe sources" line; recipes show creator / publisher / provider, unknown ones left out (ADR-040). Only the sample-recipe source exists until TheMealDB (M4.3) |
| Discovery | TheMealDB (live recipes) | **Implemented; enabled on the Pi and physically verified (Dec 3)** | Off unless `SKH_RECIPE_SOURCES=themealdb` (off on Render, in tests and CI). Searches TheMealDB's free API for the kitchen's most distinctive ingredients (≤ 4 searches, ≤ 8 full recipes, 3 s per call, 6 s per request, in-memory cache). Ingredients outside the catalog show as "can't check"; measures are parsed only when they are a number plus a known unit, otherwise kept as written with the amount unknown. No times, servings or ratings (TheMealDB has none). Attribution: provider page and the original recipe link; no creator or publisher (not provided). Offline or slow: shown as "unavailable right now", sample recipes still listed (ADR-041) |
| Discovery | Recipe library (TheMealDB's full catalog, stored) | **Deployed to the Pi (Dec 9; updated Dec 13)**: 1,434 recipes stored (TheMealDB 793 + Wikibooks 641), library format v3, `SKH_RECIPE_LIBRARY` on; touch check pending | Off unless `SKH_RECIPE_LIBRARY` is set. `python -m app.library sync themealdb` stores TheMealDB's whole catalog (793 recipes on Dec 6) in SQLite on the device through the official API only. Discovery then considers every stored recipe (the best 60 per search go to the usual cookable-first ranking) instead of at most 8, and works offline. Recipes not stored are fetched live. Same recipe ids, attribution and source policy. Storage sits behind a repository interface with portable SQL, so PostgreSQL can be added later (ADR-054, [docs/RECIPE_LIBRARY.md](docs/RECIPE_LIBRARY.md)) |
| Discovery | Wikibooks Cookbook baking recipes | **Deployed to the Pi (Dec 13, ADR-058): 641 recipes, `wikibooks` in `SKH_RECIPE_SOURCES`; touch check pending** | Baking recipes from the Wikibooks Cookbook (**CC BY-SA 4.0**), stored in the recipe library via the official MediaWiki API: polite, identified, stops if busy. 641 of 647 pages stored (Bread 168, Cake 159, Cookies 108, Pastries 98, Pies & Tarts 77, Muffins & Scones 28, Brownies & Bars 26); 70.7% of their ingredient lines link to the catalog. Pancakes, waffles, crêpes and fried or steamed dishes are kept but not shown under Baking filters (Wikibooks' own categories). Strict parsing as for TheMealDB; attribution to "Wikibooks contributors" with the exact revision and history links, licence and an "adapted" note; no images. Off unless `SKH_RECIPE_SOURCES` includes `wikibooks` and the library has them. Review: [docs/evaluation/wikibooks-baking-review.md](docs/evaluation/wikibooks-baking-review.md) |
| Discovery | Tiny Plates (permitted publishers only) | **Disabled for the showcase (owner, Dec 4); code, tests and docs kept** | Not active: the only permitted publisher is Spanish-language (ADR-046). Off unless `SKH_RECIPE_SOURCES` includes `tinyplates` and `TINYPLATES_API_KEY` is set (free plan). One `/pantry` search per request; only publishers on the reviewed allowlist are shown (today Directo al Paladar, CC BY-NC 3.0 ES, Spanish steps; see [docs/SOURCE_RIGHTS.md](docs/SOURCE_RIGHTS.md)); no images; creator, publisher, licence and original link shown; dl/cl converted exactly, ranges and unknown units kept as written; 8 s timeout, in-memory cache, local quota (40/day, 250/week) and Retry-After respected; offline or over quota shows "unavailable" and other sources stay (ADR-042) |
| Discovery | Kiosk source links as QR code | Deployed to the Pi (Dec 4); phone scan pending | On the kiosk, "Scan to open on your phone" shows the exact original recipe address as a QR code, with creator, publisher, provider and licence. Closing returns to the recipe; the kiosk never leaves the app. In a browser, normal links. `npm run check:qr` (ADR-045) |
| Discovery | Preferences, ratings | Planned | No source provides ratings yet; the UI says "No ratings" |
| Viewing & cooking | Full recipe view | Implemented | `GET /api/recipes/{id}/full`: amounts (scaled when servings differ), preparation, substitutions, directions, step safety notes, food-safety cautions, notes, source/licence note, per-ingredient kitchen status |
| Viewing & cooking | Guided cooking | Implemented | One step at a time, large Previous/Next, tappable progress bar, step ingredients with amounts, safety notes, arrow keys; links to/from the full recipe; "Continue cooking" on Home |
| Viewing & cooking | Timers | Planned | Enhancement (P1) |
| Inventory | My Kitchen (demo) | Simulated storage | Add / edit / remove items, availability, exact/estimated/unknown amounts. Stored only in this browser (versioned localStorage, `skh.state` v2); labelled "Demo inventory" |
| Inventory | Low-stock indicators | Implemented (demo) | User-set threshold; status computed by `POST /api/inventory/stock-status`; shown only when amount and threshold are known and comparable |
| Inventory | Deductions after cooking | Implemented (demo) | “Review inventory usage” after guided cooking: backend preview → user ticks lines → `POST /api/deductions/apply` (backend computes results) → **Undo** of the latest update, kept across refresh, refused if those items changed since. Unknown amounts, incompatible units and items not in My Kitchen are never deducted; nothing goes negative (shortfalls mark the item used up with an unknown amount) |
| Grocery list | Manual + recipe items, purchased | Implemented (demo) | Add / edit / remove; “Add” on recipe cards and the recipe view adds missing items (recipe amount) and shortages (backend shortfall). Duplicates combine only when the backend says amounts are compatible; otherwise kept separate with a note. Stored in browser localStorage |
| Grocery list | Purchased → My Kitchen (UX-03) | Implemented (demo) | Ticking an item offers “Add to My Kitchen?”, prefilled and editable; “Not now” keeps the purchase. `POST /api/grocery/transfer` merges compatible amounts into the existing item, never guesses unknown or incompatible ones (the user chooses), restocks used-up items. Moved items stay in Purchased with an “In My Kitchen” badge and can't be added twice; recipe matches update (ADR-034) |
| Platform | Reset demo data | Implemented | Home → “Reset demo data” (confirmation) clears inventory, groceries and the pending undo |
| Platform | Touchscreen layout | Implemented | 1280×720 and the Pi's 1024×600 (1024×564 app area); finger-swipe scrolling, on-screen keyboard with the focused field and dialog buttons kept visible, ≥44 px touch targets; responsive to desktop and phone widths |
| Platform | Device preview / kiosk | Implemented | Desktop "Device preview" shows the app in a simulated 1280×720 bezel; `?mode=kiosk` drops the bezel and preview toggle. On the Pi it runs in a maximized app window (not full screen, so the on-screen keyboard can appear; ADR-033) |
| Platform | Raspberry Pi deployment | Implemented (on the Pi since Nov 25) | `SKH_STATIC_DIR` makes the backend also serve the built frontend (one process on 127.0.0.1 only; tested). systemd user service, Chromium launcher at login, touch/keyboard setup in [device/README.md](device/README.md). Survives reboot; 183 tests pass on the Pi |
| Platform | Voice assistant ("Hey Kitchen") | Planned | Backlog only (SKH-25, SKH-33 hardware research); no audio hardware or code |
| Platform | Server persistence | Deferred | SQLite deferred past the Dec 7 demo (ADR-030); demo data stays in browser storage |

## Architecture
- `frontend/` — React + TypeScript + Vite, no extra runtime dependencies. `src/screens/` (Home, Scan, Kitchen, Recipes, Recipe, Cook), `src/components/` (nav rail, device frame, quantity editor, UI primitives, icons), `src/api.ts`, `src/types.ts`, `src/state.tsx` + `src/storage.ts` (versioned localStorage), `src/router.ts` (hash routes), `src/styles.css`
- `backend/` — FastAPI + Pydantic. `app/models.py` (schemas), `app/units.py` + `app/quantities.py` (units, conversion, comparison), `app/catalog.py` (ingredient catalog), `app/data.py` (sample recipes), `app/matching.py`, `app/deductions.py` + `app/apply.py` (deductions, undo), `app/transfer.py` (grocery → My Kitchen), `app/scans.py` (image validation + simulated suggestions), `app/vision_claude.py` (real recognition via the Claude API, off by default), `app/camera.py` (Pi camera via `rpicam-still`), `app/config.py`, `app/main.py` (routes)
- `device/` — Raspberry Pi deployment: systemd service (with `SKH_CAMERA=rpicam`), app launcher and setup steps, including the touch and on-screen-keyboard settings ([device/README.md](device/README.md)). No Pi-only Python packages are used by the backend or its tests
- `docs/` — scope, architecture, data models, decisions, roadmap, backlog, hardware, journal, portfolio copy

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and the proposed schemas in [docs/DATA_MODELS.md](docs/DATA_MODELS.md).

## Quick start (two terminals)
Requires Python 3.11+ and Node.js 18+ (Vite 6). On macOS/Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Then:
```bash
cd frontend
npm install
npm run dev
```

Open the URL printed by Vite (typically `http://127.0.0.1:5173`). The frontend proxies `/api` to FastAPI.

Demo journeys:
1. **Cooking:** Home → Add ingredients (simulated: tap items, verify amounts, save) → My Kitchen → Recipes (servings, time, pantry-staple toggle) → View → Start guided cooking → Finish → **Review inventory usage** → Update My Kitchen → **Undo** (on the confirmation screen, My Kitchen, or Home).
2. **Groceries:** Recipes → **Add** on a recipe card (or “Add missing to grocery list” in the recipe view) → Grocery → tick an item as purchased → **Add to My Kitchen?** → check the amount → Review → confirm (or **Not now**; later, **Add to My Kitchen…** under Purchased).
3. **Photo scan:** Add ingredients → **From a photo** → **Take photo** (on the Pi) or **Choose photo** → see the photo and the *simulated* suggestions → remove/add items → Verify amounts → Save.

Start over any time with Home → **Reset demo data**.

Display modes:
- **Browser view** (default): responsive layout filling the window.
- **Device preview**: the "Device preview" button at the bottom of the side rail shows the app inside a simulated 1280×720 touchscreen bezel, scaled to fit (desktop windows ≥ 900px wide; the choice is remembered).
- **Kiosk**: open `http://127.0.0.1:5173/?mode=kiosk` — no bezel and no preview toggle. On the Pi, `device/kiosk.sh` opens this in a maximized Chromium app window at login.

Demo inventory and preferences live in this browser's localStorage under `skh.state`; clear site data to reset.

## Verification
```bash
cd backend
python -m pytest -q      # use "python -m"; bare "pytest" currently fails to import the app
```

```bash
cd frontend
npm run build
```

Browser walkthrough (repeatable; no extra dependencies, needs a local Chrome): with the backend and `npm run dev` running,
```bash
cd frontend
npm run walkthrough      # screenshots + report to <system tmp>/skh-walkthrough; exits 1 on any failure
npm run check:normalization   # frontend name lookup must equal the backend's on shared/normalization-cases.json
npm run check:storage         # saved-data migrations (v1/v2 → v3) on representative old data
```
It covers the cooking and grocery journeys (including grocery → My Kitchen and double-count prevention), the photo scan at the Pi's 1024×564 size (rejected fake image, preview, simulated labels, corrections, save, nothing stored), refresh persistence, undo (including the refused-after-edit case), reset, storage migration, overflow and touch-target checks, device preview, kiosk and a 390×844 phone layout. Camera capture itself needs the Pi; on a Mac the walkthrough checks that upload is offered instead. Set `CHROME_PATH` if Chrome is not at the macOS default location, and `BASE_URL` to test another frontend origin (e.g. `BASE_URL=http://127.0.0.1:4173/` for `npm run preview`).

Last verified Nov 29, 2026 (Claude Code session on the owner's Mac): backend **183 passed** (1 Starlette/httpx deprecation warning); frontend build succeeded; walkthrough **36/36** passed with no console errors. On the Pi the same day: 183 passed, service active on 127.0.0.1, a real camera capture through the app returned labelled simulated suggestions and left no files. Owner touchscreen tests (Nov 25–29): navigation, swipe scrolling, on-screen keyboard, guided cooking, grocery → My Kitchen, photo upload, camera capture. Not yet confirmed by touch: deduction review → Undo (covered by the walkthrough).

Earlier, Nov 15 (deployment prep): backend 120 passed (1 Starlette/httpx deprecation warning); frontend build succeeded; walkthrough 29/29 both against the dev servers and against a production-style cross-origin build (see “Deploying to Render”). Earlier the same day: backend 108 passed (1 Starlette/httpx deprecation warning); frontend type-check and production build succeeded; walkthrough 29 checks + 11 layout measurements passed with no console errors. Screenshots in `docs/screenshots/` (Nov 14–15; Pi screenshots not added yet).

## Deploying to Render (prepared, not yet deployed)
Source: public GitHub repository **https://github.com/hsheik20/smart-kitchen-hub** (branch `main`). No Render services have been created yet. The backend is stateless (it stores no inventory, groceries, photos or accounts); demo data stays in each visitor's browser (ADR-028). No secrets are needed.

Create two services from the same repository: the backend first, then the frontend, then add the frontend's URL to the backend's `CORS_ORIGINS`.

**1. Backend — Render *Web Service* (Python)**

| Setting | Value |
|---|---|
| Root Directory | `backend` |
| Runtime | Python 3 |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Health Check Path | `/api/health` |

Environment variables (not secret):

| Name | Value | Notes |
|---|---|---|
| `CORS_ORIGINS` | your frontend's URL, e.g. `https://<your-frontend>.onrender.com` | Comma-separated, scheme + host only, no trailing path. `*` is rejected at startup. Unset = local dev origins only (`localhost`/`127.0.0.1` on ports 5173 and 4173). |
| `SKH_RECIPE_SOURCES` | leave unset | Online recipe sources to turn on (`themealdb`, `tinyplates`, `wikibooks`; Wikibooks is read only from the recipe library, ADR-058). Unset = the four offline sample recipes only; keep it unset on Render (ADR-041). |
| `SKH_RECIPE_LIBRARY` | leave unset | Recipe library file, an absolute path ending in `.sqlite3`, e.g. `~/.local/share/smart-kitchen-hub/recipes.sqlite3`. Fill it with `python -m app.library sync themealdb`. Unset = live sources only (ADR-054). |
| `SKH_ASSISTANT` | leave unset | `on` turns on AI Gordon on a device that has `ANTHROPIC_API_KEY`; unset = simulated Gordon only (ADR-049). |
| `SKH_ASSISTANT_MODEL` | leave unset | Default `claude-haiku-5-5`. |
| `SKH_PHONE_SCAN` | leave unset | `on` turns on Scan with phone on a device on a trusted local network (listener on port 8001; `SKH_PHONE_SCAN_PORT` and `SKH_PHONE_SCAN_HOST` optional); unset = no listener (ADR-052). Never on Render. |
| `SKH_SPLIT` | leave unset | `on` turns on split-screen cooking on the Pi kiosk (needs Chromium and the desktop session); unset = QR code only (ADR-050). |
| `TINYPLATES_API_KEY` | leave unset | Tiny Plates key (secret). Only on a device that turns Tiny Plates on; never in the repository or on Render. |
| `SKH_SOURCE_POLICY` | leave unset | Path to a reviewed source-policy file; unset = `backend/app/providers/source_policy.json` (ADR-042). |
| `PYTHON_VERSION` | `3.12.6` (optional) | Matches the version used for local testing; omit to use Render's default. |

**2. Frontend — Render *Static Site***

| Setting | Value |
|---|---|
| Root Directory | `frontend` |
| Build Command | `npm ci && npm run build` |
| Publish Directory | `dist` |
| Redirects/Rewrites | none needed — the app uses hash routes (`/#/kitchen`), so the server only ever serves `/index.html`. Kiosk mode is `/?mode=kiosk`. |

Environment variables (build time; baked into the public bundle, so never put secrets here):

| Name | Value | Notes |
|---|---|---|
| `VITE_API_BASE_URL` | your backend's URL, e.g. `https://<your-backend>.onrender.com` | No trailing `/api`. Changing it requires a redeploy of the static site. Unset = relative `/api` via the Vite dev proxy (local development). |
| `NODE_VERSION` | `20` or newer (optional) | Vite 6 needs Node 18+; local testing used Node 24. |

**3.** Copy the static site's URL into the backend's `CORS_ORIGINS` and let the backend redeploy. Open the static site, check the Home badge says “Backend connected”, and run through a demo journey.

Local checks that mirror this setup: a clean `npm ci && npm run build` with `VITE_API_BASE_URL` set, served as static files, against a fresh `pip install -r requirements.txt` backend started with the exact start command and `CORS_ORIGINS` set to the static origin — the browser walkthrough passed 29/29 with no console errors (Nov 15).

## API endpoints
Implemented:
- `GET /api/health` — health check; reports `mode: seed-demo`, `vision_enabled: false`
- `GET /api/recipes?ingredients=chicken,zucchini&max_minutes=45&servings=2` — match seed recipes
- `GET /api/recipes/{id}` — single recipe (note: returns `match_pct: 0` and empty matched/missing; unused by the UI)
- `GET /api/ingredients` — ingredient catalog (ids, aliases, staple flags)
- `GET /api/providers` — status of each recipe source (ADR-040); recipe ids are namespaced (`seed:chicken-rice-bowl`), bare ids still accepted
- `POST /api/recipes/match` — quantity-aware matching; body `{inventory: [...], assume_staples, max_minutes, servings}`; stores nothing
- `POST /api/deductions/preview` — proposed deductions for a recipe; body `{recipe_id, servings_cooked, inventory: [...]}`; **preview only, writes nothing**
- `GET /api/recipes/{id}/full` — complete structured recipe (used by the full recipe view and guided cooking)
- `GET /api/units` — canonical unit codes with dimension
- `POST /api/inventory/stock-status` — derived low-stock status (`out/low/ok/unknown`) for client-supplied inventory; stores nothing
- `POST /api/deductions/apply` — body `{recipe_id, servings_cooked, inventory, include: [ingredient ids]}`; recomputes the preview, applies only confirmed deductible lines, returns updated inventory + an undo `batch`; stores nothing
- `POST /api/deductions/undo` — body `{batch, inventory}`; restores the batch's before-snapshots, or **409** if any affected item changed since
- `POST /api/quantities/combine` — body `{pairs: [{existing, incoming}]}`; sums only when both amounts are known and units compatible, otherwise says why not
- `POST /api/grocery/transfer` — body `{inventory, items: [{grocery_id, ingredient_id, display_name, quantity, already_transferred}], choices}`; per item new / added / restock / conflict / already_transferred plus the resulting inventory; stores nothing
- `POST /api/scans?recognition=mock|claude` — the photo as the raw request body (`Content-Type: image/jpeg|png|webp`); 400 empty/truncated, 413 over 10 MB, 415 not JPEG/PNG/WebP (checked by file signature). Default `mock`: **simulated** suggestions (`simulated: true`). `claude` (ADR-037): real recognition when the device is set up for it, else 503; items carry `certainty` (`visible`/`uncertain`) and `evidence`, never amounts or confidence; AI failures 502/503/504 with a plain message. Nothing stored
- `POST /api/scans/capture?recognition=mock|claude` — Pi camera capture through the same path, plus a `preview_data_url`; 503 no camera, 504 timeout, 409 busy or already capturing, 502 capture failed
- `GET /api/scans/recognition` — whether real AI recognition is set up on this device (`{configured, available, provider, model, message}`); never calls the AI service
- `GET /api/camera` — `{configured, available, busy, message}`; never captures
- `GET /api/assistant/status`, `POST /api/assistant/chat`, `POST /api/assistant/convert` — Gordon (ADR-049); status never calls the API; simulated unless AI Gordon is set up
- `GET /api/phone-scan`, `POST /api/phone-scan/sessions {recognition}`, `GET /api/phone-scan/sessions/{id}`, `POST /api/phone-scan/sessions/{id}/cancel` — Scan with phone, kiosk side (ADR-052). The phone side is a separate listener (port 8001) with only `GET /p/{code}` and `POST /p/{code}/photo`
- `GET /api/side-window`, `POST /api/side-window/open {recipe_id}`, `POST /api/side-window/close` — split-screen cooking (ADR-050); 503 when off, 404 unknown recipe, 409 no original page, 403 from another site

The two original GET recipe endpoints keep their v0.1 flat shape for compatibility (ADR-016); the new UI no longer uses them. Interactive docs: `http://127.0.0.1:8000/docs`.

Planned endpoints (server-side inventory, grocery and scan sessions with SQLite, providers) are listed in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#api-roadmap).

## Known issues
- Not deployed to Render yet (the app runs on the Pi). The code is prepared for Render (see “Deploying to Render”), but no Render services exist.
- A Render free-tier backend sleeps when idle; the first request after a pause can take up to about a minute, and the app shows “Cannot reach the backend … retry” meanwhile.
- Demo inventory, groceries and the pending undo live in one browser's localStorage (`skh.state`, version 2); not shared between devices, lost if site data is cleared.
- Only the most recent cooking update can be undone.
- When a deduction uses up an item, its remaining amount is recorded as unknown (“used up”), not zero; the user can correct it by hand.
- Moving a purchased item whose units can't be combined with the kitchen amount asks the user to keep one amount or the other; the two are never added.
- Sample recipe quantities have known inconsistencies flagged for owner review (see `docs/BACKLOG.md`, SKH-03).
- Low-stock "can't compare" messages show raw unit codes (e.g. "clove", "g").
- Simulated recognition (the default) doesn't depend on the photo. Real AI recognition (ADR-037) is implemented but has only been tested with mocked responses; it needs internet and the owner's API key, and it costs money per scan.
- On the Pi, the Raspberry Pi taskbar stays visible above the app (needed so the on-screen keyboard can appear; ADR-033). The photo file picker is the system dialog, whose rows are smaller than the app's.
- Camera photos in dim light come out dark, and close-ups can show glare; the camera mount (planned above the screen) isn't built yet.
- Deduction review → Undo has been verified by the automated walkthrough but not yet by hand on the touchscreen.
- Restricted-instruction recipes show no link to the source URL (no such recipes exist yet).

## Hardware
Status (Nov 29, 2026):
- **Board:** Raspberry Pi 5 (2 GB) on Raspberry Pi OS Trixie.
- **Display:** Eyoyo 7-inch 1024×600 touchscreen (HDMI video, USB touch).
- **Camera:** Arducam IMX708 (ribbon cable, `rpicam-still`).

All three work with the app. Camera images are readable for close-ups in good light; the camera is to be mounted above the screen (not built yet). There's no audio hardware yet. Details: [docs/HARDWARE.md](docs/HARDWARE.md); setup: [device/README.md](device/README.md).

Original plan: Raspberry Pi 5 2GB or 4GB, official Camera Module 3, official 7-inch Touch Display 2. Verify retailer stock, total delivered price, cable and enclosure compatibility before ordering. The 7-inch panel is portrait-native; test landscape layout before enclosure design. See [docs/HARDWARE.md](docs/HARDWARE.md).

## Privacy, safety, rights
- No secrets in git; provider keys stay server-side in environment variables.
- Photos (upload or camera) are validated by type and size and processed in memory only: never written to disk, logged or kept, and never stored in the browser. A camera photo is sent once to the local kiosk browser for the on-screen preview.
- In **Real AI** mode only, the photo is sent once to Anthropic's Claude API, and the screen says so before you take it. Anthropic's published policy (checked Nov 29, 2026): prompts and outputs aren't retained by default for the model used, and aren't used for training without permission. Content flagged by their safety systems may be kept for up to 2 years. Uploads are downsized in the browser first, which also removes location metadata. The API key stays in a private file on the Pi, never in git or the browser (ADR-037).
- AI recognition can be wrong — users always confirm before anything is saved or matched.
- Quantities are never invented; unknown stays unknown, and inventory is only changed after user confirmation.
- Recipe licensing and attribution are checked before storing or displaying full instructions; ratings appear only when a provider supplies them.
- Cooking guidance is informational; use a food thermometer for safe temperatures.
- Inventory and grocery data stay local; phone sync (P2) requires authentication first.

## Course dates
Week 1 progress and portfolio link: Sunday November 15, 2026, 11:59 PM. Class demo: Monday December 7. Final portfolio: Sunday December 13, 11:59 PM.
