import json

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, F, FloatField
from django.db.models.functions import Cast
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST

from .forms import LoginForm, MaterialForm, RegisterForm, RoleChoiceForm
from .models import Location, Material, MaterialImage, User
from .services.calculator import VEHICLE_DEFAULTS, calculate_estimate
from .services.cloudinary_service import upload_material_image, validate_uploaded_images
from .services.distance import get_road_distance, haversine_km
from .services.search import resolve_buyer_location, search_materials

CATEGORY_META = [
    {"slug": Material.CATEGORY_TILES, "label": "Tiles & Stone", "subtitle": "Vitrified, ceramic, marble slabs"},
    {"slug": Material.CATEGORY_CEMENT, "label": "Cement & Mortar", "subtitle": "Unopened bags, adhesives, putty"},
    {"slug": Material.CATEGORY_BRICKS, "label": "Bricks & Blocks", "subtitle": "Red clay, AAC blocks, pavers"},
    {"slug": Material.CATEGORY_STEEL, "label": "Steel & Rebar", "subtitle": "TMT bars, structural angles, sheets"},
    {"slug": Material.CATEGORY_PIPES, "label": "Pipes & Fittings", "subtitle": "CPVC, UPVC, GI conduits & valves"},
    {"slug": Material.CATEGORY_OTHER, "label": "Timber & Other", "subtitle": "Plywood, paint, electricals, glass"},
]


def _serialize_vehicle_defaults():
    return {
        key: {
            "label": val["label"],
            "per_km_rate": float(val["per_km_rate"]),
            "min_fare": float(val["min_fare"]),
        }
        for key, val in VEHICLE_DEFAULTS.items()
    }


@require_GET
def home_view(request):
    buyer_loc = resolve_buyer_location(request)
    newest_materials = list(
        Material.objects.filter(status=Material.STATUS_AVAILABLE)
        .select_related("seller")
        .prefetch_related("images")[:4]
    )
    mat_ids = [m.id for m in newest_materials]
    locations = {
        loc.owner_id: loc
        for loc in Location.objects.filter(owner_type=Location.OWNER_MATERIAL, owner_id__in=mat_ids)
    }

    featured_items = []
    for mat in newest_materials:
        loc = locations.get(mat.id)
        dist_km = None
        if loc:
            dist_km = round(
                haversine_km(buyer_loc["lat"], buyer_loc["lng"], float(loc.lat), float(loc.lng)),
                1,
            )
        featured_items.append({"material": mat, "location": loc, "distance_km": dist_km})

    active_qs = Material.objects.filter(status=Material.STATUS_AVAILABLE)
    listings_count = active_qs.count()
    sellers_count = User.objects.filter(role=User.ROLE_SELLER).count()
    avg_data = active_qs.filter(original_price__gt=0).aggregate(
        avg_pct=Avg(
            Cast((F("original_price") - F("selling_price")) * 100.0 / F("original_price"), FloatField())
        )
    )
    avg_savings = round(avg_data["avg_pct"]) if avg_data["avg_pct"] is not None else 42

    context = {
        "featured_items": featured_items,
        "categories": CATEGORY_META,
        "stats": {
            "listings": listings_count or 24,
            "sellers": sellers_count or 12,
            "radius": int(getattr(settings, "SEARCH_RADIUS_KM", 20)),
            "avg_savings": max(0, avg_savings),
            "is_live": listings_count > 0,
        },
        "buyer_location": buyer_loc,
    }
    return render(request, "marketplace/home.html", context)


@require_GET
def browse_view(request):
    buyer_loc = resolve_buyer_location(
        request,
        lat_param=request.GET.get("lat"),
        lng_param=request.GET.get("lng"),
        address_param=request.GET.get("address"),
    )
    keyword = request.GET.get("q", "").strip()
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

    is_ajax = (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or request.GET.get("format") == "json"
    )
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
                "total_count": total_count,
                "page": page_obj.number,
                "num_pages": page_obj.paginator.num_pages,
                "has_next": page_obj.has_next(),
                "has_previous": page_obj.has_previous(),
                "buyer_location": buyer_loc,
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
    }
    return render(request, "marketplace/browse.html", context)


