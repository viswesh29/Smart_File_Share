from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Q

from core.clock import now
from core.models import SystemSetting
from data_structures.registry import registry
from file_manager.models import File, FileLock
from sharing.services import expire_due_links


class Command(BaseCommand):
    help = "Run scheduled background maintenance (link expiry, lock cleanup, archive checks)."

    def handle(self, *args, **options):
        current = now()
        expired_links = expire_due_links()

        # Clean expired file locks
        expired_locks = FileLock.objects.filter(expires_at__lte=current)
        lock_count = expired_locks.count()
        for lk in expired_locks:
            registry.file_locks_map.delete(lk.file_id)
        expired_locks.delete()

        # Count archive suggestions
        days = int(SystemSetting.get_value("archive_inactive_days", 30))
        cutoff = current - timedelta(days=days)
        archive_candidates = File.objects.filter(is_deleted=False, is_archived=False).filter(
            Q(last_accessed_at__lt=cutoff) | Q(last_accessed_at__isnull=True, created_at__lt=cutoff)
        ).count()

        self.stdout.write(
            self.style.SUCCESS(
                f"Maintenance complete: expired_links={expired_links}, expired_locks={lock_count}, archive_suggestions={archive_candidates}"
            )
        )
