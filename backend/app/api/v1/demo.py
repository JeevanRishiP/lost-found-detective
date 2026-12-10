"""Idempotent demo data seed endpoint."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.dependencies import ContainerDep, enforce_rate_limit
from app.schemas.common import ItemCategory, ItemType
from app.schemas.item import ItemCreateRequest, PublicItemResponse
from app.schemas.match import MatchResponse

router = APIRouter(prefix="/demo", tags=["demo"])


class DemoSeedResponse(BaseModel):
    seeded: bool
    message: str
    items: list[PublicItemResponse]
    matches: list[MatchResponse]
    demo_users: dict[str, str]


@router.post(
    "/seed",
    response_model=DemoSeedResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
async def seed_demo_data(container: ContainerDep) -> DemoSeedResponse:
    """Create 4 text-only demo items (2 FOUND, 2 LOST) that auto-match idempotently."""
    existing_finder, _ = await container.repo.list_items(reporter_id="demo-finder", limit=5)
    existing_claimant, _ = await container.repo.list_items(reporter_id="demo-claimant", limit=5)
    if existing_finder or existing_claimant:
        existing_items = [*existing_finder, *existing_claimant]
        existing_matches: list[MatchResponse] = []
        seen_match_ids: set[str] = set()
        for item in existing_items:
            for match in await container.repo.list_matches_for_item(item.id):
                if match.id in seen_match_ids:
                    continue
                seen_match_ids.add(match.id)
                lost = await container.repo.get_item(match.lost_item_id)
                found = await container.repo.get_item(match.found_item_id)
                if lost and found:
                    existing_matches.append(
                        MatchResponse(
                            id=match.id,
                            lost_item_id=match.lost_item_id,
                            found_item_id=match.found_item_id,
                            lost_reporter_id=lost.reporter_id,
                            found_reporter_id=found.reporter_id,
                            lost_title=lost.title,
                            found_title=found.title,
                            scores=match.scores,
                            rationale=match.rationale,
                            aria_summary=match.aria_summary,
                            status=match.status,
                            created_at=match.created_at,
                        )
                    )
        return DemoSeedResponse(
            seeded=False,
            message="Demo items already loaded.",
            items=[PublicItemResponse.from_internal(item) for item in existing_items],
            matches=existing_matches,
            demo_users={"claimant": "demo-claimant", "finder": "demo-finder"},
        )

    now = datetime.now(UTC)
    specs = [
        ItemCreateRequest(
            type=ItemType.FOUND,
            reporter_id="demo-finder",
            title="Black Sony WH-1000XM5 Headphones",
            description=(
                "Found matte black Sony WH-1000XM5 wireless headphones in a gray fabric "
                "case on a desk in Main Library second floor."
            ),
            category=ItemCategory.ELECTRONICS,
            location_label="Main Library",
            event_timestamp=now - timedelta(hours=1),
            private_note="Yellow smiley sticker inside the lid and initials A.C. on zipper tag",
            consent=True,
        ),
        ItemCreateRequest(
            type=ItemType.FOUND,
            reporter_id="demo-finder",
            title="Brown Bellroy Leather Wallet",
            description=(
                "Found a slim brown Bellroy leather wallet near the Student Union coffee "
                "counter during morning break."
            ),
            category=ItemCategory.WALLET_ID,
            location_label="Student Union",
            event_timestamp=now - timedelta(minutes=30),
            private_note="Green campus library card and a folded metro pass in the inner slot",
            consent=True,
        ),
        ItemCreateRequest(
            type=ItemType.LOST,
            reporter_id="demo-claimant",
            title="Lost Black Sony WH-1000XM5 Headphones",
            description=(
                "Left my matte black Sony WH-1000XM5 wireless headphones in their gray case "
                "at a Main Library second floor desk."
            ),
            category=ItemCategory.ELECTRONICS,
            location_label="Main Library",
            event_timestamp=now - timedelta(hours=2),
            consent=True,
        ),
        ItemCreateRequest(
            type=ItemType.LOST,
            reporter_id="demo-claimant",
            title="Missing Brown Bellroy Leather Wallet",
            description=(
                "Misplaced my slim brown Bellroy leather wallet near the Student Union "
                "coffee counter."
            ),
            category=ItemCategory.WALLET_ID,
            location_label="Student Union",
            event_timestamp=now - timedelta(minutes=90),
            consent=True,
        ),
    ]

    created_ids: list[str] = []
    created_matches: list[MatchResponse] = []
    for req in specs:
        item, matches = await container.intake_agent.run(req)
        created_ids.append(item.id)
        created_matches.extend(matches)

    created_items: list[PublicItemResponse] = []
    for item_id in created_ids:
        latest = await container.repo.get_item(item_id)
        if latest is not None:
            created_items.append(PublicItemResponse.from_internal(latest))

    return DemoSeedResponse(
        seeded=True,
        message="Loaded 4 demo items with automatic matches.",
        items=created_items,
        matches=created_matches,
        demo_users={"claimant": "demo-claimant", "finder": "demo-finder"},
    )
