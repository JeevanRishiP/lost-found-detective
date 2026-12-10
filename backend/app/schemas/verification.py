"""Verification schemas for ownership question challenges."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import MatchStatus, SafeZone, validate_user_id
from app.schemas.item import PrivateVaultTrait


class VerificationQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str
    prompt: str


class VerificationRecord(BaseModel):
    """Internal verification session; expected_traits must never leave the backend."""

    model_config = ConfigDict(extra="forbid")

    id: str
    match_id: str
    claimant_id: str
    questions: list[VerificationQuestion] = Field(min_length=3, max_length=3)
    expected_traits: list[PrivateVaultTrait] = Field(default_factory=list)
    attempts_used: int = Field(default=0, ge=0, le=2)
    verdict_score: int | None = Field(default=None, ge=0, le=100)
    passed: bool = False
    created_at: datetime


class VerifyStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claimant_id: str

    @field_validator("claimant_id")
    @classmethod
    def _check_claimant_id(cls, value: str) -> str:
        return validate_user_id(value)


class VerifyStartResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verification_id: str
    match_id: str
    questions: list[VerificationQuestion]
    attempts_used: int
    attempts_remaining: int


class VerifyAnswerItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str
    answer: str = Field(max_length=300)


class VerifySubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claimant_id: str
    answers: list[VerifyAnswerItem] = Field(min_length=3, max_length=3)

    @field_validator("claimant_id")
    @classmethod
    def _check_claimant_id(cls, value: str) -> str:
        return validate_user_id(value)

    @field_validator("answers", mode="before")
    @classmethod
    def _normalize_answers(cls, value: Any) -> Any:
        if not isinstance(value, list):
            return value
        normalized: list[Any] = []
        for idx, entry in enumerate(value, start=1):
            if isinstance(entry, str):
                normalized.append({"question_id": f"q{idx}", "answer": entry})
            else:
                normalized.append(entry)
        return normalized


class VerifySubmitResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    match_id: str
    passed: bool
    verdict_score: int = Field(ge=0, le=100)
    attempts_used: int
    attempts_remaining: int
    status: MatchStatus
    reason: str
    pin: str | None = None
    safe_zone: SafeZone | None = None
    expires_at: datetime | None = None
