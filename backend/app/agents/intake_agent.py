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
    GeoPoint,
    ItemCategory,
    ItemStatus,
    ItemType,
    NotificationType,
)
from app.schemas.item import InternalItem, ItemCreateRequest, PrivateVaultTrait
from app.schemas.match import MatchResponse
from app.schemas.notification import NotificationRecord
from app.services.geo import GeoService
from app.services.image_guard import SanitizedImage, sanitize_image_async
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

    def _redact_form_text(self, form: ItemCreateRequest) -> tuple[str, str, str | None, int]:
        clean_title, count_title = redact_pii(form.title)
        clean_desc, count_desc = redact_pii(form.description)
        clean_note: str | None = None
        count_note = 0
        if form.private_note:
            clean_note, count_note = redact_pii(form.private_note)
        return clean_title, clean_desc, clean_note, count_title + count_desc + count_note

    async def _geocode_and_analyze(
        self,
        form: ItemCreateRequest,
        *,
        clean_title: str,
        clean_desc: str,
        sanitized_image: SanitizedImage | None,
    ) -> tuple[GeoPoint, ItemAnalysisResult, AgentActionStatus]:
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
        return geo_point, analysis, analyze_status

    def _build_vault_traits(
        self,
        form: ItemCreateRequest,
        analysis: ItemAnalysisResult,
        clean_note: str | None,
    ) -> list[PrivateVaultTrait]:
        if form.type != ItemType.FOUND:
            return []
        traits = [
            PrivateVaultTrait(
                trait_id=str(uuid.uuid4()),
                kind=trait.kind,
                description=trait.description,
            )
            for trait in analysis.private_vault_traits
        ]
        if clean_note:
            traits.append(
                PrivateVaultTrait(
                    trait_id=str(uuid.uuid4()),
                    kind="FINDER_NOTE",
                    description=clean_note,
                )
            )
        return traits

    async def _embed_item(
        self,
        category: ItemCategory,
        analysis: ItemAnalysisResult,
        clean_desc: str,
    ) -> tuple[list[float], AgentActionStatus]:
        attr_parts = [
            analysis.attributes.primary_color,
            analysis.attributes.brand or "",
            analysis.attributes.material or "",
        ]
        embedding_text = (
            f"{category.value} {' '.join(p for p in attr_parts if p)} "
            f"{analysis.public_summary} {clean_desc}"
        )
        embedding, embed_status, _ = await call_ai_with_fallback(
            lambda: self._ai.embed(embedding_text),
            lambda: self._fallback_ai.embed(embedding_text),
            action_name="embed_item",
        )
        return embedding, embed_status

    async def _persist_indexed_item(
        self,
        item: InternalItem,
        sanitized_image: SanitizedImage | None,
        *,
        overall_status: AgentActionStatus,
        total_start: float,
    ) -> None:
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
                created_at=item.created_at,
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
                    f"(PII redacted: {item.pii_redacted_count})."
                ),
                created_at=item.created_at,
            )
        )

    def _build_internal_item(
        self,
        form: ItemCreateRequest,
        *,
        clean_title: str,
        clean_desc: str,
        analysis: ItemAnalysisResult,
        category: ItemCategory,
        vault_traits: list[PrivateVaultTrait],
        pii_redacted_count: int,
        sanitized_image: SanitizedImage | None,
        geo_point: GeoPoint,
        embedding: list[float],
    ) -> InternalItem:
        return InternalItem(
            id=str(uuid.uuid4()),
            type=form.type,
            reporter_id=form.reporter_id,
            title=clean_title,
            description=clean_desc,
            public_summary=analysis.public_summary,
            category=category,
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
            created_at=datetime.now(UTC),
        )

    async def run(
        self,
        form: ItemCreateRequest,
        *,
        image_bytes: bytes | None = None,
    ) -> tuple[InternalItem, list[MatchResponse]]:
        total_start = time.perf_counter()
        clean_title, clean_desc, clean_note, pii_redacted_count = self._redact_form_text(form)
        sanitized_image = (
            await sanitize_image_async(image_bytes) if image_bytes is not None else None
        )

        geo_point, analysis, analyze_status = await self._geocode_and_analyze(
            form,
            clean_title=clean_title,
            clean_desc=clean_desc,
            sanitized_image=sanitized_image,
        )
        final_category = analysis.category if form.category == ItemCategory.OTHER else form.category
        vault_traits = self._build_vault_traits(form, analysis, clean_note)
        embedding, embed_status = await self._embed_item(final_category, analysis, clean_desc)
        overall_status = (
            AgentActionStatus.FALLBACK
            if AgentActionStatus.FALLBACK in {analyze_status, embed_status}
            else AgentActionStatus.SUCCESS
        )
        item = self._build_internal_item(
            form,
            clean_title=clean_title,
            clean_desc=clean_desc,
            analysis=analysis,
            category=final_category,
            vault_traits=vault_traits,
            pii_redacted_count=pii_redacted_count,
            sanitized_image=sanitized_image,
            geo_point=geo_point,
            embedding=embedding,
        )
        await self._persist_indexed_item(
            item, sanitized_image, overall_status=overall_status, total_start=total_start
        )
        matches = await self._matcher.run(item)
        latest_item = await self._repo.get_item(item.id) or item
        return latest_item, matches
