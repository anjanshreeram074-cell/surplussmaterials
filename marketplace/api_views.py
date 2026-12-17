import json
from functools import wraps
from urllib.parse import urlparse

from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import DatabaseError, connection, transaction
from django.db.models import Avg, Count, F, FloatField, Sum
from django.db.models.functions import Cast
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST

from .forms import (
    LoginForm,
    MaterialForm,
    RegisterForm,
    RoleChoiceForm,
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
from .services.calculator import VEHICLE_DEFAULTS
from .services.cloudinary_service import upload_material_image, validate_uploaded_images
from .services.distance import get_road_distance, haversine_km
from .services.search import resolve_buyer_location, search_materials
from .views import CATEGORY_META, _greeting_for_hour, _serialize_vehicle_defaults, calculator_estimate_view


def _parse_json_body(request):
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _api_login_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"ok": False, "error": "Authentication required."}, status=401)
        return view_func(request, *args, **kwargs)

    return _wrapped


def _serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "whatsapp_digits": user.whatsapp_digits,
        "role": user.role,
        "role_display": user.get_role_display(),
        "is_seller": user.is_seller,
        "is_buyer": user.is_buyer,
    }


def _serialize_material_item(mat: Material, loc: Location = None, *, distance_km=None, duration_minutes=None, include_contact=True) -> dict:
    can_contact = include_contact and mat.status == Material.STATUS_AVAILABLE
    return {
        "id": mat.id,
        "name": mat.name,
        "category": mat.category,
        "category_display": mat.get_category_display(),
        "quantity": float(mat.quantity),
        "unit": mat.unit,
        "original_price": float(mat.original_price),
        "selling_price": float(mat.selling_price),
        "price": float(mat.selling_price),
        "unit_selling_price": float(mat.unit_selling_price),
        "unit_original_price": float(mat.unit_original_price),
        "savings_percent": float(mat.savings_percent),
        "condition": mat.condition,
        "status": mat.status,
        "status_display": mat.get_status_display(),
        "created_at": mat.created_at.isoformat(),
        "display_image_url": mat.display_image_url,
        "images": [{"id": img.id, "url": img.display_url, "position": img.position} for img in mat.images.all()],
        "location": {
            "lat": float(loc.lat),
            "lng": float(loc.lng),
            "address": loc.address,
        }
        if loc
        else None,
        "distance_km": distance_km,
        "duration_minutes": duration_minutes,
        "seller": {
            "id": mat.seller.id,
            "name": mat.seller.name,
            "phone": mat.seller.phone if can_contact else "",
            "whatsapp_digits": mat.seller.whatsapp_digits if can_contact else "",
        },
    }


def _public_config() -> dict:
    return {
        "currency_symbol": getattr(settings, "CURRENCY_SYMBOL", "₹"),
        "search_radius_km": float(getattr(settings, "SEARCH_RADIUS_KM", 20)),
        "google_maps_api_key": getattr(settings, "GOOGLE_MAPS_API_KEY", ""),
        "default_location": getattr(settings, "DEFAULT_LOCATION", {}),
        "contact_email": getattr(settings, "CONTACT_EMAIL", ""),
        "contact_phone": getattr(settings, "CONTACT_PHONE", ""),
        "contact_address": getattr(settings, "CONTACT_ADDRESS", ""),
    }


@never_cache
@require_GET
def api_health_view(request):
    try:
        connection.ensure_connection()
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse({"ok": False, "status": "unhealthy", "database": "unavailable"}, status=503)

    return JsonResponse({"ok": True, "status": "healthy", "database": connection.vendor})


@never_cache
@ensure_csrf_cookie
@require_GET
def api_csrf_view(request):
    return JsonResponse({"ok": True, "config": _public_config()})


