from django.urls import path
from data_structures import views

urlpatterns = [
    path("lab/", views.lab_home_view, name="lab_home"),
    path("lab/benchmark/", views.lab_benchmark_view, name="lab_benchmark"),
    path("lab/viva/", views.lab_viva_view, name="lab_viva"),
    path("lab/cheatsheet/", views.lab_cheatsheet_view, name="lab_cheatsheet"),
    path("lab/<slug:slug>/", views.lab_visualizer_view, name="lab_visualizer"),
    path("api/lab/benchmark/", views.api_lab_benchmark, name="api_lab_benchmark"),
    path("api/lab/<slug:slug>/<str:operation>/", views.api_lab_operation, name="api_lab_operation"),
]
