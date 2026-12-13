from django.conf import settings
from django.db import models


class Notification(models.Model):
    TYPE_SHARE = "share"
    TYPE_REQUEST = "request"
    TYPE_EXPIRY = "expiry"
    TYPE_FILE_UPDATE = "file_update"
    TYPE_VERSION = "version"
    TYPE_SECURITY = "security"
    TYPE_PERMISSION = "permission"
    TYPE_STORAGE = "storage"

    TYPE_CHOICES = [
        (TYPE_SHARE, "New Share"),
        (TYPE_REQUEST, "Access Request"),
        (TYPE_EXPIRY, "Expiring Link"),
        (TYPE_FILE_UPDATE, "File Updated"),
        (TYPE_VERSION, "New Version"),
        (TYPE_SECURITY, "Security Warning"),
        (TYPE_PERMISSION, "Permission Change"),
        (TYPE_STORAGE, "Storage Warning"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    notif_type = models.CharField(max_length=30, choices=TYPE_CHOICES, db_index=True)
    title = models.CharField(max_length=160)
    message = models.TextField()
    link_url = models.CharField(max_length=300, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    dedup_key = models.CharField(max_length=160, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "is_read", "-created_at"])]

    def __str__(self) -> str:
        return f"{self.user.username}: {self.title}"
