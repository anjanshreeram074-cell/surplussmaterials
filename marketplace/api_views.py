import hashlib
import json
import secrets
from datetime import timedelta
from decimal import Decimal
from functools import wraps
from urllib.parse import urlparse

from django import forms
from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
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
    ConstructionSiteForm,
    EmailOtpVerifyForm,
    ListingReportForm,
    LoginForm,
    MaterialForm,
    MaterialPurchaseForm,
    OwnerApprovalDecisionForm,
    RegisterForm,
    RoleChoiceForm,
    SiteDisputeForm,
    TransactionalPasswordResetForm,
    normalize_phone_digits,
)
from .models import (
    AccountActionOTP,
    ConstructionSite,
    EmailVerificationCode,
    ListingReport,
    Location,
    Material,
    MaterialImage,
    MaterialPurchase,
    OwnerApprovalRequest,
    PhoneVerificationCode,
    SiteDispute,
    User,
)
from .security import (
    clear_rate_limit,
    get_client_ip,
    hit_rate_limit,
    is_rate_limited,
    record_failure,
    security_logger,
)
from .services.calculator import VEHICLE_DEFAULTS
from .services.cloudinary_service import upload_material_image, validate_image_file, validate_uploaded_images
from .services.distance import get_road_distance, haversine_km
from .services.email_validation import (
    generate_email_otp_code,
    get_email_delivery_status,
    send_transactional_email,
    validate_real_email_address,
)
from .services.phone_validation import (
    generate_phone_otp_code,
    get_sms_delivery_status,
    send_sms_otp,
)
from .services.search import resolve_buyer_location, search_materials
from .services.site_security import (
    check_duplicate_third_party_images,
    find_matching_protected_site,
    find_overlapping_site,
    issue_verification_challenge,
    obfuscate_site_coordinates,
    validate_proof_image,
    verify_site_upload_authorization,
    verify_verification_challenge,
)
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
        "is_email_verified": bool(user.is_email_verified),
        "is_phone_verified": bool(user.is_phone_verified),
        "is_verified_owner": bool(user.is_verified_owner),
    }


def _mask_email(email: str) -> str:
    local, _, domain = (email or "").partition("@")
    if len(local) <= 2:
        return f"{local[:1]}***@{domain}" if domain else "***"
    return f"{local[:2]}***@{domain}"


def _mask_phone(phone: str) -> str:
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) <= 4:
        return "****"
    return f"******{digits[-4:]}"


def _find_user_by_identifier(raw_ident: str):
    ident = (raw_ident or "").strip()
    if not ident:
        return None
    if "@" in ident:
        return User.objects.filter(email__iexact=ident).first()
    canonical = normalize_phone_digits(ident)
    if not canonical:
        return None
    for candidate in User.objects.filter(is_active=True):
        if normalize_phone_digits(candidate.phone) == canonical:
            return candidate
    return None


def _issue_and_send_email_otp(user: User) -> tuple[str, bool, str]:
    raw_code = generate_email_otp_code()
    EmailVerificationCode.objects.filter(user=user, is_used=False).update(is_used=True)
    otp = EmailVerificationCode(
        user=user,
        expires_at=timezone.now() + timedelta(minutes=10),
    )
    otp.set_code(raw_code)
    otp.save()
    delivered, warning = send_transactional_email(
        subject="BuildBack Email Verification Code",
        message=(
            f"Hi {user.name},\n\n"
            f"Your BuildBack verification code is: {raw_code}\n\n"
            "This code expires in 10 minutes. Enter it to verify your email address before listing materials."
        ),
        recipient_list=[user.email],
    )
    return raw_code, delivered, warning


def _issue_and_send_phone_otp(user: User) -> tuple[str, bool, str]:
    raw_code = generate_phone_otp_code()
    PhoneVerificationCode.objects.filter(user=user, is_used=False).update(is_used=True)
    otp = PhoneVerificationCode(
        user=user,
        expires_at=timezone.now() + timedelta(minutes=10),
    )
    otp.set_code(raw_code)
    otp.save()
    sms_sent, sms_warning = send_sms_otp(
        phone=user.phone,
        message=f"Your BuildBack mobile verification code is {raw_code}. Valid for 10 minutes.",
    )
    return raw_code, sms_sent, sms_warning


def _issue_and_send_action_otp(user: User, purpose: str, label: str) -> tuple[str, bool, bool, str]:
    raw_code = generate_email_otp_code()
    AccountActionOTP.objects.filter(user=user, purpose=purpose, is_used=False).update(is_used=True)
    otp = AccountActionOTP(
        user=user,
        purpose=purpose,
        expires_at=timezone.now() + timedelta(minutes=15 if purpose == AccountActionOTP.PURPOSE_PASSWORD_RESET else 10),
    )
    otp.set_code(raw_code)
    otp.save()
    email_sent, email_warn = send_transactional_email(
        subject=f"BuildBack {label} Code: {raw_code}",
        message=(
            f"Hi {user.name},\n\n"
            f"Your BuildBack {label.lower()} verification code is: {raw_code}\n\n"
            "Do not share this code with anyone. If you did not request it, ignore this message or change your password."
        ),
        recipient_list=[user.email],
    )
    sms_sent, sms_warn = send_sms_otp(
        phone=user.phone,
        message=f"Your BuildBack {label.lower()} OTP is {raw_code}.",
    )
    warning = ""
    if not email_sent and not sms_sent:
        warning = email_warn or sms_warn
    return raw_code, email_sent, sms_sent, warning


def _frontend_base_url(request) -> str:
    frontend_url = getattr(settings, "FRONTEND_URL", "http://localhost:3000").strip().rstrip("/")
    if "://" not in frontend_url:
        scheme = "https" if request.is_secure() else "http"
        return f"{scheme}://{frontend_url}"
    return frontend_url


def _serialize_material_item(
    mat: Material,
    loc: Location = None,
    *,
    distance_km=None,
    duration_minutes=None,
    include_contact=True,
    approximate_location=False,
) -> dict:
    can_contact = include_contact and mat.status == Material.STATUS_AVAILABLE
    loc_payload = None
    if loc:
        out_lat, out_lng = (
            obfuscate_site_coordinates(mat.id, float(loc.lat), float(loc.lng))
            if approximate_location
            else (float(loc.lat), float(loc.lng))
        )
        loc_payload = {
            "lat": out_lat,
            "lng": out_lng,
            "address": loc.address,
            "is_approximate": bool(approximate_location),
        }
    return {
        "id": mat.id,
        "name": mat.name,
        "category": mat.category,
        "category_display": mat.get_category_display(),
        "initial_quantity": float(mat.effective_initial_quantity),
        "quantity": float(mat.quantity),
        "remaining_quantity": float(mat.remaining_quantity),
        "sold_quantity": float(mat.sold_quantity),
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
        "site_name": mat.site_name,
        "uploader_role": mat.uploader_role,
        "uploader_role_display": mat.get_uploader_role_display(),
        "location_context": mat.location_context,
        "location_context_display": mat.get_location_context_display(),
        "is_direct_owner": bool(mat.is_direct_owner),
        "owner_verified": bool(mat.owner_verified),
        "owner_proof_type": mat.owner_proof_type,
        "owner_doc_ref": mat.owner_doc_ref,
        "site_pin_verified": bool(mat.site_pin_verified),
        "is_under_review": mat.status == Material.STATUS_UNDER_REVIEW,
        "is_pending_owner": mat.status == Material.STATUS_PENDING_OWNER,
        "is_pending_verification": mat.status == Material.STATUS_PENDING_VERIFICATION,
        "created_at": mat.created_at.isoformat(),
        "display_image_url": mat.display_image_url,
        "images": [{"id": img.id, "url": img.display_url, "position": img.position} for img in mat.images.all()],
        "location": loc_payload,
        "distance_km": distance_km,
        "duration_minutes": duration_minutes,
        "seller": {
            "id": mat.seller.id,
            "name": mat.seller.name,
            "phone": mat.seller.phone if can_contact else "",
            "whatsapp_digits": mat.seller.whatsapp_digits if can_contact else "",
        },
    }