@never_cache
@ensure_csrf_cookie
@require_GET
def api_me_view(request):
    if not request.user.is_authenticated:
        return JsonResponse({"ok": False, "error": "Authentication required.", "config": _public_config()}, status=401)
    browse_count = Material.objects.filter(status=Material.STATUS_AVAILABLE).count()
    my_listings_count = Material.objects.filter(seller=request.user).count()
    return JsonResponse(
        {
            "ok": True,
            "user": _serialize_user(request.user),
            "counts": {
                "browse": browse_count,
                "my_listings": my_listings_count,
            },
            "config": _public_config(),
        }
    )


@sensitive_post_parameters()
@never_cache
@require_POST
def api_login_view(request):
    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    ip = get_client_ip(request)
    raw_ident = str(payload.get("email") or payload.get("identifier") or "").strip()
    submitted_ident = (
        raw_ident.lower()
        if "@" in raw_ident
        else (normalize_phone_digits(raw_ident) or raw_ident.lower())
    )

    acct_key = f"{ip}:{submitted_ident}"
    if is_rate_limited("login_acct", acct_key, limit=5) or is_rate_limited("login_ip", ip, limit=15):
        security_logger.warning("API login lockout triggered ident=%s ip=%s", submitted_ident, ip)
        return JsonResponse(
            {"ok": False, "error": "Too many failed sign-in attempts. Please wait 5 minutes and try again."},
            status=429,
        )

    form = LoginForm(
        data={"email": raw_ident, "password": payload.get("password") or ""},
        request=request,
    )
    if form.is_valid():
        user = form.get_user()
        clear_rate_limit("login_acct", f"{ip}:{user.email}")
        clear_rate_limit("login_acct", f"{ip}:{normalize_phone_digits(user.phone)}")
        clear_rate_limit("login_ip", ip)
        login(request, user)
        security_logger.info("API user signed in id=%s ip=%s", user.id, ip)
        return JsonResponse({"ok": True, "user": _serialize_user(user)})

    if submitted_ident:
        record_failure("login_acct", f"{ip}:{submitted_ident}", window_seconds=300)
    record_failure("login_ip", ip, window_seconds=300)
    security_logger.warning("API failed sign-in attempt ident=%s ip=%s", submitted_ident, ip)
    err_msg = " ".join(form.non_field_errors()) or "Invalid email/phone or password."
    return JsonResponse({"ok": False, "error": err_msg, "errors": form.errors}, status=400)


@sensitive_post_parameters()
@never_cache
@require_POST
def api_register_view(request):
    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    ip = get_client_ip(request)
    if hit_rate_limit("register", f"ip:{ip}", limit=5, window_seconds=600):
        security_logger.warning("API registration rate limit exceeded ip=%s", ip)
        return JsonResponse(
            {"ok": False, "error": "Too many registration attempts from this network. Please wait a few minutes."},
            status=429,
        )

    form = RegisterForm(data=payload)
    if form.is_valid():
        user = form.save()
        login(request, user)
        security_logger.info("API user registered id=%s ip=%s", user.id, ip)
        return JsonResponse({"ok": True, "user": _serialize_user(user), "next": "/choose-role"}, status=201)

    return JsonResponse({"ok": False, "error": "Please fix the highlighted errors.", "errors": form.errors}, status=400)


@never_cache
@_api_login_required
@require_POST
def api_choose_role_view(request):
    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    if hit_rate_limit("choose_role", f"user:{request.user.id}", limit=20, window_seconds=600):
        return JsonResponse({"ok": False, "error": "Too many role updates. Please wait a moment."}, status=429)

    form = RoleChoiceForm(data={"role": payload.get("role", "")})
    if form.is_valid():
        role = form.cleaned_data["role"]
        if request.user.role != role:
            request.user.role = role
            request.user.save(update_fields=["role"])
            security_logger.info("API user switched role id=%s role=%s", request.user.id, role)
        return JsonResponse(
            {
                "ok": True,
                "user": _serialize_user(request.user),
                "redirect": "/sell" if role == User.ROLE_SELLER else "/browse",
            }
        )

    return JsonResponse({"ok": False, "error": "Please select buyer or seller.", "errors": form.errors}, status=400)


