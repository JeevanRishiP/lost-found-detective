"""In-memory repository adapter for local development and automated tests."""

from app.core.errors import NotFoundError
from app.schemas.agent_event import AgentEventRecord
from app.schemas.common import ItemCategory, ItemStatus, ItemType, MatchStatus
from app.schemas.handover import HandoverRecord
from app.schemas.item import InternalItem
from app.schemas.match import MatchRecord
from app.schemas.notification import NotificationRecord
from app.schemas.verification import VerificationRecord


class InMemoryRepository:
    """Thread-safe asyncio in-memory persistence store."""

    def __init__(self) -> None:
        self._items: dict[str, InternalItem] = {}
        self._matches: dict[str, MatchRecord] = {}
        self._verifications: dict[str, VerificationRecord] = {}
        self._handovers: dict[str, HandoverRecord] = {}
        self._notifications: dict[str, NotificationRecord] = {}
        self._agent_events: list[AgentEventRecord] = []

    async def ping(self) -> bool:
        return True

    async def save_item(self, item: InternalItem) -> InternalItem:
        stored = item.model_copy(deep=True)
        self._items[stored.id] = stored
        return stored.model_copy(deep=True)

    async def get_item(self, item_id: str) -> InternalItem | None:
        item = self._items.get(item_id)
        return item.model_copy(deep=True) if item else None

    async def list_items(
        self,
        *,
        item_type: ItemType | None = None,
        category: ItemCategory | None = None,
        status: ItemStatus | None = None,
        reporter_id: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[InternalItem], int]:
        filtered = [
            item.model_copy(deep=True)
            for item in self._items.values()
            if (item_type is None or item.type == item_type)
            and (category is None or item.category == category)
            and (status is None or item.status == status)
            and (reporter_id is None or item.reporter_id == reporter_id)
        ]
        filtered.sort(key=lambda item: item.created_at, reverse=True)
        total = len(filtered)
        return filtered[offset : offset + limit], total

    async def list_candidate_items(self, category: ItemCategory) -> list[InternalItem]:
        if category == ItemCategory.OTHER:
            return [item.model_copy(deep=True) for item in self._items.values()]
        return [
            item.model_copy(deep=True)
            for item in self._items.values()
            if item.category in {category, ItemCategory.OTHER}
        ]

    async def update_item_status(self, item_id: str, status: ItemStatus) -> InternalItem:
        item = self._items.get(item_id)
        if item is None:
            raise NotFoundError(f"Item '{item_id}' not found.")
        updated = item.model_copy(update={"status": status}, deep=True)
        self._items[item_id] = updated
        return updated.model_copy(deep=True)

    async def delete_item(self, item_id: str) -> bool:
        return self._items.pop(item_id, None) is not None

    async def save_match(self, match: MatchRecord) -> MatchRecord:
        stored = match.model_copy(deep=True)
        self._matches[stored.id] = stored
        return stored.model_copy(deep=True)

    async def get_match(self, match_id: str) -> MatchRecord | None:
        match = self._matches.get(match_id)
        return match.model_copy(deep=True) if match else None

    async def find_match_by_pair(self, lost_item_id: str, found_item_id: str) -> MatchRecord | None:
        for match in self._matches.values():
            if match.lost_item_id == lost_item_id and match.found_item_id == found_item_id:
                return match.model_copy(deep=True)
        return None

    async def list_matches_for_item(self, item_id: str) -> list[MatchRecord]:
        matches = [
            match.model_copy(deep=True)
            for match in self._matches.values()
            if match.lost_item_id == item_id or match.found_item_id == item_id
        ]
        matches.sort(key=lambda m: (-m.scores.total, m.created_at))
        return matches

    async def update_match_status(self, match_id: str, status: MatchStatus) -> MatchRecord:
        match = self._matches.get(match_id)
        if match is None:
            raise NotFoundError(f"Match '{match_id}' not found.")
        updated = match.model_copy(update={"status": status}, deep=True)
        self._matches[match_id] = updated
        return updated.model_copy(deep=True)

    async def save_verification(self, verification: VerificationRecord) -> VerificationRecord:
        stored = verification.model_copy(deep=True)
        self._verifications[stored.match_id] = stored
        return stored.model_copy(deep=True)

    async def get_verification_by_match(self, match_id: str) -> VerificationRecord | None:
        record = self._verifications.get(match_id)
        return record.model_copy(deep=True) if record else None

    async def save_handover(self, handover: HandoverRecord) -> HandoverRecord:
        stored = handover.model_copy(deep=True)
        self._handovers[stored.match_id] = stored
        return stored.model_copy(deep=True)

    async def get_handover_by_match(self, match_id: str) -> HandoverRecord | None:
        record = self._handovers.get(match_id)
        return record.model_copy(deep=True) if record else None

    async def save_notification(self, notification: NotificationRecord) -> NotificationRecord:
        stored = notification.model_copy(deep=True)
        self._notifications[stored.id] = stored
        return stored.model_copy(deep=True)

    async def get_notification(self, notification_id: str) -> NotificationRecord | None:
        record = self._notifications.get(notification_id)
        return record.model_copy(deep=True) if record else None

    async def list_notifications(
        self, user_id: str, *, unread_only: bool = False
    ) -> list[NotificationRecord]:
        items = [
            n.model_copy(deep=True)
            for n in self._notifications.values()
            if n.user_id == user_id and (not unread_only or not n.read)
        ]
        items.sort(key=lambda n: n.created_at, reverse=True)
        return items

    async def mark_notification_read(self, notification_id: str) -> NotificationRecord | None:
        record = self._notifications.get(notification_id)
        if record is None:
            return None
        updated = record.model_copy(update={"read": True}, deep=True)
        self._notifications[notification_id] = updated
        return updated.model_copy(deep=True)

    async def save_agent_event(self, event: AgentEventRecord) -> AgentEventRecord:
        stored = event.model_copy(deep=True)
        self._agent_events.append(stored)
        return stored.model_copy(deep=True)

    async def list_agent_events_for_match(self, match_id: str) -> list[AgentEventRecord]:
        return [e.model_copy(deep=True) for e in self._agent_events if e.match_id == match_id]

    async def list_agent_events_for_item(self, item_id: str) -> list[AgentEventRecord]:
        return [e.model_copy(deep=True) for e in self._agent_events if e.item_id == item_id]
