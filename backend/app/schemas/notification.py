"""Notification schemas."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

from app.schemas.common import NotificationType, validate_user_id


class NotificationRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    user_id: str
    type: NotificationType
    title: str
    message: str
    item_id: str | None = None
    match_id: str | None = None
    read: bool = False
    created_at: datetime


class NotificationListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notifications: list[NotificationRecord]
    unread_count: int


class NotificationReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str

    @field_validator("user_id")
    @classmethod
    def _check_user_id(cls, value: str) -> str:
        return validate_user_id(value)
