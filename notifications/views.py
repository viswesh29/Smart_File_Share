from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from core.services import build_ds_inspector
from notifications.models import Notification


@login_required
def notification_list_view(request):
    notif_type = request.GET.get("type", "").strip()
    qs = Notification.objects.filter(user=request.user)
    if notif_type:
        qs = qs.filter(notif_type=notif_type)
    notifications_qs = qs[:100]
    ds_inspector = build_ds_inspector(
        structure="Queue (FIFO) + HashSet Dedup",
        feature="Notification Delivery & Expiry Alert Deduplication",
        time_complexity="O(1) enqueue / dedup lookup",
        space_complexity="O(N) notifications",
        last_operation=f"Loaded {len(notifications_qs)} notifications for {request.user.username}",
        state_obj={"unread_count": Notification.objects.filter(user=request.user, is_read=False).count(), "filter": notif_type or "all"},
        lab_url="/lab/queue/",
    )
    return render(request, "notifications/list.html", {
        "notifications_list": notifications_qs,
        "selected_type": notif_type,
        "type_choices": Notification.TYPE_CHOICES,
        "ds_inspector": ds_inspector,
    })


@login_required
@require_POST
def notification_mark_read(request, notif_id: int):
    notif = get_object_or_404(Notification, id=notif_id, user=request.user)
    notif.is_read = True
    notif.save(update_fields=["is_read"])
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": True})
    return redirect("/notifications/")


@login_required
@require_POST
def notification_mark_all_read(request):
    Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
    return redirect("/notifications/")


@login_required
@require_GET
def api_unread_notifications(request):
    qs = Notification.objects.filter(user=request.user, is_read=False).order_by("-created_at")
    latest = qs.first()
    return JsonResponse({
        "unread_count": qs.count(),
        "latest_title": latest.title if latest else None,
    })
