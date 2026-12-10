"""Item reporting, listing, retrieval, image streaming, and match discovery endpoints."""

import io
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from app.agents.matcher_agent import to_match_response
from app.core.errors import AppError, NotFoundError
from app.dependencies import ContainerDep, enforce_rate_limit
from app.schemas.common import ItemCategory, ItemStatus, ItemType, PaginationMeta
from app.schemas.item import (
    ItemCreateRequest,
    ItemListResponse,
    PublicItemResponse,
)
from app.schemas.match import ItemCreateResponse, MatchResponse
from app.services.image_guard import MAX_IMAGE_BYTES

router = APIRouter(prefix="/items", tags=["items"])


@router.post(
    "",
    response_model=ItemCreateResponse,
    status_code=201,
    dependencies=[Depends(enforce_rate_limit)],
)
async def create_item(
    container: ContainerDep,
    type: Annotated[ItemType, Form()],
    reporter_id: Annotated[str, Form()],
    title: Annotated[str, Form()],
    description: Annotated[str, Form()],
    location_label: Annotated[str, Form()],
    event_timestamp: Annotated[datetime, Form()],
    category: Annotated[ItemCategory, Form()] = ItemCategory.OTHER,
    private_note: Annotated[str | None, Form()] = None,
    image: Annotated[UploadFile | None, File()] = None,
) -> ItemCreateResponse:
    """Report a LOST or FOUND item and run IntakeAgent + MatcherAgent inline."""
    try:
        form_req = ItemCreateRequest(
            type=type,
            reporter_id=reporter_id,
            title=title,
            description=description,
            category=category,
            location_label=location_label,
            event_timestamp=event_timestamp,
            private_note=private_note,
        )
    except ValidationError as exc:
        field_errors = [
            {
                "field": ".".join(str(part) for part in err.get("loc", ())) or "request",
                "message": str(err.get("msg", "Invalid value")),
            }
            for err in exc.errors()
        ]
        raise AppError(
            status_code=422,
            title="Validation Error",
            detail="One or more item fields failed validation.",
            error_type="https://httpstatuses.io/422",
            field_errors=field_errors,
        ) from exc

    image_bytes: bytes | None = None
    if image is not None:
        raw = await image.read(MAX_IMAGE_BYTES + 1)
        if not (image.filename == "" and len(raw) == 0):
            image_bytes = raw

    item, matches = await container.intake_agent.run(form_req, image_bytes=image_bytes)
    return ItemCreateResponse(
        item=PublicItemResponse.from_internal(item),
        matches=matches,
    )


@router.get("", response_model=ItemListResponse)
async def list_items(
    container: ContainerDep,
    type: ItemType | None = None,
    category: ItemCategory | None = None,
    status: ItemStatus | None = None,
    reporter_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ItemListResponse:
    """List public items with optional filters and pagination."""
    items, total = await container.repo.list_items(
        item_type=type,
        category=category,
        status=status,
        reporter_id=reporter_id,
        limit=limit,
        offset=offset,
    )
    return ItemListResponse(
        items=[PublicItemResponse.from_internal(item) for item in items],
        meta=PaginationMeta(total=total, limit=limit, offset=offset),
    )


@router.get("/{item_id}", response_model=PublicItemResponse)
async def get_item(item_id: str, container: ContainerDep) -> PublicItemResponse:
    """Get public details for a single item."""
    item = await container.repo.get_item(item_id)
    if item is None:
        raise NotFoundError(f"Item '{item_id}' not found.")
    return PublicItemResponse.from_internal(item)


@router.get("/{item_id}/image")
async def get_item_image(item_id: str, container: ContainerDep) -> StreamingResponse:
    """Stream the sanitized WEBP image directly through FastAPI without signed URLs."""
    item = await container.repo.get_item(item_id)
    if item is None or item.image_key is None:
        raise NotFoundError(f"Image for item '{item_id}' not found.")
    data = await container.storage.get_bytes(item.image_key)
    if data is None:
        raise NotFoundError(f"Image for item '{item_id}' not found.")
    return StreamingResponse(
        io.BytesIO(data),
        media_type="image/webp",
        headers={"Content-Length": str(len(data))},
    )


@router.get("/{item_id}/matches", response_model=list[MatchResponse])
async def get_item_matches(item_id: str, container: ContainerDep) -> list[MatchResponse]:
    """Return candidate matches for an item."""
    item = await container.repo.get_item(item_id)
    if item is None:
        raise NotFoundError(f"Item '{item_id}' not found.")

    matches = await container.repo.list_matches_for_item(item_id)
    responses: list[MatchResponse] = []
    for match in matches:
        lost_item = await container.repo.get_item(match.lost_item_id)
        found_item = await container.repo.get_item(match.found_item_id)
        if lost_item is None or found_item is None:
            continue
        responses.append(to_match_response(match, lost_item=lost_item, found_item=found_item))
    return responses
