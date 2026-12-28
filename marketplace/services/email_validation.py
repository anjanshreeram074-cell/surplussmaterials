import json
import os
import secrets
import socket
import urllib.error
import urllib.request
from email.utils import parseaddr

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


def get_email_delivery_status() -> dict:
    """Return non-secret email delivery mode diagnostics for health checks and UI feedback."""
    has_resend = bool(os.getenv("RESEND_API_KEY", "").strip())
    brevo_key = os.getenv("BREVO_API_KEY", "").strip()
    has_brevo = bool(brevo_key)
    has_smtp = bool(getattr(settings, "EMAIL_HOST", "").strip())
    from_addr = parseaddr(getattr(settings, "DEFAULT_FROM_EMAIL", ""))[1].lower()
    if has_resend:
        mode = "resend"
    elif has_brevo:
        mode = "brevo_smtp_key_in_api_var" if brevo_key.startswith("xsmtpsib-") else "brevo"
    elif has_smtp:
        mode = "smtp"
    else:
        mode = "console"
    return {
        "email_mode": mode,
        "has_custom_sender": bool(from_addr and not from_addr.endswith(".local")),
    }


def _extract_provider_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        try:
            raw = exc.read().decode("utf-8", errors="replace")
            data = json.loads(raw) if raw.strip().startswith("{") else {}
            detail = data.get("message") or data.get("error") or raw.strip()
            return f"HTTP {exc.code}: {detail[:180]}" if detail else f"HTTP {exc.code}"
        except Exception:
            return f"HTTP {exc.code}"
    return str(exc)[:180]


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
    sender_name, parsed_addr = parseaddr(sender)
    sender_addr = parsed_addr or sender.strip()
    last_error = ""

    if not is_locmem and resend_key:
        resend_sender = (
            "BuildBack <onboarding@resend.dev>"
            if sender_addr.lower().endswith(".local")
            else sender
        )
        try:
            payload = json.dumps(
                {
                    "from": resend_sender,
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
                    "User-Agent": "BuildBack-API/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                if 200 <= resp.status < 300:
                    return True, ""
        except (urllib.error.URLError, OSError, ValueError) as exc:
            detail = _extract_provider_error(exc)
            security_logger.error("Resend email delivery failed recipients=%s err=%s", recipient_list, detail)
            last_error = f"Resend email failed ({detail})."
            if not brevo_key:
                return False, last_error

    if not is_locmem and brevo_key:
        if brevo_key.startswith("xsmtpsib-"):
            msg = "BREVO_API_KEY holds an SMTP key (xsmtpsib-...). Create an API Key (xkeysib-...) under Brevo -> SMTP & API -> API Keys tab."
            security_logger.error(msg)
            return False, f"{last_error} {msg}".strip()
        if sender_addr.lower().endswith(".local"):
            msg = "DEFAULT_FROM_EMAIL is not set to your verified Brevo sender email on Render (still using no-reply@buildback.local)."
            security_logger.error(msg)
            return False, f"{last_error} {msg}".strip()
        try:
            payload = json.dumps(
                {
                    "sender": {"name": sender_name or "BuildBack", "email": sender_addr},
                    "to": [{"email": addr} for addr in recipient_list],
                    "subject": subject,
                    "textContent": message,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://api.brevo.com/v3/smtp/email",
                data=payload,
                headers={
                    "Accept": "application/json",
                    "api-key": brevo_key,
                    "Content-Type": "application/json",
                    "User-Agent": "BuildBack-API/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                if 200 <= resp.status < 300:
                    return True, ""
        except (urllib.error.URLError, OSError, ValueError) as exc:
            detail = _extract_provider_error(exc)
            security_logger.error("Brevo email delivery failed recipients=%s err=%s", recipient_list, detail)
            err_msg = f"Brevo email failed ({detail})."
            return False, f"{last_error} {err_msg}".strip()

    try:
        send_mail(
            subject=subject,
            message=message,
            from_email=sender,
            recipient_list=recipient_list,
            fail_silently=False,
        )
        if not is_locmem and backend_path.endswith("console.EmailBackend") and not getattr(settings, "DEBUG", False):
            return False, "No email provider (RESEND_API_KEY / BREVO_API_KEY) is active on Render yet."
        return True, ""
    except Exception as exc:
        security_logger.error("SMTP email delivery failed recipients=%s err=%s", recipient_list, exc)
        return False, f"SMTP email failed ({str(exc)[:140]}). Note: Render Free tier blocks SMTP ports — use RESEND_API_KEY or BREVO_API_KEY."
