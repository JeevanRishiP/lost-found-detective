"""Unit tests for Item and Match state machines."""

import pytest

from app.core.errors import InvalidTransitionError
from app.schemas.common import ItemStatus, MatchStatus
from app.services.state_machine import transition_item_status, transition_match_status


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (ItemStatus.OPEN, ItemStatus.MATCHED),
        (ItemStatus.MATCHED, ItemStatus.VERIFIED),
        (ItemStatus.MATCHED, ItemStatus.OPEN),
        (ItemStatus.VERIFIED, ItemStatus.RECOVERED),
    ],
)
def test_valid_item_transitions(current: ItemStatus, target: ItemStatus) -> None:
    assert transition_item_status(current, target) == target


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (ItemStatus.OPEN, ItemStatus.VERIFIED),
        (ItemStatus.OPEN, ItemStatus.RECOVERED),
        (ItemStatus.OPEN, ItemStatus.OPEN),
        (ItemStatus.MATCHED, ItemStatus.RECOVERED),
        (ItemStatus.VERIFIED, ItemStatus.OPEN),
        (ItemStatus.RECOVERED, ItemStatus.OPEN),
        (ItemStatus.RECOVERED, ItemStatus.MATCHED),
    ],
)
def test_invalid_item_transitions_raise_409(current: ItemStatus, target: ItemStatus) -> None:
    with pytest.raises(InvalidTransitionError) as exc_info:
        transition_item_status(current, target)
    assert exc_info.value.status_code == 409


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (MatchStatus.PENDING, MatchStatus.VERIFYING),
        (MatchStatus.PENDING, MatchStatus.REJECTED),
        (MatchStatus.VERIFYING, MatchStatus.VERIFIED),
        (MatchStatus.VERIFYING, MatchStatus.REJECTED),
        (MatchStatus.VERIFIED, MatchStatus.HANDOVER_SCHEDULED),
        (MatchStatus.HANDOVER_SCHEDULED, MatchStatus.RECOVERED),
    ],
)
def test_valid_match_transitions(current: MatchStatus, target: MatchStatus) -> None:
    assert transition_match_status(current, target) == target


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (MatchStatus.PENDING, MatchStatus.VERIFIED),
        (MatchStatus.PENDING, MatchStatus.HANDOVER_SCHEDULED),
        (MatchStatus.PENDING, MatchStatus.RECOVERED),
        (MatchStatus.VERIFYING, MatchStatus.HANDOVER_SCHEDULED),
        (MatchStatus.VERIFIED, MatchStatus.RECOVERED),
        (MatchStatus.HANDOVER_SCHEDULED, MatchStatus.REJECTED),
        (MatchStatus.RECOVERED, MatchStatus.PENDING),
        (MatchStatus.REJECTED, MatchStatus.VERIFYING),
    ],
)
def test_invalid_match_transitions_raise_409(current: MatchStatus, target: MatchStatus) -> None:
    with pytest.raises(InvalidTransitionError) as exc_info:
        transition_match_status(current, target)
    assert exc_info.value.status_code == 409
