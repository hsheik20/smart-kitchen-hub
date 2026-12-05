// User-facing filter vocabulary; mirrors backend/app/discovery.py (ADR-048).
import type { MealType } from './types'

export const MEAL_TYPES: { id: MealType; label: string }[] = [
  { id: 'breakfast', label: 'Breakfast' }, { id: 'main', label: 'Mains' }, { id: 'dessert', label: 'Desserts' },
  { id: 'starter', label: 'Starters' }, { id: 'side', label: 'Sides' },
]

export const CUISINES: { id: string; label: string; group?: string }[] = [
  { id: 'american', label: 'American' }, { id: 'italian', label: 'Italian' }, { id: 'indian', label: 'Indian' },
  { id: 'mexican', label: 'Mexican' }, { id: 'chinese', label: 'Chinese' }, { id: 'japanese', label: 'Japanese' },
  { id: 'thai', label: 'Thai' },
  { id: 'mediterranean', label: 'Mediterranean', group: 'Spain, Turkey, Italy, Greece, Tunisia, Morocco' },
  { id: 'middle-eastern', label: 'Middle Eastern', group: 'Turkey, Saudi Arabia, Egypt, Syria' },
]

export const mealTypeLabel = (id: string | null | undefined) => MEAL_TYPES.find((m) => m.id === id)?.label ?? null
export const cuisineLabel = (id: string | null | undefined) => CUISINES.find((c) => c.id === id)?.label ?? null
