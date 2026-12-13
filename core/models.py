from django.db import models


class SystemSetting(models.Model):
    """Configurable system-wide key-value settings (security thresholds, quotas, Time Machine)."""

    TYPE_CHOICES = [
        ("str", "String"),
        ("int", "Integer"),
        ("float", "Float"),
        ("bool", "Boolean"),
        ("json", "JSON"),
    ]

    key = models.CharField(max_length=100, unique=True, db_index=True)
    value = models.TextField()
    value_type = models.CharField(max_length=10, choices=TYPE_CHOICES, default="str")
    description = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["key"]

    def __str__(self) -> str:
        return f"{self.key}={self.value}"

    def typed_value(self):
        if self.value_type == "int":
            return int(self.value)
        if self.value_type == "float":
            return float(self.value)
        if self.value_type == "bool":
            return self.value.strip().lower() in ("1", "true", "yes", "on")
        if self.value_type == "json":
            import json
            return json.loads(self.value)
        return self.value

    @classmethod
    def get_value(cls, key: str, default=None):
        try:
            obj = cls.objects.filter(key=key).first()
            return obj.typed_value() if obj else default
        except Exception:
            return default
