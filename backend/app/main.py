import asyncio
import base64
import contextlib
from typing import Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from .config import cors_origins, recipe_sources, static_dir
from .catalog import BY_ID, INGREDIENTS, clean_text, lookup_id
from .providers import RecipeRegistry, SeedProvider, SourceUnavailable, TheMealDBProvider, TinyPlatesProvider
from .deductions import preview_deduction
from .apply import DeductionInputError, UndoConflictError, apply_deduction, combine_quantities, undo_deduction
from .inventory import InventoryInputError, resolve_inventory
from .matching import match_recipes
from .guidance import Guidance, guidance_for
from .discovery import DiscoveryFilters
from .library import StoredFirstProvider, StoredOnlyProvider, library_from_env
from .assistant import (AssistantError, AssistantReply, AssistantRequest, AssistantStatus, Conversion, Gordon,
                        RateLimiter, assistant_status, convert_tool, gordon_from_env, simulated_reply)
from .transfer import TransferInputError, plan_transfer
from .phone_scan import (PhoneScanError, PhoneScanPoll, PhoneScanService, PhoneScanSessionOut, PhoneScanSettings,
                         PhoneScanStart, PhoneScanStatus)
from .sidewindow import SideWindow, SideWindowError, SideWindowRequest, SideWindowStatus, side_window_from_env, side_window_page
from .scans import MAX_IMAGE_BYTES, ScanInputError, VisionError, VisionProvider, default_provider, run_scan
from .camera import CameraAdapter, CameraError, camera_from_env
from .vision_claude import ClaudeVision, recognition_status, vision_from_env
from .models import (
    SourceStatus,
    RecognitionStatus,
    DeductionApplyRequest,
    DeductionApplyResponse,
    DeductionPreviewRequest,
    DeductionProposal,
    DeductionUndoRequest,
    DeductionUndoResponse,
    GroceryTransferRequest,
    GroceryTransferResponse,
    QuantityCombineRequest,
    QuantityCombineResult,
    Ingredient,
    MatchRequest,
    MatchResponse,
    Recipe,
    CameraStatus,
    ScanResult,
    StockStatus,
    StockStatusRequest,
    UnitInfo,
)
from .stock import stock_statuses
from .units import UNITS

@contextlib.asynccontextmanager
async def _lifespan(_app):
    """Runs the phone-scan listener (ADR-052) beside the API while the app is up; nothing when it's off."""
    async with get_phone_scan().running():
        yield


app = FastAPI(title="Smart Kitchen Hub API", version="0.2.0", lifespan=_lifespan)

# Every endpoint reads recipes through this registry (M4.1a, ADR-040). Seed works offline;
# online sources (TheMealDB, M4.3, ADR-041) are turned on with SKH_RECIPE_SOURCES and may fail
# without breaking the others. Unset = sample recipes only (tests, CI, Render). Tiny Plates (M4.3b,
# ADR-042) also needs TINYPLATES_API_KEY and shows only allowlisted publishers.
# The recipe library (ADR-054, SKH_RECIPE_LIBRARY) answers first for providers whose data may be stored
# (TheMealDB); a recipe that isn't stored, or an empty library, falls back to the live provider.
_ONLINE = {"themealdb": TheMealDBProvider, "tinyplates": TinyPlatesProvider}
_STORABLE = {"themealdb"}
_LIBRARY = library_from_env()


def _source(name: str):
    if name == "wikibooks":     # read only from the library, never fetched while cooking (ADR-058)
        return StoredOnlyProvider("wikibooks", "Wikibooks Cookbook", _LIBRARY)
    live = _ONLINE[name]()
    return StoredFirstProvider(live, _LIBRARY) if _LIBRARY is not None and name in _STORABLE else live


_REGISTRY = RecipeRegistry([SeedProvider(), *(_source(s) for s in recipe_sources())])


