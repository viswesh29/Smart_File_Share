from core.clock import now
from core.models import SystemSetting
from data_structures.queue import Queue
from data_structures.registry import registry
from notifications.models import Notification
from notifications.services import notify_admins
from security_monitor.models import SecurityEvent


def _push_window(key: str, window_seconds: int) -> int:
    current_ts = now().timestamp()
    cutoff = current_ts - window_seconds
    with registry._lock:
        q = registry.security_window_map.get(key)
        if q is None:
            q = Queue()
            registry.security_window_map.put(key, q)
        while not q.is_empty():
            front = q.peek()
            if front is not None and front <= cutoff:
                q.dequeue()
            else:
                break
        q.enqueue(current_ts)
        return len(q)


def record_failed_login(username: str, ip_address: str = "") -> None:
    from accounts.models import CustomUser

    threshold = int(SystemSetting.get_value("sec_failed_login_threshold", 5))
    window_sec = int(SystemSetting.get_value("sec_failed_login_window_sec", 900))
    user = CustomUser.objects.filter(username=username).first()
    if user:
        user.failed_login_count += 1
        user.save(update_fields=["failed_login_count"])

    key = f"failed_login:{username.lower()}"
    count = _push_window(key, window_sec)
    if count >= threshold:
        SecurityEvent.objects.create(
            user=user,
            event_type="repeated_failed_login",
            severity=SecurityEvent.SEVERITY_HIGH,
            description=f"{count} failed login attempts detected for username '{username}' within {window_sec // 60} minutes (no automatic lock applied; pending admin review).",
            ip_address=ip_address,
            metadata_json={"username": username, "attempt_count": count, "window_seconds": window_sec},
        )
        notify_admins(
            Notification.TYPE_SECURITY,
            "Security Alert: Repeated Failed Logins",
            f"{count} failed login attempts for '{username}' from {ip_address or 'unknown IP'}.",
            link_url="/security/",
        )


def record_successful_login(user, ip_address: str = "") -> None:
    if user and user.failed_login_count:
        user.failed_login_count = 0
        user.save(update_fields=["failed_login_count"])
    # Check unusual login hour (00:00 - 05:00 UTC)
    current = now()
    start_h = int(SystemSetting.get_value("sec_unusual_hour_start", 0))
    end_h = int(SystemSetting.get_value("sec_unusual_hour_end", 5))
    if start_h <= current.hour < end_h:
        SecurityEvent.objects.create(
            user=user,
            event_type="unusual_hour_access",
            severity=SecurityEvent.SEVERITY_LOW,
            description=f"User '{user.username}' signed in during off-hours ({current.strftime('%H:%M')} UTC).",
            ip_address=ip_address,
            metadata_json={"hour_utc": current.hour},
        )


def record_unauthorized_attempt(user, file_obj, permission: str, ip_address: str = "") -> None:
    if not user or not getattr(user, "is_authenticated", False):
        return
    threshold = int(SystemSetting.get_value("sec_unauth_threshold", 3))
    count = _push_window(f"unauth:{user.id}", 600)
    if count >= threshold:
        SecurityEvent.objects.create(
            user=user,
            event_type="repeated_unauthorized_access",
            severity=SecurityEvent.SEVERITY_HIGH,
            description=f"User '{user.username}' had {count} unauthorized access attempts (latest: '{permission}' on '{file_obj.original_name}').",
            ip_address=ip_address,
            metadata_json={"file_id": file_obj.id, "permission": permission, "count": count},
        )
        notify_admins(
            Notification.TYPE_SECURITY,
            "Security Alert: Unauthorized Access Attempts",
            f"User '{user.username}' triggered {count} permission denials.",
            link_url="/security/",
        )


def record_download_burst(user, ip_address: str = "") -> None:
    if not user or not getattr(user, "is_authenticated", False):
        return
    threshold = int(SystemSetting.get_value("sec_download_burst_threshold", 15))
    count = _push_window(f"dl_burst:{user.id}", 120)
    if count >= threshold:
        SecurityEvent.objects.create(
            user=user,
            event_type="abnormal_download_burst",
            severity=SecurityEvent.SEVERITY_MEDIUM,
            description=f"User '{user.username}' downloaded {count} files within 2 minutes.",
            ip_address=ip_address,
            metadata_json={"count": count},
        )
        notify_admins(
            Notification.TYPE_SECURITY,
            "Security Alert: Abnormal Download Burst",
            f"User '{user.username}' performed {count} downloads in 2 minutes.",
            link_url="/security/",
        )


def record_request_burst(user, ip_address: str = "") -> None:
    if not user or not getattr(user, "is_authenticated", False):
        return
    threshold = int(SystemSetting.get_value("sec_request_burst_threshold", 8))
    count = _push_window(f"req_burst:{user.id}", 300)
    if count >= threshold:
        SecurityEvent.objects.create(
            user=user,
            event_type="access_request_flood",
            severity=SecurityEvent.SEVERITY_MEDIUM,
            description=f"User '{user.username}' submitted {count} access requests within 5 minutes.",
            ip_address=ip_address,
            metadata_json={"count": count},
        )
