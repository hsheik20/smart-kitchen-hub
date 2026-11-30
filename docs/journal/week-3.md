# Week 3 learning log — November 23–29, 2026

## Development log
Dated record of verified work; do not claim unperformed work. Hours are tracked separately in the course labor log. Plan: [ROADMAP v3](../ROADMAP.md).

| Date | Work completed | AI assistance | Verification / blockers |
|---|---|---|---|
| Nov 23–25 | Reviewed Week 3 options; refined the product direction (multi-source discovery with creator attribution, skill-adaptive guidance, real AI recognition as a core goal behind a mock). Decided: Pi deployment and camera pipeline first; SQLite deferred past the demo; real vision only as a conditional ≤2 h spike. | Claude Code and ChatGPT: planning critique and comparison | Decisions recorded in PROJECT_SCOPE v3, ROADMAP v3, BACKLOG v3, ADR-030 |
| Nov 25 | M3.0 docs (scope v3, roadmap v3, backlog v3, ADR-030–032). M3.1 code side: optional `SKH_STATIC_DIR` so the backend serves the built frontend (ADR-031), 7 new tests; systemd user service, kiosk launcher and setup steps in `device/`. | Claude Code: implementation and docs | Backend tests: 127 passed. Frontend build passed. Rehearsed on a Mac: one uvicorn process serving API + `frontend/dist`, full browser walkthrough passed. **Not yet run on the Pi.** |
| Nov 25 | M3.1 deployed to the Pi over SSH/rsync (Raspberry Pi OS Trixie, Python 3.13.5): 127 tests pass on the Pi; user service active on 127.0.0.1:8000; kiosk autostart via `~/.config/labwc/autostart`. Owner touch test passed: touch accuracy, sidebar, 1024×600 layout, guided cooking, grocery add/purchase, kiosk reopens after reboot. Two issues found: **UI-01** finger swipe doesn't scroll; **UI-02** no on-screen keyboard. Cause (both): `rc.xml` touch set to `mouseEmulation="yes"` (written by Pi OS `autotouch`), and the on-screen keyboard was set to Always Off. Fix: emulation set to `no` (backup kept), squeekboard Autodetect. No app code change. | Claude Code: deployment, diagnosis over SSH | Memory with the kiosk open ~0.8 GiB used / 1.2 GiB available. UI-01/UI-02 fixes awaiting owner retest on the touchscreen; deductions + Undo not yet tested by touch (needed quantity entry). |
| Nov 25 | Owner retest: UI-01 swipe now works except over the recipe cards; UI-02 keyboard still missing. **UI-01 cause:** at ≤1100 px wide the page scrolls, but inner `.scroll-y` panels (recipe results, grocery lists) stayed scroll containers with `overscroll-behavior: contain`, swallowing swipes. Fix: those panels are `overflow: visible` at that width (CSS only). **UI-02 cause:** squeekboard did open (DBus `Visible=true`, confirmed with a screenshot), but labwc hides its layer while a window is full screen, so it was behind `--kiosk` Chromium. Fix (ADR-033): `kiosk.sh` opens a maximized `--app` window; labwc window rule removes the title bar; app scrolls the focused field into view when the keyboard shrinks the window; dialogs now shrink so Save stays above the keyboard. | Claude Code: diagnosis on the device via a temporary localhost-only Chromium debugging port (closed afterwards), fixes | Verified on the Pi with synthetic touch events and screenshots: swipe over recipe cards scrolls the page (0 → ~590 px), grocery lists no longer block scrolling; tapping a quantity field opens the keyboard with the field and Save visible in the 1024×364 area above it. Backend tests 127 passed; frontend build passed. **Awaiting owner retest by finger and after reboot.** Typing on squeekboard itself not yet verified. |
| Nov 25 | Owner retest passed: swipe scrolling (incl. recipe cards), on-screen keyboard, touch input, cooking, grocery add/purchase. **UX-03** (owner request): marking a grocery item purchased offers to add it to My Kitchen (prefilled, editable, skippable); merge rules moved to tested `POST /api/grocery/transfer` (ADR-034); moved items stay in Purchased with an "In My Kitchen" badge and can't be added twice. Deduction/Undo logic inspected, unchanged. | Claude Code: implementation, tests, deploy | Backend 144 passed (17 new, incl. transfer → cook → undo); frontend build passed; browser walkthrough all checks passed (deduction, undo, undo-conflict included). Deployed to the Pi: 144 passed on the Pi, service active on 127.0.0.1. Reboot persistence of the touch/keyboard config not yet verified (reboot needs owner's password). Awaiting owner device test. |
| Nov 25 | **M3.2 / SKH-08:** photo upload with preview on the Scan screen ("From a photo"); `POST /api/scans` validates by file signature and size, in memory only (ADR-035); deterministic `MockVision` suggestions clearly labelled simulated, flowing into the existing Selected → Verify amounts → Save flow; suggestions removable, typed additions, unmapped labels kept. Voice hardware options recorded in BACKLOG SKH-33 (research only). | Claude Code: implementation, tests, deploy | Backend 164 passed (20 new scan tests incl. no-disk check); walkthrough 35 checks passed incl. photo flow at 1024×564 kiosk; build passed. On the Pi: 164 passed; real Arducam JPEG (`~/test.jpg`) accepted → labelled simulated suggestions; fake .jpg → 415; GTK file chooser opens maximized. Pi reboot at 21:31 confirmed touch/keyboard/window config persists. Awaiting owner touchscreen test. |
| Nov 25 | **M3.3 / SKH-07:** Take photo on the Scan screen captures with the Arducam IMX708 via `rpicam-still` to stdout (no file), through the same scan path as uploads (ADR-036); one capture at a time; clear errors for missing/disconnected camera, timeout, busy; upload kept as fallback. Owner verified M3.2 on the touchscreen. | Claude Code: implementation, tests, deploy | Backend 183 passed (19 new camera tests with fake cameras/commands); walkthrough 36 passed; build passed. On the Pi: 183 passed; real captures 1536×864 JPEG ~87 KB in ~1.8 s → labelled simulated suggestions; overlapping request → 409; no image files left; kiosk screenshot confirmed preview + labels. Awaiting owner touchscreen test. Recognition still simulated. |
| Nov 26–29 | Owner touchscreen verification: grocery → My Kitchen (UX-03) reported working on the device; M3.2 (photo selection, simulated suggestions, scrolling, correction); M3.3: a close-up of a Kirkland water bottle captured through the app was clear. Brand, description and volume were readable, with minor glare; the owner chose to keep the current autofocus settings. Nov 29: final Week 3 audit, with the README, ROADMAP, BACKLOG, HARDWARE, ARCHITECTURE and device/README reconciled with the actual state. | Claude Code: audit, documentation, verification runs | Nov 29: backend 183 passed, frontend build passed, walkthrough 36/36 (no console errors). Pi after its Nov 29 reboot: app opened at login (maximized), keyboard service running, camera ready, 183 tests passed, real capture through the app in 1.9 s with no files left; deployed files match the local tree. |

