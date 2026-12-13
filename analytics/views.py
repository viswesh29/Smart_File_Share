import csv
import json
from collections import Counter
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Sum
from django.http import HttpResponse
from django.shortcuts import render

from access_control.models import AccessRequest
from access_control.services import get_accessible_files
from accounts.models import CustomUser
from analytics.models import ActivityLog
from analytics.services import (
    build_activity_timeline_linked_list,
    compute_heatmap,
    compute_storage_prediction,
    get_top_large_files_heap,
)
from core.clock import now
from core.services import build_ds_inspector
from data_structures.queue import Queue
from data_structures.registry import registry
from file_manager.models import File
from security_monitor.models import SecurityEvent
from sharing.models import SharingLink
from sharing.services import expire_due_links


@login_required
def dashboard_view(request):
    expire_due_links()
    current = now()
    user = request.user
    is_admin = user.is_admin_role

    accessible_files = get_accessible_files(user)
    total_files = accessible_files.count()
    total_users = CustomUser.objects.count() if is_admin else CustomUser.objects.filter(status=CustomUser.STATUS_ACTIVE).count()
    shared_files_count = accessible_files.filter(permissions__is_revoked=False).distinct().count()

    if is_admin:
        pending_requests = AccessRequest.objects.filter(status=AccessRequest.STATUS_PENDING).count()
        active_links_qs = SharingLink.objects.filter(is_revoked=False, is_expired_marked=False, expires_at__gt=current)
        security_alerts_count = SecurityEvent.objects.filter(status=SecurityEvent.STATUS_OPEN).count()
        storage_used = File.objects.filter(is_deleted=False).aggregate(total=Sum("size_bytes"))["total"] or 0
    else:
        pending_requests = AccessRequest.objects.filter(
            status=AccessRequest.STATUS_PENDING
        ).filter(file__owner=user).count() if user.role == "manager" else AccessRequest.objects.filter(
            status=AccessRequest.STATUS_PENDING, requester=user
        ).count()
        active_links_qs = SharingLink.objects.filter(
            created_by=user, is_revoked=False, is_expired_marked=False, expires_at__gt=current
        )
        security_alerts_count = 0
        storage_used = File.objects.filter(owner=user, is_deleted=False).aggregate(total=Sum("size_bytes"))["total"] or 0

    active_links = active_links_qs.count()
    expiring_links = active_links_qs.filter(expires_at__lte=current + timedelta(hours=24)).count()

    # Recent activity via bounded Queue
    logs_qs = ActivityLog.objects.select_related("user", "file").order_by("-created_at", "-id")
    if not is_admin:
        logs_qs = logs_qs.filter(user=user)
    activity_queue = Queue(max_size=12)
    recent_logs = list(logs_qs[:12])
    for lg in reversed(recent_logs):
        activity_queue.enqueue(lg)

    recent_uploads = accessible_files.select_related("owner", "category").order_by("-created_at")[:6]
    most_downloaded = accessible_files.select_related("owner", "category").order_by("-download_count")[:5]

    # Category donut data
    cat_counts = (
        accessible_files.values("category__name")
        .annotate(cnt=Count("id"), bytes_sum=Sum("size_bytes"))
        .order_by("-cnt")
    )
    cat_labels = [c["category__name"] or "Other" for c in cat_counts]
    cat_values = [c["cnt"] for c in cat_counts]
    storage_cat_mb = [round((c["bytes_sum"] or 0) / (1024 * 1024), 2) for c in cat_counts]

    # 7-day activity trend
    days_labels = []
    days_counts = []
    for d in range(6, -1, -1):
        day = (current - timedelta(days=d)).date()
        days_labels.append(day.strftime("%b %d"))
        day_qs = ActivityLog.objects.filter(created_at__date=day)
        if not is_admin:
            day_qs = day_qs.filter(user=user)
        days_counts.append(day_qs.count())

    # Access request status breakdown
    req_qs = AccessRequest.objects.all() if is_admin else AccessRequest.objects.filter(requester=user)
    req_stats = {
        "pending": req_qs.filter(status=AccessRequest.STATUS_PENDING).count(),
        "approved": req_qs.filter(status=AccessRequest.STATUS_APPROVED).count(),
        "rejected": req_qs.filter(status=AccessRequest.STATUS_REJECTED).count(),
    }

    cq_snapshot = registry.activity_circular_queue.snapshot()

    ds_inspector = build_ds_inspector(
        structure="Circular Queue (N=10) + Queue (Recent Feed) + Min-Heap (Expiring Links)",
        feature="Enterprise Dashboard Telemetry & Live Activity Window",
        time_complexity="O(1) CircularQueue enqueue | O(log L) expiry check",
        space_complexity="O(10) circular buffer",
        last_operation=f"Dashboard loaded; {expiring_links} link(s) expiring within 24h; CircularQueue count={cq_snapshot['count']}",
        steps=registry.activity_circular_queue.trace[-6:],
        state_obj={
            "circular_queue": cq_snapshot,
            "expiry_heap_size": len(registry.expiry_heap),
            "request_pq_size": len(registry.request_pq),
        },
        lab_url="/lab/circular-queue/",
    )

    return render(request, "dashboard.html", {
        "kpis": {
            "total_files": total_files,
            "total_users": total_users,
            "shared_files": shared_files_count,
            "pending_requests": pending_requests,
            "active_links": active_links,
            "storage_used": storage_used,
            "expiring_links": expiring_links,
            "security_alerts": security_alerts_count,
        },
        "recent_logs": recent_logs,
        "recent_uploads": recent_uploads,
        "most_downloaded": most_downloaded,
        "cq_snapshot": cq_snapshot,
        "charts_json": json.dumps({
            "cat_labels": cat_labels,
            "cat_values": cat_values,
            "storage_cat_mb": storage_cat_mb,
            "days_labels": days_labels,
            "days_counts": days_counts,
            "req_stats": req_stats,
        }),
        "ds_inspector": ds_inspector,
    })


