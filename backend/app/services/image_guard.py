"""Image validation, EXIF stripping, resizing, and WEBP re-encoding."""

import asyncio
import io
import uuid
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.errors import InvalidImageError, PayloadTooLargeError

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_SIDE_PX = 1280
MAX_DECODED_PIXELS = 25_000_000

Image.MAX_IMAGE_PIXELS = MAX_DECODED_PIXELS

_ALLOWED_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})


@dataclass(frozen=True, slots=True)
class SanitizedImage:
    key: str
    data: bytes
    content_type: str
    width: int
    height: int


def _has_supported_magic_bytes(raw_bytes: bytes) -> bool:
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return True
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    return len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP"


def _preflight_image_bytes(raw_bytes: bytes) -> None:
    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise PayloadTooLargeError("Photo is larger than 5 MB. Choose a smaller photo.")
    if not raw_bytes:
        raise InvalidImageError("Uploaded photo is empty. Choose a JPEG, PNG, or WEBP file.")
    if not _has_supported_magic_bytes(raw_bytes):
        raise InvalidImageError("Unsupported image format. Upload a JPEG, PNG, or WEBP photo.")


def _encode_sanitized_webp(raw_bytes: bytes) -> SanitizedImage:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw_bytes)) as opened:
                if opened.format not in _ALLOWED_FORMATS:
                    raise InvalidImageError(
                        "Unsupported image format. Upload a JPEG, PNG, or WEBP photo."
                    )
                transposed = ImageOps.exif_transpose(opened)
                target_mode = "RGBA" if transposed.mode in {"RGBA", "LA", "P"} else "RGB"
                converted = transposed.convert(target_mode)
                if max(converted.size) > MAX_IMAGE_SIDE_PX:
                    converted.thumbnail(
                        (MAX_IMAGE_SIDE_PX, MAX_IMAGE_SIDE_PX),
                        Image.Resampling.LANCZOS,
                    )
                converted.info.clear()
                out = io.BytesIO()
                converted.save(out, format="WEBP", quality=85, method=4)
                width, height = converted.size
    except (
        Image.DecompressionBombWarning,
        Image.DecompressionBombError,
        UnidentifiedImageError,
        OSError,
    ) as exc:
        raise InvalidImageError(
            "Unable to process uploaded image. Ensure it is a valid JPEG, PNG, or WEBP file."
        ) from exc

    return SanitizedImage(
        key=f"items/{uuid.uuid4()}.webp",
        data=out.getvalue(),
        content_type="image/webp",
        width=width,
        height=height,
    )


def sanitize_image(raw_bytes: bytes) -> SanitizedImage:
    """Validate uploaded image bytes, strip metadata/EXIF, resize, and re-encode to WEBP."""
    _preflight_image_bytes(raw_bytes)
    return _encode_sanitized_webp(raw_bytes)


async def sanitize_image_async(raw_bytes: bytes) -> SanitizedImage:
    """Validate upload bounds/header and offload Pillow re-encoding off the event loop."""
    _preflight_image_bytes(raw_bytes)
    return await asyncio.to_thread(_encode_sanitized_webp, raw_bytes)
