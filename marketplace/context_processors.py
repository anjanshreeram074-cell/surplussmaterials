from datetime import datetime
from django.conf import settings


def site_settings(request):
    """Expose public configuration and contact values to templates."""
    return {
        "GOOGLE_MAPS_API_KEY": settings.GOOGLE_MAPS_API_KEY,
        "CONTACT_EMAIL": settings.CONTACT_EMAIL,
        "CONTACT_PHONE": settings.CONTACT_PHONE,
        "CONTACT_ADDRESS": settings.CONTACT_ADDRESS,
        "SEARCH_RADIUS_KM": settings.SEARCH_RADIUS_KM,
        "DEFAULT_LOCATION": settings.DEFAULT_LOCATION,
        "CURRENT_YEAR": datetime.now().year,
    }
