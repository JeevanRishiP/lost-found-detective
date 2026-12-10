"""Integration tests for server-enforced consent and right-to-erasure (DELETE /items)."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from tests.conftest import make_png_bytes


def _make_client(tmp_path: Path) -> tuple[TestClient, object]:
    settings = Settings(
        ENV="test",
        RATE_LIMIT_ENABLED=False,
        LOCAL_STORAGE_DIR=str(tmp_path / "storage"),
        HANDOVER_PEPPER="privacy-erasure-pepper",
    )
    app = create_app(settings)
    return TestClient(app), app


def _base_form(*, item_type: str = "FOUND", reporter_id: str = "finder-erasure") -> dict[str, str]:
    return {
        "type": item_type,
        "reporter_id": reporter_id,
        "title": "Black Sony WH-1000XM5 Headphones",
        "description": "Black Sony WH-1000XM5 wireless headphones in gray fabric case.",
        "category": "ELECTRONICS",
        "location_label": "Main Library",
        "event_timestamp": (datetime.now(UTC) - timedelta(hours=1)).isoformat(),
    }


def test_consent_is_required_and_enforced_server_side(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    with client:
        # Missing consent -> 422 with consent field error
        missing = client.post("/api/v1/items", data=_base_form())
        assert missing.status_code == 422
        assert missing.headers["content-type"].startswith("application/problem+json")
        missing_errors = missing.json()["field_errors"]
        assert any(
            fe["field"] == "consent"
            and fe["message"] == "Consent is required to process this report."
            for fe in missing_errors
        )

        # consent=false -> 422 with consent field error
        declined = client.post("/api/v1/items", data={**_base_form(), "consent": "false"})
        assert declined.status_code == 422
        assert any(fe["field"] == "consent" for fe in declined.json()["field_errors"])

        # consent=true -> 201
        accepted = client.post("/api/v1/items", data={**_base_form(), "consent": "true"})
        assert accepted.status_code == 201


def test_erasure_deletes_open_item_image_and_logs_without_agent_event(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    client, app = _make_client(tmp_path)
    with client:
        png = make_png_bytes(width=100, height=80)
        created = client.post(
            "/api/v1/items",
            data={**_base_form(), "private_note": "Secret sticker inside", "consent": "true"},
            files={"image": ("photo.png", png, "image/png")},
        )
        assert created.status_code == 201
        item = created.json()["item"]
        item_id = item["id"]

        # Verify image exists before deletion
        assert client.get(f"/api/v1/items/{item_id}/image").status_code == 200

        # Missing X-Reporter-ID -> 422
        assert client.delete(f"/api/v1/items/{item_id}").status_code == 422

        # Wrong reporter -> 403
        forbidden = client.delete(
            f"/api/v1/items/{item_id}",
            headers={"X-Reporter-ID": "wrong-reporter"},
        )
        assert forbidden.status_code == 403

        # Unknown item -> 404
        unknown = client.delete(
            "/api/v1/items/does-not-exist",
            headers={"X-Reporter-ID": "finder-erasure"},
        )
        assert unknown.status_code == 404

        events_before = len(app.state.container.repo._agent_events)
        original_delete = app.state.container.storage.delete
        spy_delete = AsyncMock(side_effect=original_delete)
        app.state.container.storage.delete = spy_delete

        capsys.readouterr()

        deleted = client.delete(
            f"/api/v1/items/{item_id}",
            headers={"X-Reporter-ID": "finder-erasure"},
        )
        assert deleted.status_code == 200
        assert deleted.headers.get("cache-control") == "no-store"
        assert deleted.json() == {"deleted": True, "item_id": item_id, "image_deleted": True}

        spy_delete.assert_awaited_once()
        # No AgentEvent added on erasure
        assert len(app.state.container.repo._agent_events) == events_before

        # Structured INFO log item_erased with no user text
        log_entries = [
            json.loads(line)
            for line in capsys.readouterr().out.splitlines()
            if line.strip().startswith("{")
        ]
        erased_logs = [entry for entry in log_entries if entry.get("event") == "item_erased"]
        assert len(erased_logs) == 1
        entry = erased_logs[0]
        assert entry["severity"] == "INFO"
        assert entry["item_id"] == item_id
        assert entry["image_deleted"] is True
        raw_entry = json.dumps(entry)
        assert "Sony" not in raw_entry
        assert "Secret sticker" not in raw_entry
        assert "finder-erasure" not in raw_entry

        # Item, image, and list entries are gone
        assert client.get(f"/api/v1/items/{item_id}").status_code == 404
        assert client.get(f"/api/v1/items/{item_id}/image").status_code == 404
        listed = client.get("/api/v1/items").json()["items"]
        assert all(i["id"] != item_id for i in listed)


def test_erasure_withdraws_pending_match_and_blocks_active_verification(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    with client:
        now = datetime.now(UTC)
        found = client.post(
            "/api/v1/items",
            data={
                "type": "FOUND",
                "reporter_id": "finder-match",
                "title": "Black Sony WH-1000XM5 Headphones",
                "description": "Found matte black Sony WH-1000XM5 headphones in Main Library.",
                "category": "ELECTRONICS",
                "location_label": "Main Library",
                "event_timestamp": (now - timedelta(hours=1)).isoformat(),
                "consent": "true",
            },
        ).json()["item"]

        lost = client.post(
            "/api/v1/items",
            data={
                "type": "LOST",
                "reporter_id": "claimant-match",
                "title": "Lost Black Sony WH-1000XM5 Headphones",
                "description": "Lost matte black Sony WH-1000XM5 headphones in Main Library.",
                "category": "ELECTRONICS",
                "location_label": "Main Library",
                "event_timestamp": (now - timedelta(hours=2)).isoformat(),
                "consent": "true",
            },
        ).json()
        lost_id = lost["item"]["id"]
        match_id = lost["matches"][0]["id"]

        # Delete found item while match is PENDING -> match REJECTED, lost item OPEN, user notified
        del_found = client.delete(
            f"/api/v1/items/{found['id']}",
            headers={"X-Reporter-ID": "finder-match"},
        )
        assert del_found.status_code == 200
        assert del_found.json()["image_deleted"] is False

        lost_after = client.get(f"/api/v1/items/{lost_id}").json()
        assert lost_after["status"] == "OPEN"
        trace = client.get(f"/api/v1/matches/{match_id}/trace").json()
        assert trace["match_status"] == "REJECTED"

        claimant_notifs = client.get(
            "/api/v1/notifications", params={"user_id": "claimant-match"}
        ).json()["notifications"]
        assert any(
            n["type"] == "MATCH_WITHDRAWN" and n["match_id"] == match_id for n in claimant_notifs
        )

        # Create a new FOUND item matching lost_id and verify submit-before-start -> 409
        found2 = client.post(
            "/api/v1/items",
            data={
                "type": "FOUND",
                "reporter_id": "finder-match-2",
                "title": "Black Sony WH-1000XM5 Headphones",
                "description": "Found matte black Sony WH-1000XM5 headphones at Main Library.",
                "category": "ELECTRONICS",
                "location_label": "Main Library",
                "event_timestamp": (now - timedelta(minutes=20)).isoformat(),
                "consent": "true",
            },
        ).json()
        match2_id = found2["matches"][0]["id"]
        submit_before_start = client.post(
            f"/api/v1/matches/{match2_id}/verify/submit",
            json={"claimant_id": "claimant-match", "answers": ["ans1", "ans2", "ans3"]},
        )
        assert submit_before_start.status_code == 409

        start = client.post(
            f"/api/v1/matches/{match2_id}/verify/start",
            json={"claimant_id": "claimant-match"},
        )
        assert start.status_code == 200

        blocked = client.delete(
            f"/api/v1/items/{lost_id}",
            headers={"X-Reporter-ID": "claimant-match"},
        )
        assert blocked.status_code == 409
        assert (
            blocked.json()["detail"] == "This item is in an active ownership check or handover. "
            "Finish or wait for it to expire before deleting."
        )


def test_erasure_keeps_other_item_matched_if_another_active_match_exists(tmp_path: Path) -> None:
    client, app = _make_client(tmp_path)
    with client:
        now = datetime.now(UTC)
        # Create LOST first, then two matching FOUND items -> reverse matching + multi-match
        lost = client.post(
            "/api/v1/items",
            data={
                "type": "LOST",
                "reporter_id": "claimant-multi",
                "title": "Black Sony WH-1000XM5 Headphones",
                "description": "Lost matte black Sony WH-1000XM5 headphones in Main Library.",
                "category": "ELECTRONICS",
                "location_label": "Main Library",
                "event_timestamp": (now - timedelta(hours=2)).isoformat(),
                "consent": "true",
            },
        ).json()["item"]

        found1 = client.post(
            "/api/v1/items",
            data={
                "type": "FOUND",
                "reporter_id": "finder-multi-1",
                "title": "Black Sony WH-1000XM5 Headphones",
                "description": "Found matte black Sony WH-1000XM5 headphones in Main Library.",
                "category": "ELECTRONICS",
                "location_label": "Main Library",
                "event_timestamp": (now - timedelta(hours=1)).isoformat(),
                "consent": "true",
            },
        ).json()
        found2 = client.post(
            "/api/v1/items",
            data={
                "type": "FOUND",
                "reporter_id": "finder-multi-2",
                "title": "Black Sony WH-1000XM5 Headphones",
                "description": "Found matte black Sony WH-1000XM5 headphones near Main Library.",
                "category": "ELECTRONICS",
                "location_label": "Main Library",
                "event_timestamp": (now - timedelta(minutes=30)).isoformat(),
                "consent": "true",
            },
        ).json()
        match1_id = found1["matches"][0]["id"]
        assert len(found2["matches"]) == 1

        # Calling verify/start twice resumes the same session idempotently
        s1 = client.post(
            f"/api/v1/matches/{match1_id}/verify/start",
            json={"claimant_id": "claimant-multi"},
        )
        s2 = client.post(
            f"/api/v1/matches/{match1_id}/verify/start",
            json={"claimant_id": "claimant-multi"},
        )
        assert s1.json()["verification_id"] == s2.json()["verification_id"]

        # Delete found2 (PENDING) while lost still has match1 (VERIFYING) -> stays MATCHED
        del2 = client.delete(
            f"/api/v1/items/{found2['item']['id']}",
            headers={"X-Reporter-ID": "finder-multi-2"},
        )
        assert del2.status_code == 200
        assert client.get(f"/api/v1/items/{lost['id']}").json()["status"] == "MATCHED"

        # GET /items/{lost_id}/matches skips the deleted counterpart found2 cleanly
        remaining_matches = client.get(f"/api/v1/items/{lost['id']}/matches").json()
        assert len(remaining_matches) == 1
        assert remaining_matches[0]["id"] == match1_id

        # Failing verification twice rejects match1; deleting found1 afterward succeeds
        for _ in range(2):
            client.post(
                f"/api/v1/matches/{match1_id}/verify/submit",
                json={"claimant_id": "claimant-multi", "answers": ["xx", "yy", "zz"]},
            )
        del1 = client.delete(
            f"/api/v1/items/{found1['item']['id']}",
            headers={"X-Reporter-ID": "finder-multi-1"},
        )
        assert del1.status_code == 200

        # Missing image blob in storage returns 404 on /image
        png = make_png_bytes()
        with_img = client.post(
            "/api/v1/items",
            data={**_base_form(reporter_id="finder-img-gone"), "consent": "true"},
            files={"image": ("gone.png", png, "image/png")},
        ).json()["item"]
        stored_item = app.state.container.repo._items[with_img["id"]]
        app.state.container.storage._safe_path(stored_item.image_key).unlink()
        assert client.get(f"/api/v1/items/{with_img['id']}/image").status_code == 404
