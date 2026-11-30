// Scan: the user picks ingredients from the catalog, or chooses a photo and gets SIMULATED suggestions
// (MockVision ignores the photo, ADR-035). Either way they verify the list, enter exact / estimated /
// unknown amounts, then explicitly save to demo inventory. The photo is shown locally and never stored.
import { useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react'
import { api } from '../api'
import { Icon } from '../components/Icon'
import { QuantityEditor, draftFrom, draftToQuantity, type QuantityDraft } from '../components/QuantityEditor'
import { Badge, Banner, ErrorState, Loading, ScreenHeader, Segmented } from '../components/ui'
import { cleanText, formatAmount, lookupIngredient } from '../format'
import { href } from '../router'
import { itemKey, useStore } from '../state'
import type { CameraStatus, Ingredient, ScanResult } from '../types'

interface Pick {
  key: string
  ingredient_id: string | null
  display_name: string
  draft: QuantityDraft
  /** Came from a (simulated) photo suggestion rather than the user's own choice. */
  suggested?: boolean
}

// Checked again by the backend, which is authoritative (file signature, not type or name).
const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const PHOTO_MAX_BYTES = 10 * 1024 * 1024
const mb = (n: number) => (n < 1_048_576 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1_048_576).toFixed(1)} MB`)

interface Photo { url: string; name: string; size: number }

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
  const photoUrl = useRef<string | null>(null)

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
  useEffect(() => { if (mode === 'photo' && stage === 'choose') checkCamera() }, [mode, stage])

  const byKey = useMemo(() => new Map(inventory.map((i) => [itemKey(i), i])), [inventory])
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

  // Replace earlier photo suggestions; keep everything the user picked or typed themselves.
  const applySuggestions = (result: ScanResult) => {
    setScan(result)
    setPicks((cur) => {
        const mine = cur.filter((p) => !p.suggested)
        const taken = new Set(mine.map((p) => p.key))
        const added: Pick[] = []
        for (const c of result.candidates) {
          const key = c.ingredient_id ?? `name:${cleanText(c.display_name)}`
          if (taken.has(key)) continue
          taken.add(key)
          const ing = c.ingredient_id ? catalog.ingredients.find((i) => i.id === c.ingredient_id) : undefined
          // Already in My Kitchen: start from its current amount so saving unchanged doesn't erase it.
          added.push({ key, ingredient_id: c.ingredient_id, display_name: c.display_name,
            draft: draftFrom(byKey.get(key)?.quantity ?? null, ing?.default_unit ?? 'each'), suggested: true })
        }
        return [...mine, ...added]
      })
  }

  const choosePhoto = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''   // allow choosing the same file again
    if (!file || photoBusy) return
    setPhotoError(null); setScan(null)
    if (file.type && !PHOTO_TYPES.includes(file.type)) { setPreview(null); setPhotoError('Unsupported file. Use a JPEG, PNG or WebP photo.'); return }
    if (file.size > PHOTO_MAX_BYTES) { setPreview(null); setPhotoError(`Photo is too large (${mb(file.size)}). The limit is 10 MB.`); return }
    setPreview({ url: URL.createObjectURL(file), name: file.name, size: file.size })
    setPhotoBusy(true); setBusyLabel('Checking photo…')
    try {
      applySuggestions(await api.scan(file))
    } catch (err) {
      setPreview(null)
      setPhotoError((err as Error).message)
    } finally { setPhotoBusy(false) }
  }

  const takePhoto = async () => {
    if (photoBusy) return   // one capture at a time (the backend also refuses overlaps with 409)
    setPhotoBusy(true); setBusyLabel('Taking photo… hold still'); setPhotoError(null); setScan(null)
    try {
      const result = await api.capture()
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
    setPicks([])
    setPreview(null); setScan(null)   // the photo is not kept after saving
    setStage('saved')
  }

  const steps: { id: Stage; label: string }[] = [
    { id: 'choose', label: 'Choose' }, { id: 'verify', label: 'Verify amounts' }, { id: 'saved', label: 'Saved' },
  ]

  return (
    <div className="screen-body scan fit">
      <ScreenHeader title="Add ingredients" subtitle={mode === 'photo' ? 'Photo with simulated suggestions: you confirm everything.' : 'Simulated scan: you choose what you have.'}>
        <ol className="progress-steps" aria-label="Progress">
          {steps.map((s, i) => (
            <li key={s.id} className={s.id === stage ? 'current' : steps.findIndex((x) => x.id === stage) > i ? 'done' : ''}
              aria-current={s.id === stage ? 'step' : undefined}>
              <span>{i + 1}</span>{s.label}
            </li>
          ))}
        </ol>
      </ScreenHeader>

      <Banner tone="demo" icon="scan" title="SIMULATED SCAN">
        {mode === 'photo'
          ? 'No AI recognition is connected yet. A photo you take or choose is checked and shown, but not analysed: suggestions are a fixed demo list, the same for every photo. You confirm every ingredient.'
          : 'No AI recognition is connected. Nothing here is detected automatically; you pick every ingredient yourself.'}
      </Banner>

      {catalog.loading && <Loading label="Loading ingredient catalog…" />}
      {catalog.error && <ErrorState message={catalog.error} onRetry={catalog.retry} />}

      {stage === 'choose' && !catalog.loading && (
        <div className="scan-choose">
          {mode === 'photo' ? (
          <div className="panel scan-photo">
            <div className="panel-head">
              <Segmented label="How to add ingredients" value={mode} onChange={setMode}
                options={[{ value: 'list', label: 'Pick from list' }, { value: 'photo', label: 'From a photo' }]} />
              <Badge tone="demo" icon="info">Simulated recognition</Badge>
            </div>
            <div className="photo-row">
              <div className={`photo-frame${photo ? '' : ' is-empty'}`}>
                {photo
                  ? <img src={photo.url} alt="Your photo (preview only; not analysed)" />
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
                {camera && !camera.available && (
                  <small className="muted camera-note">
                    <Icon name="info" size={16} /> {camera.message}
                    {camera.configured && <button type="button" className="btn btn-ghost" disabled={cameraChecking || photoBusy} onClick={checkCamera}>Check again</button>}
                  </small>
                )}
                <small className="muted">JPEG, PNG or WebP up to 10 MB. Shown only on this screen and not saved.</small>
                {photo && <small className="muted">{photo.name} · {mb(photo.size)}</small>}
                {photoBusy && <Loading label={busyLabel} />}
                {photoError && <p className="field-error" role="alert">{photoError}</p>}
                {scan && (
                  <div className="sim-results" role="status">
                    {scan.source === 'camera' && <span>Photo taken with the camera.</span>}
                    <strong>SIMULATED RESULTS — not detected from your photo</strong>
                    <span>{scan.candidates.length} demo suggestions added to Selected. Remove any that are wrong and add what's missing.</span>
                  </div>
                )}
              </div>
            </div>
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
                      {(p.suggested || p.ingredient_id === null) && (
                        <span className="chip-badges">
                          {p.suggested && <Badge tone="demo">demo</Badge>}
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
                    {p.suggested && <Badge tone="demo">demo suggestion</Badge>}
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
            ? 'Photo suggestions were simulated (not detected from the photo), and the photo was not kept.'
            : 'Nothing was detected by a camera.'}</p>
          <div className="action-row">
            <a className="btn btn-secondary" href={href({ name: 'kitchen' })}>View My Kitchen</a>
            <a className="btn btn-primary" href={href({ name: 'recipes' })}>Find recipes <Icon name="right" size={20} /></a>
            <button type="button" className="btn btn-ghost" onClick={() => setStage('choose')}>Add more</button>
          </div>
        </div>
      )}
    </div>
  )
}
