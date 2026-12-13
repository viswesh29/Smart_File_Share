from django.conf import settings
from django.db import models
from django.utils import timezone

from file_manager.models import File


class ActivityLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activity_logs",
    )
    action = models.CharField(max_length=60, db_index=True)
    target_type = models.CharField(max_length=40, default="file")
    target_id = models.PositiveIntegerField(null=True, blank=True)
    file = models.ForeignKey(
        File,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activity_logs",
    )
    details_json = models.JSONField(default=dict)
    ip_address = models.CharField(max_length=64, blank=True)
    success = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["user", "-created_at"]),
            models.Index(fields=["action", "-created_at"]),
            models.Index(fields=["file", "-created_at"]),
        ]

    def __str__(self) -> str:
        actor = self.user.username if self.user else "anonymous"
        return f"{actor} -> {self.action} ({'ok' if self.success else 'denied'})"


class StorageSnapshot(models.Model):
    month_date = models.DateField(unique=True, db_index=True)
    total_bytes = models.BigIntegerField(default=0)
    file_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["month_date"]

    def __str__(self) -> str:
        return f"{self.month_date}: {self.total_bytes} bytes"
