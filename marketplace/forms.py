import re
from decimal import Decimal

from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.password_validation import validate_password
from django.template.loader import render_to_string

from .models import ConstructionSite, ListingReport, Material, MaterialPurchase, User
from .services.email_validation import send_transactional_email, validate_real_email_address


def normalize_phone_digits(raw_phone: str) -> str:
    """Normalize phone number into canonical digits for lookup and deduplication."""
    digits = re.sub(r"\D", "", raw_phone or "")
    if len(digits) == 10:
        return f"91{digits}"
    if len(digits) == 11 and digits.startswith("0"):
        return f"91{digits[1:]}"
    return digits


class RegisterForm(forms.Form):
    name = forms.CharField(
        max_length=120,
        widget=forms.TextInput(attrs={"placeholder": "Full name", "autocomplete": "name"}),
    )
    phone = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={"placeholder": "+91 98765 43210", "autocomplete": "tel"}),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"placeholder": "you@example.com", "autocomplete": "email"}),
    )
    password1 = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(attrs={"placeholder": "Create a password", "autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Confirm Password",
        widget=forms.PasswordInput(attrs={"placeholder": "Repeat password", "autocomplete": "new-password"}),
    )

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if len(name) < 2:
            raise forms.ValidationError("Please enter your full name.")
        return name

    def clean_phone(self):
        raw_phone = self.cleaned_data["phone"].strip()
        if not re.fullmatch(r"[+\d\s\-().]{10,20}", raw_phone):
            raise forms.ValidationError("Enter a valid phone number using digits, +, spaces, or hyphens.")
        digits = re.sub(r"\D", "", raw_phone)
        if len(digits) < 10 or len(digits) > 15:
            raise forms.ValidationError("Enter a valid phone number (10 to 15 digits).")
        canonical = normalize_phone_digits(raw_phone)
        for existing_phone in User.objects.values_list("phone", flat=True):
            if normalize_phone_digits(existing_phone) == canonical:
                raise forms.ValidationError("An account with this phone number already exists.")
        return raw_phone

    def clean_email(self):
        email = validate_real_email_address(self.cleaned_data["email"])
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1")
        p2 = cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Passwords do not match.")
        elif p1:
            validate_password(p1)
        return cleaned

    def save(self):
        return User.objects.create_user(
            email=self.cleaned_data["email"],
            name=self.cleaned_data["name"],
            phone=self.cleaned_data["phone"],
            password=self.cleaned_data["password1"],
            is_email_verified=False,
            is_verified_owner=False,
        )


class RoleChoiceForm(forms.Form):
    role = forms.ChoiceField(
        choices=User.ROLE_CHOICES,
        widget=forms.RadioSelect,
    )


class LoginForm(forms.Form):
    email = forms.CharField(
        label="Email or Phone Number",
        max_length=254,
        widget=forms.TextInput(
            attrs={
                "placeholder": "you@example.com or 9876543210",
                "autocomplete": "username",
                "autofocus": "autofocus",
            }
        ),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"placeholder": "Your password", "autocomplete": "current-password"}),
    )

    def __init__(self, *args, request=None, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        raw_ident = (cleaned.get("email") or "").strip()
        password = cleaned.get("password")
        if not raw_ident or not password:
            return cleaned

        auth_username = None
        if "@" in raw_ident:
            email_field = forms.EmailField()
            email = email_field.clean(raw_ident).lower()
            matched_user = User.objects.filter(email__iexact=email).first()
            auth_username = matched_user.email if matched_user else email
        else:
            if not re.fullmatch(r"[+\d\s\-().]{10,20}", raw_ident):
                raise forms.ValidationError("Enter a valid email address or 10-to-15-digit phone number.")
            digits = re.sub(r"\D", "", raw_ident)
            if len(digits) < 10 or len(digits) > 15:
                raise forms.ValidationError("Enter a valid email address or 10-to-15-digit phone number.")
            canonical = normalize_phone_digits(raw_ident)
            matches = [
                u for u in User.objects.only("id", "email", "phone", "is_active")
                if normalize_phone_digits(u.phone) == canonical
            ]
            if len(matches) > 1:
                raise forms.ValidationError("Multiple accounts use this phone number. Please sign in with your email.")
            if len(matches) == 1:
                auth_username = matches[0].email

        user = authenticate(self.request, username=auth_username, password=password) if auth_username else None
        if user is None:
            raise forms.ValidationError("Invalid email/phone or password.")
        if not user.is_active:
            raise forms.ValidationError("This account is inactive.")
        self.user_cache = user
        return cleaned

    def get_user(self):
        return self.user_cache


class MaterialForm(forms.ModelForm):
    lat = forms.DecimalField(
        max_digits=9,
        decimal_places=6,
        min_value=Decimal("-90"),
        max_value=Decimal("90"),
        widget=forms.HiddenInput(),
        error_messages={"required": "Please pin or select the pickup location on the map."},
    )
    lng = forms.DecimalField(
        max_digits=9,
        decimal_places=6,
        min_value=Decimal("-180"),
        max_value=Decimal("180"),
        widget=forms.HiddenInput(),
        error_messages={"required": "Please pin or select the pickup location on the map."},
    )
    address = forms.CharField(
        max_length=255,
        required=False,
        widget=forms.TextInput(
            attrs={
                "placeholder": "Search area, street, or landmark...",
                "autocomplete": "off",
            }
        ),
    )
    confirm_actual_photos = forms.BooleanField(
        required=True,
        label="These photos show the actual material I am selling.",
        error_messages={
            "required": "Please confirm that these photos show the actual material you are selling."
        },
    )
    confirm_site_authorization = forms.BooleanField(
        required=True,
        label="I own these materials or have explicit site-owner authorization to list and release them.",
        error_messages={
            "required": "Please confirm you own or are authorized by the construction site owner to sell these materials."
        },
    )
    site_name = forms.CharField(
        max_length=160,
        required=False,
        widget=forms.TextInput(
            attrs={
                "placeholder": "e.g., Prestige Lakeside Phase 2 (Block B)",
                "autocomplete": "off",
            }
        ),
    )
    uploader_role = forms.ChoiceField(
        choices=Material.UPLOADER_ROLE_CHOICES,
        required=False,
        initial=Material.UPLOADER_SITE_OWNER,
    )
    location_context = forms.ChoiceField(
        choices=Material.LOCATION_CONTEXT_CHOICES,
        required=False,
        initial=Material.CONTEXT_SITE,
    )
    owner_claim = forms.ChoiceField(
        choices=[
            ("direct_owner", "I am the legal owner of these materials"),
            ("on_behalf", "Owner is someone else (send approval request to owner)"),
        ],
        required=False,
        initial="direct_owner",
    )
    property_owner_name = forms.CharField(max_length=120, required=False)
    property_owner_email = forms.EmailField(max_length=254, required=False)
    property_owner_phone = forms.CharField(max_length=20, required=False)
    owner_proof_type = forms.ChoiceField(
        choices=[
            ("", "Not provided"),
            ("purchase_invoice", "Original Purchase Invoice / GST Bill"),
            ("utility_bill", "House Electricity / Water Bill"),
            ("authorization_letter", "Signed Property / Site Owner Authorization Letter"),
            ("challenge_photo", "Handwritten Code Photo Beside Material"),
        ],
        required=False,
    )
    owner_doc_ref = forms.CharField(max_length=120, required=False)
    verification_code = forms.CharField(max_length=16, required=False)
    site_authorization_pin = forms.CharField(
        max_length=32,
        required=False,
        widget=forms.PasswordInput(
            attrs={
                "placeholder": "Required only if pinning inside a protected site",
                "autocomplete": "off",
            }
        ),
    )

    class Meta:
        model = Material
        fields = [
            "name",
            "category",
            "quantity",
            "unit",
            "original_price",
            "selling_price",
            "condition",
            "site_name",
            "uploader_role",
            "location_context",
            "property_owner_name",
            "property_owner_email",
            "property_owner_phone",
            "owner_proof_type",
            "owner_doc_ref",
            "verification_code",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"placeholder": "e.g., Kajaria Vitrified Floor Tiles 2x2 ft"}),
            "quantity": forms.NumberInput(attrs={"step": "0.01", "min": "0.01", "placeholder": "e.g., 45"}),
            "unit": forms.TextInput(
                attrs={
                    "placeholder": "e.g., sq.ft, bags, pieces, kg",
                    "list": "unit-suggestions",
                }
            ),
            "original_price": forms.NumberInput(attrs={"step": "0.01", "min": "1", "placeholder": "Original total ₹"}),
            "selling_price": forms.NumberInput(attrs={"step": "0.01", "min": "1", "placeholder": "Your selling total ₹"}),
        }

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if len(name) < 3:
            raise forms.ValidationError("Material name must be at least 3 characters.")
        return name

    def clean_unit(self):
        unit = self.cleaned_data["unit"].strip()
        if not unit:
            raise forms.ValidationError("Enter a unit (e.g., bags, sq.ft, pieces).")
        return unit

    def clean_address(self):
        address = self.cleaned_data.get("address", "")
        return re.sub(r"[\x00-\x1f\x7f]", "", address).strip()

    def clean_site_name(self):
        site_name = self.cleaned_data.get("site_name", "")
        return re.sub(r"[\x00-\x1f\x7f]", "", site_name).strip()

    def clean_uploader_role(self):
        return self.cleaned_data.get("uploader_role") or Material.UPLOADER_SITE_OWNER

    def clean_location_context(self):
        val = self.cleaned_data.get("location_context")
        if self.instance and self.instance.pk and "location_context" not in self.data:
            return self.instance.location_context
        return val or Material.CONTEXT_SITE

    def clean_owner_claim(self):
        return self.cleaned_data.get("owner_claim") or "direct_owner"

    def clean_property_owner_name(self):
        if self.instance and self.instance.pk and "property_owner_name" not in self.data:
            return self.instance.property_owner_name
        return re.sub(r"[\x00-\x1f\x7f]", "", self.cleaned_data.get("property_owner_name", "")).strip()

    def clean_property_owner_email(self):
        if self.instance and self.instance.pk and "property_owner_email" not in self.data:
            return self.instance.property_owner_email
        raw = (self.cleaned_data.get("property_owner_email") or "").strip()
        if not raw:
            return ""
        return validate_real_email_address(raw)

    def clean_property_owner_phone(self):
        if self.instance and self.instance.pk and "property_owner_phone" not in self.data:
            return self.instance.property_owner_phone
        return (self.cleaned_data.get("property_owner_phone") or "").strip()

    def clean_owner_proof_type(self):
        if self.instance and self.instance.pk and "owner_proof_type" not in self.data:
            return self.instance.owner_proof_type
        return self.cleaned_data.get("owner_proof_type") or ""

    def clean_verification_code(self):
        if self.instance and self.instance.pk and "verification_code" not in self.data:
            return self.instance.verification_code
        return (self.cleaned_data.get("verification_code") or "").strip().upper()

    def clean_owner_doc_ref(self):
        if self.instance and self.instance.pk and "owner_doc_ref" not in self.data:
            return self.instance.owner_doc_ref
        raw = re.sub(r"[\x00-\x1f\x7f]", "", self.cleaned_data.get("owner_doc_ref", "")).strip()
        if not raw:
            return ""
        compact = re.sub(r"[^a-z0-9]", "", raw.lower())
        dummy_refs = {"12345", "123456", "00000", "000000", "11111", "test1", "dummy", "fake1", "none", "na"}
        if len(compact) < 5 or compact in dummy_refs or len(set(compact)) <= 1:
            raise forms.ValidationError(
                "Enter a real Invoice, GST Bill, Permit, RERA, or Property Meter ID (at least 5 characters)."
            )
        return raw


