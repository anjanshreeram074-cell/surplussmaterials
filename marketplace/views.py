import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout, views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, F, FloatField, Sum
from django.db.models.functions import Cast
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST

from .forms import (
    LoginForm,
    MaterialForm,
    RegisterForm,
    RoleChoiceForm,
    TransactionalPasswordResetForm,
    normalize_phone_digits,
)
from .models import Location, Material, MaterialImage, User
from .security import (
    clear_rate_limit,
    get_client_ip,
    hit_rate_limit,
    is_rate_limited,
    record_failure,
    security_logger,
)
from .services.calculator import VEHICLE_DEFAULTS, calculate_estimate
from .services.cloudinary_service import upload_material_image, validate_uploaded_images
from .services.distance import get_road_distance, haversine_km
from .services.search import resolve_buyer_location, search_materials
from .services.site_security import check_duplicate_third_party_images, verify_site_upload_authorization

CATEGORY_META = [
    {"slug": Material.CATEGORY_TILES, "label": "Tiles & Stone", "subtitle": "Vitrified, ceramic, marble slabs", "color": "#b5472f"},
    {"slug": Material.CATEGORY_CEMENT, "label": "Cement & Mortar", "subtitle": "Unopened bags, adhesives, putty", "color": "#c79a3b"},
    {"slug": Material.CATEGORY_BRICKS, "label": "Bricks & Blocks", "subtitle": "Red clay, AAC blocks, pavers", "color": "#4a5233"},
    {"slug": Material.CATEGORY_STEEL, "label": "Steel & Rebar", "subtitle": "TMT bars, structural angles, sheets", "color": "#3f7f86"},
    {"slug": Material.CATEGORY_PIPES, "label": "Pipes & Fittings", "subtitle": "CPVC, UPVC, GI conduits & valves", "color": "#4f9a62"},
    {"slug": Material.CATEGORY_OTHER, "label": "Timber & Other", "subtitle": "Plywood, paint, electricals, glass", "color": "#1f2a24"},
]


def _greeting_for_hour(hour: int) -> str:
    if hour < 12:
        return "Good morning"
    if hour < 17:
        return "Good afternoon"
    return "Good evening"


def _serialize_vehicle_defaults():
    return {
        key: {
            "label": val["label"],
            "per_km_rate": float(val["per_km_rate"]),
            "min_fare": float(val["min_fare"]),
        }
        for key, val in VEHICLE_DEFAULTS.items()
    }


