from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (
    ConstructionSite,
    DistanceCache,
    ListingReport,
    Location,
    Material,
    MaterialImage,
    MaterialPurchase,
    SiteDispute,
    User,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("email", "name", "phone", "role", "is_active", "is_staff")
    list_filter = ("role", "is_active", "is_staff")
    search_fields = ("email", "name", "phone")
    ordering = ("-date_joined",)

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profile", {"fields": ("name", "phone", "role")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "name", "phone", "role", "password1", "password2"),
            },
        ),
    )


class MaterialImageInline(admin.TabularInline):
    model = MaterialImage
    extra = 1


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "quantity", "unit", "selling_price", "condition", "status", "created_at")
    list_filter = ("category", "condition", "status")
    search_fields = ("name", "seller__name", "seller__email")
    inlines = [MaterialImageInline]


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ("owner_type", "owner_id", "lat", "lng", "address")
    list_filter = ("owner_type",)
    search_fields = ("address",)


@admin.register(DistanceCache)
class DistanceCacheAdmin(admin.ModelAdmin):
    list_display = ("origin_lat", "origin_lng", "dest_lat", "dest_lng", "km", "minutes", "expires_at")


@admin.register(ConstructionSite)
class ConstructionSiteAdmin(admin.ModelAdmin):
    list_display = ("site_name", "owner", "permit_ref", "radius_meters", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("site_name", "permit_ref", "address", "owner__email")


@admin.register(SiteDispute)
class SiteDisputeAdmin(admin.ModelAdmin):
    list_display = ("site", "challenger", "claimant_permit_ref", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("site__site_name", "claimant_permit_ref", "challenger__email")


@admin.register(ListingReport)
class ListingReportAdmin(admin.ModelAdmin):
    list_display = ("material", "reporter", "reason", "created_at")
    list_filter = ("reason",)
    search_fields = ("material__name", "reporter__email", "details")


@admin.register(MaterialPurchase)
class MaterialPurchaseAdmin(admin.ModelAdmin):
    list_display = ("material", "buyer", "quantity_bought", "total_amount", "remaining_after", "seller_acknowledged", "created_at")
    list_filter = ("seller_acknowledged",)
    search_fields = ("material__name", "buyer__email", "buyer__name")