class TransactionalPasswordResetForm(PasswordResetForm):
    """Send password reset emails via HTTPS provider (Resend/Brevo) or Django email backend."""

    def send_mail(
        self,
        subject_template_name,
        email_template_name,
        context,
        from_email,
        to_email,
        html_email_template_name=None,
    ):
        subject = "".join(render_to_string(subject_template_name, context).splitlines())
        body = render_to_string(email_template_name, context)
        send_transactional_email(
            subject=subject,
            message=body,
            recipient_list=[to_email],
            from_email=from_email,
        )

    def clean(self):
        cleaned = super().clean()
        quantity = cleaned.get("quantity")
        original = cleaned.get("original_price")
        selling = cleaned.get("selling_price")
        if quantity is not None and quantity > Decimal("1000000"):
            self.add_error("quantity", "Quantity cannot exceed 1,000,000.")
        if original is not None and original > Decimal("50000000"):
            self.add_error("original_price", "Original price exceeds the maximum allowed amount.")
        if selling is not None and selling > Decimal("50000000"):
            self.add_error("selling_price", "Selling price exceeds the maximum allowed amount.")
        if original is not None and selling is not None and selling > original:
            self.add_error("selling_price", "Selling price should not exceed the original price.")

        if cleaned.get("owner_claim") == "on_behalf":
            if len(cleaned.get("property_owner_name", "")) < 2:
                self.add_error("property_owner_name", "Enter the actual owner's full name.")
            if not cleaned.get("property_owner_email"):
                self.add_error("property_owner_email", "Enter the actual owner's real email for approval.")
            phone = cleaned.get("property_owner_phone", "")
            digits = re.sub(r"\D", "", phone)
            if len(digits) < 10 or len(digits) > 15:
                self.add_error("property_owner_phone", "Enter a valid 10-to-15-digit owner phone number.")

        return cleaned


