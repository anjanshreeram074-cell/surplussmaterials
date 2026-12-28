from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (
    AccountActionOTP,
    ConstructionSite,
    DistanceCache,
    EmailVerificationCode,
    ListingReport,
    Location,
    Material,
    MaterialImage,
    MaterialPurchase,
    OwnerApprovalRequest,
    PhoneVerificationCode,
    SiteDispute,
    User,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = (
        "email",
        "name",
        "phone",
        "role",
        "is_email_verified",
        "is_phone_verified",
        "is_verified_owner",
        "is_active",
        "is_staff",
    )
    list_filter = ("role", "is_email_verified", "is_phone_verified", "is_verified_owner", "is_active", "is_staff")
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


@admin.action(description="Approve ownership proof & publish selected materials")
def approve_ownership_proof(modeladmin, request, queryset):
    for mat in queryset.select_related("seller"):
        mat.status = Material.STATUS_AVAILABLE
        mat.owner_verified = True
        mat.save(update_fields=["status", "owner_verified"])
        if not mat.seller.is_verified_owner:
            mat.seller.is_verified_owner = True
            mat.seller.save(update_fields=["is_verified_owner"])


@admin.action(description="Reject as unauthorized impostor & revoke owner verification")
def reject_unauthorized_claim(modeladmin, request, queryset):
    for mat in queryset.select_related("seller"):
        mat.status = Material.STATUS_UNDER_REVIEW
        mat.owner_verified = False
        mat.save(update_fields=["status", "owner_verified"])
        if mat.seller.is_verified_owner:
            mat.seller.is_verified_owner = False
            mat.seller.save(update_fields=["is_verified_owner"])


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "category",
        "location_context",
        "is_direct_owner",
        "owner_doc_ref",
        "owner_verified",
        "status",
        "created_at",
    )
    list_filter = ("category", "condition", "status", "location_context", "owner_verified")
    search_fields = ("name", "owner_doc_ref", "seller__name", "seller__email")
    actions = [approve_ownership_proof, reject_unauthorized_claim]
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


@admin.register(OwnerApprovalRequest)
class OwnerApprovalRequestAdmin(admin.ModelAdmin):
    list_display = ("material", "owner_name", "owner_email", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("material__name", "owner_email", "owner_name")


@admin.register(EmailVerificationCode)
class EmailVerificationCodeAdmin(admin.ModelAdmin):
    list_display = ("user", "is_used", "expires_at", "created_at")
    list_filter = ("is_used",)


@admin.register(PhoneVerificationCode)
class PhoneVerificationCodeAdmin(admin.ModelAdmin):
    list_display = ("user", "is_used", "expires_at", "created_at")
    list_filter = ("is_used",)


@admin.register(AccountActionOTP)
class AccountActionOTPAdmin(admin.ModelAdmin):
    list_display = ("user", "purpose", "is_used", "expires_at", "created_at")
    list_filter = ("purpose", "is_used")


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
