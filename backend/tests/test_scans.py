"""SKH-08 / M3.2: image upload validation and simulated suggestions (ADR-035)."""
import builtins
import io
import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.scans import (MAX_IMAGE_BYTES, MockVision, ScanInputError, run_scan, sniff_image_type,
                       to_candidates, validate_image)

client = TestClient(app)

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 200 + b"\xff\xd9"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 200
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 200
EXPECTED = [("chicken breast", "chicken"), ("zucchini", "zucchini"), ("white rice", "rice"), ("fresh basil", None)]


def post(data: bytes, content_type: str = "image/jpeg"):
    return client.post("/api/scans", content=data, headers={"Content-Type": content_type})


# ------------------------------------------------------------------ validation
@pytest.mark.parametrize("data,expected", [(JPEG, "image/jpeg"), (PNG, "image/png"), (WEBP, "image/webp")])
def test_signature_detects_supported_types(data, expected):
    assert sniff_image_type(data) == expected


@pytest.mark.parametrize("data", [
    b"GIF89a" + b"\x00" * 100,                     # GIF
    b"\x00\x00\x00\x18ftypheic" + b"\x00" * 100,   # HEIC (iPhone)
    b"%PDF-1.7" + b"\x00" * 100,
    b"<svg xmlns='http://www.w3.org/2000/svg'/>" * 3,
    b"just some text pretending to be a photo" * 3,
])
def test_unsupported_signatures_rejected_415(data):
    assert sniff_image_type(data) is None
    r = post(data)
    assert r.status_code == 415 and "JPEG, PNG or WebP" in r.json()["detail"]


def test_declared_type_and_filename_are_not_trusted():
    assert post(b"not an image at all, honest" * 5, content_type="image/jpeg").status_code == 415
    assert post(PNG, content_type="application/octet-stream").json()["image"]["media_type"] == "image/png"


def test_empty_and_truncated_images_rejected_400():
    assert post(b"").status_code == 400
    assert post(b"\xff\xd8\xff\xe0").status_code == 400


def test_too_large_rejected_413_by_header_and_by_stream():
    assert post(b"\xff\xd8\xff" + b"\x00" * MAX_IMAGE_BYTES).status_code == 413

    def chunks():   # no Content-Length: the endpoint must stop reading once over the limit
        yield b"\xff\xd8\xff"
        for _ in range(11):
            yield b"\x00" * (1024 * 1024)
    r = client.post("/api/scans", content=chunks(), headers={"Content-Type": "image/jpeg"})
    assert r.status_code == 413


def test_multipart_form_upload_rejected_415():
    r = client.post("/api/scans", files={"file": ("photo.jpg", JPEG, "image/jpeg")})
    assert r.status_code == 415 and "request body" in r.json()["detail"]


def test_validate_image_limits():
    with pytest.raises(ScanInputError) as e:
        validate_image(b"\xff\xd8\xff" + b"\x00" * MAX_IMAGE_BYTES)
    assert e.value.status == 413
    assert validate_image(JPEG) == "image/jpeg"


# ------------------------------------------------------------------ simulated suggestions
def test_upload_returns_labelled_simulated_suggestions():
    r = post(JPEG)
    assert r.status_code == 200
    body = r.json()
    assert body["simulated"] is True and body["provider"] == "mock" and body["source"] == "upload"
    assert "not analysed" in body["notice"]
    assert body["image"] == {"media_type": "image/jpeg", "size_bytes": len(JPEG)}
    assert [(c["label"], c["ingredient_id"]) for c in body["candidates"]] == EXPECTED
    pepper = body["candidates"][-1]
    assert pepper["in_catalog"] is False and pepper["display_name"] == "fresh basil"   # kept, not dropped


def test_no_confidence_quantity_or_image_bytes_in_response():
    body = post(JPEG).json()
    for c in body["candidates"]:
        assert set(c) == {"label", "ingredient_id", "display_name", "in_catalog", "certainty", "evidence"}
        assert c["certainty"] is None and c["evidence"] is None   # the mock never claims it saw anything
    assert set(body) == {"scan_id", "source", "provider", "simulated", "model", "food_detected", "conditions_note",
                         "notice", "image", "candidates", "preview_data_url"}
    assert body["model"] is None and body["food_detected"] is None
    assert body["preview_data_url"] is None   # uploads are previewed locally; the server never echoes them


def test_mock_ignores_image_content_deterministic():
    a, b, c = post(JPEG).json(), post(PNG, "image/png").json(), post(WEBP, "image/webp").json()
    assert a["candidates"] == b["candidates"] == c["candidates"]
    assert a["scan_id"] != b["scan_id"]


def test_candidates_dedupe_aliases_keep_unmapped_drop_blank():
    out = to_candidates(["Chicken", "chicken breast", "  ", "Dragon  Fruit", "dragon fruit", "x" * 120])
    assert [(c.display_name, c.ingredient_id) for c in out] == [("chicken", "chicken"), ("Dragon Fruit", None), ("x" * 80, None)]


def test_same_path_serves_camera_source_and_real_providers():
    class FakeReal:
        name, simulated = "fake-real", False

        def suggest(self, image, media_type):
            return ["onion"]
    res = run_scan(JPEG, "camera", FakeReal())
    assert res.source == "camera" and res.simulated is False and "can be wrong" in res.notice
    assert [c.ingredient_id for c in res.candidates] == ["onion"]
    with pytest.raises(ScanInputError):
        run_scan(b"nope" * 30, "camera", MockVision())   # camera images get the same validation


# ------------------------------------------------------------------ privacy
def test_nothing_written_to_disk(monkeypatch):
    def forbid(*a, **k):
        raise AssertionError("scan tried to touch the filesystem")
    for mod, name in [(builtins, "open"), (io, "open"), (os, "open"), (tempfile, "NamedTemporaryFile"),
                      (tempfile, "TemporaryFile"), (tempfile, "SpooledTemporaryFile"), (tempfile, "mkstemp")]:
        monkeypatch.setattr(mod, name, forbid)
    assert post(JPEG).status_code == 200


# ------------------------------------------------------------------ corrections → inventory → matching
def test_corrected_suggestions_save_and_match():
    """The user removes a wrong suggestion, adds one by hand and sets amounts; the saved records match recipes."""
    cands = post(JPEG).json()["candidates"]
    kept = [c for c in cands if c["display_name"] != "zucchini"]           # removed by the user
    kept.append({"display_name": "onion", "ingredient_id": "onion"})        # added by the user
    amounts = {"chicken": {"amount": "300", "unit": "g", "accuracy": "exact"},
               "rice": {"amount": "1", "unit": "kg", "accuracy": "estimated"}}
    inventory = [{"id": f"i{n}", "ingredient_id": c["ingredient_id"], "display_name": c["display_name"],
                  "quantity": amounts.get(c["ingredient_id"], {"accuracy": "unknown"})} for n, c in enumerate(kept)]
    r = client.post("/api/recipes/match", json={"inventory": inventory})
    assert r.status_code == 200
    body = r.json()
    assert body["unmapped_inventory"] == ["fresh basil"]                    # kept, reported, not matched
    bowl = next(m for m in body["matches"] if m["recipe_id"] == "seed:chicken-rice-bowl")
    status = {c["ingredient_id"]: c["status"] for c in bowl["checks"]}
    assert status["chicken"] == "have_enough" and status["rice"] == "have_enough"
    assert status["zucchini"] == "missing"