def _serialize_purchase(purchase: MaterialPurchase, *, include_buyer_contact: bool = False) -> dict:
    mat = purchase.material
    return {
        "id": purchase.id,
        "material_id": mat.id,
        "material_name": mat.name,
        "unit": mat.unit,
        "initial_quantity": float(mat.effective_initial_quantity),
        "quantity_bought": float(purchase.quantity_bought),
        "unit_price": float(purchase.unit_price),
        "total_amount": float(purchase.total_amount),
        "remaining_after": float(purchase.remaining_after),
        "note": purchase.note,
        "seller_acknowledged": bool(purchase.seller_acknowledged),
        "buyer_name": purchase.buyer.name,
        "buyer_phone": purchase.buyer.phone if include_buyer_contact else "",
        "created_at": purchase.created_at.isoformat(),
    }


def _apply_quantity_deduction(material: Material, qty_sold: Decimal) -> Decimal:
    """Deduct sold quantity from material and scale prices proportionally; mark sold if 0 remains."""
    if material.initial_quantity is None:
        material.initial_quantity = material.quantity

    remaining = (material.quantity - qty_sold).quantize(Decimal("0.01"))
    if remaining <= Decimal("0.00"):
        material.status = Material.STATUS_SOLD
        material.save(update_fields=["status", "initial_quantity"])
        return Decimal("0.00")

    ratio = remaining / material.quantity
    new_orig = max(Decimal("0.01"), (material.original_price * ratio).quantize(Decimal("0.01")))
    new_sell = max(Decimal("0.01"), (material.selling_price * ratio).quantize(Decimal("0.01")))
    if new_sell > new_orig:
        new_sell = new_orig

    material.quantity = remaining
    material.original_price = new_orig
    material.selling_price = new_sell
    material.save(update_fields=["initial_quantity", "quantity", "original_price", "selling_price"])
    return remaining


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

    return JsonResponse(
        {
            "ok": True,
            "status": "healthy",
            "database": connection.vendor,
            **get_email_delivery_status(),
            **get_sms_delivery_status(),
        }
    )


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

        email_ready = get_email_delivery_status()["email_mode"] != "console"
        sms_ready = get_sms_delivery_status()["sms_mode"] != "unconfigured"
        delivery_ready = email_ready or sms_ready
        require_login_otp = bool(
            (getattr(settings, "REQUIRE_LOGIN_OTP", False) and delivery_ready)
            or payload.get("require_otp")
        )

        if require_login_otp:
            _code, email_sent, sms_sent, warn = _issue_and_send_action_otp(
                user,
                AccountActionOTP.PURPOSE_LOGIN,
                "Login Verification",
            )
            request.session["pending_login_user_id"] = user.id
            request.session["pending_login_ident"] = raw_ident
            security_logger.info(
                "API login OTP challenge issued user=%s email_sent=%s sms_sent=%s ip=%s",
                user.id,
                email_sent,
                sms_sent,
                ip,
            )
            return JsonResponse(
                {
                    "ok": True,
                    "requires_login_verification": True,
                    "email_sent": email_sent,
                    "sms_sent": sms_sent,
                    "delivery_warning": warn,
                    "masked_email": _mask_email(user.email),
                    "masked_phone": _mask_phone(user.phone),
                    "next": "/verify-email?mode=login",
                }
            )

        login(request, user)
        security_logger.info("API user signed in id=%s ip=%s", user.id, ip)
        return JsonResponse(
            {
                "ok": True,
                "user": _serialize_user(user),
                "requires_email_verification": not user.is_email_verified,
                "requires_phone_verification": not user.is_phone_verified,
                "next": "/verify-email" if not user.is_email_verified else "/",
            }
        )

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
        _otp_code, delivered, warning = _issue_and_send_email_otp(user)
        login(request, user)
        security_logger.info("API user registered id=%s email_sent=%s ip=%s", user.id, delivered, ip)
        return JsonResponse(
            {
                "ok": True,
                "user": _serialize_user(user),
                "requires_email_verification": True,
                "email_sent": delivered,
                "delivery_warning": warning,
                "next": "/verify-email",
            },
            status=201,
        )

    return JsonResponse({"ok": False, "error": "Please fix the highlighted errors.", "errors": form.errors}, status=400)


@never_cache
@require_POST
def api_check_email_view(request):
    ip = get_client_ip(request)
    if hit_rate_limit("check_email", f"ip:{ip}", limit=15, window_seconds=60):
        return JsonResponse(
            {"ok": False, "error": "Too many email checks. Please wait a minute."},
            status=429,
        )

    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    raw_email = str(payload.get("email") or "").strip()
    try:
        clean_email = validate_real_email_address(raw_email)
    except ValidationError as exc:
        return JsonResponse(
            {
                "ok": False,
                "valid": False,
                "exists": False,
                "error": exc.messages[0],
            },
            status=400,
        )

    exists = User.objects.filter(email__iexact=clean_email).exists()
    return JsonResponse(
        {
            "ok": True,
            "valid": True,
            "email": clean_email,
            "exists": exists,
            "available": not exists,
            "message": (
                "An account with this email already exists."
                if exists
                else "Valid email domain — ready for verification code."
            ),
        }
    )


@never_cache
@_api_login_required
@require_POST
def api_send_email_otp_view(request):
    if request.user.is_email_verified:
        return JsonResponse({"ok": True, "already_verified": True, "user": _serialize_user(request.user)})

    ip = get_client_ip(request)
    if hit_rate_limit("email_otp_send_user", f"user:{request.user.id}", limit=3, window_seconds=600) or hit_rate_limit(
        "email_otp_send_ip", f"ip:{ip}", limit=8, window_seconds=600
    ):
        return JsonResponse(
            {"ok": False, "error": "Too many verification code requests. Please wait 10 minutes."},
            status=429,
        )

    _otp_code, delivered, warning = _issue_and_send_email_otp(request.user)
    security_logger.info("Email verification OTP sent user=%s email_sent=%s ip=%s", request.user.id, delivered, ip)
    return JsonResponse(
        {
            "ok": True,
            "email_sent": delivered,
            "delivery_warning": warning,
            "message": (
                f"Verification code sent to {request.user.email}."
                if delivered
                else warning
            ),
        }
    )


@never_cache
@_api_login_required
@require_POST
def api_verify_email_otp_view(request):
    if request.user.is_email_verified:
        return JsonResponse({"ok": True, "user": _serialize_user(request.user)})

    ip = get_client_ip(request)
    user_key = f"user:{request.user.id}"
    ip_key = f"ip:{ip}"
    if is_rate_limited("email_otp_verify_user", user_key, limit=5) or is_rate_limited(
        "email_otp_verify_ip", ip_key, limit=15
    ):
        return JsonResponse(
            {"ok": False, "error": "Too many wrong verification codes. Please wait 10 minutes."},
            status=429,
        )

    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    form = EmailOtpVerifyForm(data={"code": str(payload.get("code") or "")})
    if not form.is_valid():
        record_failure("email_otp_verify_user", user_key, window_seconds=600)
        record_failure("email_otp_verify_ip", ip_key, window_seconds=600)
        return JsonResponse({"ok": False, "error": "Enter a valid 6-digit code."}, status=400)

    code = form.cleaned_data["code"]
    otp = EmailVerificationCode.objects.filter(user=request.user, is_used=False).order_by("-created_at").first()
    if otp is None or not otp.check_code(code):
        record_failure("email_otp_verify_user", user_key, window_seconds=600)
        record_failure("email_otp_verify_ip", ip_key, window_seconds=600)
        return JsonResponse({"ok": False, "error": "Invalid or expired verification code."}, status=400)

    otp.is_used = True
    otp.save(update_fields=["is_used"])
    request.user.is_email_verified = True
    request.user.save(update_fields=["is_email_verified"])
    clear_rate_limit("email_otp_verify_user", user_key)
    clear_rate_limit("email_otp_verify_ip", ip_key)
    security_logger.info("Email verified user=%s ip=%s", request.user.id, ip)
    return JsonResponse({"ok": True, "user": _serialize_user(request.user)})


