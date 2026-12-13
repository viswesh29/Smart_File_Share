from django.urls import path
from notifications import views

urlpatterns = [
    path("notifications/", views.notification_list_view, name="notifications"),
    path("notifications/<int:notif_id>/read/", views.notification_mark_read, name="notification_mark_read"),
    path("notifications/mark-all-read/", views.notification_mark_all_read, name="notification_mark_all_read"),
    path("notifications/api/unread/", views.api_unread_notifications, name="api_unread_notifications"),
]
