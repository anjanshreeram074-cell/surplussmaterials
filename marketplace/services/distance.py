import math
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable

import requests
from django.conf import settings
from django.utils import timezone

from marketplace.models import DistanceCache

EARTH_RADIUS_KM = 6371.0
GOOGLE_DISTANCE_MATRIX_URL = "https://maps.googleapis.com/maps/api/distancematrix/json"
MAX_DESTINATIONS_PER_REQUEST = 25


@dataclass(frozen=True)
class RoadDistance:
    km: float
    minutes: int
    source: str  # "cache", "distance_matrix", or "haversine_fallback"


def round_coord(value: float) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Return great-circle distance in kilometers between two lat/lng points."""
    phi1 = math.radians(float(lat1))
    phi2 = math.radians(float(lat2))
    d_phi = math.radians(float(lat2) - float(lat1))
    d_lambda = math.radians(float(lng2) - float(lng1))

    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_KM * c


def bounding_box(lat: float, lng: float, radius_km: float = 20.0) -> tuple[float, float, float, float]:
    """Return (min_lat, max_lat, min_lng, max_lng) enclosing radius_km around (lat, lng)."""
    lat_f = float(lat)
    lng_f = float(lng)
    delta_lat = math.degrees(radius_km / EARTH_RADIUS_KM)
    cos_lat = max(math.cos(math.radians(lat_f)), 0.01)
    delta_lng = math.degrees(radius_km / (EARTH_RADIUS_KM * cos_lat))

    return (
        max(-90.0, lat_f - delta_lat),
        min(90.0, lat_f + delta_lat),
        max(-180.0, lng_f - delta_lng),
        min(180.0, lng_f + delta_lng),
    )


def _fallback_road_distance(origin: tuple[float, float], dest: tuple[float, float]) -> RoadDistance:
    straight_km = haversine_km(origin[0], origin[1], dest[0], dest[1])
    # Road winding factor approximation when Distance Matrix is unavailable.
    estimated_km = round(straight_km * 1.25, 2)
    estimated_minutes = max(3, int(round((estimated_km / 25.0) * 60))) if estimated_km > 0 else 1
    return RoadDistance(km=estimated_km, minutes=estimated_minutes, source="haversine_fallback")


def _fetch_distance_matrix_batch(
    origin: tuple[float, float],
    destinations: list[tuple[float, float]],
) -> dict[tuple[Decimal, Decimal], RoadDistance]:
    api_key = getattr(settings, "GOOGLE_MAPS_SERVER_API_KEY", "")
    if not api_key or not destinations:
        return {}

    results: dict[tuple[Decimal, Decimal], RoadDistance] = {}
    origin_str = f"{float(origin[0])},{float(origin[1])}"

    for i in range(0, len(destinations), MAX_DESTINATIONS_PER_REQUEST):
        chunk = destinations[i : i + MAX_DESTINATIONS_PER_REQUEST]
        dest_str = "|".join(f"{float(lat)},{float(lng)}" for lat, lng in chunk)
        try:
            response = requests.get(
                GOOGLE_DISTANCE_MATRIX_URL,
                params={
                    "origins": origin_str,
                    "destinations": dest_str,
                    "mode": "driving",
                    "units": "metric",
                    "key": api_key,
                },
                timeout=5,
            )
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ValueError):
            continue

        if payload.get("status") != "OK":
            continue

        rows = payload.get("rows") or []
        if not rows:
            continue

        elements = rows[0].get("elements") or []
        for dest, element in zip(chunk, elements):
            if element.get("status") != "OK":
                continue
            meters = element.get("distance", {}).get("value")
            seconds = element.get("duration", {}).get("value")
            if meters is None or seconds is None:
                continue
            key = (round_coord(dest[0]), round_coord(dest[1]))
            results[key] = RoadDistance(
                km=round(meters / 1000.0, 2),
                minutes=max(1, int(round(seconds / 60.0))),
                source="distance_matrix",
            )

    return results


def get_road_distances(
    origin: tuple[float, float],
    destinations: Iterable[tuple[float, float]],
) -> dict[tuple[Decimal, Decimal], RoadDistance]:
    """Return road distances keyed by rounded (dest_lat, dest_lng), using 7-day DB cache."""
    o_lat = round_coord(origin[0])
    o_lng = round_coord(origin[1])

    unique_dests: dict[tuple[Decimal, Decimal], tuple[float, float]] = {}
    for lat, lng in destinations:
        key = (round_coord(lat), round_coord(lng))
        if key not in unique_dests:
            unique_dests[key] = (float(lat), float(lng))

    if not unique_dests:
        return {}

    now = timezone.now()
    cached_rows = DistanceCache.objects.filter(
        origin_lat=o_lat,
        origin_lng=o_lng,
        expires_at__gt=now,
        dest_lat__in=[k[0] for k in unique_dests],
        dest_lng__in=[k[1] for k in unique_dests],
    )

    resolved: dict[tuple[Decimal, Decimal], RoadDistance] = {}
    for row in cached_rows:
        key = (row.dest_lat, row.dest_lng)
        if key in unique_dests:
            resolved[key] = RoadDistance(
                km=float(row.km),
                minutes=row.minutes,
                source="cache",
            )

    missing_keys = [k for k in unique_dests if k not in resolved]
    if missing_keys:
        fetched = _fetch_distance_matrix_batch(
            (float(origin[0]), float(origin[1])),
            [unique_dests[k] for k in missing_keys],
        )
        cache_days = getattr(settings, "DISTANCE_CACHE_DAYS", 7)
        expires_at = now + timedelta(days=cache_days)
        for key, dist in fetched.items():
            resolved[key] = dist
            DistanceCache.objects.update_or_create(
                origin_lat=o_lat,
                origin_lng=o_lng,
                dest_lat=key[0],
                dest_lng=key[1],
                defaults={
                    "km": Decimal(str(dist.km)),
                    "minutes": dist.minutes,
                    "expires_at": expires_at,
                },
            )

    # Fill any unresolved destinations with Haversine road approximation without caching.
    for key, raw_dest in unique_dests.items():
        if key not in resolved:
            resolved[key] = _fallback_road_distance(
                (float(origin[0]), float(origin[1])),
                raw_dest,
            )

    return resolved


def get_road_distance(
    origin_lat: float,
    origin_lng: float,
    dest_lat: float,
    dest_lng: float,
) -> RoadDistance:
    """Return road distance for a single origin/destination pair."""
    key = (round_coord(dest_lat), round_coord(dest_lng))
    results = get_road_distances((origin_lat, origin_lng), [(dest_lat, dest_lng)])
    return results[key]
