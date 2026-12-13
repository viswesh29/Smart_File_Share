import json
from typing import Any, Optional, Tuple

from core.clock import now
from data_structures.queue import Queue
from data_structures.registry import registry


def get_client_ip(request) -> str:
    if request is None:
        return ""
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")


def check_rate_limit(bucket_key: str, max_requests: int, window_seconds: int) -> Tuple[bool, int, int]:
    """
    Sliding-window rate limiter backed by custom HashMap + Queue.
    Returns (allowed, remaining, retry_after_seconds).
    """
    current_ts = now().timestamp()
    cutoff = current_ts - window_seconds
    with registry._lock:
        q = registry.rate_limit_map.get(bucket_key)
        if q is None:
            q = Queue()
            registry.rate_limit_map.put(bucket_key, q)
        while not q.is_empty():
            front = q.peek()
            if front is not None and front <= cutoff:
                q.dequeue()
            else:
                break
        if len(q) >= max_requests:
            oldest = q.peek() or current_ts
            retry_after = max(1, int(oldest + window_seconds - current_ts))
            return False, 0, retry_after
        q.enqueue(current_ts)
        return True, max(0, max_requests - len(q)), 0


def build_ds_inspector(
    structure: str,
    feature: str,
    time_complexity: str,
    space_complexity: str,
    last_operation: str,
    steps: Optional[list] = None,
    state_obj: Any = None,
    lab_url: str = "/lab/",
) -> dict:
    return {
        "structure": structure,
        "feature": feature,
        "time_complexity": time_complexity,
        "space_complexity": space_complexity,
        "last_operation": last_operation,
        "steps": steps or [],
        "state_json": json.dumps(state_obj if state_obj is not None else {}, indent=2, default=str),
        "lab_url": lab_url,
    }


def log_activity(
    user,
    action: str,
    target_type: str = "file",
    target_id: Optional[int] = None,
    file=None,
    details: Optional[dict] = None,
    ip_address: str = "",
    success: bool = True,
):
    from analytics.models import ActivityLog

    actor = user if (user is not None and getattr(user, "is_authenticated", False)) else None
    log = ActivityLog.objects.create(
        user=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        file=file,
        details_json=details or {},
        ip_address=ip_address,
        success=success,
        created_at=now(),
    )
    # Override auto_now_add timestamp if Time Machine offset is active
    registry.record_activity_in_cq(log)
    return log
