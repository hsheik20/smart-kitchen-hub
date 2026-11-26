# Product scope and success criteria — v3 (Nov 25, 2026)

v3 refines the product direction and delivery plan (ADR-030). It supersedes v2 (Nov 14), which superseded v1 (Nov 12). The five product areas are unchanged.

## Vision
Smart Kitchen Hub is a Raspberry Pi–powered cooking assistant. It discovers recipes from multiple authorized external sources, preserves attribution to the original creators, recommends recipes based on the user's ingredients and preferences with transparent reasons, and helps the user cook them through skill-appropriate guidance. Camera-based ingredient recognition, inventory, and a grocery list support that loop.

**Discover recipes from real creators. Learn to cook them your way.** The hub does not compete on database size and does not generate recipes.

## Problem
Home cooks juggle what they have, what recipes need, what they are missing, and instructions spread across screens. Recipe discovery is fragmented and pantry knowledge lives in their head.

## Key user story
A home cook has chicken, zucchini, rice, and sweet potato. They scan the ingredients, correct any wrong prediction, and enter "about 500 g" of chicken while skipping quantities for the rest. They ask for two servings under 45 minutes, see ranked recipes with missing ingredients, add the missing garlic to the grocery list, read the full recipe, cook in step-by-step mode, and on completion confirm a proposed deduction of the chicken they used — with the option to undo.

## Product areas and requirements

### 1. Ingredient scanning
- Capture ingredients with the Raspberry Pi camera, or upload a photo when no camera is available.
- Real AI ingredient recognition is a core product goal. Until it is configured, tested and consented to, a clearly labelled **mock** recognizer is temporary scaffolding, never presented as recognition. Real recognition stays disabled by default. **The Dec 7 demonstration may use the labelled mock if real recognition is not finished and tested by then.** That would not change the goal: real recognition remains the intended finished feature.
- Recognized labels that are not in the ingredient catalog are kept and marked **unmapped**, never discarded. Recognition never supplies quantities or confidence scores.
- Photos are processed in memory and not stored. Sending a photo to an external AI service requires explicit user consent.
- User confirms, removes, renames, or adds ingredients; nothing is saved or matched unconfirmed.
- After confirmation, the user may enter an **exact** quantity, an **estimated** quantity, or **skip** (unknown).
- Availability ("I have it") is stored separately from quantity and its accuracy.

### 2. Recipe discovery
- Multi-source by design: original sample recipes plus external providers behind one provider registry. TheMealDB is the first external provider (pending terms review), not the only intended source.
- Sources are accessed only through an API, a licence, or written permission. Creator platforms and publishers (e.g. Allrecipes, Serious Eats, Food52, Cookpad, Feedfeed, Foodgawker, individual blogs) and other APIs (Edamam, Spoonacular) are **research candidates**; none is integrated until its access, terms, attribution, caching and cost are verified.
- Attribution distinguishes the original **creator**, the **publisher**, and the API **provider**. Unknown values stay unknown; a source link does not by itself authorize reproducing a recipe.
- Ingredients the hub can't map to its catalog are shown as **can't check**, separately from genuinely missing ingredients.
- The user can narrow results to a top 5 or top 10 with a deterministic, explained order.
- Recommendations consider available ingredients, missing ingredients, cooking time, serving size, and preferences; ranking is deterministic and explained.
- Show source attribution. Show ratings/review counts only when the provider supplies verified values; otherwise "unavailable". Never reproduce restricted instructions — link to the source instead.

### 3. Recipe viewing and cooking
- Full recipe view: ingredients with quantities, directions, notes, substitutions, and relevant safety cautions (e.g. internal temperatures).
- Separate guided cooking mode with touch-friendly step navigation.
- Both views render the same structured recipe record.
- Skill-adaptive guidance (Beginner / Experienced) is hub content shown **beside** the creator's text: a "before you start" overview and labelled hub tips. It never rewrites, splits, or alters creator instructions, and never adds amounts, times or temperatures. Safety notes are shown at every skill level.
- Recipes whose instructions may not be displayed get a prep checklist and a link to the source instead of guided steps.
- Recipe-specific step timers are an enhancement.

