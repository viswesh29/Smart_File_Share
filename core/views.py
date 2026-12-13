import json

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from access_control.services import get_accessible_files
from accounts.models import UserProfile
from core.clock import advance_minutes, get_offset_minutes, now, reset_clock
from core.services import get_client_ip, log_activity


@login_required
@require_POST
def api_theme_toggle(request):
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        payload = {}
    theme = payload.get("theme", "light")
    if theme not in ("light", "dark"):
        theme = "light"
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    profile.theme_preference = theme
    profile.save(update_fields=["theme_preference"])
    request.session["theme"] = theme
    return JsonResponse({"theme": theme})


@login_required
@require_GET
def api_command_palette(request):
    q = request.GET.get("q", "").strip().lower()
    pages = [
        {"label": "Dashboard", "url": "/", "icon": "fa-gauge-high", "category": "Page"},
        {"label": "My Files", "url": "/files/", "icon": "fa-folder-open", "category": "Page"},
        {"label": "Sharing Links", "url": "/sharing/", "icon": "fa-link", "category": "Page"},
        {"label": "Data Structure Lab (19 Visualizers)", "url": "/lab/", "icon": "fa-flask", "category": "DS Lab"},
        {"label": "Complexity Benchmark", "url": "/lab/benchmark/", "icon": "fa-stopwatch", "category": "DS Lab"},
        {"label": "Viva Mode & Cheat Sheet", "url": "/lab/viva/", "icon": "fa-graduation-cap", "category": "DS Lab"},
        {"label": "Analytics & Heatmap", "url": "/analytics/", "icon": "fa-chart-line", "category": "Page"},
        {"label": "Recommendations & Trending", "url": "/recommendations/", "icon": "fa-wand-magic-sparkles", "category": "Page"},
        {"label": "Notifications", "url": "/notifications/", "icon": "fa-bell", "category": "Page"},
    ]
    if request.user.role != "guest":
        pages.extend([
            {"label": "Access Requests (Priority Queue)", "url": "/access/requests/", "icon": "fa-key", "category": "Page"},
            {"label": "User-File Access Graph", "url": "/graph/", "icon": "fa-diagram-project", "category": "Page"},
            {"label": "Recycle Bin (Stack Undo)", "url": "/files/recycle-bin/", "icon": "fa-trash-can", "category": "Page"},
            {"label": "Duplicate Report (SHA-256 HashMap)", "url": "/files/duplicates/", "icon": "fa-clone", "category": "Page"},
            {"label": "Archive Manager", "url": "/files/archive/", "icon": "fa-box-archive", "category": "Page"},
            {"label": "Recent Files (Doubly Linked List)", "url": "/files/recent/", "icon": "fa-clock-rotate-left", "category": "Page"},
            {"label": "Groups", "url": "/access/groups/", "icon": "fa-users-gear", "category": "Page"},
        ])
    if request.user.is_admin_role:
        pages.extend([
            {"label": "Security Monitor", "url": "/security/", "icon": "fa-shield-virus", "category": "Admin"},
            {"label": "Audit & Reports (CSV)", "url": "/analytics/reports/", "icon": "fa-file-shield", "category": "Admin"},
            {"label": "User Management", "url": "/admin-panel/users/", "icon": "fa-user-shield", "category": "Admin"},
        ])

    items = [p for p in pages if not q or q in p["label"].lower() or q in p["category"].lower()]
    if q:
        files = get_accessible_files(request.user).filter(original_name__icontains=q)[:6]
        for f in files:
            items.append({
                "label": f.original_name,
                "url": f"/files/{f.id}/",
                "icon": "fa-file",
                "category": "File",
            })
    return JsonResponse({"items": items[:15]})


@login_required
@require_POST
def api_time_machine(request):
    if not request.user.is_admin_role:
        raise PermissionDenied("Administrator access required.")
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        payload = {}
    action = payload.get("action")
    if action == "reset":
        offset = reset_clock()
    elif action == "advance":
        minutes = int(payload.get("minutes", 0))
        offset = advance_minutes(minutes)
    else:
        return JsonResponse({"error": "Invalid action"}, status=400)

    log_activity(
        request.user,
        "time_machine_updated",
        target_type="system",
        details={"action": action, "offset_minutes": offset},
        ip_address=get_client_ip(request),
    )
    return JsonResponse({
        "offset_minutes": get_offset_minutes(),
        "effective_now": now().isoformat(),
    })


def error_403(request, exception=None):
    return render(request, "errors/403.html", status=403)


def error_404(request, exception=None):
    return render(request, "errors/404.html", status=404)


def error_500(request):
    return render(request, "errors/500.html", status=500)
