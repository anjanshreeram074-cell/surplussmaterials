from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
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
    STATUS_CHOICES = [
        (STATUS_AVAILABLE, "Available"),
        (STATUS_SOLD, "Sold"),
    ]

    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="materials",
    )
    name = models.CharField(max_length=160)
    category = models.CharField(max_length=24, choices=CATEGORY_CHOICES, db_index=True)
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
        max_length=16,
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

    def __str__(self):
        return f"{self.name} ({self.quantity} {self.unit})"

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
