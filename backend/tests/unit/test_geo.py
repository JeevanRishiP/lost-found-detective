"""Unit tests for Haversine, fallback geocoder, and Google Maps geocoder."""

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.schemas.common import GeoPoint
from app.services.geo import FallbackGeoService, GoogleMapsGeoService, haversine_km


def test_haversine_km_zero_and_known_distance() -> None:
    p1 = GeoPoint(lat=12.9718, lng=77.5946)
    assert haversine_km(p1, p1) == pytest.approx(0.0, abs=1e-9)

    p2 = GeoPoint(lat=13.0617, lng=77.5946)  # ~10 km north
    dist = haversine_km(p1, p2)
    assert 9.8 <= dist <= 10.2


async def test_fallback_geo_service_known_unknown_and_safe_zone() -> None:
    geo = FallbackGeoService()
    lib = await geo.geocode("Near Main Library entrance")
    union = await geo.geocode("Student Union cafe")
    unknown = await geo.geocode("Unlisted Street Corner")

    assert lib != union
    assert unknown == GeoPoint(lat=12.9716, lng=77.5946)

    zone = await geo.suggest_safe_zone(lib)
    assert zone.name == "Main Library Reception"


async def test_google_maps_geo_service_success_and_fallback() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        address = request.url.params.get("address", "")
        if "zero" in address:
            return httpx.Response(200, json={"status": "ZERO_RESULTS", "results": []})
        if "timeout" in address:
            raise httpx.TimeoutException("Timed out")
        if "broken" in address:
            return httpx.Response(500, json={"status": "ERROR"})
        return httpx.Response(
            200,
            json={
                "status": "OK",
                "results": [{"geometry": {"location": {"lat": 12.999, "lng": 77.611}}}],
            },
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        service = GoogleMapsGeoService(api_key="maps-key", http_client=client)
        point = await service.geocode("Central Metro Gate")
        assert point == GeoPoint(lat=12.999, lng=77.611)

        zero_point = await service.geocode("zero student union")
        assert zero_point == GeoPoint(lat=12.9732, lng=77.5960)

        timeout_point = await service.geocode("timeout cafeteria")
        assert timeout_point == GeoPoint(lat=12.9725, lng=77.5952)

        fallback_point = await service.geocode("broken main library")
        assert fallback_point == GeoPoint(lat=12.9718, lng=77.5946)

        zone = await service.suggest_safe_zone(fallback_point)
        assert zone.name == "Main Library Reception"


def test_lifespan_shares_and_closes_google_maps_http_client(tmp_path: Path) -> None:
    app = create_app(
        Settings(
            ENV="test",
            GOOGLE_MAPS_API_KEY="test-maps-key",
            LOCAL_STORAGE_DIR=str(tmp_path / "storage"),
            HANDOVER_PEPPER="geo-lifespan-pepper",
        )
    )
    with TestClient(app):
        container = app.state.container
        assert isinstance(container.geo, GoogleMapsGeoService)
        assert container.geo._client is container.http_client
        assert container.http_client.is_closed is False

    assert app.state.container.http_client.is_closed is True
