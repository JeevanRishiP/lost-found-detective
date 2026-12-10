"""Cloud Firestore Native-mode repository using single-field queries only."""

from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from app.core.errors import NotFoundError
from app.schemas.agent_event import AgentEventRecord
from app.schemas.common import ItemCategory, ItemStatus, ItemType, MatchStatus
from app.schemas.handover import HandoverRecord
from app.schemas.item import InternalItem
from app.schemas.match import MatchRecord
from app.schemas.notification import NotificationRecord
from app.schemas.verification import VerificationRecord


class FirestoreRepository:
    """Async Firestore repository; never constructs queries needing composite indexes."""

    def __init__(
        self,
        *,
        project_id: str,
        client: firestore.AsyncClient | None = None,
    ) -> None:
        self._client = client or firestore.AsyncClient(project=project_id)

    async def ping(self) -> bool:
        try:
            docs = self._client.collection("items").limit(1).stream()
            async for _ in docs:
                break
            return True
        except Exception:
            return False

    async def save_item(self, item: InternalItem) -> InternalItem:
        await self._client.collection("items").document(item.id).set(item.model_dump(mode="python"))
        return item

    async def get_item(self, item_id: str) -> InternalItem | None:
        snap = await self._client.collection("items").document(item_id).get()
        if not snap.exists:
            return None
        data = snap.to_dict()
        return InternalItem.model_validate(data) if data else None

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
        col = self._client.collection("items")
        query: firestore.AsyncQuery | firestore.AsyncCollectionReference
        # Query by at most ONE equality field to avoid requiring composite indexes.
        if reporter_id is not None:
            query = col.where(filter=FieldFilter("reporter_id", "==", reporter_id))
        elif category is not None:
            query = col.where(filter=FieldFilter("category", "==", category.value))
        elif item_type is not None:
            query = col.where(filter=FieldFilter("type", "==", item_type.value))
        elif status is not None:
            query = col.where(filter=FieldFilter("status", "==", status.value))
        else:
            query = col

        items: list[InternalItem] = []
        async for snap in query.stream():
            data = snap.to_dict()
            if not data:
                continue
            item = InternalItem.model_validate(data)
            if (
                (item_type is None or item.type == item_type)
                and (category is None or item.category == category)
                and (status is None or item.status == status)
                and (reporter_id is None or item.reporter_id == reporter_id)
            ):
                items.append(item)

        items.sort(key=lambda item: item.created_at, reverse=True)
        total = len(items)
        return items[offset : offset + limit], total

    async def list_candidate_items(self, category: ItemCategory) -> list[InternalItem]:
        col = self._client.collection("items")
        if category == ItemCategory.OTHER:
            results: list[InternalItem] = []
            async for snap in col.stream():
                data = snap.to_dict()
                if data:
                    results.append(InternalItem.model_validate(data))
            return results

        by_id: dict[str, InternalItem] = {}
        for cat in (category, ItemCategory.OTHER):
            query = col.where(filter=FieldFilter("category", "==", cat.value))
            async for snap in query.stream():
                data = snap.to_dict()
                if data:
                    parsed = InternalItem.model_validate(data)
                    by_id[parsed.id] = parsed
        return list(by_id.values())

    async def update_item_status(self, item_id: str, status: ItemStatus) -> InternalItem:
        ref = self._client.collection("items").document(item_id)
        snap = await ref.get()
        if not snap.exists:
            raise NotFoundError(f"Item '{item_id}' not found.")
        await ref.update({"status": status.value})
        data = snap.to_dict()
        if not data:
            raise NotFoundError(f"Item '{item_id}' not found.")
        data["status"] = status.value
        return InternalItem.model_validate(data)

    async def delete_item(self, item_id: str) -> bool:
        ref = self._client.collection("items").document(item_id)
        snap = await ref.get()
        if not snap.exists:
            return False
        await ref.delete()
        return True

    async def save_match(self, match: MatchRecord) -> MatchRecord:
        await (
            self._client.collection("matches")
            .document(match.id)
            .set(match.model_dump(mode="python"))
        )
        return match

    async def get_match(self, match_id: str) -> MatchRecord | None:
        snap = await self._client.collection("matches").document(match_id).get()
        if not snap.exists:
            return None
        data = snap.to_dict()
        return MatchRecord.model_validate(data) if data else None

    async def find_match_by_pair(self, lost_item_id: str, found_item_id: str) -> MatchRecord | None:
        query = self._client.collection("matches").where(
            filter=FieldFilter("lost_item_id", "==", lost_item_id)
        )
        async for snap in query.stream():
            data = snap.to_dict()
            if data and data.get("found_item_id") == found_item_id:
                return MatchRecord.model_validate(data)
        return None

    async def list_matches_for_item(self, item_id: str) -> list[MatchRecord]:
        col = self._client.collection("matches")
        by_id: dict[str, MatchRecord] = {}
        for field in ("lost_item_id", "found_item_id"):
            query = col.where(filter=FieldFilter(field, "==", item_id))
            async for snap in query.stream():
                data = snap.to_dict()
                if data:
                    parsed = MatchRecord.model_validate(data)
                    by_id[parsed.id] = parsed
        matches = list(by_id.values())
        matches.sort(key=lambda m: (-m.scores.total, m.created_at))
        return matches

    async def update_match_status(self, match_id: str, status: MatchStatus) -> MatchRecord:
        ref = self._client.collection("matches").document(match_id)
        snap = await ref.get()
        if not snap.exists:
            raise NotFoundError(f"Match '{match_id}' not found.")
        await ref.update({"status": status.value})
        data = snap.to_dict()
        if not data:
            raise NotFoundError(f"Match '{match_id}' not found.")
        data["status"] = status.value
        return MatchRecord.model_validate(data)

    async def save_verification(self, verification: VerificationRecord) -> VerificationRecord:
        await (
            self._client.collection("verifications")
            .document(verification.match_id)
            .set(verification.model_dump(mode="python"))
        )
        return verification

    async def get_verification_by_match(self, match_id: str) -> VerificationRecord | None:
        snap = await self._client.collection("verifications").document(match_id).get()
        if not snap.exists:
            return None
        data = snap.to_dict()
        return VerificationRecord.model_validate(data) if data else None

    async def save_handover(self, handover: HandoverRecord) -> HandoverRecord:
        await (
            self._client.collection("handovers")
            .document(handover.match_id)
            .set(handover.model_dump(mode="python"))
        )
        return handover

    async def get_handover_by_match(self, match_id: str) -> HandoverRecord | None:
        snap = await self._client.collection("handovers").document(match_id).get()
        if not snap.exists:
            return None
        data = snap.to_dict()
        return HandoverRecord.model_validate(data) if data else None

    async def save_notification(self, notification: NotificationRecord) -> NotificationRecord:
        await (
            self._client.collection("notifications")
            .document(notification.id)
            .set(notification.model_dump(mode="python"))
        )
        return notification

    async def get_notification(self, notification_id: str) -> NotificationRecord | None:
        snap = await self._client.collection("notifications").document(notification_id).get()
        if not snap.exists:
            return None
        data = snap.to_dict()
        return NotificationRecord.model_validate(data) if data else None

    async def list_notifications(
        self, user_id: str, *, unread_only: bool = False
    ) -> list[NotificationRecord]:
        query = self._client.collection("notifications").where(
            filter=FieldFilter("user_id", "==", user_id)
        )
        records: list[NotificationRecord] = []
        async for snap in query.stream():
            data = snap.to_dict()
            if not data:
                continue
            record = NotificationRecord.model_validate(data)
            if not unread_only or not record.read:
                records.append(record)
        records.sort(key=lambda n: n.created_at, reverse=True)
        return records

    async def mark_notification_read(self, notification_id: str) -> NotificationRecord | None:
        ref = self._client.collection("notifications").document(notification_id)
        snap = await ref.get()
        if not snap.exists:
            return None
        await ref.update({"read": True})
        data = snap.to_dict()
        if not data:
            return None
        data["read"] = True
        return NotificationRecord.model_validate(data)

    async def save_agent_event(self, event: AgentEventRecord) -> AgentEventRecord:
        await (
            self._client.collection("agent_events")
            .document(event.id)
            .set(event.model_dump(mode="python"))
        )
        return event

    async def list_agent_events_for_match(self, match_id: str) -> list[AgentEventRecord]:
        query = self._client.collection("agent_events").where(
            filter=FieldFilter("match_id", "==", match_id)
        )
        events: list[AgentEventRecord] = []
        async for snap in query.stream():
            data = snap.to_dict()
            if data:
                events.append(AgentEventRecord.model_validate(data))
        events.sort(key=lambda e: e.created_at)
        return events

    async def list_agent_events_for_item(self, item_id: str) -> list[AgentEventRecord]:
        query = self._client.collection("agent_events").where(
            filter=FieldFilter("item_id", "==", item_id)
        )
        events: list[AgentEventRecord] = []
        async for snap in query.stream():
            data = snap.to_dict()
            if data:
                events.append(AgentEventRecord.model_validate(data))
        events.sort(key=lambda e: e.created_at)
        return events
