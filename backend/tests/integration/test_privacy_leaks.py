"""Privacy leak tests verifying zero exposure of private traits, embeddings, or PIN hashes."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from tests.conftest import make_png_bytes

_FORBIDDEN_KEYS = frozenset(
    {
        "private_vault_traits",
        "expected_traits",
        "embedding",
        "pin_hash",
        "pin_salt",
        "image_key",
        "private_note",
    }
)

_SECRET_SNIPPETS = (
    "secret-cobalt-dragonfly-99",
    "silver star decal",
    "fine diagonal scuff",
)


def _walk_and_assert_clean(node: Any, path: str = "root") -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            assert key not in _FORBIDDEN_KEYS, f"Forbidden key '{key}' found at {path}"
            _walk_and_assert_clean(value, f"{path}.{key}")
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _walk_and_assert_clean(item, f"{path}[{idx}]")
    elif isinstance(node, str):
        lower = node.lower()
        for secret in _SECRET_SNIPPETS:
            assert secret not in lower, f"Secret '{secret}' leaked at {path}: {node}"


def test_all_http_responses_never_leak_private_fields_or_vault_traits(tmp_path: Path) -> None:
    settings = Settings(
        ENV="test",
        GEMINI_API_KEY="",
        RATE_LIMIT_ENABLED=False,
        LOCAL_STORAGE_DIR=str(tmp_path / "storage"),
        HANDOVER_PEPPER="leak-test-pepper",
    )
    with TestClient(create_app(settings)) as client:
        now = datetime.now(UTC)
        png_bytes = make_png_bytes()

        found_res = client.post(
            "/api/v1/items",
            data={
                "type": "FOUND",
                "reporter_id": "finder-leak-check",
                "title": "Black Sony Headphones",
                "description": "Found black Sony headphones at Main Library reading room.",
                "category": "ELECTRONICS",
                "location_label": "Main Library",
                "event_timestamp": (now - timedelta(hours=1)).isoformat(),
                "private_note": "secret-cobalt-dragonfly-99 engraved under headband",
                "consent": "true",
            },
            files={"image": ("item.png", png_bytes, "image/png")},
        )
        assert found_res.status_code == 201
        _walk_and_assert_clean(found_res.json(), "POST /items FOUND")
        found_id = found_res.json()["item"]["id"]

        lost_res = client.post(
            "/api/v1/items",
            data={
                "type": "LOST",
                "reporter_id": "claimant-leak-check",
                "title": "Lost Black Sony Headphones",
                "description": "Lost black Sony headphones near Main Library reading room.",
                "category": "ELECTRONICS",
                "location_label": "Main Library",
                "event_timestamp": (now - timedelta(hours=2)).isoformat(),
                "consent": "true",
            },
        )
        assert lost_res.status_code == 201
        _walk_and_assert_clean(lost_res.json(), "POST /items LOST")
        lost_id = lost_res.json()["item"]["id"]
        match_id = lost_res.json()["matches"][0]["id"]

        _walk_and_assert_clean(client.get("/api/v1/items").json(), "GET /items")
        _walk_and_assert_clean(client.get(f"/api/v1/items/{found_id}").json(), "GET /items/{found}")
        _walk_and_assert_clean(client.get(f"/api/v1/items/{lost_id}").json(), "GET /items/{lost}")
        _walk_and_assert_clean(
            client.get(f"/api/v1/items/{lost_id}/matches").json(),
            "GET /items/{lost}/matches",
        )

        start_res = client.post(
            f"/api/v1/matches/{match_id}/verify/start",
            json={"claimant_id": "claimant-leak-check"},
        )
        assert start_res.status_code == 200
        _walk_and_assert_clean(start_res.json(), "POST /verify/start")
        q_ids = [q["question_id"] for q in start_res.json()["questions"]]

        submit_res = client.post(
            f"/api/v1/matches/{match_id}/verify/submit",
            json={
                "claimant_id": "claimant-leak-check",
                "answers": [
                    {"question_id": q_ids[0], "answer": "secret-cobalt-dragonfly-99"},
                    {"question_id": q_ids[1], "answer": "under headband engraving"},
                    {"question_id": q_ids[2], "answer": "black sony headphones"},
                ],
            },
        )
        assert submit_res.status_code == 200
        submit_json = submit_res.json()
        _walk_and_assert_clean(submit_json, "POST /verify/submit")
        pin = submit_json["pin"]

        confirm_res = client.post(
            f"/api/v1/matches/{match_id}/handover/confirm",
            json={"finder_id": "finder-leak-check", "pin": pin},
        )
        assert confirm_res.status_code == 200
        _walk_and_assert_clean(confirm_res.json(), "POST /handover/confirm")

        trace_res = client.get(f"/api/v1/matches/{match_id}/trace")
        assert trace_res.status_code == 200
        _walk_and_assert_clean(trace_res.json(), "GET /matches/{id}/trace")

        for uid in ("finder-leak-check", "claimant-leak-check"):
            notif_res = client.get("/api/v1/notifications", params={"user_id": uid})
            assert notif_res.status_code == 200
            _walk_and_assert_clean(notif_res.json(), f"GET /notifications {uid}")

        erasable = client.post(
            "/api/v1/items",
            data={
                "type": "FOUND",
                "reporter_id": "finder-leak-check",
                "title": "Silver Keyring",
                "description": "Found a silver keyring near Main Library entrance desk.",
                "category": "KEYS",
                "location_label": "Main Library",
                "event_timestamp": (now - timedelta(minutes=15)).isoformat(),
                "private_note": "secret-cobalt-dragonfly-99 tag on keyring",
                "consent": "true",
            },
            files={"image": ("key.png", png_bytes, "image/png")},
        )
        assert erasable.status_code == 201
        erasable_id = erasable.json()["item"]["id"]
        delete_res = client.delete(
            f"/api/v1/items/{erasable_id}",
            headers={"X-Reporter-ID": "finder-leak-check"},
        )
        assert delete_res.status_code == 200
        _walk_and_assert_clean(delete_res.json(), "DELETE /items/{id}")
