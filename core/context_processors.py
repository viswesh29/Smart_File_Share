from django.conf import settings

from core.clock import get_offset_minutes, now


def global_ui_context(request):
    """Global template variables for sidebar, topbar, theme, Time Machine, and notifications."""
    user = getattr(request, "user", None)
    unread_count = 0
    theme = "light"
    tour_completed = False

    if user and user.is_authenticated:
        try:
            from notifications.models import Notification
            unread_count = Notification.objects.filter(user=user, is_read=False).count()
        except Exception:
            unread_count = 0
        profile = getattr(user, "profile", None)
        if profile is not None:
            theme = profile.theme_preference or "light"
            tour_completed = profile.tour_completed
    else:
        theme = request.session.get("theme", "light")

    return {
        "ui_theme": theme,
        "unread_notification_count": unread_count,
        "tour_completed": tour_completed,
        "enable_time_machine": getattr(settings, "ENABLE_TIME_MACHINE", False),
        "time_machine_offset_minutes": get_offset_minutes(),
        "effective_now": now(),
        "max_upload_size_mb": getattr(settings, "MAX_UPLOAD_SIZE_BYTES", 25 * 1024 * 1024) // (1024 * 1024),
    }