@never_cache
@login_required
@require_GET
def home_view(request):
    buyer_loc = resolve_buyer_location(request)
    radius_km = float(getattr(settings, "SEARCH_RADIUS_KM", 20))

    active_materials = list(
        Material.objects.filter(status=Material.STATUS_AVAILABLE)
        .select_related("seller")
        .prefetch_related("images")
        .order_by("-created_at")
    )
    mat_ids = [m.id for m in active_materials]
    locations = {
        loc.owner_id: loc
        for loc in Location.objects.filter(owner_type=Location.OWNER_MATERIAL, owner_id__in=mat_ids)
    }

    all_entries = []
    nearby_entries = []
    for mat in active_materials:
        loc = locations.get(mat.id)
        dist_km = None
        if loc:
            dist_km = round(
                haversine_km(buyer_loc["lat"], buyer_loc["lng"], float(loc.lat), float(loc.lng)),
                1,
            )
        entry = {"material": mat, "location": loc, "distance_km": dist_km}
        all_entries.append(entry)
        if dist_km is not None and dist_km <= radius_km:
            nearby_entries.append(entry)

    featured_items = (nearby_entries or all_entries)[:4]

    listings_count = len(active_materials)
    nearby_count = len(nearby_entries)
    sellers_count = User.objects.filter(role=User.ROLE_SELLER).count()

    active_qs = Material.objects.filter(status=Material.STATUS_AVAILABLE)
    avg_data = active_qs.filter(original_price__gt=0).aggregate(
        avg_pct=Avg(
            Cast((F("original_price") - F("selling_price")) * 100.0 / F("original_price"), FloatField())
        )
    )
    avg_savings = round(avg_data["avg_pct"]) if avg_data["avg_pct"] is not None else 0

    cat_counts_raw = {
        row["category"]: row["total"]
        for row in active_qs.values("category").annotate(total=Count("id"))
    }
    nearby_cat_counts = {}
    for entry in nearby_entries:
        slug = entry["material"].category
        nearby_cat_counts[slug] = nearby_cat_counts.get(slug, 0) + 1

    circumference = 100.53
    offset_acc = 0.0
    category_breakdown = []
    max_cat_count = max(cat_counts_raw.values()) if cat_counts_raw else 1
    for cat in CATEGORY_META:
        slug = cat["slug"]
        cnt = cat_counts_raw.get(slug, 0)
        nearby_cnt = nearby_cat_counts.get(slug, 0)
        pct = round((cnt / listings_count) * 100) if listings_count > 0 else 0
        bar_pct = round((cnt / max_cat_count) * 100) if max_cat_count > 0 else 0
        seg_len = round((cnt / listings_count) * circumference, 2) if listings_count > 0 else 0.0
        category_breakdown.append(
            {
                **cat,
                "count": cnt,
                "nearby_count": nearby_cnt,
                "pct": pct,
                "bar_pct": bar_pct,
                "dash_len": seg_len,
                "dash_gap": round(circumference - seg_len, 2),
                "dash_offset": round(-offset_acc, 2),
            }
        )
        offset_acc += seg_len

    top_cat = max(category_breakdown, key=lambda c: c["count"]) if listings_count > 0 else None

    nearby_distances = [e["distance_km"] for e in nearby_entries if e["distance_km"] is not None]
    avg_km = round(sum(nearby_distances) / len(nearby_distances), 1) if nearby_distances else 0.0
    if nearby_distances:
        auto_avg_cost = round(max(float(VEHICLE_DEFAULTS["auto"]["min_fare"]), avg_km * float(VEHICLE_DEFAULTS["auto"]["per_km_rate"])))
        bike_avg_cost = round(max(float(VEHICLE_DEFAULTS["bike"]["min_fare"]), avg_km * float(VEHICLE_DEFAULTS["bike"]["per_km_rate"])))
        truck_avg_cost = round(max(float(VEHICLE_DEFAULTS["mini-truck"]["min_fare"]), avg_km * float(VEHICLE_DEFAULTS["mini-truck"]["per_km_rate"])))
    else:
        auto_avg_cost = 0
        bike_avg_cost = 0
        truck_avg_cost = 0
    vehicle_total = max(1, bike_avg_cost + auto_avg_cost + truck_avg_cost)
    bike_pct = round((bike_avg_cost / vehicle_total) * 100)
    auto_pct = round((auto_avg_cost / vehicle_total) * 100)
    truck_pct = max(1, 100 - bike_pct - auto_pct)
    vehicle_breakdown = [
        {"slug": "bike", "label": "Bike", "cost": bike_avg_cost, "pct": bike_pct, "color": "#4f9a62"},
        {"slug": "auto", "label": "Auto", "cost": auto_avg_cost, "pct": auto_pct, "color": "#c79a3b"},
        {"slug": "mini-truck", "label": "Mini-Truck", "cost": truck_avg_cost, "pct": truck_pct, "color": "#b5472f"},
    ]

    radius_pct = round((nearby_count / listings_count) * 100) if listings_count > 0 else 0
    ring_circumference = 226.19
    ring_dash = round((radius_pct / 100.0) * ring_circumference, 2)
    arc_total = 238.76
    arc_full_circle = 358.14
    arc_fill = round((radius_pct / 100.0) * arc_total, 2)

    map_pins = []
    for entry in (nearby_entries or all_entries)[:10]:
        loc = entry["location"]
        mat = entry["material"]
        if not loc:
            continue
        map_pins.append(
            {
                "id": mat.id,
                "title": mat.name,
                "price": float(mat.selling_price),
                "category": mat.get_category_display(),
                "lat": float(loc.lat),
                "lng": float(loc.lng),
                "address": loc.address,
                "distance_km": entry["distance_km"],
                "url": reverse("detail", args=[mat.id]),
            }
        )

    local_hour = timezone.localtime().hour
    context = {
        "greeting": _greeting_for_hour(local_hour),
        "featured_items": featured_items,
        "categories": category_breakdown,
        "vehicle_breakdown": vehicle_breakdown,
        "map_pins": map_pins,
        "stats": {
            "listings": listings_count,
            "nearby": nearby_count,
            "sellers": sellers_count,
            "radius": int(radius_km),
            "radius_pct": radius_pct,
            "ring_dash": ring_dash,
            "ring_circumference": ring_circumference,
            "arc_total": arc_total,
            "arc_full_circle": arc_full_circle,
            "arc_fill": arc_fill,
            "avg_savings": max(0, avg_savings),
            "avg_transport_cost": auto_avg_cost,
            "avg_km": avg_km,
            "top_category": top_cat["label"] if top_cat else "All Categories",
            "is_live": listings_count > 0,
        },
        "buyer_location": buyer_loc,
    }
    return render(request, "marketplace/home.html", context)


