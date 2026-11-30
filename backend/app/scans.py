"""Image scans: validation + ingredient suggestions (SKH-08, ADR-035).

One path for every image source: `run_scan` validates the bytes and asks a
vision provider for suggestions. Upload (`POST /api/scans`) uses it now; the Pi
camera capture (SKH-07, ADR-032) will call the same function, so validation and
recognition are never duplicated.

Privacy (ARCHITECTURE "Security"): images are handled in memory only. Nothing
is written to disk, and nothing about the image is kept after the response.

The only provider in this milestone is `MockVision`. It does NOT look at the
image: it returns the same fixed demo list for every photo, with no confidence
scores and no quantities, and every response is marked `simulated`.
"""
from __future__ import annotations

import uuid
from typing import Literal, Protocol

from .catalog import BY_ID, clean_text, lookup_id
from .models import ScanCandidate, ScanImageInfo, ScanResult

MAX_IMAGE_BYTES = 10 * 1024 * 1024   # 10 MB: phone photos and full-resolution Pi captures fit
SUPPORTED_TYPES = ("image/jpeg", "image/png", "image/webp")

ScanSource = Literal["upload", "camera"]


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


class VisionProvider(Protocol):
    name: str
    simulated: bool

    def suggest(self, image: bytes, media_type: str) -> list[str]:
        """Ingredient labels for an image. Never quantities, never written to inventory."""
        ...


class MockVision:
    """Deterministic demo provider. Ignores the image: same labels for every photo.

    Includes one label that is not in the catalog to exercise the "not in catalog" path.
    """

    name = "mock"
    simulated = True
    LABELS = ("chicken breast", "zucchini", "white rice", "bell pepper")

    def suggest(self, image: bytes, media_type: str) -> list[str]:
        return list(self.LABELS)


SIMULATED_NOTICE = ("Simulated results: a fixed demo list, the same for every photo. "
                    "Your photo was checked and shown, but not analysed.")


def to_candidates(labels: list[str]) -> list[ScanCandidate]:
    """Map labels to catalog ingredients. Unmapped labels are kept and marked, never dropped; duplicates merged."""
    out: list[ScanCandidate] = []
    seen: set[str] = set()
    for raw in labels:
        label = " ".join(raw.split())[:80]
        if not label:
            continue
        ing_id = lookup_id(label)
        key = ing_id or f"name:{clean_text(label)}"
        if key in seen:
            continue
        seen.add(key)
        out.append(ScanCandidate(label=label, ingredient_id=ing_id,
                                 display_name=BY_ID[ing_id].name if ing_id else label, in_catalog=ing_id is not None))
    return out


def run_scan(data: bytes, source: ScanSource, provider: VisionProvider) -> ScanResult:
    media_type = validate_image(data)
    candidates = to_candidates(provider.suggest(data, media_type))
    return ScanResult(
        scan_id=uuid.uuid4().hex, source=source, provider=provider.name, simulated=provider.simulated,
        notice=SIMULATED_NOTICE if provider.simulated else None,
        image=ScanImageInfo(media_type=media_type, size_bytes=len(data)),
        candidates=candidates,
    )


def default_provider() -> VisionProvider:
    """Only the mock exists in M3.2; a real provider stays off until ADR-030's conditions are met."""
    return MockVision()
