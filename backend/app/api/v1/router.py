"""Version 1 API router aggregation."""

from fastapi import APIRouter

from app.api.v1 import demo, items, matches, notifications

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(items.router)
api_v1_router.include_router(matches.router)
api_v1_router.include_router(notifications.router)
api_v1_router.include_router(demo.router)
