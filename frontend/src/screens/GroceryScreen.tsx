// Grocery list (demo data in browser storage). Purchased items are NOT inventory until the user
// explicitly moves them to My Kitchen and confirms the resulting amounts (ADR-011). Marking an item
// purchased offers that move right away (UX-03, ADR-034); skipping keeps the purchase.
import { useMemo, useState } from 'react'
import { api, cleanQuantity } from '../api'
import { Icon } from '../components/Icon'
import { QuantityEditor, draftFrom, draftToQuantity, type QuantityDraft } from '../components/QuantityEditor'
import { Badge, Banner, EmptyState, ScreenHeader, Segmented, Sheet } from '../components/ui'
import { formatAmount, formatRecipeAmount, lookupIngredient } from '../format'
import { useAddToGrocery } from '../hooks'
import { href } from '../router'
import { useStore } from '../state'
import { canonicalKey } from '../inventoryConflicts'
import type { GroceryItem, GroceryTransferLine, Quantity } from '../types'

type Editing = { mode: 'add' } | { mode: 'edit'; item: GroceryItem }

export function GroceryScreen() {
  const { groceries, setGroceries } = useStore()
  const [editing, setEditing] = useState<Editing | null>(null)
  // Items offered for the move to My Kitchen: one just ticked, or all purchased ones not yet moved.
  const [moving, setMoving] = useState<{ ids: string[]; offer: boolean } | null>(null)
  const [confirmClear, setConfirmClear] = useState(false)
  const toBuy = groceries.filter((g) => !g.purchased)
  const bought = groceries.filter((g) => g.purchased)
  const notMoved = bought.filter((g) => !g.transferred_at)

  const toggle = (g: GroceryItem) => {
    if (g.transferred_at) return   // already in My Kitchen: un-ticking and re-ticking must not add it twice
    const now = new Date().toISOString()
    setGroceries((cur) => cur.map((x) => x.id === g.id
      ? { ...x, purchased: !x.purchased, purchased_at: x.purchased ? null : now, updated_at: now } : x))
    if (!g.purchased) setMoving({ ids: [g.id], offer: true })
  }
  const movingItems = moving ? groceries.filter((g) => moving.ids.includes(g.id) && g.purchased && !g.transferred_at) : []

  return (
    <div className="screen-body grocery fit">
      <ScreenHeader title="Grocery list" subtitle={
        <><Badge tone="demo" icon="info">Demo list</Badge> Saved only in this browser · purchased items go to My Kitchen only when you confirm</>
      }>
        <button type="button" className="btn btn-primary" onClick={() => setEditing({ mode: 'add' })}>
          <Icon name="plus" size={20} /> Add item
        </button>
      </ScreenHeader>

      {groceries.length === 0 ? (
        <EmptyState icon="cart" title="Your grocery list is empty"
          action={<div className="action-row">
            <a className="btn btn-secondary" href={href({ name: 'recipes' })}>Find recipes</a>
            <button type="button" className="btn btn-primary" onClick={() => setEditing({ mode: 'add' })}><Icon name="plus" size={20} /> Add item</button>
          </div>}>
          Add items yourself, or use “Add to grocery list” on a recipe to add what you're missing or short of.
        </EmptyState>
      ) : (
        <div className="grocery-columns">
          <section className="panel grocery-panel" aria-labelledby="tobuy-h">
            <div className="panel-head"><h2 id="tobuy-h">To buy <span className="count">{toBuy.length}</span></h2></div>
            {toBuy.length === 0 ? <p className="muted">Everything is checked off.</p> : (
              <ul className="grocery-list scroll-y">
                {toBuy.map((g) => <GroceryRow key={g.id} item={g} onToggle={() => toggle(g)} onEdit={() => setEditing({ mode: 'edit', item: g })} />)}
              </ul>
            )}
          </section>
          <section className="panel grocery-panel" aria-labelledby="bought-h">
            <div className="panel-head">
              <h2 id="bought-h">Purchased <span className="count">{bought.length}</span></h2>
              {bought.length > 0 && (confirmClear
                ? <span className="inline-confirm">
                    <button type="button" className="btn btn-danger" onClick={() => { setGroceries((c) => c.filter((g) => !g.purchased)); setConfirmClear(false) }}>Remove {bought.length}</button>
                    <button type="button" className="btn btn-ghost" onClick={() => setConfirmClear(false)}>Cancel</button>
                  </span>
                : <button type="button" className="btn btn-ghost" onClick={() => setConfirmClear(true)}>Clear</button>)}
            </div>
            {bought.length === 0 ? <p className="muted">Tap the circle next to an item once you've bought it.</p> : (
              <>
                <ul className="grocery-list scroll-y">
                  {bought.map((g) => <GroceryRow key={g.id} item={g} onToggle={() => toggle(g)} onEdit={() => setEditing({ mode: 'edit', item: g })} />)}
                </ul>
                {notMoved.length > 0 && (
                  <div className="move-bar">
                    <p className="hint">{notMoved.length} not in My Kitchen yet. Review amounts before adding.</p>
                    <button type="button" className="btn btn-primary" onClick={() => setMoving({ ids: notMoved.map((g) => g.id), offer: false })}>
                      <Icon name="kitchen" size={20} /> Add to My Kitchen…
                    </button>
                  </div>
                )}
              </>
            )}
          </section>
        </div>
      )}

      {editing && <GrocerySheet editing={editing} onClose={() => setEditing(null)} />}
      {moving && movingItems.length > 0 && <MoveSheet items={movingItems} offer={moving.offer} onClose={() => setMoving(null)} />}
    </div>
  )
}