@never_cache
@require_POST
def api_logout_view(request):
    if request.user.is_authenticated:
        security_logger.info("API user signed out id=%s ip=%s", request.user.id, get_client_ip(request))
    logout(request)
    return JsonResponse({"ok": True})


@never_cache
@require_POST
def api_forgot_password_view(request):
    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    ip = get_client_ip(request)
    if hit_rate_limit("pwd_reset", f"ip:{ip}", limit=5, window_seconds=600):
        security_logger.warning("API password reset rate limit exceeded ip=%s", ip)
        return JsonResponse(
            {"ok": False, "error": "Too many reset requests. Please wait a few minutes."},
            status=429,
        )

    form = PasswordResetForm(data={"email": (payload.get("email") or "").strip()})
    if form.is_valid():
        email = form.cleaned_data["email"].strip().lower()
        frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:3000").strip()
        parsed_frontend = urlparse(frontend_url if "://" in frontend_url else f"https://{frontend_url}")
        frontend_domain = parsed_frontend.netloc or frontend_url.replace("https://", "").replace("http://", "")
        use_https = parsed_frontend.scheme == "https" or request.is_secure()
        form.save(
            request=request,
            use_https=use_https,
            domain_override=frontend_domain,
            email_template_name="marketplace/emails/password_reset_email.txt",
            subject_template_name="marketplace/emails/password_reset_subject.txt",
        )
        security_logger.info("API password reset requested email=%s ip=%s", email, ip)
        return JsonResponse({"ok": True})

    return JsonResponse({"ok": False, "error": "Enter a valid email address.", "errors": form.errors}, status=400)


@sensitive_post_parameters()
@never_cache
@require_POST
def api_reset_password_confirm_view(request):
    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    uidb64 = str(payload.get("uidb64") or "")
    token = str(payload.get("token") or "")
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    if user is None or not default_token_generator.check_token(user, token):
        return JsonResponse({"ok": False, "error": "Reset link is invalid or expired."}, status=400)

    form = SetPasswordForm(
        user,
        data={
            "new_password1": payload.get("new_password1") or "",
            "new_password2": payload.get("new_password2") or "",
        },
    )
    if form.is_valid():
        form.save()
        security_logger.info("API password reset completed user=%s ip=%s", user.id, get_client_ip(request))
        return JsonResponse({"ok": True})

    return JsonResponse({"ok": False, "error": "Please fix the password errors.", "errors": form.errors}, status=400)


