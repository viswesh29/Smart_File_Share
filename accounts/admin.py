from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from accounts.models import CustomUser, UserProfile, UserRole


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "status", "is_active", "created_at")
    list_filter = ("role", "status", "is_active")
    fieldsets = UserAdmin.fieldsets + (
        ("Access & Quota", {"fields": ("role", "role_ref", "status", "storage_quota_bytes", "failed_login_count")}),
    )


admin.site.register(UserRole)
admin.site.register(UserProfile)