### 4. Kitchen inventory
- Save confirmed scanned (or manually added) ingredients.
- Quantities are exact, estimated, or unknown, with structured amount + unit.
- Compare known quantities against recipe requirements (enough / not enough / can't tell).
- On recipe completion, propose deductions from the recipe's required quantities (scaled by servings when both are known). The user reviews and confirms; the deduction can be undone.
- Never deduct across incompatible units or invent unknown quantities — such lines are skipped and shown as skipped.
- Indicate items running low against a user-set threshold.

### 5. Grocery list
- Add a recipe's missing ingredients (and, optionally, shortfalls) to the list.
- Add manual items, optional quantities, and mark items purchased.
- Grocery items are separate from owned inventory.
- Later (P2): synchronized access from a phone.

## Priorities

### P0 — must work end to end by Dec 7
- Scan → confirm → match → full recipe view → guided cooking, with simulated scanning allowed before hardware
- Ingredient confirmation/editing UI
- Structured recipe schema with provenance, used by both recipe views
- Deterministic matching with missing-ingredient list and explained ranking; time filter
- Pi camera capture integrated with the backend, with validated image upload and a labelled mock recognizer as the fallback
- The app running on the Raspberry Pi touchscreen (1024×600)
- Automated API/matching tests, README setup, weekly logs

### P1 — target for the final demo; may be partial if clearly labelled
- Recipe provider registry with one live external provider (TheMealDB) and creator / publisher / provider attribution
- Expanded ingredient catalog and a separate "can't check" (unmapped) ingredient state
- Explainable top 5 / top 10 recommendations
- Minimal skill-adaptive guidance (Beginner / Experienced) for recipes whose instructions may be displayed
- Real vision AI adapter (a core product goal; disabled by default; enabled only after configuration, consent and testing). If it is not ready, Dec 7 uses the labelled mock
- Grocery list (recipe-missing + manual items, purchased status) — built as browser demo data
- Recipe-completion deductions with confirmation and undo; low-stock indicators — built as browser demo data
- Error/retry states

### Deferred past the Dec 7 demo
SQLite persistence (ADR-030; the browser demo data persists on the single Pi), a second external provider, advanced deduplication, review aggregation, AI-generated guidance, excluded-ingredient preferences, step timers, decorative animations, meal planning, cooking journals.

### P2 — only if time remains
Voice controls, personalization/preference memory, additional providers and permitted creator sources, advanced substitutions, optional hardware sensors (e.g. scale), multi-device/phone synchronization, rating-aware ranking (provider-verified ratings only).

## Week 1 demo criteria (Nov 15)
- All five product areas are visible in the UI.
- Anything not backed by real functionality (scanning, inventory, grocery list) is labelled **SIMULATION / DEMO DATA** on screen.
- Recipe matching and guided cooking run against the real backend.

## Final demonstration criteria (Dec 7)
1. The app runs on the Raspberry Pi touchscreen. The Pi captures a real photo, OR the demo transparently falls back to a labelled upload.
2. Recognition returns structured candidates (real AI if enabled and tested; otherwise the labelled mock); the user edits/confirms them and can enter exact/estimated/no quantity. No prediction is treated as fact.
3. At least 3 seed or provider recipes ranked with matched / missing / can't-check ingredients, time when known, and creator / publisher / provider attribution; top 5 with reasons.
4. Time filter enforced; servings used for scaling only where quantities are known (otherwise informational).
5. At least one owned/authorized recipe shown in both full view and guided cooking mode from the same record, at Beginner and Experienced levels.
6. P1 shown where ready (labelled if partial): an external provider's recipes; missing items added to grocery list; deduction preview → confirm → undo; low-stock indicator.
7. The demo still works with no network (sample recipes, upload or capture with mock recognition).
8. A reviewer can reproduce the demo from README; limitations recorded.

## Explicit non-goals
- Scraping arbitrary recipe websites; importing from creator sites without permission; treating link aggregators as recipe sources
- Generating recipes, or rewriting creator instructions without permission to adapt them
- Inferring difficulty, ratings, reviews, creator names or cooking times that a source does not provide
- Automatic food safety, freshness, or expiry determination from photos
- Exact (or estimated) quantity detection from images — quantities come from the user
- Store inventory/price lookups, online ordering, or payments (the grocery list is a personal checklist)
- Mass↔volume unit conversion using density guesses
- Robotics, DIY battery or power electronics
- Hosting third-party full instructions without permission

## Product quality rules
- Never present an AI detection as certain before confirmation
- Never manufacture reviews, ratings, quantities, nutrition, or cooking times; missing stays `null`
- Inventory changes only after user confirmation, and deductions are undoable. Until SQLite (deferred past the Dec 7 demo, ADR-030), inventory lives in browser demo storage and only the latest deduction batch is kept, as the undo record. There is no server-side change history yet. A full append-only transaction log of every inventory change (ADR-010) arrives with SQLite (SKH-12)
- Sources and instruction permissions tracked per recipe
- Missing ingredients explicit; ranking documented
- Demo mode works offline with seed recipes (after installation)
- Simulated features labelled in the UI
- Basic security/privacy and error handling

## Constraints
Solo student; roughly 40–60 hours total over 5 weeks (plan: 50). Demo Dec 7, final Dec 13. Hardware ceiling ~US$250. Spending approval and purchase remain the student's choice. The expanded scope makes P1 the cut line: P0 must be stable before P1 work begins. Working demo freeze: Dec 6 (effective feature deadline Dec 5).
