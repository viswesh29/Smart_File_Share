from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", include("core.urls")),
    path("", include("accounts.urls")),
    path("", include("file_manager.urls")),
    path("", include("access_control.urls")),
    path("", include("sharing.urls")),
    path("", include("recommendations.urls")),
    path("", include("security_monitor.urls")),
    path("", include("analytics.urls")),
    path("", include("notifications.urls")),
    path("", include("data_structures.urls")),
]

handler403 = "core.views.error_403"
handler404 = "core.views.error_404"
handler500 = "core.views.error_500"
