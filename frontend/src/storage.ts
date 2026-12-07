// Versioned localStorage for DEMO data: inventory, groceries, last deduction (for undo), and UI preferences.
// Browser-only and per device (ADR-022). v1 → v2 → v3 are migrated explicitly; unknown versions reset with a notice.
// v3 (M4.1a, ADR-040): recipe ids are namespaced by provider ("seed:chicken-rice-bowl").
import type { GroceryItem, InventoryItem, LastDeduction, Prefs } from './types'

export const STORAGE_KEY = 'skh.state'
export const STORAGE_VERSION = 3

export interface StoredState {
  version: typeof STORAGE_VERSION
  inventory: InventoryItem[]
  groceries: GroceryItem[]
  lastDeduction: LastDeduction | null
  prefs: Prefs
}

export const DEFAULT_PREFS: Prefs = {
  devicePreview: false,
  servings: 2,
  maxMinutes: null,
  assumeStaples: false,
  topN: 5,
  skillLevel: 'beginner',
  mealType: null,
  cuisine: null,
  occasion: null,
  dish: null,
  lastCooking: null,
}

export interface LoadResult {
  state: StoredState
  /** Set when stored data existed but could not be used (old version or corrupt). */
  notice: string | null
}

export const freshState = (prefs: Prefs = DEFAULT_PREFS): StoredState =>
  ({ version: STORAGE_VERSION, inventory: [], groceries: [], lastDeduction: null, prefs: { ...prefs } })

const hasQuantity = (x: { quantity?: { accuracy?: unknown } }) => !!x.quantity && typeof x.quantity.accuracy === 'string'

function looksLikeItem(x: unknown): x is InventoryItem {
  const i = x as InventoryItem
  return !!i && typeof i.id === 'string' && typeof i.display_name === 'string' && hasQuantity(i)
}

function looksLikeGrocery(x: unknown): x is GroceryItem {
  const g = x as GroceryItem
  return !!g && typeof g.id === 'string' && typeof g.display_name === 'string' && typeof g.purchased === 'boolean' && hasQuantity(g)
}

function looksLikeDeduction(x: unknown): x is LastDeduction {
  const d = x as LastDeduction
  return !!d && typeof d.recipe_title === 'string' && !!d.batch && Array.isArray(d.batch.lines)
}

/** A recipe id with its provider namespace. Bare ids are from before M4.1a and were always seed recipes. Idempotent. */
export const namespacedRecipeId = (id: string): string => (id.includes(':') ? id : `seed:${id}`)

/** Rewrite every saved recipe reference to a namespaced id (v2 → v3). Changes nothing else. */
function namespaceRecipeIds(state: StoredState): StoredState {
  const nsOrNull = (id: string | null | undefined) => (typeof id === 'string' && id ? namespacedRecipeId(id) : id ?? null)
  const last = state.prefs.lastCooking
  return {
    ...state,
    groceries: state.groceries.map((g) => (g.recipe_id ? { ...g, recipe_id: nsOrNull(g.recipe_id) } : g)),
    lastDeduction: state.lastDeduction
      ? { ...state.lastDeduction, batch: { ...state.lastDeduction.batch, recipe_id: namespacedRecipeId(state.lastDeduction.batch.recipe_id) } }
      : null,
    prefs: last && typeof last.recipeId === 'string' ? { ...state.prefs, lastCooking: { ...last, recipeId: namespacedRecipeId(last.recipeId) } } : state.prefs,
  }
}

/**
 * Turn parsed saved data of any known version into the current shape. Pure (no browser APIs) so it can be
 * tested directly; idempotent, so running it on already-current data changes nothing. Inventory items,
 * grocery items, cooking position and the undo record are kept; only their recipe ids are rewritten.
 */
export function migrateStoredState(parsed: unknown): LoadResult {
  // Raw saved data: every field is untrusted until checked.
  const p = parsed as { version?: unknown; inventory?: unknown; groceries?: unknown; lastDeduction?: unknown; prefs?: Partial<Prefs> } | null
  const prefs = { ...DEFAULT_PREFS, ...(p?.prefs ?? {}) }
  const inventory = Array.isArray(p?.inventory) ? p.inventory.filter(looksLikeItem) : []
  if (p?.version === 1) {
    // v1 had inventory + prefs only; keep them and start an empty grocery list.
    return { state: namespaceRecipeIds({ ...freshState(prefs), inventory }), notice: null }
  }
  if (p?.version !== 2 && p?.version !== STORAGE_VERSION) {
    return { state: freshState(), notice: 'Saved demo data was from an unsupported version and has been reset.' }
  }
  const state: StoredState = {
    version: STORAGE_VERSION,
    inventory,
    // transferred_at was added in UX-03 without a version change: older items simply haven't been transferred.
    groceries: Array.isArray(p.groceries)
      ? p.groceries.filter(looksLikeGrocery).map((g) => ({ ...g, transferred_at: g.transferred_at ?? null }))
      : [],
    lastDeduction: looksLikeDeduction(p.lastDeduction) ? p.lastDeduction : null,
    prefs,
  }
  return { state: namespaceRecipeIds(state), notice: null }
}

export function loadState(): LoadResult {
  let raw: string | null
  try {
    raw = window.localStorage.getItem(STORAGE_KEY)
  } catch {
    return { state: freshState(), notice: 'Browser storage is unavailable; demo data will not be kept.' }
  }
  if (!raw) return { state: freshState(), notice: null }
  try {
    return migrateStoredState(JSON.parse(raw))
  } catch {
    return { state: freshState(), notice: 'Saved demo data could not be read and has been reset.' }
  }
}

export function saveState(state: StoredState): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state))
  } catch { /* storage full or blocked: the app keeps working in memory */ }
}
