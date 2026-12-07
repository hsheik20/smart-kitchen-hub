# Five-week roadmap and budgeted hours — v3 (Nov 25, 2026)

The course expects approximately 40–60 hours **per person**. This plan targets about 50 hours. v2 added inventory and grocery planning (P1), so the cut line matters: **P0 must be stable before P1 work starts**, and P1 may be demonstrated partially if clearly labelled. v3 (ADR-030) re-plans Weeks 3–4 around Pi deployment, camera capture, external recipe discovery and skill-adaptive guidance, and defers SQLite past the demo. Backlog IDs refer to [BACKLOG.md](BACKLOG.md).

| Week | Dates | Focus | Target evidence | Backlog | Hours |
|---|---|---|---|---|---|
| 1 | Nov 9–15 | Scope, docs, scaffold, labelled simulated demo of all five areas | Docs, passing tests/build, screenshots, portfolio progress card | SKH-01–06 (partial), SKH-19 | 9 |
| 2 | Nov 16–22 | Scan pipeline + structured recipes | Pi camera photo (or labelled fallback), upload validation, vision/mock adapter, confirm/edit UI with quantity entry, structured seed recipes, full recipe view | SKH-02, 03, 05, 07, 08, 09 | 12 |
| 3 | Nov 23–29 (Thanksgiving Nov 26) | Pi deployment + camera pipeline (v3) | App running on the Pi touchscreen, blocking 1024×600 fixes, camera capture, validated upload, labelled mock recognition into the existing confirmation flow | SKH-07, 08, 17 | 12 |
| 4 | Nov 30–Dec 6 | Discovery + guidance (v3) | Recipe provider registry, TheMealDB, expanded catalog with "can't check" state, top 5/10 with reasons, minimal skill-adaptive guidance, offline rehearsal on the Pi; **demo freeze Dec 6** | SKH-10a, 10b, 28, 29, 30, 31 | 12 |
| 5 | Dec 7–13 | Show-and-tell, validation, documentation | Dec 7 demo; final portfolio Dec 13 | SKH-20 | 5 |
| | | **Total** | | | **50** |

Rows for Weeks 3–4 were re-planned on Nov 25 (v3). The v2 rows were: Week 3 "Discovery + persistence" (SKH-04, 10, 11, 12, 13, 16) and Week 4 "Inventory actions + integration" (SKH-14, 15, 17, 18). SKH-13, 14, 15 and 16 were finished early as browser demo data; SKH-12 is deferred.

## Week 3 plan (v3, Wed Nov 25 – Sun Nov 29; 12 h including 2 h contingency)
| # | Milestone | Depends on | Hours | Acceptance criteria |
|---|---|---|---:|---|
| M3.0 | Scope docs + ADR-030 | Owner approval | 0.75 | PROJECT_SCOPE v3, ROADMAP v3, BACKLOG updated; stale SKH-01/04 notes fixed |
| M3.1 | App deployed on the Pi (SKH-17) | — | 2.5 | uvicorn serves `/api` and the built frontend on 127.0.0.1 via systemd; Chromium kiosk starts at login; full sample journey works by touch; existing tests pass; written list of 1024×600 issues |
| M3.2 | SKH-08 scan backend + UI | — (Mac) | 3 | `POST /api/scans` validates type by file signature and size (415/413/400); nothing written to disk (tested); labelled mock candidates (no confidence) flow into the existing confirmation; upload works on the Mac |
| M3.3 | SKH-07 camera capture | M3.1, M3.2 | 2 | `POST /api/scans/capture` via `rpicam-still` with timeout; 503 + upload offered where no camera; no image file left behind; capture → confirm works on the Pi |
| M3.4 | Blocking 1024×600 fixes | M3.1 issue list | 1.25 | No clipped text or unreachable controls on cook, recipe, scan and grocery screens at 1024×600; walkthrough passes at 1024×600 and 1280×720 |
| M3.5 | Docs, ADRs, journal | M3.1–M3.4 | 0.5 | README feature table accurate; tests and build pass |
| — | Contingency | | 2 | Pi environment and kiosk issues first. Only if M3.1–M3.4 finish within budget: up to 2 h for the real vision adapter behind an off-by-default flag, with fake-client tests (verify models, SDK, pricing and retention terms from official docs first) |

## Week 4 plan (v3, Mon Nov 30 – Sun Dec 6; 12 h including 1 h contingency)
Reassess actual Week 3 progress before starting; real AI recognition is completed before Dec 7 only if Week 4 is running ahead.

