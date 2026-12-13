from typing import Optional

from core.clock import now
from notifications.models import Notification


def create_notification(
    user,
    notif_type: str,
    title: str,
    message: str,
    link_url: str = "",
    dedup_key: str = "",
) -> Optional[Notification]:
    if user is None:
        return None
    if dedup_key and Notification.objects.filter(user=user, dedup_key=dedup_key).exists():
        return None
    return Notification.objects.create(
        user=user,
        notif_type=notif_type,
        title=title[:160],
        message=message,
        link_url=link_url[:300],
        dedup_key=dedup_key[:160],
        created_at=now(),
    )


def notify_admins(notif_type: str, title: str, message: str, link_url: str = "", dedup_key: str = "") -> None:
    from accounts.models import CustomUser, UserRole

    admins = CustomUser.objects.filter(role=UserRole.ADMIN, status=CustomUser.STATUS_ACTIVE, is_active=True)
    for admin in admins:
        create_notification(admin, notif_type, title, message, link_url=link_url, dedup_key=dedup_key)
