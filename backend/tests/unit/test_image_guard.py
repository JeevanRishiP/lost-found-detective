"""Unit tests for image validation, resizing, and EXIF stripping."""

import asyncio
import io
from unittest.mock import patch

import pytest
from PIL import Image

from app.core.errors import BadRequestError, InvalidImageError, PayloadTooLargeError
from app.services.image_guard import MAX_IMAGE_BYTES, sanitize_image, sanitize_image_async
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


def test_sanitize_image_rejects_decompression_bombs_and_truncated_jpeg(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    img = Image.new("RGB", (200, 200), color=(30, 120, 200))
    jpeg_buf = io.BytesIO()
    img.save(jpeg_buf, format="JPEG")
    valid_jpeg = jpeg_buf.getvalue()

    # 1x..2x MAX_IMAGE_PIXELS triggers DecompressionBombWarning -> InvalidImageError (400)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 30_000)
    with pytest.raises(InvalidImageError) as warn_exc:
        sanitize_image(valid_jpeg)
    assert warn_exc.value.status_code == 400

    # >2x MAX_IMAGE_PIXELS triggers DecompressionBombError -> InvalidImageError (400)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10_000)
    with pytest.raises(InvalidImageError) as err_exc:
        sanitize_image(valid_jpeg)
    assert err_exc.value.status_code == 400

    # Truncated JPEG triggers OSError -> InvalidImageError (400)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 25_000_000)
    truncated_jpeg = valid_jpeg[: len(valid_jpeg) // 2]
    with pytest.raises(InvalidImageError) as trunc_exc:
        sanitize_image(truncated_jpeg)
    assert trunc_exc.value.status_code == 400


async def test_sanitize_image_async_offloads_pillow_and_guards_size_first() -> None:
    oversized = b"\x89PNG\r\n\x1a\n" + b"0" * MAX_IMAGE_BYTES
    with (
        patch("app.services.image_guard.Image.open", side_effect=AssertionError("no decode")),
        pytest.raises(PayloadTooLargeError),
    ):
        await sanitize_image_async(oversized)

    png = make_png_bytes(width=120, height=80)
    with patch("app.services.image_guard.asyncio.to_thread", wraps=asyncio.to_thread) as spy:
        result = await sanitize_image_async(png)
    spy.assert_awaited_once()
    assert result.content_type == "image/webp"
    assert result.width == 120
    assert result.height == 80
