"""User notification polling and read-acknowledgement endpoints."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.core.errors import BadRequestError, ForbiddenError, NotFoundError
from app.dependencies import ContainerDep
from app.schemas.common import validate_user_id
from app.schemas.notification import (
    NotificationListResponse,
    NotificationReadRequest,
    NotificationRecord,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListResponse)
async def list_notifications(
    container: ContainerDep,
    user_id: Annotated[str, Query(min_length=3, max_length=64)],
    unread_only: bool = False,
) -> NotificationListResponse:
    """List notifications for a user (used by 10s frontend polling)."""
    try:
        clean_user_id = validate_user_id(user_id)
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc

    all_notifications = await container.repo.list_notifications(clean_user_id, unread_only=False)
    unread_count = sum(1 for item in all_notifications if not item.read)
    filtered = [item for item in all_notifications if not unread_only or not item.read]
    return NotificationListResponse(notifications=filtered, unread_count=unread_count)


@router.patch("/{notification_id}/read", response_model=NotificationRecord)
async def mark_notification_read(
    notification_id: str,
    body: NotificationReadRequest,
    container: ContainerDep,
) -> NotificationRecord:
    """Mark one notification as read for its owning user."""
    existing = await container.repo.get_notification(notification_id)
    if existing is None:
        raise NotFoundError(f"Notification '{notification_id}' not found.")
    if existing.user_id != body.user_id:
        raise ForbiddenError("You cannot modify another user's notification.")
    updated = await container.repo.mark_notification_read(notification_id)
    assert updated is not None
    return updated