@never_cache
@_api_login_required
@require_POST
def api_send_phone_otp_view(request):
    if request.user.is_phone_verified:
        return JsonResponse({"ok": True, "already_verified": True, "user": _serialize_user(request.user)})

    ip = get_client_ip(request)
    if hit_rate_limit("phone_otp_send_user", f"user:{request.user.id}", limit=3, window_seconds=600) or hit_rate_limit(
        "phone_otp_send_ip", f"ip:{ip}", limit=8, window_seconds=600
    ):
        return JsonResponse(
            {"ok": False, "error": "Too many SMS code requests. Please wait 10 minutes."},
            status=429,
        )

    _raw_code, sms_sent, sms_warning = _issue_and_send_phone_otp(request.user)
    security_logger.info("Phone verification OTP requested user=%s sms_sent=%s ip=%s", request.user.id, sms_sent, ip)
    return JsonResponse(
        {
            "ok": True,
            "sms_sent": sms_sent,
            "delivery_warning": sms_warning,
            "message": (
                f"6-digit SMS code sent to {_mask_phone(request.user.phone)}."
                if sms_sent
                else sms_warning
            ),
        }
    )


@never_cache
@_api_login_required
@require_POST
def api_verify_phone_otp_view(request):
    if request.user.is_phone_verified:
        return JsonResponse({"ok": True, "user": _serialize_user(request.user)})

    ip = get_client_ip(request)
    user_key = f"user:{request.user.id}"
    ip_key = f"ip:{ip}"
    if is_rate_limited("phone_otp_verify_user", user_key, limit=5) or is_rate_limited(
        "phone_otp_verify_ip", ip_key, limit=15
    ):
        return JsonResponse(
            {"ok": False, "error": "Too many wrong mobile verification codes. Please wait 10 minutes."},
            status=429,
        )

    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    form = EmailOtpVerifyForm(data={"code": str(payload.get("code") or "")})
    if not form.is_valid():
        record_failure("phone_otp_verify_user", user_key, window_seconds=600)
        record_failure("phone_otp_verify_ip", ip_key, window_seconds=600)
        return JsonResponse({"ok": False, "error": "Enter a valid 6-digit SMS code."}, status=400)

    code = form.cleaned_data["code"]
    otp = PhoneVerificationCode.objects.filter(user=request.user, is_used=False).order_by("-created_at").first()
    if otp is None or not otp.check_code(code):
        record_failure("phone_otp_verify_user", user_key, window_seconds=600)
        record_failure("phone_otp_verify_ip", ip_key, window_seconds=600)
        return JsonResponse({"ok": False, "error": "Invalid or expired mobile verification code."}, status=400)

    otp.is_used = True
    otp.save(update_fields=["is_used"])
    request.user.is_phone_verified = True
    request.user.save(update_fields=["is_phone_verified"])
    clear_rate_limit("phone_otp_verify_user", user_key)
    clear_rate_limit("phone_otp_verify_ip", ip_key)
    security_logger.info("Phone number verified user=%s ip=%s", request.user.id, ip)
    return JsonResponse({"ok": True, "user": _serialize_user(request.user)})


@never_cache
@require_POST
def api_resend_login_otp_view(request):
    uid = request.session.get("pending_login_user_id")
    if not uid:
        return JsonResponse({"ok": False, "error": "Login verification session expired. Please sign in again."}, status=401)
    user = get_object_or_404(User, pk=uid, is_active=True)
    ip = get_client_ip(request)
    if hit_rate_limit("login_otp_send_user", f"user:{user.id}", limit=3, window_seconds=600) or hit_rate_limit(
        "login_otp_send_ip", f"ip:{ip}", limit=8, window_seconds=600
    ):
        return JsonResponse({"ok": False, "error": "Too many login code requests. Please wait 10 minutes."}, status=429)

    _code, email_sent, sms_sent, warn = _issue_and_send_action_otp(user, AccountActionOTP.PURPOSE_LOGIN, "Login Verification")
    return JsonResponse(
        {
            "ok": True,
            "email_sent": email_sent,
            "sms_sent": sms_sent,
            "delivery_warning": warn,
            "message": f"Login verification code sent to {_mask_email(user.email)}" + (f" and {_mask_phone(user.phone)}" if sms_sent else "."),
        }
    )


@sensitive_post_parameters()
@never_cache
@require_POST
def api_verify_login_otp_view(request):
    uid = request.session.get("pending_login_user_id")
    if not uid:
        return JsonResponse({"ok": False, "error": "Login verification session expired. Please sign in again."}, status=401)
    user = get_object_or_404(User, pk=uid, is_active=True)
    ip = get_client_ip(request)
    user_key = f"user:{user.id}"
    ip_key = f"ip:{ip}"
    if is_rate_limited("login_otp_verify_user", user_key, limit=5) or is_rate_limited(
        "login_otp_verify_ip", ip_key, limit=15
    ):
        return JsonResponse({"ok": False, "error": "Too many wrong login codes. Please wait 10 minutes."}, status=429)

    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    form = EmailOtpVerifyForm(data={"code": str(payload.get("code") or "")})
    if not form.is_valid():
        record_failure("login_otp_verify_user", user_key, window_seconds=600)
        record_failure("login_otp_verify_ip", ip_key, window_seconds=600)
        return JsonResponse({"ok": False, "error": "Enter the 6-digit login verification code."}, status=400)

    otp = (
        AccountActionOTP.objects.filter(user=user, purpose=AccountActionOTP.PURPOSE_LOGIN, is_used=False)
        .order_by("-created_at")
        .first()
    )
    if otp is None or not otp.check_code(form.cleaned_data["code"]):
        record_failure("login_otp_verify_user", user_key, window_seconds=600)
        record_failure("login_otp_verify_ip", ip_key, window_seconds=600)
        return JsonResponse({"ok": False, "error": "Invalid or expired login verification code."}, status=400)

    otp.is_used = True
    otp.save(update_fields=["is_used"])
    request.session.pop("pending_login_user_id", None)
    request.session.pop("pending_login_ident", None)
    clear_rate_limit("login_otp_verify_user", user_key)
    clear_rate_limit("login_otp_verify_ip", ip_key)
    login(request, user)
    security_logger.info("API login verified with 2FA OTP user=%s ip=%s", user.id, ip)
    return JsonResponse({"ok": True, "user": _serialize_user(user)})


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

    raw_ident = str(payload.get("identifier") or payload.get("email") or "").strip()
    ident_key = raw_ident.lower() if "@" in raw_ident else (normalize_phone_digits(raw_ident) or raw_ident.lower())
    if ident_key and hit_rate_limit("pwd_reset_email", f"email:{ident_key}", limit=5, window_seconds=900):
        security_logger.warning("API password reset per-identifier rate limit exceeded ident=%s ip=%s", ident_key, ip)
        return JsonResponse(
            {"ok": False, "error": "Too many reset requests for this account. Please wait 15 minutes."},
            status=429,
        )

    is_email = "@" in raw_ident
    if is_email:
        try:
            forms.EmailField().clean(raw_ident)
        except ValidationError:
            return JsonResponse({"ok": False, "error": "Enter a valid email address."}, status=400)
    else:
        digits = "".join(ch for ch in raw_ident if ch.isdigit())
        if len(digits) < 10 or len(digits) > 15:
            return JsonResponse({"ok": False, "error": "Enter a valid registered email address or 10-digit phone number."}, status=400)

    user = _find_user_by_identifier(raw_ident)
    email_sent = True
    sms_sent = False
    delivery_warning = ""
    if user is not None:
        raw_reset_otp = generate_email_otp_code()
        AccountActionOTP.objects.filter(
            user=user,
            purpose=AccountActionOTP.PURPOSE_PASSWORD_RESET,
            is_used=False,
        ).update(is_used=True)
        reset_otp_obj = AccountActionOTP(
            user=user,
            purpose=AccountActionOTP.PURPOSE_PASSWORD_RESET,
            expires_at=timezone.now() + timedelta(minutes=15),
        )
        reset_otp_obj.set_code(raw_reset_otp)
        reset_otp_obj.save()

        form = TransactionalPasswordResetForm(data={"email": user.email})
        if form.is_valid():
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
                extra_email_context={"reset_otp": raw_reset_otp},
            )
            email_sent, delivery_warning = form.last_delivery

        sms_sent, sms_warn = send_sms_otp(
            phone=user.phone,
            message=f"Your BuildBack password reset OTP is {raw_reset_otp}. Valid for 15 minutes.",
        )
        if not email_sent and not sms_sent:
            delivery_warning = delivery_warning or sms_warn
        security_logger.info("API password reset requested user=%s email_sent=%s sms_sent=%s ip=%s", user.id, email_sent, sms_sent, ip)

    return JsonResponse(
        {
            "ok": True,
            "otp_reset_supported": True,
            "email_sent": email_sent,
            "sms_sent": sms_sent,
            "delivery_warning": delivery_warning,
        }
    )