@login_required
def analytics_view(request):
    user = request.user
    is_admin = user.is_admin_role
    period = request.GET.get("period", "daily")
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()
    current = now()

    accessible = get_accessible_files(user)
    prediction = compute_storage_prediction(user)
    heatmap = compute_heatmap(user, days=30, date_from=date_from, date_to=date_to)
    large_files = get_top_large_files_heap(accessible, k=5)

    # Time-series charts (daily/weekly/monthly)
    logs_base = ActivityLog.objects.all() if is_admin else ActivityLog.objects.filter(user=user)
    buckets = []
    uploads_series = []
    downloads_series = []
    if period == "monthly":
        for m in range(5, -1, -1):
            dt = current - timedelta(days=m * 30)
            label = dt.strftime("%Y-%m")
            buckets.append(label)
            uploads_series.append(logs_base.filter(action="upload", created_at__year=dt.year, created_at__month=dt.month).count())
            downloads_series.append(logs_base.filter(action="download", created_at__year=dt.year, created_at__month=dt.month).count())
    elif period == "weekly":
        for w in range(7, -1, -1):
            end_d = (current - timedelta(days=w * 7)).date()
            start_d = end_d - timedelta(days=6)
            buckets.append(f"{start_d.strftime('%m/%d')}")
            uploads_series.append(logs_base.filter(action="upload", created_at__date__gte=start_d, created_at__date__lte=end_d).count())
            downloads_series.append(logs_base.filter(action="download", created_at__date__gte=start_d, created_at__date__lte=end_d).count())
    else:
        for d in range(13, -1, -1):
            day = (current - timedelta(days=d)).date()
            buckets.append(day.strftime("%b %d"))
            uploads_series.append(logs_base.filter(action="upload", created_at__date=day).count())
            downloads_series.append(logs_base.filter(action="download", created_at__date=day).count())

    per_user_storage = []
    if is_admin:
        for u in CustomUser.objects.all():
            used = File.objects.filter(owner=u, is_deleted=False).aggregate(t=Sum("size_bytes"))["t"] or 0
            per_user_storage.append({
                "username": u.username,
                "used": used,
                "quota": u.storage_quota_bytes,
                "pct": min(100, round((used / u.storage_quota_bytes) * 100, 1)) if u.storage_quota_bytes else 0,
            })

    ds_inspector = build_ds_inspector(
        structure="Min-Heap (Top-N Large Files) + Least Squares Linear Regression",
        feature="Analytics, 7x24 Access Heatmap & Storage Quota Prediction",
        time_complexity="O(N log K) Top-K Heap | O(M) OLS regression",
        space_complexity="O(7 * 24) heatmap matrix + O(M) snapshots",
        last_operation=f"Computed {period} analytics and OLS prediction ({prediction['data_points']} monthly points)",
        state_obj={"prediction": prediction, "top_large_files": [f.original_name for f in large_files]},
        lab_url="/lab/min-heap/",
    )

    return render(request, "analytics/index.html", {
        "period": period,
        "date_from": date_from,
        "date_to": date_to,
        "prediction": prediction,
        "heatmap": heatmap,
        "large_files": large_files,
        "per_user_storage": per_user_storage,
        "top_accessed": accessible.order_by("-open_count", "-download_count")[:6],
        "series_json": json.dumps({
            "labels": buckets,
            "uploads": uploads_series,
            "downloads": downloads_series,
            "prediction": prediction,
        }),
        "ds_inspector": ds_inspector,
    })