| # | Milestone | Depends on | Hours | Acceptance criteria |
|---|---|---|---:|---|
| M4.1 (added Nov 29) | **Real AI ingredient recognition (SKH-08 real adapter)** | API key (owner) | — | Claude adapter behind an off-by-default setting and a per-scan switch; seen vs unsure, no quantities/confidence; mocked-response tests incl. non-food, invalid answers and failures; one genuine scan through the touchscreen; evaluation log of correct / missed / false items (`docs/evaluation/ai-recognition-log.md`). **Status Nov 29: done.** Implemented and tested with mocked responses. Configured on the Pi with the owner's key. Genuine touchscreen scans were successful (water bottle and orange identified correctly; orange + banana tested, result not recorded). Further evaluation rows to add: mixed items, dim light, no food |
| M4.1a | Provider registry + seed provider (SKH-10a) | — | 2.5 | All endpoints read recipes through the registry; namespaced IDs with browser-storage migration; creator / publisher / provider attribution, unknown values `null`; existing tests and walkthrough pass. **Status Dec 3: done in code and deployed to the Pi** (ADR-040): backend 264 passed (Mac and Pi), walkthrough 47/47, storage and normalization checks passed. The Pi's saved data was backed up before the v3 migration, and the migration was verified against the backup. **Complete and physically verified Dec 3:** the owner's six touch checks passed on the Pi (source line, all four recipes open, creator / provider attribution, Continue cooking resumes at the saved step, My Kitchen and grocery data preserved, on-screen keyboard / scrolling / touch). Required for the Dec 7 showcase |
| M4.2 | Catalog + "can't check" (SKH-30) | — | 2 | ~30–50 catalog ingredients with aliases; unmapped ingredients never counted as missing; match % over checkable ingredients with counts shown. **Status Dec 3: done in code and deployed to the Pi** (ADR-038, ADR-039). Follow-ups added: frontend/backend name-lookup parity, handling for inventory saved before the catalog grew, and the optional basil demo line. Backend 249 passed on the Mac and the Pi; walkthrough 43/43. **Owner-verified by touch on the Pi, Dec 3 (all seven checks, including deduction → Undo). Done.** |
| M4.3 | TheMealDB provider (SKH-10b) | M4.1, M4.2, terms decision | 3 | Capped lookups, 3 s timeout, in-memory cache within terms, measures parsed or unknown with original text, no invented ratings/time/servings, per-source status, off by default on Render, synthetic fixtures. **Status Dec 3 (night): complete and physically verified** — enabled on the Pi (owner-approved, including showing TheMealDB's instructions); the owner's seven touch checks passed, including live discovery, attribution, offline fallback and touch use (ADR-041): 3 s per call, 6 s per request, ≤ 4 searches and ≤ 8 lookups, 6 h / 24 h in-memory cache, 60 s cool-down after a failure; 79 new tests with synthetic fixtures; off unless `SKH_RECIPE_SOURCES=themealdb`. Required for the Dec 7 showcase (owner decision, Dec 3) |
| M4.3b | Tiny Plates provider, permitted publishers only (SKH-10c) | M4.3, owner go (Dec 3) | 6–7 | /pantry through the registry; reviewed publisher allowlist with recorded licence; no images; attribution incl. licence and original link; exact dl/cl; unknown kept; timeouts, cache, free-plan quota; duplicates across providers; synthetic fixtures. **Status Dec 4: implemented and committed; deployed, then disabled for the showcase by the owner** (Spanish-only content; ADR-046). Code, tests and docs are kept; the kiosk QR links (ADR-045) stay for TheMealDB Stage 2 (labelled AI translation of the Spanish steps) designed, not started |
| M4.4 | Top 5 / 10 (SKH-29) | M4.2 | 1 | Deterministic order, "showing N of M" with filters, each reason maps to a rule, ratings unused. **Status Dec 3 (night): done and owner-approved; not yet on the Pi** (ADR-044) |
| M4.5 | Minimal skill guidance (SKH-28) | M4.1 | 1.5 | Beginner/Experienced; "before you start"; 6–8 owner-written hub tips beside unchanged creator text; safety notes at both levels; tips contain no amounts/times/temperatures (tested); prep checklist + source link when instructions can't be shown. **Status Dec 4: done on the Mac; tips approved; not on the Pi** (ADR-047) |
| M4.5b | Meal-type and cuisine filters (SKH-38) | M4.3, M4.4 | 5 | Owner-approved Dec 4; browse with an empty kitchen; lightweight TheMealDB requests; combined filters, ranking and offline tested. **Status Dec 4: done on the Mac; approved; not on the Pi** (ADR-048) |
| M4.5c | Gordon, minimal cooking assistant (SKH-39) | M4.5 | 7–8 | Owner: required before the showcase. **Status Dec 5: committed (`d24ecc8`); deployed to the Pi Dec 4 and checked in simulated mode; live AI test pending the owner's `SKH_ASSISTANT=on`** (ADR-049) |
| M4.5d | Split-screen "Cook from the original" (SKH-36) | M4.5c, labwc experiment | 8 | Owner: required before the showcase. **Status Dec 5: implemented on the Mac (ADR-050); not on the Pi; owner touch check of the temporary always-on-top rule pending** |
| M4.5e | Scan with phone (SKH-40) | M4.1 | 8 | Owner: active priority before the showcase (the Pi camera hardware failed Dec 5). **Status Dec 6: implemented on the Mac (ADR-052); not on the Pi; home Wi-Fi then hotspot test pending** |
| M4.6 | Offline rehearsal on the Pi + docs | All | 1 | Full journey works with Wi-Fi off |
| — | Contingency | | 1 | |
| — | Second-provider research (SKH-31) | — | 0 (unscheduled) | Only if M4.1–M4.6 finish under budget, and never from the contingency hour: Edamam (first) and Spoonacular rows in the provider research matrix; no code. Otherwise recorded as future work |

Scheduled total (before Nov 29): 11 h of milestones + 1 h contingency = 12 h. **Nov 29 change:** at the owner's request (the professor asked for an evaluation of real scans), real AI recognition was added as the first Week 4 milestone. The provider registry, formerly M4.1, is now M4.1a, and the rest keep their numbers. The owner is to re-assess what fits in the remaining hours. Real recognition needs internet, so the M4.6 offline rehearsal uses the labelled simulated mode.

**Dec 3 status (owner decisions):** no development took place Nov 30 – Dec 2, and work resumed on Dec 3 with M4.2. All original Week 4 milestones stay in scope. Later on Dec 3 the owner confirmed that the provider registry (M4.1a) and TheMealDB (M4.3) are **required** for the Dec 7 showcase, with Top 5 (M4.4), Beginner/Experienced guidance (M4.5) and the offline rehearsal (M4.6) also active priorities. Full scope review: Friday Dec 4 evening. If live TheMealDB isn't ready by the Dec 6 freeze, cut-order item 7 applies: the demo uses the sample recipes and doesn't claim multi-source discovery.

Week 5 (5 h) is reserved for the Dec 7 presentation and portfolio — no feature work.

## Week 4 close-out (Dec 6, 2026)
**State of the Raspberry Pi** (checked read-only, Dec 6). The Pi runs commit `b13dc72`: the 30-ingredient catalog, no recipe library, and the ADR-048 meal-type filters.
- **Running:** the backend service is active and the kiosk is running.
- **Settings:**
  - TheMealDB is on.
  - Gordon uses real AI (`claude-haiku-5-5`).
  - `SKH_SPLIT=on` and `SKH_PHONE_SCAN=on` are **temporary**, and so is the labwc always-on-top rule.

**Week 4 milestone status:**
- **Done and verified by touch on the Pi:**
  - M4.1 (real AI recognition), M4.1a (provider registry), M4.2 (catalog and "can't check"), M4.3 (TheMealDB);
  - M4.5d split-screen "Cook from the original", with the owner's five touch checks on Dec 6.
- **Deployed to the Pi, touch check not recorded:**
  - M4.4 Top 5 / Top 10;
  - M4.5 skill guidance;
  - M4.5b meal-type and cuisine filters.
- **Deployed and verified live, not by touch:**
  - M4.5c Gordon. AI mode, conversions and the refusal to estimate densities were checked over SSH (ADR-051).
- **Deployed, test pending:**
  - M4.5e Scan with phone. Port 8001 was checked to serve only the phone page and the upload, but the real-phone test on home Wi-Fi, and then on the hotspot, has not been done.
- **Not done:**
  - M4.6, the offline rehearsal on the Pi;
  - the second-provider research (SKH-31) was done only as a read-only assessment (Dec 6), with no provider rows filled in.
- **Disabled:** M4.3b Tiny Plates (owner decision, Dec 4).
- **Camera:** a hardware fault on both CAM ports (Dec 5). Choose a photo and Scan with phone are the alternatives.

**Recipe library (owner reprioritization, Dec 6), committed but Mac only, not on the Pi:**
- **SKH-37a** (ADR-054): TheMealDB's full catalog in SQLite behind a portable storage interface.
- **SKH-37b** (ADR-055): a 130-ingredient catalog, and candidate selection in matching's order.
- **SKH-37c** (ADR-056): separate meal, cuisine and dish filters, each tag with its source.

**Week 5 (owner, Dec 6):** recipe coverage comes before Gordon's voice and UI polish. The stretch goal is baking recipes through Wikibooks (CC BY-SA), plus a review of the baking websites the owner identified. Deploying the library to the Pi needs a backup and owner approval first.

## Hybrid recipe model (owner decision Dec 3, ADR-043) — after Stage 1 and M4.4–M4.6
- **Permitted recipes** keep full in-app display and guided cooking: the sample recipes, allowlisted publishers (docs/SOURCE_RIGHTS.md), and TheMealDB on its current basis.
- **Other publishers** become link-only:
  - title, source attribution and a link;
  - ingredient data used only internally for matching, where the provider's terms allow it;
  - no ingredient lists or steps shown;
  - no automatic expansion to Tiny Plates' 68 sites without reviewing each.
- **"Cook from the original"** (split screen): the creator's page in a separate browser window snapped to the right half; our app shows an AI cooking assistant on the left.
  - **Assistant scope:** cooking questions, substitutions, measurements and timers. Timers and unit conversion are deterministic, using `units.py`, with no mass↔volume guesses.
  - **The assistant never reads the website.**
  - **Fallback** for sites or devices where the window can't be placed: phone handoff (QR).
  - **Embedding** inside the page only where the site allows framing; never by proxying or stripping headers.
- **Sequence:**
  1. Tiny Plates Stage 1 review/deploy and M4.4–M4.6 first.
  2. A small, reversible labwc window experiment on the Pi (plan reviewed first, no settings changed yet).
  3. Assistant panel (timers, converter, chat).
  4. "Cook from the original" screen.
  5. Link-only discovery.
- **Showcase (Dec 7):** at most a labelled prototype, and only if the Pi experiment passes and the milestones are done. Otherwise the design and experiment results are presented as next steps.

## After the showcase: English-language recipe sources and a local recipe library (owner, Dec 4)
- **Providers:** evaluate alternative English-language recipe providers, such as Spoonacular, publishers with open licences, and publisher outreach. Check access, terms, attribution, caching and cost for each.
- **Imports:** evaluate imports only where the publisher's terms or a licence permit them. Never bypass access controls, robots rules or paywalls (CLAUDE.md rule 8, docs/SOURCE_RIGHTS.md).
- **Local library:** a lightweight local recipe store, SQLite first (ADR-012), for owned, openly licensed and permitted-cache recipes, with offline access on the Pi. Docker only if there's a practical reason to use it.
- **Inputs:** the provider registry (ADR-040), the source policy (ADR-042) and the hybrid model (ADR-043).

## Cut order if behind (v3)
1. Second-provider research → future work. 2. URL deduplication. 3. Top 10 option (keep top 5 / all). 4. Hub tips reduced to "before you start" + 3 tips. 5. Catalog breadth to ~30. 6. Non-blocking 1024×600 polish. 7. Live TheMealDB — ship the registry with sample recipes only and do **not** claim multi-source works.

Never cut: Pi deployment, the SKH-08 backend and its tests, upload as the camera fallback, the offline fallback, simulation/mock labels, the rehearsal.

## Week 1 status (recorded Nov 14, 2026)
| Planned | Target date | Actual status |
|---|---|---|
| Lock vision + budget, define P0/P1/P2, initial architecture | Thu Nov 12 | Done (v1). Scope revised to v2 on Nov 14 (ADR-007). |
| Initialize repository, CLAUDE.md, backend/frontend scaffold, tests | Fri Nov 13 | **Partial.** Scaffold, CLAUDE.md, and 5 backend tests exist (scaffold generated with ChatGPT on Nov 12 per journal). **Git repository not yet initialized**; no GitHub URL. *(Update Nov 25: the repository was created and published on GitHub during Week 2 — https://github.com/hsheik20/smart-kitchen-hub.)* |
| Simulated scan → recipe → cooking demo, screenshot, log blockers | Sat Nov 14 | **Partial.** Flow exists; backend tests (5 passed) and frontend build verified Nov 14. Not yet run/screenshotted in a browser by the owner. Inventory and grocery demo screens (SKH-19) not built. |
| Portfolio link update and submit | Sun Nov 15 11:59 PM | Not started. Needs GitHub URL. Week 6 quiz, reflection PDF, and learning-group minutes are separate class obligations. |

## Week 2 status (recorded Nov 22, 2026)
| Planned | Actual status |
|---|---|
| Pi camera photo (or labelled fallback) | **Partial.** Pi 5, touchscreen and Arducam IMX708 acquired and configured; camera ribbon-cable connectivity troubleshot; test image captured on the Pi. Not connected to the app; the labelled simulated scan remains the in-app path. |
| Upload validation, vision/mock adapter | Not started. |
| Confirm/edit UI with quantity entry | Done earlier (Week 1, simulated scan → verify amounts). |
| Structured seed recipes, full recipe view | Done earlier (Week 1). |
| Pi touchscreen kiosk (W4, SKH-17) | Hardware in hand; app not yet run on the Pi display. |

## Week 3 status (recorded Nov 29, 2026)
| Planned | Actual status |
|---|---|
| M3.0 Scope docs + ADR-030 | Done (Nov 25) — PROJECT_SCOPE v3, ROADMAP v3, BACKLOG v3, ADR-030–032 |
| M3.1 App deployed on the Pi (SKH-17) | **Done (Nov 25)**: one local process on 127.0.0.1 via a systemd user service; the app opens at login as a maximized window (ADR-033) and survives reboot. Owner touch tests passed for navigation, guided cooking, the grocery list and the on-screen keyboard. **Not yet confirmed by touch:** deduction review → Undo (covered by the automated walkthrough) |
| M3.2 SKH-08 scan backend + UI | **Done (Nov 25; owner-verified)** — upload with preview, signature/size validation in memory, labelled `MockVision` suggestions into the existing confirmation (ADR-035) |
| M3.3 SKH-07 camera capture | **Done (Nov 25; owner-verified Nov 29)** — Take photo via `rpicam-still` to stdout through the same scan path (ADR-036); readable close-up of a product label with minor glare |
| M3.4 Blocking 1024×600 fixes | **Done (Nov 25)**: two issues were found on the device. UI-01: finger swipes didn't scroll. UI-02: no on-screen keyboard. The fixes were touch mouse-emulation off, the keyboard turned on, nested scroll traps removed, a maximized window instead of full screen so the keyboard can show, and dialogs that fit above the keyboard (ADR-033) |
| M3.5 Docs, ADRs, journal | Done (Nov 29): ADR-033–036; README, BACKLOG, HARDWARE, ARCHITECTURE, device/README and the journal reconciled |
| Contingency: real vision adapter spike | **Not attempted.** Recognition is still the labelled mock |
| Unplanned additions | UX-03 grocery → My Kitchen on purchase (SKH-34, ADR-034), requested by the owner after device testing. Voice-hardware research recorded as SKH-33 (no purchase, no code) |

Week 3 hours are tracked in the course labor log. Week 4 should start with the v3 plan above (M4.1 registry first) after the owner reviews this status.

## Major dependency gates
- Hardware order: verify stock and delivered price; order early in Week 2 at the latest to allow troubleshooting.
- Camera smoke test before AI integration.
- User confirmation before matching or saving to inventory.
- Structured recipe schema (SKH-03) before full recipe view, quantity matching, or deductions.
- SQLite persistence (SKH-12) before deductions (SKH-14) and low stock (SKH-15). *(Superseded: both were built as stateless browser demos — ADR-017, ADR-025 — and SQLite is deferred past the demo, ADR-030.)*
- SKH-08 upload validation and the scan models before SKH-07 capture and before any real vision adapter.
- Provider registry (SKH-10a) and the "can't check" state (SKH-30) before TheMealDB (SKH-10b).
- Seed recipes and cooking guide working before provider complexity.
- Dec 6 working demo freeze before the Dec 7 presentation; stretch features only afterward if safe.

## Weekly retrospective prompts
What worked? What broke? What did Claude implement? What did I verify myself? What changed in scope? What happens next?
