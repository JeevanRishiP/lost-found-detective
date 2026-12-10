"""Unit tests for FirestoreRepository using an in-memory AsyncClient fake."""

from datetime import datetime, timedelta
from typing import Any

import pytest

from app.core.errors import NotFoundError
from app.repositories.firestore_repo import FirestoreRepository
from app.schemas.agent_event import AgentEventRecord
from app.schemas.common import (
    AgentActionStatus,
    AgentName,
    ItemCategory,
    ItemStatus,
    ItemType,
    MatchStatus,
    NotificationType,
    SafeZone,
)
from app.schemas.handover import HandoverRecord
from app.schemas.match import MatchRecord, MatchScores
from app.schemas.notification import NotificationRecord
from app.schemas.verification import VerificationQuestion, VerificationRecord
from tests.conftest import make_item


class _FakeSnapshot:
    def __init__(self, doc_id: str, data: dict[str, Any] | None) -> None:
        self.id = doc_id
        self._data = data
        self.exists = data is not None

    def to_dict(self) -> dict[str, Any] | None:
        return dict(self._data) if self._data is not None else None


class _FakeQuery:
    def __init__(
        self,
        store: dict[str, dict[str, Any]],
        filters: list[tuple[str, str, Any]] | None = None,
        max_docs: int | None = None,
    ) -> None:
        self._store = store
        self._filters = filters or []
        self._max_docs = max_docs

    def where(self, *, filter: Any) -> "_FakeQuery":
        next_filters = [*self._filters, (filter.field_path, filter.op_string, filter.value)]
        return _FakeQuery(self._store, next_filters, self._max_docs)

    def limit(self, count: int) -> "_FakeQuery":
        return _FakeQuery(self._store, self._filters, count)

    async def stream(self):
        count = 0
        for doc_id, data in list(self._store.items()):
            matched = True
            for field, op, value in self._filters:
                if op == "==" and data.get(field) != value:
                    matched = False
                    break
            if not matched:
                continue
            yield _FakeSnapshot(doc_id, data)
            count += 1
            if self._max_docs is not None and count >= self._max_docs:
                return


class _FakeDocRef:
    def __init__(self, store: dict[str, dict[str, Any]], doc_id: str) -> None:
        self._store = store
        self._doc_id = doc_id

    async def set(self, data: dict[str, Any]) -> None:
        self._store[self._doc_id] = dict(data)

    async def get(self) -> _FakeSnapshot:
        return _FakeSnapshot(self._doc_id, self._store.get(self._doc_id))

    async def update(self, fields: dict[str, Any]) -> None:
        if self._doc_id not in self._store:
            raise KeyError(self._doc_id)
        self._store[self._doc_id].update(fields)

    async def delete(self) -> None:
        self._store.pop(self._doc_id, None)


class _FakeCollection(_FakeQuery):
    def document(self, doc_id: str) -> _FakeDocRef:
        return _FakeDocRef(self._store, doc_id)


class _FakeFirestoreClient:
    def __init__(self, *, fail_ping: bool = False) -> None:
        self.collections: dict[str, dict[str, dict[str, Any]]] = {}
        self._fail_ping = fail_ping

    def collection(self, name: str) -> _FakeCollection:
        if self._fail_ping:
            raise RuntimeError("Firestore unavailable")
        store = self.collections.setdefault(name, {})
        return _FakeCollection(store)


async def test_firestore_repo_crud_and_single_field_queries(base_timestamp: datetime) -> None:
    fake_client = _FakeFirestoreClient()
    repo = FirestoreRepository(project_id="demo-project", client=fake_client)
    assert await repo.ping() is True

    broken_repo = FirestoreRepository(
        project_id="demo-project",
        client=_FakeFirestoreClient(fail_ping=True),
    )
    assert await broken_repo.ping() is False

    lost = make_item(
        item_id="l1",
        item_type=ItemType.LOST,
        reporter_id="alice",
        category=ItemCategory.ELECTRONICS,
        event_timestamp=base_timestamp,
    )
    found = make_item(
        item_id="f1",
        item_type=ItemType.FOUND,
        reporter_id="bob",
        category=ItemCategory.OTHER,
        event_timestamp=base_timestamp + timedelta(hours=1),
    )
    await repo.save_item(lost)
    await repo.save_item(found)

    assert (await repo.get_item("l1")).id == "l1"
    assert await repo.get_item("missing") is None

    # Exercise every single-field filter branch in list_items
    by_reporter, total_rep = await repo.list_items(reporter_id="alice")
    assert total_rep == 1 and by_reporter[0].id == "l1"

    by_cat, _ = await repo.list_items(category=ItemCategory.ELECTRONICS)
    assert [i.id for i in by_cat] == ["l1"]

    by_type, _ = await repo.list_items(item_type=ItemType.FOUND)
    assert [i.id for i in by_type] == ["f1"]

    by_status, _ = await repo.list_items(status=ItemStatus.OPEN)
    assert len(by_status) == 2

    all_items, all_total = await repo.list_items()
    assert all_total == 2 and len(all_items) == 2

    # Candidate query merges ELECTRONICS + OTHER and handles OTHER full scan
    cands_elec = await repo.list_candidate_items(ItemCategory.ELECTRONICS)
    assert {c.id for c in cands_elec} == {"l1", "f1"}
    cands_other = await repo.list_candidate_items(ItemCategory.OTHER)
    assert {c.id for c in cands_other} == {"l1", "f1"}

    updated = await repo.update_item_status("l1", ItemStatus.MATCHED)
    assert updated.status == ItemStatus.MATCHED
    with pytest.raises(NotFoundError):
        await repo.update_item_status("missing", ItemStatus.MATCHED)

    assert await repo.delete_item("l1") is True
    assert await repo.get_item("l1") is None
    assert await repo.delete_item("l1") is False


