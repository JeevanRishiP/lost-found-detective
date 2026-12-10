"""MatcherAgent: scores candidate pairs, generates public rationale, notifies users."""

import time
import uuid
from datetime import UTC, datetime

from app.agents.base import AIClient, call_ai_with_fallback
from app.agents.fake_client import FakeAIClient
from app.repositories.base import Repository
from app.schemas.agent_event import AgentEventRecord
from app.schemas.common import (
    AgentActionStatus,
    AgentName,
    ItemStatus,
    ItemType,
    MatchStatus,
    NotificationType,
)
from app.schemas.item import InternalItem
from app.schemas.match import MatchRecord, MatchResponse
from app.schemas.notification import NotificationRecord
from app.services.matching import build_aria_summary, find_top_matches
from app.services.state_machine import transition_item_status


def to_match_response(
    match: MatchRecord,
    *,
    lost_item: InternalItem,
    found_item: InternalItem,
) -> MatchResponse:
    """Build public MatchResponse with safe reporter IDs and titles."""
    return MatchResponse(
        id=match.id,
        lost_item_id=match.lost_item_id,
        found_item_id=match.found_item_id,
        lost_reporter_id=lost_item.reporter_id,
        found_reporter_id=found_item.reporter_id,
        lost_title=lost_item.title,
        found_title=found_item.title,
        scores=match.scores,
        rationale=match.rationale,
        aria_summary=match.aria_summary,
        status=match.status,
        created_at=match.created_at,
    )


class MatcherAgent:
    """Finds candidate LOST/FOUND pairs and emits MATCH_FOUND notifications."""

    def __init__(
        self,
        *,
        repo: Repository,
        ai_client: AIClient,
        match_threshold: float = 0.70,
    ) -> None:
        self._repo = repo
        self._ai = ai_client
        self._fallback_ai = FakeAIClient()
        self._threshold = match_threshold

    async def run(self, source_item: InternalItem) -> list[MatchResponse]:
        start = time.perf_counter()
        candidates = await self._repo.list_candidate_items(source_item.category)
        top_matches = find_top_matches(source_item, candidates, threshold=self._threshold)

        created_responses: list[MatchResponse] = []
        current_source = source_item

        for candidate_match in top_matches:
            candidate = candidate_match.candidate
            if current_source.type == ItemType.LOST:
                lost_item, found_item = current_source, candidate
            else:
                lost_item, found_item = candidate, current_source

            existing = await self._repo.find_match_by_pair(lost_item.id, found_item.id)
            if existing is not None:
                continue

            l_sum = lost_item.public_summary
            f_sum = found_item.public_summary
            sc = candidate_match.scores
            rationale, explain_status, explain_ms = await call_ai_with_fallback(
                lambda l_sum=l_sum, f_sum=f_sum, sc=sc: self._ai.explain_match(
                    lost_summary=l_sum,
                    found_summary=f_sum,
                    scores=sc,
                ),
                lambda l_sum=l_sum, f_sum=f_sum, sc=sc: self._fallback_ai.explain_match(
                    lost_summary=l_sum,
                    found_summary=f_sum,
                    scores=sc,
                ),
                action_name="explain_match",
            )

            now = datetime.now(UTC)
            match = MatchRecord(
                id=str(uuid.uuid4()),
                lost_item_id=lost_item.id,
                found_item_id=found_item.id,
                scores=candidate_match.scores,
                rationale=rationale,
                aria_summary=build_aria_summary(candidate_match.scores),
                status=MatchStatus.PENDING,
                created_at=now,
            )
            await self._repo.save_match(match)

            if lost_item.status == ItemStatus.OPEN:
                next_lost = transition_item_status(lost_item.status, ItemStatus.MATCHED)
                lost_item = await self._repo.update_item_status(lost_item.id, next_lost)
                if current_source.id == lost_item.id:
                    current_source = lost_item
            if found_item.status == ItemStatus.OPEN:
                next_found = transition_item_status(found_item.status, ItemStatus.MATCHED)
                found_item = await self._repo.update_item_status(found_item.id, next_found)
                if current_source.id == found_item.id:
                    current_source = found_item

            pct = round(match.scores.total * 100)
            await self._repo.save_notification(
                NotificationRecord(
                    id=str(uuid.uuid4()),
                    user_id=lost_item.reporter_id,
                    type=NotificationType.MATCH_FOUND,
                    title="Possible match found",
                    message=(
                        f"Your lost item '{lost_item.title}' matched '{found_item.title}' "
                        f"({pct}% confidence). Complete ownership verification to claim it."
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
                    type=NotificationType.MATCH_FOUND,
                    title="Possible owner matched",
                    message=(
                        f"The item '{found_item.title}' matched a lost report ({pct}% confidence). "
                        "Await claimant verification."
                    ),
                    item_id=found_item.id,
                    match_id=match.id,
                    read=False,
                    created_at=now,
                )
            )

            await self._repo.save_agent_event(
                AgentEventRecord(
                    id=str(uuid.uuid4()),
                    match_id=match.id,
                    item_id=current_source.id,
                    agent=AgentName.MATCHER,
                    action="create_match",
                    status=explain_status,
                    latency_ms=explain_ms,
                    summary=f"Created candidate match ({pct}% total score).",
                    created_at=now,
                )
            )

            created_responses.append(
                to_match_response(match, lost_item=lost_item, found_item=found_item)
            )

        if not created_responses:
            elapsed_ms = max(0, round((time.perf_counter() - start) * 1000))
            await self._repo.save_agent_event(
                AgentEventRecord(
                    id=str(uuid.uuid4()),
                    match_id=None,
                    item_id=source_item.id,
                    agent=AgentName.MATCHER,
                    action="scan_candidates",
                    status=AgentActionStatus.SUCCESS,
                    latency_ms=elapsed_ms,
                    summary=(
                        f"Evaluated {len(candidates)} candidates; no new match above threshold."
                    ),
                    created_at=datetime.now(UTC),
                )
            )

        return created_responses
