// Types mirroring backend/app/models.py. Amounts are Decimal strings (ADR-019).

export type Accuracy = 'exact' | 'estimated' | 'unknown'
export type Availability = 'available' | 'out'

export interface Quantity {
  amount: string | null
  unit: string | null
  accuracy: Accuracy
  display_text?: string | null
}

export interface Ingredient {
  id: string
  name: string
  aliases: string[]
  category: string | null
  default_unit: string | null
  is_staple: boolean
}

export interface UnitInfo {
  code: string
  dimension: 'mass' | 'volume' | 'count'
}

/** Demo inventory item kept in browser storage. Sent to the backend as an InventoryRecord. */
export interface InventoryItem {
  id: string
  ingredient_id: string | null
  display_name: string
  availability: Availability
  quantity: Quantity
  low_stock_threshold: Quantity | null
  created_at: string
  updated_at: string
  /** The user chose to keep this item separate from the catalog (resolving a conflict, ADR-039). */
  unlinked?: boolean
}

export interface InventoryRecord {
  id: string
  ingredient_id: string | null
  display_name: string
  availability: Availability
  quantity: Quantity
  low_stock_threshold: Quantity | null
  link_to_catalog?: boolean
}

/** Several kitchen items that now count as one catalog ingredient (saved before the catalog grew, ADR-039). */
export interface InventoryConflict {
  ingredient_id: string
  ingredient_name: string
  item_ids: (string | null)[]
  display_names: string[]
}

export type CheckStatus =
  | 'have_enough'
  | 'have_unknown_amount'
  | 'have_insufficient'
  | 'have_incompatible_unit'
  | 'assumed_staple'
  | 'missing'
  | 'optional_missing'
  | 'cant_check'          // not in the ingredient catalog: unknown, never counted as missing (M4.2)

export interface IngredientCheck {
  ingredient_id: string | null
  display_name: string
  optional: boolean
  status: CheckStatus
  required: Quantity
  on_hand: Quantity | null
  shortfall: Quantity | null
}

export interface RecipeRating {
  value: number
  scale_max: number
  review_count: number | null
  provider: string
  retrieved_at: string
}

export interface RecipeMatch {
  recipe_id: string
  title: string
  source_name: string
  is_sample_data: boolean
  total_minutes: number | null
  servings: number | null
  servings_requested: number | null
  scale_factor: string | null
  checks: IngredientCheck[]
  match_pct: number | null   // over checkable required ingredients; null when none can be checked
  required_count: number
  checkable_count: number
  cant_check: string[]
  optional_cant_check: string[]
  missing: string[]
  shortages: string[]
  cannot_compare: string[]
  assumed_staples: string[]
  kitchen_uses?: number            // non-staple kitchen ingredients used (ADR-042)
  special_equipment?: string[]
  occasions?: string[]             // ADR-056
  dishes?: string[]
  cuisines?: string[]
  rank_reasons: string[]
  reason_rules?: string[]          // one ranking-rule code per reason, or "info" (M4.4)
  rating: RecipeRating | null
}

/** How one recipe provider answered (ADR-040). */
export interface SourceStatus {
  provider: string
  name: string
  state: 'ok' | 'off' | 'unavailable'
  recipe_count: number | null
  message: string
}

/** One step of the deterministic order recipes are listed in (M4.4). */
export interface RankingRule { code: string; description: string }

export interface MatchResponse {
  sources: SourceStatus[]
  ranking_rules?: RankingRule[]
  matches: RecipeMatch[]
  unmapped_inventory: string[]
  inventory_conflicts: InventoryConflict[]
  assume_staples: boolean
  data_note: string
}

export interface MatchRequest {
  inventory: InventoryRecord[]
  assume_staples: boolean
  max_minutes: number | null
  servings: number | null
  meal_type?: MealType | null      // ADR-048 (kept for older clients; the UI uses occasion and dish)
  cuisine?: string | null
  occasion?: Occasion | null       // ADR-056: hard filters, positive membership
  dish?: Dish | null
}

/** Creator, publisher and provider are separate roles; unknown ones are null, never guessed (ADR-040). */
export interface RecipeSource {
  provider: string                  // provider id, also the recipe-id namespace ("seed")
  provider_recipe_id: string | null
  name: string                      // provider display name
  url: string | null               // the recipe's page at the provider
  original_url: string | null      // where the provider says it came from (M4.3)
  creator: string | null            // renamed from `author` (M4.1a)
  publisher: string | null
  license_note: string | null
  license: string | null           // e.g. "CC BY-NC 3.0 ES" (ADR-042)
  license_url: string | null
  instruction_display_allowed: boolean
  retrieved_at: string | null
  is_sample_data: boolean
}