@never_cache
@require_GET
def browse_view(request):
    is_ajax = (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or request.GET.get("format") == "json"
    )
    if not request.user.is_authenticated:
        if is_ajax:
            return JsonResponse(
                {
                    "ok": False,
                    "error": "Please sign in to browse materials.",
                    "login_url": reverse("login"),
                },
                status=401,
            )
        return redirect_to_login(request.get_full_path())

    if hit_rate_limit("browse", f"user:{request.user.id}", limit=60, window_seconds=60):
        security_logger.warning("Browse rate limit exceeded user=%s ip=%s", request.user.id, get_client_ip(request))
        if is_ajax:
            return JsonResponse(
                {"ok": False, "error": "Too many search requests. Please wait a moment."},
                status=429,
            )
        return render(
            request,
            "marketplace/browse.html",
            {
                "page_obj": Paginator([], 12).get_page(1),
                "total_count": 0,
                "keyword": "",
                "selected_category": "",
                "selected_sort": "distance",
                "categories": Material.CATEGORY_CHOICES,
                "buyer_location": resolve_buyer_location(request),
                "rate_limited": True,
            },
            status=429,
        )

    buyer_loc = resolve_buyer_location(
        request,
        lat_param=request.GET.get("lat"),
        lng_param=request.GET.get("lng"),
        address_param=request.GET.get("address"),
    )
    keyword = request.GET.get("q", "").strip()[:80]
    category = request.GET.get("category", "").strip()
    sort = request.GET.get("sort", "distance").strip() or "distance"
    page = request.GET.get("page", 1)

    page_obj, total_count = search_materials(
        lat=buyer_loc["lat"],
        lng=buyer_loc["lng"],
        keyword=keyword,
        category=category,
        sort=sort,
        page=page,
        per_page=12,
    )

    map_pins = [
        {
            "id": item.material.id,
            "title": item.material.name,
            "price": float(item.material.selling_price),
            "category": item.material.get_category_display(),
            "lat": float(item.location.lat),
            "lng": float(item.location.lng),
            "address": item.location.address,
            "distance_km": item.road_km,
            "url": reverse("detail", args=[item.material.id]),
        }
        for item in page_obj.object_list
    ]

    results_payload = [
        {
            "id": item.material.id,
            "name": item.material.name,
            "category": item.material.category,
            "price": float(item.material.selling_price),
            "original_price": float(item.material.original_price),
            "unit_original_price": float(item.material.unit_original_price),
            "quantity": float(item.material.quantity),
            "unit": item.material.unit,
            "condition": item.material.condition,
            "distance_km": item.road_km,
            "image_urls": [img.display_url for img in item.material.images.all()],
            "seller_name": item.material.seller.name,
            "seller_phone": item.material.seller.phone,
            "status": item.material.status,
            "lat": float(item.location.lat),
            "lng": float(item.location.lng),
        }
        for item in page_obj.object_list
    ]

    if is_ajax:
        cards_html = "".join(
            render_to_string(
                "partials/listing_card.html",
                {"item": item, "show_distance": True},
                request=request,
            )
            for item in page_obj.object_list
        )
        return JsonResponse(
            {
                "ok": True,
                "results": results_payload,
                "count": total_count,
                "total_count": total_count,
                "page": page_obj.number,
                "pages": page_obj.paginator.num_pages,
                "num_pages": page_obj.paginator.num_pages,
                "has_next": page_obj.has_next(),
                "has_previous": page_obj.has_previous(),
                "buyer_location": buyer_loc,
                "map_pins": map_pins,
                "cards_html": cards_html,
            }
        )

    context = {
        "page_obj": page_obj,
        "total_count": total_count,
        "keyword": keyword,
        "selected_category": category,
        "selected_sort": sort,
        "categories": Material.CATEGORY_CHOICES,
        "buyer_location": buyer_loc,
        "map_pins": map_pins,
        "results_payload": results_payload,
        "vehicle_defaults": _serialize_vehicle_defaults(),
    }
    return render(request, "marketplace/browse.html", context)


