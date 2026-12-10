"""End-to-end recovery workflow integration tests using FakeAIClient + InMemoryRepository."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from tests.conftest import make_png_bytes


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(
        ENV="test",
        GEMINI_API_KEY="",
        GOOGLE_MAPS_API_KEY="",
        USE_FIRESTORE=False,
        GCS_BUCKET_NAME="",
        RATE_LIMIT_ENABLED=False,
        LOCAL_STORAGE_DIR=str(tmp_path / "storage"),
        HANDOVER_PEPPER="integration-test-pepper",
    )
    return TestClient(create_app(settings))


def test_health_and_readiness_endpoints(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        health = client.get("/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["adapters"] == {
            "repository": "InMemoryRepository",
            "storage": "LocalStorageService",
            "geo": "FallbackGeoService",
            "ai": "FakeAIClient",
        }

        ready = client.get("/ready")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"


def test_full_end_to_end_recovery_flow(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        now = datetime.now(UTC)
        png_bytes = make_png_bytes(width=400, height=300)

        found_resp = client.post(
            "/api/v1/items",
            data={
                "type": "FOUND",
                "reporter_id": "finder-maya",
                "title": "Black Sony Wireless Headphones",
                "description": (
                    "Found matte black Sony wireless headphones in a gray travel case "
                    "on the second floor desk at Main Library."
                ),
                "category": "ELECTRONICS",
                "location_label": "Main Library",
                "event_timestamp": (now - timedelta(hours=1)).isoformat(),
                "private_note": "Yellow lightning bolt sticker and initials M.K. inside",
                "consent": "true",
            },
            files={"image": ("headphones.png", png_bytes, "image/png")},
        )
        assert found_resp.status_code == 201
        found_item = found_resp.json()["item"]
        assert found_item["has_image"] is True
        assert found_item["image_url"] == f"/api/v1/items/{found_item['id']}/image"
        assert "private_vault_traits" not in found_item
        assert "private_note" not in found_item

        img_resp = client.get(found_item["image_url"])
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"] == "image/webp"

        lost_resp = client.post(
            "/api/v1/items",
            data={
                "type": "LOST",
                "reporter_id": "claimant-alex",
                "title": "Lost Black Sony Wireless Headphones",
                "description": (
                    "Lost my matte black Sony wireless headphones in a gray travel case "
                    "near the Main Library second floor study desks."
                ),
                "category": "ELECTRONICS",
                "location_label": "Main Library",
                "event_timestamp": (now - timedelta(hours=2)).isoformat(),
                "consent": "true",
            },
        )
        assert lost_resp.status_code == 201
        lost_data = lost_resp.json()
        lost_item = lost_data["item"]
        matches = lost_data["matches"]
        assert len(matches) == 1
        match = matches[0]
        assert match["status"] == "PENDING"
        assert match["found_item_id"] == found_item["id"]
        assert match["lost_item_id"] == lost_item["id"]

        # Both Finder and Claimant received MATCH_FOUND notifications
        finder_notifs = client.get(
            "/api/v1/notifications", params={"user_id": "finder-maya"}
        ).json()["notifications"]
        claimant_notifs = client.get(
            "/api/v1/notifications", params={"user_id": "claimant-alex"}
        ).json()["notifications"]
        assert any(n["type"] == "MATCH_FOUND" for n in finder_notifs)
        assert any(n["type"] == "MATCH_FOUND" for n in claimant_notifs)

        # Start verification
        start_resp = client.post(
            f"/api/v1/matches/{match['id']}/verify/start",
            json={"claimant_id": "claimant-alex"},
        )
        assert start_resp.status_code == 200
        start_body = start_resp.json()
        assert len(start_body["questions"]) == 3
        assert start_body["attempts_remaining"] == 2

        # Submit correct answers matching the private_note
        submit_resp = client.post(
            f"/api/v1/matches/{match['id']}/verify/submit",
            json={
                "claimant_id": "claimant-alex",
                "answers": [
                    {
                        "question_id": start_body["questions"][0]["question_id"],
                        "answer": "It has a yellow lightning bolt sticker and initials M.K. inside",
                    },
                    {
                        "question_id": start_body["questions"][1]["question_id"],
                        "answer": "Matte black Sony headphones inside a gray travel case",
                    },
                    {
                        "question_id": start_body["questions"][2]["question_id"],
                        "answer": "Yellow lightning bolt sticker with initials M.K.",
                    },
                ],
            },
        )
        assert submit_resp.status_code == 200
        assert submit_resp.headers.get("cache-control") == "no-store"
        submit_body = submit_resp.json()
        assert submit_body["passed"] is True
        assert submit_body["verdict_score"] >= 75
        assert submit_body["status"] == "HANDOVER_SCHEDULED"
        pin = submit_body["pin"]
        assert len(pin) == 6 and pin.isdigit()
        assert submit_body["safe_zone"]["name"] == "Main Library Reception"

        # Finder notification instructs to ask Claimant for PIN and never leaks PIN
        finder_after = client.get(
            "/api/v1/notifications", params={"user_id": "finder-maya"}
        ).json()["notifications"]
        handover_notif = next(n for n in finder_after if n["type"] == "HANDOVER_READY")
        assert "Ask the Claimant for their PIN" in handover_notif["message"]
        assert pin not in handover_notif["message"]

        # Confirm handover
        confirm_resp = client.post(
            f"/api/v1/matches/{match['id']}/handover/confirm",
            json={"finder_id": "finder-maya", "pin": pin},
        )
        assert confirm_resp.status_code == 200
        assert confirm_resp.headers.get("cache-control") == "no-store"
        assert confirm_resp.json()["status"] == "RECOVERED"

        # Both items and match are RECOVERED
        assert client.get(f"/api/v1/items/{found_item['id']}").json()["status"] == "RECOVERED"
        assert client.get(f"/api/v1/items/{lost_item['id']}").json()["status"] == "RECOVERED"

        # Trace contains all 4 agents
        trace_resp = client.get(f"/api/v1/matches/{match['id']}/trace")
        assert trace_resp.status_code == 200
        trace_body = trace_resp.json()
        assert trace_body["match_status"] == "RECOVERED"
        agents_seen = {event["agent"] for event in trace_body["events"]}
        assert agents_seen == {
            "IntakeAgent",
            "MatcherAgent",
            "VerifierAgent",
            "CoordinatorAgent",
        }


def test_demo_seed_is_idempotent_and_auto_matches(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        first = client.post("/api/v1/demo/seed")
        assert first.status_code == 200
        first_body = first.json()
        assert first_body["seeded"] is True
        assert len(first_body["items"]) == 4
        assert all(item["status"] == "MATCHED" for item in first_body["items"])
        assert len(first_body["matches"]) == 2

        second = client.post("/api/v1/demo/seed")
        assert second.status_code == 200
        second_body = second.json()
        assert second_body["seeded"] is False
        assert len(second_body["items"]) == 4
        assert len(second_body["matches"]) == 2

        # Walk the full seeded demo flow (claimant verify -> finder handover -> trace)
        claimant_items = client.get("/api/v1/items", params={"reporter_id": "demo-claimant"}).json()
        sony_item = next(i for i in claimant_items["items"] if "Sony" in i["title"])
        match = client.get(f"/api/v1/items/{sony_item['id']}/matches").json()[0]
        start = client.post(
            f"/api/v1/matches/{match['id']}/verify/start",
            json={"claimant_id": "demo-claimant"},
        ).json()
        submit = client.post(
            f"/api/v1/matches/{match['id']}/verify/submit",
            json={
                "claimant_id": "demo-claimant",
                "answers": [
                    {
                        "question_id": q["question_id"],
                        "answer": (
                            "Yellow smiley sticker inside the lid and initials A.C. on zipper tag"
                        ),
                    }
                    for q in start["questions"]
                ],
            },
        ).json()
        assert submit["passed"] is True
        confirm = client.post(
            f"/api/v1/matches/{match['id']}/handover/confirm",
            json={"finder_id": "demo-finder", "pin": submit["pin"]},
        ).json()
        assert confirm["status"] == "RECOVERED"
        trace = client.get(f"/api/v1/matches/{match['id']}/trace").json()
        assert {e["agent"] for e in trace["events"]} == {
            "IntakeAgent",
            "MatcherAgent",
            "VerifierAgent",
            "CoordinatorAgent",
        }


def test_static_frontend_and_js_served_with_csp(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        index_res = client.get("/")
        assert index_res.status_code == 200
        assert "text/html" in index_res.headers["content-type"]
        csp_directives = [
            part.strip()
            for part in index_res.headers["content-security-policy"].split(";")
            if part.strip()
        ]
        assert csp_directives == [
            "default-src 'self'",
            "script-src 'self'",
            "connect-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
            "img-src 'self' data: blob:",
            "style-src 'self' https://fonts.googleapis.com",
            "font-src https://fonts.gstatic.com",
        ]
        assert index_res.headers["x-content-type-options"] == "nosniff"
        assert index_res.headers["x-frame-options"] == "DENY"
        assert "permissions-policy" in index_res.headers
        assert "Lost &amp; Found Detective" in index_res.text

        js_res = client.get("/js/app.js", headers={"Accept-Encoding": "gzip"})
        assert js_res.status_code == 200
        assert "javascript" in js_res.headers["content-type"]
        assert js_res.headers.get("cache-control") == "public, max-age=3600"
        assert js_res.headers.get("content-encoding") == "gzip"

        css_res = client.get("/styles.css", headers={"Accept-Encoding": "gzip"})
        assert css_res.status_code == 200
        assert "text/css" in css_res.headers["content-type"]
        assert css_res.headers.get("cache-control") == "public, max-age=3600"
        assert css_res.headers.get("content-encoding") == "gzip"

        missing_js = client.get("/js/missing-module.js")
        assert missing_js.status_code == 404
        assert missing_js.headers.get("cache-control") != "public, max-age=3600"

        # Small responses (< 500 bytes) are not compressed by GZipMiddleware
        small_res = client.get("/health", headers={"Accept-Encoding": "gzip"})
        assert small_res.status_code == 200
        assert small_res.headers.get("content-encoding") is None

        # Large API JSON responses (>= 500 bytes) are gzipped
        client.post("/api/v1/demo/seed")
        items_res = client.get("/api/v1/items", headers={"Accept-Encoding": "gzip"})
        assert items_res.status_code == 200
        assert items_res.headers.get("content-encoding") == "gzip"
        assert len(items_res.json()["items"]) == 4
