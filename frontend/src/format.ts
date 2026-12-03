// Display-only helpers. No quantity arithmetic happens in the browser (ADR-016/021).
import type { Accuracy, Ingredient, Quantity } from './types'

export const cleanText = (v: string) => v.trim().toLowerCase().split(/\s+/).filter(Boolean).join(' ')

/** Lookup keys for one ingredient: id, name and aliases, each also with hyphens as spaces (as the backend). */
function keysFor(i: Ingredient): string[] {
  const out: string[] = []
  for (const k of [i.id, i.name, ...i.aliases]) {
    const c = cleanText(k)
    out.push(c, c.replace(/-/g, ' '))
  }
  return out
}

/** Candidate singulars for the last word only: berries→berry, tomatoes→tomato, bananas→banana. */
function singularForms(word: string): string[] {
  const forms: string[] = []
  if (word.endsWith('ies') && word.length > 4) forms.push(word.slice(0, -3) + 'y')
  if (word.endsWith('oes') && word.length > 4) forms.push(word.slice(0, -2))
  if (word.endsWith('s') && !word.endsWith('ss') && word.length > 3) forms.push(word.slice(0, -1))
  return forms
}

/**
 * Map typed text to a catalog ingredient, with exactly the rules of backend/app/catalog.py `lookup_id`:
 * an exact match on the cleaned text, else the singular of a plural last word, used only when that
 * singular is exactly a catalog name or alias (never fuzzy). Kept in step by a shared case file
 * (shared/normalization-cases.json, `npm run check:normalization`). The backend remains authoritative.
 */
export function lookupIngredient(text: string, catalog: Ingredient[]): Ingredient | null {
  const t = cleanText(text)
  if (!t) return null
  const exact = (key: string) => catalog.find((i) => keysFor(i).includes(key)) ?? null
  const hit = exact(t)
  if (hit) return hit
  const space = t.lastIndexOf(' ')
  const head = space >= 0 ? t.slice(0, space) : ''
  const last = space >= 0 ? t.slice(space + 1) : t
  for (const form of singularForms(last)) {
    const found = exact(head ? `${head} ${form}` : form)
    if (found) return found
  }
  return null
}

const UNIT_LABELS: Record<string, string> = { fl_oz: 'fl oz', each: 'whole', package: 'pkg' }
const PLURALS: Record<string, string> = { clove: 'cloves', can: 'cans', bunch: 'bunches', slice: 'slices', cup: 'cups' }

/** Unit code → short display label (display only). */
export const unitLabel = (code: string | null) => (code ? UNIT_LABELS[code] ?? code : '')

function unitFor(amount: string, code: string | null) {
  if (code && PLURALS[code] && Number(amount) !== 1) return PLURALS[code]
  return unitLabel(code)
}

export function formatAmount(q: Quantity | null | undefined): string {
  if (!q || q.amount === null) return 'Amount unknown'
  const unit = unitFor(q.amount, q.unit)
  const text = unit ? `${q.amount} ${unit}` : q.amount
  return q.accuracy === 'estimated' ? `~${text}` : text
}

/** Recipe amounts: prefer the recipe's own wording ("1 medium", "to taste"). */
export function formatRecipeAmount(q: Quantity): string {
  if (q.display_text) return q.display_text
  return q.amount === null ? 'amount not stated' : formatAmount(q)
}

export const ACCURACY_LABEL: Record<Accuracy, string> = {
  exact: 'Exact',
  estimated: 'Estimated',
  unknown: 'Amount unknown',
}

export const UNIT_GROUP_LABEL: Record<string, string> = { mass: 'Weight', volume: 'Volume', count: 'Count' }

/** Validate a typed amount: a positive decimal (no fractions/expressions). */
export function parseAmount(text: string): string | null {
  const t = text.trim()
  if (!/^\d{1,7}(\.\d{1,3})?$|^\.\d{1,3}$/.test(t)) return null
  const n = Number(t)
  if (!(n > 0) || n > 1_000_000) return null
  return t.startsWith('.') ? `0${t}` : t
}

export function minutesLabel(m: number | null) {
  return m === null ? 'Time not stated' : `${m} min`
}
