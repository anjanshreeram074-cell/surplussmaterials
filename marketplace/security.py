import hashlib
import logging

from django.conf import settings
from django.core.cache import cache

security_logger = logging.getLogger("marketplace.security")


def get_client_ip(request) -> str:
    """Return the client IP, honoring X-Forwarded-For only when behind a trusted proxy."""
    if getattr(settings, "TRUST_PROXY_HEADERS", False):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            first_ip = forwarded.split(",")[0].strip()
            if first_ip:
                return first_ip[:64]
    return (request.META.get("REMOTE_ADDR") or "unknown").strip()[:64]


def _cache_key(namespace: str, identifier: str) -> str:
    digest = hashlib.sha256(f"{namespace}:{identifier}".encode("utf-8")).hexdigest()
    return f"rl:{namespace}:{digest}"


def is_rate_limited(namespace: str, identifier: str, limit: int) -> bool:
    """Check whether the counter for (namespace, identifier) has reached limit."""
    key = _cache_key(namespace, identifier)
    return int(cache.get(key, 0)) >= limit


def hit_rate_limit(namespace: str, identifier: str, limit: int, window_seconds: int) -> bool:
    """Increment the rate-limit counter and return True if limit is exceeded."""
    key = _cache_key(namespace, identifier)
    if cache.add(key, 1, timeout=window_seconds):
        count = 1
    else:
        try:
            count = cache.incr(key)
        except ValueError:
            cache.set(key, 1, timeout=window_seconds)
            count = 1
    return count > limit


def record_failure(namespace: str, identifier: str, window_seconds: int) -> int:
    """Record a failed auth attempt and return the updated count."""
    key = _cache_key(namespace, identifier)
    if cache.add(key, 1, timeout=window_seconds):
        return 1
    try:
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=window_seconds)
        return 1


def clear_rate_limit(namespace: str, identifier: str) -> None:
    """Clear a rate-limit or lockout counter after successful authentication."""
    cache.delete(_cache_key(namespace, identifier))
