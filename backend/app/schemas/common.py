"""Shared enums and value objects."""

import re
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

USER_ID_PATTERN = re.compile(r"^[A-Za-z0-9_.@-]{3,64}$")


def validate_user_id(value: str) -> str:
    """Validate reporter, claimant, or finder identifier format."""
    cleaned = value.strip()
    if not USER_ID_PATTERN.fullmatch(cleaned):
        raise ValueError(
            "User ID must be 3 to 64 characters using letters, digits, or . _ @ - only."
        )
    return cleaned


class ItemType(StrEnum):
    LOST = "LOST"
    FOUND = "FOUND"


class ItemCategory(StrEnum):
    ELECTRONICS = "ELECTRONICS"
    WALLET_ID = "WALLET_ID"
    KEYS = "KEYS"
    BAG = "BAG"
    JEWELRY_WATCH = "JEWELRY_WATCH"
    DOCUMENTS = "DOCUMENTS"
    CLOTHING_EYEWEAR = "CLOTHING_EYEWEAR"
    OTHER = "OTHER"


class ItemStatus(StrEnum):
    OPEN = "OPEN"
    MATCHED = "MATCHED"
    VERIFIED = "VERIFIED"
    RECOVERED = "RECOVERED"


class MatchStatus(StrEnum):
    PENDING = "PENDING"
    VERIFYING = "VERIFYING"
    VERIFIED = "VERIFIED"
    HANDOVER_SCHEDULED = "HANDOVER_SCHEDULED"
    RECOVERED = "RECOVERED"
    REJECTED = "REJECTED"


class NotificationType(StrEnum):
    ITEM_INDEXED = "ITEM_INDEXED"
    MATCH_FOUND = "MATCH_FOUND"
    MATCH_WITHDRAWN = "MATCH_WITHDRAWN"
    VERIFICATION_PASSED = "VERIFICATION_PASSED"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"
    HANDOVER_READY = "HANDOVER_READY"
    ITEM_RECOVERED = "ITEM_RECOVERED"


class AgentName(StrEnum):
    INTAKE = "IntakeAgent"
    MATCHER = "MatcherAgent"
    VERIFIER = "VerifierAgent"
    COORDINATOR = "CoordinatorAgent"


class AgentActionStatus(StrEnum):
    SUCCESS = "SUCCESS"
    FALLBACK = "FALLBACK"
    FAILED = "FAILED"


class GeoPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lat: float = Field(ge=-90.0, le=90.0)
    lng: float = Field(ge=-180.0, le=180.0)


class SafeZone(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    address: str
    lat: float = Field(ge=-90.0, le=90.0)
    lng: float = Field(ge=-180.0, le=180.0)


class PaginationMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
