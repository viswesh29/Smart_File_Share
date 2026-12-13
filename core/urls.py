from django.urls import path
from core import views

urlpatterns = [
    path("api/core/theme/", views.api_theme_toggle, name="api_theme_toggle"),
    path("api/core/command-palette/", views.api_command_palette, name="api_command_palette"),
    path("api/core/time-machine/", views.api_time_machine, name="api_time_machine"),
]