def get_registry() -> RecipeRegistry:
    """Dependency so tests can swap in other providers."""
    return _REGISTRY


def _recipe_or_404(registry: RecipeRegistry, recipe_id: str) -> Recipe:
    try:
        recipe = registry.get(recipe_id)
    except SourceUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    if recipe is None:
        raise HTTPException(status_code=404, detail="Recipe not found")
    return recipe
# Origins come from CORS_ORIGINS (see app/config.py); unset = local dev only. POST is needed for
# matching, deductions and quantity combining when the frontend is served from another origin.
app.add_middleware(CORSMiddleware, allow_origins=cors_origins(), allow_methods=["GET", "POST"],
                   allow_headers=["Content-Type"], allow_credentials=False)


def normalize(value: str) -> str:
    """Legacy name normalization: catalog name if known, otherwise cleaned text."""
    v = clean_text(value)
    ing_id = lookup_id(v)
    return BY_ID[ing_id].name if ing_id else v


# ------------------------------------------------------------ legacy contract
class RecipeResult(BaseModel):
    """Flat v0.1 response shape still used by the frontend (ADR-016).

    Derived from the structured `Recipe`; `ingredients` lists required
    ingredient names only (optional ones are omitted so presence matching is
    unchanged).
    """

    id: str
    title: str
    source: str
    source_url: Optional[str] = None
    author: Optional[str] = None
    servings: Optional[int] = None
    minutes: Optional[int] = None
    rating: Optional[float] = None
    review_count: Optional[int] = None
    instruction_display_allowed: bool
    ingredients: list[str]
    steps: list[str]
    missing: list[str] = []
    matched: list[str] = []
    match_pct: int = 0


def _legacy_names(recipe: Recipe) -> list[str]:
    return [BY_ID[i.ingredient_id].name if i.ingredient_id else clean_text(i.display_name)
            for i in recipe.ingredients if not i.optional]


def to_legacy(recipe: Recipe, **extra) -> RecipeResult:
    return RecipeResult(
        id=recipe.id,
        title=recipe.title,
        source=recipe.source.name,
        source_url=str(recipe.source.url) if recipe.source.url else None,
        author=recipe.source.creator,   # legacy flat field name kept (ADR-016); the creator
        servings=recipe.servings,
        minutes=recipe.total_minutes,
        rating=recipe.rating.value if recipe.rating else None,
        review_count=recipe.rating.review_count if recipe.rating else None,
        instruction_display_allowed=recipe.source.instruction_display_allowed,
        ingredients=_legacy_names(recipe),
        steps=[s.text for s in recipe.steps],
        **extra,
    )


@app.get("/api/health")
def health():
    return {"status": "ok", "mode": "seed-demo", "vision_enabled": _REAL_VISION is not None}   # real AI configured (ADR-037)


@app.get("/api/recipes", response_model=list[RecipeResult])
def recipes(ingredients: str = "", max_minutes: Optional[int] = Query(default=None, ge=1, le=1440), servings: Optional[int] = Query(default=None, ge=1, le=30),
            registry: RecipeRegistry = Depends(get_registry)):
    pantry = {normalize(x) for x in ingredients.split(",") if normalize(x)}
    out=[]
    for recipe in registry.candidates(sorted({i for x in pantry if (i := lookup_id(x))}))[0]:
        if max_minutes is not None and recipe.total_minutes is not None and recipe.total_minutes > max_minutes:
            continue
        needed=set(_legacy_names(recipe))
        matched=sorted(needed & pantry)
        missing=sorted(needed - pantry)
        percentage=round(len(matched) / len(needed) * 100) if needed else 0
        out.append(to_legacy(recipe, matched=matched, missing=missing, match_pct=percentage))
    # Servings is informational on this legacy endpoint; POST /api/recipes/match scales quantities.
    return sorted(out, key=lambda x:(-x.match_pct, len(x.missing), x.minutes or 9999, x.title))


