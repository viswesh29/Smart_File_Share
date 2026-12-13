from django.conf import settings
from django.db import models

from file_manager.models import File


class SharingLink(models.Model):
    MODE_VIEW = "view"
    MODE_DOWNLOAD = "download"
    MODE_CHOICES = [
        (MODE_VIEW, "View Only"),
        (MODE_DOWNLOAD, "View & Download"),
    ]

    file = models.ForeignKey(File, on_delete=models.CASCADE, related_name="sharing_links")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="created_sharing_links",
    )
    token = models.CharField(max_length=128, unique=True, db_index=True)
    mode = models.CharField(max_length=20, choices=MODE_CHOICES, default=MODE_DOWNLOAD)
    password_hash = models.CharField(max_length=255, blank=True)
    max_uses = models.PositiveIntegerField(null=True, blank=True)
    current_uses = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(db_index=True)
    is_revoked = models.BooleanField(default=False, db_index=True)
    is_expired_marked = models.BooleanField(default=False, db_index=True)
    warned_24h = models.BooleanField(default=False)
    warned_1h = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["expires_at", "is_revoked", "is_expired_marked"])]

    @property
    def is_password_protected(self) -> bool:
        return bool(self.password_hash)

    def remaining_uses(self):
        if self.max_uses is None:
            return None
        return max(0, self.max_uses - self.current_uses)

    def status_label(self) -> str:
        from core.clock import now
        if self.is_revoked:
            return "Revoked"
        if self.is_expired_marked or self.expires_at <= now():
            return "Expired"
        if self.max_uses is not None and self.current_uses >= self.max_uses:
            return "Exhausted"
        return "Active"

    def is_usable(self) -> bool:
        return self.status_label() == "Active"

    def __str__(self) -> str:
        return f"Link({self.file.original_name}, {self.status_label()})"
