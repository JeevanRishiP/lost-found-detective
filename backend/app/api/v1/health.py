"""Liveness and readiness endpoints."""

from fastapi import APIRouter

from app.core.errors import ServiceUnavailableError
from app.dependencies import ContainerDep

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check(container: ContainerDep) -> dict[str, object]:
    """Return service status, version, and active adapter names."""
    return {
        "status": "ok",
        "version": container.settings.APP_VERSION,
        "adapters": container.adapters,
    }


@router.get("/ready")
async def readiness_check(container: ContainerDep) -> dict[str, object]:
    """Verify repository readiness (200 when ready, 503 otherwise)."""
    is_ready = await container.repo.ping()
    if not is_ready:
        raise ServiceUnavailableError("Persistence adapter is not ready.")
    return {
        "status": "ready",
        "adapters": container.adapters,
    }
