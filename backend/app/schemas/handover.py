"""Handover schemas for PIN-confirmed physical return."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import MatchStatus, SafeZone, validate_user_id


class HandoverRecord(BaseModel):
    """Internal handover record; pin_hash and pin_salt never leave the backend."""

    model_config = ConfigDict(extra="forbid")

    id: str
    match_id: str
    pin_hash: str
    pin_salt: str
    safe_zone: SafeZone
    failed_pin_attempts: int = Field(default=0, ge=0, le=5)
    expires_at: datetime
    confirmed_at: datetime | None = None
    created_at: datetime


class HandoverConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finder_id: str
    pin: str = Field(pattern=r"^\d{6}$")

    @field_validator("finder_id")
    @classmethod
    def _check_finder_id(cls, value: str) -> str:
        return validate_user_id(value)


class HandoverConfirmResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match_id: str
    status: MatchStatus
    confirmed_at: datetime
    safe_zone: SafeZone
    message: str
