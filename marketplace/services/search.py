from dataclasses import dataclass
from decimal import Decimal
import math
from typing import Optional

from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import F, FloatField, Q
from django.db.models.expressions import RawSQL

from marketplace.models import Location, Material
from marketplace.services.distance import bounding_box, get_road_distances, haversine_km, round_coord


@dataclass
class SearchListingItem:
    material: Material
    location: Location
    straight_km: float
    road_km: float
    duration_minutes: Optional[int]
    distance_source: str


def resolve_buyer_location(request, lat_param=None, lng_param=None, address_param=None) -> dict:
    """Resolve buyer coordinates from params, session, or configured default."""
    if lat_param not in (None, "") and lng_param not in (None, ""):
        try:
            lat = float(lat_param)
            lng = float(lng_param)
            if math.isfinite(lat) and math.isfinite(lng) and -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0:
                loc = {
                    "lat": lat,
                    "lng": lng,
                    "address": (address_param or "").strip() or "Selected location",
                    "is_default": False,
                }
                if hasattr(request, "session"):
                    request.session["user_location"] = loc
                return loc
        except (TypeError, ValueError):
            pass

    if hasattr(request, "session") and "user_location" in request.session:
        saved = request.session["user_location"]
        return {
            "lat": float(saved["lat"]),
            "lng": float(saved["lng"]),
            "address": saved.get("address", "Saved location"),
            "is_default": bool(saved.get("is_default", False)),
        }

    default = getattr(
        settings,
        "DEFAULT_LOCATION",
        {"lat": 12.9716, "lng": 77.5946, "address": "Bengaluru, Karnataka"},
    )
    return {
        "lat": float(default["lat"]),
        "lng": float(default["lng"]),
        "address": default.get("address", "Default area"),
        "is_default": True,
    }


def search_materials(
    *,
    lat: float,
    lng: float,
    keyword: str = "",
    category: str = "",
    sort: str = "distance",
    radius_km: Optional[float] = None,
    page: int = 1,
    per_page: int = 12,
    enrich_top_n: int = 24,
):
    """Find available listings within radius_km using bounding box + Haversine, then road distance."""
    radius = float(radius_km or getattr(settings, "SEARCH_RADIUS_KM", 20.0))
    min_lat, max_lat, min_lng, max_lng = bounding_box(lat, lng, radius)

    loc_qs = Location.objects.filter(
        owner_type=Location.OWNER_MATERIAL,
        lat__gte=Decimal(str(round(min_lat, 6))),
        lat__lte=Decimal(str(round(max_lat, 6))),
        lng__gte=Decimal(str(round(min_lng, 6))),
        lng__lte=Decimal(str(round(max_lng, 6))),
    )

    from django.db import connection

    if connection.vendor in ("mysql", "postgresql"):
        haversine_sql = (
            "6371 * ACOS(LEAST(1.0, GREATEST(-1.0, "
            "COS(RADIANS(%s)) * COS(RADIANS(lat)) * COS(RADIANS(lng) - RADIANS(%s)) "
            "+ SIN(RADIANS(%s)) * SIN(RADIANS(lat)))))"
        )
        loc_qs = loc_qs.annotate(
            haversine_km=RawSQL(haversine_sql, [float(lat), float(lng), float(lat)], output_field=FloatField())
        ).filter(haversine_km__lte=radius)

    loc_by_material = {}
    for loc in loc_qs:
        straight = getattr(loc, "haversine_km", None)
        if straight is None:
            straight = haversine_km(lat, lng, float(loc.lat), float(loc.lng))
        if straight <= radius:
            loc_by_material[loc.owner_id] = (loc, round(float(straight), 2))

    if not loc_by_material:
        paginator = Paginator([], per_page)
        return paginator.get_page(page), 0

    materials_qs = (
        Material.objects.filter(
            id__in=loc_by_material.keys(),
            status=Material.STATUS_AVAILABLE,
        )
        .select_related("seller")
        .prefetch_related("images")
    )

    clean_kw = (keyword or "").strip()
    if clean_kw:
        materials_qs = materials_qs.filter(
            Q(name__icontains=clean_kw) | Q(category__icontains=clean_kw) | Q(unit__icontains=clean_kw)
        )

    valid_categories = {c[0] for c in Material.CATEGORY_CHOICES}
    if category in valid_categories:
        materials_qs = materials_qs.filter(category=category)

    candidates = list(materials_qs)
    items = []
    for mat in candidates:
        loc, straight = loc_by_material[mat.id]
        items.append(
            SearchListingItem(
                material=mat,
                location=loc,
                straight_km=straight,
                road_km=straight,
                duration_minutes=None,
                distance_source="haversine",
            )
        )

    # Sort preliminarily before road-distance enrichment.
    if sort == "price_asc":
        items.sort(key=lambda x: (x.material.selling_price, x.straight_km))
    elif sort == "price_desc":
        items.sort(key=lambda x: (-x.material.selling_price, x.straight_km))
    elif sort == "newest":
        items.sort(key=lambda x: x.material.created_at, reverse=True)
    else:
        items.sort(key=lambda x: (x.straight_km, -x.material.created_at.timestamp()))

    # Enrich top results with server-side Distance Matrix (cached for 7 days).
    top_slice = items[:enrich_top_n]
    if top_slice:
        dests = [(float(item.location.lat), float(item.location.lng)) for item in top_slice]
        road_map = get_road_distances((float(lat), float(lng)), dests)
        for item in top_slice:
            key = (round_coord(float(item.location.lat)), round_coord(float(item.location.lng)))
            road = road_map.get(key)
            if road:
                item.road_km = road.km
                item.duration_minutes = road.minutes
                item.distance_source = road.source

        if sort == "distance":
            items[: len(top_slice)] = sorted(
                top_slice,
                key=lambda x: (x.road_km, -x.material.created_at.timestamp()),
            )

    paginator = Paginator(items, per_page)
    page_obj = paginator.get_page(page)
    return page_obj, len(items)
