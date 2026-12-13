from django.contrib.auth import logout
from django.shortcuts import redirect
from django.utils.deprecation import MiddlewareMixin

from core.clock import now


class ActiveUserMiddleware(MiddlewareMixin):
    """Enforce account active status on every request and update last_activity_at."""

    def process_request(self, request):
        user = getattr(request, "user", None)
        if user and user.is_authenticated:
            if not user.can_login_status:
                logout(request)
                return redirect("/auth/login/?suspended=1")
            profile = getattr(user, "profile", None)
            if profile is not None:
                # Throttle DB writes to once per 60 seconds
                current_time = now()
                if profile.last_activity_at is None or (current_time - profile.last_activity_at).total_seconds() > 60:
                    profile.last_activity_at = current_time
                    profile.save(update_fields=["last_activity_at"])
        return None
