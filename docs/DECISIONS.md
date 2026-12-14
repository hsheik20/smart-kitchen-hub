# Architecture decision record (ADR)

## ADR-001 — Solo five-week project
Decision: Solo artifact; hardware/software kitchen companion rather than another focus-tracker derivative. Rationale: personal interest, diverse learning, demonstrable artifact.

## ADR-002 — Hybrid recipe providers
Decision: Seed/authorized recipes first, abstract recipe provider interface, integrate TheMealDB or similarly permitted API after core workflow works. Rationale: reliable cooking demo without scraping risk or provider coupling.

## ADR-003 — Separate vision and matching
Decision: AI proposes ingredients; human confirms; deterministic code ranks recipes. Rationale: testability, accuracy and explainability.

## ADR-004 — Cross-platform development
Decision: Mac simulation works before Raspberry Pi arrives. Device adapter isolated; Raspberry Pi camera implemented only on actual hardware. Rationale: avoid losing Week 1 to shipping.

## ADR-005 — Tentative hardware
Decision: Raspberry Pi 5 2GB or 4GB + Camera Module 3 + 7-inch Touch Display 2; exact SKU purchase pending verified retailer quote and total. Rationale: official accessory compatibility, graphical browsing, cost ceiling approximately $250.

## ADR-006 — No unauthorized recipe replication
Decision: Keep provenance, creator attribution, and instruction permission explicitly in recipe model. External discovery can link to original site rather than display unlicensed instructions. Rationale: creator rights, provider terms, maintainability.

---
## Decisions added Nov 14, 2026 (scope v2)
ADR-001 to ADR-006 above are unchanged and still in force unless noted below.

## ADR-007 — Expand product scope to five areas
Decision: Product covers ingredient scanning, recipe discovery, recipe viewing & guided cooking, kitchen inventory, and grocery list. P0 remains the scan → confirm → match → full view → guided cooking flow; inventory quantities, deductions, low stock, and grocery list are P1; voice, personalization, multi-provider/creator imports, advanced substitutions, sensors, and sync are P2. Amends v1 scope, where inventory was P2 and grocery lists were absent. Rationale: owner's finalized vision; P1/P2 tiers protect the 50-hour budget.

## ADR-008 — Quantity model separates availability, amount, and accuracy
Decision: Every quantity is `{amount, unit, accuracy ∈ exact|estimated|unknown, display_text}`; inventory availability is a separate field. Unknown amounts are stored as `null`, never defaulted. Rationale: users often know they have an item but not how much; deductions and comparisons must not rest on invented numbers.

## ADR-009 — Same-dimension unit conversion only
Decision: Convert within mass or within volume using fixed factors; count units match only themselves; no mass↔volume density conversion. Incomparable lines are reported as "can't compare". Rationale: deterministic, testable, avoids silent errors.

## ADR-010 — Append-only inventory transactions; confirm-then-commit deductions with undo
Decision: Inventory changes are recorded as transactions with before/after snapshots. Recipe completion produces a preview; the user confirms an atomic batch; undo writes reversal transactions and is refused if later changes touched the same items. Rationale: user trust, auditability, exact undo.

## ADR-011 — Grocery list is separate from inventory
Decision: Grocery items never count as owned. Marking purchased does not change inventory unless the user explicitly adds the item with a confirmed quantity. Rationale: avoids double counting and false availability.

## ADR-012 — Introduce SQLite in Week 3 for P1 data
Decision: Stay in-memory through Week 2; add a single local SQLite file (git-ignored) for inventory, transactions, grocery items, and cached provider recipes when SKH-12 starts. Library choice (stdlib `sqlite3` vs SQLModel) deferred to that issue. Rationale: persistence is genuinely needed only once inventory exists.

## ADR-013 — One structured recipe record for both views
Decision: Full recipe view and guided cooking mode render the same `Recipe` object (structured ingredients, steps with ingredient references, notes, substitutions, safety cautions). Rationale: no content drift between views; quantities available in cooking mode.

## ADR-014 — Every simulated feature is labelled
Decision: Simulated scanning and demo inventory/grocery data are visibly labelled in the UI and in the README feature-status table until backed by tested functionality. Rationale: academic honesty and CLAUDE.md rule 5.

## ADR-015 — Phone/multi-device access deferred and gated on auth
Decision: Phone sync is P2; until authentication and HTTPS exist, the backend binds to localhost/LAN only. Rationale: inventory and photos are personal data.

---
## Decisions added Nov 14, 2026 (Phase 2 backend: structured recipes and deterministic logic)
ADR-001 to ADR-015 are unchanged.

## ADR-016 — Structured `Recipe` is canonical; legacy GET endpoints are an adapter
Decision: `backend/app/data.py` stores the four original sample recipes as structured `Recipe` records (quantities, notes, substitutions, safety cautions, `RecipeSource` with `is_sample_data: true`), validated against the schema and ingredient catalog at import. `GET /api/recipes` and `GET /api/recipes/{id}` keep their v0.1 flat response shape by deriving it from the structured record (required ingredient names only; step text only), so the current frontend works unchanged. Rationale: one source of truth (ADR-013) without a frontend change in this phase. The flat shape is retired once the full recipe view (SKH-05) consumes the structured record.

## ADR-017 — Stateless matching and deduction preview until SQLite
Decision: Until persistence exists (ADR-012), `POST /api/recipes/match` and `POST /api/deductions/preview` take inventory records in the request body and store nothing. One inventory record per ingredient per request; duplicates (after alias resolution) are rejected with 422 because there is no rule for which record a deduction should use. Unknown explicit `ingredient_id`s are rejected; unmapped names are kept and returned in `unmapped_inventory`. Rationale: lets matching and deduction logic be built and tested now without pulling SKH-12 forward.

## ADR-018 — Pantry-staple assumption is opt-in and presence-only
Decision: Catalog ingredients may be flagged `is_staple` (oil, salt, black pepper, water). Matching accepts `assume_staples` (default `false`). When true, a *required* staple that is absent from inventory gets status `assumed_staple`, counts as present for `match_pct`, and is listed in `assumed_staples` and `rank_reasons`. It is never quantity-compared, never overrides an actual inventory record, and never produces a deduction. Rationale: resolves the DATA_MODELS open question on staples without inventing availability or quantities; the user sees exactly what was assumed.

## ADR-019 — Decimal amounts, reporting precision, and rounding direction
Decision: Amounts are `Decimal`, serialized as JSON strings (e.g. `"14.787"`), and accepted as numbers or strings. Conversions and comparisons use full precision in the shared unit; reported amounts are rounded to 0.001 of their unit. Shortfalls and deductions round **up** and remaining stock rounds **down**, so a real shortfall never displays as zero and remaining stock is never overstated. Scaling by servings never rounds a requirement to zero. Rationale: deterministic, testable output with conservative error direction.

## ADR-020 — Servings scaling and optional ingredients in matching/deductions
Decision: When both the requested servings and the recipe's servings are known, required amounts are scaled by `requested / recipe` (unknown amounts stay unknown; the original `display_text` is dropped because it no longer describes the scaled amount). Otherwise amounts are used as written and a reason/warning says so. Optional ingredients are excluded from `match_pct` (reported as `optional_missing` when absent) and default to `include: false` in deduction previews. A preview line that would use all remaining stock, or more than inventory shows, is `will_deduct_to_zero` with `proposed_availability: out` for the user to review. Rationale: shortages and deductions are meaningless unless they reflect the amount actually cooked; optional ingredients may not have been used.

---
## Decisions added Nov 14, 2026 (Phase 3 part 1: touchscreen frontend)
ADR-001 to ADR-020 are unchanged.

## ADR-021 — Frontend calls the backend for every quantity decision
Decision: The browser never compares, converts, scales, or sums quantities. Matching, shortfalls, servings scaling and low-stock status come from the API (`POST /api/recipes/match`, `POST /api/inventory/stock-status`); the UI only formats returned values. Two small read endpoints were added so the UI does not duplicate backend data: `GET /api/recipes/{id}/full` (structured recipe) and `GET /api/units`. The browser does map typed names to catalog ids using the catalog's own aliases, only to keep one inventory item per ingredient; the backend still validates. Rationale: CLAUDE.md rule 4 (deterministic, tested logic in one place).

## ADR-022 — Demo inventory and preferences in versioned localStorage
Decision: Until SQLite (ADR-012), My Kitchen items and UI preferences (servings, time limit, staples toggle, device preview, last cooking position) are stored in browser localStorage under `skh.state` with `version: 1`. A missing or different version, or unreadable data, resets to empty with a visible notice; no silent migration. The UI labels this as demo inventory stored only in this browser. Saving from the simulated scan replaces an existing item's amount after the user sees "Replaces current: …" and confirms by saving. Rationale: a usable demo without pulling persistence forward, while staying honest about where data lives.

## ADR-023 — Display modes: browser, device preview, kiosk
Decision: The same app renders in three modes. Browser view fills the window responsively. Device preview (a desktop presentation aid, remembered in preferences, only on windows ≥ 900px wide) renders the app at exactly 1280×720 inside a simulated bezel scaled to fit. Kiosk (`?mode=kiosk`) fills the screen with no bezel or toggle and ignores the preview preference. Layout uses CSS container queries on the app root so breakpoints respond to the app's own size, which keeps the framed preview identical to the real 1280×720 screen. Rationale: present the hardware concept on a laptop without implying the Pi build exists, and keep one layout path.

## ADR-024 — No new frontend dependencies
Decision: Hash-based routing, icons (inline SVG), and UI components are written in-project instead of adding a router, icon or component library. Rationale: small bundle for the Pi, fewer supply-chain and upgrade risks in a five-week project.

---
## Decisions added Nov 15, 2026 (Phase 3 part 2: grocery list and confirmed deductions)
ADR-001 to ADR-024 are unchanged.

## ADR-025 — Stateless apply/undo for cooking deductions
Decision: `POST /api/deductions/apply` takes the client's inventory and the list of lines the user ticked, recomputes the preview on the server, and applies only lines whose status is `will_deduct` / `will_deduct_to_zero`. It returns the full updated inventory and a `DeductionBatch` with before/after snapshots of each changed item. A line that would reach or pass zero marks the item `out` with quantity **unknown** (`display_text: "used up"`), never zero or negative, because the true remainder isn't known. `POST /api/deductions/undo` restores the before-snapshots only if every affected item still equals its after-snapshot (otherwise 409, all-or-nothing). The browser stores only the latest batch (survives refresh). Rationale: keeps all arithmetic and the undo safety rule in tested backend code (ADR-010, ADR-021) without pulling SQLite forward; the snapshot comparison is the stateless stand-in for "no later transaction touched these items".