class ConstructionSiteForm(forms.Form):
    site_name = forms.CharField(max_length=160)
    address = forms.CharField(max_length=255, required=False)
    permit_ref = forms.CharField(min_length=4, max_length=120)
    lat = forms.DecimalField(max_digits=9, decimal_places=6, min_value=Decimal("-90"), max_value=Decimal("90"))
    lng = forms.DecimalField(max_digits=9, decimal_places=6, min_value=Decimal("-180"), max_value=Decimal("180"))
    radius_meters = forms.IntegerField(min_value=50, max_value=300, required=False, initial=100)
    site_pin = forms.CharField(min_length=4, max_length=32)

    def clean_site_name(self):
        name = re.sub(r"[\x00-\x1f\x7f]", "", self.cleaned_data["site_name"]).strip()
        if len(name) < 3:
            raise forms.ValidationError("Site name must be at least 3 characters.")
        return name

    def clean_address(self):
        return re.sub(r"[\x00-\x1f\x7f]", "", self.cleaned_data.get("address", "")).strip()

    def clean_permit_ref(self):
        ref = re.sub(r"[\x00-\x1f\x7f]", "", self.cleaned_data["permit_ref"]).strip()
        if len(ref) < 4:
            raise forms.ValidationError("Enter a valid Building Permit, RERA, or Contractor ID (min 4 characters).")
        return ref

    def clean_radius_meters(self):
        return self.cleaned_data.get("radius_meters") or 100

    def clean_site_pin(self):
        pin = self.cleaned_data["site_pin"].strip()
        if len(pin) < 4:
            raise forms.ValidationError("Site Authorization PIN must be at least 4 characters.")
        return pin


