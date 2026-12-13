from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class FileCategory(models.Model):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(max_length=60, unique=True)
    icon = models.CharField(max_length=50, default="fa-file")
    color = models.CharField(max_length=20, default="#4f46e5")
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "File Categories"

    def __str__(self) -> str:
        return self.name


class FileTag(models.Model):
    name = models.CharField(max_length=50, unique=True, db_index=True)
    slug = models.SlugField(max_length=60, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class Folder(models.Model):
    name = models.CharField(max_length=150)
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="subfolders",
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="folders",
    )
    is_deleted = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["owner", "parent", "is_deleted"]),
        ]

    def get_breadcrumbs(self):
        trail = []
        curr = self
        seen = set()
        while curr is not None and curr.id not in seen:
            seen.add(curr.id)
            trail.append(curr)
            curr = curr.parent
        trail.reverse()
        return trail

    def __str__(self) -> str:
        return self.name


class File(models.Model):
    original_name = models.CharField(max_length=255, db_index=True)
    stored_name = models.CharField(max_length=255)
    storage_path = models.CharField(max_length=500)
    extension = models.CharField(max_length=20, db_index=True)
    mime_type = models.CharField(max_length=120, default="application/octet-stream")
    size_bytes = models.BigIntegerField(validators=[MinValueValidator(0)])
    sha256_hash = models.CharField(max_length=64, db_index=True)
    is_dedup_reference = models.BooleanField(default=False)

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="owned_files",
    )
    folder = models.ForeignKey(
        Folder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="files",
    )
    category = models.ForeignKey(
        FileCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="files",
    )
    tags = models.ManyToManyField(FileTag, blank=True, related_name="files")
    extracted_keywords = models.TextField(blank=True, help_text="Space/comma-separated TF-IDF keywords")

    is_deleted = models.BooleanField(default=False, db_index=True)
    is_archived = models.BooleanField(default=False, db_index=True)
    download_count = models.PositiveIntegerField(default=0)
    open_count = models.PositiveIntegerField(default=0)
    current_version_number = models.PositiveIntegerField(default=1)
    last_accessed_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [
            models.Index(fields=["owner", "is_deleted", "is_archived"]),
            models.Index(fields=["sha256_hash", "is_deleted"]),
            models.Index(fields=["created_at"]),
        ]

    @property
    def active_lock(self):
        lock = getattr(self, "lock", None)
        if lock and lock.is_active():
            return lock
        return None

    def __str__(self) -> str:
        return self.original_name


class FileVersion(models.Model):
    """Singly linked list node of file versions (latest points backwards via previous_version)."""

    file = models.ForeignKey(File, on_delete=models.CASCADE, related_name="versions")
    version_number = models.PositiveIntegerField()
    stored_name = models.CharField(max_length=255)
    storage_path = models.CharField(max_length=500)
    size_bytes = models.BigIntegerField(validators=[MinValueValidator(0)])
    sha256_hash = models.CharField(max_length=64, db_index=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="uploaded_versions",
    )
    comment = models.CharField(max_length=300, blank=True)
    previous_version = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="next_versions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version_number"]
        unique_together = [("file", "version_number")]
        indexes = [models.Index(fields=["file", "-version_number"])]

    def __str__(self) -> str:
        return f"{self.file.original_name} v{self.version_number}"


class DeletedFile(models.Model):
    """Recycle bin record backed by a LIFO Stack."""

    file = models.OneToOneField(File, on_delete=models.CASCADE, related_name="recycle_record")
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="deleted_records",
    )
    original_folder = models.ForeignKey(
        Folder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    stack_order = models.BigIntegerField(default=0, db_index=True)
    deleted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-stack_order", "-deleted_at"]

    def __str__(self) -> str:
        return f"Deleted<{self.file.original_name}>"


class FileLock(models.Model):
    """Active edit/replace lock mirrored in an in-memory HashMap."""

    file = models.OneToOneField(File, on_delete=models.CASCADE, related_name="lock")
    locked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="file_locks",
    )
    reason = models.CharField(max_length=255, blank=True, default="Editing")
    locked_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)

    def is_active(self) -> bool:
        from core.clock import now
        return self.expires_at > now()

    def __str__(self) -> str:
        return f"Lock<{self.file.original_name} by {self.locked_by.username}>"


class FileComment(models.Model):
    file = models.ForeignKey(File, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="file_comments",
    )
    content = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Comment by {self.author.username} on {self.file.original_name}"


class ArchivedFile(models.Model):
    file = models.OneToOneField(File, on_delete=models.CASCADE, related_name="archive_record")
    archived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="archived_files",
    )
    original_path = models.CharField(max_length=500)
    archive_path = models.CharField(max_length=500)
    reason = models.CharField(max_length=255, blank=True, default="Inactive archive")
    archived_at = models.DateTimeField(auto_now_add=True)
    restored_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-archived_at"]

    def __str__(self) -> str:
        return f"Archived<{self.file.original_name}>"


class FileLink(models.Model):
    """Directed file dependency / relationship edge for the File Dependency Graph."""

    DEPENDS_ON = "depends_on"
    RELATED_TO = "related_to"
    SUPERSEDES = "supersedes"

    LINK_CHOICES = [
        (DEPENDS_ON, "Depends On"),
        (RELATED_TO, "Related To"),
        (SUPERSEDES, "Supersedes"),
    ]

    source_file = models.ForeignKey(File, on_delete=models.CASCADE, related_name="outgoing_links")
    target_file = models.ForeignKey(File, on_delete=models.CASCADE, related_name="incoming_links")
    link_type = models.CharField(max_length=20, choices=LINK_CHOICES, default=DEPENDS_ON)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="created_file_links",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("source_file", "target_file", "link_type")]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.source_file_id} -[{self.link_type}]-> {self.target_file_id}"


class SearchHistory(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="search_history",
    )
    query = models.CharField(max_length=200)
    result_count = models.PositiveIntegerField(default=0)
    searched_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-searched_at"]
        indexes = [models.Index(fields=["user", "-searched_at"])]

    def __str__(self) -> str:
        return f"{self.user.username}: {self.query}"


class OperationLog(models.Model):
    """Per-user Stack entries supporting real Undo / Redo operations."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="operation_logs",
    )
    action_type = models.CharField(max_length=40, db_index=True)  # delete, rename, move, tag
    target_file = models.ForeignKey(
        File,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="operation_logs",
    )
    payload_json = models.JSONField(default=dict)
    inverse_payload_json = models.JSONField(default=dict)
    is_undone = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"{self.user.username} {self.action_type} (undone={self.is_undone})"
