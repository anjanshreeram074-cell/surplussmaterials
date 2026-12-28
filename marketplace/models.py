from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.models import PermissionsMixin
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class UserManager(BaseUserManager):
    """Custom manager for email-based User authentication."""

    def create_user(self, email, name, phone, password=None, role="buyer", **extra_fields):
        if not email:
            raise ValueError("Users must have an email address.")
        if not name:
            raise ValueError("Users must have a name.")
        if not phone:
            raise ValueError("Users must have a phone number.")

        email = self.normalize_email(email).lower()
        user = self.model(
            email=email,
            name=name.strip(),
            phone=phone.strip(),
            role=role,
            **extra_fields,
        )
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, name, phone, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(
            email=email,
            name=name,
            phone=phone,
            password=password,
            role=User.ROLE_SELLER,
            **extra_fields,
        )


class User(AbstractBaseUser, PermissionsMixin):
    ROLE_BUYER = "buyer"
    ROLE_SELLER = "seller"
    ROLE_CHOICES = [
        (ROLE_BUYER, "Buyer"),
        (ROLE_SELLER, "Seller"),
    ]

    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20)
    email = models.EmailField(unique=True, max_length=254)
    role = models.CharField(max_length=16, choices=ROLE_CHOICES, default=ROLE_BUYER, db_index=True)
    is_email_verified = models.BooleanField(default=True, db_index=True)
    is_phone_verified = models.BooleanField(default=True, db_index=True)
    is_verified_owner = models.BooleanField(default=True, db_index=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name", "phone"]

    class Meta:
        db_table = "users"

    def __str__(self):
        return f"{self.name} ({self.email})"

    @property
    def is_seller(self):
        return self.role == self.ROLE_SELLER

    @property
    def is_buyer(self):
        return self.role == self.ROLE_BUYER

    @property
    def whatsapp_digits(self):
        digits = "".join(ch for ch in self.phone if ch.isdigit())
        # Default to India country code when a 10-digit local number is stored.
        if len(digits) == 10:
            return f"91{digits}"
        return digits


def format_cloudinary_4_3(url: str) -> str:
    """Apply 4:3 fill crop and auto format/quality for Cloudinary image URLs."""
    if not url:
        return ""
    marker = "/image/upload/"
    if "res.cloudinary.com/" in url and marker in url and "ar_4:3" not in url:
        return url.replace(marker, f"{marker}c_fill,ar_4:3,f_auto,q_auto/", 1)
    return url


class ConstructionSite(models.Model):
    """Registered construction site protected by a plot-scale geofence and owner-issued authorization PIN."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="construction_sites",
    )
    site_name = models.CharField(max_length=160)
    address = models.CharField(max_length=255, blank=True, default="")
    permit_ref = models.CharField(max_length=120, blank=True, default="")
    lat = models.DecimalField(max_digits=9, decimal_places=6)
    lng = models.DecimalField(max_digits=9, decimal_places=6)
    radius_meters = models.PositiveIntegerField(default=100)
    pin_hash = models.CharField(max_length=128)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "construction_sites"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["lat", "lng"], name="idx_sites_lat_lng"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(lat__gte=Decimal("-90"), lat__lte=Decimal("90")),
                name="chk_site_lat_range",
            ),
            models.CheckConstraint(
                condition=models.Q(lng__gte=Decimal("-180"), lng__lte=Decimal("180")),
                name="chk_site_lng_range",
            ),
            models.CheckConstraint(
                condition=models.Q(radius_meters__gte=50, radius_meters__lte=300),
                name="chk_site_radius_range",
            ),
        ]

    def __str__(self):
        return f"{self.site_name} (Owner: {self.owner_id})"

    def set_pin(self, raw_pin: str) -> None:
        self.pin_hash = make_password(raw_pin)

    def check_pin(self, raw_pin: str) -> bool:
        return bool(raw_pin and self.pin_hash and check_password(raw_pin, self.pin_hash))


class SiteDispute(models.Model):
    """Ownership dispute submitted when another user claims a registered construction site plot."""

    STATUS_PENDING = "pending"
    STATUS_REVOKED = "resolved_revoked"
    STATUS_DISMISSED = "dismissed"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending Review"),
        (STATUS_REVOKED, "Site Lock Revoked"),
        (STATUS_DISMISSED, "Dismissed"),
    ]

    site = models.ForeignKey(
        ConstructionSite,
        on_delete=models.CASCADE,
        related_name="disputes",
    )
    challenger = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="site_disputes",
    )
    claimant_permit_ref = models.CharField(max_length=120)
    details = models.TextField(max_length=1000, blank=True, default="")
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "site_disputes"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["site", "challenger"],
                name="uniq_site_dispute_challenger",
            ),
        ]

    def __str__(self):
        return f"SiteDispute({self.site_id} by User:{self.challenger_id})"


class Material(models.Model):
    CATEGORY_TILES = "tiles"
    CATEGORY_CEMENT = "cement"
    CATEGORY_BRICKS = "bricks"
    CATEGORY_STEEL = "steel"
    CATEGORY_PIPES = "pipes"
    CATEGORY_OTHER = "other"
    CATEGORY_CHOICES = [
        (CATEGORY_TILES, "Tiles"),
        (CATEGORY_CEMENT, "Cement"),
        (CATEGORY_BRICKS, "Bricks"),
        (CATEGORY_STEEL, "Steel"),
        (CATEGORY_PIPES, "Pipes"),
        (CATEGORY_OTHER, "Other"),
    ]

    CONDITION_UNUSED = "Unused"
    CONDITION_OPENED = "Opened"
    CONDITION_USED = "Used"
    CONDITION_CHOICES = [
        (CONDITION_UNUSED, "Unused"),
        (CONDITION_OPENED, "Opened"),
        (CONDITION_USED, "Used"),
    ]

    STATUS_AVAILABLE = "available"
    STATUS_SOLD = "sold"
    STATUS_UNDER_REVIEW = "under_review"
    STATUS_PENDING_OWNER = "pending_owner"
    STATUS_PENDING_VERIFICATION = "pending_verify"
    STATUS_CHOICES = [
        (STATUS_AVAILABLE, "Available"),
        (STATUS_SOLD, "Sold"),
        (STATUS_UNDER_REVIEW, "Under Review"),
        (STATUS_PENDING_OWNER, "Pending Owner Approval"),
        (STATUS_PENDING_VERIFICATION, "Pending Ownership Verification"),
    ]

    CONTEXT_SITE = "construction_site"
    CONTEXT_HOUSE = "private_house"
    LOCATION_CONTEXT_CHOICES = [
        (CONTEXT_SITE, "Construction Site"),
        (CONTEXT_HOUSE, "Inside a House / Private Property"),
    ]

    UPLOADER_SITE_OWNER = "site_owner"
    UPLOADER_CONTRACTOR = "contractor"
    UPLOADER_SITE_MANAGER = "site_manager"
    UPLOADER_ROLE_CHOICES = [
        (UPLOADER_SITE_OWNER, "Site / Property Owner"),
        (UPLOADER_CONTRACTOR, "Licensed Contractor"),
        (UPLOADER_SITE_MANAGER, "Authorized Site Manager"),
    ]

    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="materials",
    )
    site = models.ForeignKey(
        ConstructionSite,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="materials",
    )
    site_name = models.CharField(max_length=160, blank=True, default="")
    uploader_role = models.CharField(
        max_length=24,
        choices=UPLOADER_ROLE_CHOICES,
        default=UPLOADER_SITE_OWNER,
    )
    location_context = models.CharField(
        max_length=24,
        choices=LOCATION_CONTEXT_CHOICES,
        default=CONTEXT_SITE,
    )
    is_direct_owner = models.BooleanField(default=True)
    property_owner_name = models.CharField(max_length=120, blank=True, default="")
    property_owner_email = models.EmailField(max_length=254, blank=True, default="")
    property_owner_phone = models.CharField(max_length=20, blank=True, default="")
    owner_proof_type = models.CharField(max_length=32, blank=True, default="")
    owner_doc_ref = models.CharField(max_length=120, blank=True, default="")
    owner_proof_url = models.URLField(max_length=500, blank=True, default="")
    verification_code = models.CharField(max_length=16, blank=True, default="")
    owner_verified = models.BooleanField(default=False)
    site_pin_verified = models.BooleanField(default=False)
    name = models.CharField(max_length=160)
    category = models.CharField(max_length=24, choices=CATEGORY_CHOICES, db_index=True)
    initial_quantity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    quantity = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    unit = models.CharField(max_length=32)
    original_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    selling_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    condition = models.CharField(max_length=16, choices=CONDITION_CHOICES)
    status = models.CharField(
        max_length=24,
        choices=STATUS_CHOICES,
        default=STATUS_AVAILABLE,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "materials"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["category", "status"], name="idx_materials_cat_status"),
            models.Index(fields=["status", "created_at"], name="idx_materials_status_created"),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="chk_material_qty_pos"),
            models.CheckConstraint(condition=models.Q(original_price__gt=0), name="chk_material_orig_pos"),
            models.CheckConstraint(condition=models.Q(selling_price__gt=0), name="chk_material_sell_pos"),
            models.CheckConstraint(
                condition=models.Q(selling_price__lte=models.F("original_price")),
                name="chk_material_sell_lte_orig",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.initial_quantity is None and self.quantity is not None:
            self.initial_quantity = self.quantity
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.quantity} {self.unit})"

    @property
    def effective_initial_quantity(self):
        return self.initial_quantity if self.initial_quantity is not None else self.quantity

    @property
    def remaining_quantity(self):
        if self.status == self.STATUS_SOLD:
            return Decimal("0.00")
        return self.quantity

    @property
    def sold_quantity(self):
        if self.status == self.STATUS_SOLD:
            return self.effective_initial_quantity
        diff = self.effective_initial_quantity - self.quantity
        return max(Decimal("0.00"), diff.quantize(Decimal("0.01")))

    @property
    def primary_image_url(self):
        first_image = self.images.order_by("position", "id").first()
        return format_cloudinary_4_3(first_image.image_url) if first_image else ""

    @property
    def display_image_url(self):
        return self.primary_image_url

    @property
    def unit_selling_price(self):
        if self.quantity and self.quantity > 0:
            return (self.selling_price / self.quantity).quantize(Decimal("0.01"))
        return Decimal("0.00")

    @property
    def unit_original_price(self):
        if self.quantity and self.quantity > 0:
            return (self.original_price / self.quantity).quantize(Decimal("0.01"))
        return Decimal("0.00")

    @property
    def savings_percent(self):
        if self.original_price and self.original_price > 0:
            pct = ((self.original_price - self.selling_price) / self.original_price) * Decimal("100")
            return max(Decimal("0.0"), pct.quantize(Decimal("0.1")))
        return Decimal("0.0")

    def get_location(self):
        return Location.objects.filter(
            owner_type=Location.OWNER_MATERIAL,
            owner_id=self.id,
        ).first()


class MaterialImage(models.Model):
    material = models.ForeignKey(
        Material,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image_url = models.URLField(max_length=500)
    position = models.PositiveSmallIntegerField(default=0)
    sha256_hash = models.CharField(max_length=64, blank=True, default="", db_index=True)
    perceptual_hash = models.CharField(max_length=16, blank=True, default="", db_index=True)

    class Meta:
        db_table = "material_images"
        ordering = ["position", "id"]

    def __str__(self):
        return f"Image {self.position} for {self.material_id}"

    @property
    def display_url(self):
        return format_cloudinary_4_3(self.image_url)


class Location(models.Model):
    OWNER_USER = "user"
    OWNER_MATERIAL = "material"
    OWNER_TYPE_CHOICES = [
        (OWNER_USER, "User"),
        (OWNER_MATERIAL, "Material"),
    ]

    owner_type = models.CharField(max_length=16, choices=OWNER_TYPE_CHOICES)
    owner_id = models.BigIntegerField()
    lat = models.DecimalField(max_digits=9, decimal_places=6)
    lng = models.DecimalField(max_digits=9, decimal_places=6)
    address = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "locations"
        indexes = [
            models.Index(fields=["lat", "lng"], name="idx_locations_lat_lng"),
            models.Index(fields=["owner_type", "owner_id"], name="idx_locations_owner"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["owner_type", "owner_id"],
                name="uniq_location_owner",
            ),
            models.CheckConstraint(
                condition=models.Q(lat__gte=Decimal("-90"), lat__lte=Decimal("90")),
                name="chk_location_lat_range",
            ),
            models.CheckConstraint(
                condition=models.Q(lng__gte=Decimal("-180"), lng__lte=Decimal("180")),
                name="chk_location_lng_range",
            ),
        ]

    def __str__(self):
        return f"{self.owner_type}:{self.owner_id} ({self.lat}, {self.lng})"


def default_cache_expiry():
    return timezone.now() + timedelta(days=getattr(settings, "DISTANCE_CACHE_DAYS", 7))


class MaterialPurchase(models.Model):
    """Records buyer purchase quantities against a material listing and notifies the seller."""

    material = models.ForeignKey(
        Material,
        on_delete=models.CASCADE,
        related_name="purchases",
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="material_purchases",
    )
    quantity_bought = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    unit_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    total_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    remaining_after = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    note = models.CharField(max_length=255, blank=True, default="")
    seller_acknowledged = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "material_purchases"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(quantity_bought__gt=0), name="chk_purchase_qty_pos"),
            models.CheckConstraint(condition=models.Q(remaining_after__gte=0), name="chk_purchase_rem_nonneg"),
        ]

    def __str__(self):
        return f"Purchase({self.quantity_bought} of Material:{self.material_id} by User:{self.buyer_id})"


class EmailVerificationCode(models.Model):
    """Stores hashed 6-digit email verification OTPs to prevent dummy or unowned emails."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="email_otps",
    )
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "email_verification_codes"
        ordering = ["-created_at"]

    def set_code(self, raw_code: str) -> None:
        self.code_hash = make_password(raw_code)

    def check_code(self, raw_code: str) -> bool:
        return bool(
            not self.is_used
            and self.expires_at >= timezone.now()
            and raw_code
            and check_password(raw_code.strip(), self.code_hash)
        )


