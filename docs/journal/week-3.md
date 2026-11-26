# Week 3 learning log — November 23–29, 2026

## Plan and actual time
Record actual dates and hours; do not claim unperformed work. Plan: [ROADMAP v3](../ROADMAP.md) (12 h, including 2 h contingency).

| Date | Minutes | Work completed | AI assistance | Verification / blockers |
|---|---:|---|---|---|
| Nov 23–25 | TBD (owner to record) | Reviewed Week 3 options; refined the product direction (multi-source discovery with creator attribution, skill-adaptive guidance, real AI recognition as a core goal behind a mock). Decided: Pi deployment and camera pipeline first; SQLite deferred past the demo; real vision only as a conditional ≤2 h spike. | Claude Code and ChatGPT: planning critique and comparison | Decisions recorded in PROJECT_SCOPE v3, ROADMAP v3, BACKLOG v3, ADR-030 |
| Nov 25 | TBD (owner to record) | M3.0 docs (scope v3, roadmap v3, backlog v3, ADR-030–032). M3.1 code side: optional `SKH_STATIC_DIR` so the backend serves the built frontend (ADR-031), 7 new tests; systemd user service, kiosk launcher and setup steps in `device/`. | Claude Code: implementation and docs | Backend tests: 127 passed. Frontend build passed. Rehearsed on a Mac: one uvicorn process serving API + `frontend/dist`, full browser walkthrough passed. **Not yet run on the Pi.** |

## Still to do this week
- Run the `device/README.md` setup and first-run checklist on the Pi; record OS release, memory use and the 1024×600 issue list here.
- M3.2 SKH-08 scan upload + mock recognition; M3.3 SKH-07 camera capture; M3.4 blocking 1024×600 fixes.
- Only if M3.1–M3.4 finish within budget: real vision adapter spike (≤2 h, off by default, after checking official docs for models, SDK, pricing and retention).

## Evidence to capture
- Photo or video of the app running on the Pi touchscreen
- The 1024×600 issue list
- `free -h` with the kiosk open
