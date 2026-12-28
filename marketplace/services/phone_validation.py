import base64
import json
import os
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request

from django.core.exceptions import ValidationError

from marketplace.security import security_logger

DUMMY_PHONE_SEQUENCES = frozenset(
    {
        "1234567890",
        "0123456789",
        "0987654321",
        "9999999999",
        "8888888888",
        "7777777777",
        "6666666666",
        "0000000000",
        "1111111111",
    }
)


def validate_real_phone_number(raw_phone: str) -> str:
    """Validate phone digits and reject obvious dummy placeholder numbers."""
    phone = (raw_phone or "").strip()
    if not re.fullmatch(r"[+\d\s\-().]{10,20}", phone):
        raise ValidationError("Enter a valid phone number using digits, +, spaces, or hyphens.")
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 10 or len(digits) > 15:
        raise ValidationError("Enter a valid phone number (10 to 15 digits).")

    last_10 = digits[-10:]
    if len(set(last_10)) <= 1 or last_10 in DUMMY_PHONE_SEQUENCES:
        raise ValidationError("Enter your real active mobile number rather than a dummy placeholder.")

    return phone


def format_e164_phone(raw_phone: str) -> str:
    """Normalize phone into E.164 format (+91... for 10-digit Indian numbers)."""
    cleaned = (raw_phone or "").strip()
    digits = re.sub(r"\D", "", cleaned)
    if cleaned.startswith("+") and len(digits) >= 10:
        return f"+{digits}"
    if len(digits) == 10:
        return f"+91{digits}"
    if len(digits) == 11 and digits.startswith("0"):
        return f"+91{digits[1:]}"
    return f"+{digits}"


def generate_phone_otp_code() -> str:
    """Generate a cryptographically random 6-digit phone verification code."""
    return str(secrets.randbelow(900000) + 100000)


def get_sms_delivery_status() -> dict:
    """Return non-secret SMS gateway configuration mode."""
    has_twilio = bool(
        os.getenv("TWILIO_ACCOUNT_SID", "").strip()
        and os.getenv("TWILIO_AUTH_TOKEN", "").strip()
        and os.getenv("TWILIO_FROM_NUMBER", "").strip()
    )
    has_fast2sms = bool(os.getenv("FAST2SMS_API_KEY", "").strip())
    if has_twilio:
        mode = "twilio"
    elif has_fast2sms:
        mode = "fast2sms"
    else:
        mode = "unconfigured"
    return {"sms_mode": mode}


def send_sms_otp(*, phone: str, message: str) -> tuple[bool, str]:
    """Deliver an SMS OTP via Twilio or Fast2SMS HTTPS APIs cleanly without crashing on misconfiguration."""
    to_number = format_e164_phone(phone)

    tw_sid = os.getenv("TWILIO_ACCOUNT_SID", "").strip()
    tw_token = os.getenv("TWILIO_AUTH_TOKEN", "").strip()
    tw_from = os.getenv("TWILIO_FROM_NUMBER", "").strip()
    if tw_sid and tw_token and tw_from:
        try:
            body = urllib.parse.urlencode(
                {
                    "To": to_number,
                    "From": tw_from,
                    "Body": message,
                }
            ).encode("utf-8")
            auth_b64 = base64.b64encode(f"{tw_sid}:{tw_token}".encode("utf-8")).decode("ascii")
            req = urllib.request.Request(
                f"https://api.twilio.com/2010-04-01/Accounts/{tw_sid}/Messages.json",
                data=body,
                headers={
                    "Authorization": f"Basic {auth_b64}",
                    "Content-Type": "application/x-www-form-urlencoded",
                    "User-Agent": "BuildBack-API/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                if 200 <= resp.status < 300:
                    return True, ""
        except (urllib.error.URLError, OSError, ValueError) as exc:
            security_logger.error("Twilio SMS delivery failed phone=%s err=%s", to_number, exc)
            return False, "Twilio SMS delivery failed. Check TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_FROM_NUMBER."

    fast2sms_key = os.getenv("FAST2SMS_API_KEY", "").strip()
    if fast2sms_key:
        try:
            local_10 = re.sub(r"\D", "", phone)[-10:]
            payload = json.dumps(
                {
                    "route": "q",
                    "message": message,
                    "numbers": local_10,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://www.fast2sms.com/dev/bulkV2",
                data=payload,
                headers={
                    "authorization": fast2sms_key,
                    "Content-Type": "application/json",
                    "User-Agent": "BuildBack-API/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                if 200 <= resp.status < 300:
                    return True, ""
        except (urllib.error.URLError, OSError, ValueError) as exc:
            security_logger.error("Fast2SMS delivery failed phone=%s err=%s", to_number, exc)
            return False, "Fast2SMS delivery failed. Check FAST2SMS_API_KEY."

    return False, "SMS provider (TWILIO_* or FAST2SMS_API_KEY) is not configured on Render yet."
