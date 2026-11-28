from django.contrib import admin
from django.urls import include, path

from transactions import admin_views

urlpatterns = [
    path("admin/reports/", admin_views.reports, name="admin_reports"),
    path("admin/system-settings/", admin_views.system_settings, name="admin_system_settings"),
    path("admin/", admin.site.urls),
    path("", include("transactions.urls")),
]
