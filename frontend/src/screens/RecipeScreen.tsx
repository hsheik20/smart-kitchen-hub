// Full recipe view: structured data from GET /api/recipes/{id}/full plus kitchen checks.
import { useEffect, useState } from 'react'
import { tagLabel } from '../discovery'
import { api } from '../api'
import { isKiosk } from '../kiosk'
import { SourceQrSheet } from '../components/SourceQrSheet'
import { AskGordon } from '../components/AskGordon'
import { Icon } from '../components/Icon'
import { Badge, Banner, ErrorState, Loading, SampleBadge } from '../components/ui'
import { minutesLabel } from '../format'
import { groceryFromMatch } from '../grocery'
import { useAddToGrocery, useGuidance, useMatches, useRecipe } from '../hooks'
import { href, navigate } from '../router'
import { useStore } from '../state'
import { CheckBadge, HubTip, LevelSwitch, checksFor, isScaled, shownAmount } from './recipeParts'

export function RecipeScreen({ id }: { id: string }) {
  const { prefs, notify, setPrefs } = useStore()
  const level = prefs.skillLevel ?? 'beginner'
  const guidance = useGuidance(id, level)
  const [qrUrl, setQrUrl] = useState<string | null>(null)   // kiosk: source shown as a QR code (ADR-045)
  const addToGrocery = useAddToGrocery()
  const recipe = useRecipe(id)
  const matches = useMatches({ applyTimeFilter: false })
  // Split-screen cooking (ADR-050): only on the kiosk, and only when this device has it turned on.
  const [splitReady, setSplitReady] = useState(false)
  const [opening, setOpening] = useState(false)
  useEffect(() => {
    if (!isKiosk()) return
    api.sideWindow().then((s) => setSplitReady(s.enabled)).catch(() => setSplitReady(false))
  }, [])
  const cookFromOriginal = async () => {
    setOpening(true)
    try {
      await api.sideWindowOpen(id)
      navigate({ name: 'original', id })
    } catch (e) {
      notify(e instanceof Error ? e.message : 'The website couldn’t be opened.')
      setOpening(false)
    }
  }

  if (recipe.loading && !recipe.data) return <div className="screen-body"><Loading label="Loading recipe…" /></div>
  if (recipe.error || !recipe.data) {
    return (
      <div className="screen-body">
        <a className="btn btn-ghost back-link" href={href({ name: 'recipes' })}><Icon name="left" size={20} /> Recipes</a>
        <ErrorState message={recipe.error ?? 'Recipe not found'} onRetry={recipe.reload} />
      </div>
    )
  }

  const r = recipe.data
  const match = matches.data?.matches.find((m) => m.recipe_id === r.id)
  const checks = checksFor(r, match)
  const scaled = isScaled(match)
  const canShowSteps = r.source.instruction_display_allowed && r.steps.length > 0
  const originalUrl = r.source.is_sample_data ? null : (r.source.original_url ?? r.source.url)
  const splitButton = splitReady && originalUrl ? (
    <button type="button" className={`btn ${canShowSteps ? 'btn-secondary' : 'btn-primary btn-lg'}`} onClick={cookFromOriginal} disabled={opening}>
      <Icon name="book" size={22} /> {opening ? 'Opening…' : r.source.provider === 'themealdb' ? 'Cook with TheMealDB page' : 'Cook from the original'}
    </button>
  ) : null

  return (
    <div className="screen-body recipe-view fit">
      <div className="recipe-head">
        <a className="btn btn-ghost back-link" href={href({ name: 'recipes' })}><Icon name="left" size={20} /> Recipes</a>
        <div className="recipe-title">
          <h1>{r.title}</h1>
          <p className="meta">
            <span><Icon name="clock" size={18} /> {minutesLabel(r.total_minutes)}{r.prep_minutes !== null && r.cook_minutes !== null ? ` (prep ${r.prep_minutes} · cook ${r.cook_minutes})` : ''}</span>
            <span><Icon name="users" size={18} /> Serves {r.servings ?? '?'}</span>
            {r.source.is_sample_data && <SampleBadge />}
            {(r.special_equipment?.length ?? 0) > 0 && <Badge tone="warn" icon="alert">Needs {r.special_equipment!.join(', ')}</Badge>}
            <span className="muted">{r.rating ? `Rated ${r.rating.value}/${r.rating.scale_max} (${r.rating.provider})` : 'No ratings available'}</span>
          </p>
        </div>
        {/* Dec 15: actions grouped under the recipe information, the main one first. */}
        <div className="recipe-actions" role="group" aria-label="Cook this recipe">
          {canShowSteps && (
            <a className="btn btn-primary btn-lg" href={href({ name: 'cook', id: r.id, step: 1 })}>
              <Icon name="chef" size={24} /> Start guided cooking
            </a>
          )}
          {splitButton}
          <AskGordon recipeId={r.id} />
        </div>
      </div>

      <div className="recipe-columns">
        <section className="panel ingredients-panel" aria-labelledby="ing-h">
          <div className="panel-head">
            <h2 id="ing-h">Ingredients</h2>
            {match && groceryFromMatch(match).length > 0 && (
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => addToGrocery(groceryFromMatch(match)).catch((e: Error) => notify(e.message))}>
                <Icon name="cart" size={18} /> Add {groceryFromMatch(match).length} missing to grocery list
              </button>
            )}
            {scaled
              ? <Badge tone="sage">Scaled for {prefs.servings} (×{match!.scale_factor})</Badge>
              : <span className="muted">As written</span>}
          </div>
          {matches.error && <p className="hint">Kitchen check unavailable: {matches.error}</p>}
          <ul className="ing-list">
            {r.ingredients.map((ing, i) => (
              <li key={i}>
                <div className="ing-line">
                  <span className="ing-qty">{shownAmount(ing.quantity, checks[i], scaled)}</span>
                  <span className="ing-label">
                    {ing.display_name}{ing.preparation && <span className="muted">, {ing.preparation}</span>}
                    {ing.optional && <Badge tone="neutral">optional</Badge>}
                  </span>
                  <CheckBadge check={checks[i]} />
                </div>
                {scaled && ing.quantity.amount !== null && ing.quantity.display_text && <small className="muted as-written">Recipe says {ing.quantity.display_text}</small>}
                {ing.original_text && ing.original_text !== ing.display_name && <small className="muted as-written" lang={r.language ?? undefined}>Original: {ing.original_text}</small>}
                {ing.substitutions.map((s) => (
                  <p key={s.replacement} className="sub"><Icon name="swap" size={16} />Swap: <strong>{s.replacement}</strong>{s.note && ` — ${s.note}`}</p>
                ))}
              </li>
            ))}
          </ul>
        </section>

        <section className="panel directions-panel" aria-labelledby="dir-h">
          <div className="dir-head">
            <h2 id="dir-h">Directions</h2>
            <LevelSwitch level={level} onChange={(skillLevel) => setPrefs({ skillLevel })} />
          </div>
          {guidance.data && (
            <div className="callout before-start">
              <h3><Icon name="flag" size={20} /> Before you start</h3>
              <ul>{guidance.data.before_you_start.map((s) => <li key={s}>{s}</li>)}</ul>
              {guidance.data.tips.filter((t) => t.step_number === null).map((t) => <HubTip key={t.id} tip={t} />)}
              <p className="muted hub-note">{guidance.data.hub_content_note}</p>
            </div>
          )}
          {r.language && r.language !== 'en' && (
            <p className="hint original-language">Steps are shown as published, in {languageName(r.language)}. Ingredient names are shown in English as Tiny Plates normalizes them; the original lines are kept under each one.</p>
          )}
          {canShowSteps ? (
            <ol className="step-list">
              {r.steps.map((s) => (
                <li key={s.number}>
                  <span className="step-num">{s.number}</span>
                  <div>
                    <p>{s.text}</p>
                    {s.safety_note && <p className="safety-inline"><Icon name="shield" size={16} /> {s.safety_note}</p>}
                    {guidance.data?.tips.filter((t) => t.step_number === s.number).map((t) => <HubTip key={t.id} tip={t} />)}
                  </div>
                </li>
              ))}
            </ol>
          ) : (
            <Banner tone="info" title="Directions not shown in the app">
              The source doesn't permit displaying its instructions here.{(r.source.original_url ?? r.source.url) && <> Original recipe: <SourceLink url={(r.source.original_url ?? r.source.url)!} onQr={setQrUrl} />.</>}
            </Banner>
          )}

          {r.safety_cautions.length > 0 && (
            <div className="callout callout-safety">
              <h3><Icon name="shield" size={20} /> Food safety</h3>
              <ul>{r.safety_cautions.map((c) => <li key={c}>{c}</li>)}</ul>
            </div>
          )}
          {r.notes.length > 0 && (
            <div className="callout">
              <h3><Icon name="flag" size={20} /> Notes</h3>
              <ul>{r.notes.map((n) => <li key={n}>{n}</li>)}</ul>
            </div>
          )}
          <div className="source">
            {/* Creator, publisher and provider are separate roles; unknown ones are left out, never guessed (ADR-040). */}
            <dl className="attribution">
              {r.source.creator && <><dt>Creator</dt><dd>{r.source.creator}</dd></>}
              {r.source.publisher && <><dt>Publisher</dt><dd>{r.source.publisher}</dd></>}
              <dt>Provider</dt><dd>{r.source.name}{r.source.url && !r.source.is_sample_data && <> · <SourceLink url={r.source.url} /></>}</dd>
              {r.source.original_url && <><dt>Original</dt><dd><SourceLink url={r.source.original_url} onQr={setQrUrl} /></dd></>}
              {r.source.license && <><dt>Licence</dt><dd>{r.source.license_url ? <SourceLink url={r.source.license_url} label={r.source.license} /> : r.source.license}</dd></>}
            </dl>
            {r.source.license_note && <p className="muted">{r.source.license_note}</p>}
            {(r.classifications?.length ?? 0) > 0 && (
              <p className="recipe-tags hint">
                {/* Every tag says where it came from (ADR-056); unknown meal, cuisine or dish is simply not listed. */}
                <strong>Listed under:</strong>{' '}
                {r.classifications!.map((t, i) => (
                  <span key={`${t.facet}:${t.value}`}>{i > 0 && ' · '}{tagLabel(t.facet, t.value)} <span className="tag-basis">({t.detail || (t.basis === 'provider' ? 'recipe source' : 'rule')})</span></span>
                ))}
              </p>
            )}
          </div>
        </section>
      </div>
      {qrUrl && <SourceQrSheet url={qrUrl} source={r.source} onClose={() => setQrUrl(null)} />}
    </div>
  )
}

const LANGUAGES: Record<string, string> = { es: 'Spanish', en: 'English', fr: 'French', de: 'German', sv: 'Swedish' }
const languageName = (code: string) => LANGUAGES[code] ?? code

/** External link. On the kiosk it is shown as text: the app window has no address bar or back
 *  button, so opening another site there would strand the user (M4.3). The original recipe also gets
 *  a "Scan to open on your phone" button that shows its exact address as a QR code (ADR-045). In a
 *  normal browser it is a real link. */
function SourceLink({ url, label, onQr }: { url: string; label?: string; onQr?: (url: string) => void }) {
  let text = label ?? url
  try {
    const u = new URL(url)
    if (!label) text = (u.hostname.replace(/^www\./, '') + (u.pathname === '/' ? '' : u.pathname)).slice(0, 60)
  } catch { /* keep the raw text */ }
  if (isKiosk()) {
    return (
      <span className="link-text" title={url}>
        {text}{label ? ` (${url})` : ''}
        {onQr && (
          <button type="button" className="btn btn-secondary btn-sm qr-open" onClick={() => onQr(url)}>
            Scan to open on your phone
          </button>
        )}
      </span>
    )
  }
  return <a href={url} target="_blank" rel="noreferrer noopener">{text}</a>
}
