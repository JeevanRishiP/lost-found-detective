"""CoordinatorAgent: generates handover PIN, selects safe zone, confirms return."""

import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.core.config import Settings
from app.core.errors import (
    BadRequestError,
    ForbiddenError,
    GoneError,
    LockedError,
    NotFoundError,
)
from app.core.security import generate_pin, generate_salt, hash_pin, verify_pin
from app.repositories.base import Repository
from app.schemas.agent_event import AgentEventRecord
from app.schemas.common import (
    AgentActionStatus,
    AgentName,
    ItemStatus,
    MatchStatus,
    NotificationType,
    SafeZone,
)
from app.schemas.handover import HandoverConfirmResponse, HandoverRecord
from app.schemas.item import InternalItem
from app.schemas.match import MatchRecord
from app.schemas.notification import NotificationRecord
from app.services.geo import GeoService
from app.services.state_machine import transition_item_status, transition_match_status

MAX_FAILED_PIN_ATTEMPTS = 5


@dataclass(frozen=True, slots=True)
class ScheduledHandoverResult:
    match_status: MatchStatus
    pin: str
    safe_zone: SafeZone
    expires_at: datetime


class CoordinatorAgent:
    """Coordinates verified handovers using one-time hashed PINs and safe zones."""

    def __init__(
        self,
        *,
        repo: Repository,
        geo: GeoService,
        settings: Settings,
    ) -> None:
        self._repo = repo
        self._geo = geo
        self._settings = settings

    async def _load_match_items(
        self, match_id: str
    ) -> tuple[MatchRecord, InternalItem, InternalItem]:
        match = await self._repo.get_match(match_id)
        if match is None:
            raise NotFoundError(f"Match '{match_id}' not found.")
        lost_item = await self._repo.get_item(match.lost_item_id)
        found_item = await self._repo.get_item(match.found_item_id)
        if lost_item is None or found_item is None:
            raise NotFoundError("Matched items could not be found.")
        return match, lost_item, found_item

    async def _notify_handover_ready(
        self,
        match_id: str,
        *,
        lost_item: InternalItem,
        found_item: InternalItem,
        safe_zone: SafeZone,
        now: datetime,
    ) -> None:
        await self._repo.save_notification(
            NotificationRecord(
                id=str(uuid.uuid4()),
                user_id=lost_item.reporter_id,
                type=NotificationType.HANDOVER_READY,
                title="Handover scheduled",
                message=(
                    f"Meet at {safe_zone.name} ({safe_zone.address}) to recover "
                    f"'{lost_item.title}'. Share your 6-digit PIN with the finder."
                ),
                item_id=lost_item.id,
                match_id=match_id,
                read=False,
                created_at=now,
            )
        )
        await self._repo.save_notification(
            NotificationRecord(
                id=str(uuid.uuid4()),
                user_id=found_item.reporter_id,
                type=NotificationType.HANDOVER_READY,
                title="Handover ready",
                message=(
                    f"Claimant verified for '{found_item.title}'. Meet at {safe_zone.name} "
                    f"({safe_zone.address}). Ask the Claimant for their PIN to confirm handover."
                ),
                item_id=found_item.id,
                match_id=match_id,
                read=False,
                created_at=now,
            )
        )

    async def schedule(self, match_id: str) -> ScheduledHandoverResult:
        start = time.perf_counter()
        match, lost_item, found_item = await self._load_match_items(match_id)
        next_status = transition_match_status(match.status, MatchStatus.HANDOVER_SCHEDULED)

        pin = generate_pin()
        salt = generate_salt()
        pin_hash = hash_pin(pin, salt, self._settings.effective_handover_pepper)
        safe_zone = await self._geo.suggest_safe_zone(found_item.geo)
        now = datetime.now(UTC)
        expires_at = now + timedelta(hours=self._settings.HANDOVER_TTL_HOURS)

        handover = HandoverRecord(
            id=str(uuid.uuid4()),
            match_id=match.id,
            pin_hash=pin_hash,
            pin_salt=salt,
            safe_zone=safe_zone,
            failed_pin_attempts=0,
            expires_at=expires_at,
            confirmed_at=None,
            created_at=now,
        )
        await self._repo.save_handover(handover)
        await self._repo.update_match_status(match.id, next_status)
        await self._notify_handover_ready(
            match.id, lost_item=lost_item, found_item=found_item, safe_zone=safe_zone, now=now
        )

        latency_ms = max(0, round((time.perf_counter() - start) * 1000))
        await self._repo.save_agent_event(
            AgentEventRecord(
                id=str(uuid.uuid4()),
                match_id=match.id,
                item_id=found_item.id,
                agent=AgentName.COORDINATOR,
                action="schedule_handover",
                status=AgentActionStatus.SUCCESS,
                latency_ms=latency_ms,
                summary=f"Scheduled safe-zone handover at {safe_zone.name}.",
                created_at=now,
            )
        )
        return ScheduledHandoverResult(
            match_status=next_status,
            pin=pin,
            safe_zone=safe_zone,
            expires_at=expires_at,
        )

    async def _verify_handover_pin(self, handover: HandoverRecord, pin: str, now: datetime) -> None:
        if handover.failed_pin_attempts >= MAX_FAILED_PIN_ATTEMPTS:
            raise LockedError("Handover is locked after 5 incorrect PIN attempts.")
        if now > handover.expires_at:
            raise GoneError("This handover PIN has expired.")
        if verify_pin(
            pin,
            handover.pin_salt,
            handover.pin_hash,
            self._settings.effective_handover_pepper,
        ):
            return
        new_attempts = handover.failed_pin_attempts + 1
        updated = handover.model_copy(
            update={"failed_pin_attempts": new_attempts},
            deep=True,
        )
        await self._repo.save_handover(updated)
        if new_attempts >= MAX_FAILED_PIN_ATTEMPTS:
            raise LockedError("Handover is locked after 5 incorrect PIN attempts.")
        remaining = MAX_FAILED_PIN_ATTEMPTS - new_attempts
        raise BadRequestError(
            f"Incorrect PIN. Ask the Claimant to double-check ({remaining} attempts remaining)."
        )

    async def _notify_item_recovered(
        self,
        match_id: str,
        *,
        lost_item: InternalItem,
        found_item: InternalItem,
        safe_zone: SafeZone,
        now: datetime,
    ) -> None:
        for recipient_id, target_item in (
            (lost_item.reporter_id, lost_item),
            (found_item.reporter_id, found_item),
        ):
            await self._repo.save_notification(
                NotificationRecord(
                    id=str(uuid.uuid4()),
                    user_id=recipient_id,
                    type=NotificationType.ITEM_RECOVERED,
                    title="Item returned",
                    message=(
                        f"Handover confirmed at {safe_zone.name}. "
                        f"'{target_item.title}' is now marked recovered."
                    ),
                    item_id=target_item.id,
                    match_id=match_id,
                    read=False,
                    created_at=now,
                )
            )

    async def _apply_recovery_updates(
        self,
        *,
        match: MatchRecord,
        lost_item: InternalItem,
        found_item: InternalItem,
        handover: HandoverRecord,
        next_match_status: MatchStatus,
        now: datetime,
    ) -> None:
        confirmed_handover = handover.model_copy(update={"confirmed_at": now}, deep=True)
        await self._repo.save_handover(confirmed_handover)
        await self._repo.update_match_status(match.id, next_match_status)
        await self._repo.update_item_status(
            lost_item.id, transition_item_status(lost_item.status, ItemStatus.RECOVERED)
        )
        await self._repo.update_item_status(
            found_item.id, transition_item_status(found_item.status, ItemStatus.RECOVERED)
        )
        await self._notify_item_recovered(
            match.id,
            lost_item=lost_item,
            found_item=found_item,
            safe_zone=handover.safe_zone,
            now=now,
        )

    async def confirm_handover(
        self,
        *,
        match_id: str,
        finder_id: str,
        pin: str,
    ) -> HandoverConfirmResponse:
        start = time.perf_counter()
        match, lost_item, found_item = await self._load_match_items(match_id)
        if finder_id != found_item.reporter_id:
            raise ForbiddenError("Only the finder of this item can confirm the handover.")

        next_match_status = transition_match_status(match.status, MatchStatus.RECOVERED)
        handover = await self._repo.get_handover_by_match(match.id)
        if handover is None:
            raise NotFoundError(f"Handover details for match '{match.id}' not found.")

        now = datetime.now(UTC)
        await self._verify_handover_pin(handover, pin, now)
        await self._apply_recovery_updates(
            match=match,
            lost_item=lost_item,
            found_item=found_item,
            handover=handover,
            next_match_status=next_match_status,
            now=now,
        )
        latency_ms = max(0, round((time.perf_counter() - start) * 1000))
        await self._repo.save_agent_event(
            AgentEventRecord(
                id=str(uuid.uuid4()),
                match_id=match.id,
                item_id=found_item.id,
                agent=AgentName.COORDINATOR,
                action="confirm_handover",
                status=AgentActionStatus.SUCCESS,
                latency_ms=latency_ms,
                summary=f"Handover confirmed via PIN at {handover.safe_zone.name}; item recovered.",
                created_at=now,
            )
        )
        return HandoverConfirmResponse(
            match_id=match.id,
            status=next_match_status,
            confirmed_at=now,
            safe_zone=handover.safe_zone,
            message="Item returned and handover confirmed.",
        )
