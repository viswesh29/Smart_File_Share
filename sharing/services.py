import secrets
from datetime import timedelta
from typing import Optional

from django.contrib.auth.hashers import make_password

from core.clock import now
from core.services import log_activity
from data_structures.registry import registry
from notifications.models import Notification
from notifications.services import create_notification
from sharing.models import SharingLink


def expire_due_links() -> int:
    """
    Use the Min-Heap expiry scheduler + DB sync to mark all expired sharing links,
    and emit 24h / 1h pre-expiry warning notifications once each.
    """
    current = now()
    current_ts = current.timestamp()
    expired_ids = set()

    with registry._lock:
        while len(registry.expiry_heap) > 0:
            top = registry.expiry_heap.peek()
            if top is not None and top[0] <= current_ts:
                _ts, link_id = registry.expiry_heap.extract_min()
                expired_ids.add(link_id)
            else:
                break

    # Also catch any DB rows not yet in heap or expired via Time Machine
    due_qs = SharingLink.objects.filter(
        is_revoked=False,
        is_expired_marked=False,
        expires_at__lte=current,
    )
    due_ids = set(due_qs.values_list("id", flat=True))
    all_expired_ids = expired_ids | due_ids

    marked_count = 0
    if all_expired_ids:
        marked_count = SharingLink.objects.filter(
            id__in=all_expired_ids,
            is_expired_marked=False,
            expires_at__lte=current,
        ).update(is_expired_marked=True)

    # Check pre-expiry warnings (24h and 1h)
    active_links = SharingLink.objects.filter(
        is_revoked=False,
        is_expired_marked=False,
        expires_at__gt=current,
    ).select_related("file", "created_by")

    for link in active_links:
        remaining_sec = (link.expires_at - current).total_seconds()
        if remaining_sec <= 3600 and not link.warned_1h:
            link.warned_1h = True
            link.save(update_fields=["warned_1h"])
            create_notification(
                link.created_by,
                Notification.TYPE_EXPIRY,
                f"Link expires within 1 hour: {link.file.original_name}",
                f"Your sharing link for '{link.file.original_name}' expires at {link.expires_at.strftime('%Y-%m-%d %H:%M UTC')}.",
                link_url="/sharing/",
                dedup_key=f"link_1h_{link.id}",
            )
        elif remaining_sec <= 86400 and not link.warned_24h:
            link.warned_24h = True
            link.save(update_fields=["warned_24h"])
            create_notification(
                link.created_by,
                Notification.TYPE_EXPIRY,
                f"Link expires within 24 hours: {link.file.original_name}",
                f"Your sharing link for '{link.file.original_name}' expires in under 24 hours.",
                link_url="/sharing/",
                dedup_key=f"link_24h_{link.id}",
            )
    return marked_count


def create_sharing_link(
    file_obj,
    user,
    mode: str = SharingLink.MODE_DOWNLOAD,
    hours: int = 24,
    max_uses: Optional[int] = None,
    password: str = "",
    ip_address: str = "",
) -> SharingLink:
    token = secrets.token_urlsafe(32)
    expires = now() + timedelta(hours=max(1, hours))
    pw_hash = make_password(password) if password else ""
    link = SharingLink.objects.create(
        file=file_obj,
        created_by=user,
        token=token,
        mode=mode if mode in (SharingLink.MODE_VIEW, SharingLink.MODE_DOWNLOAD) else SharingLink.MODE_DOWNLOAD,
        password_hash=pw_hash,
        max_uses=max_uses if (max_uses and max_uses > 0) else None,
        expires_at=expires,
    )
    with registry._lock:
        registry.expiry_heap.push((expires.timestamp(), link.id))
    log_activity(
        user,
        "link_created",
        file=file_obj,
        target_id=link.id,
        details={"mode": link.mode, "hours": hours, "has_password": bool(password)},
        ip_address=ip_address,
    )
    return link