function GroceryRow({ item, onToggle, onEdit }: { item: GroceryItem; onToggle: () => void; onEdit: () => void }) {
  return (
    <li className={`grocery-row${item.purchased ? ' is-bought' : ''}`}>
      <button type="button" className="check-btn" role="checkbox" aria-checked={item.purchased} disabled={!!item.transferred_at}
        aria-label={item.transferred_at ? `${item.display_name}: purchased and added to My Kitchen`
          : `${item.purchased ? 'Mark not purchased' : 'Mark purchased'}: ${item.display_name}`} onClick={onToggle}>
        {item.purchased && <Icon name="check" size={22} />}
      </button>
      <div className="grocery-text">
        <strong>{item.display_name}</strong>
        <span className="grocery-qty">{item.quantity.amount === null && !item.quantity.display_text ? 'No amount' : formatRecipeAmount(item.quantity)}</span>
        <span className="grocery-meta">
          {item.transferred_at && <Badge tone="sage" icon="kitchen">In My Kitchen</Badge>}
          {item.recipe_title && <span>{item.source === 'recipe_shortfall' ? 'Short for' : 'For'} {item.recipe_title}</span>}
          {item.ingredient_id === null && <Badge tone="warn">not in catalog</Badge>}
          {item.note && item.source !== 'recipe_shortfall' && <span className="muted">{item.note}</span>}
        </span>
      </div>
      <button type="button" className="icon-btn" aria-label={`Edit ${item.display_name}`} onClick={onEdit}><Icon name="edit" size={20} /></button>
    </li>
  )
}

