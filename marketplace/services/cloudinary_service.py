import io
import uuid
from pathlib import Path

import cloudinary.uploader
from django.conf import settings
from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError


def validate_image_file(uploaded_file) -> None:
    """Validate uploaded image size, MIME type, and actual image header."""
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

    try:
        uploaded_file.seek(0)
        raw = uploaded_file.read()
        with Image.open(io.BytesIO(raw)) as img:
            img.verify()
        uploaded_file.seek(0)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValidationError(f"'{uploaded_file.name}' is not a valid image file.") from exc


def validate_uploaded_images(files, existing_count: int = 0) -> list:
    """Validate total image count (1-5) and each newly uploaded file."""
    max_images = getattr(settings, "MAX_UPLOAD_IMAGES", 5)
    file_list = [f for f in (files or []) if f]
    total_count = existing_count + len(file_list)

    if total_count < 1:
        raise ValidationError("Please upload at least 1 material image.")
    if total_count > max_images:
        raise ValidationError(f"You can attach at most {max_images} images per listing.")

    for f in file_list:
        validate_image_file(f)

    return file_list


def upload_material_image(uploaded_file) -> str:
    """Upload a validated image file to Cloudinary (or local media in DEBUG when unconfigured)."""
    cloud_name = getattr(settings, "CLOUDINARY_CLOUD_NAME", "")
    api_key = getattr(settings, "CLOUDINARY_API_KEY", "")
    api_secret = getattr(settings, "CLOUDINARY_API_SECRET", "")
    if not (cloud_name and api_key and api_secret):
        if getattr(settings, "DEBUG", False):
            media_dir = Path(settings.MEDIA_ROOT) / "materials"
            media_dir.mkdir(parents=True, exist_ok=True)
            ext = Path(uploaded_file.name).suffix.lower() or ".jpg"
            filename = f"{uuid.uuid4().hex}{ext}"
            uploaded_file.seek(0)
            with open(media_dir / filename, "wb") as dest:
                for chunk in uploaded_file.chunks():
                    dest.write(chunk)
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
        raise RuntimeError("Cloudinary upload succeeded without returning an image URL.")
    return url