@sensitive_post_parameters()
@never_cache
@require_POST
def api_reset_password_otp_view(request):
    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    ip = get_client_ip(request)
    raw_ident = str(payload.get("identifier") or payload.get("email") or "").strip()
    ident_key = raw_ident.lower() if "@" in raw_ident else (normalize_phone_digits(raw_ident) or raw_ident.lower())
    ip_key = f"ip:{ip}"
    uid_key = f"{ip}:{ident_key[:48]}"
    if is_rate_limited("pwd_confirm_ip", ip_key, limit=10) or is_rate_limited("pwd_confirm_uid", uid_key, limit=5):
        security_logger.warning("API OTP password reset confirm rate limit exceeded ip=%s", ip)
        return JsonResponse(
            {"ok": False, "error": "Too many password reset attempts. Please wait 10 minutes and try again."},
            status=429,
        )

    code_form = EmailOtpVerifyForm(data={"code": str(payload.get("code") or "")})
    user = _find_user_by_identifier(raw_ident)
    if not code_form.is_valid() or user is None:
        record_failure("pwd_confirm_ip", ip_key, window_seconds=600)
        record_failure("pwd_confirm_uid", uid_key, window_seconds=600)
        return JsonResponse({"ok": False, "error": "Invalid verification code or account identifier."}, status=400)

    otp = (
        AccountActionOTP.objects.filter(
            user=user,
            purpose=AccountActionOTP.PURPOSE_PASSWORD_RESET,
            is_used=False,
        )
        .order_by("-created_at")
        .first()
    )
    if otp is None or not otp.check_code(code_form.cleaned_data["code"]):
        record_failure("pwd_confirm_ip", ip_key, window_seconds=600)
        record_failure("pwd_confirm_uid", uid_key, window_seconds=600)
        return JsonResponse({"ok": False, "error": "Invalid or expired verification code."}, status=400)

    pw_form = SetPasswordForm(
        user,
        data={
            "new_password1": payload.get("new_password1") or "",
            "new_password2": payload.get("new_password2") or "",
        },
    )
    if pw_form.is_valid():
        otp.is_used = True
        otp.save(update_fields=["is_used"])
        pw_form.save()
        clear_rate_limit("pwd_confirm_ip", ip_key)
        clear_rate_limit("pwd_confirm_uid", uid_key)
        security_logger.info("API OTP password reset completed user=%s ip=%s", user.id, ip)
        return JsonResponse({"ok": True})

    record_failure("pwd_confirm_ip", ip_key, window_seconds=600)
    record_failure("pwd_confirm_uid", uid_key, window_seconds=600)
    return JsonResponse({"ok": False, "error": "Please fix the password errors.", "errors": pw_form.errors}, status=400)


