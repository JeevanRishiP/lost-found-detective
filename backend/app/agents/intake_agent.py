"""IntakeAgent: PII redaction, image sanitization, geocoding, AI analysis, embedding."""

import asyncio
import time
import uuid
from datetime import UTC, datetime

from app.agents.base import AIClient, ItemAnalysisResult, call_ai_with_fallback
from app.agents.fake_client import FakeAIClient
from app.agents.matcher_agent import MatcherAgent
from app.core.security import redact_pii
from app.repositories.base import Repository
from app.schemas.agent_event import AgentEventRecord
from app.schemas.common import (
    AgentActionStatus,
    AgentName,
    ItemCategory,
    ItemStatus,
    ItemType,
    NotificationType,
)
from app.schemas.item import InternalItem, ItemCreateRequest, PrivateVaultTrait
from app.schemas.match import MatchResponse
from app.schemas.notification import NotificationRecord
from app.services.geo import GeoService
from app.services.image_guard import sanitize_image
from app.services.storage import StorageService


class IntakeAgent:
    """Indexes incoming LOST/FOUND reports and runs MatcherAgent inline."""

    def __init__(
        self,
        *,
        repo: Repository,
        storage: StorageService,
        geo: GeoService,
        ai_client: AIClient,
        matcher_agent: MatcherAgent,
    ) -> None:
        self._repo = repo
        self._storage = storage
        self._geo = geo
        self._ai = ai_client
        self._fallback_ai = FakeAIClient()
        self._matcher = matcher_agent

    async def run(
        self,
        form: ItemCreateRequest,
        *,
        image_bytes: bytes | None = None,
    ) -> tuple[InternalItem, list[MatchResponse]]:
        total_start = time.perf_counter()

        clean_title, count_title = redact_pii(form.title)
        clean_desc, count_desc = redact_pii(form.description)
        clean_note: str | None = None
        count_note = 0
        if form.private_note:
            clean_note, count_note = redact_pii(form.private_note)
        pii_redacted_count = count_title + count_desc + count_note

        sanitized_image = sanitize_image(image_bytes) if image_bytes is not None else None
        sanitized_bytes = sanitized_image.data if sanitized_image else None
        sanitized_mime = sanitized_image.content_type if sanitized_image else None

        async def _analyze_with_fallback() -> tuple[ItemAnalysisResult, AgentActionStatus, int]:
            return await call_ai_with_fallback(
                lambda: self._ai.analyze_item(
                    item_type=form.type,
                    title=clean_title,
                    description=clean_desc,
                    user_category=form.category,
                    image_bytes=sanitized_bytes,
                    image_mime_type=sanitized_mime,
                ),
                lambda: self._fallback_ai.analyze_item(
                    item_type=form.type,
                    title=clean_title,
                    description=clean_desc,
                    user_category=form.category,
                    image_bytes=sanitized_bytes,
                    image_mime_type=sanitized_mime,
                ),
                action_name="analyze_item",
            )

        geo_point, (analysis, analyze_status, _) = await asyncio.gather(
            self._geo.geocode(form.location_label),
            _analyze_with_fallback(),
        )

        final_category = analysis.category if form.category == ItemCategory.OTHER else form.category

        vault_traits: list[PrivateVaultTrait] = []
        if form.type == ItemType.FOUND:
            for trait in analysis.private_vault_traits:
                vault_traits.append(
                    PrivateVaultTrait(
                        trait_id=str(uuid.uuid4()),
                        kind=trait.kind,
                        description=trait.description,
                    )
                )
            if clean_note:
                vault_traits.append(
                    PrivateVaultTrait(
                        trait_id=str(uuid.uuid4()),
                        kind="FINDER_NOTE",
                        description=clean_note,
                    )
                )

        attr_parts = [
            analysis.attributes.primary_color,
            analysis.attributes.brand or "",
            analysis.attributes.material or "",
        ]
        embedding_text = (
            f"{final_category.value} {' '.join(p for p in attr_parts if p)} "
            f"{analysis.public_summary} {clean_desc}"
        )
        embedding, embed_status, _ = await call_ai_with_fallback(
            lambda: self._ai.embed(embedding_text),
            lambda: self._fallback_ai.embed(embedding_text),
            action_name="embed_item",
        )

        overall_status = (
            AgentActionStatus.FALLBACK
            if AgentActionStatus.FALLBACK in {analyze_status, embed_status}
            else AgentActionStatus.SUCCESS
        )

        now = datetime.now(UTC)
        item = InternalItem(
            id=str(uuid.uuid4()),
            type=form.type,
            reporter_id=form.reporter_id,
            title=clean_title,
            description=clean_desc,
            public_summary=analysis.public_summary,
            category=final_category,
            attributes=analysis.attributes,
            alt_text=analysis.alt_text[:140],
            pii_redacted_count=pii_redacted_count,
            private_vault_traits=vault_traits,
            image_key=sanitized_image.key if sanitized_image else None,
            location_label=form.location_label,
            geo=geo_point,
            event_timestamp=form.event_timestamp,
            embedding=embedding,
            status=ItemStatus.OPEN,
            created_at=now,
        )

        if sanitized_image is not None:
            await self._storage.put_bytes(
                sanitized_image.key,
                sanitized_image.data,
                content_type=sanitized_image.content_type,
            )

        await self._repo.save_item(item)
        await self._repo.save_notification(
            NotificationRecord(
                id=str(uuid.uuid4()),
                user_id=item.reporter_id,
                type=NotificationType.ITEM_INDEXED,
                title="Item indexed",
                message=(
                    f"Your {item.type.value.lower()} item '{item.title}' has been indexed "
                    f"under {item.category.value}."
                ),
                item_id=item.id,
                match_id=None,
                read=False,
                created_at=now,
            )
        )

        latency_ms = max(0, round((time.perf_counter() - total_start) * 1000))
        await self._repo.save_agent_event(
            AgentEventRecord(
                id=str(uuid.uuid4()),
                match_id=None,
                item_id=item.id,
                agent=AgentName.INTAKE,
                action="index_item",
                status=overall_status,
                latency_ms=latency_ms,
                summary=(
                    f"Indexed {item.type.value} item in {item.category.value} "
                    f"(PII redacted: {pii_redacted_count})."
                ),
                created_at=now,
            )
        )

        matches = await self._matcher.run(item)
        latest_item = await self._repo.get_item(item.id) or item
        return latest_item, matches
