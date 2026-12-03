// My Kitchen: demo inventory (browser storage). Low-stock state comes from the backend
// and is shown only when a threshold and a comparable amount exist.
import { useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { Icon } from '../components/Icon'
import { UndoBanner } from '../components/UndoBanner'
import { QuantityEditor, UnitSelect, draftFrom, draftToQuantity, type QuantityDraft } from '../components/QuantityEditor'
import { AccuracyBadge, Badge, Banner, EmptyState, ScreenHeader, Segmented, Sheet } from '../components/ui'
import { cleanText, formatAmount, lookupIngredient, parseAmount } from '../format'
import { canonicalId, canonicalKey, findConflicts, type Conflict } from '../inventoryConflicts'
import { href } from '../router'
import { useStore } from '../state'
import type { Availability, InventoryItem, Quantity, QuantityCombineResult, StockStatus } from '../types'

type Editing = { mode: 'add' } | { mode: 'edit'; item: InventoryItem }

export function KitchenScreen() {
  const { inventory, catalog } = useStore()
  const [editing, setEditing] = useState<Editing | null>(null)
  const [stock, setStock] = useState<Map<string, StockStatus>>(new Map())
  const [stockError, setStockError] = useState<string | null>(null)

  useEffect(() => {
    if (!inventory.length) { setStock(new Map()); return }
    let live = true
    api.stockStatus(inventory)
      .then((rows) => { if (live) { setStock(new Map(rows.map((r) => [r.id ?? '', r]))); setStockError(null) } })
      .catch((e: Error) => live && setStockError(e.message))
    return () => { live = false }
  }, [inventory])

  const sorted = useMemo(
    () => [...inventory].sort((a, b) =>
      (a.availability === 'out' ? 1 : 0) - (b.availability === 'out' ? 1 : 0) || a.display_name.localeCompare(b.display_name)),
    [inventory],
  )
  const lowCount = [...stock.values()].filter((s) => s.status === 'low').length
  // Items saved before the catalog grew that now count as the same ingredient (ADR-039).
  const conflicts = useMemo(() => findConflicts(inventory, catalog.ingredients), [inventory, catalog.ingredients])
  const conflicted = new Set(conflicts.flatMap((c) => c.items.map((i) => i.id)))
  const [resolving, setResolving] = useState<string | null>(null)
  const resolvingConflict = conflicts.find((c) => c.ingredient.id === resolving) ?? null
  const notInCatalog = (item: InventoryItem) =>
    catalog.ingredients.length ? canonicalId(item, catalog.ingredients) === null : item.ingredient_id === null

  return (
    <div className="screen-body kitchen">
      <ScreenHeader title="My Kitchen" subtitle={
        <><Badge tone="demo" icon="info">Demo inventory</Badge> Saved only in this browser{inventory.length ? ` · ${inventory.length} item${inventory.length === 1 ? '' : 's'}` : ''}{lowCount ? ` · ${lowCount} low` : ''}</>
      }>
        <a className="btn btn-secondary" href={href({ name: 'scan' })}><Icon name="scan" size={20} /> Simulated scan</a>
        <button type="button" className="btn btn-primary" onClick={() => setEditing({ mode: 'add' })} disabled={!catalog.units.length}>
          <Icon name="plus" size={20} /> Add item
        </button>
      </ScreenHeader>

      <UndoBanner />
      {stockError && <Banner tone="warn" icon="alert" title="Low-stock status unavailable">{stockError}</Banner>}
      {conflicts.map((c) => (
        <Banner key={c.ingredient.id} tone="warn" icon="alert" title={`${c.items.length} items now count as ${c.ingredient.name}`}
          action={<button type="button" className="btn btn-secondary" onClick={() => setResolving(c.ingredient.id)}>Choose…</button>}>
          The ingredient list grew, so {c.items.map((i) => `“${i.display_name}”`).join(' and ')} are now the same ingredient.
          Until you choose, recipes treat {c.ingredient.name} as “have it, amount not checked” and nothing is deducted from these items.
        </Banner>
      ))}

      {inventory.length === 0 ? (
        <EmptyState icon="kitchen" title="Your kitchen is empty"
          action={<a className="btn btn-primary" href={href({ name: 'scan' })}>Add ingredients</a>}>
          Add ingredients with the simulated scan or the “Add item” button.
        </EmptyState>
      ) : (
        <ul className="inventory-grid">
          {sorted.map((item) => {
            const s = stock.get(item.id)
            return (
              <li key={item.id}>
                <button type="button" className={`inv-card${item.availability === 'out' ? ' is-out' : ''}`}
                  onClick={() => setEditing({ mode: 'edit', item })} aria-label={`Edit ${item.display_name}`}>
                  <span className="inv-top">
                    <strong className="inv-name">{item.display_name}</strong>
                    <Icon name="edit" size={20} className="inv-edit" />
                  </span>
                  <span className="inv-amount">{item.availability === 'out' ? 'Used up' : item.quantity.amount === null ? 'Have it' : formatAmount(item.quantity)}</span>
                  <span className="inv-badges">
                    {item.availability === 'available' && <AccuracyBadge accuracy={item.quantity.accuracy} />}
                    {s?.status === 'low' && <Badge tone="warn" icon="alert">Low stock</Badge>}
                    {s?.status === 'out' && <Badge tone="danger">Out</Badge>}
                    {s?.status === 'ok' && <Badge tone="olive" icon="check">Stocked</Badge>}
                    {item.unlinked ? <Badge tone="neutral">Kept separate</Badge>
                      : conflicted.has(item.id) ? <Badge tone="warn" icon="alert">Needs a choice</Badge>
                      : notInCatalog(item) && <Badge tone="warn">not in catalog</Badge>}
                  </span>
                  {item.low_stock_threshold && s?.status === 'unknown' && <small className="muted">{s.reason}</small>}
                </button>
              </li>
            )
          })}
        </ul>
      )}

      {editing && <ItemSheet editing={editing} onClose={() => setEditing(null)} />}
      {resolvingConflict && <ConflictSheet conflict={resolvingConflict} onClose={() => setResolving(null)} />}
    </div>
  )
}

const amountText = (i: InventoryItem) =>
  i.availability === 'out' ? 'used up' : i.quantity.amount === null ? 'amount unknown' : formatAmount(i.quantity)

/**
 * Resolve items that now count as the same ingredient (ADR-039). Nothing changes until the user confirms.
 * Combine: only two available items whose amounts the backend can add (same kind of unit, both known).
 * Keep separate: one item counts for recipes; the others stay in My Kitchen, unlinked from the catalog.
 */
function ConflictSheet({ conflict, onClose }: { conflict: Conflict; onClose: () => void }) {
  const { resolveConflict, notify } = useStore()
  const { ingredient, items } = conflict
  // Prefer keeping the item already linked to the catalog (newest scans), else the oldest.
  const keep = items.find((i) => i.ingredient_id === ingredient.id) ?? items[0]
  const others = items.filter((i) => i.id !== keep.id)
  const [mode, setMode] = useState<'combine' | 'separate'>('separate')
  const [primary, setPrimary] = useState(keep.id)
  const [combine, setCombine] = useState<QuantityCombineResult | null>(null)
  const [combineError, setCombineError] = useState<string | null>(null)

  const twoAvailable = items.length === 2 && items.every((i) => i.availability === 'available')
  useEffect(() => {
    if (!twoAvailable) return
    let live = true
    api.combine([{ existing: keep.quantity, incoming: others[0].quantity }])
      .then(([r]) => { if (live) { setCombine(r); if (r.combinable) setMode('combine') } })
      .catch((e: Error) => live && setCombineError(e.message))
    return () => { live = false }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const canCombine = twoAvailable && !!combine?.combinable && !!combine.result
  const whyNot = items.length !== 2 ? 'Combining works for two items at a time; keep one and mark the others separate.'
    : !twoAvailable ? 'One of these is marked used up, so the amounts can’t simply be added.'
    : combineError ? `Couldn’t check the amounts: ${combineError}`
    : combine && !combine.combinable ? combine.reason : null

  const confirm = () => {
    if (mode === 'combine' && canCombine) {
      resolveConflict({
        update: [{ ...keep, ingredient_id: ingredient.id, unlinked: false, quantity: combine!.result!,
          low_stock_threshold: keep.low_stock_threshold ?? others[0].low_stock_threshold }],
        remove: [others[0].id],
      })
      notify(`Combined “${others[0].display_name}” into “${keep.display_name}”: ${formatAmount(combine!.result!)}.`)
    } else {
      resolveConflict({
        update: items.map((i) => (i.id === primary
          ? { ...i, ingredient_id: ingredient.id, unlinked: false }
          : { ...i, ingredient_id: null, unlinked: true })),
        remove: [],
      })
      const chosen = items.find((i) => i.id === primary)!
      notify(`“${chosen.display_name}” now counts as ${ingredient.name}. The others stay in My Kitchen, kept separate.`)
    }
    onClose()
  }

  return (
    <Sheet title={`Choose how to keep ${ingredient.name}`} onClose={onClose} footer={
      <>
        <span className="spacer" />
        <button type="button" className="btn btn-secondary" onClick={onClose}>Not now</button>
        <button type="button" className="btn btn-primary" onClick={confirm} disabled={mode === 'combine' && !canCombine}>
          <Icon name="check" size={20} /> {mode === 'combine' ? 'Combine' : 'Keep separate'}
        </button>
      </>
    }>
      <p className="muted">These items in My Kitchen now count as the same ingredient:</p>
      <ul className="conflict-items">
        {items.map((i) => <li key={i.id}><strong>{i.display_name}</strong> <span className="muted">· {amountText(i)}</span></li>)}
      </ul>
      <Segmented label="How to keep them" value={mode} onChange={setMode}
        options={[{ value: 'combine', label: 'Combine into one' }, { value: 'separate', label: 'Keep separate' }]} />
      {mode === 'combine' ? (
        canCombine
          ? <p className="conflict-result">{formatAmount(keep.quantity)} + {formatAmount(others[0].quantity)} → <b>{formatAmount(combine!.result!)}</b>
              <span className="muted"> as “{keep.display_name}”. “{others[0].display_name}” is merged into it.</span></p>
          : <p className="field-error" role="status">{whyNot ?? 'Checking the amounts…'} Choose “Keep separate” instead, or edit an amount first.</p>
      ) : (
        <fieldset className="conflict-choice">
          <legend>Which one should count as {ingredient.name} for recipes?</legend>
          {items.map((i) => (
            <label key={i.id} className="check-row">
              <input type="radio" name="primary" checked={primary === i.id} onChange={() => setPrimary(i.id)} />
              {i.display_name} <span className="muted">· {amountText(i)}</span>
            </label>
          ))}
          <small className="muted">The other{items.length > 2 ? 's stay' : ' stays'} in My Kitchen with {items.length > 2 ? 'their' : 'its'} amount, marked “Kept separate”, and won’t be used for recipes.</small>
        </fieldset>
      )}
    </Sheet>
  )
}

function ItemSheet({ editing, onClose }: { editing: Editing; onClose: () => void }) {
  const { catalog, inventory, saveItems, updateItem, removeItem } = useStore()
  const item = editing.mode === 'edit' ? editing.item : null
  const [name, setName] = useState(item?.display_name ?? '')
  const [availability, setAvailability] = useState<Availability>(item?.availability ?? 'available')
  const [draft, setDraft] = useState<QuantityDraft>(draftFrom(item?.quantity, 'g'))
  const [useThreshold, setUseThreshold] = useState(!!item?.low_stock_threshold)
  const [thAmount, setThAmount] = useState(item?.low_stock_threshold?.amount ?? '')
  const [thUnit, setThUnit] = useState(item?.low_stock_threshold?.unit ?? item?.quantity.unit ?? 'g')
  const [error, setError] = useState<string | null>(null)
  const [qtyError, setQtyError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)

  const match = lookupIngredient(name, catalog.ingredients)
  // When adding, default the unit to the catalog's usual unit once an ingredient is recognised.
  useEffect(() => {
    if (!item && match?.default_unit && draft.amount === '') setDraft((d) => ({ ...d, unit: match.default_unit! }))
  }, [match?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const submit = () => {
    const display = name.trim().replace(/\s+/g, ' ')
    if (!display) return setError('Enter a name.')
    if (display.length > 80) return setError('Keep the name under 80 characters.')
    // Editing without renaming keeps the item's link as it is (old saved items may need a choice first, ADR-039).
    const sameName = !!item && cleanText(display) === cleanText(item.display_name)
    const ingredient_id = sameName ? item!.ingredient_id : item?.unlinked ? null : match?.id ?? null
    if (!sameName) {
      const key = canonicalKey({ ingredient_id, display_name: display, unlinked: item?.unlinked }, catalog.ingredients)
      const clash = inventory.find((x) => x.id !== item?.id && canonicalKey(x, catalog.ingredients) === key)
      if (clash) return setError(`“${clash.display_name}” is already in your kitchen${
        clash.display_name.toLowerCase() === display.toLowerCase() ? '' : ` (it counts as the same ingredient)`}. Edit that item instead.`)
    }
    const q = draftToQuantity(draft)
    if (typeof q === 'string') return setQtyError(q)
    let threshold: Quantity | null = null
    if (useThreshold) {
      const amt = parseAmount(thAmount)
      if (!amt) return setError('Low-stock alert: enter a number greater than 0.')
      threshold = { amount: amt, unit: thUnit, accuracy: 'exact' }
    }
    const fields = { ingredient_id, display_name: match && !item ? match.name : display, availability, quantity: q, low_stock_threshold: threshold }
    if (item) updateItem({ ...item, ...fields })
    else saveItems([fields])
    onClose()
  }

  return (
    <Sheet title={item ? `Edit ${item.display_name}` : 'Add an item'} onClose={onClose} footer={
      <>
        {item && (confirmDelete
          ? <button type="button" className="btn btn-danger" onClick={() => { removeItem(item.id); onClose() }}>Confirm remove</button>
          : <button type="button" className="btn btn-ghost danger-text" onClick={() => setConfirmDelete(true)}><Icon name="trash" size={20} /> Remove</button>)}
        <span className="spacer" />
        <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
        <button type="button" className="btn btn-primary" onClick={submit}><Icon name="check" size={20} /> Save</button>
      </>
    }>
      <div className="form-grid">
        <div className="field">
          <label htmlFor="item-name">Ingredient</label>
          <input id="item-name" list="catalog-names" value={name} maxLength={80} placeholder="e.g. rice"
            onChange={(e) => { setName(e.target.value); setError(null) }} />
          <datalist id="catalog-names">{catalog.ingredients.map((i) => <option key={i.id} value={i.name} />)}</datalist>
          <small className="muted">{item?.unlinked ? 'Kept separate from the catalog — not used for recipes.'
            : name.trim() ? (match ? `Catalog ingredient: ${match.name}` : 'Not in catalog — kept as typed; won’t match recipes.') : ' '}</small>
        </div>
        <div className="field">
          <span className="label">Availability</span>
          <Segmented label="Availability" value={availability} onChange={setAvailability}
            options={[{ value: 'available', label: 'Have it' }, { value: 'out', label: 'Used up' }]} />
        </div>
        <div className="field span-2">
          <span className="label">Amount</span>
          <QuantityEditor value={draft} units={catalog.units} error={qtyError} onChange={(d) => { setDraft(d); setQtyError(null) }} />
        </div>
        <div className="field span-2">
          <label className="check-row">
            <input type="checkbox" checked={useThreshold} onChange={(e) => setUseThreshold(e.target.checked)} />
            Warn me when this runs low
          </label>
          {useThreshold && (
            <div className="qty-fields">
              <input inputMode="decimal" aria-label="Low-stock threshold amount" placeholder="at or below…" value={thAmount} onChange={(e) => setThAmount(e.target.value)} />
              <UnitSelect value={thUnit} units={catalog.units} onChange={setThUnit} />
            </div>
          )}
          <small className="muted">Low stock is shown only when the amount is known and uses a comparable unit.</small>
        </div>
      </div>
      {error && <p className="field-error" role="alert">{error}</p>}
    </Sheet>
  )
}