@app.get("/api/recipes/{recipe_id}", response_model=RecipeResult)
def recipe_detail(recipe_id: str, registry: RecipeRegistry = Depends(get_registry)):
    return to_legacy(_recipe_or_404(registry, recipe_id))


# ------------------------------------------------------------- new endpoints
@app.get("/api/recipes/{recipe_id}/full", response_model=Recipe)
def recipe_full(recipe_id: str, registry: RecipeRegistry = Depends(get_registry)):
    """Complete structured recipe (quantities, steps, notes, substitutions, cautions, source).
    Accepts namespaced ids ("seed:chicken-rice-bowl") and legacy bare seed ids."""
    return _recipe_or_404(registry, recipe_id)


@app.get("/api/recipes/{recipe_id}/guidance", response_model=Guidance)
def recipe_guidance(recipe_id: str, level: Literal["beginner", "experienced"] = "beginner",
                    registry: RecipeRegistry = Depends(get_registry)):
    """Beginner / Experienced hub tips and a "before you start" checklist (M4.5, ADR-047).
    Hub content only: the creator's steps are returned unchanged by /full."""
    return guidance_for(_recipe_or_404(registry, recipe_id), level)


@app.get("/api/providers", response_model=list[SourceStatus])
def providers(registry: RecipeRegistry = Depends(get_registry)):
    """Status of each recipe provider; makes no slow calls."""
    return registry.statuses()


@app.get("/api/units", response_model=list[UnitInfo])
def units():
    """Canonical unit codes accepted in quantities, with their dimension."""
    return [UnitInfo(code=code, dimension=dim.value) for code, (dim, _) in UNITS.items()]


@app.post("/api/inventory/stock-status", response_model=list[StockStatus])
def inventory_stock_status(request: StockStatusRequest):
    """Derived low-stock status for client-supplied inventory; stores nothing."""
    return stock_statuses(request.inventory)


@app.get("/api/ingredients", response_model=list[Ingredient])
def ingredients():
    """Ingredient catalog: a fixed, reviewed list (130 items since SKH-37b, ADR-055)."""
    return sorted(INGREDIENTS, key=lambda i: i.name)


@app.post("/api/recipes/match", response_model=MatchResponse)
def match(request: MatchRequest, registry: RecipeRegistry = Depends(get_registry)):
    try:
        resolved = resolve_inventory(request.inventory)
        # What's actually in the kitchen (not items marked out) decides what online sources search for.
        ingredient_ids = sorted(i for i, rec in resolved.by_ingredient_id.items() if rec.availability != "out")
        filters = DiscoveryFilters(meal_type=request.meal_type, cuisine=request.cuisine, occasion=request.occasion,
                                   dish=request.dish, assume_staples=request.assume_staples, query=request.query)
        # Passed only when it carries something (filters, or staples assumed), as before for other sources.
        recipes, sources = registry.candidates(ingredient_ids, filters if filters.active or filters.assume_staples or filters.query_words else None)
        return match_recipes(recipes, request).model_copy(update={"sources": sources})
    except InventoryInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@app.post("/api/deductions/preview", response_model=DeductionProposal)
def deductions_preview(request: DeductionPreviewRequest, registry: RecipeRegistry = Depends(get_registry)):
    """Preview only: computes proposed deductions and writes nothing."""
    recipe = _recipe_or_404(registry, request.recipe_id)
    try:
        return preview_deduction(recipe, request.inventory, request.servings_cooked)
    except InventoryInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@app.post("/api/deductions/apply", response_model=DeductionApplyResponse)
