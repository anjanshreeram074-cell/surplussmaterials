import io
import re
import uuid
from pathlib import Path

import cloudinary.uploader
from django.conf import settings
from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

CATEGORY_LABELS = {
    "tiles": "Tiles",
    "cement": "Cement",
    "bricks": "Bricks",
    "steel": "Steel",
    "pipes": "Pipes",
    "other": "Other",
}

CATEGORY_FILENAME_HINTS = {
    "tiles": {"tile", "tiles", "ceramic", "porcelain", "vitrified", "granite", "marble"},
    "cement": {"cement", "mortar", "concrete", "opc", "ppc", "putty"},
    "bricks": {"brick", "bricks", "aac", "block", "blocks", "paver"},
    "steel": {"steel", "rebar", "tmt", "rod", "rods", "iron", "beam"},
    "pipes": {"pipe", "pipes", "pvc", "cpvc", "upvc", "hdpe", "conduit"},
}


def check_filename_category_mismatch(filename: str, expected_category: str | None) -> str | None:
    """Return a conflicting category label if filename explicitly names a different material."""
    if not expected_category or expected_category not in CATEGORY_FILENAME_HINTS:
        return None
    tokens = set(re.findall(r"[a-z]+", (filename or "").lower()))
    if not tokens:
        return None
    if tokens & CATEGORY_FILENAME_HINTS[expected_category]:
        return None
    for cat_slug, hints in CATEGORY_FILENAME_HINTS.items():
        if cat_slug != expected_category and (tokens & hints):
            return CATEGORY_LABELS.get(cat_slug, cat_slug.title())
    return None


def validate_image_file(uploaded_file, expected_category: str | None = None) -> None:
    """Validate uploaded image size, MIME type, image header, and obvious category mismatch."""
    max_bytes = getattr(settings, "MAX_IMAGE_SIZE_BYTES", 5 * 1024 * 1024)
    allowed_types = getattr(
        settings,
        "ALLOWED_IMAGE_TYPES",
        ("image/jpeg", "image/png", "image/webp"),
    )

    if uploaded_file.size > max_bytes:
        max_mb = max_bytes // (1024 * 1024)
        raise ValidationError(f"'{uploaded_file.name}' exceeds the {max_mb} MB size limit.")

    content_type = getattr(uploaded_file, "content_type", "") or ""
    if content_type.lower() not in allowed_types:
        raise ValidationError(
            f"'{uploaded_file.name}' has unsupported type '{content_type}'. Use JPG, PNG, or WEBP."
        )

    mismatch_cat = check_filename_category_mismatch(uploaded_file.name, expected_category)
    if mismatch_cat:
        expected_label = CATEGORY_LABELS.get(expected_category, expected_category)
        raise ValidationError(
            f"'{uploaded_file.name}' looks like a {mismatch_cat} photo, but selected category is {expected_label}. "
            f"Please upload real photos of the actual {expected_label}."
        )

    try:
        uploaded_file.seek(0)
        raw = uploaded_file.read()
        with Image.open(io.BytesIO(raw)) as img:
            img_format = (img.format or "").upper()
            width, height = img.size
            img.verify()
        if img_format not in ("JPEG", "PNG", "WEBP"):
            raise ValidationError(
                f"'{uploaded_file.name}' has unsupported image format. Use JPG, PNG, or WEBP."
            )
        if width < 1 or height < 1:
            raise ValidationError(f"'{uploaded_file.name}' has invalid image dimensions.")
        uploaded_file.seek(0)
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValidationError(f"'{uploaded_file.name}' is not a valid image file.") from exc


def validate_uploaded_images(files, existing_count: int = 0, expected_category: str | None = None) -> list:
    """Validate total image count (1-5) and each newly uploaded file."""
    max_images = getattr(settings, "MAX_UPLOAD_IMAGES", 5)
    file_list = [f for f in (files or []) if f]
    total_count = existing_count + len(file_list)

    if total_count < 1:
        raise ValidationError("Please upload at least 1 material image.")
    if total_count > max_images:
        raise ValidationError(f"You can attach at most {max_images} images per listing.")

    for f in file_list:
        validate_image_file(f, expected_category=expected_category)

    return file_list


def upload_material_image(uploaded_file) -> str:
    """Upload a validated image file to Cloudinary (or local media in DEBUG when unconfigured)."""
    cloud_name = getattr(settings, "CLOUDINARY_CLOUD_NAME", "")
    api_key = getattr(settings, "CLOUDINARY_API_KEY", "")
    api_secret = getattr(settings, "CLOUDINARY_API_SECRET", "")
    if not (cloud_name and api_key and api_secret):
        if getattr(settings, "DEBUG", False):
            format_ext_map = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
            media_dir = Path(settings.MEDIA_ROOT) / "materials"
            media_dir.mkdir(parents=True, exist_ok=True)
            uploaded_file.seek(0)
            with Image.open(uploaded_file) as img:
                img_format = (img.format or "JPEG").upper()
                ext = format_ext_map.get(img_format, ".jpg")
                save_fmt = img_format if img_format in format_ext_map else "JPEG"
                # Re-encode pixel data without EXIF/GPS metadata.
                clean_img = Image.new(
                    "RGBA" if (save_fmt in ("PNG", "WEBP") and img.mode in ("RGBA", "LA", "P")) else "RGB",
                    img.size,
                )
                clean_img.paste(img.convert(clean_img.mode))
                filename = f"{uuid.uuid4().hex}{ext}"
                clean_img.save(media_dir / filename, format=save_fmt)
            return f"{settings.MEDIA_URL}materials/{filename}"
        raise RuntimeError(
            "Cloudinary credentials are not configured. Set CLOUDINARY_CLOUD_NAME, "
            "CLOUDINARY_API_KEY, and CLOUDINARY_API_SECRET in .env."
        )

    uploaded_file.seek(0)
    result = cloudinary.uploader.upload(
        uploaded_file,
        folder="buildback/materials",
        resource_type="image",
        transformation=[{"quality": "auto", "fetch_format": "auto"}],
    )
    url = result.get("secure_url") or result.get("url")
    if not url:
        raise RuntimeError("Cloudinary upload succeeded without returning a secure URL.")
    return url