@never_cache
@_api_login_required
@require_GET
def api_dashboard_view(request):
    buyer_loc = resolve_buyer_location(
        request,
        lat_param=request.GET.get("lat"),
        lng_param=request.GET.get("lng"),
        address_param=request.GET.get("address"),
    )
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
            dist_km = round(haversine_km(buyer_loc["lat"], buyer_loc["lng"], float(loc.lat), float(loc.lng)), 1)
        entry = (mat, loc, dist_km)
        all_entries.append(entry)
        if dist_km is not None and dist_km <= radius_km:
            nearby_entries.append(entry)

    featured_entries = (nearby_entries or all_entries)[:6]
    listings_count = len(active_materials)
    nearby_count = len(nearby_entries)
    sellers_count = User.objects.filter(role=User.ROLE_SELLER).count()

    active_qs = Material.objects.filter(status=Material.STATUS_AVAILABLE)
    avg_data = active_qs.filter(original_price__gt=0).aggregate(
        avg_pct=Avg(Cast((F("original_price") - F("selling_price")) * 100.0 / F("original_price"), FloatField()))
    )
    avg_savings = round(avg_data["avg_pct"]) if avg_data["avg_pct"] is not None else 0

    cat_counts_raw = {
        row["category"]: row["total"]
        for row in active_qs.values("category").annotate(total=Count("id"))
    }
    nearby_cat_counts = {}
    for mat, _loc, _dist in nearby_entries:
        nearby_cat_counts[mat.category] = nearby_cat_counts.get(mat.category, 0) + 1

    circumference = 100.53
    offset_acc = 0.0
    category_breakdown = []
    for cat in CATEGORY_META:
        slug = cat["slug"]
        cnt = cat_counts_raw.get(slug, 0)
        pct = round((cnt / listings_count) * 100) if listings_count > 0 else 0
        seg_len = round((cnt / listings_count) * circumference, 2) if listings_count > 0 else 0.0
        category_breakdown.append(
            {
                **cat,
                "count": cnt,
                "nearby_count": nearby_cat_counts.get(slug, 0),
                "pct": pct,
                "dash_len": seg_len,
                "dash_gap": round(circumference - seg_len, 2),
                "dash_offset": round(-offset_acc, 2),
            }
        )
        offset_acc += seg_len

    top_cat = max(category_breakdown, key=lambda c: c["count"]) if listings_count > 0 else None
    nearby_distances = [d for _m, _l, d in nearby_entries if d is not None]
    avg_km = round(sum(nearby_distances) / len(nearby_distances), 1) if nearby_distances else 0.0
    if nearby_distances:
        auto_avg_cost = round(max(float(VEHICLE_DEFAULTS["auto"]["min_fare"]), avg_km * float(VEHICLE_DEFAULTS["auto"]["per_km_rate"])))
        bike_avg_cost = round(max(float(VEHICLE_DEFAULTS["bike"]["min_fare"]), avg_km * float(VEHICLE_DEFAULTS["bike"]["per_km_rate"])))
        truck_avg_cost = round(max(float(VEHICLE_DEFAULTS["mini-truck"]["min_fare"]), avg_km * float(VEHICLE_DEFAULTS["mini-truck"]["per_km_rate"])))
    else:
        auto_avg_cost = 0
        bike_avg_cost = 0
        truck_avg_cost = 0

    radius_pct = round((nearby_count / listings_count) * 100) if listings_count > 0 else 0

    return JsonResponse(
        {
            "ok": True,
            "greeting": _greeting_for_hour(timezone.localtime().hour),
            "buyer_location": buyer_loc,
            "stats": {
                "listings": listings_count,
                "nearby": nearby_count,
                "sellers": sellers_count,
                "radius": int(radius_km),
                "radius_pct": radius_pct,
                "avg_savings": max(0, avg_savings),
                "avg_transport_cost": auto_avg_cost,
                "avg_km": avg_km,
                "top_category": top_cat["label"] if top_cat else "All Categories",
            },
            "vehicle_breakdown": [
                {"slug": "bike", "label": "Bike", "cost": bike_avg_cost},
                {"slug": "auto", "label": "Auto", "cost": auto_avg_cost},
                {"slug": "mini-truck", "label": "Mini-Truck", "cost": truck_avg_cost},
            ],
            "categories": category_breakdown,
            "featured_items": [
                _serialize_material_item(mat, loc, distance_km=dist)
                for mat, loc, dist in featured_entries
            ],
        }
    )