@never_cache
@login_required
def sell_view(request):
    initial_loc = resolve_buyer_location(request)
    form = MaterialForm(
        request.POST or None,
        initial={"lat": initial_loc["lat"], "lng": initial_loc["lng"], "address": initial_loc["address"]},
    )
    image_errors = []

    if request.method == "POST":
        if not request.user.is_seller:
            messages.error(request, "Only Seller accounts can publish construction site materials.")
            return redirect("choose_role")
        if hit_rate_limit("sell_write", f"user:{request.user.id}", limit=20, window_seconds=600):
            security_logger.warning("Sell write rate limit exceeded user=%s ip=%s", request.user.id, get_client_ip(request))
            image_errors = ["Too many listing submissions. Please wait a few minutes."]
            return render(
                request,
                "marketplace/sell.html",
                {"form": form, "image_errors": image_errors, "is_edit": False, "existing_images": []},
                status=429,
            )
        files = request.FILES.getlist("images")
        image_fingerprints = []
        try:
            valid_files = validate_uploaded_images(
                files,
                existing_count=0,
                expected_category=request.POST.get("category"),
            )
            image_fingerprints = check_duplicate_third_party_images(valid_files, user=request.user)
        except ValidationError as exc:
            valid_files = []
            image_errors = list(exc.messages)

        if form.is_valid() and not image_errors:
            try:
                matched_site, pin_verified = verify_site_upload_authorization(
                    user=request.user,
                    lat=float(form.cleaned_data["lat"]),
                    lng=float(form.cleaned_data["lng"]),
                    site_pin=form.cleaned_data.get("site_authorization_pin", ""),
                    ip=get_client_ip(request),
                )
            except ValidationError as exc:
                image_errors.extend(exc.messages)
                if getattr(exc, "code", None) == "rate_limited":
                    return render(
                        request,
                        "marketplace/sell.html",
                        {"form": form, "image_errors": image_errors, "is_edit": False, "existing_images": []},
                        status=429,
                    )
            else:
                watermark_label = f"BuildBack • Seller #{request.user.id}"
                try:
                    uploaded_urls = [
                        upload_material_image(f, watermark_text=watermark_label)
                        for f in valid_files
                    ]
                except Exception as exc:
                    image_errors.append(str(exc))
                else:
                    with transaction.atomic():
                        material = form.save(commit=False)
                        material.seller = request.user
                        material.site = matched_site
                        material.site_pin_verified = pin_verified
                        if matched_site and not material.site_name:
                            material.site_name = matched_site.site_name
                        material.save()

                        for idx, url in enumerate(uploaded_urls):
                            sha_hex, dhash_hex = image_fingerprints[idx]
                            MaterialImage.objects.create(
                                material=material,
                                image_url=url,
                                position=idx,
                                sha256_hash=sha_hex,
                                perceptual_hash=dhash_hex,
                            )

                        Location.objects.update_or_create(
                            owner_type=Location.OWNER_MATERIAL,
                            owner_id=material.id,
                            defaults={
                                "lat": form.cleaned_data["lat"],
                                "lng": form.cleaned_data["lng"],
                                "address": form.cleaned_data.get("address", "").strip(),
                            },
                        )
                    security_logger.info(
                        "Material created id=%s seller=%s ip=%s",
                        material.id,
                        request.user.id,
                        get_client_ip(request),
                    )
                    messages.success(request, "Material listing published.")
                    return redirect("detail", pk=material.id)

    return render(
        request,
        "marketplace/sell.html",
        {
            "form": form,
            "image_errors": image_errors,
            "is_edit": False,
            "existing_images": [],
        },
    )


