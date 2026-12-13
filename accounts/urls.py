from django.urls import path
from accounts import views

urlpatterns = [
    path("auth/login/", views.login_view, name="login"),
    path("auth/register/", views.register_view, name="register"),
    path("auth/logout/", views.logout_view, name="logout"),
    path("auth/profile/", views.profile_view, name="profile"),
    path("auth/password/", views.change_password_view, name="change_password"),
    path("auth/avatar/<int:user_id>/", views.avatar_view, name="user_avatar"),
    path("admin-panel/users/", views.admin_users_view, name="admin_users"),
    path("admin-panel/users/<int:user_id>/update/", views.admin_user_update_view, name="admin_user_update"),
]
