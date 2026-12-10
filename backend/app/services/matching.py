"""Pure matching engine (Stage 1 deterministic filtering + Stage 2 scoring)."""

import math
from dataclasses import dataclass

from app.schemas.common import ItemCategory, ItemStatus, ItemType
from app.schemas.item import InternalItem, ItemAttributes
from app.schemas.match import MatchScores
from app.services.geo import haversine_km

MIN_TIME_DELTA_HOURS = -2.0
MAX_TIME_DELTA_HOURS = 720.0
MAX_DISTANCE_KM = 15.0
MAX_TIME_SCORE_HOURS = 168.0
TOP_MATCH_LIMIT = 3

_ATTR_WEIGHTS: dict[str, float] = {
    "primary_color": 0.45,
    "brand": 0.35,
    "material": 0.20,
}


@dataclass(frozen=True, slots=True)
class CandidateMatch:
    candidate: InternalItem
    scores: MatchScores


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity clamped to [0.0, 1.0]."""
    if not vec_a or not vec_b:
        return 0.0
    if len(vec_a) != len(vec_b):
        raise ValueError("Vectors must have equal length.")
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return _clamp01(dot / (norm_a * norm_b))


def _present_attr_value(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    if not cleaned or cleaned == "unknown":
        return None
    return cleaned


def attribute_similarity(a: ItemAttributes, b: ItemAttributes) -> float:
    """Compute weighted case-insensitive equality over attributes present on both items."""
    present_weights = 0.0
    matched_weights = 0.0

    for field_name, weight in _ATTR_WEIGHTS.items():
        val_a = _present_attr_value(getattr(a, field_name))
        val_b = _present_attr_value(getattr(b, field_name))
        if val_a is not None and val_b is not None:
            present_weights += weight
            if val_a == val_b:
                matched_weights += weight

    if present_weights == 0.0:
        return 0.5
    return _clamp01(matched_weights / present_weights)


def _time_delta_hours(item_a: InternalItem, item_b: InternalItem) -> float:
    if item_a.type == ItemType.LOST and item_b.type == ItemType.FOUND:
        lost_item, found_item = item_a, item_b
    elif item_a.type == ItemType.FOUND and item_b.type == ItemType.LOST:
        lost_item, found_item = item_b, item_a
    else:
        raise ValueError("Items must have opposite types (LOST and FOUND).")
    return (found_item.event_timestamp - lost_item.event_timestamp).total_seconds() / 3600.0


def passes_stage1(source: InternalItem, candidate: InternalItem) -> tuple[bool, float, float]:
    """Run deterministic Stage 1 filter; returns (passed, distance_km, time_delta_hours)."""
    if source.id == candidate.id:
        return False, 0.0, 0.0
    if source.type == candidate.type:
        return False, 0.0, 0.0
    if candidate.status not in {ItemStatus.OPEN, ItemStatus.MATCHED}:
        return False, 0.0, 0.0
    if source.status not in {ItemStatus.OPEN, ItemStatus.MATCHED}:
        return False, 0.0, 0.0
    if (
        source.category != ItemCategory.OTHER
        and candidate.category != ItemCategory.OTHER
        and source.category != candidate.category
    ):
        return False, 0.0, 0.0

    delta_hours = _time_delta_hours(source, candidate)
    if not (MIN_TIME_DELTA_HOURS <= delta_hours <= MAX_TIME_DELTA_HOURS):
        return False, 0.0, delta_hours

    distance_km = haversine_km(source.geo, candidate.geo)
    if distance_km > MAX_DISTANCE_KM:
        return False, distance_km, delta_hours

    return True, distance_km, delta_hours


def score_pair(
    source: InternalItem,
    candidate: InternalItem,
    *,
    distance_km: float,
    time_delta_hours: float,
) -> MatchScores:
    """Compute Stage 2 weighted match scores for a Stage 1 passing pair."""
    semantic = cosine_similarity(source.embedding, candidate.embedding)
    attributes = attribute_similarity(source.attributes, candidate.attributes)
    geo = max(0.0, 1.0 - distance_km / MAX_DISTANCE_KM)
    time_score = max(0.0, 1.0 - abs(time_delta_hours) / MAX_TIME_SCORE_HOURS)
    total = round(0.55 * semantic + 0.20 * attributes + 0.15 * geo + 0.10 * time_score, 4)
    return MatchScores(
        semantic=round(semantic, 4),
        attributes=round(attributes, 4),
        geo=round(geo, 4),
        time=round(time_score, 4),
        total=total,
        distance_km=round(distance_km, 3),
        time_delta_hours=round(time_delta_hours, 2),
    )


def find_top_matches(
    source: InternalItem,
    candidates: list[InternalItem],
    *,
    threshold: float = 0.70,
    limit: int = TOP_MATCH_LIMIT,
) -> list[CandidateMatch]:
    """Filter, score, threshold, sort descending, and return top candidate matches."""
    scored: list[CandidateMatch] = []
    for candidate in candidates:
        passed, distance_km, delta_hours = passes_stage1(source, candidate)
        if not passed:
            continue
        scores = score_pair(
            source,
            candidate,
            distance_km=distance_km,
            time_delta_hours=delta_hours,
        )
        if scores.total >= threshold:
            scored.append(CandidateMatch(candidate=candidate, scores=scores))

    scored.sort(
        key=lambda match: (
            -match.scores.total,
            -match.scores.semantic,
            match.scores.distance_km,
            match.candidate.id,
        )
    )
    return scored[:limit]


def build_aria_summary(scores: MatchScores) -> str:
    """Build accessible one-sentence summary for screen readers."""
    pct = round(scores.total * 100)
    return (
        f"{pct} percent match, {scores.distance_km:.1f} kilometres away, ready for ownership check."
    )
