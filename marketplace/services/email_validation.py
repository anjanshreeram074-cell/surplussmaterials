import secrets
import socket

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

DISPOSABLE_EMAIL_DOMAINS = frozenset(
    {
        "mailinator.com",
        "yopmail.com",
        "yopmail.fr",
        "yopmail.net",
        "tempmail.com",
        "temp-mail.org",
        "temp-mail.io",
        "guerrillamail.com",
        "guerrillamail.net",
        "guerrillamail.org",
        "sharklasers.com",
        "10minutemail.com",
        "10minutemail.net",
        "throwawaymail.com",
        "trashmail.com",
        "trash-mail.com",
        "dispostable.com",
        "getnada.com",
        "nada.email",
        "maildrop.cc",
        "fakeinbox.com",
        "mintemail.com",
        "mohmal.com",
        "emailondeck.com",
        "mailnesia.com",
        "burnermail.io",
        "tempr.email",
        "spamgourmet.com",
        "mytemp.email",
        "inboxbear.com",
        "dropmail.me",
        "moakt.com",
        "fake.com",
        "dummy.com",
        "asdf.com",
        "noemail.com",
        "invalid.com",
        "testmail.com",
    }
)

RESERVED_DUMMY_DOMAINS = frozenset(
    {
        "example.com",
        "example.org",
        "example.net",
        "test.com",
        "localhost",
        "localhost.localdomain",
    }
)

DUMMY_LOCAL_PARTS = frozenset(
    {
        "dummy",
        "fake",
        "asdf",
        "qwerty",
        "1234",
        "12345",
        "123456",
        "noemail",
        "noreply",
        "test123",
        "aaa",
        "abc123",
        "xyz123",
        "null",
        "none",
        "temp",
    }
)


def domain_exists_in_dns(domain: str) -> bool:
    """Verify via DNS (cached 1h) that an email domain resolves rather than being a made-up string."""
    cache_key = f"email_dns:{domain}"
    cached = cache.get(cache_key)
    if cached is not None:
        return bool(cached)

    exists = False
    try:
        socket.getaddrinfo(domain, None)
        exists = True
    except OSError:
        exists = False

    cache.set(cache_key, exists, timeout=3600)
    return exists


def validate_real_email_address(raw_email: str) -> str:
    """Validate syntax and reject disposable, dummy, or non-existent email domains."""
    email = (raw_email or "").strip().lower()
    validate_email(email)

    local_part, _, domain = email.partition("@")
    if not local_part or not domain or "." not in domain:
        raise ValidationError("Enter a valid email address.")

    if domain in DISPOSABLE_EMAIL_DOMAINS:
        raise ValidationError(
            "Disposable or temporary email addresses are not allowed. Use a real email address."
        )

    if getattr(settings, "EMAIL_STRICT_DOMAIN_CHECK", True):
        if (
            domain in RESERVED_DUMMY_DOMAINS
            or domain.endswith(".test")
            or domain.endswith(".invalid")
            or domain.endswith(".local")
            or domain.endswith(".example")
        ):
            raise ValidationError("Placeholder or dummy email domains cannot be used.")

        if local_part in DUMMY_LOCAL_PARTS:
            raise ValidationError("Please enter your real email address rather than a dummy placeholder.")

        if not domain_exists_in_dns(domain):
            raise ValidationError(
                f"The email domain '{domain}' does not exist or cannot receive mail."
            )

    return email


def generate_email_otp_code() -> str:
    """Generate a cryptographically random 6-digit verification code."""
    return str(secrets.randbelow(900000) + 100000)
