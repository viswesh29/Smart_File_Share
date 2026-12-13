from django.apps import AppConfig
from django.core.signals import request_started


_rebuilt = False


def _on_first_request(sender, **kwargs):
    global _rebuilt
    if not _rebuilt:
        _rebuilt = True
        from data_structures.registry import registry
        try:
            registry.rebuild_all()
        except Exception:
            pass


class DataStructuresConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "data_structures"

    def ready(self) -> None:
        request_started.connect(_on_first_request, weak=False)
