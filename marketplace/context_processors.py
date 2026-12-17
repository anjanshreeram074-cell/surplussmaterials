from datetime import datetime
from django.conf import settings


def site_settings(request):
    """Expose public configuration, currency, and nav counts to templates."""
    browse_count = 0
    my_listings_count = 0
    if getattr(request, "user", None) and request.user.is_authenticated:
        from marketplace.models import Material

        browse_count = Material.objects.filter(status=Material.STATUS_AVAILABLE).count()
        my_listings_count = Material.objects.filter(seller=request.user).count()

    return {
        "GOOGLE_MAPS_API_KEY": settings.GOOGLE_MAPS_API_KEY,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "CONTACT_PHONE": settings.CONTACT_PHONE,
        "CONTACT_ADDRESS": settings.CONTACT_ADDRESS,
        "SEARCH_RADIUS_KM": settings.SEARCH_RADIUS_KM,
        "DEFAULT_LOCATION": settings.DEFAULT_LOCATION,
        "CURRENCY_SYMBOL": getattr(settings, "CURRENCY_SYMBOL", "₹"),
        "CURRENT_YEAR": datetime.now().year,
        "NAV_BROWSE_COUNT": browse_count,
        "NAV_MY_LISTINGS_COUNT": my_listings_count,
    }
