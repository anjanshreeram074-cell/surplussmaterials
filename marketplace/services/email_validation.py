import json
import os
import secrets
import socket
import urllib.error
import urllib.request

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email

from marketplace.security import security_logger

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

TYPO_EMAIL_DOMAINS = {
    "gmial.com": "gmail.com",
    "gamil.com": "gmail.com",
    "gnail.com": "gmail.com",
    "gmaill.com": "gmail.com",
    "gmail.co": "gmail.com",
    "yaho.com": "yahoo.com",
    "yahooo.com": "yahoo.com",
    "hotnail.com": "hotmail.com",
    "hotmal.com": "hotmail.com",
    "outlok.com": "outlook.com",
    "outllok.com": "outlook.com",
    "protonmal.com": "protonmail.com",
}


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

    if domain in TYPO_EMAIL_DOMAINS:
        suggested = TYPO_EMAIL_DOMAINS[domain]
        raise ValidationError(f"Check your email spelling — did you mean '@{suggested}'?")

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


def send_transactional_email(
    *,
    subject: str,
    message: str,
    recipient_list: list[str],
    from_email: str | None = None,
) -> tuple[bool, str]:
    """Deliver verification/approval email via HTTPS provider (Resend/Brevo) or Django SMTP/console safely."""
    sender = from_email or getattr(settings, "DEFAULT_FROM_EMAIL", "BuildBack <no-reply@buildback.local>")
    backend_path = getattr(settings, "EMAIL_BACKEND", "")
    is_locmem = backend_path.endswith("locmem.EmailBackend")

    resend_key = os.getenv("RESEND_API_KEY", "").strip()
    brevo_key = os.getenv("BREVO_API_KEY", "").strip()

    if not is_locmem and resend_key:
        try:
            payload = json.dumps(
                {
                    "from": sender,
                    "to": recipient_list,
                    "subject": subject,
                    "text": message,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://api.resend.com/emails",
                data=payload,
                headers={
                    "Authorization": f"Bearer {resend_key}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                if 200 <= resp.status < 300:
                    return True, ""
        except (urllib.error.URLError, OSError, ValueError) as exc:
            security_logger.error("Resend email delivery failed recipients=%s err=%s", recipient_list, exc)
            return False, "Could not send email via Resend. Check RESEND_API_KEY and verified sender domain."

    if not is_locmem and brevo_key:
        try:
            payload = json.dumps(
                {
                    "sender": {"name": "BuildBack", "email": sender.split("<")[-1].rstrip("> ").strip()},
                    "to": [{"email": addr} for addr in recipient_list],
                    "subject": subject,
                    "textContent": message,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://api.brevo.com/v3/smtp/email",
                data=payload,
                headers={
                    "api-key": brevo_key,
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                if 200 <= resp.status < 300:
                    return True, ""
        except (urllib.error.URLError, OSError, ValueError) as exc:
            security_logger.error("Brevo email delivery failed recipients=%s err=%s", recipient_list, exc)
            return False, "Could not send email via Brevo. Check BREVO_API_KEY and sender address."

    try:
        send_mail(
            subject=subject,
            message=message,
            from_email=sender,
            recipient_list=recipient_list,
            fail_silently=False,
        )
        if not is_locmem and backend_path.endswith("console.EmailBackend") and not getattr(settings, "DEBUG", False):
            return False, "Email SMTP/API provider is not configured on the backend yet (code logged on server only)."
        return True, ""
    except Exception as exc:
        security_logger.error("SMTP email delivery failed recipients=%s err=%s", recipient_list, exc)
        return False, "Email server connection failed. Configure RESEND_API_KEY, BREVO_API_KEY, or valid SMTP settings."
