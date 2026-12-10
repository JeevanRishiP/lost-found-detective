"""VerifierAgent: generates blind ownership questions and grades claimant answers."""

import uuid
from dataclasses import dataclass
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
from app.schemas.item import InternalItem
from app.schemas.match import MatchRecord
from app.schemas.notification import NotificationRecord
from app.schemas.verification import (
    VerificationQuestion,
    VerificationRecord,
    VerifyAnswerItem,
    VerifyStartResponse,
    VerifySubmitResponse,
)
from app.services.state_machine import transition_item_status, transition_match_status

MAX_VERIFICATION_ATTEMPTS = 2
VERIFICATION_PASS_SCORE = 75


@dataclass(frozen=True, slots=True)
class _AttemptOutcome:
    score: int
    new_attempts: int
    reason: str
    action_status: AgentActionStatus
    latency_ms: int
    now: datetime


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

    async def _load_claimant_context(
        self,
        *,
        match_id: str,
        claimant_id: str,
        forbidden_detail: str,
    ) -> tuple[MatchRecord, InternalItem, InternalItem]:
        match = await self._repo.get_match(match_id)
        if match is None:
            raise NotFoundError(f"Match '{match_id}' not found.")
        lost_item = await self._repo.get_item(match.lost_item_id)
        found_item = await self._repo.get_item(match.found_item_id)
        if lost_item is None or found_item is None:
            raise NotFoundError("Matched items could not be found.")
        if claimant_id != lost_item.reporter_id:
            raise ForbiddenError(forbidden_detail)
        return match, lost_item, found_item

    async def _generate_questions_with_fallback(
        self, found_item: InternalItem
    ) -> tuple[list[VerificationQuestion], AgentActionStatus, int]:
        return await call_ai_with_fallback(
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

    async def _record_verification_event(
        self,
        *,
        match_id: str,
        item_id: str,
        action: str,
        status: AgentActionStatus,
        latency_ms: int,
        summary: str,
        now: datetime,
    ) -> None:
        await self._repo.save_agent_event(
            AgentEventRecord(
                id=str(uuid.uuid4()),
                match_id=match_id,
                item_id=item_id,
                agent=AgentName.VERIFIER,
                action=action,
                status=status,
                latency_ms=latency_ms,
                summary=summary,
                created_at=now,
            )
        )

    async def _create_verification_session(
        self, match: MatchRecord, found_item: InternalItem, claimant_id: str
    ) -> VerifyStartResponse:
        next_status = transition_match_status(match.status, MatchStatus.VERIFYING)
        questions, action_status, latency_ms = await self._generate_questions_with_fallback(
            found_item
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
        await self._record_verification_event(
            match_id=match.id,
            item_id=found_item.id,
            action="generate_questions",
            status=action_status,
            latency_ms=latency_ms,
            summary="Generated 3 ownership verification questions without exposing vault traits.",
            now=now,
        )
        return VerifyStartResponse(
            verification_id=verification.id,
            match_id=match.id,
            questions=verification.questions,
            attempts_used=0,
            attempts_remaining=MAX_VERIFICATION_ATTEMPTS,
        )

    async def start(self, *, match_id: str, claimant_id: str) -> VerifyStartResponse:
        match, _, found_item = await self._load_claimant_context(
            match_id=match_id,
            claimant_id=claimant_id,
            forbidden_detail="Only the claimant of the lost item can start verification.",
        )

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

        return await self._create_verification_session(match, found_item, claimant_id)

    async def _grade_submission(
        self,
        found_item: InternalItem,
        verification: VerificationRecord,
        answers: list[VerifyAnswerItem],
    ) -> tuple[GradingResult, AgentActionStatus, int]:
        if all(len(ans.answer.strip()) < 2 for ans in answers):
            return (
                GradingResult(
                    score=0,
                    reason="Answers were shorter than 2 characters and could not verify ownership.",
                ),
                AgentActionStatus.SUCCESS,
                0,
            )
        return await call_ai_with_fallback(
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

    async def _mark_items_verified(self, lost_item: InternalItem, found_item: InternalItem) -> None:
        for item in (lost_item, found_item):
            if item.status == ItemStatus.MATCHED:
                next_status = transition_item_status(item.status, ItemStatus.VERIFIED)
                await self._repo.update_item_status(item.id, next_status)

    async def _complete_passed_verification(
        self,
        *,
        match: MatchRecord,
        lost_item: InternalItem,
        found_item: InternalItem,
        claimant_id: str,
        outcome: _AttemptOutcome,
    ) -> VerifySubmitResponse:
        verified_status = transition_match_status(match.status, MatchStatus.VERIFIED)
        await self._repo.update_match_status(match.id, verified_status)
        await self._mark_items_verified(lost_item, found_item)
        msg = f"Your ownership answers for '{found_item.title}' passed (score {outcome.score}/100)."
        await self._repo.save_notification(
            NotificationRecord(
                id=str(uuid.uuid4()),
                user_id=claimant_id,
                type=NotificationType.VERIFICATION_PASSED,
                title="Ownership verified",
                message=msg,
                item_id=lost_item.id,
                match_id=match.id,
                read=False,
                created_at=outcome.now,
            )
        )
        await self._record_verification_event(
            match_id=match.id,
            item_id=lost_item.id,
            action="verify_ownership",
            status=outcome.action_status,
            latency_ms=outcome.latency_ms,
            summary=f"Ownership verification passed with score {outcome.score}/100.",
            now=outcome.now,
        )
        scheduled = await self._coordinator.schedule(match.id)
        return VerifySubmitResponse(
            match_id=match.id,
            passed=True,
            verdict_score=outcome.score,
            attempts_used=outcome.new_attempts,
            attempts_remaining=MAX_VERIFICATION_ATTEMPTS - outcome.new_attempts,
            status=scheduled.match_status,
            reason=outcome.reason,
            pin=scheduled.pin,
            safe_zone=scheduled.safe_zone,
            expires_at=scheduled.expires_at,
        )

    async def _reopen_unmatched_items(
        self, match_id: str, items: tuple[InternalItem, InternalItem]
    ) -> None:
        for item in items:
            if item.status != ItemStatus.MATCHED:
                continue
            related = await self._repo.list_matches_for_item(item.id)
            has_other_active = any(
                m.id != match_id and m.status not in {MatchStatus.REJECTED, MatchStatus.RECOVERED}
                for m in related
            )
            if not has_other_active:
                reopened = transition_item_status(item.status, ItemStatus.OPEN)
                await self._repo.update_item_status(item.id, reopened)

    async def _complete_failed_verification(
        self,
        *,
        match: MatchRecord,
        lost_item: InternalItem,
        found_item: InternalItem,
        claimant_id: str,
        outcome: _AttemptOutcome,
    ) -> VerifySubmitResponse:
        rejected_status = transition_match_status(match.status, MatchStatus.REJECTED)
        await self._repo.update_match_status(match.id, rejected_status)
        await self._reopen_unmatched_items(match.id, (lost_item, found_item))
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
                created_at=outcome.now,
            )
        )
        await self._record_verification_event(
            match_id=match.id,
            item_id=lost_item.id,
            action="verify_ownership",
            status=outcome.action_status,
            latency_ms=outcome.latency_ms,
            summary=(
                f"Verification failed after 2 attempts (score {outcome.score}/100); match rejected."
            ),
            now=outcome.now,
        )
        return VerifySubmitResponse(
            match_id=match.id,
            passed=False,
            verdict_score=outcome.score,
            attempts_used=outcome.new_attempts,
            attempts_remaining=0,
            status=rejected_status,
            reason=outcome.reason,
        )

    async def _validate_active_verification(self, match: MatchRecord) -> VerificationRecord:
        if match.status != MatchStatus.VERIFYING:
            raise InvalidTransitionError(
                f"Cannot submit verification answers when match status is {match.status.value}."
            )
        verification = await self._repo.get_verification_by_match(match.id)
        if verification is None:
            raise NotFoundError(f"Verification session for match '{match.id}' not found.")
        if verification.attempts_used >= MAX_VERIFICATION_ATTEMPTS:
            raise ConflictError("Maximum verification attempts have already been used.")
        return verification

    async def _dispatch_attempt_outcome(
        self,
        *,
        match: MatchRecord,
        lost_item: InternalItem,
        found_item: InternalItem,
        claimant_id: str,
        passed: bool,
        outcome: _AttemptOutcome,
    ) -> VerifySubmitResponse:
        if passed:
            return await self._complete_passed_verification(
                match=match,
                lost_item=lost_item,
                found_item=found_item,
                claimant_id=claimant_id,
                outcome=outcome,
            )
        if outcome.new_attempts >= MAX_VERIFICATION_ATTEMPTS:
            return await self._complete_failed_verification(
                match=match,
                lost_item=lost_item,
                found_item=found_item,
                claimant_id=claimant_id,
                outcome=outcome,
            )
        await self._record_verification_event(
            match_id=match.id,
            item_id=lost_item.id,
            action="verify_ownership",
            status=outcome.action_status,
            latency_ms=outcome.latency_ms,
            summary=f"Attempt 1 did not pass (score {outcome.score}/100); 1 attempt remaining.",
            now=outcome.now,
        )
        return VerifySubmitResponse(
            match_id=match.id,
            passed=False,
            verdict_score=outcome.score,
            attempts_used=outcome.new_attempts,
            attempts_remaining=MAX_VERIFICATION_ATTEMPTS - outcome.new_attempts,
            status=MatchStatus.VERIFYING,
            reason=outcome.reason,
        )

    async def submit(
        self,
        *,
        match_id: str,
        claimant_id: str,
        answers: list[VerifyAnswerItem],
    ) -> VerifySubmitResponse:
        match, lost_item, found_item = await self._load_claimant_context(
            match_id=match_id,
            claimant_id=claimant_id,
            forbidden_detail="Only the claimant of the lost item can submit verification.",
        )
        verification = await self._validate_active_verification(match)
        grading, action_status, latency_ms = await self._grade_submission(
            found_item, verification, answers
        )
        score = max(0, min(100, grading.score))
        new_attempts = verification.attempts_used + 1
        passed = score >= VERIFICATION_PASS_SCORE
        outcome = _AttemptOutcome(
            score=score,
            new_attempts=new_attempts,
            reason=grading.reason,
            action_status=action_status,
            latency_ms=latency_ms,
            now=datetime.now(UTC),
        )
        await self._repo.save_verification(
            verification.model_copy(
                update={"attempts_used": new_attempts, "verdict_score": score, "passed": passed},
                deep=True,
            )
        )
        return await self._dispatch_attempt_outcome(
            match=match,
            lost_item=lost_item,
            found_item=found_item,
            claimant_id=claimant_id,
            passed=passed,
            outcome=outcome,
        )
