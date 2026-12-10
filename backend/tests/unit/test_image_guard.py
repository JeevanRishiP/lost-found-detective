"""Unit tests for image validation, resizing, and EXIF stripping."""

import io

import pytest
from PIL import Image

from app.core.errors import BadRequestError, PayloadTooLargeError
from app.services.image_guard import MAX_IMAGE_BYTES, sanitize_image
from tests.conftest import make_png_bytes


def test_sanitize_image_accepts_png_and_strips_exif_from_jpeg() -> None:
    jpeg_with_exif = make_png_bytes(width=2000, height=1000, exif_gps=True)
    result = sanitize_image(jpeg_with_exif)

    assert result.key.startswith("items/")
    assert result.key.endswith(".webp")
    assert result.content_type == "image/webp"
    # Orientation 6 transposes 2000x1000 into 1000x2000 before resizing longest side to 1280
    assert result.width == 640
    assert result.height == 1280

    with Image.open(io.BytesIO(result.data)) as clean:
        assert clean.format == "WEBP"
        assert len(clean.getexif()) == 0
        assert "exif" not in clean.info


def test_sanitize_image_accepts_webp() -> None:
    img = Image.new("RGB", (300, 200), color=(255, 198, 41))
    buf = io.BytesIO()
    img.save(buf, format="WEBP")
    result = sanitize_image(buf.getvalue())
    assert result.width == 300
    assert result.height == 200


def test_sanitize_image_rejects_oversized_payload_413() -> None:
    oversized = b"\x89PNG\r\n\x1a\n" + b"0" * MAX_IMAGE_BYTES
    with pytest.raises(PayloadTooLargeError) as exc_info:
        sanitize_image(oversized)
    assert exc_info.value.status_code == 413


@pytest.mark.parametrize(
    "bad_bytes",
    [
        b"",
        b"GIF89a\x01\x00\x01\x00\x00\x00\x00;",
        b"%PDF-1.7\nfake-pdf",
        b"plain text disguised as image",
        b"\x89PNG\r\n\x1a\ncorrupted-body",
    ],
)
def test_sanitize_image_rejects_invalid_magic_or_corrupt_bytes_400(bad_bytes: bytes) -> None:
    with pytest.raises(BadRequestError) as exc_info:
        sanitize_image(bad_bytes)
    assert exc_info.value.status_code == 400