## Week 3 outcome (Nov 29)
**Completed and verified on the device:**
- **M3.1 Pi deployment:** one local process on 127.0.0.1, started by a systemd user service; the app opens at login.
- **M3.2 Photo upload:** validated in memory, with labelled simulated suggestions.
- **M3.3 Camera capture:** real Arducam captures in the app through the same scan path.
- **M3.4 Touchscreen fixes:** swipe scrolling, the on-screen keyboard, layout at 1024×600.
- **UX-03 Grocery → My Kitchen:** offered when an item is ticked as purchased.

Backend tests went from 120 (last recorded Nov 15) to 183.

**Not done / limitations:**
- **Recognition:** still simulated. The conditional real-vision spike was not attempted.
- **Not tested by hand:** deduction review → Undo on the touchscreen.
- **Not built:** the camera mount, Pi screenshots or video for the portfolio, audio hardware.
- **Planned for Week 4 or later:** external recipe providers (Week 4), "Hey Kitchen" voice (backlog), SQLite (after the demo).

## Reflection (based on what happened this week)
- **Device testing changed the work.** Several problems existed only on the real device: swipes that wouldn't scroll, the keyboard hidden behind a full-screen window, and scroll areas that trapped swipes at 1024 px. None of them showed up in headless-browser checks at 1280×720. Testing on the device early made M3.4 possible within the week.
- **The causes were mostly OS settings, not app code.** Touch mouse-emulation, a keyboard setting of "Always Off", and labwc's full-screen behaviour were the main culprits. Reading the actual configuration first kept the fixes small and reversible (backups of `rc.xml` were kept).
- **Building one scan path paid off.** Upload (M3.2) and camera (M3.3) share validation and recognition, so the camera milestone only had to add capture. A real AI provider can be added the same way.
- **Labels and limits stayed honest.** Every place that shows suggestions says they are simulated, and the docs keep AI recognition, external recipes and voice as planned.
- **AI assistance:** Claude Code did the implementation, on-device diagnosis over SSH and the documentation. The owner did the physical touch testing, the reboots and the camera checks, and made the design decisions (UX-03, keeping the autofocus settings, mounting the camera above the screen).

## Carried into Week 4
- Confirm deduction review → Undo by touch on the Pi.
- Capture photo/video evidence of the device for the portfolio.
- Week 4 plan (ROADMAP v3): M4.1 provider registry → M4.2 catalog + "can't check" → M4.3 TheMealDB → M4.4 top 5/10 → M4.5 guidance → M4.6 offline rehearsal on the Pi.
- Real AI recognition only if Week 4 runs ahead (ADR-030); otherwise the labelled mock is used on Dec 7.

## Evidence
- **In the repo:** test results (above), ADR-033–036, the [device/README.md](../../device/README.md) checklist, and the hardware findings in [HARDWARE.md](../HARDWARE.md).
- **On the device (verified over SSH, not committed):** walkthrough screenshots and the Pi screenshots taken during diagnosis were temporary and have been deleted.
- **Still to capture (owner):**
  - a photo or video of the app running on the touchscreen;
  - optionally, a screenshot of a camera capture with the simulated labels.
