import os
import sys
from pathlib import Path

import cloudinary
import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv(
    "SECRET_KEY",
    "django-insecure-buildback-dev-only-change-before-deploy",
)

DEBUG = os.getenv("DEBUG", "False").lower() in ("true", "1", "yes")

ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
    if host.strip()
]

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CSRF_TRUSTED_ORIGINS",
        "http://localhost:8000,http://127.0.0.1:8000,http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if origin.strip()
]

_raw_frontend_urls = [
    url.strip().rstrip("/")
    for url in os.getenv("FRONTEND_URL", "http://localhost:3000").split(",")
    if url.strip()
]
FRONTEND_URL = _raw_frontend_urls[0] if _raw_frontend_urls else "http://localhost:3000"
for _fe_url in _raw_frontend_urls:
    if _fe_url not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_fe_url)

_default_allow_vercel = (
    "True" if (os.getenv("RAILWAY_ENVIRONMENT") or os.getenv("RENDER") or not DEBUG) else "False"
)
if os.getenv("ALLOW_VERCEL_PREVIEWS", _default_allow_vercel).lower() in ("true", "1", "yes"):
    if "https://*.vercel.app" not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append("https://*.vercel.app")

# Auto-register Render domains when deployed on Render
_render_host = os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _render_host:
    if _render_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_render_host)
    _render_origin = f"https://{_render_host}"
    if _render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_render_origin)
if os.getenv("RENDER") and ".onrender.com" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(".onrender.com")

# Auto-register Vercel domains when deployed on Vercel
for _vercel_env in ("VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
    _vercel_host = os.getenv(_vercel_env, "").strip()
    if _vercel_host:
        if _vercel_host not in ALLOWED_HOSTS:
            ALLOWED_HOSTS.append(_vercel_host)
        _vercel_origin = f"https://{_vercel_host}"
        if _vercel_origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(_vercel_origin)
if os.getenv("VERCEL") and ".vercel.app" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(".vercel.app")

# Auto-register Railway domains when deployed on Railway
for _rail_env in ("RAILWAY_PUBLIC_DOMAIN", "RAILWAY_PRIVATE_DOMAIN"):
    _rail_host = os.getenv(_rail_env, "").strip()
    if _rail_host and _rail_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_rail_host)
    if _rail_env == "RAILWAY_PUBLIC_DOMAIN" and _rail_host:
        _rail_origin = f"https://{_rail_host}"
        if _rail_origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(_rail_origin)
if os.getenv("RAILWAY_ENVIRONMENT"):
    for _wild in (".up.railway.app", ".railway.internal"):
        if _wild not in ALLOWED_HOSTS:
            ALLOWED_HOSTS.append(_wild)

TRUST_PROXY_HEADERS = os.getenv("TRUST_PROXY_HEADERS", "False").lower() in ("true", "1", "yes")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "marketplace",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "buildback.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "buildback.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "marketplace.context_processors.site_settings",
            ],
        },
    },
]

WSGI_APPLICATION = "buildback.wsgi.application"
ASGI_APPLICATION = "buildback.asgi.application"

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL:
    DATABASES = {
        "default": dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=600,
            conn_health_checks=True,
        )
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME", "buildback"),
            "USER": os.getenv("DB_USER", "postgres"),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "127.0.0.1"),
            "PORT": os.getenv("DB_PORT", "5432"),
            "CONN_MAX_AGE": 600,
            "CONN_HEALTH_CHECKS": True,
        }
    }

REDIS_URL = os.getenv("REDIS_URL", "").strip()
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
        }
    }

AUTH_USER_MODEL = "marketplace.User"
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "home"

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.getenv("MEDIA_ROOT", str(BASE_DIR / "media")))
ALLOW_LOCAL_MEDIA = os.getenv("ALLOW_LOCAL_MEDIA", "False").lower() in ("true", "1", "yes")

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Google Maps keys (browser JS vs server-side Distance Matrix)
GOOGLE_MAPS_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "").strip()
GOOGLE_MAPS_SERVER_API_KEY = (
    os.getenv("GOOGLE_MAPS_SERVER_API_KEY", "").strip() or GOOGLE_MAPS_API_KEY
)

# Cloudinary configuration
CLOUDINARY_CLOUD_NAME = os.getenv("CLOUDINARY_CLOUD_NAME", "")
CLOUDINARY_API_KEY = os.getenv("CLOUDINARY_API_KEY", "")
CLOUDINARY_API_SECRET = os.getenv("CLOUDINARY_API_SECRET", "")

if CLOUDINARY_CLOUD_NAME and CLOUDINARY_API_KEY and CLOUDINARY_API_SECRET:
    cloudinary.config(
        cloud_name=CLOUDINARY_CLOUD_NAME,
        api_key=CLOUDINARY_API_KEY,
        api_secret=CLOUDINARY_API_SECRET,
        secure=True,
    )

# Marketplace and calculator settings
CURRENCY_SYMBOL = os.getenv("CURRENCY_SYMBOL", "₹")
SEARCH_RADIUS_KM = float(os.getenv("SEARCH_RADIUS_KM", "20"))
DISTANCE_CACHE_DAYS = int(os.getenv("DISTANCE_CACHE_DAYS", "7"))
PASSWORD_RESET_TIMEOUT = 3600  # 1 hour

# Email configuration (uses console output locally when EMAIL_HOST is unset)
EMAIL_HOST = os.getenv("EMAIL_HOST", "").strip()
if EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "True").lower() in ("true", "1", "yes")
    EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "10"))
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "BuildBack <no-reply@buildback.local>")
EMAIL_STRICT_DOMAIN_CHECK = os.getenv(
    "EMAIL_STRICT_DOMAIN_CHECK",
    "False" if "test" in sys.argv else "True",
).lower() in ("true", "1", "yes")
REQUIRE_LOGIN_OTP = os.getenv(
    "REQUIRE_LOGIN_OTP",
    "False" if "test" in sys.argv else "True",
).lower() in ("true", "1", "yes")
MAX_UPLOAD_IMAGES = 5
MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")
DEFAULT_LOCATION = {
    "lat": float(os.getenv("DEFAULT_LAT", "12.9716")),
    "lng": float(os.getenv("DEFAULT_LNG", "77.5946")),
    "address": os.getenv("DEFAULT_ADDRESS", "Bengaluru, Karnataka"),
}

# Contact metadata exposed to templates
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "hello@buildback.local")
CONTACT_PHONE = os.getenv("CONTACT_PHONE", "+91 98765 43210")
CONTACT_ADDRESS = os.getenv("CONTACT_ADDRESS", "Bengaluru, India")

# Session, cookie, and header hardening
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 12  # 12 hours
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "security": {
            "format": "[{asctime}] {levelname} {name}: {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "security",
        },
    },
    "loggers": {
        "marketplace.security": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = os.getenv("SECURE_SSL_REDIRECT", "True").lower() in ("true", "1", "yes")
    SECURE_REDIRECT_EXEMPT = [r"^api/health/$"]
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_BROWSER_XSS_FILTER = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