export interface Substitution {
  replacement: string
  ingredient_id: string | null
  note: string | null
}

export interface RecipeIngredient {
  ingredient_id: string | null
  display_name: string
  quantity: Quantity
  preparation: string | null
  optional: boolean
  group: string | null
  substitutions: Substitution[]
  original_text?: string | null    // the source's own line, original language (ADR-042)
}

export interface RecipeStep {
  number: number
  text: string
  ingredient_refs: string[]
  timer_seconds: number | null
  safety_note: string | null
}

export interface Recipe {
  id: string
  title: string
  source: RecipeSource
  servings: number | null
  prep_minutes: number | null
  cook_minutes: number | null
  total_minutes: number | null
  ingredients: RecipeIngredient[]
  steps: RecipeStep[]
  notes: string[]
  safety_cautions: string[]
  tags: string[]
  rating: RecipeRating | null
  language?: string | null         // language the steps are written in, when known
  special_equipment?: string[]     // appliances most kitchens lack, e.g. "Thermomix" (ADR-042)
  meal_types?: string[]            // ADR-048
  cuisines?: string[]
  occasions?: string[]             // ADR-056
  dishes?: string[]
  classifications?: RecipeTag[]
}

export interface StockStatus {
  id: string | null
  display_name: string
  status: 'out' | 'low' | 'ok' | 'unknown'
  reason: string
}

export interface Prefs {
  devicePreview: boolean
  servings: number
  maxMinutes: number | null
  assumeStaples: boolean
  /** Discovery filters (ADR-048). */
  mealType?: MealType | null       // ADR-048; no longer shown (replaced by occasion and dish, ADR-056)
  cuisine?: string | null
  occasion?: Occasion | null
  dish?: Dish | null
  /** Recipe-name search (ADR-061): 2+ characters, spaces collapsed; null when empty. */
  query?: string | null
  /** Cooking guidance level (M4.5). */
  skillLevel?: SkillLevel
  /** How many recipes to list: 5, 10, or null for all (M4.4). */
  topN?: 5 | 10 | null
  lastCooking: { recipeId: string; title: string; step: number } | null
}

// ---------------------------------------------------------------- grocery (browser demo data)
export type GrocerySource = 'manual' | 'recipe_missing' | 'recipe_shortfall'

/** Grocery items are never inventory (ADR-011). Moving to My Kitchen is a separate, confirmed step. */
export interface GroceryItem {
  id: string
  ingredient_id: string | null
  display_name: string
  quantity: Quantity             // accuracy "unknown" when no amount was given
  purchased: boolean
  purchased_at: string | null
  /** Set once the item has been added to My Kitchen (UX-03); it is never added again. */
  transferred_at: string | null
  source: GrocerySource
  recipe_id: string | null
  recipe_title: string | null
  note: string | null
  created_at: string
  updated_at: string
}

// ------------------------------------------------------ image scans (SKH-08, ADR-035)
/** A suggested ingredient: no numeric confidence, no amount. The user confirms everything. */
export interface ScanCandidate {
  label: string
  ingredient_id: string | null
  display_name: string
  in_catalog: boolean
  /** Real AI only (ADR-037): the model's own "clearly visible" vs "a guess". Null for the simulated mode. */
  certainty: 'visible' | 'uncertain' | null
  evidence: string | null
}

export type Recognition = 'mock' | 'claude'

export interface RecognitionStatus {
  configured: boolean
  available: boolean
  provider: string | null
  model: string | null
  message: string
}

export interface ScanResult {
  scan_id: string
  source: 'upload' | 'camera' | 'phone'
  provider: string
  /** True while recognition is the mock: suggestions do not come from the photo. */
  simulated: boolean
  /** Real AI only: the model that answered. */
  model: string | null
  food_detected: boolean | null
  conditions_note: string | null
  notice: string | null
  image: { media_type: string; size_bytes: number }
  candidates: ScanCandidate[]
  /** Camera captures only: the photo as a data: URL for the preview (never stored). */
  preview_data_url: string | null
}

export interface CameraStatus {
  configured: boolean
  available: boolean
  busy: boolean
  message: string
}

// -------------------------------------------- grocery → My Kitchen (UX-03, ADR-034)
export type TransferStatus = 'new' | 'added' | 'restock' | 'conflict' | 'already_transferred'

export interface GroceryTransferLine {
  grocery_id: string
  display_name: string
  status: TransferStatus
  inventory_item_id: string | null
  incoming: Quantity
  before: Quantity | null
  before_availability: Availability | null
  after: Quantity | null
  reason: string
}

