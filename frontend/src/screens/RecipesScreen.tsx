// Recipe discovery via POST /api/recipes/match (quantity-aware; computed by the backend).
import { Icon } from '../components/Icon'
import { useEffect, useRef, useState } from 'react'
import { Badge, Banner, EmptyState, ErrorState, Loading, ScreenHeader, Sheet, Stepper, Toggle } from '../components/ui'
import { CUISINES, DISHES, NO_FILTERS, OCCASIONS, activeFilterCount, cuisineLabel, dishLabel, occasionLabel, searchQuery } from '../discovery'
import { minutesLabel } from '../format'
import { groceryFromMatch } from '../grocery'
import { useAddToGrocery, useMatches } from '../hooks'
import { href } from '../router'
import { useStore } from '../state'
import type { RecipeMatch } from '../types'

const TIMES: (number | null)[] = [null, 20, 30, 45, 60]
const TOPS: (5 | 10 | null)[] = [5, 10, null]

export function RecipesScreen() {
  const { prefs, setPrefs, inventory } = useStore()
  const { data, loading, error, reload } = useMatches()
  const [showRules, setShowRules] = useState(false)
  const [sheet, setSheet] = useState<'cuisine' | 'dish' | null>(null)
  const occasion = prefs.occasion ?? null
  const cuisine = prefs.cuisine ?? null
  const dish = prefs.dish ?? null
  const query = searchQuery(prefs.query)
  const filtered = occasion !== null || cuisine !== null || dish !== null || query !== null
  const filterCount = activeFilterCount(prefs)
  const chosen = [occasionLabel(occasion), cuisineLabel(cuisine), dishLabel(dish)].filter(Boolean).join(' + ')
  const top = prefs.topN === undefined ? 5 : prefs.topN
  const shown = data ? (top === null ? data.matches : data.matches.slice(0, top)) : []
  const active = [query && `“${query}”`, occasionLabel(occasion), cuisineLabel(cuisine), dishLabel(dish), prefs.maxMinutes !== null && `≤ ${prefs.maxMinutes} min`, prefs.assumeStaples && 'staples assumed',
    `servings ${prefs.servings}`].filter(Boolean).join(' · ')

  return (
    <div className="screen-body recipes fit">
      <ScreenHeader title="Find recipes" subtitle="Ranked by what's in My Kitchen. Amounts are checked by the backend." />
      <div className="recipes-layout">
        <aside className="panel filters" aria-label="Filters">
          <div className="filter">
            <span className="label"><Icon name="users" size={20} /> Servings</span>
            <Stepper label="servings" value={prefs.servings} min={1} max={12} onChange={(servings) => setPrefs({ servings })} />
            <small className="muted">Amounts are scaled when the recipe states its servings.</small>
          </div>
          <div className="filter">
            <span className="label"><Icon name="clock" size={20} /> Time limit</span>
            <div className="chip-row" role="radiogroup" aria-label="Time limit">
              {TIMES.map((t) => (
                <button key={t ?? 'any'} type="button" role="radio" aria-checked={prefs.maxMinutes === t}
                  className={`chip${prefs.maxMinutes === t ? ' on' : ''}`} onClick={() => setPrefs({ maxMinutes: t })}>
                  {t === null ? 'Any' : `≤ ${t}`}
                </button>
              ))}
            </div>
          </div>
          <div className="filter">
            <Toggle checked={prefs.assumeStaples} onChange={(assumeStaples) => setPrefs({ assumeStaples })}
              label="Assume pantry staples" hint="Treat salt, oil, pepper and water as on hand when they're not in My Kitchen. Amounts aren't checked." />
          </div>
        </aside>

        <section className="results scroll-y" aria-live="polite">
          <RecipeSearch />
          <div className="discover-bar">
            <div className="chip-row" role="radiogroup" aria-label="Meal">
              <button type="button" role="radio" aria-checked={occasion === null} className={`chip${occasion === null ? ' on' : ''}`}
                onClick={() => setPrefs({ occasion: null })}>Any meal</button>
              {OCCASIONS.map((m) => (
                <button key={m.id} type="button" role="radio" aria-checked={occasion === m.id} className={`chip${occasion === m.id ? ' on' : ''}`}
                  onClick={() => setPrefs({ occasion: m.id })}>{m.label}</button>
              ))}
            </div>
            <div className="discover-pickers">
              <button type="button" className={`btn btn-secondary cuisine-btn${cuisine ? ' on' : ''}`} onClick={() => setSheet('cuisine')}>
                Cuisine: {cuisineLabel(cuisine) ?? 'Any'} <Icon name="right" size={18} />
              </button>
              <button type="button" className={`btn btn-secondary cuisine-btn dish-btn${dish ? ' on' : ''}`} onClick={() => setSheet('dish')}>
                Dish: {dishLabel(dish) ?? 'Any'} <Icon name="right" size={18} />
              </button>
              {filterCount > 0 && (
                <button type="button" className="btn btn-ghost btn-sm clear-filters" onClick={() => setPrefs(NO_FILTERS)}
                  aria-label={`Clear all ${filterCount} recipe filters`}>
                  <Icon name="x" size={18} /> Clear filters ({filterCount})
                </button>
              )}
            </div>
          </div>
          {inventory.length === 0 && (
            <Banner tone="info" icon="info" title="My Kitchen is empty"
              action={<a className="btn btn-secondary" href={href({ name: 'scan' })}>Add ingredients</a>}>
              {filtered ? 'Browsing by your filters. Add ingredients to see what you can cook now.'
                : 'Pick a meal, cuisine or dish above to browse recipes, or add ingredients to match against your kitchen.'}
            </Banner>
          )}
          {error && <ErrorState message={error} onRetry={reload} />}
          {loading && !data && <Loading label="Matching recipes…" />}
          {data && (
            <>
              {data.inventory_conflicts.length > 0 && (
                <Banner tone="warn" icon="alert" title="Some items in My Kitchen need a choice"
                  action={<a className="btn btn-secondary" href={href({ name: 'kitchen' })}>Open My Kitchen</a>}>
                  {data.inventory_conflicts.map((c) => `${c.ingredient_name} (${c.display_names.join(', ')})`).join('; ')}: these now count as the
                  same ingredient. Until you choose, recipes treat them as “have it, amount not checked”.
                </Banner>
              )}
              {data.sources.length > 0 && (
                <p className="hint sources-line">
                  <span>Recipe sources:</span>
                  {data.sources.map((s) => (
                    <span key={s.provider} className={s.state === 'ok' ? '' : 'source-down'} title={s.message}>
                      {s.state === 'ok' ? `${s.name} · ${s.recipe_count ?? 0}` : `${s.name}: ${s.state === 'off' ? 'off' : 'unavailable right now'}`}
                    </span>
                  ))}
                </p>
              )}
              {data.unmapped_inventory.length > 0 && (
                <p className="hint">Not used for matching (not in catalog): {data.unmapped_inventory.join(', ')}</p>
              )}
              {data.matches.length === 0 ? (
                filtered
                  ? <EmptyState icon="book" title="No recipes match these filters"
                      action={<button type="button" className="btn btn-secondary" onClick={() => setPrefs(NO_FILTERS)}>Clear filters</button>}>
                      No recipe is {[query && `named “${query}”`, chosen && `listed as ${chosen}`].filter(Boolean).join(' and ')}
                      {prefs.maxMinutes !== null ? ` within ${prefs.maxMinutes} min` : ''}. All recipes were
                      searched, including ones that use nothing from My Kitchen. Recipes whose meal, cuisine or dish isn’t known are
                      left out rather than guessed.
                    </EmptyState>
                  : <EmptyState icon="clock" title="No recipes fit this time limit"
                      action={<button type="button" className="btn btn-secondary" onClick={() => setPrefs({ maxMinutes: null })}>Show all</button>} />
              ) : (
                <>
                  <div className="top-bar">
                    <div className="chip-row" role="radiogroup" aria-label="How many recipes to show">
                      {TOPS.map((t) => (
                        <button key={t ?? 'all'} type="button" role="radio" aria-checked={top === t}
                          className={`chip${top === t ? ' on' : ''}`} onClick={() => setPrefs({ topN: t })}>
                          {t === null ? 'All' : `Top ${t}`}
                        </button>
                      ))}
                    </div>
                    <p className="hint showing">Showing {shown.length} of {data.matches.length} · {active}</p>
                    {(data.ranking_rules?.length ?? 0) > 0 && (
                      <button type="button" className="btn btn-ghost btn-sm" aria-expanded={showRules} onClick={() => setShowRules((v) => !v)}>
                        <Icon name="info" size={18} /> How recipes are ordered
                      </button>
                    )}
                  </div>
                  {showRules && (
                    <ol className="ranking-rules">
                      {data.ranking_rules!.map((r) => <li key={r.code}>{r.description}</li>)}
                      <li className="muted">Ratings are never used for ordering.</li>
                    </ol>
                  )}
                  <ul className={`recipe-grid${loading ? ' is-stale' : ''}`}>
                    {shown.map((m, i) => <li key={m.recipe_id}><RecipeCard match={m} rank={i + 1} /></li>)}
                  </ul>
                </>
              )}
            </>
          )}
        </section>
      </div>
      {sheet === 'cuisine' && (
        <Sheet title="Choose a cuisine" onClose={() => setSheet(null)}>
          <div className="cuisine-grid" role="radiogroup" aria-label="Cuisine">
            {[{ id: null as string | null, label: 'Any cuisine', group: undefined as string | undefined }, ...CUISINES].map((c) => (
              <button key={c.id ?? 'any'} type="button" role="radio" aria-checked={cuisine === c.id}
                className={`chip cuisine-chip${cuisine === c.id ? ' on' : ''}`}
                onClick={() => { setPrefs({ cuisine: c.id }); setSheet(null) }}>
                <span>{c.label}</span>{c.group && <small>region: {c.group}</small>}
              </button>
            ))}
          </div>
          <p className="hint">Cuisine comes only from the recipe source’s own area or country. Recipes without one, like the sample recipes, appear only under “Any cuisine”.</p>
        </Sheet>
      )}
      {sheet === 'dish' && (
        <Sheet title="Choose a dish" onClose={() => setSheet(null)}>
          {[{ heading: null as string | null, items: [{ id: null as string | null, label: 'Any dish' }, ...DISHES.filter((d) => !d.group)] },
            { heading: 'Baking', items: DISHES.filter((d) => d.group === 'baking') }].map((sec) => (
            <div key={sec.heading ?? 'dishes'} className="dish-section">
              {sec.heading && <h3 className="dish-heading">{sec.heading}</h3>}
              <div className="cuisine-grid" role="radiogroup" aria-label={sec.heading ?? 'Dish'}>
                {sec.items.map((d) => (
                  <button key={d.id ?? 'any'} type="button" role="radio" aria-checked={dish === d.id}
                    className={`chip cuisine-chip${dish === d.id ? ' on' : ''}`}
                    onClick={() => { setPrefs({ dish: d.id as typeof dish }); setSheet(null) }}>
                    <span>{d.label}</span>
                  </button>
                ))}
              </div>
            </div>
          ))}
          <p className="hint">Dish types come from the recipe source’s category or a reviewed rule on the title (for example “soup”). Vegetarian and vegan are the source’s own labels: check the ingredients if it matters.</p>
        </Sheet>
      )}
    </div>
  )
}

