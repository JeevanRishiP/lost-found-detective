"""Geocoding, Haversine distance, and safe-zone selection services."""

import math
from typing import Protocol

import httpx

from app.core.logging import get_logger
from app.schemas.common import GeoPoint, SafeZone

logger = get_logger(__name__)

_EARTH_RADIUS_KM = 6371.0

_DEMO_PLACES: dict[str, GeoPoint] = {
    "main library": GeoPoint(lat=12.9718, lng=77.5946),
    "library": GeoPoint(lat=12.9718, lng=77.5946),
    "student union": GeoPoint(lat=12.9732, lng=77.5960),
    "cafeteria": GeoPoint(lat=12.9725, lng=77.5952),
    "engineering building": GeoPoint(lat=12.9740, lng=77.5975),
    "science hall": GeoPoint(lat=12.9708, lng=77.5935),
    "sports complex": GeoPoint(lat=12.9760, lng=77.5990),
    "campus gate": GeoPoint(lat=12.9695, lng=77.5920),
    "lecture hall": GeoPoint(lat=12.9722, lng=77.5968),
    "metro station": GeoPoint(lat=12.9780, lng=77.6010),
}

_DEFAULT_POINT = GeoPoint(lat=12.9716, lng=77.5946)

_SAFE_ZONES: tuple[SafeZone, ...] = (
    SafeZone(
        name="Campus Security Desk",
        address="Main Gate Security Office, Central Campus Plaza",
        lat=12.9710,
        lng=77.5938,
    ),
    SafeZone(
        name="Main Library Reception",
        address="Ground Floor Desk, Central Library Building",
        lat=12.9718,
        lng=77.5946,
    ),
    SafeZone(
        name="Student Union Help Desk",
        address="Atrium Counter, Student Union Building",
        lat=12.9732,
        lng=77.5960,
    ),
)


def haversine_km(p1: GeoPoint, p2: GeoPoint) -> float:
    """Compute great-circle distance in kilometres between two coordinates."""
    lat1 = math.radians(p1.lat)
    lat2 = math.radians(p2.lat)
    dlat = math.radians(p2.lat - p1.lat)
    dlng = math.radians(p2.lng - p1.lng)

    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return _EARTH_RADIUS_KM * c


class GeoService(Protocol):
    """Protocol for geocoding location labels and picking safe handover zones."""

    async def geocode(self, location_label: str) -> GeoPoint: ...

    async def suggest_safe_zone(self, near: GeoPoint) -> SafeZone: ...


class FallbackGeoService:
    """Deterministic campus lookup table and nearest safe-zone selector."""

    async def geocode(self, location_label: str) -> GeoPoint:
        normalized = " ".join(location_label.lower().split())
        for place_key, point in _DEMO_PLACES.items():
            if place_key in normalized:
                return point
        return _DEFAULT_POINT

    async def suggest_safe_zone(self, near: GeoPoint) -> SafeZone:
        return min(
            _SAFE_ZONES, key=lambda zone: haversine_km(near, GeoPoint(lat=zone.lat, lng=zone.lng))
        )


class GoogleMapsGeoService:
    """Google Maps Geocoding API adapter backed by a single shared httpx.AsyncClient."""

    _GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"

    def __init__(self, *, api_key: str, http_client: httpx.AsyncClient) -> None:
        self._api_key = api_key
        self._client = http_client
        self._fallback = FallbackGeoService()

    async def geocode(self, location_label: str) -> GeoPoint:
        try:
            response = await self._client.get(
                self._GEOCODE_URL,
                params={"address": location_label, "key": self._api_key},
                timeout=5.0,
            )
            response.raise_for_status()
            payload = response.json()
            if payload.get("status") == "OK" and payload.get("results"):
                loc = payload["results"][0]["geometry"]["location"]
                return GeoPoint(lat=float(loc["lat"]), lng=float(loc["lng"]))
            logger.warning(
                "Google Maps geocoding returned non-OK status; using fallback",
                extra={"maps_status": payload.get("status")},
            )
        except Exception as exc:
            logger.warning(
                "Google Maps geocoding failed; using fallback",
                extra={"error_class": type(exc).__name__},
            )
        return await self._fallback.geocode(location_label)

    async def suggest_safe_zone(self, near: GeoPoint) -> SafeZone:
        return await self._fallback.suggest_safe_zone(near)
