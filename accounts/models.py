from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class UserRole(models.Model):
    """Canonical role definitions and metadata for the RBAC system."""

    ADMIN = "admin"
    MANAGER = "manager"
    EMPLOYEE = "employee"
    GUEST = "guest"

    ROLE_CHOICES = [
        (ADMIN, "Administrator"),
        (MANAGER, "Manager"),
        (EMPLOYEE, "Employee"),
        (GUEST, "Guest"),
    ]

    code = models.CharField(max_length=20, choices=ROLE_CHOICES, unique=True)
    display_name = models.CharField(max_length=50)
    description = models.TextField(blank=True)
    can_upload = models.BooleanField(default=True)
    can_share = models.BooleanField(default=False)
    can_approve_requests = models.BooleanField(default=False)
    can_request_access = models.BooleanField(default=True)
    can_view_audit = models.BooleanField(default=False)
    can_manage_users = models.BooleanField(default=False)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return self.display_name


class CustomUser(AbstractUser):
    """Custom user model with role, account status, and storage quota."""

    STATUS_ACTIVE = "active"
    STATUS_SUSPENDED = "suspended"
    STATUS_PENDING = "pending"

    STATUS_CHOICES = [
        (STATUS_ACTIVE, "Active"),
        (STATUS_SUSPENDED, "Suspended"),
        (STATUS_PENDING, "Pending Approval"),
    ]

    role = models.CharField(
        max_length=20,
        choices=UserRole.ROLE_CHOICES,
        default=UserRole.EMPLOYEE,
        db_index=True,
    )
    role_ref = models.ForeignKey(
        UserRole,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="users",
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_ACTIVE,
        db_index=True,
    )
    storage_quota_bytes = models.BigIntegerField(default=500 * 1024 * 1024)
    avatar_stored_name = models.CharField(max_length=255, blank=True)
    failed_login_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["username"]
        indexes = [
            models.Index(fields=["role", "status"]),
        ]

    @property
    def is_admin_role(self) -> bool:
        return self.is_superuser or self.role == UserRole.ADMIN

    @property
    def is_manager_role(self) -> bool:
        return self.role == UserRole.MANAGER

    @property
    def is_employee_role(self) -> bool:
        return self.role == UserRole.EMPLOYEE

    @property
    def is_guest_role(self) -> bool:
        return self.role == UserRole.GUEST

    @property
    def can_login_status(self) -> bool:
        return self.is_active and self.status == self.STATUS_ACTIVE

    def get_role_label(self) -> str:
        return dict(UserRole.ROLE_CHOICES).get(self.role, self.role.title())

    def __str__(self) -> str:
        return f"{self.username} ({self.get_role_label()})"


class UserProfile(models.Model):
    """Extended profile details, theme preference, and activity metadata."""

    THEME_LIGHT = "light"
    THEME_DARK = "dark"
    THEME_CHOICES = [(THEME_LIGHT, "Light"), (THEME_DARK, "Dark")]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    department = models.CharField(max_length=100, blank=True, default="General")
    job_title = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    bio = models.TextField(blank=True)
    theme_preference = models.CharField(max_length=10, choices=THEME_CHOICES, default=THEME_LIGHT)
    last_activity_at = models.DateTimeField(null=True, blank=True)
    tour_completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"Profile<{self.user.username}>"