function GrocerySheet({ editing, onClose }: { editing: Editing; onClose: () => void }) {
  const { catalog, setGroceries } = useStore()
  const addToGrocery = useAddToGrocery()
  const item = editing.mode === 'edit' ? editing.item : null
  const [name, setName] = useState(item?.display_name ?? '')
  const [draft, setDraft] = useState<QuantityDraft>(draftFrom(item?.quantity, 'each'))
  const [error, setError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [busy, setBusy] = useState(false)
  const match = lookupIngredient(name, catalog.ingredients)

  const submit = async () => {
    const display = name.trim().replace(/\s+/g, ' ')
    if (!display) return setError('Enter a name.')
    if (display.length > 80) return setError('Keep the name under 80 characters.')
    const q = draftToQuantity(draft)
    if (typeof q === 'string') return setError(q)
    // Keep the recipe's wording ("1 small") only if the amount wasn't changed.
    const keepText = item && item.quantity.amount === q.amount && item.quantity.unit === q.unit && item.quantity.accuracy === q.accuracy
    const quantity: Quantity = { ...q, display_text: keepText ? item!.quantity.display_text ?? null : null }
    const ingredient_id = match?.id ?? null
    if (item) {
      const now = new Date().toISOString()
      setGroceries((cur) => cur.map((g) => g.id === item.id ? { ...g, display_name: display, ingredient_id, quantity, updated_at: now } : g))
      onClose()
      return
    }
    setBusy(true)
    try {
      await addToGrocery([{ ingredient_id, display_name: match ? match.name : display, quantity, source: 'manual', recipe_id: null, recipe_title: null, note: null }])
      onClose()
    } catch (e) {
      setError((e as Error).message)
    } finally { setBusy(false) }
  }

  return (
    <Sheet title={item ? `Edit ${item.display_name}` : 'Add to grocery list'} onClose={onClose} footer={
      <>
        {item && (confirmDelete
          ? <button type="button" className="btn btn-danger" onClick={() => { setGroceries((c) => c.filter((g) => g.id !== item.id)); onClose() }}>Confirm remove</button>
          : <button type="button" className="btn btn-ghost danger-text" onClick={() => setConfirmDelete(true)}><Icon name="trash" size={20} /> Remove</button>)}
        <span className="spacer" />
        <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
        <button type="button" className="btn btn-primary" disabled={busy} onClick={submit}><Icon name="check" size={20} /> Save</button>
      </>
    }>
      <div className="form-grid single">
        <div className="field">
          <label htmlFor="grocery-name">Item</label>
          <input id="grocery-name" list="grocery-catalog" value={name} maxLength={80} placeholder="e.g. garlic"
            onChange={(e) => { setName(e.target.value); setError(null) }} />
          <datalist id="grocery-catalog">{catalog.ingredients.map((i) => <option key={i.id} value={i.name} />)}</datalist>
          <small className="muted">{name.trim() ? (match ? `Catalog ingredient: ${match.name}` : 'Not in catalog — kept as typed.') : ' '}</small>
        </div>
        <div className="field">
          <span className="label">Amount (optional)</span>
          <QuantityEditor value={draft} units={catalog.units} onChange={(d) => { setDraft(d); setError(null) }} />
        </div>
      </div>
      {error && <p className="field-error" role="alert">{error}</p>}
    </Sheet>
  )
}

// ------------------------------------------------------------- move purchased → My Kitchen
// The backend decides per item: new, added (compatible amounts summed), restock (was used up) or
// conflict (unknown amount or incompatible units: the user picks which amount to keep). ADR-034.
const STATUS_TEXT: Record<GroceryTransferLine['status'], string> = {
  new: 'New in My Kitchen', added: 'Added to what you have', restock: 'Restocked (was used up)',
  conflict: "Amounts can't be added", already_transferred: 'Already in My Kitchen',
}

function MoveSheet({ items, offer, onClose }: { items: GroceryItem[]; offer: boolean; onClose: () => void }) {
  const { catalog, inventory, mergeServerInventory, setGroceries, notify } = useStore()
  const byKey = useMemo(() => new Map([...inventory].reverse().map((i) => [canonicalKey(i, catalog.ingredients), i])), [inventory, catalog.ingredients])
  const [stage, setStage] = useState<'amounts' | 'review'>('amounts')
  const [drafts, setDrafts] = useState<Record<string, QuantityDraft>>(
    () => Object.fromEntries(items.map((g) => [g.id, draftFrom(g.quantity, byKey.get(canonicalKey(g, catalog.ingredients))?.quantity.unit ?? 'each')])))
  const [selected, setSelected] = useState<Set<string>>(() => new Set(items.map((g) => g.id)))
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [lines, setLines] = useState<GroceryTransferLine[]>([])
  const [choices, setChoices] = useState<Record<string, 'keep' | 'replace'>>({})
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)
  const chosen = items.filter((g) => selected.has(g.id))

  const payload = () => {
    const errs: Record<string, string> = {}
    const out = []
    for (const g of chosen) {
      const q = draftToQuantity(drafts[g.id])
      if (typeof q === 'string') errs[g.id] = q
      else out.push({ grocery_id: g.id, ingredient_id: g.ingredient_id, display_name: g.display_name,
        quantity: cleanQuantity({ ...q, display_text: null }), already_transferred: !!g.transferred_at })
    }
    setErrors(errs)
    return Object.keys(errs).length ? null : out
  }

  const review = async () => {
    const body = payload()
    if (!body || !body.length) return
    setBusy(true); setFailure(null)
    try {
      const res = await api.groceryTransfer(inventory, body)
      setLines(res.lines)
      setChoices(Object.fromEntries(res.lines.filter((l) => l.status === 'conflict').map((l) => [l.grocery_id, 'keep' as const])))
      setStage('review')
    } catch (e) {
      setFailure((e as Error).message)
    } finally { setBusy(false) }
  }

  const confirm = async () => {
    const body = payload()
    if (!body) return
    setBusy(true); setFailure(null)
    try {
      // Recomputed with the user's choices against the current inventory, then applied.
      const res = await api.groceryTransfer(inventory, body, choices)
      mergeServerInventory(res.inventory)
      const moved = new Set(res.lines.filter((l) => l.status !== 'already_transferred').map((l) => l.grocery_id))
      const now = new Date().toISOString()
      setGroceries((cur) => cur.map((g) => moved.has(g.id) ? { ...g, transferred_at: now, updated_at: now } : g))
      notify(`Added ${moved.size} item${moved.size === 1 ? '' : 's'} to My Kitchen. Recipe matches are updated.`)
      onClose()
    } catch (e) {
      setFailure((e as Error).message)
    } finally { setBusy(false) }
  }

  const single = items.length === 1
  const title = stage === 'review' ? 'Confirm changes to My Kitchen'
    : single ? `Add ${items[0].display_name} to My Kitchen?` : 'Add purchased items to My Kitchen'
  return (
    <Sheet title={title} onClose={onClose} footer={
      stage === 'amounts' ? (
        <>
          <span className="hint">{offer ? 'Stays in Purchased either way' : 'Step 1 of 2 · check what you bought'}</span>
          <span className="spacer" />
          <button type="button" className="btn btn-secondary" onClick={onClose}>{offer ? 'Not now' : 'Cancel'}</button>
          <button type="button" className="btn btn-primary" disabled={busy || !chosen.length} onClick={review}>Review <Icon name="right" size={20} /></button>
        </>
      ) : (
        <>
          <button type="button" className="btn btn-secondary" onClick={() => setStage('amounts')}><Icon name="left" size={20} /> Back</button>
          <span className="spacer" />
          <button type="button" className="btn btn-primary" disabled={busy} onClick={confirm}><Icon name="check" size={20} /> Add to My Kitchen</button>
        </>
      )
    }>
      {failure && <Banner tone="danger" icon="alert" title="Couldn't update My Kitchen">{failure}</Banner>}
      {stage === 'amounts' ? (
        <ul className="move-list">
          {items.map((g) => {
            const existing = byKey.get(canonicalKey(g, catalog.ingredients))
            return (
              <li key={g.id} className={selected.has(g.id) ? '' : 'is-off'}>
                {single ? <strong>{g.display_name}</strong> : (
                  <label className="check-row">
                    <input type="checkbox" checked={selected.has(g.id)} onChange={(e) => setSelected((s) => {
                      const n = new Set(s); if (e.target.checked) n.add(g.id); else n.delete(g.id); return n
                    })} />
                    <strong>{g.display_name}</strong>
                  </label>
                )}
                <small className="muted">{existing ? `In My Kitchen: ${existing.availability === 'out' ? 'used up' : formatAmount(existing.quantity)}` : 'Not in My Kitchen yet'}
                  {' · '}Amount you bought (choose Unknown if you're not sure):</small>
                {selected.has(g.id) && (
                  <QuantityEditor compact value={drafts[g.id]} units={catalog.units} error={errors[g.id]}
                    onChange={(d) => { setDrafts((x) => ({ ...x, [g.id]: d })); setErrors((x) => ({ ...x, [g.id]: '' })) }} />
                )}
              </li>
            )
          })}
        </ul>
      ) : (
        <ul className="move-list">
          {lines.map((l) => (
            <li key={l.grocery_id}>
              <strong>{l.display_name}</strong> <span className="muted">· {STATUS_TEXT[l.status]}</span>
              {l.status === 'new' && <p>My Kitchen: <b>{formatAmount(l.incoming)}</b></p>}
              {l.status === 'restock' && <p>Was used up → <b>{formatAmount(l.incoming)}</b></p>}
              {l.status === 'added' && l.before && l.after && <p>{formatAmount(l.before)} + {formatAmount(l.incoming)} → <b>{formatAmount(l.after)}</b></p>}
              {l.status === 'conflict' && l.before && (
                <>
                  <p className="warn-text"><Icon name="alert" size={18} /> {l.reason}. Kitchen has {formatAmount(l.before)}; you bought {formatAmount(l.incoming)}.</p>
                  <Segmented label={`What to keep for ${l.display_name}`} value={choices[l.grocery_id] ?? 'keep'}
                    onChange={(choice) => setChoices((x) => ({ ...x, [l.grocery_id]: choice }))}
                    options={[{ value: 'keep', label: 'Keep kitchen amount' }, { value: 'replace', label: 'Use amount bought' }]} />
                </>
              )}
              {(l.status === 'new' || l.status === 'restock' || (l.status === 'conflict' && choices[l.grocery_id] === 'replace'))
                && l.incoming.amount === null && <p className="hint">Amount unknown: recipes will show it as on hand, but not as enough.</p>}
            </li>
          ))}
        </ul>
      )}
    </Sheet>
  )
}
