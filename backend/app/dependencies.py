"""Adapter selection and FastAPI dependency injection."""

from dataclasses import dataclass
from typing import Annotated

import httpx
from fastapi import Depends, Request

from app.agents.base import AIClient
from app.agents.coordinator_agent import CoordinatorAgent
from app.agents.fake_client import FakeAIClient
from app.agents.gemini_client import GeminiAIClient
from app.agents.intake_agent import IntakeAgent
from app.agents.matcher_agent import MatcherAgent
from app.agents.verifier_agent import VerifierAgent
from app.core.config import Settings
from app.core.logging import get_logger
from app.core.security import SlidingWindowRateLimiter
from app.repositories.base import Repository
from app.repositories.firestore_repo import FirestoreRepository
from app.repositories.memory_repo import InMemoryRepository
from app.services.geo import FallbackGeoService, GeoService, GoogleMapsGeoService
from app.services.storage import GCSStorageService, LocalStorageService, StorageService

logger = get_logger(__name__)


@dataclass(slots=True)
class AppContainer:
    """Holds application adapters, agents, and shared HTTP client."""

    settings: Settings
    repo: Repository
    storage: StorageService
    geo: GeoService
    ai_client: AIClient
    http_client: httpx.AsyncClient
    rate_limiter: SlidingWindowRateLimiter
    intake_agent: IntakeAgent
    matcher_agent: MatcherAgent
    verifier_agent: VerifierAgent
    coordinator_agent: CoordinatorAgent
    adapters: dict[str, str]


def build_container(settings: Settings) -> AppContainer:
    """Instantiate production or local/test adapters based on Settings."""
    http_client = httpx.AsyncClient(timeout=10.0)

    if settings.USE_FIRESTORE and settings.GCP_PROJECT_ID.strip():
        repo: Repository = FirestoreRepository(project_id=settings.GCP_PROJECT_ID.strip())
        repo_name = "FirestoreRepository"
    else:
        repo = InMemoryRepository()
        repo_name = "InMemoryRepository"

    if settings.GCS_BUCKET_NAME.strip():
        storage: StorageService = GCSStorageService(bucket_name=settings.GCS_BUCKET_NAME.strip())
        storage_name = "GCSStorageService"
    else:
        storage = LocalStorageService(settings.LOCAL_STORAGE_DIR)
        storage_name = "LocalStorageService"

    if settings.GOOGLE_MAPS_API_KEY.strip():
        geo: GeoService = GoogleMapsGeoService(
            api_key=settings.GOOGLE_MAPS_API_KEY.strip(),
            http_client=http_client,
        )
        geo_name = "GoogleMapsGeoService"
    else:
        geo = FallbackGeoService()
        geo_name = "FallbackGeoService"

    if settings.GEMINI_API_KEY.strip():
        ai_client: AIClient = GeminiAIClient(
            api_key=settings.GEMINI_API_KEY.strip(),
            model=settings.GEMINI_MODEL,
            embedding_model=settings.GEMINI_EMBEDDING_MODEL,
            timeout_seconds=settings.AI_TIMEOUT_SECONDS,
        )
        ai_name = "GeminiAIClient"
    else:
        logger.warning("GEMINI_API_KEY is empty; using deterministic FakeAIClient.")
        ai_client = FakeAIClient()
        ai_name = "FakeAIClient"

    rate_limiter = SlidingWindowRateLimiter(
        limit_per_minute=settings.RATE_LIMIT_PER_MINUTE,
        enabled=settings.RATE_LIMIT_ENABLED,
    )

    matcher_agent = MatcherAgent(
        repo=repo,
        ai_client=ai_client,
        match_threshold=settings.MATCH_THRESHOLD,
    )
    intake_agent = IntakeAgent(
        repo=repo,
        storage=storage,
        geo=geo,
        ai_client=ai_client,
        matcher_agent=matcher_agent,
    )
    coordinator_agent = CoordinatorAgent(repo=repo, geo=geo, settings=settings)
    verifier_agent = VerifierAgent(
        repo=repo,
        ai_client=ai_client,
        coordinator_agent=coordinator_agent,
    )

    adapters = {
        "repository": repo_name,
        "storage": storage_name,
        "geo": geo_name,
        "ai": ai_name,
    }
    return AppContainer(
        settings=settings,
        repo=repo,
        storage=storage,
        geo=geo,
        ai_client=ai_client,
        http_client=http_client,
        rate_limiter=rate_limiter,
        intake_agent=intake_agent,
        matcher_agent=matcher_agent,
        verifier_agent=verifier_agent,
        coordinator_agent=coordinator_agent,
        adapters=adapters,
    )


def get_container(request: Request) -> AppContainer:
    """Retrieve initialized AppContainer from FastAPI app state."""
    return request.app.state.container


ContainerDep = Annotated[AppContainer, Depends(get_container)]


def enforce_rate_limit(request: Request, container: ContainerDep) -> None:
    """Enforce per-IP sliding-window rate limit on write-heavy endpoints."""
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    client_ip = forwarded or (request.client.host if request.client else "unknown")
    container.rate_limiter.check(client_ip)
