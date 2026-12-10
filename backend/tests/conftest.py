"""Shared test fixtures."""

import io
from datetime import UTC, datetime

import pytest
from PIL import Image

from app.schemas.common import GeoPoint, ItemCategory, ItemStatus, ItemType
from app.schemas.item import InternalItem, ItemAttributes


def make_png_bytes(
    *,
    width: int = 64,
    height: int = 64,
    color: tuple[int, int, int] = (20, 90, 160),
    exif_gps: bool = False,
) -> bytes:
    """Create valid in-memory PNG or JPEG bytes for image tests."""
    img = Image.new("RGB", (width, height), color=color)
    buf = io.BytesIO()
    if exif_gps:
        exif = Image.Exif()
        exif[0x010F] = "TestCamera"
        exif[0x0112] = 6  # Rotate 90 CW so exif_transpose swaps dimensions
        gps_ifd = exif.get_ifd(0x8825)
        gps_ifd[1] = "N"
        gps_ifd[2] = (12.0, 58.0, 0.0)
        img.save(buf, format="JPEG", exif=exif)
    else:
        img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def base_timestamp() -> datetime:
    return datetime(2026, 12, 10, 10, 0, tzinfo=UTC)


def make_item(
    *,
    item_id: str = "item-1",
    item_type: ItemType = ItemType.LOST,
    reporter_id: str = "user-1",
    category: ItemCategory = ItemCategory.ELECTRONICS,
    status: ItemStatus = ItemStatus.OPEN,
    color: str = "black",
    brand: str | None = "Sony",
    material: str | None = "plastic",
    lat: float = 12.9718,
    lng: float = 77.5946,
    event_timestamp: datetime | None = None,
    embedding: list[float] | None = None,
) -> InternalItem:
    ts = event_timestamp or datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    return InternalItem(
        id=item_id,
        type=item_type,
        reporter_id=reporter_id,
        title="Test Item",
        description="A test item description with enough length.",
        public_summary="Black Sony item",
        category=category,
        attributes=ItemAttributes(primary_color=color, brand=brand, material=material),
        alt_text="Black Sony electronics item",
        pii_redacted_count=0,
        private_vault_traits=[],
        image_key=None,
        location_label="Main Library",
        geo=GeoPoint(lat=lat, lng=lng),
        event_timestamp=ts,
        embedding=embedding if embedding is not None else [1.0, 0.0, 0.0],
        status=status,
        created_at=ts,
    )
