// User-facing filter vocabulary; mirrors backend/app/discovery.py (ADR-048, ADR-056).
// backend/tests/test_classify.py checks that these ids match the backend's, in the same order.
import type { Dish, Occasion, Prefs } from './types'

export const OCCASIONS: { id: Occasion; label: string }[] = [
  { id: 'breakfast', label: 'Breakfast' },
  { id: 'lunch', label: 'Lunch' },
  { id: 'dinner', label: 'Dinner' },
  { id: 'snack', label: 'Snack' },
]

export const DISHES: { id: Dish; label: string; group?: 'baking' }[] = [
  { id: 'pasta', label: 'Pasta' },
  { id: 'noodles', label: 'Noodles' },
  { id: 'rice', label: 'Rice' },
  { id: 'soup', label: 'Soup' },
  { id: 'salad', label: 'Salad' },
  { id: 'curry', label: 'Curry' },
  { id: 'chicken', label: 'Chicken' },
  { id: 'beef', label: 'Beef' },
  { id: 'lamb', label: 'Lamb' },
  { id: 'pork', label: 'Pork' },
  { id: 'seafood', label: 'Seafood' },
  { id: 'vegetarian', label: 'Vegetarian' },
  { id: 'vegan', label: 'Vegan' },
  { id: 'dessert', label: 'Dessert' },
  { id: 'side', label: 'Sides' },
  { id: 'starter', label: 'Starters' },
  // Baking (SKH-41, ADR-058): same Dish filter, shown under its own heading.
  { id: 'bread', label: 'Bread', group: 'baking' },
  { id: 'cake', label: 'Cake', group: 'baking' },
  { id: 'cookies', label: 'Cookies', group: 'baking' },
  { id: 'pastry', label: 'Pastries', group: 'baking' },
  { id: 'pie', label: 'Pies & Tarts', group: 'baking' },
  { id: 'muffins', label: 'Muffins & Scones', group: 'baking' },
  { id: 'brownies', label: 'Brownies & Bars', group: 'baking' },
]

export const CUISINES: { id: string; label: string; group?: string }[] = [
  { id: 'american', label: 'American' },
  { id: 'british', label: 'British' },
  { id: 'chinese', label: 'Chinese' },
  { id: 'french', label: 'French' },
  { id: 'greek', label: 'Greek' },
  { id: 'indian', label: 'Indian' },
  { id: 'italian', label: 'Italian' },
  { id: 'japanese', label: 'Japanese' },
  { id: 'mexican', label: 'Mexican' },
  { id: 'spanish', label: 'Spanish' },
  { id: 'thai', label: 'Thai' },
  { id: 'turkish', label: 'Turkish' },
  { id: 'vietnamese', label: 'Vietnamese' },
  { id: 'caribbean', label: 'Caribbean', group: 'Jamaica, Dominica, Cayman Islands, Barbados, Cuba, Aruba, Antigua, Bahamas' },
  { id: 'latin-american', label: 'Latin American', group: 'Colombia, Brazil, Argentina, Venezuela, Uruguay, Chile, Costa Rica, Mexico, Cuba' },
  { id: 'mediterranean', label: 'Mediterranean', group: 'Spain, Turkey, Italy, Greece, Tunisia, Morocco' },
  { id: 'middle-eastern', label: 'Middle Eastern', group: 'Turkey, Saudi Arabia, Egypt, Syria' },
  { id: 'southeast-asian', label: 'Southeast Asian', group: 'Thailand, Vietnam, Cambodia, Malaysia, Philippines, Laos' },
]

export const occasionLabel = (id: string | null | undefined) => OCCASIONS.find((m) => m.id === id)?.label ?? null
export const dishLabel = (id: string | null | undefined) => DISHES.find((d) => d.id === id)?.label ?? null
export const cuisineLabel = (id: string | null | undefined) => CUISINES.find((c) => c.id === id)?.label ?? null
/** Label for any classification value (occasion, cuisine or dish). */
export const tagLabel = (facet: string, value: string) =>
  (facet === 'occasion' ? occasionLabel(value) : facet === 'dish' ? dishLabel(value) : cuisineLabel(value)) ?? value

/** The search filters "Clear filters" resets (Dec 14): name search, meal, cuisine, dish, time limit, and the retired meal type.
 * Servings, "assume pantry staples" and how many results to show are settings, not filters, and stay as they are;
 * My Kitchen and the grocery list are separate data and are never touched. */
export const NO_FILTERS = { query: null, occasion: null, cuisine: null, dish: null, mealType: null, maxMinutes: null } satisfies Partial<Prefs>

/** The name search as sent to the backend: spaces collapsed, at least 2 characters, otherwise none (ADR-061). */
export const searchQuery = (text: string | null | undefined): string | null => {
  const q = (text ?? '').replace(/\s+/g, ' ').trim()
  return q.length >= 2 ? q.slice(0, 60) : null
}

/** How many search filters are on (0 = none). */
export const activeFilterCount = (p: Pick<Prefs, keyof typeof NO_FILTERS>) =>
  (Object.keys(NO_FILTERS) as (keyof typeof NO_FILTERS)[]).filter((k) => p[k] !== null && p[k] !== undefined).length

