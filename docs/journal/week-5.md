# Week 5 learning log — December 7 – 13, 2026

## Development log
A dated record of verified work only; nothing unperformed is claimed. Hours are tracked separately in the course labor log. Owner priorities for Week 5 (Dec 6–9):
1. Deploy the recipe library to the Pi.
2. Baking recipes.
3. Gordon's phone-based audio companion.

Final submission: Dec 13.

| Date | Work completed | AI assistance | Verification / blockers |
|---|---|---|---|
| Dec 9 (state check) | Read-only check before deploying. GitHub `main` = local = `5227915`. The Pi's code is identical to `b13dc72` (file-by-file dry run). Service healthy; Gordon AI available; phone scanning on (port 8001 only); main backend on 127.0.0.1 only. **Found:** split screen was off after a reboot, because the backend (22:10:41) started before the desktop (22:10:46) and looked for it only at startup. | Claude Code: read-only SSH checks, diagnosis | Nothing was changed on the Pi. |
| Dec 9 (split fix) | **ADR-057 (owner-approved, option A):** the backend now looks for the desktop whenever split screen is checked or opened. 3 regression tests. | Claude Code: fix, tests | Backend 904 passed (Gordon's 39 included). The 3 new tests fail on the old code. Build, normalization, storage and QR checks passed. Walkthrough: the Mac was heavily loaded (load average ~10, a VM running), so normal runs were flaky at fixed pauses; a copy with every pause stretched 2.5× (not committed) passed 71 of 72. The one failure was caused by the longer pause outlasting the 4.5-s toast. The walkthrough replaces the side-window API in its browser, so this backend change can't affect it. |
| Dec 9 (deploy, test fix) | On the Pi, one test failed: `test_live_browse_queries_at_most_six_countries_per_cuisine` (added Dec 6) assumed an order for live country queries, but they run in parallel threads. Fixed the test to compare which countries are asked, not their order. Test-only change; app code unchanged. | Claude Code: diagnosis, fix | Mac: 904 passed; the test passed 3 times in a row. |
