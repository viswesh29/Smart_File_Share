from django.urls import path
from sharing import views

urlpatterns = [
    path("sharing/", views.sharing_list_view, name="sharing_list"),
    path("sharing/<int:link_id>/revoke/", views.sharing_revoke_view, name="sharing_revoke"),
    path("s/<str:token>/", views.public_link_view, name="public_link"),
    path("s/<str:token>/qr/", views.sharing_qr_view, name="sharing_qr"),
]