@never_cache
@login_required
def edit_material_view(request, pk):
    material = get_object_or_404(Material, pk=pk, seller=request.user)
    location = material.get_location()
    existing_images = list(material.images.order_by("position", "id"))
    image_errors = []

    initial = {}
    if location:
        initial = {"lat": location.lat, "lng": location.lng, "address": location.address}

    form = MaterialForm(request.POST or None, instance=material, initial=initial)

    if request.method == "POST":
        if not request.user.is_seller:
            messages.error(request, "Only Seller accounts can edit listings.")
            return redirect("choose_role")
        if hit_rate_limit("sell_write", f"user:{request.user.id}", limit=20, window_seconds=600):
            security_logger.warning("Edit write rate limit exceeded user=%s ip=%s", request.user.id, get_client_ip(request))
            image_errors = ["Too many listing updates. Please wait a few minutes."]
            return render(
                request,
                "marketplace/sell.html",
                {
                    "form": form,
                    "image_errors": image_errors,
                    "is_edit": True,
                    "material": material,
                    "existing_images": existing_images,
                },
                status=429,
            )
        keep_ids = {
            int(val)
            for val in request.POST.getlist("keep_image_ids")
            if str(val).isdigit()
        }
        kept_images = [img for img in existing_images if img.id in keep_ids]
        new_files = request.FILES.getlist("images")
        image_fingerprints = []

        try:
            valid_files = validate_uploaded_images(
                new_files,
                existing_count=len(kept_images),
                expected_category=request.POST.get("category") or material.category,
            )
            image_fingerprints = check_duplicate_third_party_images(
                valid_files,
                user=request.user,
                exclude_material_id=material.id,
            )
        except ValidationError as exc:
            valid_files = []
            image_errors = list(exc.messages)

        if form.is_valid() and not image_errors:
            try:
                matched_site, pin_verified = verify_site_upload_authorization(
                    user=request.user,
                    lat=float(form.cleaned_data["lat"]),
                    lng=float(form.cleaned_data["lng"]),
                    site_pin=form.cleaned_data.get("site_authorization_pin", ""),
                    ip=get_client_ip(request),
                )
            except ValidationError as exc:
                image_errors.extend(exc.messages)
                if getattr(exc, "code", None) == "rate_limited":
                    return render(
                        request,
                        "marketplace/sell.html",
                        {
                            "form": form,
                            "image_errors": image_errors,
                            "is_edit": True,
                            "material": material,
                            "existing_images": existing_images,
                        },
                        status=429,
                    )
            else:
                watermark_label = f"BuildBack • Seller #{request.user.id}"
                try:
                    new_urls = [
                        upload_material_image(f, watermark_text=watermark_label)
                        for f in valid_files
                    ]
                except Exception as exc:
                    image_errors.append(str(exc))
                else:
                    sold_so_far = material.sold_quantity
                    with transaction.atomic():
                        material = form.save(commit=False)
                        material.initial_quantity = sold_so_far + material.quantity
                        material.site = matched_site
                        material.site_pin_verified = pin_verified or material.site_pin_verified
                        if matched_site and not material.site_name:
                            material.site_name = matched_site.site_name
                        material.save()
                        material.images.exclude(id__in=[img.id for img in kept_images]).delete()
                        for idx, img in enumerate(kept_images):
                            if img.position != idx:
                                img.position = idx
                                img.save(update_fields=["position"])
                        offset = len(kept_images)
                        for idx, url in enumerate(new_urls):
                            sha_hex, dhash_hex = image_fingerprints[idx]
                            MaterialImage.objects.create(
                                material=material,
                                image_url=url,
                                position=offset + idx,
                                sha256_hash=sha_hex,
                                perceptual_hash=dhash_hex,
                            )
                        Location.objects.update_or_create(
                            owner_type=Location.OWNER_MATERIAL,
                            owner_id=material.id,
                            defaults={
                                "lat": form.cleaned_data["lat"],
                                "lng": form.cleaned_data["lng"],
                                "address": form.cleaned_data.get("address", "").strip(),
                            },
                        )
                    security_logger.info(
                        "Material updated id=%s seller=%s ip=%s",
                        material.id,
                        request.user.id,
                        get_client_ip(request),
                    )
                    messages.success(request, "Listing updated.")
                    return redirect("my_listings")

    return render(
        request,
        "marketplace/sell.html",
        {
            "form": form,
            "image_errors": image_errors,
            "is_edit": True,
            "material": material,
            "existing_images": existing_images,
        },
    )


