from django.urls import path
from security_monitor import views

urlpatterns = [
    path("security/", views.security_dashboard_view, name="security_dashboard"),
    path("security/events/<int:event_id>/review/", views.security_event_review_view, name="security_event_review"),
    path("security/thresholds/", views.security_thresholds_update_view, name="security_thresholds"),
]
