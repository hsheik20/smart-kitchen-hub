"""Move purchased grocery items into My Kitchen (UX-03, ADR-034).

Stateless like deductions (ADR-017/025): the client sends its inventory and the
purchased items with the amounts the user confirmed; the server returns what
would happen to each item and the resulting inventory. Nothing is stored, and
the client applies the result only after the user confirms.

Rules (ADR-011, ADR-026):
- One inventory record per ingredient: a purchase for an ingredient already in
  My Kitchen updates that record instead of creating a duplicate.
- Amounts are added only when both are known and the units are compatible
  (`combine_quantities`). Otherwise nothing is guessed: the user chooses to keep
  the kitchen amount (default) or use the purchased amount.
- A used-up item is restocked with the purchased amount.
- An unknown purchased amount stays unknown: the item is present, but no recipe
  will treat it as enough.
- Items already transferred are skipped, so repeating the action never counts
  a purchase twice.
"""
from __future__ import annotations

import uuid

from .apply import combine_quantities
from .catalog import BY_ID, clean_text, lookup_id
from .inventory import resolve_inventory
from .models import (
    Availability,
    GroceryTransferLine,
    GroceryTransferRequest,
    GroceryTransferResponse,
    InventoryRecord,
)


class TransferInputError(ValueError):
    """Request cannot be interpreted (HTTP 422)."""


def _key_for(ingredient_id: str | None, display_name: str) -> str:
    if ingredient_id is not None:
        if ingredient_id not in BY_ID:
            raise TransferInputError(f"unknown ingredient_id '{ingredient_id}'; see GET /api/ingredients")
        return ingredient_id
    return lookup_id(display_name) or f"name:{clean_text(display_name)}"


def _record_key(rec: InventoryRecord) -> str:
    return _key_for(rec.ingredient_id, rec.display_name)


def plan_transfer(request: GroceryTransferRequest) -> GroceryTransferResponse:
    resolved = resolve_inventory(request.inventory)  # same validation as matching: no duplicate ids, known ids
    records = list(request.inventory)
    # Items kept separate from the catalog (ADR-039) are keyed by name only, like any unmapped item.
    index = {(_record_key(r) if r.link_to_catalog else f"name:{clean_text(r.display_name)}"): i for i, r in enumerate(records)}
    seen_grocery: set[str] = set()
    lines: list[GroceryTransferLine] = []

    for item in request.items:
        if item.grocery_id in seen_grocery:
            raise TransferInputError(f"grocery item '{item.grocery_id}' listed more than once")
        seen_grocery.add(item.grocery_id)
        base = {"grocery_id": item.grocery_id, "display_name": item.display_name, "incoming": item.quantity}

        if item.already_transferred:
            lines.append(GroceryTransferLine(**base, status="already_transferred",
                                             reason="Already added to My Kitchen; not counted again"))
            continue

        key = _key_for(item.ingredient_id, item.display_name)
        ingredient_id = key if key in BY_ID else None
        if key in resolved.conflicts:
            names = ", ".join(f"“{r.display_name}”" for r in resolved.conflicts[key])
            raise TransferInputError(f"Several items in My Kitchen count as {BY_ID[key].name} ({names}). "
                                     "Choose how to keep them in My Kitchen first, then move this item.")
        pos = index.get(key)

        if pos is None:
            new = InventoryRecord(id=uuid.uuid4().hex, ingredient_id=ingredient_id,
                                  display_name=BY_ID[key].name if ingredient_id else item.display_name,
                                  availability=Availability.AVAILABLE, quantity=item.quantity)
            records.append(new)
            index[key] = len(records) - 1
            lines.append(GroceryTransferLine(**base, status="new", inventory_item_id=new.id, after=new.quantity,
                                             reason="New in My Kitchen"))
            continue

        existing = records[pos]
        if existing.availability == Availability.OUT:
            status, after, reason = "restock", item.quantity, "Was used up; now the purchased amount"
        else:
            combined = combine_quantities(existing.quantity, item.quantity)
            if combined.combinable and combined.result is not None:
                status, after, reason = "added", combined.result, "Added to the amount in My Kitchen"
            else:
                choice = request.choices.get(item.grocery_id, "keep")
                after = existing.quantity if choice == "keep" else item.quantity
                status, reason = "conflict", combined.reason
        records[pos] = existing.model_copy(update={"quantity": after, "availability": Availability.AVAILABLE})
        lines.append(GroceryTransferLine(**base, status=status, inventory_item_id=existing.id,
                                         before=existing.quantity, before_availability=existing.availability,
                                         after=after, reason=reason))

    unknown_choices = set(request.choices) - seen_grocery
    if unknown_choices:
        raise TransferInputError(f"choices given for items not in the request: {sorted(unknown_choices)}")
    return GroceryTransferResponse(inventory=records, lines=lines)
