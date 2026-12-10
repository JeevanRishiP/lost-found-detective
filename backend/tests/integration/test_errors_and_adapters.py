"""Tests for HTTP error handlers (500, 503, 422 JSON, 404, 400) and adapter selection."""

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import HSTS_HEADER_VALUE
from app.dependencies import build_container
from app.main import create_app
from app.services.image_guard import MAX_IMAGE_BYTES


def test_http_error_paths_return_rfc7807(tmp_path: Path) -> None:
    settings = Settings(
        ENV="test",
        RATE_LIMIT_ENABLED=False,
        LOCAL_STORAGE_DIR=str(tmp_path / "storage"),
        HANDOVER_PEPPER="errors-pepper",
    )
    app = create_app(settings)

    with TestClient(app, raise_server_exceptions=False) as client:
        # 500 internal error never returns tracebacks
        original_get_item = app.state.container.repo.get_item

        async def _boom(_item_id: str) -> None:
            raise RuntimeError("unexpected failure")

        app.state.container.repo.get_item = _boom
        err_500 = client.get("/api/v1/items/boom-id")
        app.state.container.repo.get_item = original_get_item
        assert err_500.status_code == 500
        assert err_500.headers["content-type"].startswith("application/problem+json")
        assert "unexpected failure" not in err_500.text
        assert err_500.json()["title"] == "Internal Server Error"

        # 422 JSON RequestValidationError
        err_422 = client.post(
            "/api/v1/matches/fake-match/handover/confirm",
            json={"finder_id": "finder-1", "pin": "abc"},
        )
        assert err_422.status_code == 422
        assert err_422.headers["content-type"].startswith("application/problem+json")
        assert len(err_422.json()["field_errors"]) >= 1

        # 404 on missing image, matches, trace, verify/start, handover/confirm, and notification
        assert client.get("/api/v1/items/missing/image").status_code == 404
        assert client.get("/api/v1/items/missing/matches").status_code == 404
        assert client.get("/api/v1/matches/missing/trace").status_code == 404
        assert (
            client.post(
                "/api/v1/matches/missing/verify/start",
                json={"claimant_id": "user-1"},
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/v1/matches/missing/handover/confirm",
                json={"finder_id": "user-1", "pin": "123456"},
            ).status_code
            == 404
        )
        notif_missing = client.patch(
            "/api/v1/notifications/missing/read",
            json={"user_id": "user-1"},
        )
        assert notif_missing.status_code == 404

        # 400 invalid user_id on notifications query
        bad_notif = client.get("/api/v1/notifications", params={"user_id": "bad user!"})
        assert bad_notif.status_code == 400
        assert bad_notif.headers["content-type"].startswith("application/problem+json")

        # Unknown API route returns 404 RFC 7807 JSON (never HTML from static mount)
        api_404 = client.get("/api/v1/nope")
        assert api_404.status_code == 404
        assert api_404.headers["content-type"].startswith("application/problem+json")

        # DELETE /api/v1/items/* always carries Cache-Control: no-store even on 404
        del_404 = client.delete(
            "/api/v1/items/missing-id",
            headers={"X-Reporter-ID": "user-1"},
        )
        assert del_404.status_code == 404
        assert del_404.headers.get("cache-control") == "no-store"

        # Oversized image (> 5 MB) returns 413 RFC 7807 without invoking Pillow decode
        oversized = b"\x89PNG\r\n\x1a\n" + b"0" * MAX_IMAGE_BYTES
        with patch("app.services.image_guard.Image.open", side_effect=AssertionError("no decode")):
            too_large = client.post(
                "/api/v1/items",
                data={
                    "type": "FOUND",
                    "reporter_id": "finder-big",
                    "title": "Oversized Photo Report",
                    "description": "Testing server upload size enforcement before Pillow decode.",
                    "location_label": "Main Library",
                    "event_timestamp": datetime.now(UTC).isoformat(),
                    "consent": "true",
                },
                files={"image": ("huge.png", oversized, "image/png")},
            )
        assert too_large.status_code == 413
        assert too_large.headers["content-type"].startswith("application/problem+json")

        # Unknown web route returns 404 HTML with security headers
        web_404 = client.get("/nope")
        assert web_404.status_code == 404
        assert web_404.headers["content-type"].startswith("text/html")
        assert "Page not found" in web_404.text
        assert "content-security-policy" in web_404.headers
        assert "default-src 'self'" in web_404.headers["content-security-policy"]
        assert "strict-transport-security" not in web_404.headers

        # Docs and OpenAPI remain handled by FastAPI, not static mount
        assert client.get("/openapi.json").status_code == 200
        assert client.get("/docs").status_code == 200

        # 503 when repository ping fails
        async def _down() -> bool:
            return False

        app.state.container.repo.ping = _down
        ready_503 = client.get("/ready")
        assert ready_503.status_code == 503
        assert ready_503.headers["content-type"].startswith("application/problem+json")


def test_prod_env_emits_hsts_header(tmp_path: Path) -> None:
    settings = Settings(
        ENV="prod",
        RATE_LIMIT_ENABLED=False,
        LOCAL_STORAGE_DIR=str(tmp_path / "storage"),
        HANDOVER_PEPPER="prod-hsts-pepper",
    )
    with TestClient(create_app(settings)) as client:
        res = client.get("/health")
        assert res.status_code == 200
        assert res.headers.get("strict-transport-security") == HSTS_HEADER_VALUE


def test_build_container_selects_cloud_adapters_when_configured(tmp_path: Path) -> None:
    settings = Settings(
        ENV="test",
        USE_FIRESTORE=True,
        GCP_PROJECT_ID="test-gcp-project",
        GCS_BUCKET_NAME="test-gcs-bucket",
        GOOGLE_MAPS_API_KEY="test-maps-key",
        GEMINI_API_KEY="test-gemini-key",
        LOCAL_STORAGE_DIR=str(tmp_path / "storage"),
        HANDOVER_PEPPER="prod-adapter-pepper",
    )
    with (
        patch("app.dependencies.FirestoreRepository", return_value=MagicMock()),
        patch("app.dependencies.GCSStorageService", return_value=MagicMock()),
        patch("app.dependencies.GeminiAIClient", return_value=MagicMock()),
    ):
        container = build_container(settings)
        assert container.adapters == {
            "repository": "FirestoreRepository",
            "storage": "GCSStorageService",
            "geo": "GoogleMapsGeoService",
            "ai": "GeminiAIClient",
        }
