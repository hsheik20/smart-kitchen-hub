// Gordon, the cooking assistant (ADR-049). Chat history lives only in memory for this session
// (survives moving between screens, gone on reload); kitchen sharing is off unless turned on here.
import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { api, ApiError } from './api'
import { Icon } from './components/Icon'
import { Badge } from './components/ui'
import { useStore } from './state'
import { useTimers } from './timers'
import type { AssistantReply, AssistantStatus, ChatTurn } from './types'

interface Message { role: 'user' | 'assistant'; text: string; mode?: 'claude' | 'simulated'; note?: string; error?: boolean }

interface GordonState {
  messages: Message[]
  setMessages: (fn: (m: Message[]) => Message[]) => void
  shareKitchen: boolean
  setShareKitchen: (v: boolean) => void
}

const Ctx = createContext<GordonState | null>(null)

export function GordonProvider({ children }: { children: ReactNode }) {
  const [messages, setMessages] = useState<Message[]>([])
  const [shareKitchen, setShareKitchen] = useState(false)          // off by default, never saved
  const value = useMemo(() => ({ messages, setMessages, shareKitchen, setShareKitchen }), [messages, shareKitchen])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

function useGordon(): GordonState {
  const v = useContext(Ctx)
  if (!v) throw new Error('useGordon outside GordonProvider')
  return v
}

const QUICK = ['What can I use instead of buttermilk?', 'Convert 2 cups to ml', 'Set a timer for 10 minutes', 'How do I know chicken is done?']
const UNITS = ['g', 'kg', 'oz', 'lb', 'ml', 'l', 'tsp', 'tbsp', 'cup', 'fl_oz']

/** The Gordon panel: chat, quick questions, kitchen-sharing switch, and local timers/converter.
 *  Laid out as one column so it works in the left half of the screen (512 px) during split-screen cooking. */
export function GordonPanel({ recipeId, step, compact = false }: { recipeId?: string; step?: number; compact?: boolean }) {
  const { messages, setMessages, shareKitchen, setShareKitchen } = useGordon()
  const { inventory } = useStore()
  const timers = useTimers()
  const [status, setStatus] = useState<AssistantStatus | null>(null)
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const logRef = useRef<HTMLDivElement>(null)

  useEffect(() => { api.assistantStatus().then(setStatus).catch(() => setStatus(null)) }, [])
  useEffect(() => { logRef.current?.scrollTo({ top: logRef.current.scrollHeight }) }, [messages.length, busy])

  const send = async (text: string) => {
    const q = text.trim().slice(0, 500)
    if (!q || busy) return
    const history: ChatTurn[] = [...messages.filter((m) => !m.error).map((m) => ({ role: m.role, content: m.text.slice(0, 500) })),
      { role: 'user' as const, content: q }].slice(-8)
    setMessages((m) => [...m, { role: 'user', text: q }])
    setDraft('')
    setBusy(true)
    try {
      const kitchen = shareKitchen
        ? inventory.filter((i) => i.availability === 'available').map((i) => i.display_name.slice(0, 60)).slice(0, 60)
        : undefined
      const reply: AssistantReply = await api.assistantChat({ messages: history, recipe_id: recipeId, step, kitchen })
      reply.timers.forEach((t) => timers.add(t.seconds, t.label))
      setMessages((m) => [...m, { role: 'assistant', text: reply.reply, mode: reply.mode,
        note: reply.timers.length ? `Timer started: ${reply.timers.map((t) => t.label).join(', ')}` : undefined }])
    } catch (e) {
      const msg = e instanceof ApiError ? e.message : 'Gordon is unavailable right now. Timers and the converter still work.'
      setMessages((m) => [...m, { role: 'assistant', text: msg, error: true }])
    } finally {
      setBusy(false)
    }
  }

  const simulated = status ? !status.real_available : true
  return (
    <section className={`gordon${compact ? ' compact' : ''}`} aria-label="Gordon, cooking assistant">
      <header className="gordon-head">
        <span className="gordon-name"><Icon name="chef" size={22} /> Gordon</span>
        <Badge tone={simulated ? 'demo' : 'olive'}>{simulated ? 'Simulated' : 'AI assistant'}</Badge>
      </header>
      <p className="gordon-label muted">
        {simulated ? 'Simulated Gordon: canned demo replies, not AI. Timers and unit conversions are real.'
          : 'Gordon is an AI assistant. Answers can be wrong, and he hasn’t seen recipe websites.'}
      </p>

      <div className="gordon-log" ref={logRef} aria-live="polite">
        {messages.length === 0 && <p className="muted">Ask about techniques, substitutions, measurements or timers.</p>}
        {messages.map((m, i) => (
          <div key={i} className={`gordon-msg ${m.role}${m.error ? ' error' : ''}`}>
            <p>{m.text}</p>
            {m.note && <small><Icon name="clock" size={14} /> {m.note}</small>}
          </div>
        ))}
        {busy && <div className="gordon-msg assistant"><p className="muted">Gordon is thinking…</p></div>}
      </div>

      <div className="chip-row gordon-quick">
        {QUICK.map((q) => <button key={q} type="button" className="chip" disabled={busy} onClick={() => send(q)}>{q}</button>)}
      </div>
      <form className="gordon-input" onSubmit={(e) => { e.preventDefault(); void send(draft) }}>
        <input type="text" value={draft} maxLength={500} placeholder="Ask Gordon…" aria-label="Ask Gordon"
          onChange={(e) => setDraft(e.target.value)} />
        <button type="submit" className="btn btn-primary" disabled={busy || !draft.trim()}>Ask</button>
      </form>
      <label className="gordon-share">
        <input type="checkbox" checked={shareKitchen} onChange={(e) => setShareKitchen(e.target.checked)} />
        <span>Share my kitchen with Gordon <small className="muted">(ingredient names only; off by default)</small></span>
      </label>

      <details className="gordon-tools">
        <summary>Timers and converter (work offline)</summary>
        <QuickTimers />
        <Converter />
      </details>
    </section>
  )
}

function QuickTimers() {
  const { add } = useTimers()
  return (
    <div className="chip-row">
      {[1, 5, 10, 15].map((m) => (
        <button key={m} type="button" className="chip" onClick={() => add(m * 60, `${m} min timer`)}>
          <Icon name="clock" size={16} /> {m} min
        </button>
      ))}
    </div>
  )
}

function Converter() {
  const [amount, setAmount] = useState('1')
  const [from, setFrom] = useState('cup')
  const [to, setTo] = useState('ml')
  const [out, setOut] = useState<string | null>(null)
  const go = async () => {
    try {
      const r = await api.assistantConvert(amount, from, to)
      setOut(r.result ? `${r.amount} ${r.from_unit} = ${r.result}` : r.error)
    } catch {
      setOut('The converter is unavailable (backend not reachable).')
    }
  }
  return (
    <div className="converter">
      <input type="text" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} aria-label="Amount" />
      <select value={from} onChange={(e) => setFrom(e.target.value)} aria-label="From unit">{UNITS.map((u) => <option key={u}>{u}</option>)}</select>
      <span>to</span>
      <select value={to} onChange={(e) => setTo(e.target.value)} aria-label="To unit">{UNITS.map((u) => <option key={u}>{u}</option>)}</select>
      <button type="button" className="btn btn-secondary" onClick={go}>Convert</button>
      {out && <p className="converter-out">{out}</p>}
    </div>
  )
}