@sensitive_post_parameters()
@never_cache
@require_POST
def api_reset_password_confirm_view(request):
    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    ip = get_client_ip(request)
    uidb64 = str(payload.get("uidb64") or "")
    token = str(payload.get("token") or "")
    ip_key = f"ip:{ip}"
    uid_key = f"{ip}:{uidb64[:48]}"
    if is_rate_limited("pwd_confirm_ip", ip_key, limit=10) or is_rate_limited("pwd_confirm_uid", uid_key, limit=5):
        security_logger.warning("API password reset confirm rate limit exceeded ip=%s", ip)
        return JsonResponse(
            {"ok": False, "error": "Too many password reset attempts. Please wait 10 minutes and try again."},
            status=429,
        )

    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    if user is None or not default_token_generator.check_token(user, token):
        record_failure("pwd_confirm_ip", ip_key, window_seconds=600)
        record_failure("pwd_confirm_uid", uid_key, window_seconds=600)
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
        clear_rate_limit("pwd_confirm_ip", ip_key)
        clear_rate_limit("pwd_confirm_uid", uid_key)
        security_logger.info("API password reset completed user=%s ip=%s", user.id, ip)
        return JsonResponse({"ok": True})

    record_failure("pwd_confirm_ip", ip_key, window_seconds=600)
    record_failure("pwd_confirm_uid", uid_key, window_seconds=600)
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
                _serialize_material_item(mat, loc, distance_km=dist, approximate_location=True)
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
                approximate_location=True,
            )
            for item in page_obj.object_list
        ]
        map_pins = []
        for item in page_obj.object_list:
            pin_lat, pin_lng = obfuscate_site_coordinates(
                item.material.id,
                float(item.location.lat),
                float(item.location.lng),
            )
            map_pins.append(
                {
                    "id": item.material.id,
                    "title": item.material.name,
                    "price": float(item.material.selling_price),
                    "category": item.material.get_category_display(),
                    "lat": pin_lat,
                    "lng": pin_lng,
                    "address": item.location.address,
                    "distance_km": item.road_km,
                    "url": f"/materials/{item.material.id}",
                }
            )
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
        if not request.user.is_seller:
            security_logger.warning("Buyer attempted material creation user=%s", request.user.id)
            return JsonResponse(
                {
                    "ok": False,
                    "error": "Only Seller accounts can publish construction site materials. Switch your role to Seller first.",
                },
                status=403,
            )
        if not request.user.is_email_verified:
            return JsonResponse(
                {
                    "ok": False,
                    "error": "Verify your email address first before publishing material listings.",
                    "requires_email_verification": True,
                },
                status=403,
            )
        if hit_rate_limit("sell_write", f"user:{request.user.id}", limit=20, window_seconds=600):
            return JsonResponse({"ok": False, "error": "Too many listing submissions. Please wait a few minutes."}, status=429)

        form = MaterialForm(request.POST)
        files = request.FILES.getlist("images")
        image_errors = []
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

        proof_file = request.FILES.get("proof_image")
        validated_proof = None
        if proof_file:
            try:
                validate_image_file(proof_file)
                validate_proof_image(
                    proof_file,
                    material_fingerprints=image_fingerprints,
                    user=request.user,
                )
                validated_proof = proof_file
            except ValidationError as exc:
                image_errors.extend(exc.messages)

        if form.is_valid() and not image_errors:
            ip = get_client_ip(request)
            try:
                matched_site, pin_verified = verify_site_upload_authorization(
                    user=request.user,
                    lat=float(form.cleaned_data["lat"]),
                    lng=float(form.cleaned_data["lng"]),
                    site_pin=form.cleaned_data.get("site_authorization_pin", ""),
                    ip=ip,
                )
            except ValidationError as exc:
                status_code = 429 if getattr(exc, "code", None) == "rate_limited" else 403
                security_logger.warning(
                    "Blocked unauthorized protected-site upload user=%s status=%s lat=%s lng=%s",
                    request.user.id,
                    status_code,
                    form.cleaned_data["lat"],
                    form.cleaned_data["lng"],
                )
                return JsonResponse(
                    {
                        "ok": False,
                        "error": exc.messages[0],
                        "errors": {"site_authorization_pin": exc.messages},
                    },
                    status=status_code,
                )

            is_direct_owner = form.cleaned_data.get("owner_claim", "direct_owner") != "on_behalf"
            location_context = form.cleaned_data.get("location_context", Material.CONTEXT_SITE)
            owner_email = form.cleaned_data.get("property_owner_email", "").strip().lower()

            if not is_direct_owner and owner_email == request.user.email.lower():
                return JsonResponse(
                    {
                        "ok": False,
                        "error": "Real owner email must differ from your own account email when listing on someone else's behalf.",
                        "errors": {"property_owner_email": ["Enter the actual property or site owner's email."]},
                    },
                    status=400,
                )

            requires_owner_proof = is_direct_owner and not pin_verified and (
                location_context == Material.CONTEXT_HOUSE or not request.user.is_verified_owner
            )
            if requires_owner_proof:
                proof_type = (form.cleaned_data.get("owner_proof_type") or "").strip()
                doc_ref = (form.cleaned_data.get("owner_doc_ref") or "").strip()
                challenge_code = (form.cleaned_data.get("verification_code") or "").strip().upper()
                proof_errors = {}
                if not proof_type:
                    proof_errors["owner_proof_type"] = ["Select an ownership proof type."]
                if not doc_ref:
                    proof_errors["owner_doc_ref"] = ["Enter the invoice, permit, RERA, or property meter reference number."]
                if not validated_proof:
                    proof_errors["proof_image"] = [
                        "Upload a separate proof photo (purchase bill, permit, or handwritten challenge code beside the material)."
                    ]
                if not verify_verification_challenge(request.user.id, challenge_code):
                    proof_errors["verification_code"] = [
                        "Enter the active live challenge code (BB-XXXX) shown on your Upload page."
                    ]
                if proof_errors:
                    first_err = next(iter(proof_errors.values()))[0]
                    return JsonResponse({"ok": False, "error": first_err, "errors": proof_errors}, status=400)

            watermark_label = f"BuildBack • Seller #{request.user.id}"
            try:
                uploaded_urls = [
                    upload_material_image(f, watermark_text=watermark_label)
                    for f in valid_files
                ]
                owner_proof_url = (
                    upload_material_image(validated_proof, watermark_text=f"BuildBack Proof • Seller #{request.user.id}")
                    if validated_proof
                    else ""
                )
            except Exception as exc:
                return JsonResponse({"ok": False, "error": str(exc)}, status=400)

            raw_approval_token = ""
            with transaction.atomic():
                material = form.save(commit=False)
                material.seller = request.user
                material.site = matched_site
                material.site_pin_verified = pin_verified
                material.is_direct_owner = is_direct_owner
                material.owner_proof_url = owner_proof_url
                if not is_direct_owner:
                    material.owner_verified = False
                    material.status = Material.STATUS_PENDING_OWNER
                elif not pin_verified and not request.user.is_verified_owner:
                    material.owner_verified = False
                    material.status = Material.STATUS_PENDING_VERIFICATION
                else:
                    material.owner_verified = bool(
                        pin_verified or request.user.is_verified_owner or (location_context == Material.CONTEXT_HOUSE and owner_proof_url)
                    )
                    material.status = Material.STATUS_AVAILABLE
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

                loc, _ = Location.objects.update_or_create(
                    owner_type=Location.OWNER_MATERIAL,
                    owner_id=material.id,
                    defaults={
                        "lat": form.cleaned_data["lat"],
                        "lng": form.cleaned_data["lng"],
                        "address": form.cleaned_data.get("address", "").strip(),
                    },
                )

                if not is_direct_owner:
                    raw_approval_token = secrets.token_urlsafe(32)
                    token_hash = hashlib.sha256(raw_approval_token.encode("utf-8")).hexdigest()
                    OwnerApprovalRequest.objects.create(
                        material=material,
                        owner_name=form.cleaned_data["property_owner_name"],
                        owner_email=owner_email,
                        owner_phone=form.cleaned_data["property_owner_phone"],
                        token_hash=token_hash,
                        expires_at=timezone.now() + timedelta(hours=48),
                    )

            if not is_direct_owner and raw_approval_token:
                approval_link = f"{_frontend_base_url(request)}/owner-approval/{raw_approval_token}"
                send_transactional_email(
                    subject=f"BuildBack Owner Approval Needed: {material.name}",
                    message=(
                        f"Hello {material.property_owner_name},\n\n"
                        f"{request.user.name} ({request.user.email}, {request.user.phone}) photographed and submitted leftover material "
                        f'"{material.name}" ({material.quantity} {material.unit}) on your behalf.\n\n'
                        f"This listing is currently HIDDEN from buyers until you approve or reject it.\n"
                        f"Review photos and approve or report as unauthorized here:\n{approval_link}\n\n"
                        "This approval link expires in 48 hours."
                    ),
                    recipient_list=[owner_email],
                )

            security_logger.info(
                "API material created id=%s seller=%s status=%s site_verified=%s",
                material.id,
                request.user.id,
                material.status,
                pin_verified,
            )
            return JsonResponse(
                {
                    "ok": True,
                    "pending_owner_approval": material.status == Material.STATUS_PENDING_OWNER,
                    "pending_owner_verification": material.status == Material.STATUS_PENDING_VERIFICATION,
                    "message": (
                        f"Listing saved privately and sent to {material.property_owner_name} ({owner_email}) for owner approval before going live."
                        if material.status == Material.STATUS_PENDING_OWNER
                        else (
                            "Ownership proof received. Because you are not yet a verified site/property owner, this listing is held privately under Pending Proof until verified."
                            if material.status == Material.STATUS_PENDING_VERIFICATION
                            else "Material listing published."
                        )
                    ),
                    "material": _serialize_material_item(material, loc),
                },
                status=201,
            )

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
    if (
        material.status in (Material.STATUS_PENDING_OWNER, Material.STATUS_PENDING_VERIFICATION)
        and material.seller_id != request.user.id
        and not request.user.is_staff
    ):
        return JsonResponse({"ok": False, "error": "Listing not found."}, status=404)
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

    is_owner = material.seller_id == request.user.id
    approximate_pin = not is_owner and not material.site_pin_verified
    include_contact = material.status == Material.STATUS_AVAILABLE
    already_reported = ListingReport.objects.filter(material=material, reporter=request.user).exists()
    purchases_qs = material.purchases.select_related("buyer", "material")
    if not is_owner:
        purchases_qs = purchases_qs.filter(buyer=request.user)
    purchases_payload = [_serialize_purchase(p, include_buyer_contact=is_owner) for p in purchases_qs]

    return JsonResponse(
        {
            "ok": True,
            "material": _serialize_material_item(
                material,
                mat_location,
                distance_km=road_distance.km if road_distance else None,
                duration_minutes=road_distance.minutes if road_distance else None,
                include_contact=include_contact,
                approximate_location=approximate_pin,
            ),
            "buyer_location": buyer_loc,
            "vehicle_defaults": _serialize_vehicle_defaults(),
            "is_owner": is_owner,
            "already_reported": already_reported,
            "purchases": purchases_payload,
            "report_reasons": [
                {"value": value, "label": label}
                for value, label in ListingReport.REASON_CHOICES
            ],
        }
    )