function RecipeCard({ match: m, rank }: { match: RecipeMatch; rank: number }) {
  const addToGrocery = useAddToGrocery()
  const needed = groceryFromMatch(m)
  // Reasons already shown as labelled lines (or as the sample badge) are not repeated.
  const shown = ['Original sample', 'Missing', 'Not enough', 'All required', 'All checkable', 'Amount not compared', 'Assumed pantry',
    'Enough of every', 'Can’t check', "Can't check", 'None of the required']
  const pct = m.match_pct
  const unchecked = m.required_count - m.checkable_count
  const reasons = m.rank_reasons.filter((r) => !shown.some((p) => r.startsWith(p)))
  return (
    <article className="recipe-card">
      <div className="recipe-card-top">
        <div className={`match-meter${pct === null ? ' is-unknown' : ''}`} style={{ ['--pct' as string]: `${pct ?? 0}%` }}
          aria-label={pct === null ? 'Match can’t be checked' : `${pct}% of ${m.checkable_count} checkable ingredients on hand`}>
          <span>{pct === null ? '—' : `${pct}%`}</span>
        </div>
        <div>
          <h2><span className="rank" aria-label={`Number ${rank}`}>#{rank}</span> {m.title}</h2>
          <p className="meta">
            <span><Icon name="clock" size={18} /> {minutesLabel(m.total_minutes)}</span>
            <span><Icon name="users" size={18} /> {m.servings_requested && m.scale_factor ? `For ${m.servings_requested} (recipe serves ${m.servings})` : `Serves ${m.servings ?? '?'}`}</span>
            <span>{m.rating ? `Rated ${m.rating.value}/${m.rating.scale_max}` : 'No ratings'}</span>
          </p>
        </div>
      </div>
      <div className="recipe-card-body">
        {(m.special_equipment?.length ?? 0) > 0 && <p className="line line-equipment"><strong>Needs</strong> {m.special_equipment!.join(', ')}</p>}
        <p className="line line-basis">
          {pct === null
            ? `None of the ${m.required_count} required ingredients can be checked`
            : unchecked > 0
              ? `Match based on ${m.checkable_count} of ${m.required_count} required ingredients`
              : `Match based on all ${m.required_count} required ingredients`}
        </p>
        {m.missing.length > 0 && <p className="line line-missing"><strong>Missing</strong> {m.missing.join(', ')}</p>}
        {m.shortages.length > 0 && <p className="line line-short"><strong>Not enough</strong> {m.shortages.join(', ')}</p>}
        {m.cannot_compare.length > 0 && <p className="line line-unknown"><strong>Amount not checked</strong> {m.cannot_compare.join(', ')}</p>}
        {m.cant_check.length > 0 && <p className="line line-cant"><strong>Can’t check</strong> {m.cant_check.join(', ')} <span className="muted">(not in the ingredient catalog)</span></p>}
        {m.optional_cant_check.length > 0 && <p className="line line-cant line-optional"><strong>Optional</strong> can’t check: {m.optional_cant_check.join(', ')} <span className="muted">(not in the ingredient catalog)</span></p>}
        {m.assumed_staples.length > 0 && <p className="line line-assumed"><strong>Assumed</strong> {m.assumed_staples.join(', ')} (staple)</p>}
        {pct !== null && m.missing.length === 0 && m.shortages.length === 0 && <p className="line line-ok"><strong>Ready</strong> {
          m.cant_check.length ? 'All checkable ingredients on hand' : m.cannot_compare.length ? 'All required ingredients on hand' : 'Enough of everything'}</p>}
        {reasons.length > 0 && <ul className="reasons">{reasons.slice(0, 2).map((r) => <li key={r}>{r}</li>)}</ul>}
      </div>
      <div className="recipe-card-foot">
        {m.is_sample_data ? <SampleBadgeSmall /> : <span className="muted">{m.source_name}</span>}
        <span className="spacer" />
        {needed.length > 0 && (
          <button type="button" className="btn btn-secondary" aria-label={`Add ${needed.length} missing or short item${needed.length === 1 ? '' : 's'} for ${m.title} to the grocery list`}
            onClick={() => addToGrocery(needed).catch(() => undefined)}>
            <Icon name="cart" size={20} /> Add {needed.length}
          </button>
        )}
        <a className="btn btn-primary" href={href({ name: 'recipe', id: m.recipe_id })}>View <Icon name="right" size={20} /></a>
      </div>
    </article>
  )
}