def deductions_apply(request: DeductionApplyRequest, registry: RecipeRegistry = Depends(get_registry)):
    """Apply only the confirmed lines of a server-recomputed preview. Returns the updated
    inventory and an undo snapshot; stores nothing (inventory lives with the client, ADR-017)."""
    recipe = _recipe_or_404(registry, request.recipe_id)
    try:
        return apply_deduction(recipe, request.inventory, request.servings_cooked, request.include)
    except (InventoryInputError, DeductionInputError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@app.post("/api/deductions/undo", response_model=DeductionUndoResponse)
def deductions_undo(request: DeductionUndoRequest):
    """Restore a batch's before-snapshots; 409 if any affected item changed since."""
    try:
        inventory, restored = undo_deduction(request.batch, request.inventory)
    except UndoConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    return DeductionUndoResponse(inventory=inventory, restored=restored)


@app.post("/api/quantities/combine", response_model=list[QuantityCombineResult])
def quantities_combine(request: QuantityCombineRequest):
    """For each pair, the sum when both amounts are known and units compatible; otherwise why not."""
    return [combine_quantities(p.existing, p.incoming) for p in request.pairs]


@app.post("/api/grocery/transfer", response_model=GroceryTransferResponse)
def grocery_transfer(request: GroceryTransferRequest):
    """What moving purchased items into My Kitchen would do, per item, plus the resulting inventory.
    Stores nothing; the client applies the result only after the user confirms (ADR-011, ADR-034)."""
    try:
        return plan_transfer(request)
    except (InventoryInputError, TransferInputError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


# Recognition (ADR-035, ADR-037): simulated by default; real AI only when configured AND requested.
_REAL_VISION = vision_from_env()
Recognition = Literal["mock", "claude"]


def get_real_vision() -> Optional[ClaudeVision]:
    return _REAL_VISION


def choose_provider(recognition: str, real: Optional[ClaudeVision]) -> VisionProvider:
    if recognition == "mock":
        return default_provider()
    status = recognition_status(real)
    if not status.available or real is None:
        raise HTTPException(status_code=503, detail=status.message)
    return real


async def scan_bytes(data: bytes, source: str, provider: VisionProvider) -> ScanResult:
    """Run a scan off the event loop (a real provider makes a network call). Maps provider failures."""
    try:
        return await run_in_threadpool(run_scan, data, source, provider)
    except VisionError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from None


@app.get("/api/scans/recognition", response_model=RecognitionStatus)
def scan_recognition(real: Optional[ClaudeVision] = Depends(get_real_vision)):
    """Whether real AI recognition is set up on this device. Never calls the AI service."""
    return recognition_status(real)


@app.post("/api/scans", response_model=ScanResult)
async def create_scan(request: Request, recognition: Recognition = Query("mock"),
                      real: Optional[ClaudeVision] = Depends(get_real_vision)):
    """Validate an uploaded photo (raw image bytes as the request body) and return ingredient
    suggestions. Processed in memory only; nothing is written to disk or kept (ADR-035).
    `recognition=mock` (default) gives simulated suggestions that don't depend on the photo;
    `recognition=claude` sends the photo to the Claude API when this device is set up for it (ADR-037)."""
    provider = choose_provider(recognition, real)
    try:
        content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type.startswith("multipart/"):
            raise ScanInputError(415, "Send the image bytes as the request body, not as a form upload.")
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > MAX_IMAGE_BYTES:
            raise ScanInputError(413, f"Photo is too large. The limit is {MAX_IMAGE_BYTES // 1_048_576} MB.")
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_IMAGE_BYTES:   # stop reading early; never buffer an oversized upload
                raise ScanInputError(413, f"Photo is too large. The limit is {MAX_IMAGE_BYTES // 1_048_576} MB.")
        return await scan_bytes(bytes(body), "upload", provider)
    except ScanInputError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from None


# Camera (SKH-07, ADR-032/036). Off unless SKH_CAMERA=rpicam; one capture at a time.
_CAMERA = camera_from_env()
_capture_lock = asyncio.Lock()


def get_camera() -> CameraAdapter:
    return _CAMERA


@app.get("/api/camera", response_model=CameraStatus)
async def camera_status(camera: CameraAdapter = Depends(get_camera)):
    """Whether a camera is set up and detected. Never captures."""
    if _capture_lock.locked():
        return CameraStatus(configured=True, available=True, busy=True, message="Taking a photo…")
    return await camera.status()


@app.post("/api/scans/capture", response_model=ScanResult)
async def capture_scan(camera: CameraAdapter = Depends(get_camera), recognition: Recognition = Query("mock"),
                       real: Optional[ClaudeVision] = Depends(get_real_vision)):
    """Take a photo with the Pi camera and run it through the same scan path as an upload.
    The JPEG is read from rpicam-still's stdout and kept in memory only (ADR-035/036)."""
    provider = choose_provider(recognition, real)   # refuse before using the camera if AI isn't set up
    if _capture_lock.locked():   # no await between this check and acquiring: overlapping taps are refused
        raise HTTPException(status_code=409, detail="A photo is already being taken. Wait for it to finish.")
    async with _capture_lock:
        try:
            data = await camera.capture()
        except CameraError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.message) from None
    try:
        result = await scan_bytes(data, "camera", provider)
    except ScanInputError:
        raise HTTPException(status_code=502, detail="The camera returned an unusable image. Try again, or choose a photo.") from None
    result.preview_data_url = f"data:{result.image.media_type};base64,{base64.b64encode(data).decode()}"
    return result


# ------------------------------------------------- Gordon, the cooking assistant (ADR-049)
_GORDON = gordon_from_env()
_GORDON_LIMITS = RateLimiter()


def get_gordon() -> Optional[Gordon]:
    """Dependency so tests can swap in a Gordon with a mocked client."""
    return _GORDON


def get_gordon_limits() -> RateLimiter:
    return _GORDON_LIMITS


@app.get("/api/assistant/status", response_model=AssistantStatus)
def assistant_status_endpoint(gordon: Optional[Gordon] = Depends(get_gordon)):
    """Whether AI Gordon is set up; never calls the API and never reveals the key."""
    return assistant_status(gordon)


@app.post("/api/assistant/chat", response_model=AssistantReply)
def assistant_chat(body: AssistantRequest, request: Request, gordon: Optional[Gordon] = Depends(get_gordon),
                   limits: RateLimiter = Depends(get_gordon_limits), registry: RecipeRegistry = Depends(get_registry)):
    """One question to Gordon. Simulated when asked for, or when AI Gordon isn't available (labelled)."""
    real = gordon is not None and assistant_status(gordon).real_available and body.mode == "auto"
    if not real:
        return simulated_reply(body)
    blocked = limits.check(request.client.host if request.client else "unknown")
    if blocked:
        raise HTTPException(status_code=429, detail=blocked)
    recipe = None
    if body.recipe_id:
        try:
            recipe = registry.get(body.recipe_id)
        except SourceUnavailable:
            recipe = None
    try:
        return gordon.reply(body, recipe)
    except AssistantError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from None


class ConvertRequest(BaseModel):
    amount: str
    from_unit: str
    to_unit: str


@app.post("/api/assistant/convert", response_model=Conversion)
def assistant_convert(body: ConvertRequest):
    """The deterministic converter Gordon uses, for the app's own converter (works offline)."""
    return convert_tool(body.amount, body.from_unit, body.to_unit)


# ------------------------------------------------- split-screen cooking (ADR-050)
_SIDE_WINDOW = side_window_from_env()


def get_side_window() -> SideWindow:
    """Dependency so tests can swap in a side window with a fake launcher."""
    return _SIDE_WINDOW


def _from_this_app(request: Request) -> None:
    """Only the Hub's own pages may open or close the side window: a website shown in it (another
    origin) must not be able to. Browsers send Origin on cross-site POSTs; same-origin and the
    configured frontend origins are allowed."""
    origin = request.headers.get("origin")
    site = request.headers.get("sec-fetch-site")
    same = f"{request.url.scheme}://{request.headers.get('host', '')}"
    if site == "cross-site" or (origin is not None and origin != same and origin not in cors_origins()):
        raise HTTPException(status_code=403, detail="Only Smart Kitchen Hub itself can open or close the website window.")


@app.get("/api/side-window", response_model=SideWindowStatus)
def side_window_status(side: SideWindow = Depends(get_side_window)):
    """Whether this device can show a recipe's original page beside the Hub, and whether one is open."""
    return side.status()


@app.post("/api/side-window/open", response_model=SideWindowStatus)
def side_window_open(body: SideWindowRequest, request: Request, side: SideWindow = Depends(get_side_window),
                     registry: RecipeRegistry = Depends(get_registry)):
    """Open a known recipe's page on the right half (replaces any open one): TheMealDB's own page for its
    recipes (ADR-053), otherwise the original page the provider names (ADR-050)."""
    _from_this_app(request)
    if not side.status().enabled:
        raise HTTPException(status_code=503, detail=side.status().message)
    recipe = _recipe_or_404(registry, body.recipe_id)
    page = side_window_page(recipe)
    if page is None:
        raise HTTPException(status_code=409, detail="This recipe has no original web page to open.")
    try:
        return side.open(recipe.id, page.url, page.showing, page.site_name)
    except SideWindowError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from None


@app.post("/api/side-window/close", response_model=SideWindowStatus)
def side_window_close(request: Request, side: SideWindow = Depends(get_side_window)):
    """Close the website window. Never touches the kiosk window."""
    _from_this_app(request)
    return side.close()


# ------------------------------------------------- scan with phone (ADR-052)
# The kiosk side lives here, on the local-only API. The phone side is a separate small app on its own
# port (app/phone_scan.py) that can reach none of these routes.
_PHONE = PhoneScanService(PhoneScanSettings.from_env(), provider_for=lambda r: choose_provider(r, get_real_vision()))


def get_phone_scan() -> PhoneScanService:
    """Dependency so tests can swap in a phone-scan service with its own settings."""
    return _PHONE


def _phone_error(exc: PhoneScanError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=exc.message)


@app.get("/api/phone-scan", response_model=PhoneScanStatus)
def phone_scan_status(phone: PhoneScanService = Depends(get_phone_scan)):
    """Whether this device can pair with a phone right now."""
    return phone.status()


@app.post("/api/phone-scan/sessions", response_model=PhoneScanSessionOut)
def phone_scan_start(body: PhoneScanStart, request: Request, phone: PhoneScanService = Depends(get_phone_scan)):
    """A new single-use pairing code for one photo (replaces any earlier one). The URL is for the QR code only."""
    _from_this_app(request)
    try:
        return phone.start(body.recognition)
    except PhoneScanError as exc:
        raise _phone_error(exc) from None


@app.get("/api/phone-scan/sessions/{session_id}", response_model=PhoneScanPoll)
def phone_scan_poll(session_id: str, phone: PhoneScanService = Depends(get_phone_scan)):
    """Progress of the phone scan; the result is handed over once and then dropped from memory."""
    try:
        return phone.store.poll(session_id)
    except PhoneScanError as exc:
        raise _phone_error(exc) from None


@app.post("/api/phone-scan/sessions/{session_id}/cancel", response_model=PhoneScanStatus)
def phone_scan_cancel(session_id: str, request: Request, phone: PhoneScanService = Depends(get_phone_scan)):
    """Cancel on the Hub: the code stops working at once."""
    _from_this_app(request)
    phone.store.cancel(session_id)
    return phone.status()


# ------------------------------------------------- built frontend (Pi kiosk, ADR-031)
# Mounted last so every /api route above takes precedence. Only when SKH_STATIC_DIR is set.
_static = static_dir()
if _static is not None:
    app.mount("/", StaticFiles(directory=_static, html=True), name="frontend")
