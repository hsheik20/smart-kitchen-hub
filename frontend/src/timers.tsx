// Local cooking timers (ADR-049). They live at the app root, so they keep counting while you move
// between screens, and they never need the network. Each timer stores its end time, so a reload in
// the same browser session picks them up again (sessionStorage, best effort; optional).
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Icon } from './components/Icon'

export interface Timer { id: string; label: string; seconds: number; endsAt: number; done: boolean }

interface TimerApi {
  timers: Timer[]
  now: number
  add: (seconds: number, label: string) => void
  cancel: (id: string) => void
}

const KEY = 'skh.timers'
const MAX_TIMERS = 6
const Ctx = createContext<TimerApi | null>(null)

function load(): Timer[] {
  try {
    const raw = JSON.parse(sessionStorage.getItem(KEY) ?? '[]')
    return Array.isArray(raw) ? raw.filter((t) => typeof t?.endsAt === 'number' && typeof t?.label === 'string').slice(0, MAX_TIMERS) : []
  } catch {
    return []
  }
}

function chime() {
  try {
    const AudioCtx = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
    if (!AudioCtx) return
    const ctx = new AudioCtx()
    ;[0, 0.35, 0.7].forEach((at) => {
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.frequency.value = 880
      gain.gain.setValueAtTime(0.25, ctx.currentTime + at)
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + at + 0.3)
      osc.connect(gain).connect(ctx.destination)
      osc.start(ctx.currentTime + at)
      osc.stop(ctx.currentTime + at + 0.3)
    })
  } catch { /* no audio: the on-screen alert still shows */ }
}

export function TimerProvider({ children }: { children: ReactNode }) {
  const [timers, setTimers] = useState<Timer[]>(load)
  const [now, setNow] = useState(() => Date.now())
  const timersRef = useRef(timers)
  timersRef.current = timers

  useEffect(() => {
    try { sessionStorage.setItem(KEY, JSON.stringify(timers)) } catch { /* optional */ }
  }, [timers])

  useEffect(() => {
    const id = window.setInterval(() => {
      const t = Date.now()
      setNow(t)
      if (timersRef.current.some((x) => !x.done && x.endsAt <= t)) {
        setTimers((list) => list.map((x) => (!x.done && x.endsAt <= t ? { ...x, done: true } : x)))
        chime()
      }
    }, 500)
    return () => window.clearInterval(id)
  }, [])

  const add = useCallback((seconds: number, label: string) => {
    const s = Math.max(1, Math.min(Math.round(seconds), 240 * 60))
    setTimers((list) => [...list.filter((x) => !x.done), {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`, label: label.slice(0, 40) || 'Timer', seconds: s,
      endsAt: Date.now() + s * 1000, done: false,
    }].slice(-MAX_TIMERS))
  }, [])
  const cancel = useCallback((id: string) => setTimers((list) => list.filter((x) => x.id !== id)), [])
  const api = useMemo(() => ({ timers, now, add, cancel }), [timers, now, add, cancel])
  return <Ctx.Provider value={api}>{children}</Ctx.Provider>
}

export function useTimers(): TimerApi {
  const v = useContext(Ctx)
  if (!v) throw new Error('useTimers outside TimerProvider')
  return v
}

export const remaining = (t: Timer, now: number) => Math.max(0, Math.ceil((t.endsAt - now) / 1000))

export function clock(sec: number): string {
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`
}

/** Always-visible strip of running timers (bottom of the app), shown on every screen. */
export function TimerBar() {
  const { timers, now, cancel } = useTimers()
  if (timers.length === 0) return null
  return (
    <div className="timer-bar" role="status" aria-live="polite" aria-label="Timers">
      {timers.map((t) => (
        <div key={t.id} className={`timer-pill${t.done ? ' done' : ''}`}>
          <Icon name="clock" size={18} />
          <span className="timer-label">{t.label}</span>
          <strong className="timer-left">{t.done ? 'Done!' : clock(remaining(t, now))}</strong>
          <button type="button" className="icon-btn" aria-label={t.done ? `Dismiss ${t.label} timer` : `Cancel ${t.label} timer`}
            onClick={() => cancel(t.id)}><Icon name="x" size={18} /></button>
        </div>
      ))}
    </div>
  )
}