@never_cache
@_api_login_required
@require_POST
def api_material_edit_view(request, pk):
    if not request.user.is_seller:
        return JsonResponse(
            {"ok": False, "error": "Only Seller accounts can edit material listings."},
            status=403,
        )
    if not request.user.is_email_verified:
        return JsonResponse(
            {
                "ok": False,
                "error": "Verify your email address first before editing material listings.",
                "requires_email_verification": True,
            },
            status=403,
        )
    material = get_object_or_404(Material, pk=pk, seller=request.user)
    if hit_rate_limit("sell_write", f"user:{request.user.id}", limit=20, window_seconds=600):
        return JsonResponse({"ok": False, "error": "Too many listing updates. Please wait a few minutes."}, status=429)

    existing_images = list(material.images.order_by("position", "id"))
    keep_ids = {int(val) for val in request.POST.getlist("keep_image_ids") if str(val).isdigit()}
    kept_images = [img for img in existing_images if img.id in keep_ids]
    new_files = request.FILES.getlist("images")

    image_errors = []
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

    form = MaterialForm(request.POST, instance=material)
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
            status_code = 429 if getattr(exc, "code", None) == "rate_limited" else 403
            security_logger.warning(
                "Blocked unauthorized protected-site edit user=%s material=%s status=%s",
                request.user.id,
                material.id,
                status_code,
            )
            return JsonResponse(
                {
                    "ok": False,
                    "error": exc.messages[0],
                    "errors": {"site_authorization_pin": exc.messages},
                },
                status=status_code,
            )

        watermark_label = f"BuildBack • Seller #{request.user.id}"
        try:
            new_urls = [
                upload_material_image(f, watermark_text=watermark_label)
                for f in valid_files
            ]
        except Exception as exc:
            return JsonResponse({"ok": False, "error": str(exc)}, status=400)

        sold_so_far = material.sold_quantity
        with transaction.atomic():
            material = form.save(commit=False)
            material.initial_quantity = sold_so_far + material.quantity
            material.site = matched_site
            material.site_pin_verified = bool(pin_verified)
            if (
                not pin_verified
                and not request.user.is_verified_owner
                and material.status != Material.STATUS_PENDING_OWNER
            ):
                material.owner_verified = False
                material.status = Material.STATUS_PENDING_VERIFICATION
            elif pin_verified:
                material.owner_verified = True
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
    is_json = (request.content_type or "").split(";")[0].strip().lower() == "application/json"
    payload = _parse_json_body(request) if (is_json and request.body) else {}
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    raw_qty = payload.get("quantity_sold")
    with transaction.atomic():
        material = get_object_or_404(Material.objects.select_for_update(), pk=pk, seller=request.user)
        if material.status in (
            Material.STATUS_UNDER_REVIEW,
            Material.STATUS_PENDING_OWNER,
            Material.STATUS_PENDING_VERIFICATION,
        ):
            return JsonResponse(
                {
                    "ok": False,
                    "error": "This listing cannot be marked sold while under review or pending verification.",
                },
                status=400,
            )
        if raw_qty not in (None, ""):
            try:
                qty_sold = Decimal(str(raw_qty)).quantize(Decimal("0.01"))
            except Exception:
                return JsonResponse({"ok": False, "error": "Enter a valid quantity sold."}, status=400)
            if qty_sold <= Decimal("0.00") or qty_sold > material.quantity:
                return JsonResponse(
                    {"ok": False, "error": f"Quantity sold must be between 0.01 and {material.quantity} {material.unit}."},
                    status=400,
                )
            remaining = _apply_quantity_deduction(material, qty_sold)
            security_logger.info(
                "API material partial sale id=%s seller=%s qty_sold=%s remaining=%s",
                material.id,
                request.user.id,
                qty_sold,
                remaining,
            )
            return JsonResponse(
                {
                    "ok": True,
                    "status": material.status,
                    "remaining_quantity": float(material.remaining_quantity),
                    "sold_quantity": float(material.sold_quantity),
                }
            )

        if material.initial_quantity is None:
            material.initial_quantity = material.quantity
        material.status = Material.STATUS_SOLD
        material.save(update_fields=["status", "initial_quantity"])
    security_logger.info("API material marked sold id=%s seller=%s", material.id, request.user.id)
    return JsonResponse({"ok": True, "status": material.status})


@never_cache
@_api_login_required
@require_POST
def api_material_buy_view(request, pk):
    if hit_rate_limit("buy_write", f"user:{request.user.id}", limit=20, window_seconds=600):
        return JsonResponse({"ok": False, "error": "Too many purchase updates. Please wait a few minutes."}, status=429)

    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    form = MaterialPurchaseForm(data=payload)
    if not form.is_valid():
        return JsonResponse(
            {
                "ok": False,
                "error": "Enter a valid quantity to buy (greater than 0).",
                "errors": form.errors,
            },
            status=400,
        )

    qty_bought = form.cleaned_data["quantity_bought"].quantize(Decimal("0.01"))
    note = form.cleaned_data.get("note", "")

    with transaction.atomic():
        material = get_object_or_404(
            Material.objects.select_for_update().select_related("seller"),
            pk=pk,
        )
        if material.seller_id == request.user.id:
            return JsonResponse({"ok": False, "error": "You cannot buy from your own listing."}, status=400)
        if material.status != Material.STATUS_AVAILABLE:
            return JsonResponse({"ok": False, "error": "This listing is no longer available for purchase."}, status=400)
        if qty_bought > material.quantity:
            return JsonResponse(
                {
                    "ok": False,
                    "error": f"Only {material.quantity} {material.unit} remaining out of {material.effective_initial_quantity} {material.unit}.",
                },
                status=400,
            )

        unit_price = material.unit_selling_price
        total_amount = max(Decimal("0.01"), (unit_price * qty_bought).quantize(Decimal("0.01")))
        remaining_after = _apply_quantity_deduction(material, qty_bought)
        purchase = MaterialPurchase.objects.create(
            material=material,
            buyer=request.user,
            quantity_bought=qty_bought,
            unit_price=unit_price,
            total_amount=total_amount,
            remaining_after=remaining_after,
            note=note,
            seller_acknowledged=False,
        )

    loc = material.get_location()
    approximate_pin = not material.site_pin_verified
    security_logger.info(
        "API material purchased id=%s buyer=%s seller=%s qty=%s remaining=%s",
        material.id,
        request.user.id,
        material.seller_id,
        qty_bought,
        remaining_after,
    )
    return JsonResponse(
        {
            "ok": True,
            "message": (
                f"Purchased {qty_bought} {material.unit} out of {material.effective_initial_quantity} {material.unit}. "
                f"Remaining: {remaining_after} {material.unit}. Seller has been updated."
            ),
            "purchase": _serialize_purchase(purchase, include_buyer_contact=False),
            "material": _serialize_material_item(
                material,
                loc,
                include_contact=material.status == Material.STATUS_AVAILABLE,
                approximate_location=approximate_pin,
            ),
        },
        status=201,
    )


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
    if status_filter not in (
        "all",
        Material.STATUS_AVAILABLE,
        Material.STATUS_SOLD,
        Material.STATUS_UNDER_REVIEW,
        Material.STATUS_PENDING_OWNER,
        Material.STATUS_PENDING_VERIFICATION,
    ):
        status_filter = "all"

    all_qs = Material.objects.filter(seller=request.user)
    active_qs = all_qs.filter(status=Material.STATUS_AVAILABLE)
    active_count = active_qs.count()
    sold_count = all_qs.filter(status=Material.STATUS_SOLD).count()
    review_count = all_qs.filter(status=Material.STATUS_UNDER_REVIEW).count()
    pending_owner_count = all_qs.filter(status=Material.STATUS_PENDING_OWNER).count()
    pending_verify_count = all_qs.filter(status=Material.STATUS_PENDING_VERIFICATION).count()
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

    seller_purchases_qs = MaterialPurchase.objects.filter(material__seller=request.user).select_related("buyer", "material")
    unacknowledged_sales_count = seller_purchases_qs.filter(seller_acknowledged=False).count()
    recent_purchases = [
        _serialize_purchase(p, include_buyer_contact=True)
        for p in seller_purchases_qs[:15]
    ]
    total_units_sold = float(seller_purchases_qs.aggregate(total=Sum("quantity_bought"))["total"] or 0)

    return JsonResponse(
        {
            "ok": True,
            "status_filter": status_filter,
            "dashboard": {
                "total_count": active_count + sold_count + review_count + pending_owner_count + pending_verify_count,
                "active_count": active_count,
                "sold_count": sold_count,
                "review_count": review_count,
                "pending_owner_count": pending_owner_count,
                "pending_verify_count": pending_verify_count,
                "active_value": active_value,
                "avg_discount": max(0, avg_discount),
                "unacknowledged_sales_count": unacknowledged_sales_count,
                "total_units_sold": total_units_sold,
            },
            "recent_purchases": recent_purchases,
            "page": page_obj.number,
            "pages": page_obj.paginator.num_pages,
            "has_next": page_obj.has_next(),
            "has_previous": page_obj.has_previous(),
            "results": [_serialize_material_item(mat, loc_map.get(mat.id)) for mat in page_obj.object_list],
        }
    )