@login_required
def sell_view(request):
    initial_loc = resolve_buyer_location(request)
    form = MaterialForm(
        request.POST or None,
        initial={"lat": initial_loc["lat"], "lng": initial_loc["lng"], "address": initial_loc["address"]},
    )
    image_errors = []

    if request.method == "POST":
        files = request.FILES.getlist("images")
        try:
            valid_files = validate_uploaded_images(files, existing_count=0)
        except ValidationError as exc:
            valid_files = []
            image_errors = list(exc.messages)

        if form.is_valid() and not image_errors:
            try:
                uploaded_urls = [upload_material_image(f) for f in valid_files]
            except Exception as exc:
                image_errors.append(str(exc))
            else:
                with transaction.atomic():
                    material = form.save(commit=False)
                    material.seller = request.user
                    material.save()

                    for idx, url in enumerate(uploaded_urls):
                        MaterialImage.objects.create(
                            material=material,
                            image_url=url,
                            position=idx,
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
        keep_ids = {
            int(val)
            for val in request.POST.getlist("keep_image_ids")
            if str(val).isdigit()
        }
        kept_images = [img for img in existing_images if img.id in keep_ids]
        new_files = request.FILES.getlist("images")

        try:
            valid_files = validate_uploaded_images(new_files, existing_count=len(kept_images))
        except ValidationError as exc:
            valid_files = []
            image_errors = list(exc.messages)

        if form.is_valid() and not image_errors:
            try:
                new_urls = [upload_material_image(f) for f in valid_files]
            except Exception as exc:
                image_errors.append(str(exc))
            else:
                with transaction.atomic():
                    material = form.save()
                    material.images.exclude(id__in=[img.id for img in kept_images]).delete()
                    for idx, img in enumerate(kept_images):
                        if img.position != idx:
                            img.position = idx
                            img.save(update_fields=["position"])
                    offset = len(kept_images)
                    for idx, url in enumerate(new_urls):
                        MaterialImage.objects.create(
                            material=material,
                            image_url=url,
                            position=offset + idx,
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
            "vehicle_defaults_json": json.dumps(_serialize_vehicle_defaults()),
            "vehicle_defaults": _serialize_vehicle_defaults(),
        },
    )


@login_required
@require_GET
def my_listings_view(request):
    qs = (
        Material.objects.filter(seller=request.user)
        .prefetch_related("images")
        .order_by("-created_at")
    )
    paginator = Paginator(qs, 12)
    page_obj = paginator.get_page(request.GET.get("page", 1))
    loc_map = {
        loc.owner_id: loc
        for loc in Location.objects.filter(
            owner_type=Location.OWNER_MATERIAL,
            owner_id__in=[m.id for m in page_obj.object_list],
        )
    }
    return render(
        request,
        "marketplace/my_listings.html",
        {
            "page_obj": page_obj,
            "loc_map": loc_map,
        },
    )


@login_required
@require_POST
def mark_sold_view(request, pk):
    material = get_object_or_404(Material, pk=pk, seller=request.user)
    material.status = Material.STATUS_SOLD
    material.save(update_fields=["status"])
    messages.success(request, f"'{material.name}' marked as sold.")
    return redirect("my_listings")


@login_required
@require_POST
def delete_material_view(request, pk):
    material = get_object_or_404(Material, pk=pk, seller=request.user)
    name = material.name
    with transaction.atomic():
        Location.objects.filter(owner_type=Location.OWNER_MATERIAL, owner_id=material.id).delete()
        material.delete()
    messages.info(request, f"Deleted listing '{name}'.")
    return redirect("my_listings")


@require_POST
def calculator_estimate_view(request):
    if request.content_type and "application/json" in request.content_type:
        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)
    else:
        payload = request.POST

    material_id = payload.get("material_id")
    if not material_id:
        return JsonResponse({"ok": False, "error": "material_id is required."}, status=400)

    material = get_object_or_404(Material, pk=material_id)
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

    try:
        result = calculate_estimate(
            quantity_needed=payload.get("quantity_needed", material.quantity),
            available_quantity=material.quantity,
            listing_selling_price=material.selling_price,
            listing_original_price=material.original_price,
            road_distance_km=road.km,
            vehicle=payload.get("vehicle", "auto"),
            per_km_rate=payload.get("per_km_rate"),
            min_fare=payload.get("min_fare"),
            new_unit_price=payload.get("new_unit_price"),
        )
    except ValueError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)

    return JsonResponse(
        {
            "ok": True,
            "estimate": result.to_dict(),
            "duration_minutes": road.minutes,
            "distance_source": road.source,
            "buyer_location": buyer_loc,
        }
    )


def register_view(request):
    if request.user.is_authenticated:
        return redirect("home")

    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, f"Welcome to BuildBack, {user.name}! Choose what you'd like to do.")
        return redirect("choose_role")

    return render(request, "marketplace/register.html", {"form": form})


@login_required
def choose_role_view(request):
    form = RoleChoiceForm(request.POST or None, initial={"role": request.user.role})
    if request.method == "POST" and form.is_valid():
        role = form.cleaned_data["role"]
        if request.user.role != role:
            request.user.role = role
            request.user.save(update_fields=["role"])
        if role == User.ROLE_SELLER:
            messages.success(request, "You're ready to sell surplus materials.")
            return redirect("sell")
        messages.success(request, "You're ready to browse and buy nearby materials.")
        return redirect("browse")

    return render(request, "marketplace/choose_role.html", {"form": form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect("home")

    next_url = request.POST.get("next") or request.GET.get("next") or ""
    form = LoginForm(request.POST or None, request=request)
    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        login(request, user)
        messages.success(request, f"Signed in as {user.name}.")
        if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
            return redirect(next_url)
        return redirect("home")

    return render(request, "marketplace/login.html", {"form": form, "next": next_url})


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("home")