class SiteDisputeForm(forms.Form):
    claimant_permit_ref = forms.CharField(min_length=4, max_length=120)
    details = forms.CharField(max_length=1000, required=False)

    def clean_claimant_permit_ref(self):
        ref = re.sub(r"[\x00-\x1f\x7f]", "", self.cleaned_data["claimant_permit_ref"]).strip()
        if len(ref) < 4:
            raise forms.ValidationError("Enter your Building Permit, RERA, or Work-Order reference (min 4 characters).")
        return ref

    def clean_details(self):
        return re.sub(r"[\x00-\x1f\x7f]", "", self.cleaned_data.get("details", "")).strip()


class ListingReportForm(forms.Form):
    reason = forms.ChoiceField(choices=ListingReport.REASON_CHOICES)
    details = forms.CharField(max_length=1000, required=False)

    def clean_details(self):
        return re.sub(r"[\x00-\x1f\x7f]", "", self.cleaned_data.get("details", "")).strip()


class MaterialPurchaseForm(forms.Form):
    quantity_bought = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )
    note = forms.CharField(max_length=255, required=False)

    def clean_note(self):
        return re.sub(r"[\x00-\x1f\x7f]", "", self.cleaned_data.get("note", "")).strip()


class EmailOtpVerifyForm(forms.Form):
    code = forms.CharField(min_length=6, max_length=6)

    def clean_code(self):
        code = re.sub(r"\D", "", self.cleaned_data["code"] or "")
        if len(code) != 6:
            raise forms.ValidationError("Enter the 6-digit verification code sent to your email.")
        return code


class OwnerApprovalDecisionForm(forms.Form):
    decision = forms.ChoiceField(choices=[("approve", "Approve"), ("reject", "Reject")])
    decision_note = forms.CharField(max_length=255, required=False)

    def clean_decision_note(self):
        return re.sub(r"[\x00-\x1f\x7f]", "", self.cleaned_data.get("decision_note", "")).strip()