@never_cache
@_api_login_required
@require_POST
def api_my_listings_acknowledge_sales_view(request):
    updated = MaterialPurchase.objects.filter(
        material__seller=request.user,
        seller_acknowledged=False,
    ).update(seller_acknowledged=True)
    return JsonResponse({"ok": True, "acknowledged": updated})


@never_cache
@_api_login_required
@require_POST
def api_material_report_view(request, pk):
    material = get_object_or_404(Material, pk=pk)
    if material.seller_id == request.user.id:
        return JsonResponse({"ok": False, "error": "You cannot report your own listing."}, status=400)

    if hit_rate_limit("report_write", f"user:{request.user.id}", limit=10, window_seconds=600):
        return JsonResponse({"ok": False, "error": "Too many reports submitted. Please wait a few minutes."}, status=429)

    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    if ListingReport.objects.filter(material=material, reporter=request.user).exists():
        return JsonResponse({"ok": False, "error": "You have already reported this listing."}, status=409)

    form = ListingReportForm(data=payload)
    if not form.is_valid():
        return JsonResponse({"ok": False, "error": "Select a valid report reason.", "errors": form.errors}, status=400)

    with transaction.atomic():
        report = ListingReport.objects.create(
            material=material,
            reporter=request.user,
            reason=form.cleaned_data["reason"],
            details=form.cleaned_data["details"],
        )

        # Auto-quarantine if reported by a nearby registered site owner or >= 2 unique reporters.
        quarantine = material.reports.count() >= 2
        owner_quarantined = False
        if not quarantine and report.reason in (
            ListingReport.REASON_UNAUTHORIZED_SITE,
            ListingReport.REASON_STOLEN_PHOTOS,
        ):
            loc = material.get_location()
            if loc:
                for site in ConstructionSite.objects.filter(owner=request.user, is_active=True):
                    dist_m = haversine_km(float(loc.lat), float(loc.lng), float(site.lat), float(site.lng)) * 1000.0
                    if dist_m <= max(500.0, float(site.radius_meters)):
                        quarantine = True
                        owner_quarantined = True
                        break

        if quarantine and material.status == Material.STATUS_AVAILABLE:
            material.status = Material.STATUS_UNDER_REVIEW
            material.owner_verified = False
            material.save(update_fields=["status", "owner_verified"])
            if owner_quarantined and material.seller.is_verified_owner:
                material.seller.is_verified_owner = False
                material.seller.save(update_fields=["is_verified_owner"])
            security_logger.warning(
                "Material quarantined under review id=%s reason=%s reporter=%s",
                material.id,
                report.reason,
                request.user.id,
            )

    return JsonResponse(
        {
            "ok": True,
            "quarantined": material.status == Material.STATUS_UNDER_REVIEW,
            "status": material.status,
            "message": (
                "Listing has been suspended under review for site-ownership verification."
                if material.status == Material.STATUS_UNDER_REVIEW
                else "Report submitted. Thank you for helping keep site listings verified."
            ),
        },
        status=201,
    )


@never_cache
@_api_login_required
def api_sites_collection_view(request):
    if request.method == "GET":
        sites = list(ConstructionSite.objects.filter(owner=request.user, is_active=True))
        return JsonResponse(
            {
                "ok": True,
                "sites": [
                    {
                        "id": s.id,
                        "site_name": s.site_name,
                        "address": s.address,
                        "permit_ref": s.permit_ref,
                        "lat": float(s.lat),
                        "lng": float(s.lng),
                        "radius_meters": s.radius_meters,
                        "created_at": s.created_at.isoformat(),
                    }
                    for s in sites
                ],
            }
        )

    if request.method == "POST":
        if not request.user.is_seller:
            return JsonResponse(
                {"ok": False, "error": "Only Seller accounts can register protected construction sites."},
                status=403,
            )
        if not request.user.is_email_verified:
            return JsonResponse(
                {
                    "ok": False,
                    "error": "Verify your email address first before registering a protected construction site.",
                    "requires_email_verification": True,
                },
                status=403,
            )
        payload = _parse_json_body(request)
        if payload is None:
            return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

        form = ConstructionSiteForm(data=payload)
        if not form.is_valid():
            first_err = next(iter(form.errors.values()))[0] if form.errors else "Please check the site protection fields."
            return JsonResponse({"ok": False, "error": first_err, "errors": form.errors}, status=400)

        overlap = find_overlapping_site(
            lat=float(form.cleaned_data["lat"]),
            lng=float(form.cleaned_data["lng"]),
            radius_meters=form.cleaned_data["radius_meters"],
            exclude_user=request.user,
        )
        if overlap is not None:
            security_logger.warning(
                "Blocked overlapping site registration user=%s existing_site=%s",
                request.user.id,
                overlap.id,
            )
            return JsonResponse(
                {
                    "ok": False,
                    "error": (
                        f'This location overlaps an existing protected site ("{overlap.site_name}"). '
                        "Use a tighter plot radius (50-300 m) or submit an ownership dispute if this is your plot."
                    ),
                    "overlapping_site_id": overlap.id,
                },
                status=409,
            )

        site = ConstructionSite(
            owner=request.user,
            site_name=form.cleaned_data["site_name"],
            address=form.cleaned_data["address"],
            permit_ref=form.cleaned_data["permit_ref"],
            lat=form.cleaned_data["lat"],
            lng=form.cleaned_data["lng"],
            radius_meters=form.cleaned_data["radius_meters"],
        )
        site.set_pin(form.cleaned_data["site_pin"])
        site.save()

        # Retroactively quarantine unverified third-party listings already posted inside this newly protected plot
        quarantined_existing_count = 0
        other_active = Material.objects.filter(
            status=Material.STATUS_AVAILABLE,
            site_pin_verified=False,
        ).exclude(seller=request.user)
        other_loc_map = {
            loc.owner_id: loc
            for loc in Location.objects.filter(
                owner_type=Location.OWNER_MATERIAL,
                owner_id__in=list(other_active.values_list("id", flat=True)),
            )
        }
        for other_mat in other_active:
            mat_loc = other_loc_map.get(other_mat.id)
            if not mat_loc:
                continue
            dist_m = haversine_km(float(mat_loc.lat), float(mat_loc.lng), float(site.lat), float(site.lng)) * 1000.0
            if dist_m <= float(site.radius_meters):
                other_mat.status = Material.STATUS_UNDER_REVIEW
                other_mat.owner_verified = False
                other_mat.save(update_fields=["status", "owner_verified"])
                quarantined_existing_count += 1

        security_logger.info(
            "Construction site protected id=%s owner=%s quarantined_existing=%s",
            site.id,
            request.user.id,
            quarantined_existing_count,
        )
        return JsonResponse(
            {
                "ok": True,
                "quarantined_existing_count": quarantined_existing_count,
                "site": {
                    "id": site.id,
                    "site_name": site.site_name,
                    "address": site.address,
                    "permit_ref": site.permit_ref,
                    "lat": float(site.lat),
                    "lng": float(site.lng),
                    "radius_meters": site.radius_meters,
                    "created_at": site.created_at.isoformat(),
                },
            },
            status=201,
        )

    return JsonResponse({"ok": False, "error": "Method not allowed."}, status=405)


@never_cache
@_api_login_required
@require_POST
def api_site_delete_view(request, pk):
    site = get_object_or_404(ConstructionSite, pk=pk, owner=request.user)
    site.is_active = False
    site.save(update_fields=["is_active"])
    security_logger.info("Construction site deactivated id=%s owner=%s", site.id, request.user.id)
    return JsonResponse({"ok": True})


