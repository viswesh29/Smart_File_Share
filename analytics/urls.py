from django.urls import path
from analytics import views

urlpatterns = [
    path("", views.dashboard_view, name="dashboard"),
    path("analytics/", views.analytics_view, name="analytics"),
    path("analytics/reports/", views.admin_reports_view, name="admin_reports"),
    path("analytics/export/<str:kind>/", views.export_csv_view, name="export_csv"),
]