@never_cache
@_api_login_required
def api_materials_collection_view(request):
    if request.method == "GET":
        if hit_rate_limit("browse", f"user:{request.user.id}", limit=60, window_seconds=60):
            return JsonResponse({"ok": False, "error": "Too many search requests. Please wait a moment."}, status=429)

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

        results = [
            _serialize_material_item(
                item.material,
                item.location,
                distance_km=item.road_km,
                duration_minutes=item.duration_minutes,
            )
            for item in page_obj.object_list
        ]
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
                "url": f"/materials/{item.material.id}",
            }
            for item in page_obj.object_list
        ]
        return JsonResponse(
            {
                "ok": True,
                "results": results,
                "count": total_count,
                "page": page_obj.number,
                "pages": page_obj.paginator.num_pages,
                "has_next": page_obj.has_next(),
                "has_previous": page_obj.has_previous(),
                "buyer_location": buyer_loc,
                "map_pins": map_pins,
                "categories": [{"slug": slug, "label": label} for slug, label in Material.CATEGORY_CHOICES],
                "vehicle_defaults": _serialize_vehicle_defaults(),
            }
        )

    if request.method == "POST":
        if hit_rate_limit("sell_write", f"user:{request.user.id}", limit=20, window_seconds=600):
            return JsonResponse({"ok": False, "error": "Too many listing submissions. Please wait a few minutes."}, status=429)

        form = MaterialForm(request.POST)
        files = request.FILES.getlist("images")
        image_errors = []
        try:
            valid_files = validate_uploaded_images(
                files,
                existing_count=0,
                expected_category=request.POST.get("category"),
            )
        except ValidationError as exc:
            valid_files = []
            image_errors = list(exc.messages)

        if form.is_valid() and not image_errors:
            try:
                uploaded_urls = [upload_material_image(f) for f in valid_files]
            except Exception as exc:
                return JsonResponse({"ok": False, "error": str(exc)}, status=400)

            with transaction.atomic():
                material = form.save(commit=False)
                material.seller = request.user
                material.save()

                for idx, url in enumerate(uploaded_urls):
                    MaterialImage.objects.create(material=material, image_url=url, position=idx)

                loc, _ = Location.objects.update_or_create(
                    owner_type=Location.OWNER_MATERIAL,
                    owner_id=material.id,
                    defaults={
                        "lat": form.cleaned_data["lat"],
                        "lng": form.cleaned_data["lng"],
                        "address": form.cleaned_data.get("address", "").strip(),
                    },
                )
            security_logger.info("API material created id=%s seller=%s", material.id, request.user.id)
            return JsonResponse({"ok": True, "material": _serialize_material_item(material, loc)}, status=201)

        return JsonResponse(
            {
                "ok": False,
                "error": image_errors[0] if image_errors else "Please fix the form errors.",
                "errors": form.errors,
                "image_errors": image_errors,
            },
            status=400,
        )

    return JsonResponse({"ok": False, "error": "Method not allowed."}, status=405)


@never_cache
@_api_login_required
@require_GET
def api_material_detail_view(request, pk):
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

    return JsonResponse(
        {
            "ok": True,
            "material": _serialize_material_item(
                material,
                mat_location,
                distance_km=road_distance.km if road_distance else None,
                duration_minutes=road_distance.minutes if road_distance else None,
            ),
            "buyer_location": buyer_loc,
            "vehicle_defaults": _serialize_vehicle_defaults(),
            "is_owner": material.seller_id == request.user.id,
        }
    )