@never_cache
@_api_login_required
@require_POST
def api_site_dispute_view(request, pk):
    site = get_object_or_404(ConstructionSite, pk=pk, is_active=True)
    if site.owner_id == request.user.id:
        return JsonResponse({"ok": False, "error": "You already own this site lock."}, status=400)

    if hit_rate_limit("site_dispute", f"user:{request.user.id}", limit=10, window_seconds=600):
        return JsonResponse({"ok": False, "error": "Too many dispute requests. Please wait a few minutes."}, status=429)

    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    if SiteDispute.objects.filter(site=site, challenger=request.user).exists():
        return JsonResponse({"ok": False, "error": "You have already submitted an ownership dispute for this site."}, status=409)

    form = SiteDisputeForm(data=payload)
    if not form.is_valid():
        first_err = next(iter(form.errors.values()))[0] if form.errors else "Provide your permit/RERA reference."
        return JsonResponse({"ok": False, "error": first_err, "errors": form.errors}, status=400)

    with transaction.atomic():
        dispute = SiteDispute.objects.create(
            site=site,
            challenger=request.user,
            claimant_permit_ref=form.cleaned_data["claimant_permit_ref"],
            details=form.cleaned_data["details"],
        )
        revoked = site.disputes.count() >= 2
        if revoked:
            site.is_active = False
            site.save(update_fields=["is_active"])
            site.disputes.update(status=SiteDispute.STATUS_REVOKED)
            security_logger.warning("Disputed site lock auto-revoked site=%s challenger=%s", site.id, request.user.id)
        else:
            security_logger.warning("Site lock disputed site=%s challenger=%s", site.id, request.user.id)

    return JsonResponse(
        {
            "ok": True,
            "revoked": revoked,
            "dispute_id": dispute.id,
            "message": (
                "Multiple ownership disputes received — this site lock has been deactivated."
                if revoked
                else "Ownership dispute submitted for admin review against the registered permit reference."
            ),
        },
        status=201,
    )


@never_cache
@_api_login_required
@require_GET
def api_site_check_view(request):
    try:
        lat = float(request.GET.get("lat", ""))
        lng = float(request.GET.get("lng", ""))
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "Valid lat and lng parameters are required."}, status=400)

    site, dist_m = find_matching_protected_site(lat, lng, user=request.user)
    if site is None:
        return JsonResponse({"ok": True, "protected": False, "requires_pin": False})

    is_owner = site.owner_id == request.user.id
    return JsonResponse(
        {
            "ok": True,
            "protected": True,
            "site_id": site.id,
            "is_owner": is_owner,
            "requires_pin": not is_owner,
            "site_name": site.site_name,
            "distance_meters": round(dist_m) if dist_m is not None else 0,
        }
    )


@never_cache
@_api_login_required
@require_POST
def api_material_verify_ownership_view(request, pk):
    if not request.user.is_staff:
        return JsonResponse({"ok": False, "error": "Staff moderator access required."}, status=403)

    material = get_object_or_404(Material.objects.select_related("seller"), pk=pk)
    payload = _parse_json_body(request)
    if payload is None:
        return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

    decision = str(payload.get("decision") or "").strip().lower()
    if decision not in ("approve", "reject"):
        return JsonResponse({"ok": False, "error": "Decision must be approve or reject."}, status=400)

    with transaction.atomic():
        if decision == "approve":
            material.status = Material.STATUS_AVAILABLE
            material.owner_verified = True
            material.save(update_fields=["status", "owner_verified"])
            if not material.seller.is_verified_owner:
                material.seller.is_verified_owner = True
                material.seller.save(update_fields=["is_verified_owner"])
            security_logger.info("Moderator approved ownership proof material=%s staff=%s", material.id, request.user.id)
        else:
            material.status = Material.STATUS_UNDER_REVIEW
            material.owner_verified = False
            material.save(update_fields=["status", "owner_verified"])
            if material.seller.is_verified_owner:
                material.seller.is_verified_owner = False
                material.seller.save(update_fields=["is_verified_owner"])
            security_logger.warning("Moderator rejected self-claimed ownership material=%s staff=%s", material.id, request.user.id)

    return JsonResponse(
        {
            "ok": True,
            "status": material.status,
            "owner_verified": material.owner_verified,
            "seller_is_verified_owner": material.seller.is_verified_owner,
        }
    )


@never_cache
@require_POST
def api_calculator_estimate_view(request):
    return calculator_estimate_view(request)


@never_cache
@_api_login_required
@require_GET
def api_verification_challenge_view(request):
    code = issue_verification_challenge(request.user.id)
    return JsonResponse({"ok": True, "challenge_code": code, "expires_in_seconds": 7200})


@never_cache
def api_owner_approval_view(request, token):
    ip = get_client_ip(request)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    if hit_rate_limit("owner_approval_ip", f"ip:{ip}", limit=20, window_seconds=600) or hit_rate_limit(
        "owner_approval_tok", f"tok:{token_hash}", limit=10, window_seconds=600
    ):
        return JsonResponse(
            {"ok": False, "error": "Too many approval requests. Please wait a few minutes and try again."},
            status=429,
        )

    approval = get_object_or_404(
        OwnerApprovalRequest.objects.select_related("material", "material__seller").prefetch_related("material__images"),
        token_hash=token_hash,
    )
    material = approval.material
    loc = material.get_location()
    is_expired = approval.expires_at <= timezone.now()

    if request.method == "GET":
        return JsonResponse(
            {
                "ok": True,
                "approval": {
                    "status": approval.status,
                    "status_display": approval.get_status_display(),
                    "is_expired": is_expired,
                    "owner_name": approval.owner_name,
                    "owner_email": approval.owner_email,
                    "decision_note": approval.decision_note,
                    "expires_at": approval.expires_at.isoformat(),
                    "decided_at": approval.decided_at.isoformat() if approval.decided_at else None,
                    "uploader": {
                        "name": material.seller.name,
                        "email": material.seller.email,
                        "phone": material.seller.phone,
                    },
                    "material": _serialize_material_item(material, loc, include_contact=False),
                },
            }
        )

    if request.method == "POST":
        if approval.status != OwnerApprovalRequest.STATUS_PENDING:
            return JsonResponse(
                {"ok": False, "error": f"This request has already been {approval.get_status_display().lower()}."},
                status=409,
            )
        if is_expired:
            return JsonResponse({"ok": False, "error": "This owner approval link has expired."}, status=410)

        payload = _parse_json_body(request)
        if payload is None:
            return JsonResponse({"ok": False, "error": "Invalid JSON payload."}, status=400)

        form = OwnerApprovalDecisionForm(data=payload)
        if not form.is_valid():
            first_err = next(iter(form.errors.values()))[0] if form.errors else "Choose approve or reject."
            return JsonResponse({"ok": False, "error": first_err, "errors": form.errors}, status=400)

        decision = form.cleaned_data["decision"]
        note = form.cleaned_data.get("decision_note", "")
        now = timezone.now()

        with transaction.atomic():
            if decision == "approve":
                approval.status = OwnerApprovalRequest.STATUS_APPROVED
                approval.decision_note = note
                approval.decided_at = now
                approval.save(update_fields=["status", "decision_note", "decided_at"])
                material.status = Material.STATUS_AVAILABLE
                material.owner_verified = True
                material.save(update_fields=["status", "owner_verified"])
                security_logger.info("Owner approved material=%s approval=%s", material.id, approval.id)
                msg = "Listing approved and published on BuildBack."
            else:
                approval.status = OwnerApprovalRequest.STATUS_REJECTED
                approval.decision_note = note
                approval.decided_at = now
                approval.save(update_fields=["status", "decision_note", "decided_at"])
                material.status = Material.STATUS_UNDER_REVIEW
                material.owner_verified = False
                material.save(update_fields=["status", "owner_verified"])
                security_logger.warning("Owner rejected unauthorized material=%s approval=%s", material.id, approval.id)
                msg = "Unauthorized upload rejected. The listing stays hidden and flagged for review."

        return JsonResponse(
            {
                "ok": True,
                "status": approval.status,
                "material_status": material.status,
                "message": msg,
            }
        )

    return JsonResponse({"ok": False, "error": "Method not allowed."}, status=405)
