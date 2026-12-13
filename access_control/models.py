from django.conf import settings
from django.db import models

from accounts.models import UserRole
from file_manager.models import File


class UserGroup(models.Model):
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_groups",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class GroupMembership(models.Model):
    MEMBER = "member"
    LEAD = "lead"
    ROLE_CHOICES = [(MEMBER, "Member"), (LEAD, "Group Lead")]

    group = models.ForeignKey(UserGroup, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_memberships",
    )
    role_in_group = models.CharField(max_length=20, choices=ROLE_CHOICES, default=MEMBER)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("group", "user")]
        ordering = ["group__name", "user__username"]

    def __str__(self) -> str:
        return f"{self.user.username} in {self.group.name}"


class FilePermission(models.Model):
    READ = "read"
    DOWNLOAD = "download"
    UPLOAD = "upload"
    EDIT = "edit"
    DELETE = "delete"
    SHARE = "share"
    MANAGE = "manage"

    PERMISSION_CHOICES = [
        (READ, "Read"),
        (DOWNLOAD, "Download"),
        (UPLOAD, "Upload"),
        (EDIT, "Edit"),
        (DELETE, "Delete"),
        (SHARE, "Share"),
        (MANAGE, "Manage"),
    ]

    file = models.ForeignKey(File, on_delete=models.CASCADE, related_name="permissions")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="file_permissions",
    )
    group = models.ForeignKey(
        UserGroup,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="file_permissions",
    )
    role_name = models.CharField(
        max_length=20,
        choices=UserRole.ROLE_CHOICES,
        null=True,
        blank=True,
        db_index=True,
    )
    permission = models.CharField(max_length=20, choices=PERMISSION_CHOICES, db_index=True)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="granted_permissions",
    )
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    is_revoked = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["file", "user", "is_revoked"]),
            models.Index(fields=["file", "group", "is_revoked"]),
            models.Index(fields=["file", "role_name", "is_revoked"]),
        ]

    def is_valid_now(self) -> bool:
        if self.is_revoked:
            return False
        if self.expires_at is not None:
            from core.clock import now
            if self.expires_at <= now():
                return False
        return True

    def target_label(self) -> str:
        if self.user:
            return f"User: {self.user.username}"
        if self.group:
            return f"Group: {self.group.name}"
        if self.role_name:
            return f"Role: {self.role_name.title()}"
        return "Unassigned"

    def __str__(self) -> str:
        return f"{self.file.original_name} [{self.permission}] -> {self.target_label()}"


class AccessRequest(models.Model):
    PRIORITY_CRITICAL = 1
    PRIORITY_HIGH = 2
    PRIORITY_MEDIUM = 3
    PRIORITY_LOW = 4

    PRIORITY_CHOICES = [
        (PRIORITY_CRITICAL, "Critical"),
        (PRIORITY_HIGH, "High"),
        (PRIORITY_MEDIUM, "Medium"),
        (PRIORITY_LOW, "Low"),
    ]

    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CANCELLED = "cancelled"

    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    file = models.ForeignKey(File, on_delete=models.CASCADE, related_name="access_requests")
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="access_requests",
    )
    requested_permission = models.CharField(
        max_length=20,
        choices=FilePermission.PERMISSION_CHOICES,
        default=FilePermission.READ,
    )
    priority = models.PositiveSmallIntegerField(choices=PRIORITY_CHOICES, default=PRIORITY_MEDIUM, db_index=True)
    justification = models.TextField(max_length=1000)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    is_emergency_flagged = models.BooleanField(default=False)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_access_requests",
    )
    review_comment = models.TextField(blank=True)
    granted_expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["priority", "created_at", "id"]
        indexes = [models.Index(fields=["status", "priority", "created_at"])]

    def priority_label(self) -> str:
        return dict(self.PRIORITY_CHOICES).get(self.priority, "Medium")

    def __str__(self) -> str:
        return f"Req#{self.id} [{self.priority_label()}] {self.requester.username} -> {self.file.original_name}"