async def test_firestore_repo_match_verify_handover_notif_events(base_timestamp: datetime) -> None:
    repo = FirestoreRepository(project_id="demo-project", client=_FakeFirestoreClient())

    match = MatchRecord(
        id="m1",
        lost_item_id="l1",
        found_item_id="f1",
        scores=MatchScores(
            semantic=0.9,
            attributes=1.0,
            geo=1.0,
            time=0.9,
            total=0.93,
            distance_km=0.2,
            time_delta_hours=1.0,
        ),
        rationale="Strong attribute match.",
        aria_summary="93 percent match",
        status=MatchStatus.PENDING,
        created_at=base_timestamp,
    )
    await repo.save_match(match)
    assert (await repo.get_match("m1")).id == "m1"
    assert await repo.get_match("missing") is None
    assert (await repo.find_match_by_pair("l1", "f1")).id == "m1"
    assert await repo.find_match_by_pair("l1", "other") is None
    assert [m.id for m in await repo.list_matches_for_item("f1")] == ["m1"]

    updated_match = await repo.update_match_status("m1", MatchStatus.VERIFYING)
    assert updated_match.status == MatchStatus.VERIFYING
    with pytest.raises(NotFoundError):
        await repo.update_match_status("missing", MatchStatus.VERIFYING)

    verif = VerificationRecord(
        id="v1",
        match_id="m1",
        claimant_id="alice",
        questions=[
            VerificationQuestion(question_id="q1", prompt="Q1?"),
            VerificationQuestion(question_id="q2", prompt="Q2?"),
            VerificationQuestion(question_id="q3", prompt="Q3?"),
        ],
        expected_traits=[],
        created_at=base_timestamp,
    )
    await repo.save_verification(verif)
    assert (await repo.get_verification_by_match("m1")).id == "v1"
    assert await repo.get_verification_by_match("missing") is None

    handover = HandoverRecord(
        id="h1",
        match_id="m1",
        pin_hash="hash",
        pin_salt="salt",
        safe_zone=SafeZone(name="Desk", address="Hall", lat=12.9, lng=77.5),
        expires_at=base_timestamp + timedelta(hours=48),
        created_at=base_timestamp,
    )
    await repo.save_handover(handover)
    assert (await repo.get_handover_by_match("m1")).id == "h1"
    assert await repo.get_handover_by_match("missing") is None

    notif = NotificationRecord(
        id="n1",
        user_id="alice",
        type=NotificationType.MATCH_FOUND,
        title="Match",
        message="Found match",
        created_at=base_timestamp,
    )
    await repo.save_notification(notif)
    assert (await repo.get_notification("n1")).id == "n1"
    assert await repo.get_notification("missing") is None
    assert len(await repo.list_notifications("alice", unread_only=True)) == 1
    assert (await repo.mark_notification_read("n1")).read is True
    assert await repo.mark_notification_read("missing") is None
    assert await repo.list_notifications("alice", unread_only=True) == []

    event = AgentEventRecord(
        id="e1",
        match_id="m1",
        item_id="l1",
        agent=AgentName.INTAKE,
        action="index_item",
        status=AgentActionStatus.SUCCESS,
        latency_ms=10,
        summary="Indexed item.",
        created_at=base_timestamp,
    )
    await repo.save_agent_event(event)
    assert [e.id for e in await repo.list_agent_events_for_match("m1")] == ["e1"]
    assert [e.id for e in await repo.list_agent_events_for_item("l1")] == ["e1"]