@never_cache
@_api_login_required
@require_POST
def api_material_edit_view(request, pk):
    material = get_object_or_404(Material, pk=pk, seller=request.user)
    if hit_rate_limit("sell_write", f"user:{request.user.id}", limit=20, window_seconds=600):
        return JsonResponse({"ok": False, "error": "Too many listing updates. Please wait a few minutes."}, status=429)

    existing_images = list(material.images.order_by("position", "id"))
    keep_ids = {int(val) for val in request.POST.getlist("keep_image_ids") if str(val).isdigit()}
    kept_images = [img for img in existing_images if img.id in keep_ids]
    new_files = request.FILES.getlist("images")

    image_errors = []
    try:
        valid_files = validate_uploaded_images(
            new_files,
            existing_count=len(kept_images),
            expected_category=request.POST.get("category") or material.category,
        )
    except ValidationError as exc:
        valid_files = []
        image_errors = list(exc.messages)

    form = MaterialForm(request.POST, instance=material)
    if form.is_valid() and not image_errors:
        try:
            new_urls = [upload_material_image(f) for f in valid_files]
        except Exception as exc:
            return JsonResponse({"ok": False, "error": str(exc)}, status=400)

        with transaction.atomic():
            material = form.save()
            material.images.exclude(id__in=[img.id for img in kept_images]).delete()
            for idx, img in enumerate(kept_images):
                if img.position != idx:
                    img.position = idx
                    img.save(update_fields=["position"])
            offset = len(kept_images)
            for idx, url in enumerate(new_urls):
                MaterialImage.objects.create(material=material, image_url=url, position=offset + idx)
            loc, _ = Location.objects.update_or_create(
                owner_type=Location.OWNER_MATERIAL,
                owner_id=material.id,
                defaults={
                    "lat": form.cleaned_data["lat"],
                    "lng": form.cleaned_data["lng"],
                    "address": form.cleaned_data.get("address", "").strip(),
                },
            )
        security_logger.info("API material updated id=%s seller=%s", material.id, request.user.id)
        return JsonResponse({"ok": True, "material": _serialize_material_item(material, loc)})

    return JsonResponse(
        {
            "ok": False,
            "error": image_errors[0] if image_errors else "Please fix the form errors.",
            "errors": form.errors,
            "image_errors": image_errors,
        },
        status=400,
    )


@never_cache
@_api_login_required
@require_POST
def api_material_mark_sold_view(request, pk):
    material = get_object_or_404(Material, pk=pk, seller=request.user)
    material.status = Material.STATUS_SOLD
    material.save(update_fields=["status"])
    security_logger.info("API material marked sold id=%s seller=%s", material.id, request.user.id)
    return JsonResponse({"ok": True, "status": material.status})


@never_cache
@_api_login_required
@require_POST
def api_material_delete_view(request, pk):
    material = get_object_or_404(Material, pk=pk, seller=request.user)
    mat_id = material.id
    with transaction.atomic():
        Location.objects.filter(owner_type=Location.OWNER_MATERIAL, owner_id=material.id).delete()
        material.delete()
    security_logger.info("API material deleted id=%s seller=%s", mat_id, request.user.id)
    return JsonResponse({"ok": True})


@never_cache
@_api_login_required
@require_GET
def api_my_listings_view(request):
    status_filter = request.GET.get("status", "all").strip().lower()
    if status_filter not in ("all", Material.STATUS_AVAILABLE, Material.STATUS_SOLD):
        status_filter = "all"

    all_qs = Material.objects.filter(seller=request.user)
    active_qs = all_qs.filter(status=Material.STATUS_AVAILABLE)
    active_count = active_qs.count()
    sold_count = all_qs.filter(status=Material.STATUS_SOLD).count()
    active_value = float(active_qs.aggregate(total=Sum("selling_price"))["total"] or 0)
    avg_discount_data = all_qs.filter(original_price__gt=0).aggregate(
        avg_pct=Avg(Cast((F("original_price") - F("selling_price")) * 100.0 / F("original_price"), FloatField()))
    )
    avg_discount = round(avg_discount_data["avg_pct"]) if avg_discount_data["avg_pct"] is not None else 0

    qs = all_qs.select_related("seller").prefetch_related("images").order_by("-created_at")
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

    return JsonResponse(
        {
            "ok": True,
            "status_filter": status_filter,
            "dashboard": {
                "total_count": active_count + sold_count,
                "active_count": active_count,
                "sold_count": sold_count,
                "active_value": active_value,
                "avg_discount": max(0, avg_discount),
            },
            "page": page_obj.number,
            "pages": page_obj.paginator.num_pages,
            "has_next": page_obj.has_next(),
            "has_previous": page_obj.has_previous(),
            "results": [_serialize_material_item(mat, loc_map.get(mat.id)) for mat in page_obj.object_list],
        }
    )


@never_cache
@require_POST
def api_calculator_estimate_view(request):
    return calculator_estimate_view(request)
