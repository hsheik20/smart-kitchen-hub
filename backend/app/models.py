"""Pydantic v2 schemas for structured recipes, quantities, inventory records,
matching results, and deduction previews.

Follows docs/DATA_MODELS.md. Deviations are recorded in docs/DECISIONS.md
(ADR-016 to ADR-020).
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Literal, Optional

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

from .units import UNITS

# Upper bound on any single amount; rejects absurd input without guessing intent.
MAX_AMOUNT = Decimal("1000000")


# ---------------------------------------------------------------- quantities
class QuantityAccuracy(str, Enum):
    EXACT = "exact"          # measured, from a label, or stated by a recipe
    ESTIMATED = "estimated"  # user's approximation
    UNKNOWN = "unknown"      # skipped or not stated


class Quantity(BaseModel):
    """An amount + unit + how sure we are. Unknown stays unknown (amount=None)."""

    model_config = ConfigDict(extra="forbid")

    amount: Optional[Decimal] = Field(default=None, gt=0, le=MAX_AMOUNT)
    unit: Optional[str] = None
    accuracy: QuantityAccuracy
    display_text: Optional[str] = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def _check_consistency(self) -> "Quantity":
        if self.accuracy == QuantityAccuracy.UNKNOWN and self.amount is not None:
            raise ValueError("accuracy 'unknown' requires amount to be null")
        if self.accuracy != QuantityAccuracy.UNKNOWN and self.amount is None:
            raise ValueError("an amount is required unless accuracy is 'unknown'")
        if self.unit is not None and self.unit not in UNITS:
            raise ValueError(f"unknown unit '{self.unit}'; expected one of {sorted(UNITS)}")
        if self.amount is not None and self.unit is None:
            raise ValueError("a unit is required when an amount is given")
        return self

    @classmethod
    def unknown(cls, display_text: Optional[str] = None) -> "Quantity":
        return cls(accuracy=QuantityAccuracy.UNKNOWN, display_text=display_text)


# ------------------------------------------------------------ ingredient catalog
class Ingredient(BaseModel):
    id: str
    name: str
    aliases: list[str] = []
    category: Optional[str] = None
    default_unit: Optional[str] = None
    is_staple: bool = False


# ------------------------------------------------------------------- recipes
class RecipeSource(BaseModel):
    """Where a recipe comes from (ADR-040). Three roles are kept apart and unknown values stay None:
    the *creator* who wrote it, the *publisher* that first published it, and the *provider* (API or
    dataset) this hub got it from, named by `name`."""

    provider: str                              # provider id, also the recipe-id namespace ("seed", "themealdb")
    provider_recipe_id: Optional[str] = None   # the provider's own id, without the namespace
    name: str                                  # provider display name
    url: Optional[HttpUrl] = None              # the recipe's page at the provider
    original_url: Optional[HttpUrl] = None     # where the provider says the recipe came from (M4.3)
    # `author` was renamed to `creator` on Dec 3 (M4.1a); the old key is still accepted on input.
    creator: Optional[str] = Field(default=None, validation_alias=AliasChoices("creator", "author"))
    publisher: Optional[str] = None
    license_note: Optional[str] = None
    license: Optional[str] = None              # e.g. "CC BY-NC 3.0 ES", from the reviewed source policy (ADR-042)
    license_url: Optional[HttpUrl] = None
    instruction_display_allowed: bool
    retrieved_at: Optional[datetime] = None
    is_sample_data: bool = False   # True for the project's original demo recipes


class RecipeRating(BaseModel):
    """Only ever populated from a provider. Never computed or defaulted."""

    value: float
    scale_max: float
    review_count: Optional[int] = None
    provider: str
    retrieved_at: datetime


class Substitution(BaseModel):
    replacement: str
    ingredient_id: Optional[str] = None
    note: Optional[str] = None


class RecipeIngredient(BaseModel):
    ingredient_id: Optional[str]
    display_name: str
    quantity: Quantity
    preparation: Optional[str] = None
    optional: bool = False
    group: Optional[str] = None
    substitutions: list[Substitution] = []
    original_text: Optional[str] = Field(default=None, max_length=200)   # the source's own line, original language (ADR-042)


class RecipeStep(BaseModel):
    number: int = Field(ge=1)
    text: str
    ingredient_refs: list[str] = []
    timer_seconds: Optional[int] = Field(default=None, gt=0)
    safety_note: Optional[str] = None


class RecipeTag(BaseModel):
    """One classification of a recipe and where it came from (ADR-056). Unknown = no tag, never guessed."""
    facet: Literal["occasion", "cuisine", "dish"]
    value: str = Field(max_length=30)
    basis: Literal["provider", "rule"]          # the source's own field, or a reviewed rule (classify.py)
    detail: str = Field(default="", max_length=80)   # e.g. 'TheMealDB category "Breakfast"', 'title says "soup"'


class Recipe(BaseModel):
    id: str
    title: str
    source: RecipeSource
    servings: Optional[int] = Field(default=None, ge=1)
    prep_minutes: Optional[int] = Field(default=None, ge=0)
    cook_minutes: Optional[int] = Field(default=None, ge=0)
    total_minutes: Optional[int] = Field(default=None, ge=0)
    ingredients: list[RecipeIngredient]
    steps: list[RecipeStep]
    notes: list[str] = []
    safety_cautions: list[str] = []
    tags: list[str] = []
    rating: Optional[RecipeRating] = None
    language: Optional[str] = Field(default=None, pattern=r"^[a-z]{2}$")   # language the steps are written in, when known
    meal_types: list[str] = []   # e.g. ["main"]; from the provider's category, never guessed (ADR-048)
    cuisines: list[str] = []     # our cuisine ids incl. groups, e.g. ["italian", "mediterranean"]; unknown = []
    special_equipment: list[str] = []   # appliances most kitchens lack, e.g. "Thermomix" (ADR-042)
    occasions: list[str] = []    # breakfast / lunch / dinner / snack (ADR-056); unknown = []
    dishes: list[str] = []       # dish categories, e.g. ["rice", "seafood"] (ADR-056); unknown = []
    classifications: list[RecipeTag] = []   # every occasion, cuisine and dish tag with its source

    @model_validator(mode="after")
    def _check_structure(self) -> "Recipe":
        if not self.ingredients:
            raise ValueError("a recipe needs at least one ingredient")
        numbers = [s.number for s in self.steps]
        if numbers != list(range(1, len(self.steps) + 1)):
            raise ValueError("steps must be numbered 1..n in order")
        if not self.source.instruction_display_allowed and self.steps:
            raise ValueError("steps must be empty when instruction display is not allowed")
        ids = [i.ingredient_id for i in self.ingredients if i.ingredient_id is not None]
        if len(ids) != len(set(ids)):
            raise ValueError("an ingredient_id may appear only once per recipe")
        known = set(ids)
        for step in self.steps:
            unknown_refs = set(step.ingredient_refs) - known
            if unknown_refs:
                raise ValueError(f"step {step.number} references ingredients not in the recipe: {sorted(unknown_refs)}")
        return self


# ----------------------------------------------------------------- inventory
class Availability(str, Enum):
    AVAILABLE = "available"
    OUT = "out"


class InventoryRecord(BaseModel):
    """An inventory item supplied by the client.

    There is no persistence yet (ADR-012), so the matching and deduction-preview
    endpoints receive inventory in the request body (ADR-017). Availability is
    independent of quantity (ADR-008).
    """

    model_config = ConfigDict(extra="forbid")

    id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    ingredient_id: Optional[str] = Field(default=None, max_length=64)
    display_name: str = Field(min_length=1, max_length=80)
    availability: Availability = Availability.AVAILABLE
    quantity: Quantity = Field(default_factory=Quantity.unknown)
    low_stock_threshold: Optional[Quantity] = None   # user-set; used only by stock status
    location: Optional[str] = Field(default=None, max_length=40)
    # False when the user chose to keep this item separate from the catalog (resolving an
    # inventory conflict, ADR-039): its name is then never looked up, so it never matches recipes.
    link_to_catalog: bool = True

    @model_validator(mode="after")
    def _unlinked_has_no_id(self) -> "InventoryRecord":
        if not self.link_to_catalog and self.ingredient_id is not None:
            raise ValueError("an item kept separate from the catalog (link_to_catalog=false) cannot have an ingredient_id")
        return self


class InventoryConflict(BaseModel):
    """Two or more inventory items that now resolve to the same catalog ingredient (ADR-039).

    Happens to data saved before the catalog grew, e.g. "purified water" (saved as unmapped)
    next to "water". Nothing is merged or chosen automatically: the user resolves it.
    """
    ingredient_id: str
    ingredient_name: str
    item_ids: list[Optional[str]]
    display_names: list[str]


# ------------------------------------------------------------------ matching
CheckStatus = Literal[
    "have_enough",             # comparable and on hand >= required
    "have_unknown_amount",     # on hand, but recipe or inventory amount unknown
    "have_insufficient",       # comparable and on hand < required
    "have_incompatible_unit",  # on hand, units cannot be compared (e.g. g vs tsp)
    "assumed_staple",          # not in inventory; staple assumed on hand by request (ADR-018)
    "missing",
    "optional_missing",
    "cant_check",              # not in the ingredient catalog and no inventory item with the same name (M4.2)
]


class IngredientCheck(BaseModel):
    ingredient_id: Optional[str]
    display_name: str
    optional: bool = False
    status: CheckStatus
    required: Quantity
    on_hand: Optional[Quantity] = None
    shortfall: Optional[Quantity] = None   # only when comparable and insufficient


class RecipeMatch(BaseModel):
    recipe_id: str
    title: str
    source_name: str
    is_sample_data: bool
    total_minutes: Optional[int]
    servings: Optional[int]                 # as written by the recipe
    servings_requested: Optional[int] = None
    scale_factor: Optional[Decimal] = None  # None => amounts as written
    checks: list[IngredientCheck]
    match_pct: Optional[int]                # presence-based, over *checkable* required ingredients; None if none are checkable
    required_count: int = 0                 # required (non-optional) ingredient lines
    checkable_count: int = 0                # required lines the hub could check (all except cant_check)
    cant_check: list[str] = []              # required, not in the catalog: never counted as missing (M4.2)
    optional_cant_check: list[str] = []     # optional lines not in the catalog: shown only, never counted
    missing: list[str]                      # required ingredients not on hand
    shortages: list[str]                    # on hand but less than required
    cannot_compare: list[str]               # on hand, amount unknown or units incompatible
    assumed_staples: list[str]
    kitchen_uses: int = 0      # distinct non-staple kitchen ingredients the recipe uses (ADR-042)
    special_equipment: list[str] = []
    occasions: list[str] = []  # ADR-056
    dishes: list[str] = []
    cuisines: list[str] = []
    rank_reasons: list[str]
    reason_rules: list[str] = []   # one ranking-rule code per reason, or "info" (M4.4)
    rating: Optional[RecipeRating] = None


class MatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inventory: list[InventoryRecord] = Field(default_factory=list, max_length=200)
    assume_staples: bool = False
    max_minutes: Optional[int] = Field(default=None, ge=1, le=1440)
    servings: Optional[int] = Field(default=None, ge=1, le=30)
    meal_type: Optional[Literal["breakfast", "main", "dessert", "starter", "side"]] = None   # ADR-048
    cuisine: Optional[str] = Field(default=None, max_length=30)
    occasion: Optional[Literal["breakfast", "lunch", "dinner", "snack"]] = None   # ADR-056
    dish: Optional[str] = Field(default=None, max_length=30)
    query: Optional[str] = Field(default=None, max_length=60)   # recipe-name search (ADR-061); blank = none

    @field_validator("query")
    @classmethod
    def _blank_query_is_none(cls, v: Optional[str]) -> Optional[str]:
        v = " ".join((v or "").split())
        return v or None

    @field_validator("cuisine")
    @classmethod
    def _known_cuisine(cls, v: Optional[str]) -> Optional[str]:
        from .discovery import CUISINES
        if v is not None and v not in CUISINES:
            raise ValueError(f"unknown cuisine '{v}'; expected one of {sorted(CUISINES)}")
        return v

    @field_validator("dish")
    @classmethod
    def _known_dish(cls, v: Optional[str]) -> Optional[str]:
        from .discovery import DISHES
        if v is not None and v not in DISHES:
            raise ValueError(f"unknown dish category '{v}'; expected one of {sorted(DISHES)}")
        return v


class SourceStatus(BaseModel):
    """How one recipe provider answered this request (ADR-040). Shown quietly in the UI."""
    provider: str
    name: str
    state: Literal["ok", "off", "unavailable"]
    recipe_count: Optional[int] = None    # recipes this provider contributed; None when unavailable
    message: str


class RankingRule(BaseModel):
    """One step of the deterministic order recipes are listed in (M4.4, SKH-29)."""
    code: str
    description: str


class MatchResponse(BaseModel):
    sources: list[SourceStatus] = []      # one entry per provider (ADR-040)
    matches: list[RecipeMatch]
    unmapped_inventory: list[str]   # inventory names not in the catalog; kept, never dropped
    inventory_conflicts: list[InventoryConflict] = []   # ADR-039; empty unless old saved data needs a choice
    assume_staples: bool
    data_note: str
    ranking_rules: list[RankingRule] = []   # the order, step by step (M4.4)


# ---------------------------------------------------------------- deductions
class DeductionLineStatus(str, Enum):
    WILL_DEDUCT = "will_deduct"
    WILL_DEDUCT_TO_ZERO = "will_deduct_to_zero"
    SKIP_RECIPE_AMOUNT_UNKNOWN = "skip_recipe_amount_unknown"
    SKIP_INVENTORY_AMOUNT_UNKNOWN = "skip_inventory_amount_unknown"
    SKIP_INCOMPATIBLE_UNITS = "skip_incompatible_units"
    SKIP_NOT_IN_INVENTORY = "skip_not_in_inventory"
    SKIP_INVENTORY_CONFLICT = "skip_inventory_conflict"   # several kitchen items count as this ingredient (ADR-039)


class DeductionLine(BaseModel):
    ingredient_id: Optional[str]
    display_name: str
    inventory_item_id: Optional[str]
    required: Quantity                       # after scaling
    on_hand: Optional[Quantity] = None
    deduct: Optional[Quantity] = None        # None for SKIP_* lines
    resulting: Optional[Quantity] = None     # None when skipped or reaching zero
    proposed_availability: Optional[Availability] = None  # OUT when reaching zero
    status: DeductionLineStatus
    include: bool = True                     # optional ingredients default to False
    note: Optional[str] = None


class DeductionPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipe_id: str = Field(min_length=1, max_length=100)
    servings_cooked: Optional[int] = Field(default=None, ge=1, le=30)
    inventory: list[InventoryRecord] = Field(default_factory=list, max_length=200)


class DeductionProposal(BaseModel):
    recipe_id: str
    preview_only: Literal[True] = True       # nothing is written (ADR-010)
    servings_cooked: Optional[int]
    scale_factor: Optional[Decimal]
    lines: list[DeductionLine]
    unmapped_inventory: list[str] = []
    inventory_conflicts: list[InventoryConflict] = []
    warnings: list[str] = []
    created_at: datetime


# --------------------------------------------------------------- stock status
class UnitInfo(BaseModel):
    code: str
    dimension: str


class StockStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inventory: list[InventoryRecord] = Field(default_factory=list, max_length=200)


class StockStatus(BaseModel):
    """Derived, never stored (DATA_MODELS §5). `low`/`ok` only when comparable."""

    id: Optional[str]
    display_name: str
    status: Literal["out", "low", "ok", "unknown"]
    reason: str


# ------------------------------------------------- deduction apply / undo (ADR-025)
class QuantityState(BaseModel):
    """Snapshot of the fields a deduction changes."""

    quantity: Quantity
    availability: Availability


class DeductionBatchLine(BaseModel):
    inventory_item_id: str = Field(min_length=1, max_length=64)
    ingredient_id: Optional[str] = None
    display_name: str
    before: QuantityState
    after: QuantityState


class DeductionBatch(BaseModel):
    """What one confirmed cooking deduction changed; enough to undo it exactly."""

    id: str = Field(min_length=1, max_length=64)
    recipe_id: str = Field(min_length=1, max_length=100)
    servings_cooked: Optional[int] = None
    lines: list[DeductionBatchLine] = Field(max_length=100)
    created_at: datetime


class DeductionApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipe_id: str = Field(min_length=1, max_length=100)
    servings_cooked: Optional[int] = Field(default=None, ge=1, le=30)
    inventory: list[InventoryRecord] = Field(default_factory=list, max_length=200)
    # Lines the user confirmed, by ingredient_id (or display_name for unmapped ingredients).
    include: list[str] = Field(default_factory=list, max_length=100)


class NotApplied(BaseModel):
    display_name: str
    reason: str


class DeductionApplyResponse(BaseModel):
    inventory: list[InventoryRecord]   # full list, same order as the request
    batch: DeductionBatch
    applied: list[str]
    not_applied: list[NotApplied]


class DeductionUndoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch: DeductionBatch
    inventory: list[InventoryRecord] = Field(default_factory=list, max_length=200)


class DeductionUndoResponse(BaseModel):
    inventory: list[InventoryRecord]
    restored: list[str]


# ------------------------------------------------------ quantity combine (ADR-026)
class QuantityPair(BaseModel):
    model_config = ConfigDict(extra="forbid")

    existing: Optional[Quantity] = None
    incoming: Optional[Quantity] = None


class QuantityCombineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pairs: list[QuantityPair] = Field(max_length=200)


class QuantityCombineResult(BaseModel):
    combinable: bool
    result: Optional[Quantity] = None   # only when combinable
    reason: str


# ------------------------------------------- grocery → My Kitchen transfer (UX-03, ADR-034)
class GroceryTransferItem(BaseModel):
    """A purchased grocery item with the amount the user confirmed for My Kitchen."""

    model_config = ConfigDict(extra="forbid")

    grocery_id: str = Field(min_length=1, max_length=64)
    ingredient_id: Optional[str] = Field(default=None, max_length=64)
    display_name: str = Field(min_length=1, max_length=80)
    quantity: Quantity = Field(default_factory=Quantity.unknown)
    already_transferred: bool = False   # set by the client for items moved before; never counted again


class GroceryTransferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inventory: list[InventoryRecord] = Field(default_factory=list, max_length=200)
    items: list[GroceryTransferItem] = Field(min_length=1, max_length=100)
    # For items whose amounts can't be added: keep the kitchen amount (default) or use the purchased one.
    choices: dict[str, Literal["keep", "replace"]] = Field(default_factory=dict)


TransferStatus = Literal["new", "added", "restock", "conflict", "already_transferred"]


class GroceryTransferLine(BaseModel):
    grocery_id: str
    display_name: str
    status: TransferStatus
    inventory_item_id: Optional[str] = None
    incoming: Quantity
    before: Optional[Quantity] = None              # kitchen amount before (existing items only)
    before_availability: Optional[Availability] = None
    after: Optional[Quantity] = None               # None only for already_transferred
    reason: str


class GroceryTransferResponse(BaseModel):
    """Proposed result; nothing is stored. The client applies `inventory` after the user confirms."""

    inventory: list[InventoryRecord]   # existing records in request order, then new ones
    lines: list[GroceryTransferLine]


# ----------------------------------------------------------- image scans (SKH-08, ADR-035)
class ScanCandidate(BaseModel):
    """A suggested ingredient. No numeric confidence and no quantity: the user confirms and enters amounts."""

    label: str                       # as returned by the provider
    ingredient_id: Optional[str]     # None when the label is not in the catalog
    display_name: str                # catalog name when mapped, otherwise the label
    in_catalog: bool
    # Real providers only (ADR-037): the model's own "clearly visible" vs "a guess", and what it saw.
    certainty: Optional[Literal["visible", "uncertain"]] = None
    evidence: Optional[str] = None


class ScanImageInfo(BaseModel):
    media_type: str                  # detected from the file signature
    size_bytes: int


class ScanResult(BaseModel):
    """Not stored. The image itself is not returned or kept."""

    scan_id: str
    source: Literal["upload", "camera", "phone"]
    provider: str
    simulated: bool                  # True for MockVision: suggestions do not come from the image
    model: Optional[str] = None      # real providers: the model that answered
    food_detected: Optional[bool] = None
    conditions_note: Optional[str] = None   # real providers: photo problems that limited recognition
    notice: Optional[str] = None
    image: ScanImageInfo
    candidates: list[ScanCandidate]
    # Camera captures only: the photo as a data: URL so the screen can show what was taken.
    # Sent once to the local kiosk browser; never stored (uploads already have their own preview).
    preview_data_url: Optional[str] = None


class RecognitionStatus(BaseModel):
    """Whether real AI recognition can be used on this device (ADR-037). The simulated mode is always available."""

    configured: bool                 # SKH_VISION=claude is set
    available: bool                  # configured and an API key is present (not checked against the API)
    provider: Optional[str] = None
    model: Optional[str] = None
    message: str


class CameraStatus(BaseModel):
    configured: bool                 # SKH_CAMERA set on this device
    available: bool                  # camera detected (or currently capturing)
    busy: bool = False               # a capture is in progress
    message: str
