"""Strict state machine transitions for Item and Match lifecycles."""

from app.core.errors import InvalidTransitionError
from app.schemas.common import ItemStatus, MatchStatus

ITEM_TRANSITIONS: dict[ItemStatus, frozenset[ItemStatus]] = {
    ItemStatus.OPEN: frozenset({ItemStatus.MATCHED}),
    ItemStatus.MATCHED: frozenset({ItemStatus.VERIFIED, ItemStatus.OPEN}),
    ItemStatus.VERIFIED: frozenset({ItemStatus.RECOVERED}),
    ItemStatus.RECOVERED: frozenset(),
}

MATCH_TRANSITIONS: dict[MatchStatus, frozenset[MatchStatus]] = {
    MatchStatus.PENDING: frozenset({MatchStatus.VERIFYING, MatchStatus.REJECTED}),
    MatchStatus.VERIFYING: frozenset({MatchStatus.VERIFIED, MatchStatus.REJECTED}),
    MatchStatus.VERIFIED: frozenset({MatchStatus.HANDOVER_SCHEDULED}),
    MatchStatus.HANDOVER_SCHEDULED: frozenset({MatchStatus.RECOVERED}),
    MatchStatus.RECOVERED: frozenset(),
    MatchStatus.REJECTED: frozenset(),
}


def transition_item_status(current: ItemStatus, target: ItemStatus) -> ItemStatus:
    """Validate and return the next ItemStatus or raise InvalidTransitionError (409)."""
    allowed = ITEM_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidTransitionError(
            f"Cannot transition Item status from {current.value} to {target.value}."
        )
    return target


def transition_match_status(current: MatchStatus, target: MatchStatus) -> MatchStatus:
    """Validate and return the next MatchStatus or raise InvalidTransitionError (409)."""
    allowed = MATCH_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidTransitionError(
            f"Cannot transition Match status from {current.value} to {target.value}."
        )
    return target