@login_required
def admin_reports_view(request):
    if not request.user.is_admin_role:
        raise PermissionDenied("Administrator access required.")

    action_filter = request.GET.get("action", "").strip()
    user_filter = request.GET.get("user", "").strip()
    range_filter = request.GET.get("range", "monthly")
    current = now()
    days = {"daily": 1, "weekly": 7, "monthly": 30}.get(range_filter, 30)
    cutoff = current - timedelta(days=days)

    logs_qs = ActivityLog.objects.filter(created_at__gte=cutoff).select_related("user", "file").order_by("-created_at", "-id")
    if action_filter:
        logs_qs = logs_qs.filter(action=action_filter)
    if user_filter:
        logs_qs = logs_qs.filter(user__username=user_filter)

    paginator = Paginator(logs_qs, 25)
    page_obj = paginator.get_page(request.GET.get("page", 1))
    ll = build_activity_timeline_linked_list(page_obj.object_list)

    summary = {
        "total_events": logs_qs.count(),
        "uploads": logs_qs.filter(action="upload").count(),
        "downloads": logs_qs.filter(action="download").count(),
        "denials": logs_qs.filter(success=False).count(),
        "shares": logs_qs.filter(action__in=["link_created", "permission_granted"]).count(),
        "requests": AccessRequest.objects.filter(created_at__gte=cutoff).count(),
        "security_events": SecurityEvent.objects.filter(created_at__gte=cutoff).count(),
    }

    distinct_actions = ActivityLog.objects.values_list("action", flat=True).distinct().order_by("action")
    users = CustomUser.objects.order_by("username")

    ds_inspector = build_ds_inspector(
        structure="Singly Linked List (Timeline Traversal)",
        feature="Admin Audit Log & Period Reports",
        time_complexity="O(P) page traversal",
        space_complexity="O(P) timeline nodes",
        last_operation=f"Loaded page {page_obj.number} ({len(ll)} events) for {range_filter} window",
        state_obj=ll.snapshot(),
        lab_url="/lab/singly-linked-list/",
    )

    return render(request, "analytics/reports.html", {
        "page_obj": page_obj,
        "summary": summary,
        "range_filter": range_filter,
        "action_filter": action_filter,
        "user_filter": user_filter,
        "distinct_actions": distinct_actions,
        "users": users,
        "ds_inspector": ds_inspector,
    })


@login_required
def export_csv_view(request, kind: str):
    if kind in ("audit", "security", "requests", "storage_admin") and not request.user.is_admin_role:
        raise PermissionDenied("Administrator access required to export this report.")

    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = f'attachment; filename="smartvault_{kind}_report.csv"'
    writer = csv.writer(resp)

    if kind == "audit":
        writer.writerow(["ID", "Timestamp", "User", "Action", "File", "Success", "IP"])
        for log in ActivityLog.objects.select_related("user", "file").order_by("-created_at")[:2000]:
            writer.writerow([
                log.id,
                log.created_at.isoformat(),
                log.user.username if log.user else "anonymous",
                log.action,
                log.file.original_name if log.file else "",
                log.success,
                log.ip_address,
            ])
    elif kind == "security":
        writer.writerow(["ID", "Timestamp", "Severity", "Type", "User", "Status", "Description"])
        for ev in SecurityEvent.objects.select_related("user").order_by("-created_at")[:1000]:
            writer.writerow([
                ev.id, ev.created_at.isoformat(), ev.severity, ev.event_type,
                ev.user.username if ev.user else "", ev.status, ev.description,
            ])
    elif kind == "storage":
        writer.writerow(["ID", "Filename", "Extension", "Category", "SizeBytes", "Owner", "Downloads", "Updated"])
        for f in get_accessible_files(request.user).select_related("category", "owner"):
            writer.writerow([
                f.id, f.original_name, f.extension,
                f.category.name if f.category else "Other",
                f.size_bytes, f.owner.username, f.download_count, f.updated_at.isoformat(),
            ])
    else:
        return HttpResponse("Unknown export type", status=400)
    return resp
