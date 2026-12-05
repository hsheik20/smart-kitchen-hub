# Recipe source rights

What lets Smart Kitchen Hub display each recipe source, and the risks that remain. Reviewed Dec 3, 2026. This is a record of the terms that were read, not legal advice. Related decisions: ADR-040 (registry), ADR-041 (TheMealDB), ADR-042 (Tiny Plates and source policy).

## Principle (owner decision, Dec 3)
- An aggregator's terms (Tiny Plates, TheMealDB) cover the aggregator's own service. They don't prove that the **original publisher** allowed reuse.
- A recipe from an aggregator is therefore displayed in full only if its original publisher appears on a reviewed **allowlist**, with recorded evidence:
  - the licence or permission;
  - its conditions;
  - the attribution it requires;
  - the date it was verified.
- Unknown publishers are not shown. Known-prohibited publishers are recorded as blocked.
- Third-party images are never displayed.
- Nothing from a third party is stored permanently. Caches are in memory, within each provider's terms.

The allowlist is `backend/app/providers/source_policy.json`. It is loaded and checked by `source_policy.py`: an allow record without a licence, evidence, date and attribution is rejected at startup. The operator can point `SKH_SOURCE_POLICY` at another reviewed file.

## Providers

| Provider | Basis for display | Images | Storage | Status |
|---|---|---|---|---|
| Sample recipes (`seed`) | Written for this project | — | In the repository | Shown |
| TheMealDB | TheMealDB terms (ADR-041); steps hidden when the original publisher is blocked (option 2, Dec 3): "You can scrape, copy and modify any content returned from the API, as long as you use the official end points." Test key for "development … or educational use" | Not used | In memory: 6 h for searches, 24 h for recipes | Shown; blocked publishers are link-only; **not yet allowlisted per publisher** (see below) |
| Tiny Plates | Tiny Plates terms: "You can display, translate and adapt the recipes you get from the API". **Plus** the publisher allowlist below | Never ("Images … belong to their publishers") | In memory: 24 h for searches, 3 days for recipes ("Please don't keep cached recipes forever") | Shown only for allowlisted publishers |

## Publisher allowlist and blocklist (Dec 3)

| Domain | Status | Evidence |
|---|---|---|
| directoalpaladar.com | **Allow** under **CC BY-NC 3.0 ES**. Condition 1: non-commercial only ("su publicación en cualquier página que muestre publicidad o que sirva de soporte a otra actividad como la venta de bienes y servicios" counts as commercial). Condition 2: attribution to the author with a direct, followable link (no `nofollow`) to the original page. "Salvo algunas fotos y vídeos" (except some photos and videos): images are excluded | Webedia's terms, linked from the site footer: https://weblogs.webedia.es/condiciones-uso.html — "Nuestras publicaciones utilizan una licencia Creative Commons que permite el uso de sus contenidos con fines no comerciales, exigiendo sólo la atribución al autor." Individual recipe pages were not fetched; the site-wide licence is applied to URLs on this exact domain |
| recipetineats.com | Block | "I never give permission to use my photos + ingredients + directions." |
| skinnytaste.com | Block | "Please do not reproduce any text or photographs without my prior written consent." |
| pinchofyum.com | Block | Content "should not be reused or republished without express written permission." |
| emmikochteinfach.de | Block | Impressum: content may only be distributed with written consent |
| thewoksoflife.com | Block | All rights reserved; no reuse permission found |
| kingarthurbaking.com | Block | Terms reserve all rights and prohibit scraping |
| onceuponachef.com, arla.se | Not shown (unknown) | No statement found |
| minimalistbaker.com, ica.se, cuisine.journaldesfemmes.fr, cuisineaz.com, marmiton.org | Not shown (unknown) | Terms couldn't be read (blocked or refused) |

**How we meet the Directo al Paladar conditions** (kiosk attribution through a QR code, ADR-045):
- the hub shows no advertising and sells nothing;
- every recipe shows its creator, publisher and licence, plus a direct link to the original page: a real link in a browser, and on the kiosk a QR code of the exact address, opened on the user's phone (ADR-045).

**Not compatible with these conditions:** showing these recipes on any page with ads or sales, such as a future commercial deployment.

## TheMealDB: current assumptions and risks
- **Assumption.** TheMealDB's terms allow copying API content. Its terms also tell contributors not to submit third-party content without the owner's permission. We currently rely on TheMealDB for that.
- **Risk.** Many TheMealDB meals name an original source (`strSource`), for example bbcgoodfood.com. Some reproduce a publisher's ingredients and steps. Under the allowlist principle, those publishers haven't been reviewed: BBC Good Food's terms couldn't be read, and none is on the allowlist.
- **Impact of applying the allowlist to TheMealDB today.**
  - Meals whose `strSource` names an unreviewed publisher would lose full display. That is most meals that have a source.
  - Meals with no `strSource` would have no identified publisher to check.
  - TheMealDB is a large part of the verified M4.3 demo.
- **Decision (owner, Dec 3): option 2.** Meals whose `strSource` is on the blocklist become link-only: no steps are shown, and the listing, ingredients and matching are unchanged. The broader allowlist (option 3) will be revisited after the showcase.
- **Options considered:**
  1. Keep TheMealDB on its provider-terms basis for the local, non-commercial showcase, and document it (current state).
  2. Hide steps for meals whose `strSource` domain is on the **blocklist** (none of the blocked domains is known to appear yet).
  3. Apply the full allowlist to TheMealDB after the showcase, together with publisher outreach.

## Before any public deployment
- Keep both providers off on public deployments (`SKH_RECIPE_SOURCES` unset, as on Render) until the allowlist covers every displayed publisher.
- Re-verify each allow record (terms change); record the new date.
- Add publishers only from their own published terms or written permission, kept with the record.
- Honour takedown requests. Tiny Plates removes sites on request, and our caches expire within days.