@never_cache
@login_required
@require_GET
def detail_view(request, pk):
    material = get_object_or_404(
        Material.objects.select_related("seller").prefetch_related("images"),
        pk=pk,
    )
    mat_location = material.get_location()
    buyer_loc = resolve_buyer_location(
        request,
        lat_param=request.GET.get("lat"),
        lng_param=request.GET.get("lng"),
    )

    road_distance = None
    if mat_location:
        road_distance = get_road_distance(
            buyer_loc["lat"],
            buyer_loc["lng"],
            float(mat_location.lat),
            float(mat_location.lng),
        )

    return render(
        request,
        "marketplace/detail.html",
        {
            "material": material,
            "images": list(material.images.order_by("position", "id")),
            "location": mat_location,
            "buyer_location": buyer_loc,
            "road_distance": road_distance,
            "vehicle_defaults": _serialize_vehicle_defaults(),
        },
    )


@never_cache
@login_required
@require_GET
def my_listings_view(request):
    status_filter = request.GET.get("status", "all").strip().lower()
    if status_filter not in ("all", Material.STATUS_AVAILABLE, Material.STATUS_SOLD):
        status_filter = "all"

    all_qs = Material.objects.filter(seller=request.user)
    active_qs = all_qs.filter(status=Material.STATUS_AVAILABLE)
    active_count = active_qs.count()
    sold_count = all_qs.filter(status=Material.STATUS_SOLD).count()
    active_value = active_qs.aggregate(total=Sum("selling_price"))["total"] or 0
    avg_discount_data = all_qs.filter(original_price__gt=0).aggregate(
        avg_pct=Avg(
            Cast((F("original_price") - F("selling_price")) * 100.0 / F("original_price"), FloatField())
        )
    )
    avg_discount = round(avg_discount_data["avg_pct"]) if avg_discount_data["avg_pct"] is not None else 0

    qs = all_qs.prefetch_related("images").order_by("-created_at")
    if status_filter != "all":
        qs = qs.filter(status=status_filter)

    paginator = Paginator(qs, 12)
    page_obj = paginator.get_page(request.GET.get("page", 1))
    loc_map = {
        loc.owner_id: loc
        for loc in Location.objects.filter(
            owner_type=Location.OWNER_MATERIAL,
            owner_id__in=[m.id for m in page_obj.object_list],
        )
    }
    for mat in page_obj.object_list:
        mat.pickup_location = loc_map.get(mat.id)

    return render(
        request,
        "marketplace/my_listings.html",
        {
            "page_obj": page_obj,
            "loc_map": loc_map,
            "status_filter": status_filter,
            "dashboard": {
                "total_count": active_count + sold_count,
                "active_count": active_count,
                "sold_count": sold_count,
                "active_value": active_value,
                "avg_discount": max(0, avg_discount),
            },
        },
    )


@login_required
@require_POST
def mark_sold_view(request, pk):
    material = get_object_or_404(Material, pk=pk, seller=request.user)
    material.status = Material.STATUS_SOLD
    material.save(update_fields=["status"])
    security_logger.info("Material marked sold id=%s seller=%s", material.id, request.user.id)
    messages.success(request, f"'{material.name}' marked as sold.")
    return redirect("my_listings")


@login_required
@require_POST
def delete_material_view(request, pk):
    material = get_object_or_404(Material, pk=pk, seller=request.user)
    mat_id = material.id
    name = material.name
    with transaction.atomic():
        Location.objects.filter(owner_type=Location.OWNER_MATERIAL, owner_id=material.id).delete()
        material.delete()
    security_logger.info("Material deleted id=%s seller=%s", mat_id, request.user.id)
    messages.info(request, f"Deleted listing '{name}'.")
    return redirect("my_listings")


