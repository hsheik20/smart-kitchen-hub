"""Resolve client-supplied inventory records to catalog ingredients.

Shared by matching and deduction preview. Pure: inputs are never mutated.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .catalog import BY_ID, clean_text, is_known_id, lookup_id
from .models import InventoryConflict, InventoryRecord, RecipeIngredient


class InventoryInputError(ValueError):
    """Client inventory cannot be interpreted unambiguously (reported as HTTP 422)."""


@dataclass
class ResolvedInventory:
    by_ingredient_id: dict[str, InventoryRecord] = field(default_factory=dict)
    by_unmapped_name: dict[str, InventoryRecord] = field(default_factory=dict)
    # Catalog ingredients that several records resolve to (old saved data after the catalog grew,
    # ADR-039). None of these records is used for that ingredient until the user resolves it.
    conflicts: dict[str, list[InventoryRecord]] = field(default_factory=dict)

    @property
    def kitchen_size(self) -> int:
        """Available, non-staple catalog ingredients on hand (used to explain ranking, ADR-042)."""
        return sum(1 for i, r in self.by_ingredient_id.items()
                   if r.availability != "out" and not (BY_ID.get(i) and BY_ID[i].is_staple))

    @property
    def unmapped_names(self) -> list[str]:
        return sorted(r.display_name for r in self.by_unmapped_name.values())

    def find(self, ing: RecipeIngredient) -> Optional[InventoryRecord]:
        if ing.ingredient_id is not None:
            return self.by_ingredient_id.get(ing.ingredient_id)
        return self.by_unmapped_name.get(clean_text(ing.display_name))

    def conflict_for(self, ing: RecipeIngredient) -> Optional[list[InventoryRecord]]:
        return self.conflict_for_id(ing.ingredient_id)

    def conflict_for_id(self, ingredient_id: Optional[str]) -> Optional[list[InventoryRecord]]:
        return self.conflicts.get(ingredient_id) if ingredient_id is not None else None

    def conflict_summaries(self) -> list[InventoryConflict]:
        return [InventoryConflict(ingredient_id=i, ingredient_name=BY_ID[i].name,
                                  item_ids=[r.id for r in recs], display_names=[r.display_name for r in recs])
                for i, recs in sorted(self.conflicts.items())]


def resolve_inventory(records: list[InventoryRecord]) -> ResolvedInventory:
    """Map each record to a catalog id (explicit id first, then name lookup).

    Unmapped names are kept (and reported), never dropped. Records the user kept separate from the
    catalog (`link_to_catalog=False`) are never looked up. Two records with the same explicit
    ingredient_id, or the same unmapped name, are rejected: the frontend never creates those, and
    without persistence there is no rule for which one a deduction should come from (ADR-017).

    Several records that resolve to one ingredient only because the catalog grew (at least one of
    them was saved without an ingredient_id) are not an error: they are reported as a conflict for
    the user to resolve, and none of them is used for that ingredient meanwhile (ADR-039).
    """
    out = ResolvedInventory()
    seen_record_ids: set[str] = set()
    explicit: set[str] = set()
    grouped: dict[str, list[InventoryRecord]] = {}
    for rec in records:
        if rec.id is not None:
            if rec.id in seen_record_ids:
                raise InventoryInputError(f"duplicate inventory record id '{rec.id}'")
            seen_record_ids.add(rec.id)
        if rec.ingredient_id is not None:
            if not is_known_id(rec.ingredient_id):
                raise InventoryInputError(f"unknown ingredient_id '{rec.ingredient_id}'; see GET /api/ingredients")
            if rec.ingredient_id in explicit:
                raise InventoryInputError(f"more than one inventory record for ingredient '{rec.ingredient_id}'")
            explicit.add(rec.ingredient_id)
            ing_id: Optional[str] = rec.ingredient_id
        elif rec.link_to_catalog:
            ing_id = lookup_id(rec.display_name)
        else:
            ing_id = None
        if ing_id is not None:
            grouped.setdefault(ing_id, []).append(rec)
        else:
            key = clean_text(rec.display_name)
            if key in out.by_unmapped_name:
                raise InventoryInputError(f"more than one inventory record named '{rec.display_name}'")
            out.by_unmapped_name[key] = rec
    for ing_id, recs in grouped.items():
        if len(recs) == 1:
            out.by_ingredient_id[ing_id] = recs[0]
        else:
            names = {clean_text(r.display_name) for r in recs if r.ingredient_id is None}
            if len(names) < sum(1 for r in recs if r.ingredient_id is None):
                # Same unmapped name twice was already a client error before the catalog grew.
                raise InventoryInputError(f"more than one inventory record named '{recs[-1].display_name}'")
            out.conflicts[ing_id] = recs
    return out
