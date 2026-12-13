from collections import defaultdict
from datetime import timedelta
from typing import Dict, List, Optional, Tuple

from django.db.models import Sum

from access_control.services import get_accessible_files
from analytics.models import ActivityLog, StorageSnapshot
from core.clock import now
from data_structures.heap import MinHeap
from data_structures.linked_list import SinglyLinkedList
from file_manager.models import File


def linear_regression_least_squares(points: List[Tuple[float, float]]) -> Tuple[float, float]:
    """
    Pure-Python Ordinary Least Squares (OLS) linear regression: y = slope * x + intercept.
    """
    n = len(points)
    if n < 2:
        return 0.0, (points[0][1] if n == 1 else 0.0)
    sum_x = sum(p[0] for p in points)
    sum_y = sum(p[1] for p in points)
    mean_x = sum_x / n
    mean_y = sum_y / n
    num = sum((x - mean_x) * (y - mean_y) for x, y in points)
    den = sum((x - mean_x) ** 2 for x, _ in points)
    if den == 0:
        return 0.0, mean_y
    slope = num / den
    intercept = mean_y - slope * mean_x
    return slope, intercept


def compute_storage_prediction(user) -> dict:
    """
    Estimate future monthly storage growth and months until quota is full.
    Returns honest 'enough_data: False' if fewer than 3 monthly data points exist.
    """
    if user.is_admin_role:
        from accounts.models import CustomUser
        quota_bytes = sum(CustomUser.objects.values_list("storage_quota_bytes", flat=True)) or (500 * 1024 * 1024)
        files_qs = File.objects.filter(is_deleted=False)
    else:
        quota_bytes = user.storage_quota_bytes or (500 * 1024 * 1024)
        files_qs = File.objects.filter(owner=user, is_deleted=False)

    current_used = files_qs.aggregate(total=Sum("size_bytes"))["total"] or 0

    monthly_buckets: Dict[str, int] = defaultdict(int)
    for snap in StorageSnapshot.objects.order_by("month_date"):
        if user.is_admin_role:
            monthly_buckets[snap.month_date.strftime("%Y-%m")] = snap.total_bytes

    if len(monthly_buckets) < 3:
        # Build cumulative monthly series from File.created_at
        per_month = defaultdict(int)
        for f in files_qs.order_by("created_at"):
            key = f.created_at.strftime("%Y-%m")
            per_month[key] += f.size_bytes
        running = 0
        for m in sorted(per_month.keys()):
            running += per_month[m]
            monthly_buckets[m] = max(monthly_buckets.get(m, 0), running)

    sorted_months = sorted(monthly_buckets.keys())
    if len(sorted_months) < 3:
        return {
            "enough_data": False,
            "data_points": len(sorted_months),
            "current_used_bytes": current_used,
            "quota_bytes": quota_bytes,
            "months": sorted_months,
            "series_mb": [round(monthly_buckets[m] / (1024 * 1024), 2) for m in sorted_months],
            "message": "Not enough historical monthly data (at least 3 monthly data points are required for linear regression).",
        }

    points = [(float(i), float(monthly_buckets[m])) for i, m in enumerate(sorted_months)]
    slope, intercept = linear_regression_least_squares(points)
    last_x = float(len(points) - 1)
    projected_next_3 = [
        max(0.0, slope * (last_x + step) + intercept)
        for step in (1, 2, 3)
    ]

    months_until_full: Optional[float] = None
    warning = False
    if slope > 0:
        remaining = max(0.0, quota_bytes - current_used)
        months_until_full = round(remaining / slope, 1)
        if months_until_full <= 3.0:
            warning = True

    return {
        "enough_data": True,
        "data_points": len(sorted_months),
        "current_used_bytes": current_used,
        "quota_bytes": quota_bytes,
        "slope_bytes_per_month": round(slope, 2),
        "slope_mb_per_month": round(slope / (1024 * 1024), 3),
        "months_until_full": months_until_full,
        "warning": warning,
        "months": sorted_months,
        "series_mb": [round(monthly_buckets[m] / (1024 * 1024), 2) for m in sorted_months],
        "projected_mb": [round(val / (1024 * 1024), 2) for val in projected_next_3],
    }


def compute_heatmap(user, days: int = 30, date_from: str = "", date_to: str = "") -> dict:
    """Build 7x24 (weekday x hour) activity frequency matrix from ActivityLog."""
    logs = ActivityLog.objects.all()
    if not user.is_admin_role:
        accessible_ids = set(get_accessible_files(user).values_list("id", flat=True))
        logs = logs.filter(user=user) | ActivityLog.objects.filter(file_id__in=accessible_ids)
    if date_from:
        logs = logs.filter(created_at__date__gte=date_from)
    if date_to:
        logs = logs.filter(created_at__date__lte=date_to)
    if not date_from and not date_to:
        cutoff = now() - timedelta(days=days)
        logs = logs.filter(created_at__gte=cutoff)

    matrix = [[0 for _ in range(24)] for _ in range(7)]
    for dt in logs.values_list("created_at", flat=True):
        if dt:
            matrix[dt.weekday()][dt.hour] += 1

    day_labels = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    max_val = max((cell for row in matrix for cell in row), default=1) or 1
    return {
        "day_labels": day_labels,
        "hours": list(range(24)),
        "matrix": matrix,
        "max_val": max_val,
    }


def get_top_large_files_heap(files_qs, k: int = 5) -> List[File]:
    heap = MinHeap(key=lambda item: item[0])
    for f in files_qs:
        if len(heap) < k:
            heap.push((f.size_bytes, f.id, f))
        elif f.size_bytes > heap.peek()[0]:
            heap.extract_min()
            heap.push((f.size_bytes, f.id, f))
    return [x[2] for x in reversed(heap.to_sorted_list())]


def build_activity_timeline_linked_list(logs_qs) -> SinglyLinkedList:
    ll = SinglyLinkedList()
    for log in logs_qs:
        ll.append({
            "id": log.id,
            "user": log.user.username if log.user else "anonymous",
            "action": log.action,
            "file": log.file.original_name if log.file else None,
            "success": log.success,
            "created_at": log.created_at.strftime("%Y-%m-%d %H:%M"),
        })
    return ll
