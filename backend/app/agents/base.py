"""AI client protocol, structured output schemas, retry helper, and fallback runner."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Protocol

from pydantic import BaseModel, Field, field_validator

from app.core.logging import get_logger
from app.schemas.common import AgentActionStatus, ItemCategory, ItemType
from app.schemas.item import ItemAttributes, PrivateVaultTrait
from app.schemas.match import MatchScores
from app.schemas.verification import VerificationQuestion, VerifyAnswerItem

logger = get_logger(__name__)


class ExtractedTrait(BaseModel):
    kind: str = Field(min_length=1, max_length=40)
    description: str = Field(min_length=1, max_length=300)


class ItemAnalysisResult(BaseModel):
    category: ItemCategory
    attributes: ItemAttributes
    public_summary: str = Field(min_length=1, max_length=400)
    alt_text: str = Field(min_length=1)
    private_vault_traits: list[ExtractedTrait] = Field(default_factory=list)

    @field_validator("alt_text")
    @classmethod
    def _truncate_alt_text(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) <= 140:
            return cleaned
        return cleaned[:137].rstrip() + "..."


class MatchExplanationResult(BaseModel):
    rationale: str = Field(min_length=1, max_length=400)


class QuestionItemOutput(BaseModel):
    prompt: str = Field(min_length=5, max_length=250)


class QuestionListResult(BaseModel):
    questions: list[QuestionItemOutput] = Field(min_length=3, max_length=3)


class GradingResult(BaseModel):
    score: int = Field(ge=0, le=100)
    reason: str = Field(min_length=1, max_length=300)


class AIClient(Protocol):
    """Protocol implemented by GeminiAIClient and FakeAIClient."""

    async def analyze_item(
        self,
        *,
        item_type: ItemType,
        title: str,
        description: str,
        user_category: ItemCategory,
        image_bytes: bytes | None,
        image_mime_type: str | None,
    ) -> ItemAnalysisResult: ...

    async def embed(self, text: str) -> list[float]: ...

    async def explain_match(
        self,
        *,
        lost_summary: str,
        found_summary: str,
        scores: MatchScores,
    ) -> str: ...

    async def generate_questions(
        self,
        *,
        item_summary: str,
        traits: list[PrivateVaultTrait],
    ) -> list[VerificationQuestion]: ...

    async def grade_answers(
        self,
        *,
        item_summary: str,
        traits: list[PrivateVaultTrait],
        questions: list[VerificationQuestion],
        answers: list[VerifyAnswerItem],
    ) -> GradingResult: ...


async def run_with_timeout_and_retry[T](
    operation: Callable[[], Awaitable[T]],
    *,
    timeout_seconds: float = 15.0,
    retries: int = 1,
) -> T:
    """Execute an async AI operation with per-attempt timeout and bounded retries."""
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return await asyncio.wait_for(operation(), timeout=timeout_seconds)
        except Exception as exc:
            last_exc = exc
            logger.warning(
                "AI operation attempt failed",
                extra={"attempt": attempt + 1, "error_class": type(exc).__name__},
            )
    assert last_exc is not None
    raise last_exc


async def call_ai_with_fallback[T](
    primary: Callable[[], Awaitable[T]],
    fallback: Callable[[], Awaitable[T]],
    *,
    action_name: str,
) -> tuple[T, AgentActionStatus, int]:
    """Run primary AI call and fall back deterministically if it raises."""
    start = time.perf_counter()
    try:
        result = await primary()
        latency_ms = max(0, round((time.perf_counter() - start) * 1000))
        return result, AgentActionStatus.SUCCESS, latency_ms
    except Exception as exc:
        logger.warning(
            "Falling back to deterministic AI logic",
            extra={"action": action_name, "error_class": type(exc).__name__},
        )
        result = await fallback()
        latency_ms = max(0, round((time.perf_counter() - start) * 1000))
        return result, AgentActionStatus.FALLBACK, latency_ms
