"""Tests for AI fallback behavior, validation errors, and item listing filters."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


class _FailingAIClient:
    async def analyze_item(self, **_kwargs):
        raise TimeoutError("Simulated Gemini timeout")

    async def embed(self, _text: str):
        raise RuntimeError("Simulated Gemini embedding failure")

    async def explain_match(self, **_kwargs):
        raise TimeoutError("Simulated Gemini explain failure")

    async def generate_questions(self, **_kwargs):
        raise RuntimeError("Simulated Gemini question failure")

    async def grade_answers(self, **_kwargs):
        raise TimeoutError("Simulated Gemini grading failure")


def test_ai_failure_falls_back_gracefully_and_records_fallback_events(tmp_path: Path) -> None:
    settings = Settings(
        ENV="test",
        RATE_LIMIT_ENABLED=False,
        LOCAL_STORAGE_DIR=str(tmp_path / "storage"),
        HANDOVER_PEPPER="fallback-pepper",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        failing_ai = _FailingAIClient()
        app.state.container.intake_agent._ai = failing_ai
        app.state.container.matcher_agent._ai = failing_ai
        app.state.container.verifier_agent._ai = failing_ai

        now = datetime.now(UTC)
        found = client.post(
            "/api/v1/items",
            data={
                "type": "FOUND",
                "reporter_id": "finder-fb",
                "title": "Green Hydro Flask Bottle",
                "description": "Found a green Hydro Flask water bottle near Engineering Building.",
                "category": "OTHER",
                "location_label": "Engineering Building",
                "event_timestamp": (now - timedelta(hours=1)).isoformat(),
                "private_note": "Sticker of a mountain peak on base",
                "consent": "true",
            },
        )
        assert found.status_code == 201

        lost = client.post(
            "/api/v1/items",
            data={
                "type": "LOST",
                "reporter_id": "claimant-fb",
                "title": "Lost Green Hydro Flask Bottle",
                "description": "Lost my green Hydro Flask water bottle at Engineering Building.",
                "category": "OTHER",
                "location_label": "Engineering Building",
                "event_timestamp": (now - timedelta(hours=2)).isoformat(),
                "consent": "true",
            },
        )
        assert lost.status_code == 201
        match_id = lost.json()["matches"][0]["id"]

        start = client.post(
            f"/api/v1/matches/{match_id}/verify/start",
            json={"claimant_id": "claimant-fb"},
        )
        assert start.status_code == 200

        submit = client.post(
            f"/api/v1/matches/{match_id}/verify/submit",
            json={
                "claimant_id": "claimant-fb",
                "answers": [
                    "Sticker of a mountain peak on base",
                    "Green Hydro Flask water bottle",
                    "Mountain peak sticker on base",
                ],
            },
        )
        assert submit.status_code == 200
        assert submit.json()["passed"] is True

        trace = client.get(f"/api/v1/matches/{match_id}/trace").json()
        statuses = {e["agent"]: e["status"] for e in trace["events"]}
        assert statuses["IntakeAgent"] == "FALLBACK"
        assert statuses["MatcherAgent"] == "FALLBACK"
        assert statuses["VerifierAgent"] == "FALLBACK"
        assert statuses["CoordinatorAgent"] == "SUCCESS"


def test_items_filtering_pagination_and_validation_errors(tmp_path: Path) -> None:
    settings = Settings(
        ENV="test",
        RATE_LIMIT_ENABLED=False,
        LOCAL_STORAGE_DIR=str(tmp_path / "storage"),
        HANDOVER_PEPPER="filter-pepper",
    )
    with TestClient(create_app(settings)) as client:
        client.post("/api/v1/demo/seed")

        filtered = client.get(
            "/api/v1/items",
            params={"type": "FOUND", "category": "ELECTRONICS", "limit": 1, "offset": 0},
        )
        assert filtered.status_code == 200
        body = filtered.json()
        assert len(body["items"]) == 1
        assert body["meta"]["total"] == 1
        assert body["items"][0]["type"] == "FOUND"

        # Future event_timestamp (> 10 min) -> 422 RFC 7807
        future_res = client.post(
            "/api/v1/items",
            data={
                "type": "LOST",
                "reporter_id": "claimant-future",
                "title": "Future Watch Report",
                "description": "Testing future timestamp rejection in validation.",
                "location_label": "Main Library",
                "event_timestamp": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
                "consent": "true",
            },
        )
        assert future_res.status_code == 422
        assert future_res.headers["content-type"].startswith("application/problem+json")
        assert len(future_res.json()["field_errors"]) >= 1

        # private_note on LOST -> 422 RFC 7807
        bad_note = client.post(
            "/api/v1/items",
            data={
                "type": "LOST",
                "reporter_id": "claimant-note",
                "title": "Lost Item With Note",
                "description": "Testing private note rejection on LOST items.",
                "location_label": "Main Library",
                "event_timestamp": datetime.now(UTC).isoformat(),
                "private_note": "Should not be allowed",
                "consent": "true",
            },
        )
        assert bad_note.status_code == 422
        assert bad_note.headers["content-type"].startswith("application/problem+json")

        # Unknown item -> 404 RFC 7807
        missing = client.get("/api/v1/items/does-not-exist")
        assert missing.status_code == 404
        assert missing.headers["content-type"].startswith("application/problem+json")

        # Additional field validation errors (short title, desc, location, long note, naive ts)
        invalid_form = client.post(
            "/api/v1/items",
            data={
                "type": "FOUND",
                "reporter_id": "finder-val",
                "title": "ab",
                "description": "too short",
                "location_label": "xy",
                "event_timestamp": "2026-12-10T10:00:00",
                "private_note": "x" * 301,
                "consent": "true",
            },
        )
        assert invalid_form.status_code == 422
        invalid_fields = {fe["field"] for fe in invalid_form.json()["field_errors"]}
        assert {
            "title",
            "description",
            "location_label",
            "event_timestamp",
            "private_note",
        } <= invalid_fields

        # Whitespace private_note + empty upload filename/bytes -> 201 with has_image=False
        empty_upload = client.post(
            "/api/v1/items",
            data={
                "type": "FOUND",
                "reporter_id": "finder-empty-file",
                "title": "Black Keychain Fob",
                "description": "Found a black keychain fob near the Cafeteria desk.",
                "location_label": "Cafeteria",
                "event_timestamp": datetime.now(UTC).isoformat(),
                "private_note": "   ",
                "consent": "true",
            },
            files={"image": ("", b"", "application/octet-stream")},
        )
        assert empty_upload.status_code == 201
        assert empty_upload.json()["item"]["has_image"] is False

        # Non-list answers on verify/submit -> 422
        non_list_verify = client.post(
            "/api/v1/matches/m1/verify/submit",
            json={"claimant_id": "claimant-1", "answers": "not-a-list"},
        )
        assert non_list_verify.status_code == 422
