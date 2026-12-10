"""Item domain models and strict public HTTP response schemas."""

from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import (
    GeoPoint,
    ItemCategory,
    ItemStatus,
    ItemType,
    PaginationMeta,
    validate_user_id,
)


class PrivateVaultTrait(BaseModel):
    """Hidden identifying trait kept strictly off public HTTP responses."""

    model_config = ConfigDict(extra="forbid")

    trait_id: str = Field(min_length=1, max_length=64)
    kind: str = Field(min_length=1, max_length=40)
    description: str = Field(min_length=1, max_length=300)


class ItemAttributes(BaseModel):
    """Normalized physical attributes used in matching and summaries."""

    model_config = ConfigDict(extra="forbid")

    primary_color: str = Field(default="unknown", min_length=1, max_length=60)
    brand: str | None = Field(default=None, max_length=80)
    material: str | None = Field(default=None, max_length=80)


class ItemCreateRequest(BaseModel):
    """Validated multipart form payload for reporting a LOST or FOUND item."""

    model_config = ConfigDict(extra="forbid")

    type: ItemType
    reporter_id: str
    title: str
    description: str
    category: ItemCategory = ItemCategory.OTHER
    location_label: str
    event_timestamp: datetime
    private_note: str | None = Field(default=None, max_length=300)
    consent: bool = False

    @field_validator("consent")
    @classmethod
    def _check_consent(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Consent is required to process this report.")
        return value

    @field_validator("reporter_id")
    @classmethod
    def _check_reporter_id(cls, value: str) -> str:
        return validate_user_id(value)

    @field_validator("title")
    @classmethod
    def _check_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not 3 <= len(cleaned) <= 120:
            raise ValueError("Title must be between 3 and 120 characters.")
        return cleaned

    @field_validator("description")
    @classmethod
    def _check_description(cls, value: str) -> str:
        cleaned = value.strip()
        if not 10 <= len(cleaned) <= 1500:
            raise ValueError("Description must be between 10 and 1500 characters.")
        return cleaned

    @field_validator("location_label")
    @classmethod
    def _check_location_label(cls, value: str) -> str:
        cleaned = value.strip()
        if not 3 <= len(cleaned) <= 200:
            raise ValueError("Location must be between 3 and 200 characters.")
        return cleaned

    @field_validator("private_note")
    @classmethod
    def _check_private_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) > 300:
            raise ValueError("Private note must be 300 characters or fewer.")
        return cleaned

    @field_validator("event_timestamp")
    @classmethod
    def _check_event_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("event_timestamp must be timezone-aware UTC.")
        utc_ts = value.astimezone(UTC)
        if utc_ts > datetime.now(UTC) + timedelta(minutes=10):
            raise ValueError("event_timestamp cannot be more than 10 minutes in the future.")
        return utc_ts

    @model_validator(mode="after")
    def _check_private_note_only_found(self) -> "ItemCreateRequest":
        if self.type == ItemType.LOST and self.private_note:
            raise ValueError("private_note is only allowed when reporting a FOUND item.")
        return self


class InternalItem(BaseModel):
    """Repository-only item model containing vault traits, embedding, and storage key."""

    model_config = ConfigDict(extra="forbid")

    id: str
    type: ItemType
    reporter_id: str
    title: str
    description: str
    public_summary: str
    category: ItemCategory
    attributes: ItemAttributes
    alt_text: str = Field(max_length=140)
    pii_redacted_count: int = Field(default=0, ge=0)
    private_vault_traits: list[PrivateVaultTrait] = Field(default_factory=list)
    image_key: str | None = None
    location_label: str
    geo: GeoPoint
    event_timestamp: datetime
    embedding: list[float] = Field(default_factory=list)
    status: ItemStatus = ItemStatus.OPEN
    created_at: datetime


class PublicItemResponse(BaseModel):
    """Public HTTP item representation; excludes vault traits, embedding, and image key."""

    model_config = ConfigDict(extra="forbid")

    id: str
    type: ItemType
    reporter_id: str
    title: str
    description: str
    public_summary: str
    category: ItemCategory
    attributes: ItemAttributes
    alt_text: str = Field(max_length=140)
    pii_redacted_count: int = Field(ge=0)
    has_image: bool
    image_url: str | None
    location_label: str
    geo: GeoPoint
    event_timestamp: datetime
    status: ItemStatus
    created_at: datetime

    @classmethod
    def from_internal(cls, item: InternalItem) -> "PublicItemResponse":
        """Project an InternalItem into a leak-safe PublicItemResponse."""
        has_image = item.image_key is not None
        return cls(
            id=item.id,
            type=item.type,
            reporter_id=item.reporter_id,
            title=item.title,
            description=item.description,
            public_summary=item.public_summary,
            category=item.category,
            attributes=item.attributes,
            alt_text=item.alt_text,
            pii_redacted_count=item.pii_redacted_count,
            has_image=has_image,
            image_url=f"/api/v1/items/{item.id}/image" if has_image else None,
            location_label=item.location_label,
            geo=item.geo,
            event_timestamp=item.event_timestamp,
            status=item.status,
            created_at=item.created_at,
        )


class ItemListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[PublicItemResponse]
    meta: PaginationMeta


class ItemDeleteResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deleted: bool
    item_id: str
    image_deleted: bool
