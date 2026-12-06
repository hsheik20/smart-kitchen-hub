import { useEffect, useRef, useState } from 'react'
import { DeviceFrame } from './components/DeviceFrame'
import { Icon } from './components/Icon'
import { NavRail } from './components/NavRail'
import { Banner } from './components/ui'
import { useRoute, type Route } from './router'
import { CookScreen } from './screens/CookScreen'
import { GroceryScreen } from './screens/GroceryScreen'
import { ReviewScreen } from './screens/ReviewScreen'
import { HomeScreen } from './screens/HomeScreen'
import { KitchenScreen } from './screens/KitchenScreen'
import { RecipeScreen } from './screens/RecipeScreen'
import { RecipesScreen } from './screens/RecipesScreen'
import { ScanScreen } from './screens/ScanScreen'
import { useStore } from './state'
import { GordonScreen } from './screens/GordonScreen'
import { OriginalScreen } from './screens/OriginalScreen'
import { TimerBar } from './timers'
import { isKiosk } from './kiosk'

const MIN_FRAME_WIDTH = 900


function screenFor(route: Route) {
  switch (route.name) {
    case 'home': return <HomeScreen />
    case 'scan': return <ScanScreen />
    case 'kitchen': return <KitchenScreen />
    case 'recipes': return <RecipesScreen />
    case 'recipe': return <RecipeScreen key={route.id} id={route.id} />
    case 'cook': return <CookScreen key={route.id} id={route.id} step={route.step} />
    case 'grocery': return <GroceryScreen />
    case 'review': return <ReviewScreen key={route.id} id={route.id} />
    case 'gordon': return <GordonScreen />
    case 'original': return null      // rendered by the split layout below
  }
}

export function App() {
  const route = useRoute()
  const { prefs, setPrefs, storageNotice, dismissNotice, toast } = useStore()
  const kiosk = isKiosk()
  // The bezel only makes sense on a desktop-sized window; phones always get the normal layout.
  const [wide, setWide] = useState(() => window.innerWidth >= MIN_FRAME_WIDTH)
  useEffect(() => {
    const onResize = () => setWide(window.innerWidth >= MIN_FRAME_WIDTH)
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])
  const framed = !kiosk && wide && prefs.devicePreview
  const mainRef = useRef<HTMLElement>(null)

  useEffect(() => { mainRef.current?.scrollTo({ top: 0 }) }, [route.name, route.name === 'recipe' ? route.id : ''])
  useEffect(() => { document.documentElement.dataset.display = kiosk ? 'kiosk' : framed ? 'framed' : 'browser' }, [kiosk, framed])
  // On the Pi the on-screen keyboard (squeekboard) shrinks the window from below; keep the field being typed into visible.
  useEffect(() => {
    if (!kiosk) return
    const onResize = () => {
      const el = document.activeElement
      if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
        requestAnimationFrame(() => el.scrollIntoView({ block: 'center' }))
      }
    }
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [kiosk])

  const previewControl = kiosk || !wide ? undefined : (
    <button type="button" className="preview-btn" aria-pressed={framed} onClick={() => setPrefs({ devicePreview: !framed })}
      title={framed ? 'Return to normal browser view' : 'Show inside a simulated 1280×720 touchscreen'}>
      <Icon name="monitor" size={22} />
      <span>{framed ? 'Browser view' : 'Device preview'}</span>
    </button>
  )

  // Split-screen cooking (ADR-050): the original website covers the right half of the screen, so the
  // whole Hub lays itself out in the left half, without the nav rail, until the website is closed.
  if (route.name === 'original') {
    return (
      <div className="viewport split-viewport">
        <div className="app split-app">
          <OriginalScreen key={route.id} id={route.id} />
          {toast && <div className="toast" role="status" aria-live="polite">{toast}</div>}
        </div>
      </div>
    )
  }

  const app = (
    <div className="app">
      <div className="shell">
      <NavRail current={route} previewControl={previewControl} />
      <main className="main" ref={mainRef} id="main">
        {storageNotice && (
          <div className="notice-wrap">
            <Banner tone="warn" icon="alert" title="Demo data reset"
              action={<button type="button" className="btn btn-secondary" onClick={dismissNotice}>OK</button>}>{storageNotice}</Banner>
          </div>
        )}
        {screenFor(route)}
        <TimerBar />
        {toast && <div className="toast" role="status" aria-live="polite">{toast}</div>}
      </main>
      </div>
    </div>
  )

  return framed ? <DeviceFrame onExit={() => setPrefs({ devicePreview: false })}>{app}</DeviceFrame> : <div className="viewport">{app}</div>
}
