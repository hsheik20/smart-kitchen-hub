// "Cook from the original" (split-screen cooking, ADR-050/053). The recipe's web page is open in its own
// window on the right half of the screen (TheMealDB's own page for TheMealDB recipes, ADR-053); this screen keeps the Hub in the left half with the
// attribution, timers, a compact Gordon and a large "Close website" button. When the website closes,
// whether from here or with the × on its own title bar, the Hub goes back to the full-width recipe.
import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { Icon } from '../components/Icon'
import { GordonPanel } from '../gordon'
import { useRecipe } from '../hooks'
import type { SideWindowStatus } from '../types'
import { navigate } from '../router'
import { useStore } from '../state'
import { TimerBar } from '../timers'

const POLL_MS = 2000

const shortAddress = (url: string) => {
  try {
    const u = new URL(url)
    return (u.hostname.replace(/^www\./, '') + (u.pathname === '/' ? '' : u.pathname)).slice(0, 70)
  } catch {
    return url.slice(0, 70)
  }
}

export function OriginalScreen({ id }: { id: string }) {
  const recipe = useRecipe(id)
  const { notify } = useStore()
  const [shown, setShown] = useState<SideWindowStatus | null>(null)
  const [unreachable, setUnreachable] = useState(false)
  const [closing, setClosing] = useState(false)
  const left = useRef(false)

  const leave = (message: string, to: 'recipe' | 'recipes' = 'recipe') => {
    if (left.current) return
    left.current = true
    notify(message)
    navigate(to === 'recipes' ? { name: 'recipes' } : { name: 'recipe', id }, true)
  }
  const backToRecipe = (message: string) => leave(message)

  // Watch the website window: the user may close it with the × on its title bar.
  useEffect(() => {
    let stop = false
    const check = async () => {
      try {
        const st = await api.sideWindow()
        if (stop) return
        setUnreachable(false)
        if (!st.open) backToRecipe('The website is closed. Back to full screen.')
        else setShown(st)
      } catch {
        if (!stop) setUnreachable(true)
      }
    }
    void check()
    const timer = window.setInterval(check, POLL_MS)
    return () => { stop = true; window.clearInterval(timer) }
  }, [id])

  // "Close website" returns to this recipe; "Close and choose another recipe" goes to the recommendations.
  const closeWebsite = async (to: 'recipe' | 'recipes') => {
    setClosing(true)
    try {
      await api.sideWindowClose()
      leave(to === 'recipes' ? 'Website closed. Choose another recipe.' : 'Website closed. Back to full screen.', to)
    } catch {
      // Never strand the user in the half-width view: go back anyway and say how to close it.
      leave('Couldn’t close the website from here. Use the × at the top of its window.', to)
    }
  }

  const r = recipe.data
  const src = r?.source
  return (
    <div className="original-screen">
      <header className="original-head">
        <div className="original-title">
          <span className="eyebrow">Cooking from the original</span>
          <h1>{r?.title ?? (recipe.error ? 'Recipe' : 'Loading…')}</h1>
        </div>
        <button type="button" className="btn btn-primary btn-lg original-close" onClick={() => closeWebsite('recipe')} disabled={closing}>
          <Icon name="x" size={22} /> Close website
        </button>
      </header>
      <button type="button" className="btn btn-secondary original-another" onClick={() => closeWebsite('recipes')} disabled={closing}>
        <Icon name="left" size={20} /> Close and choose another recipe
      </button>

      <div className="original-source">
        {shown?.showing === 'provider' ? (
          <p className="original-shown">
            The page on the right is this recipe on <strong>{shown.site_name ?? 'the recipe source'}</strong>
            {shown.site_name === 'TheMealDB' ? ', the recipe database this app uses' : ''}, not part of Smart Kitchen Hub.
            {shown.url && <> <span className="link-text" title={shown.url}>{shortAddress(shown.url)}</span></>}
            {src?.original_url && <> It lists the recipe’s original source as <span className="link-text" title={src.original_url}>{shortAddress(src.original_url)}</span>.</>}
          </p>
        ) : (
          <p className="original-shown">
            The page on the right is the original recipe{shown?.site_name ? <> on <strong>{shown.site_name}</strong></> : ' on its creator’s website'}, not part of Smart Kitchen Hub.
            {shown?.url && <> <span className="link-text" title={shown.url}>{shortAddress(shown.url)}</span></>}
          </p>
        )}
        {src && (
          <dl className="attribution compact">
            {src.creator && <><dt>Creator</dt><dd>{src.creator}</dd></>}
            {src.publisher && <><dt>Publisher</dt><dd>{src.publisher}</dd></>}
            <dt>Provider</dt><dd>{src.name}</dd>
            {src.license && <><dt>Licence</dt><dd>{src.license}</dd></>}
          </dl>
        )}
        {unreachable && <p className="hint">Can’t check the website window right now. Close it with the button above or the × on the window.</p>}
      </div>

      <TimerBar />
      <GordonPanel recipeId={id} compact />
    </div>
  )
}
