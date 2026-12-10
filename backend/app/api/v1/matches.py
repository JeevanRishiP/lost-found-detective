"""Match verification, handover confirmation, and agent decision trace endpoints."""

from fastapi import APIRouter, Depends

from app.core.errors import NotFoundError
from app.dependencies import ContainerDep, enforce_rate_limit
from app.schemas.agent_event import AgentEventRecord, AgentTraceResponse
from app.schemas.handover import HandoverConfirmRequest, HandoverConfirmResponse
from app.schemas.verification import (
    VerifyStartRequest,
    VerifyStartResponse,
    VerifySubmitRequest,
    VerifySubmitResponse,
)

router = APIRouter(prefix="/matches", tags=["matches"])


@router.post(
    "/{match_id}/verify/start",
    response_model=VerifyStartResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
async def start_verification(
    match_id: str,
    body: VerifyStartRequest,
    container: ContainerDep,
) -> VerifyStartResponse:
    """Start ownership verification and generate 3 blind questions."""
    return await container.verifier_agent.start(
        match_id=match_id,
        claimant_id=body.claimant_id,
    )


@router.post(
    "/{match_id}/verify/submit",
    response_model=VerifySubmitResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
async def submit_verification(
    match_id: str,
    body: VerifySubmitRequest,
    container: ContainerDep,
) -> VerifySubmitResponse:
    """Grade ownership verification answers and schedule handover on pass."""
    return await container.verifier_agent.submit(
        match_id=match_id,
        claimant_id=body.claimant_id,
        answers=body.answers,
    )


@router.post(
    "/{match_id}/handover/confirm",
    response_model=HandoverConfirmResponse,
)
async def confirm_handover(
    match_id: str,
    body: HandoverConfirmRequest,
    container: ContainerDep,
) -> HandoverConfirmResponse:
    """Confirm physical return of a verified item with the Claimant's 6-digit PIN."""
    return await container.coordinator_agent.confirm_handover(
        match_id=match_id,
        finder_id=body.finder_id,
        pin=body.pin,
    )


@router.get("/{match_id}/trace", response_model=AgentTraceResponse)
async def get_match_trace(match_id: str, container: ContainerDep) -> AgentTraceResponse:
    """Return ordered immutable AgentEvents spanning Intake, Matcher, Verifier, Coordinator."""
    match = await container.repo.get_match(match_id)
    if match is None:
        raise NotFoundError(f"Match '{match_id}' not found.")

    match_events = await container.repo.list_agent_events_for_match(match.id)
    lost_events = await container.repo.list_agent_events_for_item(match.lost_item_id)
    found_events = await container.repo.list_agent_events_for_item(match.found_item_id)

    seen_ids: set[str] = set()
    combined: list[AgentEventRecord] = []
    for event in [*lost_events, *found_events, *match_events]:
        if event.match_id is not None and event.match_id != match.id:
            continue
        if event.id not in seen_ids:
            seen_ids.add(event.id)
            combined.append(event)

    combined.sort(key=lambda event: event.created_at)
    return AgentTraceResponse(
        match_id=match.id,
        match_status=match.status,
        events=combined,
    )
