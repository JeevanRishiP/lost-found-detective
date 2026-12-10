"""Match schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import MatchStatus
from app.schemas.item import PublicItemResponse


class MatchScores(BaseModel):
    model_config = ConfigDict(extra="forbid")

    semantic: float = Field(ge=0.0, le=1.0)
    attributes: float = Field(ge=0.0, le=1.0)
    geo: float = Field(ge=0.0, le=1.0)
    time: float = Field(ge=0.0, le=1.0)
    total: float = Field(ge=0.0, le=1.0)
    distance_km: float = Field(ge=0.0)
    time_delta_hours: float


class MatchRecord(BaseModel):
    """Persisted match pair between one LOST item and one FOUND item."""

    model_config = ConfigDict(extra="forbid")

    id: str
    lost_item_id: str
    found_item_id: str
    scores: MatchScores
    rationale: str
    aria_summary: str
    status: MatchStatus = MatchStatus.PENDING
    created_at: datetime


class MatchResponse(BaseModel):
    """Public HTTP representation of a candidate match."""

    model_config = ConfigDict(extra="forbid")

    id: str
    lost_item_id: str
    found_item_id: str
    lost_reporter_id: str
    found_reporter_id: str
    lost_title: str
    found_title: str
    scores: MatchScores
    rationale: str
    aria_summary: str
    status: MatchStatus
    created_at: datetime


class ItemCreateResponse(BaseModel):
    """Response returned by POST /api/v1/items."""

    model_config = ConfigDict(extra="forbid")

    item: PublicItemResponse
    matches: list[MatchResponse]
