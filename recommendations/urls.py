from django.urls import path
from recommendations import views

urlpatterns = [
    path("recommendations/", views.recommendations_view, name="recommendations"),
]
