from django.conf import settings
from django.contrib import admin
from django.http import Http404
from django.urls import include, path, re_path
from django.views.static import serve


def media_serve_view(request, path):
    if not (settings.DEBUG or getattr(settings, "ALLOW_LOCAL_MEDIA", False)):
        raise Http404("Media serving is disabled.")
    return serve(request, path, document_root=settings.MEDIA_ROOT)


urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("marketplace.urls")),
    re_path(r"^media/(?P<path>.*)$", media_serve_view),
]