@require_POST
def calculator_estimate_view(request):
    if not request.user.is_authenticated:
        return JsonResponse(
            {
                "ok": False,
                "error": "Please sign in to calculate transport savings.",
                "login_url": reverse("login"),
            },
            status=401,
        )

    if hit_rate_limit("calc", f"user:{request.user.id}", limit=30, window_seconds=60):
        security_logger.warning("Calculator rate limit exceeded user=%s ip=%s", request.user.id, get_client_ip(request))
        return JsonResponse(
            {"ok": False, "error": "Too many estimate requests. Please wait a minute."},
            status=429,
        )

    if request.content_type and "application/json" in request.content_type:
        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)
        if not isinstance(payload, dict):
            return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)
    else:
        payload = request.POST

    material_id = payload.get("material_id") or payload.get("listing_id")
    if not material_id:
        return JsonResponse({"ok": False, "error": "material_id is required."}, status=400)
    try:
        material_pk = int(material_id)
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "material_id must be a valid integer."}, status=400)
    if material_pk <= 0:
        return JsonResponse({"ok": False, "error": "material_id must be a positive integer."}, status=400)

    material = get_object_or_404(Material, pk=material_pk)
    if material.status != Material.STATUS_AVAILABLE:
        return JsonResponse({"ok": False, "error": "This material has already been marked as sold."}, status=400)

    mat_location = material.get_location()
    if not mat_location:
        return JsonResponse({"ok": False, "error": "Listing location is missing."}, status=400)

    buyer_loc = resolve_buyer_location(
        request,
        lat_param=payload.get("buyer_lat"),
        lng_param=payload.get("buyer_lng"),
    )
    road = get_road_distance(
        buyer_loc["lat"],
        buyer_loc["lng"],
        float(mat_location.lat),
        float(mat_location.lng),
    )

    qty_param = payload.get("quantity_needed")
    if qty_param in (None, ""):
        qty_param = payload.get("quantity", material.quantity)

    new_unit_param = payload.get("new_unit_price")
    if new_unit_param in (None, ""):
        new_unit_param = payload.get("new_price_per_unit")

    try:
        result = calculate_estimate(
            quantity_needed=qty_param,
            available_quantity=material.quantity,
            listing_selling_price=material.selling_price,
            listing_original_price=material.original_price,
            road_distance_km=road.km,
            vehicle=payload.get("vehicle", "auto"),
            per_km_rate=payload.get("per_km_rate"),
            min_fare=payload.get("min_fare"),
            new_unit_price=new_unit_param,
        )
    except ValueError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)

    est_dict = result.to_dict()
    return JsonResponse(
        {
            "ok": True,
            "estimate": est_dict,
            "distance_km": est_dict["road_distance_km"],
            "transport_charge": est_dict["transport_cost"],
            "material_cost": est_dict["material_cost"],
            "total_cost": est_dict["total_cost"],
            "savings_amount": est_dict["savings_amount"],
            "savings_percent": est_dict["savings_percent"],
            "verdict": "worth" if result.is_worth_buying else "not_worth",
            "duration_minutes": road.minutes,
            "distance_source": road.source,
            "buyer_location": buyer_loc,
        }
    )


@never_cache
def register_view(request):
    if request.user.is_authenticated:
        return redirect("home")

    ip = get_client_ip(request)
    if request.method == "POST" and hit_rate_limit("register", f"ip:{ip}", limit=5, window_seconds=600):
        security_logger.warning("Registration rate limit exceeded ip=%s", ip)
        form = RegisterForm(request.POST)
        form.add_error(None, "Too many registration attempts from this network. Please wait a few minutes.")
        return render(request, "marketplace/register.html", {"form": form}, status=429)

    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        security_logger.info("User registered id=%s ip=%s", user.id, ip)
        messages.success(request, f"Welcome to BuildBack, {user.name}! Choose what you'd like to do.")
        return redirect("choose_role")

    return render(request, "marketplace/register.html", {"form": form})


@never_cache
@login_required
def choose_role_view(request):
    form = RoleChoiceForm(request.POST or None, initial={"role": request.user.role})
    if request.method == "POST" and form.is_valid():
        role = form.cleaned_data["role"]
        if request.user.role != role:
            request.user.role = role
            request.user.save(update_fields=["role"])
            security_logger.info("User switched role id=%s role=%s", request.user.id, role)
        if role == User.ROLE_SELLER:
            messages.success(request, "You're ready to sell surplus materials.")
            return redirect("sell")
        messages.success(request, "You're ready to browse and buy nearby materials.")
        return redirect("browse")

    return render(request, "marketplace/choose_role.html", {"form": form})


