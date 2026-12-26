import hashlib
import io
import math
import secrets
from decimal import Decimal

from django.core.cache import cache
from django.core.exceptions import ValidationError
from PIL import Image, ImageDraw, ImageFont, ImageStat

from marketplace.models import ConstructionSite, MaterialImage
from marketplace.security import clear_rate_limit, is_rate_limited, record_failure
from marketplace.services.distance import bounding_box, haversine_km

UNIFORM_HASHES = {"0" * 16, "f" * 16}


def find_matching_protected_site(lat: float, lng: float, *, user=None):
    """Return the matching active ConstructionSite covering (lat, lng).

    Neighbor-safe rule: if `user` owns an active site covering (lat, lng),
    that own site takes precedence over any touching neighbor's buffer.
    """
    min_lat, max_lat, min_lng, max_lng = bounding_box(float(lat), float(lng), 1.0)
    candidates = ConstructionSite.objects.filter(
        is_active=True,
        lat__gte=Decimal(str(round(min_lat, 6))),
        lat__lte=Decimal(str(round(max_lat, 6))),
        lng__gte=Decimal(str(round(min_lng, 6))),
        lng__lte=Decimal(str(round(max_lng, 6))),
    ).select_related("owner")

    own_site = None
    own_dist_m = None
    closest_site = None
    closest_dist_m = None
    for site in candidates:
        dist_m = haversine_km(float(lat), float(lng), float(site.lat), float(site.lng)) * 1000.0
        if dist_m <= float(site.radius_meters):
            if user is not None and site.owner_id == user.id:
                if own_dist_m is None or dist_m < own_dist_m:
                    own_site = site
                    own_dist_m = dist_m
            if closest_dist_m is None or dist_m < closest_dist_m:
                closest_site = site
                closest_dist_m = dist_m
    if own_site is not None:
        return own_site, own_dist_m
    return closest_site, closest_dist_m


def find_overlapping_site(*, lat: float, lng: float, radius_meters: int, exclude_user=None):
    """Detect if a new site center falls inside or swallows another owner's active ConstructionSite."""
    min_lat, max_lat, min_lng, max_lng = bounding_box(float(lat), float(lng), 1.0)
    qs = ConstructionSite.objects.filter(
        is_active=True,
        lat__gte=Decimal(str(round(min_lat, 6))),
        lat__lte=Decimal(str(round(max_lat, 6))),
        lng__gte=Decimal(str(round(min_lng, 6))),
        lng__lte=Decimal(str(round(max_lng, 6))),
    )
    if exclude_user is not None:
        qs = qs.exclude(owner=exclude_user)

    for existing in qs:
        dist_m = haversine_km(float(lat), float(lng), float(existing.lat), float(existing.lng)) * 1000.0
        if dist_m <= max(float(existing.radius_meters), float(radius_meters)):
            return existing
    return None


def verify_site_upload_authorization(*, user, lat: float, lng: float, site_pin: str = "", ip: str = ""):
    """Enforce site-owner PIN protection with brute-force rate limiting."""
    site, _dist_m = find_matching_protected_site(lat, lng, user=user)
    if site is None:
        return None, False

    if site.owner_id == user.id:
        return site, True

    user_key = f"{user.id}:{site.id}"
    ip_key = f"{ip or 'unknown'}:{site.id}"
    if is_rate_limited("site_pin_user", user_key, limit=5) or is_rate_limited("site_pin_ip", ip_key, limit=10):
        raise ValidationError(
            "Too many wrong Site Authorization PIN attempts. Please wait 10 minutes before trying again.",
            code="rate_limited",
        )

    if site.check_pin((site_pin or "").strip()):
        clear_rate_limit("site_pin_user", user_key)
        clear_rate_limit("site_pin_ip", ip_key)
        return site, True

    if (site_pin or "").strip():
        record_failure("site_pin_user", user_key, window_seconds=600)
        record_failure("site_pin_ip", ip_key, window_seconds=600)

    raise ValidationError(
        f'This pickup pin falls inside the protected construction site "{site.site_name}". '
        "Enter the owner's Site Authorization PIN or ask the site owner to publish this listing."
    )


def issue_verification_challenge(user_id: int) -> str:
    """Issue a 2-hour per-user verification code to include in inside-house/site proof photos."""
    cache_key = f"owner_challenge:{user_id}"
    existing = cache.get(cache_key)
    if existing:
        return existing
    code = f"BB-{secrets.randbelow(9000) + 1000}"
    cache.set(cache_key, code, timeout=7200)
    return code


def verify_verification_challenge(user_id: int, submitted_code: str) -> bool:
    """Validate that submitted_code matches the active challenge issued for user_id."""
    cache_key = f"owner_challenge:{user_id}"
    expected = cache.get(cache_key)
    return bool(expected and submitted_code and submitted_code.strip().upper() == expected)


def obfuscate_site_coordinates(material_id: int, lat: float, lng: float) -> tuple[float, float]:
    """Return a deterministic ~155m neighborhood coordinate offset to shield exact site locations."""
    angle = ((int(material_id) * 137) % 360) * (math.pi / 180.0)
    delta_lat = 0.0014 * math.cos(angle)
    delta_lng = 0.0014 * math.sin(angle)
    return round(float(lat) + delta_lat, 4), round(float(lng) + delta_lng, 4)