export interface GroceryTransferResponse {
  inventory: InventoryRecord[]
  lines: GroceryTransferLine[]
}

export interface QuantityCombineResult {
  combinable: boolean
  result: Quantity | null
  reason: string
}

// ---------------------------------------------------------------- deductions
export type DeductionStatus =
  | 'will_deduct' | 'will_deduct_to_zero'
  | 'skip_recipe_amount_unknown' | 'skip_inventory_amount_unknown'
  | 'skip_incompatible_units' | 'skip_not_in_inventory' | 'skip_inventory_conflict'

export interface DeductionLine {
  ingredient_id: string | null
  display_name: string
  inventory_item_id: string | null
  required: Quantity
  on_hand: Quantity | null
  deduct: Quantity | null
  resulting: Quantity | null
  proposed_availability: Availability | null
  status: DeductionStatus
  include: boolean
  note: string | null
}

export interface DeductionProposal {
  recipe_id: string
  preview_only: true
  servings_cooked: number | null
  scale_factor: string | null
  lines: DeductionLine[]
  unmapped_inventory: string[]
  inventory_conflicts: InventoryConflict[]
  warnings: string[]
  created_at: string
}

export interface QuantityState { quantity: Quantity; availability: Availability }

export interface DeductionBatch {
  id: string
  recipe_id: string
  servings_cooked: number | null
  lines: { inventory_item_id: string; ingredient_id: string | null; display_name: string; before: QuantityState; after: QuantityState }[]
  created_at: string
}

export interface DeductionApplyResponse {
  inventory: InventoryRecord[]
  batch: DeductionBatch
  applied: string[]
  not_applied: { display_name: string; reason: string }[]
}

/** The most recent confirmed cooking deduction, kept so it can be undone (also after refresh). */
export interface LastDeduction {
  batch: DeductionBatch
  recipe_title: string
}

// ------------------------------------------------------------ guidance (M4.5, ADR-047)
export type SkillLevel = 'beginner' | 'experienced'

/** A Smart Kitchen Hub tip: hub content, shown beside the creator's unchanged step. */
export interface GuidanceTip {
  id: string
  title: string
  text: string
  safety: boolean
  step_number: number | null       // null: about the recipe as a whole
}

export interface Guidance {
  recipe_id: string
  level: SkillLevel
  hub_content_note: string
  before_you_start: string[]
  tips: GuidanceTip[]
  safety_notes: string[]
  directions_shown: boolean
  original_url: string | null
}

// ------------------------------------------------------------ discovery filters (ADR-048)
export type MealType = 'breakfast' | 'main' | 'dessert' | 'starter' | 'side'
export type Occasion = 'breakfast' | 'lunch' | 'dinner' | 'snack'
export type Dish = 'pasta' | 'noodles' | 'rice' | 'soup' | 'salad' | 'curry' | 'chicken' | 'beef' | 'lamb' | 'pork'
  | 'seafood' | 'vegetarian' | 'vegan' | 'dessert' | 'side' | 'starter'
  | 'bread' | 'cake' | 'cookies' | 'pastry' | 'pie' | 'muffins' | 'brownies'
/** One classification and where it came from (ADR-056). */
export interface RecipeTag {
  facet: 'occasion' | 'cuisine' | 'dish'
  value: string
  basis: 'provider' | 'rule'
  detail: string
}

// ------------------------------------------------------------ Gordon (ADR-049)
export interface ChatTurn { role: 'user' | 'assistant'; content: string }
export interface AssistantTimer { seconds: number; label: string }
export interface AssistantConversion { amount: string; from_unit: string; to_unit: string; result: string | null; error: string | null }
export interface AssistantReply {
  reply: string
  mode: 'claude' | 'simulated'
  model: string | null
  timers: AssistantTimer[]
  conversions: AssistantConversion[]
  notice: string
}
export interface AssistantStatus { real_available: boolean; model: string | null; message: string }
/** Split-screen cooking (ADR-050): the recipe's original page in a window on the right half. */
/** Scan with phone (ADR-052). The url holds a single-use code and is shown only as a QR code. */
export interface PhoneScanStatus { enabled: boolean; message: string }
export interface PhoneScanSession { session_id: string; url: string; expires_in: number }
export type PhoneScanState = 'waiting' | 'receiving' | 'recognising' | 'done' | 'failed' | 'expired' | 'cancelled' | 'collected'
export interface PhoneScanPoll { state: PhoneScanState; message: string; expires_in: number; result: ScanResult | null }
export interface SideWindowStatus { enabled: boolean; open: boolean; recipe_id: string | null; url: string | null
  showing?: 'provider' | 'original' | null; site_name?: string | null; message: string }
