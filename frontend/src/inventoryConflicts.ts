// Inventory items saved before the catalog grew can now count as the same ingredient
// ("water" + "purified water", "banana" + "bananas"). Same rules as backend/app/inventory.py
// (ADR-039); nothing here changes data — the user resolves each conflict in My Kitchen.
import { cleanText, lookupIngredient } from './format.ts'
import type { Ingredient, InventoryItem } from './types'

type Item = Pick<InventoryItem, 'ingredient_id' | 'display_name'> & { unlinked?: boolean }

/** The catalog ingredient an item counts as, or null (not in the catalog, or kept separate by the user). */
export function canonicalId(item: Item, catalog: Ingredient[]): string | null {
  if (item.unlinked) return null
  return item.ingredient_id ?? lookupIngredient(item.display_name, catalog)?.id ?? null
}

/** One key per ingredient: used to keep one item per ingredient when adding or saving. */
export const canonicalKey = (item: Item, catalog: Ingredient[]) =>
  canonicalId(item, catalog) ?? `name:${cleanText(item.display_name)}`

export interface Conflict<T extends Item = InventoryItem> {
  ingredient: Ingredient
  items: T[]
}

/** Groups of two or more items that count as the same catalog ingredient, sorted by ingredient name. */
export function findConflicts<T extends Item>(inventory: T[], catalog: Ingredient[]): Conflict<T>[] {
  const groups = new Map<string, T[]>()
  for (const item of inventory) {
    const id = canonicalId(item, catalog)
    if (id) groups.set(id, [...(groups.get(id) ?? []), item])
  }
  return [...groups.entries()]
    .filter(([, items]) => items.length > 1)
    .map(([id, items]) => ({ ingredient: catalog.find((i) => i.id === id)!, items }))
    .filter((c) => c.ingredient)
    .sort((a, b) => a.ingredient.name.localeCompare(b.ingredient.name))
}