@never_cache
def login_view(request):
    if request.user.is_authenticated:
        return redirect("home")

    next_url = request.POST.get("next") or request.GET.get("next") or ""
    ip = get_client_ip(request)
    raw_ident = (request.POST.get("email") or "").strip()
    submitted_ident = (
        raw_ident.lower()
        if "@" in raw_ident
        else (normalize_phone_digits(raw_ident) or raw_ident.lower())
    )

    if request.method == "POST":
        acct_key = f"{ip}:{submitted_ident}"
        if is_rate_limited("login_acct", acct_key, limit=5) or is_rate_limited("login_ip", ip, limit=15):
            security_logger.warning("Login lockout triggered ident=%s ip=%s", submitted_ident, ip)
            form = LoginForm(request.POST, request=request)
            form.add_error(None, "Too many failed sign-in attempts. Please wait 5 minutes and try again.")
            return render(request, "marketplace/login.html", {"form": form, "next": next_url}, status=429)

    form = LoginForm(request.POST or None, request=request)
    if request.method == "POST":
        if form.is_valid():
            user = form.get_user()
            clear_rate_limit("login_acct", f"{ip}:{user.email}")
            clear_rate_limit("login_acct", f"{ip}:{normalize_phone_digits(user.phone)}")
            clear_rate_limit("login_ip", ip)
            login(request, user)
            security_logger.info("User signed in id=%s ip=%s", user.id, ip)
            messages.success(request, f"Signed in as {user.name}.")
            if next_url and url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect("home")
        if submitted_ident:
            record_failure("login_acct", f"{ip}:{submitted_ident}", window_seconds=300)
        record_failure("login_ip", ip, window_seconds=300)
        security_logger.warning("Failed sign-in attempt ident=%s ip=%s", submitted_ident, ip)

    return render(request, "marketplace/login.html", {"form": form, "next": next_url})


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        security_logger.info("User signed out id=%s ip=%s", request.user.id, get_client_ip(request))
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("home")


@never_cache
def forgot_password_view(request):
    if request.user.is_authenticated:
        return redirect("home")

    ip = get_client_ip(request)
    if request.method == "POST" and hit_rate_limit("pwd_reset", f"ip:{ip}", limit=5, window_seconds=600):
        security_logger.warning("Password reset rate limit exceeded ip=%s", ip)
        form = TransactionalPasswordResetForm(request.POST)
        form.add_error(None, "Too many reset requests. Please wait a few minutes and try again.")
        return render(request, "marketplace/password_reset.html", {"form": form}, status=429)

    form = TransactionalPasswordResetForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].strip().lower()
        if hit_rate_limit("pwd_reset_email", email, limit=5, window_seconds=900):
            security_logger.warning("Password reset per-email rate limit exceeded email=%s ip=%s", email, ip)
            form.add_error(None, "Too many reset requests for this email. Please wait 15 minutes and try again.")
            return render(request, "marketplace/password_reset.html", {"form": form}, status=429)
        form.save(
            request=request,
            use_https=request.is_secure(),
            email_template_name="marketplace/emails/password_reset_email.txt",
            subject_template_name="marketplace/emails/password_reset_subject.txt",
        )
        security_logger.info("Password reset requested email=%s ip=%s", email, ip)
        return redirect("password_reset_done")

    return render(request, "marketplace/password_reset.html", {"form": form})


@never_cache
@require_GET
def forgot_password_done_view(request):
    return render(request, "marketplace/password_reset_done.html")


@method_decorator(sensitive_post_parameters(), name="dispatch")
@method_decorator(never_cache, name="dispatch")
class ResetPasswordConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "marketplace/password_reset_confirm.html"
    success_url = reverse_lazy("password_reset_complete")

    def dispatch(self, request, *args, **kwargs):
        if request.method == "POST":
            ip = get_client_ip(request)
            uidb64 = str(kwargs.get("uidb64") or "")
            if hit_rate_limit("pwd_confirm_ip", ip, limit=10, window_seconds=600) or (
                uidb64 and hit_rate_limit("pwd_confirm_uid", uidb64, limit=5, window_seconds=600)
            ):
                security_logger.warning("Password reset confirm rate limit exceeded ip=%s uid=%s", ip, uidb64)
                return render(
                    request,
                    self.template_name,
                    {"form": None, "validlink": False, "rate_limited": True},
                    status=429,
                )
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        response = super().form_valid(form)
        security_logger.info("Password reset completed user=%s ip=%s", form.user.id, get_client_ip(self.request))
        return response


@method_decorator(never_cache, name="dispatch")
class ResetPasswordCompleteView(auth_views.PasswordResetCompleteView):
    template_name = "marketplace/password_reset_complete.html"