def compute_image_fingerprints(uploaded_file) -> tuple[str, str, tuple[int, int]]:
    """Compute SHA-256 digest and 64-bit difference hash (dHash) for duplicate/stolen image detection."""
    uploaded_file.seek(0)
    raw = uploaded_file.read()
    sha256_hex = hashlib.sha256(raw).hexdigest()

    with Image.open(io.BytesIO(raw)) as img:
        dims = img.size
        gray = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        pixels = list(gray.getdata())

    bits = 0
    for row in range(8):
        offset = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if pixels[offset + col] > pixels[offset + col + 1] else 0)
    dhash_hex = f"{bits:016x}"
    uploaded_file.seek(0)
    return sha256_hex, dhash_hex, dims


def hamming_distance_hex(hex_a: str, hex_b: str) -> int:
    if not hex_a or not hex_b or len(hex_a) != len(hex_b):
        return 64
    return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()


def check_duplicate_third_party_images(
    files,
    *,
    user,
    exclude_material_id: int | None = None,
) -> list[tuple[str, str]]:
    """Reject images that match another seller's uploaded photos (exact SHA-256 or perceptual dHash)."""
    other_images_qs = MaterialImage.objects.exclude(material__seller=user)
    if exclude_material_id:
        other_images_qs = other_images_qs.exclude(material_id=exclude_material_id)

    other_hashes = list(
        other_images_qs.exclude(sha256_hash="", perceptual_hash="").values_list(
            "sha256_hash", "perceptual_hash", "material_id"
        )
    )
    known_sha = {row[0]: row[2] for row in other_hashes if row[0]}

    fingerprints = []
    for f in files:
        sha256_hex, dhash_hex, (width, height) = compute_image_fingerprints(f)
        if sha256_hex in known_sha:
            raise ValidationError(
                f"'{f.name}' is identical to a photo already uploaded by another seller. "
                "Reusing third-party site photos is prohibited."
            )

        if width >= 32 and height >= 32 and dhash_hex not in UNIFORM_HASHES:
            for _other_sha, other_dhash, _mat_id in other_hashes:
                if not other_dhash or other_dhash in UNIFORM_HASHES:
                    continue
                if hamming_distance_hex(dhash_hex, other_dhash) <= 4:
                    raise ValidationError(
                        f"'{f.name}' visually matches an existing listing photo from another seller. "
                        "Please capture fresh photos of your own material."
                    )

        fingerprints.append((sha256_hex, dhash_hex))
    return fingerprints


def validate_proof_image(
    proof_file,
    *,
    material_fingerprints: list[tuple[str, str]],
    user,
) -> None:
    """Ensure private ownership proof photo is genuine, non-blank, and distinct from material/third-party photos."""
    sha_hex, dhash_hex, (width, height) = compute_image_fingerprints(proof_file)
    proof_file.seek(0)
    with Image.open(proof_file) as img:
        gray = img.convert("L")
        stddev = ImageStat.Stat(gray).stddev[0]
    proof_file.seek(0)

    if width >= 32 and height >= 32 and stddev < 2.0:
        raise ValidationError(
            "Ownership proof image appears blank or solid-colored. Upload a clear photo of your bill, permit, or handwritten code beside the material."
        )

    mat_shas = {row[0] for row in material_fingerprints if row[0]}
    if sha_hex in mat_shas:
        raise ValidationError(
            "Ownership proof cannot be the exact same photo as the material listing image. Upload your bill, permit, or code photo separately."
        )

    if width >= 32 and height >= 32 and dhash_hex not in UNIFORM_HASHES:
        for _mat_sha, mat_dhash in material_fingerprints:
            if mat_dhash and mat_dhash not in UNIFORM_HASHES and hamming_distance_hex(dhash_hex, mat_dhash) <= 6:
                raise ValidationError(
                    "Ownership proof photo visually matches the material image. Capture your separate invoice, property document, or handwritten code photo."
                )

    check_duplicate_third_party_images([proof_file], user=user)


def sanitize_and_watermark_image(uploaded_file, watermark_text: str | None = None) -> tuple[bytes, str, str]:
    """Re-encode pixel data without EXIF/GPS metadata and apply a subtle BuildBack attribution tag."""
    format_ext_map = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
    uploaded_file.seek(0)
    with Image.open(uploaded_file) as img:
        img_format = (img.format or "JPEG").upper()
        ext = format_ext_map.get(img_format, ".jpg")
        save_fmt = img_format if img_format in format_ext_map else "JPEG"
        has_alpha = save_fmt in ("PNG", "WEBP") and img.mode in ("RGBA", "LA", "P")

        clean_img = Image.new("RGBA" if has_alpha else "RGB", img.size)
        clean_img.paste(img.convert(clean_img.mode))

        if watermark_text and clean_img.width >= 160 and clean_img.height >= 120:
            overlay = clean_img.convert("RGBA")
            badge_layer = Image.new("RGBA", overlay.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(badge_layer)
            font = ImageFont.load_default()
            label = watermark_text[:48]
            bbox = draw.textbbox((0, 0), label, font=font)
            text_w = bbox[2] - bbox[0]
            text_h = bbox[3] - bbox[1]
            pad_x, pad_y = 8, 5
            margin = 10
            box_w = text_w + pad_x * 2
            box_h = text_h + pad_y * 2
            x0 = max(margin, overlay.width - box_w - margin)
            y0 = max(margin, overlay.height - box_h - margin)
            draw.rounded_rectangle(
                [x0, y0, x0 + box_w, y0 + box_h],
                radius=6,
                fill=(26, 36, 30, 155),
            )
            draw.text((x0 + pad_x, y0 + pad_y), label, font=font, fill=(246, 247, 242, 235))
            composited = Image.alpha_composite(overlay, badge_layer)
            clean_img = composited if has_alpha else composited.convert("RGB")

        out = io.BytesIO()
        clean_img.save(out, format=save_fmt)
        return out.getvalue(), save_fmt, ext