class PhoneVerificationCode(models.Model):
    """Stores hashed 6-digit mobile phone verification OTPs."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="phone_otps",
    )
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "phone_verification_codes"
        ordering = ["-created_at"]

    def set_code(self, raw_code: str) -> None:
        self.code_hash = make_password(raw_code)

    def check_code(self, raw_code: str) -> bool:
        return bool(
            not self.is_used
            and self.expires_at >= timezone.now()
            and raw_code
            and check_password(raw_code.strip(), self.code_hash)
        )


class AccountActionOTP(models.Model):
    """Stores hashed 6-digit verification OTPs for Login 2FA and Forgot-Password OTP resets."""

    PURPOSE_LOGIN = "login"
    PURPOSE_PASSWORD_RESET = "password_reset"
    PURPOSE_CHOICES = [
        (PURPOSE_LOGIN, "Login Verification"),
        (PURPOSE_PASSWORD_RESET, "Password Reset Verification"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="action_otps",
    )
    purpose = models.CharField(max_length=24, choices=PURPOSE_CHOICES, db_index=True)
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    is_used = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "account_action_otps"
        ordering = ["-created_at"]

    def set_code(self, raw_code: str) -> None:
        self.code_hash = make_password(raw_code)

    def check_code(self, raw_code: str) -> bool:
        return bool(
            not self.is_used
            and self.expires_at >= timezone.now()
            and raw_code
            and check_password(raw_code.strip(), self.code_hash)
        )


class OwnerApprovalRequest(models.Model):
    """Approval request sent to the actual house/site owner when a third party uploads on their behalf."""

    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending Owner Decision"),
        (STATUS_APPROVED, "Approved by Owner"),
        (STATUS_REJECTED, "Rejected as Unauthorized"),
    ]

    material = models.OneToOneField(
        Material,
        on_delete=models.CASCADE,
        related_name="owner_approval",
    )
    owner_name = models.CharField(max_length=120)
    owner_email = models.EmailField(max_length=254)
    owner_phone = models.CharField(max_length=20)
    token_hash = models.CharField(max_length=64, unique=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    decision_note = models.CharField(max_length=255, blank=True, default="")
    expires_at = models.DateTimeField()
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "owner_approval_requests"
        ordering = ["-created_at"]


class ListingReport(models.Model):
    """User or site-owner report flagging an unauthorized or misused construction-site listing."""

    REASON_UNAUTHORIZED_SITE = "unauthorized_site"
    REASON_STOLEN_PHOTOS = "stolen_photos"
    REASON_MISLEADING = "misleading_details"
    REASON_FRAUD = "suspected_fraud"
    REASON_CHOICES = [
        (REASON_UNAUTHORIZED_SITE, "Unauthorized upload from my construction site"),
        (REASON_STOLEN_PHOTOS, "Stolen or reused site photos"),
        (REASON_MISLEADING, "Misleading quantity, price, or material details"),
        (REASON_FRAUD, "Suspected fraud or impersonation"),
    ]

    material = models.ForeignKey(
        Material,
        on_delete=models.CASCADE,
        related_name="reports",
    )
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="material_reports",
    )
    reason = models.CharField(max_length=32, choices=REASON_CHOICES)
    details = models.TextField(max_length=1000, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "listing_reports"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["material", "reporter"],
                name="uniq_report_material_reporter",
            ),
        ]

    def __str__(self):
        return f"Report({self.reason}) on Material:{self.material_id} by User:{self.reporter_id}"


class DistanceCache(models.Model):
    origin_lat = models.DecimalField(max_digits=7, decimal_places=4)
    origin_lng = models.DecimalField(max_digits=7, decimal_places=4)
    dest_lat = models.DecimalField(max_digits=7, decimal_places=4)
    dest_lng = models.DecimalField(max_digits=7, decimal_places=4)
    km = models.DecimalField(max_digits=8, decimal_places=2)
    minutes = models.PositiveIntegerField()
    expires_at = models.DateTimeField(default=default_cache_expiry)

    class Meta:
        db_table = "distance_cache"
        indexes = [
            models.Index(
                fields=["origin_lat", "origin_lng", "dest_lat", "dest_lng"],
                name="idx_distance_coords",
            ),
            models.Index(fields=["expires_at"], name="idx_distance_expires"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["origin_lat", "origin_lng", "dest_lat", "dest_lng"],
                name="uniq_distance_coords",
            ),
            models.CheckConstraint(condition=models.Q(km__gte=0), name="chk_distance_km_nonneg"),
        ]

    def __str__(self):
        return f"({self.origin_lat},{self.origin_lng})->({self.dest_lat},{self.dest_lng}): {self.km} km"
