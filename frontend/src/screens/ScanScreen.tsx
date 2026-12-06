// Scan: the user picks ingredients from the catalog, or takes/chooses a photo and gets suggestions.
// Photo suggestions are SIMULATED by default (MockVision ignores the photo, ADR-035). Where the device is set
// up for it, the user can switch to real AI recognition (Claude API, ADR-037); its "unsure" items are offered,
// not added. Either way they verify the list, enter exact / estimated / unknown amounts, then explicitly save
// to demo inventory. The photo is shown locally and never stored.
import { useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react'
import { api } from '../api'
import { Icon } from '../components/Icon'
import { QuantityEditor, draftFrom, draftToQuantity, type QuantityDraft } from '../components/QuantityEditor'
import { Badge, Banner, ErrorState, Loading, ScreenHeader, Segmented } from '../components/ui'
import { cleanText, formatAmount, lookupIngredient } from '../format'
import { href } from '../router'
import { useStore } from '../state'
import { canonicalKey } from '../inventoryConflicts'
import { PhoneScanSheet } from '../components/PhoneScanSheet'
import type { CameraStatus, Ingredient, Recognition, RecognitionStatus, ScanCandidate, ScanResult } from '../types'

interface Pick {
  key: string
  ingredient_id: string | null
  display_name: string
  draft: QuantityDraft
  /** Came from a photo suggestion rather than the user's own choice. */
  suggested?: boolean
  /** Which kind of suggestion: the simulated demo list, or real AI recognition. */
  origin?: 'demo' | 'ai'
  /** Real AI said it wasn't sure; the user added it anyway. */
  uncertain?: boolean
}

// Checked again by the backend, which is authoritative (file signature, not type or name).
const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const PHOTO_MAX_BYTES = 10 * 1024 * 1024
const mb = (n: number) => (n < 1_048_576 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1_048_576).toFixed(1)} MB`)

interface Photo { url: string; name: string; size: number }

// Real AI only: send a smaller JPEG (the API downsizes anything bigger anyway). Re-encoding through a canvas
// also drops the file's metadata, such as GPS location. Falls back to the original file if it fails.
const AI_MAX_EDGE = 1568
async function shrinkForAI(file: File): Promise<Blob> {
  const giveUp = new Promise<Blob>((res) => setTimeout(() => res(file), 4000))   // never block the scan on this
  return Promise.race([shrink(file), giveUp])
}
async function shrink(file: File): Promise<Blob> {
  try {
    const bmp = await createImageBitmap(file)
    const scale = Math.min(1, AI_MAX_EDGE / Math.max(bmp.width, bmp.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(bmp.width * scale); canvas.height = Math.round(bmp.height * scale)
    canvas.getContext('2d')?.drawImage(bmp, 0, 0, canvas.width, canvas.height)
    bmp.close()
    const blob = await new Promise<Blob | null>((res) => canvas.toBlob(res, 'image/jpeg', 0.85))
    return blob ?? file
  } catch { return file }
}

const candKey = (c: ScanCandidate) => c.ingredient_id ?? `name:${cleanText(c.display_name)}`

// Fixed sample used by "Load sample suggestions". This is NOT recognition output.
const SAMPLE_SUGGESTIONS = ['chicken', 'zucchini', 'sweet-potato', 'rice']

type Stage = 'choose' | 'verify' | 'saved'
type Mode = 'list' | 'photo'

export function ScanScreen() {
  const { catalog, inventory, saveItems } = useStore()
  const [stage, setStage] = useState<Stage>('choose')
  const [picks, setPicks] = useState<Pick[]>([])
  const [typed, setTyped] = useState('')
  const [typedNote, setTypedNote] = useState<string | null>(null)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [savedCount, setSavedCount] = useState(0)
  const [savedSuggested, setSavedSuggested] = useState(false)
  const [mode, setMode] = useState<Mode>('list')
  const [photo, setPhoto] = useState<Photo | null>(null)
  const [scan, setScan] = useState<ScanResult | null>(null)
  const [photoBusy, setPhotoBusy] = useState(false)
  const [photoError, setPhotoError] = useState<string | null>(null)
  const [busyLabel, setBusyLabel] = useState('')
  const [camera, setCamera] = useState<CameraStatus | null>(null)
  const [cameraChecking, setCameraChecking] = useState(false)
  const [recognition, setRecognition] = useState<Recognition>('mock')   // simulated unless the user switches
  const [aiStatus, setAiStatus] = useState<RecognitionStatus | null>(null)
  const [savedFrom, setSavedFrom] = useState<{ demo: boolean; ai: boolean }>({ demo: false, ai: false })
  const [phoneReady, setPhoneReady] = useState(false)          // Scan with phone (ADR-052), off unless the device has it on
  const [phoneOpen, setPhoneOpen] = useState(false)
  const photoUrl = useRef<string | null>(null)
  const real = recognition === 'claude'


  // Uploaded previews are local object URLs: release them when replaced or when leaving the screen.
  // Camera previews are data: URLs from the capture response and need no release.
  const setPreview = (next: Photo | null) => {
    if (photoUrl.current) URL.revokeObjectURL(photoUrl.current)
    photoUrl.current = next?.url.startsWith('blob:') ? next.url : null
    setPhoto(next)
  }
  useEffect(() => () => { if (photoUrl.current) URL.revokeObjectURL(photoUrl.current) }, [])

  const checkCamera = () => {
    setCameraChecking(true)
    api.cameraStatus().then(setCamera)
      .catch(() => setCamera({ configured: false, available: false, busy: false, message: "Couldn't check the camera. Choose a photo instead." }))
      .finally(() => setCameraChecking(false))
  }
  useEffect(() => {
    if (mode !== 'photo' || stage !== 'choose') return
    checkCamera()
    api.recognitionStatus().then((st) => { setAiStatus(st); if (!st.available) setRecognition('mock') })
      .catch(() => { setAiStatus(null); setRecognition('mock') })
    api.phoneScanStatus().then((st) => setPhoneReady(st.enabled)).catch(() => setPhoneReady(false))
  }, [mode, stage])

  // A photo from the phone joins the same confirmation list as Take photo and Choose photo.
  const phoneResult = (result: ScanResult) => {
    setPhoneOpen(false)
    setPhotoError(null)
    setPreview(result.preview_data_url ? { url: result.preview_data_url, name: 'Photo from your phone', size: result.image.size_bytes } : null)
    applySuggestions(result)
  }

  // On the 1024×600 kiosk the AI results land below the fold: bring them into view once they arrive.
  useEffect(() => {
    if (scan && !scan.simulated) document.querySelector('.ai-results')?.scrollIntoView({ block: 'start', behavior: 'smooth' })
  }, [scan])

  const switchRecognition = (next: Recognition) => {
    if (photoBusy) return
    setRecognition(next); setScan(null); setPhotoError(null)
  }

  // Existing items by the ingredient they count as now (first one wins, as when saving; ADR-039).
  const byKey = useMemo(() => new Map([...inventory].reverse().map((i) => [canonicalKey(i, catalog.ingredients), i])), [inventory, catalog.ingredients])
  const selected = new Set(picks.map((p) => p.key))

  const pickFor = (ing: Ingredient): Pick => ({
    key: ing.id, ingredient_id: ing.id, display_name: ing.name,
    draft: draftFrom(null, ing.default_unit ?? 'each'),
  })

  const toggle = (ing: Ingredient) =>
    setPicks((cur) => (cur.some((p) => p.key === ing.id) ? cur.filter((p) => p.key !== ing.id) : [...cur, pickFor(ing)]))

  const loadSample = () => {
    const add = catalog.ingredients.filter((i) => SAMPLE_SUGGESTIONS.includes(i.id) && !selected.has(i.id))
    setPicks((cur) => [...cur, ...add.map(pickFor)])
  }

  const addTyped = () => {
    const text = typed.trim().replace(/\s+/g, ' ')
    if (!text) return
    if (text.length > 80) { setTypedNote('Please keep names under 80 characters.'); return }
    const ing = lookupIngredient(text, catalog.ingredients)
    const key = ing ? ing.id : `name:${cleanText(text)}`
    if (selected.has(key)) { setTypedNote(`"${ing?.name ?? text}" is already selected.`); setTyped(''); return }
    setPicks((cur) => [...cur, ing ? pickFor(ing) : { key, ingredient_id: null, display_name: text, draft: draftFrom(null, 'each') }])
    setTypedNote(ing ? `Matched "${text}" to catalog ingredient "${ing.name}".` : `"${text}" isn't in the catalog; it will be kept as typed but won't match recipe ingredients.`)
    setTyped('')
  }

  const pickFromCandidate = (c: ScanCandidate, origin: 'demo' | 'ai'): Pick => {
    const key = candKey(c)
    const ing = c.ingredient_id ? catalog.ingredients.find((i) => i.id === c.ingredient_id) : undefined
    // Already in My Kitchen: start from its current amount so saving unchanged doesn't erase it.
    return { key, ingredient_id: c.ingredient_id, display_name: c.display_name,
      draft: draftFrom(byKey.get(key)?.quantity ?? null, ing?.default_unit ?? 'each'),
      suggested: true, origin, uncertain: c.certainty === 'uncertain' }
  }

  // Replace earlier photo suggestions; keep everything the user picked or typed themselves.
  // Real AI "uncertain" items are not added automatically: they are listed for the user to tap.
  const applySuggestions = (result: ScanResult) => {
    setScan(result)
    const origin = result.simulated ? 'demo' : 'ai'
    setPicks((cur) => {
        const mine = cur.filter((p) => !p.suggested)
        const taken = new Set(mine.map((p) => p.key))
        const added: Pick[] = []
        for (const c of result.candidates) {
          const key = candKey(c)
          if (taken.has(key) || c.certainty === 'uncertain') continue
          taken.add(key)
          added.push(pickFromCandidate(c, origin))
        }
        return [...mine, ...added]
      })
  }

  const addCandidate = (c: ScanCandidate) => {
    if (selected.has(candKey(c))) return
    setPicks((cur) => [...cur, pickFromCandidate(c, 'ai')])
  }

  const choosePhoto = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''   // allow choosing the same file again
    if (!file || photoBusy) return
    setPhotoError(null); setScan(null)
    if (file.type && !PHOTO_TYPES.includes(file.type)) { setPreview(null); setPhotoError('Unsupported file. Use a JPEG, PNG or WebP photo.'); return }
    if (file.size > PHOTO_MAX_BYTES) { setPreview(null); setPhotoError(`Photo is too large (${mb(file.size)}). The limit is 10 MB.`); return }
    setPreview({ url: URL.createObjectURL(file), name: file.name, size: file.size })
    setPhotoBusy(true); setBusyLabel(real ? 'Analysing photo with AI…' : 'Checking photo…')
    try {
      applySuggestions(await api.scan(real ? await shrinkForAI(file) : file, recognition))
    } catch (err) {
      setPreview(null)
      setPhotoError((err as Error).message)
    } finally { setPhotoBusy(false) }
  }

  const takePhoto = async () => {
    if (photoBusy) return   // one capture at a time (the backend also refuses overlaps with 409)
    setPhotoBusy(true); setBusyLabel(real ? 'Taking photo… hold still, then asking the AI' : 'Taking photo… hold still')
    setPhotoError(null); setScan(null)
    try {
      const result = await api.capture(recognition)
      if (result.preview_data_url) setPreview({ url: result.preview_data_url, name: 'Camera photo', size: result.image.size_bytes })
      applySuggestions(result)
    } catch (err) {
      setPhotoError((err as Error).message)
      checkCamera()   // e.g. the camera was disconnected: update the button state
    } finally { setPhotoBusy(false) }
  }

  const updateDraft = (key: string, draft: QuantityDraft) => {
    setPicks((cur) => cur.map((p) => (p.key === key ? { ...p, draft } : p)))
    setErrors((e) => { const { [key]: _, ...rest } = e; return rest })
  }

  const save = () => {
    const errs: Record<string, string> = {}
    const items = picks.map((p) => {
      const q = draftToQuantity(p.draft)
      if (typeof q === 'string') { errs[p.key] = q; return null }
      const existing = byKey.get(p.key)
      return {
        ingredient_id: p.ingredient_id, display_name: p.display_name, availability: 'available' as const,
        quantity: q, low_stock_threshold: existing?.low_stock_threshold ?? null,
      }
    })
    setErrors(errs)
    if (Object.keys(errs).length) return
    saveItems(items.filter((x) => x !== null))
    setSavedCount(items.length)
    setSavedSuggested(picks.some((p) => p.suggested))
    setSavedFrom({ demo: picks.some((p) => p.origin === 'demo'), ai: picks.some((p) => p.origin === 'ai') })
    setPicks([])
    setPreview(null); setScan(null)   // the photo is not kept after saving
    setStage('saved')
  }

  const steps: { id: Stage; label: string }[] = [
    { id: 'choose', label: 'Choose' }, { id: 'verify', label: 'Verify amounts' }, { id: 'saved', label: 'Saved' },
  ]

  return (
    <div className="screen-body scan fit">
      <ScreenHeader title="Add ingredients" subtitle={mode === 'photo'
        ? (real ? 'Photo with AI suggestions: you confirm everything.' : 'Photo with simulated suggestions: you confirm everything.')
        : 'Simulated scan: you choose what you have.'}>
        <ol className="progress-steps" aria-label="Progress">
          {steps.map((s, i) => (
            <li key={s.id} className={s.id === stage ? 'current' : steps.findIndex((x) => x.id === stage) > i ? 'done' : ''}
              aria-current={s.id === stage ? 'step' : undefined}>
              <span>{i + 1}</span>{s.label}
            </li>
          ))}
        </ol>
      </ScreenHeader>

      {mode === 'photo' && real ? (
        <Banner tone="info" icon="scan" title="REAL AI RECOGNITION (Claude)">
          Your photo is sent to Anthropic's Claude API to identify food. Smart Kitchen Hub doesn't store it.
          AI can be wrong or miss things: you check every ingredient and enter amounts yourself.
        </Banner>
      ) : (
        <Banner tone="demo" icon="scan" title="SIMULATED SCAN">
          {mode === 'photo'
            ? 'Simulated mode: a photo you take or choose is checked and shown, but not analysed. Suggestions are a fixed demo list, the same for every photo. You confirm every ingredient.'
            : 'Nothing here is detected automatically; you pick every ingredient yourself.'}
        </Banner>
      )}

      {catalog.loading && <Loading label="Loading ingredient catalog…" />}
      {catalog.error && <ErrorState message={catalog.error} onRetry={catalog.retry} />}

      {stage === 'choose' && !catalog.loading && (
        <div className="scan-choose">
          {mode === 'photo' ? (
          <div className="panel scan-photo">
            <div className="panel-head">
              <Segmented label="How to add ingredients" value={mode} onChange={setMode}
                options={[{ value: 'list', label: 'Pick from list' }, { value: 'photo', label: 'From a photo' }]} />
              {aiStatus?.available
                ? <Segmented label="Recognition" value={recognition} onChange={switchRecognition}
                    options={[{ value: 'mock', label: 'Simulated demo' }, { value: 'claude', label: 'Real AI (Claude)' }]} />
                : <Badge tone="demo" icon="info">Simulated recognition</Badge>}
            </div>
            {aiStatus && !aiStatus.available && aiStatus.configured && <small className="muted">{aiStatus.message}</small>}
            <div className="photo-row">
              <div className={`photo-frame${photo ? '' : ' is-empty'}`}>
                {photo
                  ? <img src={photo.url} alt={scan && !scan.simulated ? 'Your photo (analysed by AI; not saved)' : 'Your photo (preview only; not analysed)'} />
                  : <span className="muted"><Icon name="scan" size={36} /><br />No photo yet</span>}
              </div>
              <div className="photo-side">
                {camera?.available && (
                  <button type="button" className="btn btn-primary" onClick={takePhoto} disabled={photoBusy}>
                    <Icon name="scan" size={20} /> {photoBusy && busyLabel.startsWith('Taking') ? 'Taking photo…' : photo ? 'Take another photo' : 'Take photo'}
                  </button>
                )}
                <label className={`btn ${camera?.available ? 'btn-secondary' : 'btn-primary'} file-btn${photoBusy ? ' is-busy' : ''}`}>
                  <input type="file" accept={PHOTO_TYPES.join(',')} onChange={choosePhoto} disabled={photoBusy} />
                  <Icon name="plus" size={20} /> {photo ? 'Choose a different photo' : 'Choose photo'}
                </label>
                {phoneReady && (
                  <button type="button" className="btn btn-secondary" onClick={() => { setPhotoError(null); setPhoneOpen(true) }} disabled={photoBusy}>
                    <Icon name="scan" size={20} /> Scan with phone
                  </button>
                )}
                {camera && !camera.available && (
                  <small className="muted camera-note">
                    <Icon name="info" size={16} /> {camera.message}
                    {camera.configured && <button type="button" className="btn btn-ghost" disabled={cameraChecking || photoBusy} onClick={checkCamera}>Check again</button>}
                  </small>
                )}
                <small className="muted">JPEG, PNG or WebP up to 10 MB. {real ? 'Sent to Claude for analysis; not saved.' : 'Shown only on this screen and not saved.'}</small>
                {photo && <small className="muted">{photo.name} · {mb(photo.size)}</small>}
                {photoBusy && <Loading label={busyLabel} />}
                {photoError && <p className="field-error" role="alert">{photoError}</p>}
                {scan && scan.simulated && (
                  <div className="sim-results" role="status">
                    {scan.source === 'camera' && <span>Photo taken with the camera.</span>}
                    {scan.source === 'phone' && <span>Photo from your phone.</span>}
                    <strong>SIMULATED RESULTS — not detected from your photo</strong>
                    <span>{scan.candidates.length} demo suggestions added to Selected. Remove any that are wrong and add what's missing.</span>
                  </div>
                )}
              </div>
            </div>
            {scan && !scan.simulated && (
                <div className="ai-results" role="status">
                  <strong>AI RESULTS{scan.model ? ` · ${scan.model}` : ''}{scan.source === 'phone' ? ' · photo from your phone' : ''}</strong>
                  <span>{scan.notice}</span>
                  {scan.conditions_note && <span><Icon name="info" size={16} /> {scan.conditions_note}</span>}
                  {scan.candidates.length > 0 && (
                    <ul className="ai-list">
                      {scan.candidates.map((c) => {
                        const added = selected.has(candKey(c))
                        return (
                          <li key={candKey(c)}>
                            <span className="ai-item">
                              <strong>{c.display_name}</strong>
                              {c.certainty === 'uncertain' ? <Badge tone="warn">unsure</Badge> : <Badge tone="olive">seen</Badge>}
                              {!c.in_catalog && <Badge tone="neutral">not in catalog</Badge>}
                              {c.evidence && <small>{c.evidence}</small>}
                            </span>
                            {c.certainty === 'uncertain' && !added &&
                              <button type="button" className="btn btn-secondary" onClick={() => addCandidate(c)}><Icon name="plus" size={18} /> Add</button>}
                          </li>
                        )
                      })}
                    </ul>
                  )}
                  {scan.candidates.some((c) => c.certainty === 'uncertain') &&
                    <small>"Seen" items were added to Selected. "Unsure" items are only added if you tap Add.</small>}
                </div>
              )}
            <form className="typed-add" onSubmit={(e) => { e.preventDefault(); addTyped() }}>
              <label htmlFor="typed">Missing something?</label>
              <input id="typed" value={typed} maxLength={80} placeholder="Type an ingredient, e.g. onion" onChange={(e) => setTyped(e.target.value)} />
              <button type="submit" className="btn btn-secondary" disabled={!typed.trim()}><Icon name="plus" size={20} /> Add</button>
            </form>
            {typedNote && <p className="hint" role="status">{typedNote}</p>}
          </div>
          ) : (
          <div className="panel scan-catalog">
            <div className="panel-head">
              <Segmented label="How to add ingredients" value={mode} onChange={setMode}
                options={[{ value: 'list', label: 'Pick from list' }, { value: 'photo', label: 'From a photo' }]} />
              <h2 className="sr-only">Tap what you have</h2>
              <button type="button" className="btn btn-secondary" onClick={loadSample} disabled={!catalog.ingredients.length}>
                Load sample suggestions
              </button>
            </div>
            <p className="hint">“Sample suggestions” is a fixed demo list, not camera or AI output.</p>
            <div className="ingredient-grid">
              {catalog.ingredients.map((ing) => {
                const on = selected.has(ing.id)
                const have = byKey.get(ing.id)
                return (
                  <button key={ing.id} type="button" className={`ing-tile${on ? ' on' : ''}`} aria-pressed={on} onClick={() => toggle(ing)}>
                    <span className="ing-check"><Icon name={on ? 'check' : 'plus'} size={20} /></span>
                    <span className="ing-name">{ing.name}</span>
                    <small>{have ? `In kitchen: ${formatAmount(have.quantity)}` : ing.is_staple ? 'Pantry staple' : ing.category ?? ''}</small>
                  </button>
                )
              })}
            </div>
            <form className="typed-add" onSubmit={(e) => { e.preventDefault(); addTyped() }}>
              <label htmlFor="typed">Something else?</label>
              <input id="typed" value={typed} maxLength={80} placeholder="Type an ingredient, e.g. olive oil" onChange={(e) => setTyped(e.target.value)} />
              <button type="submit" className="btn btn-secondary" disabled={!typed.trim()}><Icon name="plus" size={20} /> Add</button>
            </form>
            {typedNote && <p className="hint" role="status">{typedNote}</p>}
          </div>
          )}

          <aside className="panel scan-selected">
            <h2>Selected <span className="count">{picks.length}</span></h2>
            {picks.length === 0 ? <p className="muted">Nothing selected yet.</p> : (
              <ul className="chip-list">
                {picks.map((p) => (
                  <li key={p.key}>
                    <span className="chip-name">{p.display_name}
                      {(p.origin || p.ingredient_id === null) && (
                        <span className="chip-badges">
                          {p.origin === 'demo' && <Badge tone="demo">demo</Badge>}
                          {p.origin === 'ai' && <Badge tone={p.uncertain ? 'warn' : 'sage'}>{p.uncertain ? 'AI · unsure' : 'AI'}</Badge>}
                          {p.ingredient_id === null && <Badge tone="warn">not in catalog</Badge>}
                        </span>
                      )}
                    </span>
                    <button type="button" className="icon-btn" aria-label={`Remove ${p.display_name}`}
                      onClick={() => setPicks((cur) => cur.filter((x) => x.key !== p.key))}><Icon name="x" size={18} /></button>
                  </li>
                ))}
              </ul>
            )}
            <button type="button" className="btn btn-primary btn-block" disabled={!picks.length} onClick={() => setStage('verify')}>
              Next: verify amounts <Icon name="right" size={20} />
            </button>
          </aside>
        </div>
      )}

      {stage === 'verify' && (
        <div className="panel scan-verify">
          <div className="panel-head">
            <h2>Check each ingredient and its amount</h2>
            <span className="muted">Estimated and unknown amounts are fine — they are saved as such.</span>
          </div>
          <ul className="verify-list scroll-y">
            {picks.map((p) => {
              const existing = byKey.get(p.key)
              return (
                <li key={p.key} className="verify-row">
                  <div className="verify-name">
                    <strong>{p.display_name}</strong>
                    {p.origin === 'demo' && <Badge tone="demo">demo suggestion</Badge>}
                    {p.origin === 'ai' && <Badge tone={p.uncertain ? 'warn' : 'sage'}>{p.uncertain ? 'AI suggestion · unsure' : 'AI suggestion'}</Badge>}
                    {p.ingredient_id === null && <Badge tone="warn">not in catalog</Badge>}
                    {existing && <small className="replace-note">Replaces current: {formatAmount(existing.quantity)}</small>}
                  </div>
                  <QuantityEditor compact value={p.draft} units={catalog.units} error={errors[p.key]} onChange={(d) => updateDraft(p.key, d)} />
                  <button type="button" className="icon-btn" aria-label={`Remove ${p.display_name}`}
                    onClick={() => setPicks((cur) => cur.filter((x) => x.key !== p.key))}><Icon name="trash" size={20} /></button>
                </li>
              )
            })}
          </ul>
          <div className="action-bar">
            <button type="button" className="btn btn-secondary" onClick={() => setStage('choose')}><Icon name="left" size={20} /> Back</button>
            <button type="button" className="btn btn-primary" disabled={!picks.length} onClick={save}>
              <Icon name="check" size={20} /> Save {picks.length} to My Kitchen
            </button>
          </div>
        </div>
      )}

      {stage === 'saved' && (
        <div className="panel scan-saved">
          <span className="big-check"><Icon name="check" size={40} /></span>
          <h2>Saved {savedCount} ingredient{savedCount === 1 ? '' : 's'} to your demo kitchen</h2>
          <p className="muted">Stored only in this browser. {savedSuggested
            ? [savedFrom.ai && 'AI suggestions were checked by you before saving.',
               savedFrom.demo && 'Demo suggestions were simulated (not detected from the photo).',
               'The photo was not kept.'].filter(Boolean).join(' ')
            : 'Nothing was detected by a camera.'}</p>
          <div className="action-row">
            <a className="btn btn-secondary" href={href({ name: 'kitchen' })}>View My Kitchen</a>
            <a className="btn btn-primary" href={href({ name: 'recipes' })}>Find recipes <Icon name="right" size={20} /></a>
            <button type="button" className="btn btn-ghost" onClick={() => setStage('choose')}>Add more</button>
          </div>
        </div>
      )}
      {phoneOpen && <PhoneScanSheet recognition={recognition} onResult={phoneResult} onClose={() => setPhoneOpen(false)} />}
    </div>
  )
}
