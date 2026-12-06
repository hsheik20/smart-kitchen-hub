// "Scan with phone" (ADR-052). Shows a single-use pairing code as a QR code, follows the phone's progress,
// and hands the result to the Scan screen, which puts it in the existing confirmation list. Nothing is
// added to My Kitchen here. Cancel (button, ×, Escape or tapping outside) stops the code at once.
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { qrMatrix, qrPath, qrPayload } from '../qr'
import type { PhoneScanState, Recognition, ScanResult } from '../types'
import { Icon } from './Icon'
import { Loading, Sheet } from './ui'

const POLL_MS = 1500

const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

export function PhoneScanSheet({ recognition, onResult, onClose }:
  { recognition: Recognition; onResult: (r: ScanResult) => void; onClose: () => void }) {
  const [session, setSession] = useState<{ id: string; url: string } | null>(null)
  const [state, setState] = useState<PhoneScanState | 'starting'>('starting')
  const [message, setMessage] = useState('Making a code…')
  const [left, setLeft] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  const live = useRef<string | null>(null)              // session id still worth cancelling
  const resultRef = useRef(onResult)
  resultRef.current = onResult

  // A new code each time the sheet opens (or "Make a new code" is tapped).
  useEffect(() => {
    let stop = false
    setSession(null); setState('starting'); setError(null); setMessage('Making a code…')
    api.phoneScanStart(recognition).then((s) => {
      if (stop) { void api.phoneScanCancel(s.session_id).catch(() => {}); return }
      live.current = s.session_id
      setSession({ id: s.session_id, url: s.url }); setLeft(s.expires_in); setState('waiting'); setMessage('Waiting for your phone…')
    }).catch((e: Error) => { if (!stop) { setState('failed'); setError(e.message) } })
    return () => { stop = true }
  }, [recognition, attempt])

  // Follow the phone's progress.
  useEffect(() => {
    if (!session) return
    let stop = false
    const tick = async () => {
      try {
        const p = await api.phoneScanPoll(session.id)
        if (stop) return
        setState(p.state); setMessage(p.message); setLeft(p.expires_in)
        if (p.state === 'done' && p.result) {
          live.current = null
          resultRef.current(p.result)
        } else if (['failed', 'expired', 'cancelled', 'collected'].includes(p.state)) {
          live.current = null
        }
      } catch (e) {
        if (!stop) { setState('failed'); setError((e as Error).message); live.current = null }
      }
    }
    const t = window.setInterval(tick, POLL_MS)
    return () => { stop = true; window.clearInterval(t) }
  }, [session])

  // Count down between polls so the timer moves every second.
  useEffect(() => {
    if (state !== 'waiting') return
    const t = window.setInterval(() => setLeft((s) => Math.max(0, s - 1)), 1000)
    return () => window.clearInterval(t)
  }, [state])

  const cancel = useCallback(() => {
    if (live.current) void api.phoneScanCancel(live.current).catch(() => {})
    live.current = null
    onClose()
  }, [onClose])
  useEffect(() => () => { if (live.current) void api.phoneScanCancel(live.current).catch(() => {}) }, [])

  const payload = qrPayload(session?.url)
  const matrix = useMemo(() => (payload ? qrMatrix(payload) : null), [payload])
  const size = matrix ? matrix.length + 8 : 0
  const ended = state === 'failed' || state === 'expired' || state === 'cancelled' || state === 'collected'
  const working = state === 'receiving' || state === 'recognising'

  return (
    <Sheet title="Scan with phone" onClose={cancel} footer={<>
      {ended && <button type="button" className="btn btn-primary" onClick={() => setAttempt((a) => a + 1)}><Icon name="reset" size={20} /> Make a new code</button>}
      <span className="spacer" />
      <button type="button" className="btn btn-secondary btn-lg" onClick={cancel}><Icon name="x" size={20} /> Cancel</button>
    </>}>
      <div className="qr-sheet phone-scan">
        <div className="phone-qr">
          {matrix && payload && !ended ? (
            <svg className={`qr-code${working ? ' is-dim' : ''}`} viewBox={`0 0 ${size} ${size}`} role="img"
              aria-label="QR code for scanning with your phone" data-payload={payload} shapeRendering="crispEdges">
              <rect width={size} height={size} fill="#fff" />
              <path d={qrPath(matrix)} transform="translate(4 4)" fill="#000" />
            </svg>
          ) : <div className="qr-code qr-placeholder">{state === 'starting' ? <Loading label="Making a code…" /> : <Icon name="scan" size={48} />}</div>}
        </div>
        <div className="qr-details">
          {!ended && (
            <ol className="phone-steps">
              <li>Open your phone’s camera and scan this code.</li>
              <li>Tap <strong>Take photo</strong> and photograph your ingredients.</li>
              <li>Tap <strong>Send to the Hub</strong>, then check the ingredients here.</li>
            </ol>
          )}
          <p className={`phone-status${ended ? ' is-ended' : ''}`} role="status" aria-live="polite">
            {working && <Icon name="clock" size={18} />} {error ?? message}
          </p>
          {state === 'waiting' && <p className="muted">Code works once, for {clock(left)} more. {recognition === 'claude' ? 'Real AI recognition.' : 'Simulated recognition (demo).'}</p>}
          <p className="muted phone-note">
            Your phone must be on the same Wi-Fi or hotspot as the Hub. The photo goes only to this Hub over your local
            network (not encrypted), is checked here and isn’t saved. Use a trusted home network or your own hotspot.
          </p>
        </div>
      </div>
    </Sheet>
  )
}
