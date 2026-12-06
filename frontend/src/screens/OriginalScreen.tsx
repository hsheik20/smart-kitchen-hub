// "Cook from the original" (split-screen cooking, ADR-050). The recipe's original web page is open in
// its own window on the right half of the screen; this screen keeps the Hub in the left half with the
// attribution, timers, a compact Gordon and a large "Close website" button. When the website closes,
// whether from here or with the × on its own title bar, the Hub goes back to the full-width recipe.
import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { Icon } from '../components/Icon'
import { GordonPanel } from '../gordon'
import { useRecipe } from '../hooks'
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
  const [address, setAddress] = useState<string | null>(null)
  const [unreachable, setUnreachable] = useState(false)
  const [closing, setClosing] = useState(false)
  const left = useRef(false)

  const backToRecipe = (message: string) => {
    if (left.current) return
    left.current = true
    notify(message)
    navigate({ name: 'recipe', id }, true)
  }

  // Watch the website window: the user may close it with the × on its title bar.
  useEffect(() => {
    let stop = false
    const check = async () => {
      try {
        const st = await api.sideWindow()
        if (stop) return
        setUnreachable(false)
        if (!st.open) backToRecipe('The website is closed. Back to full screen.')
        else if (st.url) setAddress(st.url)
      } catch {
        if (!stop) setUnreachable(true)
      }
    }
    void check()
    const timer = window.setInterval(check, POLL_MS)
    return () => { stop = true; window.clearInterval(timer) }
  }, [id])

  const closeWebsite = async () => {
    setClosing(true)
    try {
      await api.sideWindowClose()
      backToRecipe('Website closed. Back to full screen.')
    } catch {
      // Never strand the user in the half-width view: go back anyway and say how to close it.
      backToRecipe('Couldn’t close the website from here. Use the × at the top of its window.')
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
        <button type="button" className="btn btn-primary btn-lg original-close" onClick={closeWebsite} disabled={closing}>
          <Icon name="x" size={22} /> Close website
        </button>
      </header>

      <div className="original-source">
        <p>
          The page on the right is the original recipe on its creator’s website, not part of Smart Kitchen Hub.
          {address && <> <span className="link-text" title={address}>{shortAddress(address)}</span></>}
        </p>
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
