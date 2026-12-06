// Thin client for the FastAPI backend. All quantity/matching logic stays server-side.
import type { AssistantConversion, AssistantReply, AssistantStatus, ChatTurn, Guidance, PhoneScanPoll, PhoneScanSession, PhoneScanStatus, SideWindowStatus, SkillLevel, SourceStatus,
  DeductionApplyResponse, DeductionBatch, DeductionProposal, GroceryTransferResponse, Ingredient, InventoryItem, InventoryRecord,
  CameraStatus, MatchRequest, Recognition, RecognitionStatus, MatchResponse, Quantity, QuantityCombineResult, Recipe, ScanResult, StockStatus, UnitInfo,
} from './types'

export class ApiError extends Error {
  constructor(message: string, public status: number | null) {
    super(message)
  }
}

/**
 * Backend origin from VITE_API_BASE_URL (build time). Empty → same-origin relative `/api/...`,
 * which the Vite dev server proxies to FastAPI on 127.0.0.1:8000.
 */
export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').trim().replace(/\/+$/, '')

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(API_BASE_URL + path, {
      ...init,
      headers: init?.headers ?? (init?.body ? { 'Content-Type': 'application/json' } : undefined),
    })
  } catch {
    throw new ApiError(API_BASE_URL
      ? 'Cannot reach the Smart Kitchen Hub backend. If it was idle it may be starting up — wait a moment and retry.'
      : 'Cannot reach the Smart Kitchen Hub backend. Start FastAPI on port 8000.', null)
  }
  if (!response.ok) {
    let detail = `Request failed (${response.status})`
    try {
      const body = await response.json()
      if (typeof body.detail === 'string') detail = body.detail
      else if (Array.isArray(body.detail) && body.detail[0]?.msg) detail = body.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch { /* keep generic message */ }
    throw new ApiError(detail, response.status)
  }
  return response.json() as Promise<T>
}

/** Strip browser-only fields: the backend forbids unknown keys. */
export function toRecord(item: InventoryItem): InventoryRecord {
  return {
    id: item.id,
    ingredient_id: item.ingredient_id,
    display_name: item.display_name,
    availability: item.availability,
    quantity: item.quantity,
    low_stock_threshold: item.low_stock_threshold,
    ...(item.unlinked ? { ingredient_id: null, link_to_catalog: false } : {}),
  }
}

const post = (body: unknown): RequestInit => ({ method: 'POST', body: JSON.stringify(body) })

export const api = {
  ingredients: () => request<Ingredient[]>('/api/ingredients'),
  units: () => request<UnitInfo[]>('/api/units'),
  recipe: (id: string) => request<Recipe>(`/api/recipes/${encodeURIComponent(id)}/full`),
  /** Beginner / Experienced hub tips for a recipe (M4.5). */
  guidance: (id: string, level: SkillLevel) => request<Guidance>(`/api/recipes/${encodeURIComponent(id)}/guidance?level=${level}`),
  /** Recipe sources turned on in this deployment and their status (ADR-040/041). */
  providers: () => request<SourceStatus[]>('/api/providers'),
  match: (body: MatchRequest) => request<MatchResponse>('/api/recipes/match', post(body)),
  stockStatus: (items: InventoryItem[]) =>
    request<StockStatus[]>('/api/inventory/stock-status', post({ inventory: items.map(toRecord) })),
  deductionPreview: (recipe_id: string, servings_cooked: number | null, items: InventoryItem[]) =>
    request<DeductionProposal>('/api/deductions/preview', post({ recipe_id, servings_cooked, inventory: items.map(toRecord) })),
  deductionApply: (recipe_id: string, servings_cooked: number | null, items: InventoryItem[], include: string[]) =>
    request<DeductionApplyResponse>('/api/deductions/apply', post({ recipe_id, servings_cooked, inventory: items.map(toRecord), include })),
  deductionUndo: (batch: DeductionBatch, items: InventoryItem[]) =>
    request<{ inventory: InventoryRecord[]; restored: string[] }>('/api/deductions/undo', post({ batch, inventory: items.map(toRecord) })),
  /** Send a photo's bytes for validation and suggestions: simulated ('mock', default) or real AI ('claude',
   *  only when the device is set up for it, ADR-037). Nothing is stored server-side (ADR-035). */
  scan: (photo: Blob, recognition: Recognition = 'mock') => request<ScanResult>(`/api/scans?recognition=${recognition}`,
    { method: 'POST', body: photo, headers: { 'Content-Type': photo.type || 'application/octet-stream' } }),
  recognitionStatus: () => request<RecognitionStatus>('/api/scans/recognition'),
  cameraStatus: () => request<CameraStatus>('/api/camera'),
  /** Take a photo with the Pi camera; same validation and suggestions as an upload (ADR-036). */
  capture: (recognition: Recognition = 'mock') =>
    request<ScanResult>(`/api/scans/capture?recognition=${recognition}`, { method: 'POST' }),
  /** Proposed result of moving purchased items into My Kitchen; stores nothing (ADR-034). */
  groceryTransfer: (items: InventoryItem[], transfer: {
    grocery_id: string; ingredient_id: string | null; display_name: string; quantity: Quantity; already_transferred: boolean
  }[], choices: Record<string, 'keep' | 'replace'> = {}) =>
    request<GroceryTransferResponse>('/api/grocery/transfer', post({ inventory: items.map(toRecord), items: transfer, choices })),
  combine: (pairs: { existing: Quantity | null; incoming: Quantity | null }[]) =>
    request<QuantityCombineResult[]>('/api/quantities/combine', post({ pairs })),
  /** Gordon (ADR-049): the key stays on the server; kitchen names are sent only when the user shares them. */
  assistantStatus: () => request<AssistantStatus>('/api/assistant/status'),
  assistantChat: (body: { messages: ChatTurn[]; recipe_id?: string; step?: number; kitchen?: string[] }) =>
    request<AssistantReply>('/api/assistant/chat', post(body)),
  assistantConvert: (amount: string, from_unit: string, to_unit: string) =>
    request<AssistantConversion>('/api/assistant/convert', post({ amount, from_unit, to_unit })),
  /** Split-screen cooking (ADR-050): the backend opens only a known recipe's own original page; the app never sends a URL. */
  sideWindow: () => request<SideWindowStatus>('/api/side-window'),
  sideWindowOpen: (recipe_id: string) => request<SideWindowStatus>('/api/side-window/open', post({ recipe_id })),
  sideWindowClose: () => request<SideWindowStatus>('/api/side-window/close', { method: 'POST' }),
  /** Scan with phone (ADR-052): pairing codes come from the local-only API; the phone talks to its own listener. */
  phoneScanStatus: () => request<PhoneScanStatus>('/api/phone-scan'),
  phoneScanStart: (recognition: Recognition) => request<PhoneScanSession>('/api/phone-scan/sessions', post({ recognition })),
  phoneScanPoll: (id: string) => request<PhoneScanPoll>(`/api/phone-scan/sessions/${encodeURIComponent(id)}`),
  phoneScanCancel: (id: string) => request<PhoneScanStatus>(`/api/phone-scan/sessions/${encodeURIComponent(id)}/cancel`, { method: 'POST' }),
}

/** Quantities sent to the API must not carry unknown keys or empty display text. */
export const cleanQuantity = (q: Quantity): Quantity =>
  ({ amount: q.amount, unit: q.unit, accuracy: q.accuracy, display_text: q.display_text ?? null })
