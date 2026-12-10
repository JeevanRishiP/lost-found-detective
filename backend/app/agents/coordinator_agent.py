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

    async def schedule(self, match_id: str) -> ScheduledHandoverResult:
        start = time.perf_counter()
        match = await self._repo.get_match(match_id)
        if match is None:
            raise NotFoundError(f"Match '{match_id}' not found.")
        lost_item = await self._repo.get_item(match.lost_item_id)
        found_item = await self._repo.get_item(match.found_item_id)
        if lost_item is None or found_item is None:
            raise NotFoundError("Matched items could not be found.")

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
                match_id=match.id,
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
                match_id=match.id,
                read=False,
                created_at=now,
            )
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

    async def confirm_handover(
        self,
        *,
        match_id: str,
        finder_id: str,
        pin: str,
    ) -> HandoverConfirmResponse:
        start = time.perf_counter()
        match = await self._repo.get_match(match_id)
        if match is None:
            raise NotFoundError(f"Match '{match_id}' not found.")
        lost_item = await self._repo.get_item(match.lost_item_id)
        found_item = await self._repo.get_item(match.found_item_id)
        if lost_item is None or found_item is None:
            raise NotFoundError("Matched items could not be found.")

        if finder_id != found_item.reporter_id:
            raise ForbiddenError("Only the finder of this item can confirm the handover.")

        transition_match_status(match.status, MatchStatus.RECOVERED)

        handover = await self._repo.get_handover_by_match(match.id)
        if handover is None:
            raise NotFoundError(f"Handover details for match '{match.id}' not found.")

        if handover.failed_pin_attempts >= MAX_FAILED_PIN_ATTEMPTS:
            raise LockedError("Handover is locked after 5 incorrect PIN attempts.")

        now = datetime.now(UTC)
        if now > handover.expires_at:
            raise GoneError("This handover PIN has expired.")

        if not verify_pin(
            pin,
            handover.pin_salt,
            handover.pin_hash,
            self._settings.effective_handover_pepper,
        ):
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

        confirmed_handover = handover.model_copy(update={"confirmed_at": now}, deep=True)
        await self._repo.save_handover(confirmed_handover)

        next_match_status = transition_match_status(match.status, MatchStatus.RECOVERED)
        await self._repo.update_match_status(match.id, next_match_status)

        next_lost = transition_item_status(lost_item.status, ItemStatus.RECOVERED)
        next_found = transition_item_status(found_item.status, ItemStatus.RECOVERED)
        await self._repo.update_item_status(lost_item.id, next_lost)
        await self._repo.update_item_status(found_item.id, next_found)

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
                        f"Handover confirmed at {handover.safe_zone.name}. "
                        f"'{target_item.title}' is now marked recovered."
                    ),
                    item_id=target_item.id,
                    match_id=match.id,
                    read=False,
                    created_at=now,
                )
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
