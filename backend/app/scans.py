"""Image scans: validation + ingredient suggestions (SKH-08, ADR-035).

One path for every image source: `run_scan` validates the bytes and asks a
vision provider for suggestions. Upload (`POST /api/scans`) uses it now; the Pi
camera capture (SKH-07, ADR-032) will call the same function, so validation and
recognition are never duplicated.

Privacy (ARCHITECTURE "Security"): images are handled in memory only. Nothing
is written to disk, and nothing about the image is kept after the response.

Providers (ADR-037):
- `MockVision` (default) does NOT look at the image: it returns the same fixed
  demo list for every photo, and every response is marked `simulated`.
- `ClaudeVision` (`app/vision_claude.py`) sends the image to the Claude API. It is
  used only when the device is configured for it AND the request asks for it.
Neither returns quantities or numeric confidence. A real provider may mark an
item "uncertain" (the model's own visible-vs-guess distinction).
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Literal, Optional, Protocol, Union

from .catalog import BY_ID, clean_text, lookup_id
from .models import ScanCandidate, ScanImageInfo, ScanResult

MAX_IMAGE_BYTES = 10 * 1024 * 1024   # 10 MB: phone photos and full-resolution Pi captures fit
SUPPORTED_TYPES = ("image/jpeg", "image/png", "image/webp")

ScanSource = Literal["upload", "camera", "phone"]


class ScanInputError(ValueError):
    """Unusable image. `status` is the HTTP status to report (400, 413 or 415)."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def sniff_image_type(data: bytes) -> str | None:
    """Media type from the file signature (magic bytes), never from the name or declared type."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def validate_image(data: bytes) -> str:
    """Return the detected media type, or raise ScanInputError."""
    if not data:
        raise ScanInputError(400, "No image received. Choose a photo and try again.")
    if len(data) > MAX_IMAGE_BYTES:
        raise ScanInputError(413, f"Photo is too large ({len(data) / 1_048_576:.1f} MB). The limit is {MAX_IMAGE_BYTES // 1_048_576} MB.")
    media_type = sniff_image_type(data)
    if media_type is None:
        raise ScanInputError(415, "Unsupported file. Use a JPEG, PNG or WebP photo.")
    if len(data) < 64:
        raise ScanInputError(400, "The image file looks incomplete. Try another photo.")
    return media_type


class VisionError(RuntimeError):
    """A real provider failed (network, timeout, rejected key, unusable answer).
    `status` is the HTTP status to report; `message` is safe to show (never contains secrets)."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


Certainty = Literal["visible", "uncertain"]


@dataclass
class Suggestion:
    label: str
    certainty: Optional[Certainty] = None   # None for the mock
    evidence: Optional[str] = None          # what in the photo shows it, in the model's words


@dataclass
class VisionOutput:
    suggestions: list[Suggestion] = field(default_factory=list)
    food_detected: Optional[bool] = None    # None when the provider doesn't say (mock)
    model: Optional[str] = None             # the model that actually answered
    conditions_note: Optional[str] = None   # e.g. "photo is dark", from the provider


class VisionProvider(Protocol):
    name: str
    simulated: bool

    def suggest(self, image: bytes, media_type: str) -> Union[list[str], VisionOutput]:
        """Ingredient labels for an image. Never quantities, never written to inventory."""
        ...


class MockVision:
    """Deterministic demo provider. Ignores the image: same labels for every photo.

    Includes one label that is not in the catalog to exercise the "not in catalog" path.
    """

    name = "mock"
    simulated = True
    LABELS = ("chicken breast", "zucchini", "white rice", "lemongrass")   # lemongrass: not in the catalog (SKH-37b)

    def suggest(self, image: bytes, media_type: str) -> list[str]:
        return list(self.LABELS)


SIMULATED_NOTICE = ("Simulated results: a fixed demo list, the same for every photo. "
                    "Your photo was checked and shown, but not analysed.")


MAX_SUGGESTIONS = 20


def to_candidates(labels: list[Union[str, Suggestion]]) -> list[ScanCandidate]:
    """Map labels to catalog ingredients. Unmapped labels are kept and marked, never dropped; duplicates
    merged (if one copy is "visible", the merged candidate is "visible")."""
    out: list[ScanCandidate] = []
    seen: dict[str, ScanCandidate] = {}
    for raw in labels:
        sug = raw if isinstance(raw, Suggestion) else Suggestion(label=raw)
        label = " ".join(sug.label.split())[:80]
        if not label:
            continue
        ing_id = lookup_id(label)
        key = ing_id or f"name:{clean_text(label)}"
        if key in seen:
            if sug.certainty == "visible" and seen[key].certainty == "uncertain":
                seen[key].certainty = "visible"
                seen[key].evidence = seen[key].evidence or _short(sug.evidence)
            continue
        if len(out) >= MAX_SUGGESTIONS:
            break
        cand = ScanCandidate(label=label, ingredient_id=ing_id, display_name=BY_ID[ing_id].name if ing_id else label,
                             in_catalog=ing_id is not None, certainty=sug.certainty, evidence=_short(sug.evidence))
        seen[key] = cand
        out.append(cand)
    return out


def _short(text: Optional[str], limit: int = 160) -> Optional[str]:
    if not text:
        return None
    t = " ".join(text.split())
    return t[:limit] or None


REAL_NOTICE = ("AI suggestions can be wrong. Check each one, remove mistakes, add anything missing, "
               "and enter amounts yourself.")
NO_FOOD_NOTICE = "No food ingredients were recognised in this photo."


def run_scan(data: bytes, source: ScanSource, provider: VisionProvider) -> ScanResult:
    """Validate, then ask the provider. May raise ScanInputError (bad image) or VisionError (provider failed)."""
    media_type = validate_image(data)
    raw = provider.suggest(data, media_type)
    out = raw if isinstance(raw, VisionOutput) else VisionOutput(suggestions=[Suggestion(label=x) for x in raw])
    candidates = to_candidates(out.suggestions)
    if provider.simulated:
        notice = SIMULATED_NOTICE
    elif out.food_detected is False or not candidates:
        notice = NO_FOOD_NOTICE
    else:
        notice = REAL_NOTICE
    return ScanResult(
        scan_id=uuid.uuid4().hex, source=source, provider=provider.name, simulated=provider.simulated,
        model=out.model, food_detected=out.food_detected, conditions_note=_short(out.conditions_note, 200),
        notice=notice,
        image=ScanImageInfo(media_type=media_type, size_bytes=len(data)),
        candidates=candidates,
    )


def default_provider() -> VisionProvider:
    """The simulated provider. Always available; real recognition is opt-in per request (ADR-037)."""
    return MockVision()
