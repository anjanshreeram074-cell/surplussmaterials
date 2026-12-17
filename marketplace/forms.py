import re
from decimal import Decimal

from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password

from .models import Material, User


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
        email = self.cleaned_data["email"].strip().lower()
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
        return cleaned
