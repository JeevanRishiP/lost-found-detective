"""Integration tests for notifications listing, filtering, and mark-read rules."""

from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_notifications_list_filter_and_mark_read(tmp_path: Path) -> None:
    settings = Settings(
        ENV="test",
        RATE_LIMIT_ENABLED=False,
        LOCAL_STORAGE_DIR=str(tmp_path / "storage"),
        HANDOVER_PEPPER="notif-pepper",
    )
    with TestClient(create_app(settings)) as client:
        res = client.post(
            "/api/v1/items",
            data={
                "type": "LOST",
                "reporter_id": "user-notif",
                "title": "Silver Casio Watch",
                "description": "Lost silver Casio digital watch near the Cafeteria entrance.",
                "category": "JEWELRY_WATCH",
                "location_label": "Cafeteria",
                "event_timestamp": datetime.now(UTC).isoformat(),
                "consent": "true",
            },
        )
        assert res.status_code == 201

        listed = client.get("/api/v1/notifications", params={"user_id": "user-notif"})
        assert listed.status_code == 200
        body = listed.json()
        assert body["unread_count"] == 1
        assert len(body["notifications"]) == 1
        notif_id = body["notifications"][0]["id"]

        # Another user cannot mark someone else's notification as read -> 403
        forbidden = client.patch(
            f"/api/v1/notifications/{notif_id}/read",
            json={"user_id": "other-user"},
        )
        assert forbidden.status_code == 403

        # Owner marks notification read
        marked = client.patch(
            f"/api/v1/notifications/{notif_id}/read",
            json={"user_id": "user-notif"},
        )
        assert marked.status_code == 200
        assert marked.json()["read"] is True

        unread_only = client.get(
            "/api/v1/notifications",
            params={"user_id": "user-notif", "unread_only": "true"},
        )
        assert unread_only.status_code == 200
        assert unread_only.json()["unread_count"] == 0
        assert unread_only.json()["notifications"] == []
