"""Unit tests for Stage 1 and Stage 2 pure matching engine."""

from datetime import timedelta

import pytest

from app.schemas.common import ItemCategory, ItemStatus, ItemType
from app.schemas.item import ItemAttributes
from app.services.matching import (
    attribute_similarity,
    build_aria_summary,
    cosine_similarity,
    find_top_matches,
    passes_stage1,
    score_pair,
)
from tests.conftest import make_item


def test_stage1_time_delta_boundaries(base_timestamp) -> None:
    lost = make_item(item_id="lost-1", item_type=ItemType.LOST, event_timestamp=base_timestamp)

    found_at_minus_2h = make_item(
        item_id="found-ok-early",
        item_type=ItemType.FOUND,
        event_timestamp=base_timestamp - timedelta(hours=2),
    )
    ok_early, _, delta_early = passes_stage1(lost, found_at_minus_2h)
    assert ok_early is True
    assert delta_early == pytest.approx(-2.0)

    found_too_early = make_item(
        item_id="found-too-early",
        item_type=ItemType.FOUND,
        event_timestamp=base_timestamp - timedelta(hours=2, minutes=1),
    )
    ok_fail_early, _, _ = passes_stage1(lost, found_too_early)
    assert ok_fail_early is False

    found_at_720h = make_item(
        item_id="found-ok-late",
        item_type=ItemType.FOUND,
        event_timestamp=base_timestamp + timedelta(hours=720),
    )
    ok_late, _, delta_late = passes_stage1(lost, found_at_720h)
    assert ok_late is True
    assert delta_late == pytest.approx(720.0)

    found_too_late = make_item(
        item_id="found-too-late",
        item_type=ItemType.FOUND,
        event_timestamp=base_timestamp + timedelta(hours=720, minutes=1),
    )
    ok_fail_late, _, _ = passes_stage1(lost, found_too_late)
    assert ok_fail_late is False


def test_stage1_distance_15km_boundary(base_timestamp) -> None:
    lost = make_item(
        item_id="lost-1",
        item_type=ItemType.LOST,
        lat=12.9718,
        lng=77.5946,
        event_timestamp=base_timestamp,
    )
    # ~14.5 km north (1 deg lat ~ 111.195 km -> 0.130 deg ~ 14.45 km)
    found_near = make_item(
        item_id="found-near",
        item_type=ItemType.FOUND,
        lat=12.9718 + 0.130,
        lng=77.5946,
        event_timestamp=base_timestamp,
    )
    ok_near, dist_near, _ = passes_stage1(lost, found_near)
    assert ok_near is True
    assert dist_near <= 15.0

    # ~16.7 km north (0.150 deg ~ 16.68 km)
    found_far = make_item(
        item_id="found-far",
        item_type=ItemType.FOUND,
        lat=12.9718 + 0.150,
        lng=77.5946,
        event_timestamp=base_timestamp,
    )
    ok_far, dist_far, _ = passes_stage1(lost, found_far)
    assert ok_far is False
    assert dist_far > 15.0


def test_stage1_category_other_and_status_filters(base_timestamp) -> None:
    lost = make_item(
        item_id="lost-1",
        item_type=ItemType.LOST,
        category=ItemCategory.OTHER,
        event_timestamp=base_timestamp,
    )
    found_bag = make_item(
        item_id="found-bag",
        item_type=ItemType.FOUND,
        category=ItemCategory.BAG,
        event_timestamp=base_timestamp,
    )
    assert passes_stage1(lost, found_bag)[0] is True

    found_recovered = make_item(
        item_id="found-rec",
        item_type=ItemType.FOUND,
        category=ItemCategory.BAG,
        status=ItemStatus.RECOVERED,
        event_timestamp=base_timestamp,
    )
    assert passes_stage1(lost, found_recovered)[0] is False

    same_type = make_item(
        item_id="lost-2",
        item_type=ItemType.LOST,
        category=ItemCategory.OTHER,
        event_timestamp=base_timestamp,
    )
    assert passes_stage1(lost, same_type)[0] is False

    recovered_lost = make_item(
        item_id="lost-rec",
        item_type=ItemType.LOST,
        category=ItemCategory.BAG,
        status=ItemStatus.RECOVERED,
        event_timestamp=base_timestamp,
    )
    assert passes_stage1(recovered_lost, found_bag)[0] is False

    elec_lost = make_item(
        item_id="lost-elec",
        item_type=ItemType.LOST,
        category=ItemCategory.ELECTRONICS,
        event_timestamp=base_timestamp,
    )
    assert passes_stage1(elec_lost, found_bag)[0] is False


def test_stage2_score_math_and_attribute_renormalization(base_timestamp) -> None:
    assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == pytest.approx(0.0)
    assert cosine_similarity([], [1.0]) == pytest.approx(0.0)
    assert cosine_similarity([0.0, 0.0], [1.0, 0.0]) == pytest.approx(0.0)
    assert cosine_similarity([1.0, 0.0], [0.0, 0.0]) == pytest.approx(0.0)
    with pytest.raises(ValueError, match="equal length"):
        cosine_similarity([1.0, 0.0], [1.0, 0.0, 0.0])

    # Color matches (0.45) and brand mismatches (0.35) -> 0.45 / 0.80 = 0.5625
    attr_partial = attribute_similarity(
        ItemAttributes(primary_color="Black", brand="Sony", material=None),
        ItemAttributes(primary_color="black", brand="Bose", material="leather"),
    )
    assert attr_partial == pytest.approx(0.45 / 0.80)

    # None present -> 0.5
    attr_none = attribute_similarity(
        ItemAttributes(primary_color="unknown", brand=None, material=None),
        ItemAttributes(primary_color="unknown", brand="Apple", material=None),
    )
    assert attr_none == pytest.approx(0.5)

    lost = make_item(
        item_id="l1",
        item_type=ItemType.LOST,
        event_timestamp=base_timestamp,
        embedding=[1.0, 0.0],
    )
    found = make_item(
        item_id="f1",
        item_type=ItemType.FOUND,
        event_timestamp=base_timestamp + timedelta(hours=84),
        embedding=[0.8, 0.6],
    )
    scores = score_pair(lost, found, distance_km=7.5, time_delta_hours=84.0)
    expected_total = round(0.55 * 0.8 + 0.20 * 1.0 + 0.15 * 0.5 + 0.10 * 0.5, 4)
    assert scores.total == pytest.approx(expected_total)
    assert "percent match" in build_aria_summary(scores)


def test_find_top_matches_threshold_and_top_3(base_timestamp) -> None:
    lost = make_item(
        item_id="lost-main",
        item_type=ItemType.LOST,
        event_timestamp=base_timestamp,
        embedding=[1.0, 0.0, 0.0],
    )
    candidates = [
        make_item(
            item_id=f"found-{idx}",
            item_type=ItemType.FOUND,
            event_timestamp=base_timestamp + timedelta(hours=idx),
            embedding=[1.0 - idx * 0.02, idx * 0.02, 0.0],
        )
        for idx in range(5)
    ]
    # Add one below threshold
    candidates.append(
        make_item(
            item_id="found-low",
            item_type=ItemType.FOUND,
            color="red",
            brand="Other",
            material="wood",
            event_timestamp=base_timestamp + timedelta(hours=168),
            embedding=[0.0, 1.0, 0.0],
        )
    )

    matches = find_top_matches(lost, candidates, threshold=0.70, limit=3)
    assert len(matches) == 3
    assert [m.candidate.id for m in matches] == ["found-0", "found-1", "found-2"]
    assert matches[0].scores.total >= matches[1].scores.total >= matches[2].scores.total
