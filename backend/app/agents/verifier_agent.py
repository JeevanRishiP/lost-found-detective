"""VerifierAgent: generates blind ownership questions and grades claimant answers."""

import uuid
from datetime import UTC, datetime

from app.agents.base import AIClient, GradingResult, call_ai_with_fallback
from app.agents.coordinator_agent import CoordinatorAgent
from app.agents.fake_client import FakeAIClient
from app.core.errors import ConflictError, ForbiddenError, InvalidTransitionError, NotFoundError
from app.repositories.base import Repository
from app.schemas.agent_event import AgentEventRecord
from app.schemas.common import (
    AgentActionStatus,
    AgentName,
    ItemStatus,
    MatchStatus,
    NotificationType,
)
from app.schemas.notification import NotificationRecord
from app.schemas.verification import (
    VerificationRecord,
    VerifyAnswerItem,
    VerifyStartResponse,
    VerifySubmitResponse,
)
from app.services.state_machine import transition_item_status, transition_match_status

MAX_VERIFICATION_ATTEMPTS = 2
VERIFICATION_PASS_SCORE = 75


class VerifierAgent:
    """Runs private-vault ownership challenges and triggers CoordinatorAgent on pass."""

    def __init__(
        self,
        *,
        repo: Repository,
        ai_client: AIClient,
        coordinator_agent: CoordinatorAgent,
    ) -> None:
        self._repo = repo
        self._ai = ai_client
        self._fallback_ai = FakeAIClient()
        self._coordinator = coordinator_agent

    async def start(self, *, match_id: str, claimant_id: str) -> VerifyStartResponse:
        match = await self._repo.get_match(match_id)
        if match is None:
            raise NotFoundError(f"Match '{match_id}' not found.")
        lost_item = await self._repo.get_item(match.lost_item_id)
        found_item = await self._repo.get_item(match.found_item_id)
        if lost_item is None or found_item is None:
            raise NotFoundError("Matched items could not be found.")

        if claimant_id != lost_item.reporter_id:
            raise ForbiddenError("Only the claimant of the lost item can start verification.")

        existing = await self._repo.get_verification_by_match(match.id)
        if (
            match.status == MatchStatus.VERIFYING
            and existing is not None
            and not existing.passed
            and existing.attempts_used < MAX_VERIFICATION_ATTEMPTS
        ):
            return VerifyStartResponse(
                verification_id=existing.id,
                match_id=match.id,
                questions=existing.questions,
                attempts_used=existing.attempts_used,
                attempts_remaining=MAX_VERIFICATION_ATTEMPTS - existing.attempts_used,
            )

        next_status = transition_match_status(match.status, MatchStatus.VERIFYING)

        questions, action_status, latency_ms = await call_ai_with_fallback(
            lambda: self._ai.generate_questions(
                item_summary=found_item.public_summary,
                traits=found_item.private_vault_traits,
            ),
            lambda: self._fallback_ai.generate_questions(
                item_summary=found_item.public_summary,
                traits=found_item.private_vault_traits,
            ),
            action_name="generate_questions",
        )

        now = datetime.now(UTC)
        verification = VerificationRecord(
            id=str(uuid.uuid4()),
            match_id=match.id,
            claimant_id=claimant_id,
            questions=questions,
            expected_traits=found_item.private_vault_traits,
            attempts_used=0,
            verdict_score=None,
            passed=False,
            created_at=now,
        )
        await self._repo.save_verification(verification)
        await self._repo.update_match_status(match.id, next_status)

        await self._repo.save_agent_event(
            AgentEventRecord(
                id=str(uuid.uuid4()),
                match_id=match.id,
                item_id=found_item.id,
                agent=AgentName.VERIFIER,
                action="generate_questions",
                status=action_status,
                latency_ms=latency_ms,
                summary=(
                    "Generated 3 ownership verification questions without exposing vault traits."
                ),
                created_at=now,
            )
        )

        return VerifyStartResponse(
            verification_id=verification.id,
            match_id=match.id,
            questions=verification.questions,
            attempts_used=0,
            attempts_remaining=MAX_VERIFICATION_ATTEMPTS,
        )

    async def submit(
        self,
        *,
        match_id: str,
        claimant_id: str,
        answers: list[VerifyAnswerItem],
    ) -> VerifySubmitResponse:
        match = await self._repo.get_match(match_id)
        if match is None:
            raise NotFoundError(f"Match '{match_id}' not found.")
        lost_item = await self._repo.get_item(match.lost_item_id)
        found_item = await self._repo.get_item(match.found_item_id)
        if lost_item is None or found_item is None:
            raise NotFoundError("Matched items could not be found.")

        if claimant_id != lost_item.reporter_id:
            raise ForbiddenError("Only the claimant of the lost item can submit verification.")

        if match.status != MatchStatus.VERIFYING:
            raise InvalidTransitionError(
                f"Cannot submit verification answers when match status is {match.status.value}."
            )

        verification = await self._repo.get_verification_by_match(match.id)
        if verification is None:
            raise NotFoundError(f"Verification session for match '{match.id}' not found.")
        if verification.attempts_used >= MAX_VERIFICATION_ATTEMPTS:
            raise ConflictError("Maximum verification attempts have already been used.")

        if all(len(ans.answer.strip()) < 2 for ans in answers):
            grading = GradingResult(
                score=0,
                reason="Answers were shorter than 2 characters and could not verify ownership.",
            )
            action_status = AgentActionStatus.SUCCESS
            latency_ms = 0
        else:
            grading, action_status, latency_ms = await call_ai_with_fallback(
                lambda: self._ai.grade_answers(
                    item_summary=found_item.public_summary,
                    traits=verification.expected_traits,
                    questions=verification.questions,
                    answers=answers,
                ),
                lambda: self._fallback_ai.grade_answers(
                    item_summary=found_item.public_summary,
                    traits=verification.expected_traits,
                    questions=verification.questions,
                    answers=answers,
                ),
                action_name="grade_answers",
            )

        score = max(0, min(100, grading.score))
        new_attempts = verification.attempts_used + 1
        passed = score >= VERIFICATION_PASS_SCORE
        now = datetime.now(UTC)

        updated_verification = verification.model_copy(
            update={
                "attempts_used": new_attempts,
                "verdict_score": score,
                "passed": passed,
            },
            deep=True,
        )
        await self._repo.save_verification(updated_verification)

        if passed:
            verified_match_status = transition_match_status(match.status, MatchStatus.VERIFIED)
            await self._repo.update_match_status(match.id, verified_match_status)

            if lost_item.status == ItemStatus.MATCHED:
                next_lost = transition_item_status(lost_item.status, ItemStatus.VERIFIED)
                await self._repo.update_item_status(lost_item.id, next_lost)
            if found_item.status == ItemStatus.MATCHED:
                next_found = transition_item_status(found_item.status, ItemStatus.VERIFIED)
                await self._repo.update_item_status(found_item.id, next_found)

            await self._repo.save_notification(
                NotificationRecord(
                    id=str(uuid.uuid4()),
                    user_id=claimant_id,
                    type=NotificationType.VERIFICATION_PASSED,
                    title="Ownership verified",
                    message=(
                        f"Your ownership answers for '{found_item.title}' passed "
                        f"(score {score}/100)."
                    ),
                    item_id=lost_item.id,
                    match_id=match.id,
                    read=False,
                    created_at=now,
                )
            )
            await self._repo.save_agent_event(
                AgentEventRecord(
                    id=str(uuid.uuid4()),
                    match_id=match.id,
                    item_id=lost_item.id,
                    agent=AgentName.VERIFIER,
                    action="verify_ownership",
                    status=action_status,
                    latency_ms=latency_ms,
                    summary=f"Ownership verification passed with score {score}/100.",
                    created_at=now,
                )
            )

            scheduled = await self._coordinator.schedule(match.id)
            return VerifySubmitResponse(
                match_id=match.id,
                passed=True,
                verdict_score=score,
                attempts_used=new_attempts,
                attempts_remaining=MAX_VERIFICATION_ATTEMPTS - new_attempts,
                status=scheduled.match_status,
                reason=grading.reason,
                pin=scheduled.pin,
                safe_zone=scheduled.safe_zone,
                expires_at=scheduled.expires_at,
            )

        if new_attempts >= MAX_VERIFICATION_ATTEMPTS:
            rejected_status = transition_match_status(match.status, MatchStatus.REJECTED)
            await self._repo.update_match_status(match.id, rejected_status)

            for item in (lost_item, found_item):
                if item.status == ItemStatus.MATCHED:
                    related = await self._repo.list_matches_for_item(item.id)
                    has_other_active = any(
                        m.id != match.id
                        and m.status not in {MatchStatus.REJECTED, MatchStatus.RECOVERED}
                        for m in related
                    )
                    if not has_other_active:
                        reopened = transition_item_status(item.status, ItemStatus.OPEN)
                        await self._repo.update_item_status(item.id, reopened)

            await self._repo.save_notification(
                NotificationRecord(
                    id=str(uuid.uuid4()),
                    user_id=claimant_id,
                    type=NotificationType.VERIFICATION_FAILED,
                    title="Ownership verification failed",
                    message=(
                        f"Verification for '{found_item.title}' did not pass after 2 attempts. "
                        "This match has been closed."
                    ),
                    item_id=lost_item.id,
                    match_id=match.id,
                    read=False,
                    created_at=now,
                )
            )
            await self._repo.save_agent_event(
                AgentEventRecord(
                    id=str(uuid.uuid4()),
                    match_id=match.id,
                    item_id=lost_item.id,
                    agent=AgentName.VERIFIER,
                    action="verify_ownership",
                    status=action_status,
                    latency_ms=latency_ms,
                    summary=(
                        f"Verification failed after 2 attempts (score {score}/100); match rejected."
                    ),
                    created_at=now,
                )
            )
            return VerifySubmitResponse(
                match_id=match.id,
                passed=False,
                verdict_score=score,
                attempts_used=new_attempts,
                attempts_remaining=0,
                status=rejected_status,
                reason=grading.reason,
            )

        await self._repo.save_agent_event(
            AgentEventRecord(
                id=str(uuid.uuid4()),
                match_id=match.id,
                item_id=lost_item.id,
                agent=AgentName.VERIFIER,
                action="verify_ownership",
                status=action_status,
                latency_ms=latency_ms,
                summary=f"Attempt 1 did not pass (score {score}/100); 1 attempt remaining.",
                created_at=now,
            )
        )
        return VerifySubmitResponse(
            match_id=match.id,
            passed=False,
            verdict_score=score,
            attempts_used=new_attempts,
            attempts_remaining=MAX_VERIFICATION_ATTEMPTS - new_attempts,
            status=MatchStatus.VERIFYING,
            reason=grading.reason,
        )