## ADR-026 — Grocery list in the browser; combine quantities only when compatible
Decision: Grocery items live in browser localStorage next to the demo inventory. Adding an ingredient already on the unpurchased list asks `POST /api/quantities/combine`: amounts are summed (in the existing unit, least-certain accuracy) only when both are known and compatible; otherwise the new entry is kept as a separate line with a note, or skipped if it has no amount. Moving purchased items to My Kitchen is a separate two-step action: the user checks amounts, sees the result per item (new / restock / added / can't combine), and for incompatible units explicitly chooses which amount to keep. Supersedes the DATA_MODELS rule "otherwise the quantity becomes unknown with a note", which would discard information. Rationale: ADR-011 (grocery ≠ inventory), CLAUDE.md rule 6 (no silent merges, no invented amounts).

## ADR-027 — Browser storage version 2
Decision: `skh.state` moves to `version: 2` (`inventory`, `groceries`, `lastDeduction`, `prefs`). Version 1 data is migrated explicitly (inventory and preferences kept, empty grocery list); any other version or unreadable data resets with a visible notice. "Reset demo data" (with confirmation) clears inventory, groceries, the pending undo and the cooking position, and keeps display preferences. Rationale: adding groceries without discarding a user's demo inventory.

---
## Decisions added Nov 15, 2026 (deployment preparation)
ADR-001 to ADR-027 are unchanged except where ADR-028 narrows ADR-015.

## ADR-028 — Public stateless demo deployment on Render; configuration by environment
Decision: The demo may be deployed publicly as a Render static site (frontend) plus a Render web service (backend). This narrows ADR-015 (backend on localhost/LAN only until authentication): the deployed backend stores nothing — no inventory, groceries, photos, accounts or logs of user data; every request carries the browser's demo data and receives a computed result — so there is no personal data to protect server-side. Phone sync, uploads, persistence and anything storing user data remain gated on authentication + HTTPS as ADR-015 says. Configuration is by non-secret environment variables only: `VITE_API_BASE_URL` (frontend, build time; unset = relative `/api` through the Vite dev proxy) and `CORS_ORIGINS` (backend; explicit comma-separated origins, `*` refused at startup, unset = local dev origins). CORS allows `GET` and `POST` with `Content-Type` only, no credentials. Hash routing means the static site needs no rewrite rules. Rationale: a shareable demo for the course without weakening the privacy rule for features that will store data.

---
## Decisions added Nov 22, 2026 (Week 2 hardware)

## ADR-029 — Hardware as acquired
Decision: The project hardware is a Raspberry Pi 5 running Raspberry Pi OS, a touchscreen display, and an Arducam IMX708 camera module (instead of the official Camera Module 3 named in ADR-005; same sensor family). The camera has produced a test image on the Pi; no capture code exists yet. ADR-004 still applies: Pi-only camera code stays in `device/` and is never imported by the backend or its tests. Rationale: records what was actually bought so later capture and kiosk work (SKH-07, SKH-17) targets the real parts.

---
## Decisions added Nov 25, 2026 (Week 3 re-plan)

## ADR-030 — Product direction v3 and Weeks 3–4 delivery plan
Decision: The value proposition is "discover recipes from real creators, learn to cook them your way". The hub retrieves recipes from multiple authorized sources through a provider registry (TheMealDB first; others only after their access, terms, attribution, caching and cost are verified), keeps creator / publisher / provider attribution separate, ranks with deterministic and explained rules, and offers skill-adaptive guidance as hub content shown beside the creator's text — never rewriting, splitting or adding amounts, times or temperatures to it. Showing a recipe and adapting it are separate permissions. Real AI ingredient recognition remains a core capability; the mock recognizer is temporary scaffolding, labelled as such. Real recognition stays disabled by default until configuration, consent and tests are complete, and it may return labels outside the catalog (marked unmapped, never discarded) but never quantities or confidence scores. The Dec 7 demonstration may use the labelled mock if real recognition is not finished and tested by then; real recognition remains the intended finished feature. Delivery: Week 3 = Pi deployment, blocking 1024×600 fixes, SKH-07/08 with mock recognition (plus at most 2 h of contingency for a real vision adapter spike if the core milestones finish within budget); Week 4 = provider registry, TheMealDB, catalog + "can't check" state, top 5/10, minimal guidance, offline rehearsal. **SQLite (ADR-012) is deferred past the Dec 7 demo**; browser demo data (ADR-022, ADR-027) persists on the single Pi kiosk in the meantime and stays labelled. This changes ADR-012's timing only; ADR-010's transaction-log design is unchanged for when SQLite lands. Rationale: P0 items carried over from Week 2 come first; the clarified vision puts discovery and guidance ahead of server persistence; 12 h per week leaves no room for both.

## ADR-031 — Raspberry Pi deployment: one local process serves API and frontend
Decision: On the Pi, a single `uvicorn` process (one worker, bound to 127.0.0.1) serves both `/api` and the production frontend build, started by a systemd service. The backend mounts the built frontend only when `SKH_STATIC_DIR` is set; unset (development, tests, Render) behaves exactly as before. API routes are registered before the static mount, so `/api/*` never falls through to the frontend. The frontend is built on the Mac (`npm run build`) and copied to the Pi, so Node is not needed on the Pi. Chromium opens `http://127.0.0.1:8000/?mode=kiosk` at desktop login via the labwc autostart file. Same origin means no CORS configuration and no Vite proxy on the Pi; hash routing needs no rewrites. Nothing listens beyond localhost, consistent with ADR-015. Rationale: the smallest reliable setup for a 2 GB Pi 5 — no nginx, Docker, or Node runtime — while keeping the Render deployment (ADR-028) unchanged.

## ADR-032 — Backend-controlled camera capture (planned; implemented in Week 3 milestone M3.3)
Decision: On the Pi, the backend triggers capture: a `POST /api/scans/capture` endpoint calls a small `CameraAdapter` that runs the Raspberry Pi command-line tool `rpicam-still` as a subprocess. The JPEG is written to stdout (`-o -`), read into memory, and the call has a timeout and a reduced capture resolution. The image then goes through the same validation and recognition path as an uploaded photo (`POST /api/scans`, SKH-08). No image file is written and no photo is kept. The adapter is chosen by an environment variable. It is off by default, and where no camera is configured (Mac, Render, tests) the endpoint returns 503 and the UI offers photo upload. Tests use a fake adapter, and **no Raspberry Pi Python package (e.g. Picamera2) is imported by the backend or its tests.**

Relationship to earlier ADRs: this **narrows ADR-029 / ADR-004**. They said Pi-only camera code stays in `device/` and is never imported by the backend; the device process was to capture and upload (device/README, Week 2). The invariant kept is the one that matters for cross-platform development: the backend and its tests import no Pi-only packages, and they run unchanged on a Mac. What changes is that capture is started by the backend process through an external command, rather than by a separate device-side uploader. `device/` now holds the Pi deployment files (ADR-031).

Rationale: Chromium in the kiosk cannot reliably use the Pi's ribbon-cable camera as a web camera, so the browser cannot capture directly. A separate uploader process would add a second service, a local network hop and its own failure modes. The backend already runs on the Pi, on localhost only (ADR-015, ADR-031).

## ADR-033 — Pi kiosk runs as a maximized app window, not full screen (Nov 25, 2026)
Decision: `device/kiosk.sh` opens Chromium with `--app=… --start-maximized` instead of `--kiosk`. A labwc window rule in `~/.config/labwc/rc.xml` (`<windowRule identifier="chrom*" serverDecoration="no"/>`) removes the title bar. The Raspberry Pi taskbar stays visible, so the app area is 1024×564 rather than 1024×600. The touchscreen entry in the same file uses `mouseEmulation="no"`, and the on-screen keyboard is set to Autodetect (`raspi-config nonint do_squeekboard S2`). In kiosk mode the app scrolls the focused field back into view when the window is resized.

Rationale: found on the device on Nov 25. The on-screen keyboard (squeekboard) is a layer-shell "top" surface, and labwc hides that layer while a window is full screen. Under `--kiosk`, squeekboard opened when a field was tapped but stayed hidden behind Chromium, so no quantity could be typed (UI-02). With a maximized window the keyboard appears, and labwc shrinks the window above it instead of covering the field. Touch mouse emulation (written by Raspberry Pi OS's `autotouch` helper) turned finger swipes into mouse drags and also suppressed the keyboard. This changes only the window mode in ADR-031; the single-process, localhost-only setup is unchanged. Trade-off: the taskbar is visible and the user can leave the app, which is acceptable for a single-owner kitchen device. The taskbar's keyboard button is a manual fallback.

## ADR-034 — Purchased grocery items → My Kitchen through a stateless, tested endpoint (UX-03, Nov 25, 2026)
Decision: Marking a grocery item purchased now offers to add it to My Kitchen straight away, in a sheet prefilled with the grocery item's name, amount and unit. The user can edit the amount (or choose Unknown) and reviews the result before confirming; "Not now" keeps the purchase and changes nothing. The merge rules from ADR-026 move from frontend code into `POST /api/grocery/transfer` (`app/transfer.py`). Like the deduction endpoints, it is stateless (ADR-017/025): it takes the inventory and the confirmed items and returns, per item, new / added / restock / conflict / already_transferred, plus the resulting inventory. It stores nothing. Compatible known amounts are summed in the kitchen unit; an unknown amount or incompatible units are never guessed (the user keeps the kitchen amount or uses the amount bought); one record per ingredient, including aliases and repeated purchases. Moved items stay in Purchased with an "In My Kitchen" badge (`transferred_at` on the grocery item, added without a storage version change) and can't be un-ticked, so the same purchase is never added twice; the endpoint also skips items flagged `already_transferred`. This refines ADR-026's "Move to My Kitchen" (which removed moved items from the list); ADR-011 is unchanged: nothing reaches inventory without explicit confirmation. Rationale: the owner's device test found the existing move button too easy to miss, and the merge rules had no tests.

## ADR-035 — Photo upload as raw bytes, one scan path, simulated suggestions (M3.2 / SKH-08, Nov 25, 2026)
Decision: `POST /api/scans` takes the image as the raw request body (`Content-Type: image/*`), not a multipart form. The endpoint reads at most 10 MB (stopping early, 413), detects the type from the file signature (JPEG, PNG, WebP; anything else 415, regardless of name or declared type), rejects empty or truncated files (400), and passes the bytes to `run_scan(image, source, provider)` in `app/scans.py`. The Pi camera endpoint (SKH-07, ADR-032) will call the same function with `source="camera"`, so validation and recognition exist once. Images stay in memory: nothing is written to disk (tested by forbidding file APIs during a request), the image is not returned, and the response is not stored. The only provider is `MockVision`, which ignores the image and returns the same fixed labels every time (one deliberately not in the catalog); responses carry `simulated: true` and a notice, and candidates have no confidence or quantity. The UI labels them "SIMULATED RESULTS — not detected from your photo" and "demo suggestion", adds them to the existing Selected list for removal or correction, and reuses Verify amounts and Save. The preview is a local object URL that is released when replaced or after saving; nothing about the photo goes into browser storage. Suggestions for ingredients already in My Kitchen start from the current amount, so saving unchanged doesn't erase it. Rationale: raw bodies need no new dependency (`python-multipart`) and avoid multipart's spooling of large uploads to temporary files; one shared path keeps M3.3 small.

## ADR-036 — Camera capture implementation details (M3.3 / SKH-07, Nov 25, 2026)
Decision: Implements ADR-032. `app/camera.py` runs `rpicam-still -n -t 1500 --width 1536 --height 864 -q 85 --thumb none -o -` with `asyncio.create_subprocess_exec` (no shell), reads the JPEG from stdout, and kills the process after 15 s. The camera is enabled only by `SKH_CAMERA=rpicam` in `device/skh-backend.service`; unset (Mac, Render, tests) means "not configured", so the UI offers photo upload only. `POST /api/scans/capture` passes the bytes to the same `run_scan` as uploads (ADR-035); `GET /api/camera` reports configured/available/busy using `rpicam-still --list-cameras` and never captures. One capture at a time: an `asyncio.Lock` refuses overlapping requests with 409, and the UI disables both photo buttons while busy. Failures are mapped to plain messages: not detected / software missing 503, timeout 504, camera in use 409, other or unusable image 502. The capture response includes the JPEG as a `data:` URL so the kiosk can show what was taken; it goes only to the requesting local browser, is never stored, and is discarded with the rest of the screen state. 1536×864 is the IMX708's fast binned mode (about 1.8 s per capture on the Pi 5, ~85–90 KB); `--autofocus-on-capture` was measured at ~5 s and left off in favour of the default autofocus during the 1.5 s settle. No OS camera configuration was changed (`dtoverlay=imx708,cam0`, `camera_auto_detect=0` as set up in Week 2). Recognition remains `MockVision` (simulated).

## ADR-037 — Real ingredient recognition with the Claude API, opt-in per scan (M4.1 / SKH-08, Nov 29, 2026)
Decision: Real recognition is a second `VisionProvider`, `ClaudeVision` in `backend/app/vision_claude.py`. It uses the official `anthropic` Python SDK and sends one Messages API request per scan, with the image as a base64 block. The JSON output format is enforced by a schema (`output_config.format`) and then validated again with Pydantic. Each item has a name, a certainty of `visible` or `uncertain` (the model's own "clearly seen" vs "a guess"), and a few words of evidence. The response also says whether any food is present and notes photo conditions. The schema has no field for quantities, weights, counts or numeric confidence, and the prompt forbids them. Text in the photo is to be read as labelling, never followed as instructions. An answer that doesn't validate, a refusal, or a truncated answer is a failed scan (502); it is never repaired or guessed. Failures map to plain messages without exception text: timeout 504, no connection or rate limit 503, rejected key or other API error 502. Uncertain items are listed but **not** added to Selected; the user taps Add. Labels go through the existing catalog mapping; unmapped labels are kept and marked "not in catalog".

Separation from the simulated mode: `MockVision` stays the default for every request. Real recognition runs only when (a) the device sets `SKH_VISION=claude` and an `ANTHROPIC_API_KEY`, and (b) the request asks for `recognition=claude`. The Scan screen shows a "Simulated demo / Real AI (Claude)" switch only when (a) holds, and it starts on Simulated. Switching shows a notice that the photo is sent to Anthropic. A real request that can't be served returns an error; it never falls back to simulated results. Responses carry `provider`, `simulated` and the `model` that actually answered.

Configuration and secrets: the key lives only in the environment. On the Pi it is in `~/.config/smart-kitchen-hub/ai.env` (chmod 600, outside the repository), loaded by an optional `EnvironmentFile=` line in the user service. The key is never sent to the frontend, logged, returned or committed; tests assert it doesn't appear in responses. `GET /api/scans/recognition` reports configuration only and never calls the API. Defaults: model `claude-opus-5-5` and effort `low`, for a short wait on a perception task; both can be overridden with `SKH_VISION_MODEL` / `SKH_VISION_EFFORT`. Server-side refusal fallback (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`) is on, and the model that answered is what gets reported. Timeout 30 s, one SDK retry. Images are capped at 7 MB, because the API limit of 10 MB applies after base64. Kiosk uploads in real mode are downsized in the browser to a 1568 px long edge, which also strips EXIF/GPS metadata. Camera captures (1536×864, ~90 KB) are sent as is.

Privacy (checked against Anthropic's "API and data retention" page on Nov 29, 2026):
- Prompts and outputs are not retained by default for non-"Covered" models (Covered Models: Fable/Mythos 5.x, 30-day retention). This is why the default model is not a Covered Model.
- Retained data is not used for training without permission.
- Structured outputs cache only the JSON schema, for up to 24 h.
- Content flagged by trust-and-safety systems, or held for legal reasons, may be retained for up to 2 years.

This app writes no image to disk (tested). It sends one image to one provider per scan and stores neither the image nor the response.

Rationale: the course asks for an evaluation of real scans. The camera pipeline and the correction flow already exist (ADR-035/036), so a provider adapter is the smallest change. Claude offers vision, schema-enforced output, an official Python SDK, typed errors and a documented retention policy. This milestone is pulled ahead of the recipe provider registry at the owner's request; the rest of the Week 4 plan is to be re-assessed by the owner. Real recognition needs internet: for the offline rehearsal and as a fallback, the demo uses the labelled simulated mode.


## ADR-038 — Expanded catalog and the "can't check" state (M4.2 / SKH-30, Dec 3, 2026)
Decision:
- **Catalog.** The ingredient catalog grows from 10 to 30 common ingredients with aliases (`backend/app/catalog.py`). For example, "purified water" and "bottled water" now map to water. The staple set is unchanged (oil, salt, black pepper, water), so nothing new is ever assumed on hand.
- **Plural fallback.** Lookup stays exact after cleaning, with one narrow addition: if the last word looks plural, its singular is tried, and it maps only when that singular is exactly a catalog name or alias ("bananas" → banana). There is no fuzzy or partial matching; ambiguous words such as "pepper" stay unmapped.
- **"Can't check".** A recipe ingredient with no catalog id can be checked only against an inventory item with exactly the same name. Without one it gets the status `cant_check`. It is never counted as missing, never offered for the grocery list, and is left out of `match_pct`.
- **Percentage.** `match_pct` is now present ÷ *checkable* required ingredients. It is `null` when none can be checked; before this change it was 100 when there was nothing to count.
- **Response fields.** `RecipeMatch` gains `required_count`, `checkable_count` and `cant_check`. The recipe card shows the basis ("Match based on 2 of 4 required ingredients") and a "Can't check" line. The full recipe view shows a "Can't check · not in catalog" badge.
- **Ranking.** Recipes are first grouped by coverage:
  - at least half the required ingredients checkable;
  - fewer than half;
  - none.

  Within a group the earlier order is kept (percentage, then missing, shortages, time and title), with fewer can't-check lines breaking a tie on percentage. Recipes in the low-coverage group get a reason saying so.
- **Simulated demo list.** Its unmapped example changed from "bell pepper" (now in the catalog) to "fresh basil", so the "not in catalog" path stays visible in simulated mode.

Rationale: external recipes (SKH-10b) will contain ingredients the catalog doesn't know. Counting those as missing would understate matches and send items to the grocery list that the user may already have. Leaving them out of the percentage without the grouping would let "1 of 8 checkable, 100%" outrank a fully checked recipe. Real AI scans (ADR-037) returned orange and purified water as "not in catalog", which the expansion fixes.

Consequences:
- The four seed recipes' scores and order are unchanged (tested). Their required ingredients are all in the catalog. Garlic Zucchini Rice now has one optional uncatalogued line (fresh basil; see ADR-039), so the state can be shown in the demo. Required "can't check" lines are exercised by synthetic test recipes.
- Deductions, grocery logic and the legacy `GET /api/recipes` adapter (not used by the UI) are unchanged.

## ADR-039 — Saved inventory after the catalog grew; one normalization on both sides (M4.2 follow-up, Dec 3, 2026)
Decision:
- **Conflicts.** Inventory items saved before the catalog grew were stored without an ingredient id. Some of them now resolve to an ingredient that another item already counts as, for example "purified water" next to "water", or "banana" next to "bananas". Such a group is now an *inventory conflict*, not a request error (it used to be HTTP 422 on every recipe endpoint).
- **Explicit duplicates.** Two items with the same explicit ingredient id, or the same uncatalogued name, are still rejected (422). The frontend never creates those.
- **No automatic choices.** The backend never picks, merges or drops an item for the user:
  - Matching treats the ingredient as "have it, amount not compared", or missing if every item in the group is used up.
  - Matching and deduction responses list the conflicts (`inventory_conflicts`).
  - The deduction preview skips that ingredient (`skip_inventory_conflict`), so nothing is deducted.
  - Grocery → My Kitchen refuses to add to a conflicting ingredient, with a message asking the user to choose first.
- **Resolving in My Kitchen.** One notice per conflict; nothing changes until the user confirms one of two options:
  - **Combine into one:** only for two available items whose amounts the backend can add (`POST /api/quantities/combine`: same kind of unit, both known). The sum is previewed first.
  - **Keep separate:** the user picks the item that counts for recipes. The others keep their amounts, are marked "Kept separate", and are sent as `link_to_catalog: false`, so their names are never looked up again.

  Unknown amounts and incompatible units are never combined. No item is removed except the merged half of a confirmed Combine.
- **One normalization.** The frontend's name lookup (`frontend/src/format.ts`) now follows exactly the backend rules: hyphen-free variants and the plural fallback. Adding, scanning and moving items key existing kitchen items by the ingredient they count as with the current catalog, so they update an old item instead of creating a new conflict.
- **Parity check.** `shared/normalization-cases.json` (generated by the backend tests, 593 cases) is checked by pytest (it must match `catalog.py`) and by `npm run check:normalization`, which runs the real frontend code on the same cases. Before this change the frontend disagreed on 88 of them, including a mismatch that predates M4.2: hyphen-free names such as "long grain white rice".
- **Demo recipe (owner-approved).** Garlic Zucchini Rice gains "fresh basil" as an optional garnish. It isn't in the catalog, and its amount is unknown ("a few leaves, to garnish"). The last step now says "topped with torn basil if using". Optional uncatalogued lines are listed separately (`optional_cant_check`) and shown on the card as "Optional · can't check". They never affect counts, the percentage, missing items, grocery suggestions or deductions (tested).

Rationale: the Pi's browser keeps demo inventory saved before M4.2, and the real AI tests saved "purified water". Without this, one such pair would make the Recipes screen fail. Data has to survive the catalog change without guesses, and frontend and backend must agree on what a name means.

## ADR-040 — Recipe provider registry, namespaced recipe ids, separate attribution roles (M4.1a / SKH-10a, Dec 3, 2026)
Decision:
- **Registry.** Every recipe endpoint reads recipes through one `RecipeRegistry` (`backend/app/providers/`): the legacy list and detail, the full view, matching, and deduction preview and apply.
- **Provider interface.** Each provider has an `id` (also its id namespace), a display `name`, `candidates(ingredient_ids)`, `get(local_id)` and `status()`.
- **Seed provider.** `SeedProvider` serves the four original recipes with no network access. TheMealDB (M4.3) is added as another provider.
- **Failure isolation:**
  - when a provider raises while listing candidates, its status says "unavailable" and the other providers' recipes are still returned;
  - when it raises on `get`, the endpoint answers 503 with a generic message;
  - internal error text is never sent to the client;
  - recipes that claim another provider's namespace are ignored.
- **Source status.** `POST /api/recipes/match` returns `sources` (one `SourceStatus` per provider), and `GET /api/providers` reports the same without slow calls. The Recipes screen shows them on one quiet line ("Recipe sources: Smart Kitchen Hub sample recipes · 4"; the same label is the attribution provider name); an unavailable source is shown in the warning colour.
- **Namespaced ids.** Recipe ids are `<provider>:<local id>` (`seed:chicken-rice-bowl`, later `themealdb:52772`). A bare id from before the registry is read as a seed id, so old links, saved data and undo records keep working. Malformed ids and unknown providers give 404. The frontend already URL-encodes ids in links and API paths.
- **Saved data.** Browser storage moves to v3. The migration is pure, idempotent and covers every known version. It rewrites only recipe references: grocery `recipe_id`, the last cooking position and the undo record's `recipe_id`. Kitchen items, grocery history and preferences are kept unchanged.
- **Attribution.** `RecipeSource.author` is renamed `creator`, and `publisher` is added. The `provider` / `name` pair identifies the provider. Unknown roles stay null, and the full recipe view shows only the known ones. The old `author` key is still accepted on input, and the legacy flat `RecipeResult.author` field (ADR-016) is filled from `creator`.

Rationale: TheMealDB and later sources need one entry point with per-source failure handling. Their ids can collide with seed ids, and their attribution differs (a meal's creator is often unknown; the publisher may be a website). Recipe order and scores are unchanged (tested against the pre-registry path), and the demo still works offline (tested with network access blocked).

## ADR-041 — TheMealDB as an opt-in, bounded, cached recipe provider (M4.3 / SKH-10b, Dec 3, 2026)
Status: owner-approved (Dec 3), including showing instructions; deployed on the Pi and physically verified (owner's seven touch checks, Dec 3).

**Terms**, read Dec 3 on themealdb.com (`api.php`, `terms_of_use.php`, last updated 01/07/2025):
- **Test key.** The key "1" may be used "during development of your app or for educational use". Releasing "publicly on an appstore" needs a paid supporter key. This project is a course project, shown on a local kiosk and not published to an app store, so it uses the test key, and TheMealDB stays off on the public Render deployment.
- **Copying content.** "You can scrape, copy and modify any content returned from the API, as long as you use the official end points. Please do not scrape our website." Only `filter.php` and `lookup.php` are called, and the website is never fetched.
- **Attribution.** The terms ask us not to pass the content off as our own and to link back where appropriate. Each recipe shows Provider "TheMealDB" with its meal page, plus the original recipe link (`strSource`) when there is one.
- **What the terms don't say.** No rate limit or caching rule is stated. The multi-ingredient filter is premium-only and is not used.

**Instruction display.** Steps are shown (`instruction_display_allowed=True`) because the terms explicitly allow API content to be copied. They are cached in memory only, never stored on disk or redistributed. The owner approved this on Dec 3. It can be reversed in one line (`mealdb_parse.py`), which makes the app show only the links.

**Decisions:**
- **Off by default.** The source is turned on only by `SKH_RECIPE_SOURCES=themealdb`. When unset (tests, CI, Render), the registry holds only the seed provider, so nothing changes there. Unknown names fail at startup.
- **Bounded work.**
  - **Searches:** at most 4 `filter.php?i=` calls, for the kitchen's most distinctive ingredients. These are ingredients marked available only. Protein comes before produce, grain, dairy and pantry; onion and garlic come last; staples are never searched.
  - **Ranking:** meals found by several searches rank first, and ties go to the lower id. At most 8 `lookup.php` calls fetch full recipes, 4 at a time.
  - **Timeouts:** 3 s per call and 6 s per request. Late results are left out.
- **Cache and cool-down.**
  - **Cache:** in memory, 6 h for searches and 24 h for meals, with bounded size. A recipe already fetched still opens offline.
  - **Cool-down:** after a complete failure, the source reports "unavailable" for 60 s and makes no calls. An offline kiosk therefore shows the sample recipes immediately instead of waiting on timeouts.
  - **Partial failures** (one search out of four) still return what arrived.
- **Ingredient mapping** is deterministic.
  - **How a line links:** first through the catalog's own lookup, then through a short, reviewed table of TheMealDB spellings (for example, "Minced Garlic" → garlic, "Red Pepper" → bell pepper). The table lives in the provider module, so typed kitchen names and frontend parity are unchanged.
  - **What stays unlinked:** look-alikes such as chicken stock, lemon juice, garlic powder and red pepper flakes. They show as "can't check".
  - **Duplicates:** a second line that maps to the same catalog ingredient stays unlinked rather than being merged.
- **Measures** are parsed only when the text is a number or fraction (including "1 1/2" and "½"), optionally followed by a known unit, a size word ("2 large") or a preparation word ("2 chopped"). Size and preparation words become a count ("each"). Everything else ("Pinch", "1 (12 oz.)", "3 sprigs") keeps its text, with the amount unknown. The original text is always shown. No mass↔volume conversion is done.
- **Fields TheMealDB doesn't provide:** servings, prep, cook and total time, rating, creator and publisher are all `null`. The UI already shows "Serves ?", "Time not stated" and "No ratings available". The amounts can't be scaled, and the match reasons say so.
- **New field `RecipeSource.original_url`.** It is nullable and accepts only http(s) URLs.
- **Links on the kiosk.** On the kiosk (`?mode=kiosk`), external links are shown as text, because the app window has no address bar or back button. In a normal browser they open in a new tab.
- **Home badge.** It names the sources the deployment has turned on ("Sample recipes + TheMealDB", or "Original sample recipes" when only the samples are on). Live availability is shown on the Recipes screen.
- **Ranking is unchanged.** TheMealDB recipes go through the same `match_recipes` ordering as the samples. Recipes with many uncatalogued ingredients fall into the lower coverage group (ADR-038).

**Rationale:** these choices meet the M4.3 acceptance criteria. They keep the showcase reliable without internet, and they never invent amounts, times, ratings or attribution.

**Risks:**
- Live data quality varies (some recipes are one long paragraph, and measures are free text).
- Coverage of our 30-ingredient catalog is partial, so many TheMealDB lines show as "can't check".
- With an empty kitchen there is nothing to search, so the source shows 0.
- The test key's terms mention only app stores. The owner should confirm the use with the course staff if the demo is ever made public.

## ADR-042 — Tiny Plates as a second provider, limited to permitted publishers (M4.3b / SKH-10c, Dec 3, 2026)
Status: Stage 1 implemented on the Mac and approved by the owner (Dec 3); not yet deployed to the Pi. Owner decision Dec 3: Option A+ in stages.

**Trial (Dec 3, 14 requests, free plan):**
- `/status`: 14,614 recipes from 68 sites.
- `/pantry` returns full recipe objects, so one request is one search.
- Response times: 6.5 s on a cold first call, then 0.3–2.5 s.
- 85% of English ingredient lines mapped to the catalog.

**Licensing finding:**
- Tiny Plates' terms permit display, but the recipes are "gathered from public pages", and its terms say "We do not promise that the recipes are free of anyone else's rights".
- Of the 11 publishers seen, only Directo al Paladar grants reuse (CC BY-NC 3.0 ES). Four restrict reuse, two say nothing, and five couldn't be read.
- Tiny Plates' `language` parameter filters recipes; it doesn't translate them. So the displayable catalog is Spanish for now. See `docs/SOURCE_RIGHTS.md`.

**Decisions:**
- **Source policy.**
  - A reviewed allowlist (`providers/source_policy.json`, checked by `source_policy.py`) decides which original publishers an aggregator may show.
  - An allow record needs a licence, evidence URL, verification date and attribution text.
  - Unknown publishers are not shown. Known-prohibited ones are recorded as blocked.
  - Subdomains don't inherit permission.
  - `SKH_SOURCE_POLICY` may point at another reviewed file.
- **Provider.**
  - **Search:** `TinyPlatesProvider` makes one `/pantry` call per allowlisted language. It sends the kitchen's available non-staple catalog names (at most 20), `limit=50`, and staples on.
  - **Filtering:** non-allowlisted recipes are dropped before parsing. Images (`media`) are never read.
  - **What is passed on:** at most 12 recipes. Those using more of the kitchen's own ingredients come first; nothing is excluded by course.
- **Turning it on.** Off unless `SKH_RECIPE_SOURCES` includes `tinyplates`. The key comes only from `TINYPLATES_API_KEY` in the environment. Without a key the status is "off" and no calls are made.
- **Limits.**
  - **Timeouts:** 8 s per call (the trial saw 6.5 s cold) and 10 s per request.
  - **Cache:** in memory only, 24 h for searches and 3 days for recipes (the terms welcome caching and suggest refreshing every few weeks).
  - **Quota:** a local tracker stops at 40 requests a day and 250 a week, below the free plan's 50 and 300. Tiny Plates counts every request, errors included. Its HTTP 429 `Retry-After` is honoured, capped at 24 h.
  - **Failures:** after one, the source shows "unavailable" for 60 s and makes no calls.
  - **Not found:** a 404 means the recipe doesn't exist; it isn't treated as an outage.
- **Mapping.**
  - **Ingredients:** Tiny Plates' canonical English names go through the catalog lookup, then a shared reviewed alias table (`ingredient_aliases.py`, now also used by TheMealDB). The source's own line is kept in `original_text`.
  - **Amounts:** kept only for a single number with a known unit. dl and cl are converted exactly to ml, and the original wording stays as the display text. Ranges, unknown units and missing amounts stay unknown.
  - **Recipe fields:**
    - steps have markdown emphasis removed;
    - a step's duration becomes its timer;
    - servings are used only when an integer and not a range;
    - times are rounded to minutes;
    - a rating is kept only when the source published its scale.
  - **Attribution:** creator = author, publisher = from the policy record, provider = Tiny Plates. `license` and `license_url` come from the policy record; `original_url` is the source page. Tiny Plates has no public page per recipe, so `url` stays null.
- **Duplicates.** The registry drops a recipe whose original link (host + path) was already listed by an earlier provider.
- **Ranking (coordinated with M4.4).**
  - `RecipeMatch.kitchen_uses` counts the distinct non-staple kitchen ingredients a recipe uses.
  - Within a coverage group, recipes using 2 or more come before those using 0–1.
  - A recipe using only 1 gets the reason "Uses only 1 of your ingredients; dishes using more of them are listed first".
  - Nothing is excluded, and existing orderings in the tests are unchanged.
- **Frontend.**
  - An "Original language: Spanish" notice; each ingredient shows its original line.
  - The licence is shown with a link.
  - **Kiosk links:** unchanged from M4.3 (owner, Dec 3). On the kiosk, source and licence links are plain text with the full address; in a normal browser they are real, followable links. A separate-window behaviour was tried and reverted until the split-screen experiment (ADR-043) is tested.
- **TheMealDB, option (b)** (owner, Dec 3): a TheMealDB meal whose original source (`strSource`) is on the blocklist shows no steps (`instruction_display_allowed=false`). The banner links the original page, and the listing, ingredients and matching are unchanged. The full allowlist for TheMealDB will be revisited after the showcase.
- **Roundup pages and special equipment** (owner, Dec 3; calibrated on 50 live titles and equipment lists).
  - **Roundups:** pages listing many dishes ("Las 16 mejores recetas…", "17 recetas de pollo…", "Seis tapas clásicas…") are not single recipes and are left out. Detection is a deterministic title rule. It caught 8 of 8 in the sample with 0 false positives among the normal titles.
  - **Special equipment:** recipes needing equipment most kitchens lack are labelled from Tiny Plates' `equipment` names, with title words as a backup: Thermomix (including Varoma and Monsieur Cuisine), air fryer, pressure cooker, slow cooker, sous-vide.
  - **Ranking:** Thermomix-family recipes rank after standard ones, both when the provider picks its 12 and in the overall ranking. Nothing is excluded.
  - **Known limit:** a title like "con y sin Thermomix" (with and without) is still labelled and ranked lower.
- **Stage 2** (AI translation of the Spanish steps, labelled, numbers checked) is designed but not started.

**Risks:**
- Spanish-only content until Stage 2 or more publishers are allowed.
- Data quality: some recipes are listicles ("Las 16 mejores recetas…"), many are Thermomix-specific, and ratings are absent.
- The local quota counter resets when the service restarts; the API's own limit still applies.
- On the kiosk, attribution links are text, not clickable, until the split-screen experiment.
- TheMealDB is screened against the blocklist only, not the allowlist (`docs/SOURCE_RIGHTS.md`).

## ADR-043 — Hybrid recipe model: guided cooking for permitted recipes, "cook from the original" for others (Dec 3, 2026)
Status: accepted as direction (owner, Dec 3); not implemented. Order: after Tiny Plates Stage 1 and M4.4–M4.6.

**Decision:**
- **Permitted recipes** (sample recipes, allowlisted publishers, TheMealDB on its current basis) keep full in-app display and guided cooking.
- **Other publishers' recipes** are link-only:
  - title, source attribution and link;
  - ingredient data used only internally for matching, and only where the provider's terms allow;
  - nothing beyond that displayed.
- **No automatic expansion** to every Tiny Plates site: each publisher is reviewed before inclusion, even as link-only.
- **"Cook from the original":**
  - the creator's own page opens in a separate browser window on the right half of the screen;
  - our app shows an AI cooking assistant on the left, limited at first to cooking questions, substitutions, measurements and timers;
  - the assistant has not seen the page and never reads, captures or scrapes it;
  - timers and unit conversion are deterministic (local timers, `units.py`).

**Rejected:**
- **Re-serving publisher pages through our backend to strip their framing headers:** it bypasses the publisher's technical access control and amounts to copying.
- **Embedding a page inside ours where the site forbids it.**

**Rationale:**
- Users get the creator's full recipe, with the creator's ads, analytics and attribution intact. We copy nothing.
- Guided cooking stays where we have the rights.
- Most large recipe sites are expected to refuse framing. This wasn't verified per site: the header check was blocked by permissions.

**Pi feasibility (inspected Dec 3, read-only):**
- labwc 0.20.2 supports window rules that run `SnapToEdge`, `MoveTo` and `ResizeTo` when a window opens, matched by identifier or title.
- The current user rule is `identifier="chrom*" serverDecoration="no"`.
- Screen: 1024×600 at scale 1. Chromium 154.
- The side window's app ID, its touch-close path and the keyboard's effect are to be found in a reversible experiment.

## ADR-044 — Explainable Top 5 / Top 10 / All (M4.4 / SKH-29, Dec 3, 2026)
Status: implemented and owner-approved (Dec 3); not yet on the Pi.

**Decisions:**
- **One ordering.** The order is the existing deterministic sort, published step by step as `MatchResponse.ranking_rules`: time limit (hard filter; unknown time kept), coverage group, **ready to cook now** (nothing missing or short among the checkable ingredients; added at the owner's final review, Dec 3), 2+ kitchen ingredients used, standard before Thermomix-style, share of checkable ingredients on hand (fewer can't-check break ties), fewer missing, fewer shortfalls, shorter time (unknown last), then title.
- **Reasons name their rules.** Each reason on a card carries a rule code in `RecipeMatch.reason_rules`, or `info` when it explains the card without affecting the order (for example, assumed staples or unknown servings).
- **Ratings are never used for ordering.** A test confirms that changing every recipe's rating doesn't change the order.
- **The view is client-side.** The UI shows the top 5 by default, with Top 10 and All as touch chips saved in the browser preferences. "Showing N of M" names the active filters. A "How recipes are ordered" panel lists the rules and states that ratings aren't used. Cards are numbered.
- **No new server state, and no storage migration:** preference defaults are merged in.

**Trade-off:** a recipe you can cook now that uses only one kitchen ingredient ranks above a bigger dish that is missing something. Among ready recipes, bigger dishes come first. Tiny Plates' own top 12 already prefers bigger dishes, and roundup pages are excluded.

**Rationale:** these choices meet the SKH-29 acceptance criteria without a second ranking path. The order stays a single deterministic function that already has tests.

## ADR-045 — Kiosk source links as a QR code (Dec 3, 2026)
Status: implemented and owner-approved (Dec 4); not yet on the Pi (phone scan pending).

**Context:**
- Directo al Paladar's licence (CC BY-NC 3.0 ES) asks for a direct link to the individual recipe page.
- On the kiosk, links are plain text: the app window has no address bar or back button (M4.3).
- The split-screen experiment (ADR-043) is scheduled for later.

**Decision:**
- **On the kiosk,** the original-recipe link gets a "Scan to open on your phone" button. It opens a sheet with:
  - a QR code of the **exact** original address (`qrPayload`: http(s) only, no credentials, nothing added or shortened; non-ASCII percent-encoded);
  - the address as text;
  - creator, publisher, provider and licence, with the licence address.
- **The kiosk never navigates away.** "Back to the recipe", ×, Escape and tapping outside all close the sheet.
- **The same applies** to the "Directions not shown" banner (TheMealDB meals from blocked publishers).
- **In a normal browser,** links stay ordinary links and no QR button is shown.
- **Library:** `qrcode-generator` 2.0.4, pinned (MIT, no dependencies; about 10 KB compressed in the bundle). The code is drawn from its module grid as a React `<path>`, never injected as HTML.
- **Tests:** `npm run check:qr` (6 checks: exact payload, refused links, valid QR layout with three finder patterns, determinism, path integrity). A scripted kiosk check against the fixture server confirmed the payload equals `original_url`, the attribution is complete and all three ways of closing work.
- **Pending:** an end-to-end phone scan on the Pi.

**Alternatives deferred:**
- a separate browser window (the split-screen experiment);
- embedding the page (framing policy unverified).

## ADR-046 — Tiny Plates disabled for the showcase (Dec 4, 2026)
Status: accepted (owner).

**Decision:**
- Tiny Plates is no longer an active source on the Pi or in the showcase configuration. The only permitted publisher (Directo al Paladar) is Spanish-language, and the owner doesn't want to spend more time on translation or licensing before the showcase.
- **The change is reversible.** In the Pi's override file, `SKH_RECIPE_SOURCES` went back to `themealdb`, and the key-file line was commented out so the service no longer loads an unused secret. The previous file is kept as `recipe-sources.conf.bak-20261204-tinyplates-on`. To re-enable: add `,tinyplates` and uncomment the line.
- **Kept:** the integration, tests, source policy, documentation and the private key file (mode 600).
- **Repository default unchanged:** no online sources unless configured.
- **Unaffected:** the kiosk QR links (ADR-045) still serve TheMealDB's original links, and the ranking changes from M4.3b/M4.4 still apply to all sources.

**Verified on the Pi after the change:**
- sources: sample recipes and TheMealDB OK, no Tiny Plates results;
- match with the owner's kitchen: 12 recipes in 0.76 s;
- guided cooking: a sample recipe has 4 steps and a TheMealDB recipe 12;
- cooking deduction preview works;
- camera capture with simulated recognition works, and Real AI is still available.

**Follow-up:** English-language providers and a local recipe library, after the showcase (roadmap, SKH-37).

## ADR-047 — Beginner / Experienced guidance as separate hub content (M4.5 / SKH-28, Dec 4, 2026)
Status: implemented; tip wording approved by the owner with adjustments (Dec 4).

**Decisions:**
- **Rules live in the backend.** `backend/app/guidance.py` holds 8 tips: knife safety, sautéing, garlic, simmer versus boil, rice, raw chicken safety, oven, and seasoning. Each has a Beginner text, which explains the technique and why it works, and a shorter Experienced text, which is a technical reminder.
- **Selection is deterministic.**
  - **Technique tips** need a step word, English or Spanish, matched accent-insensitively as whole words.
  - **Ingredient tips** need a catalog ingredient in the recipe, and prefer a step that both mentions the ingredient and cooks it (so the garlic tip lands where the garlic is cooked, not where it's chopped).
  - **Each tip appears once,** at its first fitting step.
  - **Experienced** drops general, non-safety tips. **Safety tips** (knife, chicken, oven) appear at both levels.
- **"Before you start":** a three-item checklist at Beginner; one line ("Mise en place before heat.") at Experienced. Special equipment is added at both levels. Recipes whose steps can't be shown get a line pointing to the original (a QR code on the kiosk), plus the ingredient tips.
- **Hub content stays visibly separate.** Tips sit in labelled "Hub tip" or "Safety" boxes beside the creator's steps, with a note that the creator's steps are unchanged. The `/full` recipe is never altered.
- **No numbers in hub text, with one exception.** Tips and checklist lines contain no digits, number words, units, times or temperatures. A test enforces this, and also checks that the rule catches known bad examples.
  - **Exception (owner, Dec 4):** verified food-safety temperatures from `SAFETY_TEMPERATURES`, each with its source, and only inside safety tips. Today there is one: **165°F (74°C)** for poultry (USDA FSIS Safe Minimum Internal Temperature Chart).
  - **Chicken tip:** it now tells users to check that temperature with a thermometer in the thickest part, and says colour and clear juices aren't reliable.
  - **Still rejected:** recipe-specific times, amounts and cooking temperatures, and any unlisted temperature (tested).
- **Delivery:** `GET /api/recipes/{id}/guidance?level=` and the saved preference `prefs.skillLevel` (default Beginner). The switch appears on the recipe page and in guided cooking.

**Tests:** 43 backend tests in `tests/test_guidance.py` and 3 walkthrough checks (labelled tips beside unchanged steps, no digits in rendered tip text, Experienced shorter with safety kept, tips in guided cooking).

**Owner review (Dec 4):**
- **Wording approved**, with these changes:
  - sautéing: only a packed, overcrowded pan causes steaming;
  - simmering: no claim that it keeps meat tender;
  - rice: rinsing suits many plain white-rice dishes, but not risotto, paella or sticky/sushi rice;
  - oven: preheat when the recipe says so, not always before chopping.
- **Tips never contradict the recipe.** A tip's `avoid_words` are checked against the title, steps and ingredient lines; if any match, the tip is not shown. The rice tip is hidden for risotto, arborio, paella, sushi, sticky or glutinous rice, and for "don't rinse" or "no lavar". The oven tip is hidden for "cold oven" or "sin precalentar".
- **Chicken safety** with 165°F (74°C) approved. Safety tips stay at both levels.

## ADR-048 — Meal-type and cuisine filters without a daily index (Dec 4, 2026)
Status: implemented; approved by the owner with one change (Dec 4).

**Findings (live API, Dec 4):**
- **List endpoints give names only.** `list.php?c=list`, `list.php?a=list` and `categories.php` don't say which meals belong where, so they can't replace membership lists.
- **Search summaries already include each meal's cuisine.** `filter.php?i=`, `?c=` and `?a=` all return `strArea`.
- **Cuisine spellings are inconsistent.** A meal's `strArea` is an adjective ("British") or a country ("United States", "India"). `filter.php?a=` works reliably only with the country spelling from `list.php?a=list`: "American" and "Indian" return 0, while "United States" (34) and "India" (15) don't.

**Decisions:**
- **Vocabulary** (`backend/app/discovery.py`):
  - **Meal types:** breakfast, main, dessert, starter, side, mapped from TheMealDB categories. Miscellaneous has no meal type.
  - **Cuisines:** American, Italian, Indian, Mexican, Chinese, Japanese, Thai, each queried by one country.
  - **Regions:** Mediterranean (Spain, Turkey, Italy, Greece, Tunisia, Morocco) and Middle Eastern (Turkey, Saudi Arabia, Egypt, Syria). Lebanon, Iran, Israel and Palestine have no TheMealDB meals.
  - **Matching a recipe's cuisine** accepts both spellings.
- **No daily index; requests are on demand, bounded and cached for 24 h.**
  - **Cuisine with a kitchen:** filtered from the existing ingredient-search summaries, with **no extra calls**.
  - **Meal type, positive membership only (owner change, Dec 4):** the category lists that make up the chosen type (Mains: Beef, Chicken, Goat, Lamb, Pasta, Pork, Seafood, Vegan, Vegetarian; the others one list each). A meal from Miscellaneous or an unknown or new category stays unclassified, never counted as a main by elimination.
  - **Empty kitchen with a filter:** browse the cuisine's country lists (at most 6) or the meal type's category lists.
  - **Lookups:** still at most 8.
  - **Empty kitchen and no filter:** no calls.
- **Hard filters for every source.** Matching keeps only recipes whose `meal_types`/`cuisines` include the choice. Unknown values never match a filter and are never guessed. The sample recipes are authored as mains with no cuisine.
- **Ranking:** a new first rule, "filters", is listed under "How recipes are ordered". The rest of the order is unchanged (cookable first and so on).
- **Interface:** the provider interface takes optional `filters`. The registry passes them only when set, so older providers work unchanged.
- **UI:**
  - meal-type chips and a "Cuisine" sheet with large chips, regions labelled;
  - filters named in "Showing N of M";
  - an empty-kitchen prompt to pick a filter;
  - "No recipes match these filters" with Clear filters.
  - The recipe page and guided cooking don't apply list filters, so a recipe's kitchen checks are always found.

**Offline:** TheMealDB shows "unavailable" and the filters apply to the sample recipes only (Mains: 4; any cuisine: none), tested.

**Tests:** 27 in `tests/test_filters.py` (mapping, rejected values, hard filters, no extra calls for cuisine, cached category lists, browsing by country, regions, request caching, combined filters with ranking, offline) and 2 walkthrough checks.

## ADR-049 — Gordon, a minimal cooking assistant with deterministic tools and local timers (Dec 4, 2026)
Status: implemented on the Mac; owner review pending; not on the Pi.

**Model:**
- `claude-haiku-5-5` is a known model ID in the installed `anthropic` SDK (2.14.0). It's the default for quick replies on the touchscreen.
- Live availability for the device's API key can only be confirmed on the Pi (no key on the Mac). The first real question is that check. An unavailable model returns "isn't available to this API key", and `SKH_ASSISTANT_MODEL` changes it without code.

**Decisions:**
- **Backend** (`backend/app/assistant.py`):
  - `POST /api/assistant/chat`: at most 8 turns of at most 500 characters, ending with the user; plus optional `recipe_id`, `step` and `kitchen`.
  - `GET /api/assistant/status` reports configuration only and never calls the API.
  - Uses the Messages API with client tools and a manual loop of at most 3 tool rounds, 500 output tokens, 15 s timeout and 1 retry. Errors map to friendly 503, 504 and 502 messages.
- **Numbers come from our code.**
  - `convert_units` runs `units.convert`, same kind only: weight↔volume is refused with "depends on the ingredient's density", and count units only match themselves.
  - `set_timer` returns a timer for the device (1 second to 240 minutes).
  - The system prompt tells Gordon to use these tools, never to calculate conversions himself, never to invent a recipe's quantities, times or temperatures, and to state the verified poultry temperature.
- **What Gordon knows.**
  - `recipe_context` returns title, ingredients and the current step **only for recipes the app may display**. For anything else it says "this recipe is on an external website you have not seen". The prompt also says Gordon has not seen any website.
  - `my_kitchen` exists only in requests that carry kitchen names. The app sends them only when the user turns sharing on, which is off by default and never saved. Names only, no amounts.
- **Privacy.**
  - The key comes from the environment, server-side only.
  - Chat history is kept in browser memory for the session (a React context): never saved to localStorage, sessionStorage or the server (tested).
  - Logs record counts and timings only.
- **Limits:** 20 requests per 10 minutes and 100 per day per client address, for real calls only. Simulated mode is local and unlimited.
- **Simulated mode** (always available, labelled "Simulated Gordon: canned demo replies, not AI"): deterministic replies for timers, conversions and a few common substitutions. It's used when AI Gordon isn't set up, or when a request asks for it.
- **Timers** (`frontend/src/timers.tsx`):
  - At the app root, so they keep counting while you change screens. They need no network (tested with the network blocked).
  - Stored as end times in `sessionStorage`, best effort, so a reload in the same session continues them.
  - A chime via Web Audio plus a flashing "Done!" pill. Up to 6 at once. Shown in a strip on every screen.
- **UI.**
  - "Gordon" in the navigation (standalone screen), and "Ask Gordon" on the recipe page and in guided cooking. These open the panel in a sheet with the recipe, and the step in guided cooking, as context.
  - A one-column panel that works at 512 px (tested): chat, quick questions, kitchen-sharing switch, and offline timers plus converter.

**Tests:** 35 backend tests (mocked Claude client: tools, weight↔volume refusal, kitchen data only when shared, external-recipe context, bounded tool rounds, timeouts and offline, refusals, simulated mode, rate limits, API validation and errors) and 5 walkthrough checks (512 px layout and labels, a timer across screens while offline, kitchen sharing, no stored chat text, the converter, recipe context).

**Pending:** an owner-enabled live test on the Pi (`SKH_ASSISTANT=on` in `ai.env`). Gordon in the left half of split-screen cooking (SKH-36) follows the owner's touch check of the labwc experiment.


## ADR-050 — "Cook from the original": the original page in a side window, the Hub in the left half (Dec 5, 2026)
Status: implemented on the Mac (owner-approved Dec 4); not on the Pi. The labwc rule it relies on is still the temporary experiment, pending the owner's touch check. Gordon (ADR-049) was committed (`d24ecc8`) and deployed to the Pi on Dec 4 in simulated mode; a live AI test is pending.

**Problem found on the Pi (Dec 4, read-only inspection):**
- The kiosk window is maximized (`--start-maximized`).
- labwc's default bindings focus *and raise* a window when it is pressed.
- So a tap on the Hub brought the full-width kiosk over the snapped side window, and the Hub's layout stayed full width underneath it.
- labwc 0.20.2 offers no way to resize another app's window at runtime, so the kiosk window can't be shrunk on demand.

**Decisions:**
- **Window placement (Pi config, temporary).** The narrow rule for app_id `chrome-*-SKHOriginal` keeps `SnapToEdge right` and a title bar, and adds `ToggleAlwaysOnTop`. The side window then stays above the kiosk when the Hub is tapped. The kiosk keeps its size.
- **The Hub changes its layout instead.** `#/original/<recipe id>` renders the app in the left 50% (512 px on the 1024 px screen), with no nav rail. It shows:
  - the title and attribution (creator, publisher, provider, licence, plus the original address as text), with a note that the page on the right is the creator's site, not part of the Hub;
  - the running timers;
  - a compact Gordon (chat fills the column; quick questions in a sideways-scrolling row);
  - a large **Close website** button at the top, where the on-screen keyboard can't cover it.
- **Opening** (`backend/app/sidewindow.py`, `POST /api/side-window/open {recipe_id}`):
  - Only a recipe the registry knows. Its address is the one the QR code shows (`original_url`, else the provider page); sample recipes have none (409). The app never sends an address, and unknown request fields are rejected.
  - The address must be public http(s): no credentials, never this device, `.local` or private/loopback/link-local addresses.
  - No shell: a fixed argument list (`chromium --ozone-platform=wayland --user-data-dir=~/.config/skh-original --profile-directory=SKHOriginal --no-first-run --noerrdialogs --password-store=basic --app=<address>`).
  - The browser gets a minimal environment (PATH, HOME, LANG, Wayland variables), so API keys in the backend's environment never reach it (tested).
  - One side window at a time: opening another closes the first. The profile folder is private (mode 700) and stays on the device.
  - The window runs inside the backend service, so restarting the backend also closes it. The Hub then notices and returns to full width.
- **Closing** (`POST /api/side-window/close`):
  - Stops only the process the backend started, or a main browser process of the same user running with exactly the side window's profile folder (left over from before a backend restart).
  - The kiosk (default profile, no such argument) is never matched (tested with a fake process table).
- **Noticing a close by ×.** While the split view is open the Hub checks `GET /api/side-window` every 2 seconds and returns to the full-width recipe when the window is gone. If closing from the Hub fails, the Hub still returns to full width and says to use the × on the window, so the user is never stuck in the half-width view.
- **Only the Hub may call open/close.** Requests carrying a foreign `Origin` or `Sec-Fetch-Site: cross-site` get 403, so a website shown in the side window can't open or close windows.
- **Off by default.** Only with `SKH_SPLIT=on`, a Chromium binary, and the desktop's Wayland socket (found the same way as `device/kiosk.sh`). The button appears only in the kiosk when the device reports it ready. Everywhere else (Mac, Render, tests) the QR code (ADR-045) remains the way to open the original.

**Tests:** 46 backend tests (address rules, availability, fixed arguments and minimal environment, one window at a time, start failures, close and kill, × detection, leftover windows, kiosk never matched, API 404/409/422/503/403) and 5 walkthrough checks (left-half layout at 1024×600 with no control beyond 512 px, recipe id only sent, compact Gordon labelled simulated, a timer in the left half, × detection, Close website, failed close, no button when off or outside the kiosk).

**Pending:** the owner's touch check on the Pi (both windows, the on-screen keyboard, the title-bar ×), then the owner decides whether the labwc rule becomes permanent. Enabling needs one line, `Environment=SKH_SPLIT=on`, in the service's override file (owner approval).


## ADR-051 — Gordon: the model's tool-use turn is sent back unchanged; no weight-to-volume estimates (Dec 5, 2026)
Status: fixed on the Mac; deployment to the Pi follows. This builds on ADR-049 and doesn't rewrite it.

**What the first live test on the Pi showed (Dec 5, owner's key, `claude-haiku-5-5`):** 7 of 8 questions worked, in 1.0–4.3 s. "Convert 2 cups to ml" failed with HTTP 400.

**Cause, confirmed on the Pi before the fix.** A one-off diagnostic used the service's own environment; the key was never read or printed.
- The model answered with `[thinking, tool_use]`.
- The loop rebuilt the turn, and turned the thinking block into an empty text block.
- The API rejected that: "messages: text content blocks must be non-empty".
- Sending the same response blocks back unchanged succeeded. The timer request had worked only because that reply had no thinking block.

**Decisions:**
- **The assistant's turn is appended exactly as the API returned it**, with the same blocks in the same order, including thinking blocks and their signatures.
- **API errors are logged by status, error type and request id only.** Never question text or the key.
- **No weight-to-volume estimates.** The live answer to "100 g flour in cups" refused, then volunteered "about 120 g per cup". The converter has no verified density data, so:
  - Gordon is told to call `convert_units` for weight-to-volume questions too;
  - when it refuses, he says the app can't convert it and suggests weighing or the recipe's own measurement;
  - he must never give approximate equivalents, typical densities or "about N grams per cup", even as a rough guide.
  - The refusal sent to the model repeats this.

**Tests:** 4 regression tests.
- A strict fake API that rejects empty text blocks, as the real one does.
- A thinking block before a conversion, and before a timer with a text preamble. Both fail with the old loop.
- A 400 that is friendly to the user and logged without the question.
- The refusal wording and the prompt rules.

The real check is on the Pi after deployment: the conversion and the 100 g flour question.


## ADR-052 — Scan with phone: a narrowly scoped, paired upload listener beside the local-only API (Dec 6, 2026)
Status: implemented on the Mac (owner-approved design, Dec 6). Not on the Pi: it will be tested there on home Wi-Fi first, then on the showcase hotspot. It is a product feature, not only a stand-in for the Pi camera, which stopped responding on Dec 5 (hardware fault on its control bus; see the week 4 journal).

**Flow:**
1. On the Hub: Scan → From a photo → **Scan with phone**. A sheet shows a QR code with a single-use code, three steps, a countdown and **Cancel**.
2. The phone opens a small page from the Pi, with **Take photo** (camera) or **Choose from photos**.
3. The phone shrinks the photo to a JPEG of at most 1568 px, which also drops location data, and uploads it with a progress bar.
4. The Pi runs it through the same `run_scan` as every other photo: file checks, then simulated or real AI recognition, following the Scan screen's switch.
5. The Hub's sheet closes and the suggestions appear in the **existing confirmation list**, marked "Photo from your phone". Nothing reaches My Kitchen until the user saves there, as with Take photo and Choose photo, which are unchanged.

**Decisions:**
- **The main API stays on 127.0.0.1:8000.**
  - A second listener (`app/phone_scan.py`, port 8001, `SKH_PHONE_SCAN_PORT`) runs in the same process, started by the app's lifespan only when `SKH_PHONE_SCAN=on`.
  - It serves exactly `GET /p/<code>` (the page) and `POST /p/<code>/photo`.
  - Everything else is 404, including all `/api/...` routes and the docs pages (tested in-process and on a real socket). Pantry data, Gordon, recipes and the side window are unreachable through it.
- **The listener never takes the main app down.**
  - The app binds the port itself, so a busy port just turns the feature off.
  - The second server doesn't install signal handlers, and its errors are contained.
- **Pairing codes** come from the local-only API (`POST /api/phone-scan/sessions`). Only the Hub's own pages may ask: the same Origin check as ADR-050.
  - 192-bit random, kept only as a hash.
  - Expire after 10 minutes. Only one active at a time; a new code or Cancel ends the old one at once.
  - The kiosk follows progress by a separate session id, so the code appears only inside the QR.
- **Single use without wasting a code.**
  - A code is reserved while an upload is in progress; a second upload gets 409.
  - It is released if the upload is interrupted or the photo is rejected (too large, wrong type, incomplete), so the phone can retry with a better photo.
  - It is used up only once a valid photo has arrived. A recognition failure is then reported on both devices, and the Hub offers a new code.
- **Results** are handed to the kiosk once (`GET /api/phone-scan/sessions/<id>`) and then dropped from memory, including the preview.
- **Uploads:**
  - at most 10 MB, checked from the declared size and while streaming;
  - JPEG, PNG or WebP judged by content, not name or declared type;
  - form uploads refused;
  - held in memory only, never written to disk.
- **Trusted networks only.** Requests from addresses that aren't private or link-local get 403. Wrong-code guesses are limited per device (20 per 10 minutes).
- **Nothing private in logs.** The listener's access log is off, because its paths contain the code. Codes, photos and ingredient names are never logged (tested). Errors are logged by type only.
- **The phone page is locked down:**
  - no external files; a per-response nonce for its one style and one script;
  - `default-src 'none'`, `connect-src 'self'`, `frame-ancestors 'none'`;
  - `no-store`, `no-referrer`, `nosniff`, `DENY`, and no server header;
  - touch targets of at least 48 px.
- **Plain HTTP (owner-accepted for the educational showcase).** The phone's own camera app is opened through a file input, which needs no HTTPS. Over plain HTTP, other devices on the same network could see a photo in transit. The kiosk sheet says so, and the feature is meant only for a trusted home network or a personal hotspot. HTTPS with a locally trusted certificate is post-showcase work.
- **The QR address** is the Pi's private IPv4 address, found per code, so a change of network is picked up. `SKH_PHONE_SCAN_HOST` can override it with a private address. The `.local` name isn't used, because many Android phones can't resolve it.
- **Off by default.** With `SKH_PHONE_SCAN` unset there's no listener and no open port, the button is hidden, and everything else is unchanged (walkthrough run both ways).

**Tests:**
- **54 backend tests:**
  - codes: random, hashed, replaced, expiry, cancel;
  - the full path, and the handover happening once;
  - every rejected-photo case keeping the code; streaming cut-off; an interrupted upload releasing the code; two uploads at once; cancel during an upload;
  - recognition failure; real AI required before a code is made;
  - 17 forbidden routes; guess limits; untrusted networks; page lockdown; no private data in logs;
  - the kiosk API on, off and with the Origin check;
  - settings;
  - a real listener on a socket exposing only phone routes and stopping cleanly, plus off-by-default and a busy port.
- **6 walkthrough checks,** with a second phone-sized browser tab driving the real listener: the sheet; the phone page buttons, preparing, sending and "Done"; the result in the confirmation list with My Kitchen unchanged; a used code; a wrong code; Cancel; and Save adding the items only then.

**Pending:**
- Pi deployment and a real phone with real AI on home Wi-Fi.
- The showcase hotspot: not assumed to work until tested.
- Several photos per code (owner: after the showcase).


## ADR-053 — Split screen shows TheMealDB's own page for TheMealDB recipes; "Close and choose another recipe" (Dec 6, 2026)
Status: implemented on the Mac (owner-approved Dec 6). This changes one choice in ADR-050 and leaves the rest of it unchanged.

**What happened:** during the owner's touch test, Chicken Congee (`themealdb:52956`) opened its listed source, `sueandgambo.com/pages/chicken-congee`. It showed an age-and-gender questionnaire instead of a recipe.
- **What a read-only check found:**
  - the domain was re-registered in November 2024;
  - the page is a "Redirecting…" stub that sends visitors through `router.parklogic.com`, a domain-parking traffic router;
  - the original recipe is gone, and there's no legitimate way to dismiss the page.
- **Other source links from the demo kitchen's matches:**
  - BBC Good Food opens behind a full-screen privacy-consent dialog, a legitimate consent mechanism we must leave alone;
  - River Cottage's link redirects to its general recipe index;
  - Genius Kitchen's link redirects to Food.com.
- **TheMealDB's own meal pages** open straight to the dish, ingredients and instructions.

**Decisions:**
- **For TheMealDB recipes the side window opens TheMealDB's own meal page** (`source.url`), but only when it really is a `themealdb.com` address. Otherwise it falls back to the earlier rule.
  - Nothing about the source data changes. The creator, publisher and original source address stay in the attribution, in the recipe page's "Original" line and in its QR code.
- **The Hub names the site it is showing.** The status reports `showing` (`provider` or `original`) and `site_name`.
  - The left pane says "The page on the right is this recipe on **TheMealDB**, the recipe database this app uses, not part of Smart Kitchen Hub", then "It lists the recipe's original source as …". It never presents TheMealDB as the creator (tested).
  - The recipe page's button reads "Cook with TheMealDB page" for these recipes.
- **Other providers are unchanged** (ADR-050): the original page the provider names, else the provider's page. Tested with Tiny Plates-style and generic providers.
- **"Close and choose another recipe"** sits under "Close website" in the left pane. It closes the website the same safe way (the side window's own process only; the kiosk is never touched) and opens the recipe recommendations at full width. "Close website" still returns to the current recipe. A failed close still leaves the half-width view, with advice to use the ×.

**Tests:**
- 6 backend tests:
  - TheMealDB page chosen over a publisher link, including the Dec 6 case;
  - TheMealDB without a creator link;
  - look-alike and local addresses never treated as TheMealDB;
  - other providers keep the original page;
  - the API reports `showing` and `site_name` and launches TheMealDB's address.
- 2 walkthrough checks: the left pane's wording and attribution, and the new button.

**Not changed:** the labwc rule (still temporary) and the QR code's address.

## ADR-054 — Recipe library: TheMealDB's full catalog in SQLite behind a portable repository (Dec 6, 2026)
Status: slice 1 implemented and tested on the Mac (owner-approved Dec 6). Not on the Pi. This changes one point of ADR-041 (on-disk storage) and implements the "local library" part of SKH-37.

**Context:**
- Live TheMealDB discovery considers at most 8 recipes per search (ADR-041), out of about 793 that TheMealDB lists (counted Dec 6).
- The owner wants a much larger catalog searched, SQLite now, and a hosted PostgreSQL database (Supabase or Neon) possible later, without rewriting discovery, filtering, matching or ranking.

**Decisions:**
- **Layers.** Importing, derivation and persistence are separate; see docs/RECIPE_LIBRARY.md.
  - Importers only fetch and return raw `SourceRecord`s.
  - `derive.py` turns them into canonical `Recipe`s and flat rows using the existing parser.
  - A `RecipeRepository` interface does persistence. `SQLiteRecipeRepository` is the only implementation and the only module that imports sqlite3.
- **Portable SQL.** All statements live in `sql.py` and use only constructs SQLite and PostgreSQL share. Tests reject FTS5, JSON functions, `INSERT OR`, PRAGMA and ROWID, and check that placeholders translate.
  - No full-text search yet: discovery searches by catalog ingredient id and tags, not free text.
- **Stable ids.** The ids stay `provider:provider_recipe_id`, the same as the live providers, so links, cook progress, Gordon and split screen are unaffected.
- **Raw records kept.** The provider's records are stored unchanged, and derived rows are rebuilt automatically, offline, whenever the matching or tag rules change (a fingerprint of those files). Slices 2 and 3 therefore need no new download.
- **Stored first, live fallback.** `StoredFirstProvider` wraps the live provider under the same id:
  - when the library has that provider's recipes, discovery searches all of them, and the database preselects at most 60, ordered by kitchen ingredients used and then by fewer other checkable ingredients;
  - `matching.py` still decides the cookable-first order;
  - a recipe that isn't stored is fetched live;
  - an empty library behaves exactly as before.
- **Filters stay hard filters with positive membership** (ADR-048). Tags carry a `basis` (`provider` today). A recipe with no classification has no tag and never matches a filter.
- **Storage rights.**
  - TheMealDB's terms (read Dec 6; last updated 01/07/2025) allow copying API content: "You can scrape, copy and modify any content returned from the API, as long as you use the official end points." So the catalog may be stored on disk, which **replaces ADR-041's "cached in memory only, never stored on disk"**.
  - The file stays on the device: it is git-ignored and never redistributed. Only official API endpoints are called, one request every 0.5 s.
  - Tiny Plates is refused, because its terms ask for limited caching.
- **Safe updates.**
  - Invalid records are rejected before saving, and an empty download changes nothing.
  - Removals happen only after a complete download that keeps at least 90% of the library.
  - An unreadable database is skipped, so the app starts with live sources.
- **Off by default.** It needs `SKH_RECIPE_LIBRARY` (an absolute `.sqlite3` path), so tests, CI and Render are unchanged.

**Alternatives considered:**
- **A hosted database now (Supabase or Neon):** rejected for now. It adds a network dependency and a secret, Supabase's free projects pause after about a week idle, and there's no multi-device need yet. The migration path is documented instead.
- **FTS5:** not needed yet, and it would tie us to SQLite.

**Verification (Mac, Dec 6):**
- Backend: 740 passed, 73 of them new in `test_library.py`.
- A real sync stored 793 recipes:
  - 790 came from the letter search;
  - 3 were found only through the category lists: titles starting with "15-", "Æ" or a space;
  - none was rejected;
  - the file is 8.5 MB.
- Through the API with the library on, `/api/recipes/match`:
  - TheMealDB gives 60 candidates instead of 8, in 5–64 ms;
  - Thai browse returns 27, Breakfast 18;
  - Chicken Congee opens by the same id.

## ADR-055 — Ingredient catalog 30 → 130, merged duplicate lines, and preselection in matching's order (Dec 6, 2026)
Status: implemented and tested on the Mac (owner-approved Dec 6, SKH-37b). Not on the Pi. It extends ADR-038 (catalog and "can't check") and ADR-054 (recipe library).

**Measured before** (current code, all 793 stored TheMealDB recipes):
- 40.7% of ingredient lines linked to the catalog;
- 7 recipes fully checkable and 321 at least half checkable.

**Decisions:**
- **100 new catalog ingredients.** These are every ingredient used by at least 10 of the 793 recipes, plus three baking basics: baking soda, bread flour and cocoa powder.
  - The aliases rule is unchanged from ADR-041/042: an alias is a regional name, variety or colour of the *same* ingredient. Examples: cilantro and coriander, aubergine and eggplant, heavy and double cream, cornflour and cornstarch, caster sugar and sugar.
  - Anything made from an ingredient is its own entry or stays unlinked. Chicken stock, garlic powder, coconut milk, tomato purée, chilli flakes and sesame oil are their own entries. Lemon juice, egg yolks, stock cubes and brown rice stay unlinked. None of them ever counts as its base ingredient.
  - Ambiguous names stay unlinked:
    - "corn flour" (cornstarch in the UK, finely ground cornmeal in the US);
    - "plum tomatoes" (fresh or tinned);
    - "vanilla" (extract or pod);
    - "chili" (fresh or the spice);
    - "tomato sauce".
  - Different strengths stay unlinked: scotch bonnet and jalapeño versus chilli, single and whipping versus double cream, dried versus fresh mint.
  - Meat cuts and mince map to the meat (lamb, pork), following the existing beef rule.
  - No new entry is a staple, so the staples are still oil, salt, black pepper and water.
  - `tests/test_catalog_expansion.py` holds the reviewed lists.
- **"Butter" isn't a lookup bug.** When a recipe lists one ingredient twice, for example butter for frying and butter for a sauce, the second line used to be left unlinked and shown as "can't check". That accounted for 240 lines. Now the lines merge into one checked line:
  - both names and both measures stay visible ("25g + 1 kg");
  - the amounts are added only when both are exact and their units convert (never mass ↔ volume, never different count units);
  - otherwise the total is unknown.
- **Preselection follows matching's order.** Measured on the real catalog, slice 1's order ("most kitchen ingredients used") let the 60-candidate limit drop better matches: Shakshouka, the demo kitchen's #1, plus Pancakes, Yorkshire Puddings and Vegetarian Chilli.
  - The SQL now orders by matching's first keys: coverage group, cookable now, uses 2+ kitchen ingredients, share of checkable lines on hand, most kitchen ingredients used.
  - Staples the kitchen lacks count as missing unless "assume pantry staples" is on. The setting reaches the library through `DiscoveryFilters.assume_staples`, which isn't a filter and doesn't make the filters active.
  - It is still portable SQL (CASE and integer arithmetic).
  - **Schema v2** adds `recipes.distinctive_count` and `recipe_ingredients.is_staple` through `sql.MIGRATIONS`, which works on both SQLite and PostgreSQL, then rebuilds the derived rows offline.
  - **Browse** (empty kitchen with a filter) returns the whole filter, up to 200 recipes.
- **Sample data unchanged.** Garlic Zucchini Rice keeps its "fresh basil" garnish unlinked (owner-approved demo of "can't check", ADR-038), although basil is now in the catalog. Whether to link it is an owner question.
- **Simulated scan.** Its unmapped example changes from "fresh basil" to "lemongrass", following the precedent in ADR-038.

**Results (Mac, Dec 6):**
- **Coverage:** linked lines 40.7% → **79.9%**; fully checkable recipes 7 → **132**; at least half checkable 321 → **757**.
- **Preselection versus full matching**, six realistic kitchens (stir-fry, baking, chilli, Italian, soup, demo), with "assume pantry staples" on:
  - every cookable recipe is kept;
  - the top 20 is identical to full matching;
  - the first 47–60 of the 60 candidates are in identical order.
  - Before the fix, Shakshouka and others were cut off.
- **Ranking effect:**
  - "Cookable now" counts fall. For the demo kitchen, 53 recipes were "cookable" under full matching with the old catalog; with the new catalog only 3 are cookable among recipes that use the kitchen's own ingredients. That's because ingredients that used to be "can't check" (herbs, spices, stocks) are now known to be missing. It is more honest, not a regression.
  - Recipes needing nothing beyond staples (Grits, Achiote Oil) rank first in an unrestricted full ranking. Like the live providers, the library never searches by staples alone, so they don't appear.
- **Tests:** backend 861 passed; normalization (2,535 cases), storage and QR checks passed; walkthrough 71 checks passed.

## ADR-056 — Separate meal-occasion, cuisine and dish filters; every tag keeps its source (Dec 6, 2026)
Status: implemented and tested on the Mac (owner-approved rules, Dec 6, SKH-37c). Not on the Pi. It extends ADR-048, whose meal-type filter stays accepted by the API for older clients but is no longer shown.

**Owner rules (Dec 6):**
- Breakfast only for clearly breakfast-oriented dishes.
- Appropriate main dishes may be both lunch and dinner.
- Snack only for clearly snack-oriented recipes.
- Uncertain means unknown.
- A recipe may have several tags, and each keeps its classification source.
- Cuisine comes mainly from provider metadata.
- Dish categories come from provider categories plus reviewed rules.

**Decisions (`backend/app/classify.py`, pure and deterministic):**
- **Every tag says where it came from.** Each `RecipeTag` has a facet, value, basis (`provider` or `rule`) and detail, for example 'TheMealDB category "Chicken"' or 'title says "soup"'. `Recipe` gains `occasions`, `dishes` and `classifications`, and the recipe page lists them under "Listed under: …". The library stores the basis with each tag.
- **Occasions:**
  - **Breakfast:** TheMealDB's Breakfast category, or a title naming a breakfast dish (breakfast, porridge, granola, muesli, eggs benedict, French toast). Pancakes, waffles, omelettes and crêpes are excluded, because they are as often dessert or lunch.
  - **Lunch and dinner:** main-dish categories (Beef, Chicken, Goat, Lamb, Pasta, Pork, Seafood, Vegetarian, Vegan; for the sample recipes, their authored "main" meal type), unless the dish is a breakfast.
  - **Snack:** a title naming a snack (snack, popcorn, nachos, crisps, dip, bites).
  - **TheMealDB's free-form tags aren't used for occasions.** On Dec 6 they labelled cookies, cheesecake, fish pie and carbonara "Breakfast", and a lamb fast-food dish "Snack".
- **Cuisine:**
  - **Source:** only TheMealDB's area, or its country when the area is missing (190 of 793 meals have only a country).
  - **Additions:** eight more cuisines, chosen from the countries TheMealDB lists: British, French, Spanish, Greek, Turkish and Vietnamese, plus Caribbean, Latin American and Southeast Asian groups. The owner-approved Mediterranean and Middle Eastern groups are unchanged.
  - **Live browsing:** it queries at most six countries per cuisine, the largest first. The library uses the whole group.
- **Dish categories:**
  - **From TheMealDB's categories:** Pasta, Chicken, Beef, Lamb, Pork, Seafood, Vegetarian, Vegan (also Vegetarian), Dessert, Side and Starter.
  - **From reviewed title rules:** pasta (Italian pasta names), noodles, rice, soup, salad and curry, each with exclusions:
    - rice noodles, rice paper and rice flour aren't rice dishes;
    - Asian noodles aren't pasta;
    - curry kebabs aren't curry;
    - "broth" is left out as ambiguous.
  - **Never from titles or ingredients:** protein categories and vegetarian or vegan. "Chicken-fried steak" is beef, and an ingredient list can't prove a dish is meat-free. Vegetarian and vegan are TheMealDB's own labels, and the dish sheet says to check the ingredients.
- **Filters are hard and use positive membership** (ADR-048). The UI has meal chips (Any meal, Breakfast, Lunch, Dinner, Snack) and Cuisine and Dish sheets; the API takes `occasion` and `dish`.
  - Through the library, browsing (empty kitchen with a filter) returns the whole filter, up to 500 recipes. Dinner returns 474, a 1.4 MB response that took 64 ms on the Mac. Kitchen searches stay at 60 candidates, in matching's order (ADR-055).
  - The live fallback browses only what TheMealDB's own categories can answer; title-rule dishes and Snack need the library.
- **Sample recipes:** all four get lunch and dinner from their authored "main" meal type, and the two rice titles get Rice. Their cuisine stays unset.

**Measured on the 793 stored recipes:**
- **Occasions:** breakfast 21 (19 from the category, 2 from a title rule); lunch 474; dinner 474; snack 3; unknown 297, mostly desserts, sides and starters.
- **Dishes:** unknown 48.
  - From the title rules: pasta 20 (12 of them also the category), noodles 18, rice 30, soup 36, salad 32, curry 18.
  - Vegetarian 107 and dessert 168.
- **Cuisines:** unknown 231 (countries without a chip, such as Poland, Canada, Norway and the Netherlands).
- **Ranking unchanged:** the preselection check (ADR-055) still matches full matching in all 6 kitchens with both staples settings, with no cookable recipe dropped.

**Open points for the owner:**
- Snack is sparse.
- Vegetarian is a mixed TheMealDB category that includes salads and side-like dishes, which all get lunch and dinner.
- Possible further cuisines.

## ADR-057 — Split screen looks for the desktop when it's used, not only at startup (Dec 9, 2026)
Status: implemented and tested (owner-approved Dec 9, option A). This fixes a bug in ADR-050.

**Bug:**
- After a reboot, the backend service started at 22:10:41 and the desktop (labwc) at 22:10:46.
- `side_window_from_env()` looked for the desktop's Wayland socket only once, at startup.
- So split screen stayed off ("needs the touchscreen desktop, which isn't running") until the backend was restarted by hand.
- It worked on Dec 6 only because the backend had been restarted after boot.

**Fix:**
- `SideWindow` takes a `find_display` function and calls it whenever split screen is checked or opened. It costs one socket check.
- This also follows the desktop if it stops or restarts.
- Nothing else changes: the same socket rules (`find_wayland`), the same fixed argument list and minimal environment, and `SKH_SPLIT=on` is still required.
- With split screen off, the desktop is never looked for.

**Tests:** 3 new regression tests, all of which fail on the old code:
- a desktop that appears after the backend started;
- a real Unix socket created after `side_window_from_env()` ran;
- the off setting never looks for a desktop.

Backend 904 passed, including Gordon's 39.

## ADR-058 — Wikibooks Cookbook as a stored baking provider (Dec 10, 2026)
Status: implemented, tested and imported into the Mac library (owner-approved Dec 10 and Dec 13, SKH-41). Not deployed: the Pi's library, settings and database are unchanged until the owner approves deployment. The Dec 13 completion (shorter recipes, a catalog expansion, the category review and the full import) is at the end of this ADR.

**Source and rights:**
- The Wikibooks Cookbook is licensed **CC BY-SA 4.0**, confirmed from the site's own API (`meta=siteinfo`). We may store, display and adapt it if we:
  - attribute it (title, "Wikibooks contributors", a link to the exact revision, a link to the page history, the licence);
  - say what we changed;
  - share our adapted version under the same licence.
- **Images** are licensed separately and are never used.
- The raw page text stays on the device: the library file is git-ignored and never redistributed.
- **Tests use synthetic pages**, so no CC BY-SA text is in the repository.
- The owner chose Wikibooks after an assessment of four sources (Dec 9):
  - King Arthur Baking's terms ban scraping and reproduction;
  - Sally's Baking Addiction refuses automated access;
  - Joy of Baking requires written permission, apart from an undefined exception for students and non-profit educators.

  None of the three is used.

**Import** (`library/import_wikibooks.py`): the official MediaWiki API only.
- **Etiquette:**
  - User-Agent `SmartKitchenHub/0.6 (https://github.com/hsheik20/smart-kitchen-hub; student project; recipe importer)`, with the project's public repository as contact (owner-approved; no personal email);
  - one request at a time, 1.5 s apart, `maxlag=5`;
  - at most 50 pages per content request;
  - a busy or error answer stops the run without retrying, and the result is marked incomplete, so nothing is removed.
- **Pages:** the twelve baking categories ("Recipes for bread / flatbread / cake / cupcakes / cheesecake / cookies / pastries / pies and tarts / muffins / scones / brownies / bars") plus their direct subcategories.
- **Stored per page:** page id, title, revision id and categories, the wikitext, and which baking category it was found through.
- **IDs:** `wikibooks:<pageid>`. Page ids are stable across renames, and the stored revision id fixes exactly which text was adapted.

**Parsing** (`providers/wikibooks_parse.py`): the same strict rules as TheMealDB (ADR-041, ADR-055).
- **Catalog links:** an exact lookup of the ingredient's own wording, after removing the amount, unit, preparation words, anything in brackets, anything after a comma, "for …", and any alternative after "or". Wikibooks' wiki links name the *base* ingredient ("ground ginger" links to Ginger), so they are used only when the link's visible text is the ingredient name itself.
- **Amounts:**
  - Only a plain "number unit", or a number followed by the ingredient itself ("4 eggs").
  - "1 cup plus 2 tbsp", ranges, "2 sticks", "1 dash" and "to taste" keep their wording with the amount unknown.
  - Table recipes use the page's Count or Volume column; the Weight column, which those pages say they converted, is used only when it is a row's only amount.
- **Lines:**
  - The name and the measure are kept separate.
  - Repeated ingredients merge as for TheMealDB, never adding mass to volume.
  - "(optional)" marks a line optional, and "=== Dough ===" headings and table section rows become groups.
- **Quality gate:** a Cookbook page that isn't a redirect or subpage, with **at least 2 usable steps** and **at least 3 ingredient lines**, or 2 when the list is complete (Dec 13, below). Rejections carry a reason code.
- **Tags**, each with its source:
  - Wikibooks' own categories give the baking type, breakfast, snack, dessert, vegetarian, vegan, starter, side and cuisine (national categories are mapped to our country list, so regional groups follow);
  - "Main course recipes" gives lunch and dinner by the existing rule.

**Baking filter values:** Bread, Cake, Cookies, Pastries, Pies & Tarts, Muffins & Scones, Brownies & Bars.
- They are values of the **existing Dish filter**, shown under a "Baking" heading in the Dish sheet. There is no new filter system and no schema change.
- **TheMealDB** gets them from reviewed title rules (`classify.BAKING_WORDS`). Cake, cookies, pies and brownies count only for TheMealDB's Dessert category, so "fish cake" and "fish pie" never do.
  - A review of all 793 titles removed four false matches: pork buns, a dish "with toasted flatbread", "Bread with Tomato", and a cheesecake's "cookie crust".
  - TheMealDB then has 92 baking-tagged recipes.

**App:**
- `StoredOnlyProvider` reads Wikibooks only from the library, with no live calls while cooking. It is "off" with a reason when there is no library or nothing has been downloaded.
- It is turned on with `SKH_RECIPE_SOURCES=…,wikibooks`.
- The CLI has `sync wikibooks [--dry-run] [--limit N] [--titles-file F]`.
- Split screen opens the exact Wikibooks revision page ("provider", "Wikibooks Cookbook").

**Measured (Dec 10)** with a dry run of all 647 listed pages (76 API requests in 126 s, no errors, stored nothing):
- **Usable:** **636 (98%)**. Rejected: 10 with too few ingredients (an index page, a menu, a few unusual layouts, and three genuinely short recipes such as Two-Ingredient Brownies); 1 with too few steps.
- **By type:** bread 242, cake 157, pastry 112, cookies 107, pie 78, muffins & scones 28, brownies & bars 24. 108 recipes have more than one type.
- **Ingredient lines (5,559):** 65.9% linked, 79.7% with exact amounts. 524 recipes are at least half checkable; 58 are fully checkable.
- **Recipe data:** servings given for 139 recipes, time for 162; on average 9.0 steps.
- **Tags:** breakfast 58, dessert 269, vegetarian 140; 105 recipes have a cuisine.
- **Manual review:** 40 recipes, 5 per baking type plus 5 table-layout pages. All are documented in `docs/evaluation/wikibooks-baking-review.md`. No false links remain, after fixing the issues the review found. An automated sweep of all 636 for risky wording also found none.
- **End-to-end on the Mac** (a scratch library: TheMealDB 793 plus the 40 reviewed Wikibooks recipes):
  - a baking kitchen gets a mixed ranking in 14–19 ms;
  - all seven baking filters return only correctly tagged recipes;
  - Cake + Breakfast works;
  - attribution, guided cooking and split screen work.

**Limitations (conservative):**
- Ambiguous names stay "can't check": "vanilla" without its form, plain "oats" and "oatmeal", "nuts", white, milk and dark chocolate chips, and the other names listed in the catalog section below.
- "X or Y" links only X.
- Merged totals use the first line's unit.
- Servings and times are often missing.

**Completion (Dec 13, owner decisions of Dec 13):**
- **Shorter recipes.** `MIN_INGREDIENTS` is now 2, but a list shorter than 3 must be complete: only bullet lines (headings and images aside), each of which became an ingredient (`complete_short_list`). A page with a table, prose or an unread line beside a 2-line list is still rejected. This admits Two-Ingredient Brownies and Marshmallow Rice Squares I, both with full instructions. A 1-line page (e.g. "meringue, as needed") is still rejected.
- **Table layouts.** Two variants the parser missed are now read: a header row written after a `|-` line, and several tables under `=== … ===` sub-headings (each with its own header; the sub-heading becomes the group). This recovered Linzer Torte Bar Cookies, Rich Biscuits and Black Forest Cake II.
- **Catalog (130 → 142),** same alias rule (same ingredient only; nothing is a staple):
  - New entries: buttermilk, shortening, margarine, chocolate chips (semi-sweet and mini), rolled oats, cornmeal (yellow, white, fine), molasses (light, dark, unsulphured), cream of tartar, pecans, golden syrup, egg yolk and egg white.
  - Kept unlinked on purpose: "vanilla" without extract or essence; vanilla bean, paste and sugar; plain "oats", "oatmeal", porridge, quick and instant oats; white, milk and dark chocolate chips; sour milk; lard; black treacle; corn syrup; maple syrup; pomegranate, date and blackstrap molasses; polenta; self-rising cornmeal; vegan margarine; "white" alone.
  - Yolks and whites are separate ingredients: whole eggs never count as them, and they never count as eggs. The must-not-match list is in `tests/test_catalog_expansion.py`.
- **Category review.** Wikibooks files pancakes, waffles and crêpes under flatbread, and lists fried and steamed dishes under its baking categories. Under our "Baking" heading these mislead, so, using Wikibooks' **own** categories and never title guesses:
  - a page in "Recipes for pancakes / waffles / crêpes" doesn't get Bread unless it is also filed directly under bread or flatbread (dosa, lahoh and lefse keep it);
  - a page in "Deep fried / Fried recipes", "Recipes for fritters" or "Steamed recipes" gets no baking type unless Wikibooks also lists it under "Baked recipes" (börek and pasties keep Pastries).

  Tags are only withheld, never replaced; the categories stay in the stored record. 88 recipes (mostly pancakes, waffles and crêpes, plus doughnuts, fritters, fried dough and steamed breads) keep their other tags and stay in ordinary discovery, but appear under no Baking filter.
- **Full import into the Mac library** (`~/.local/share/smart-kitchen-hub/recipes.sqlite3`, outside the repository). It started from the 793 stored TheMealDB records, which were kept as they were and rebuilt with the new catalog.
  - **Download:** 647 pages listed and 647 downloaded in 76 requests (2 min 8 s), with no problems. **641 stored, 6 rejected:** 5 with too few ingredients (an index page, a menu, a page whose ingredients sit under "Procedures", a ratio-only Matzo page, and a 1-line meringue page) and 1 with no steps.
  - **Library:** 1,434 recipes in total (793 TheMealDB, 641 Wikibooks); 16.6 MB.
  - **Wikibooks by type:** bread 168, cake 159, cookies 108, pastry 98, pie 77, muffins & scones 28, brownies & bars 26.
  - **Wikibooks lines (5,589):** linked 70.7% (65.8% before the catalog expansion), with exact amounts 80.9%. 553 recipes are at least half checkable and 82 fully checkable (523 and 51 before). Every line linked to a new entry was reviewed by hand, with no false links.
  - **TheMealDB lines:** linked 80.9% (79.9% before); 143 recipes fully checkable (132 before).
- **Verified through the API** with `SKH_RECIPE_SOURCES=themealdb,wikibooks`:
  - **Coexistence:** both sources are "ok", and candidates are chosen per provider.
  - **Ranking:** in six test kitchens (savory, baking and pantry, each with staples on and off), TheMealDB's results keep **exactly the same relative order** as with Wikibooks off. Discovery takes 22–66 ms on the Mac.
  - **Filters:** all seven baking filters, Dessert, Soup and Cake + Breakfast return only correctly tagged recipes, with no pancakes under Bread.
  - **Recipe pages:** Wikibooks recipes show the revision link, licence and adaptation note, and the guided-cooking endpoint serves them.
- **Open before deployment:**
  - **Ranking with a savory kitchen:** by the existing rules ("cook now" first), baking recipes whose checkable ingredients are all on hand (eggs, milk, butter) can top the list even when some of their lines can't be checked, e.g. "Cake Mix Cookies" (2 of 3 checkable). The rules are the owner's, so they are unchanged.
  - **Size and speed on the Pi:** the library is 16.6 MB, against 8.5 MB now on the Pi, and query times there are unmeasured.

## ADR-059 — The library's preselection follows matching's full order, required lines only (Dec 13, 2026)
Status: implemented and tested on the Mac (owner decision of Dec 13: "pre-selection fix only"). The ranking rules are unchanged. Not deployed.

**Problem:** found while investigating a three-tier ranking (Dec 13).
- The library preselects 60 recipes per source (ADR-055) in an order meant to match matching.py, so the limit never drops a better match. It didn't fully match:
  - after the first three keys it broke ties by per-mille share and "most kitchen ingredients used", where matching uses the whole-number match % and then fewer can't-check lines, fewer missing, time and title;
  - it counted optional lines, which matching ignores (124 stored lines are optional).
- **Effect:** when more than 60 recipes tie on the first keys, better matches were never ranked. In the Mac library with a baking pantry and staples assumed, the four best ready-to-cook recipes (Biscuits II, Shortbread, Plain Bagels, Baguette, all fully verifiable) were missing from the results. Smaller misses showed up in 7 of 16 test scenarios.

**Decision:**
- **Schema v3:** `recipe_ingredients.is_optional`, `recipes.required_count` and `recipes.required_linked_count`, added by migration (`ALTER TABLE … ADD COLUMN … DEFAULT 0`, portable). As for every upgrade, derived rows are rebuilt from the stored source records, which are never changed.
- **`sql.candidates_sql`** orders by matching's whole sort key, on required lines only: coverage group; nothing missing; uses 2+ kitchen ingredients (distinct, non-staple); match % rounded half up exactly as `matching._pct`; fewer can't-check lines; fewer missing; shorter time, unknown last; title; recipe id.
- **Unchanged:** the "at least one non-staple kitchen ingredient" condition (optional lines included, as the live providers search), the limits, and every ranking rule in matching.py.
- **Not ordered on in SQL, because the database can't know them:** shortages (amounts), special equipment (no stored recipe has any) and exact-name matches made at match time.

**Alternatives considered:**
- A three-tier ranking (cook now / check ingredients / missing) and two variants were simulated on 16 kitchen scenarios. With staples off (the default), "cook now" was empty in 6 of 8 kitchens. The tiers left Cake Mix Cookies first in the savory kitchen and promoted very simple recipes elsewhere.
- The owner chose to keep the ranking rules and fix only the preselection.

**Verified:**
- 18 new tests, 8 of which failed before the fix:
  - a fully checkable recipe behind 70 ties;
  - optional garnishes;
  - an agreement test (10 kitchen and staples cases on a generated library with many ties: the top 10 from a preselection of 10 equals matching every recipe);
  - the v2 → v3 upgrade keeping source records.
- On the Mac library (upgraded v2 → v3 in 1.3 s, 1,434 recipes): the top 10 equals matching every candidate in all 16 scenarios; discovery takes 23–41 ms; the baking filters, attribution and guidance are unchanged.
- The Pi's v2 library will upgrade itself the same way at its first start with this code.

## ADR-060 — A meal, cuisine or dish filter searches the whole category (Dec 14, 2026)
Status: implemented and tested (owner decision of Dec 14). Ranking rules unchanged.

**Problem:** found in the owner's touch test.
- With items in My Kitchen, the library returned only recipes using at least one non-staple kitchen ingredient, and a filter applied within that set.
- **Effect:** in the owner's savory kitchen (chicken, rice, oil, zucchini, onion, bell pepper, garlic, black pepper), Cake showed 2 recipes (the only cakes using zucchini) and Cake + Breakfast showed none. Browsing with an empty kitchen showed 189 and 7.
- The empty-result message blamed unknown categories instead.

**Decision:**
- **With a filter:** `RecipeLibrary.candidates` drops the "uses the kitchen" condition and uses the browse limit (500 per source). Results are still ordered by the kitchen through matching.py's sort key (ADR-059), so the limit keeps the best matches.
- **Without a filter:** ingredient-based discovery is unchanged.
- **Other sources:** sample recipes always returned all four, and live TheMealDB already searched the filter itself.
- **Empty results:** with filters on, the message now says no recipe is listed under the chosen filters (and time limit), that all recipes were searched including ones using nothing from My Kitchen, and that recipes of unknown category are left out rather than guessed.

**Trade-off:** a broad filter with a full kitchen now ranks up to 500 recipes per source instead of 60 (Dinner: 479 recipes).

**Verified:**
- 4 regression tests on the owner's exact kitchen (synthetic library):
  - Cake returns the whole category with kitchen matches first;
  - Cake + Breakfast returns its 7;
  - no filter is unchanged;
  - the same through the API.

  The first two failed before the fix.
- **Real library with the owner's kitchen:** Cake 189 (0 wrongly tagged), Cake + Breakfast 7, no filter 109 (unchanged).
- **Ranking note (existing rules, unchanged):** the match % counts assumed staples as on hand, so cakes needing mostly salt and water rank above the two zucchini cakes, which come 7th and 10th.

## ADR-061 — Search recipes by name in Find recipes (Dec 14, 2026)
Status: implemented and tested (owner request of Dec 14). Ranking rules unchanged; a name search adds one step in front of them.

**Need:** with 1,434 stored recipes, a specific recipe such as English Muffins was hard to reach through filters alone.

**Decision:**
- **Where:** a search field at the top of Find recipes (`type="search"`, a plain text field, so the Pi's on-screen keyboard opens as for other fields, ADR-033), with a ✕ button. Typing waits 350 ms; at least 2 characters search.
- **Clearing:** Clear filters empties it and counts it as one filter. It is saved with the other filters (`prefs.query`).
- **Matching:** case-, accent- and punctuation-insensitive (`discovery.search_words`). Every word typed must begin a word of the recipe name, in any order, so "crepes" finds "Crêpes" and "muffin" finds "Muffins", but "cakes" doesn't find "Pancakes". It is a hard filter like meal, cuisine, dish and time, and combines with them.
- **Scope:** like a category filter (ADR-060), a search covers the whole local library whatever My Kitchen holds, up to 500 per source.
- **Order** (only while searching): the exact name first, then names starting with the search, then names containing it as a phrase, then names containing all its words. Within each level, the existing kitchen-based order applies unchanged. Each card's first reason says which level it is, and "How recipes are ordered" lists this step.
- **With an empty field:** requests and order are exactly as before.
- **Storage:** schema v4 adds `recipes.search_title` (the folded title between spaces), filled when rows are rebuilt. The SQL condition is a portable `search_title LIKE ?` per word, with a `"% word%"` parameter; words are letters and digits only, so no escaping is needed. The migration is automatic, as for every upgrade.
- **Other sources:** the four sample recipes are filtered in matching. Live TheMealDB (used only without a library) is not searched by name.

**Verified:**
- 21 new backend tests (plus the SQL portability check over 17 new statement variants): words, relevance levels, request validation, the library query (whole library, accents, word starts, with filters, unchanged without a search), SQL portability, and the API with the owner's kitchen.
- A walkthrough check: a 52 px field above the filters, results by name, ✕ and Clear filters empty it, the no-match message, and My Kitchen and the grocery list unchanged.
- **Real library with the owner's kitchen:**
  - "English Muffins" gives exactly `wikibooks:106407`, an exact match; "crepes" gives 6; "muffins" + Breakfast gives 6.
  - Without a search, results are unchanged: no filter 109, Cake 189, Cake + Breakfast 7.
  - Searches take 7–32 ms on the Mac.
