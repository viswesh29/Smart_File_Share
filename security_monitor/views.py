from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.clock import now
from core.models import SystemSetting
from core.services import build_ds_inspector, get_client_ip, log_activity
from data_structures.registry import registry
from security_monitor.models import SecurityEvent


@login_required
def security_dashboard_view(request):
    if not request.user.is_admin_role:
        raise PermissionDenied("Administrator access required.")

    status_filter = request.GET.get("status", "").strip()
    events_qs = SecurityEvent.objects.select_related("user", "reviewed_by")
    if status_filter:
        events_qs = events_qs.filter(status=status_filter)

    thresholds = {
        "failed_login": SystemSetting.get_value("sec_failed_login_threshold", 5),
        "unauth": SystemSetting.get_value("sec_unauth_threshold", 3),
        "download_burst": SystemSetting.get_value("sec_download_burst_threshold", 15),
        "request_burst": SystemSetting.get_value("sec_request_burst_threshold", 8),
    }

    cq_snapshot = registry.activity_circular_queue.snapshot()
    ds_inspector = build_ds_inspector(
        structure="Sliding-Window Queue + HashMap + Circular Queue (N=10)",
        feature="Real-Time Anomaly Detection & Ring-Buffer Activity Monitor",
        time_complexity="O(1) amortized enqueue/evict per event",
        space_complexity="O(U * W) sliding windows + O(10) circular buffer",
        last_operation=f"Monitoring {events_qs.count()} security event(s); CircularQueue head={cq_snapshot['head']}, tail={cq_snapshot['tail']}",
        steps=registry.activity_circular_queue.trace[-8:],
        state_obj=cq_snapshot,
        lab_url="/lab/circular-queue/",
    )

    return render(request, "security/dashboard.html", {
        "events": events_qs[:100],
        "status_filter": status_filter,
        "thresholds": thresholds,
        "cq_snapshot": cq_snapshot,
        "ds_inspector": ds_inspector,
    })


@login_required
@require_POST
def security_event_review_view(request, event_id: int):
    if not request.user.is_admin_role:
        raise PermissionDenied("Administrator access required.")
    event = get_object_or_404(SecurityEvent, id=event_id)
    action = request.POST.get("action")
    note = request.POST.get("review_note", "").strip()
    if action not in (SecurityEvent.STATUS_CONFIRMED, SecurityEvent.STATUS_DISMISSED):
        messages.error(request, "Invalid review status.")
        return redirect("/security/")
    event.status = action
    event.review_note = note
    event.reviewed_by = request.user
    event.reviewed_at = now()
    event.save()
    log_activity(
        request.user,
        "security_event_reviewed",
        target_type="security_event",
        target_id=event.id,
        details={"status": action},
        ip_address=get_client_ip(request),
    )
    messages.success(request, f"Security event #{event.id} marked as {action}.")
    return redirect("/security/")


@login_required
@require_POST
def security_thresholds_update_view(request):
    if not request.user.is_admin_role:
        raise PermissionDenied("Administrator access required.")
    mapping = {
        "sec_failed_login_threshold": request.POST.get("failed_login", "5"),
        "sec_unauth_threshold": request.POST.get("unauth", "3"),
        "sec_download_burst_threshold": request.POST.get("download_burst", "15"),
        "sec_request_burst_threshold": request.POST.get("request_burst", "8"),
    }
    for key, val in mapping.items():
        if val.isdigit() and int(val) > 0:
            SystemSetting.objects.update_or_create(
                key=key,
                defaults={"value": val, "value_type": "int"},
            )
    messages.success(request, "Security monitoring thresholds updated.")
    return redirect("/security/")