const SampleBadgeSmall = () => <Badge tone="demo" icon="leaf">Sample recipe</Badge>

/** Search by recipe name (ADR-061). Typing waits 350 ms before searching; the field shows exactly what was typed,
 * and Clear filters (or the ✕ button) empties it. A plain text field, so the Pi's on-screen keyboard opens on tap. */
function RecipeSearch() {
  const { prefs, setPrefs } = useStore()
  const saved = prefs.query ?? null
  const [text, setText] = useState(saved ?? '')
  const input = useRef<HTMLInputElement>(null)
  // Follow changes made elsewhere (Clear filters), without fighting the spaces someone is still typing.
  useEffect(() => { if (searchQuery(text) !== searchQuery(saved)) setText(saved ?? '') }, [saved]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const t = setTimeout(() => { if (searchQuery(text) !== saved) setPrefs({ query: searchQuery(text) }) }, 350)
    return () => clearTimeout(t)
  }, [text]) // eslint-disable-line react-hooks/exhaustive-deps
  const clear = () => { setText(''); setPrefs({ query: null }); input.current?.focus() }
  const short = text.trim().length === 1
  return (
    <form className="recipe-search" role="search" onSubmit={(e) => { e.preventDefault(); setPrefs({ query: searchQuery(text) }); input.current?.blur() }}>
      <Icon name="search" size={22} className="recipe-search-icon" />
      <input ref={input} type="search" id="recipe-search" value={text} maxLength={60} autoComplete="off" spellCheck={false}
        enterKeyHint="search" aria-label="Search recipes by name" placeholder="Search recipes by name, e.g. English muffins"
        aria-describedby={short ? 'recipe-search-hint' : undefined} onChange={(e) => setText(e.target.value)} />
      {text && (
        <button type="button" className="btn btn-ghost recipe-search-clear" aria-label="Clear search" onClick={clear}>
          <Icon name="x" size={20} />
        </button>
      )}
      {short && <small id="recipe-search-hint" className="muted recipe-search-hint">Type at least 2 letters to search.</small>}
    </form>
  )
}

