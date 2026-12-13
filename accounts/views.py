import uuid
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.forms import LoginForm, ProfileUpdateForm, RegisterForm, StyledPasswordChangeForm
from accounts.models import CustomUser, UserProfile, UserRole
from core.services import build_ds_inspector, check_rate_limit, get_client_ip, log_activity
from data_structures.registry import registry
from security_monitor.services import record_failed_login, record_successful_login


def ensure_default_roles() -> dict:
    defaults = [
        (UserRole.ADMIN, "Administrator", True, True, True, True, True, True),
        (UserRole.MANAGER, "Manager", True, True, True, True, False, False),
        (UserRole.EMPLOYEE, "Employee", True, False, False, True, False, False),
        (UserRole.GUEST, "Guest", False, False, False, False, False, False),
    ]
    out = {}
    for code, name, up, sh, app, req, aud, usr in defaults:
        obj, _ = UserRole.objects.get_or_create(
            code=code,
            defaults={
                "display_name": name,
                "can_upload": up,
                "can_share": sh,
                "can_approve_requests": app,
                "can_request_access": req,
                "can_view_audit": aud,
                "can_manage_users": usr,
            },
        )
        out[code] = obj
    return out


def register_view(request):
    if request.user.is_authenticated:
        return redirect("/")
    ip = get_client_ip(request)
    if request.method == "POST":
        allowed, _, retry_after = check_rate_limit(f"register:{ip}", max_requests=10, window_seconds=300)
        if not allowed:
            messages.error(request, f"Too many registration attempts. Please try again in {retry_after}s.")
            return render(request, "authentication/register.html", {"form": RegisterForm(request.POST)}, status=429)
        form = RegisterForm(request.POST)
        if form.is_valid():
            roles = ensure_default_roles()
            user = form.save(commit=False)
            user.role = UserRole.EMPLOYEE
            user.role_ref = roles.get(UserRole.EMPLOYEE)
            user.status = CustomUser.STATUS_ACTIVE
            user.storage_quota_bytes = settings.DEFAULT_USER_QUOTA_BYTES
            user.save()
            UserProfile.objects.get_or_create(user=user)
            log_activity(user, "register", target_type="user", target_id=user.id, ip_address=ip)
            login(request, user)
            messages.success(request, "Account created! Welcome to SmartVault.")
            return redirect("/")
    else:
        form = RegisterForm()
    return render(request, "authentication/register.html", {"form": form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect("/")
    ip = get_client_ip(request)
    if request.GET.get("suspended"):
        messages.error(request, "Your account is currently suspended or pending approval.")

    if request.method == "POST":
        allowed, _, retry_after = check_rate_limit(f"login:{ip}", max_requests=20, window_seconds=120)
        if not allowed:
            messages.error(request, f"Too many login attempts from your IP. Please wait {retry_after}s.")
            return render(request, "authentication/login.html", {"form": LoginForm(request.POST)}, status=429)

        form = LoginForm(request.POST)
        if form.is_valid():
            username = form.cleaned_data["username"].strip()
            password = form.cleaned_data["password"]
            candidate = CustomUser.objects.filter(username=username).first()
            if candidate and not candidate.can_login_status:
                log_activity(candidate, "login_blocked", target_type="user", target_id=candidate.id, ip_address=ip, success=False)
                messages.error(request, "Account is suspended or pending approval.")
                return render(request, "authentication/login.html", {"form": form}, status=403)

            user = authenticate(request, username=username, password=password)
            if user is not None:
                if not user.can_login_status:
                    messages.error(request, "Account is suspended or pending approval.")
                    return render(request, "authentication/login.html", {"form": form}, status=403)
                UserProfile.objects.get_or_create(user=user)
                login(request, user)
                record_successful_login(user, ip_address=ip)
                log_activity(user, "login", target_type="user", target_id=user.id, ip_address=ip, success=True)
                next_url = request.GET.get("next") or "/"
                if not next_url.startswith("/"):
                    next_url = "/"
                return redirect(next_url)
            else:
                record_failed_login(username, ip_address=ip)
                log_activity(None, "failed_login", target_type="user", details={"username": username}, ip_address=ip, success=False)
                messages.error(request, "Invalid username or password.")
    else:
        form = LoginForm()
    return render(request, "authentication/login.html", {"form": form})


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        log_activity(request.user, "logout", target_type="user", target_id=request.user.id, ip_address=get_client_ip(request))
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("/auth/login/")


@login_required
def profile_view(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if request.method == "POST":
        form = ProfileUpdateForm(request.POST, request.FILES)
        if form.is_valid():
            u = request.user
            u.first_name = form.cleaned_data["first_name"]
            u.last_name = form.cleaned_data["last_name"]
            u.email = form.cleaned_data["email"]
            avatar_file = form.cleaned_data.get("avatar")
            if avatar_file:
                if avatar_file.size > 2 * 1024 * 1024:
                    messages.error(request, "Avatar image must be under 2 MB.")
                    return redirect("/auth/profile/")
                ext = Path(avatar_file.name).suffix.lower()
                if ext not in {".png", ".jpg", ".jpeg"}:
                    messages.error(request, "Avatar must be PNG or JPG.")
                    return redirect("/auth/profile/")
                stored_name = f"{uuid.uuid4().hex}{ext}"
                dest = settings.PRIVATE_AVATARS_DIR / stored_name
                with open(dest, "wb") as fh:
                    for chunk in avatar_file.chunks():
                        fh.write(chunk)
                u.avatar_stored_name = stored_name
            u.save()

            profile.department = form.cleaned_data["department"]
            profile.job_title = form.cleaned_data["job_title"]
            profile.phone = form.cleaned_data["phone"]
            profile.bio = form.cleaned_data["bio"]
            profile.theme_preference = form.cleaned_data["theme_preference"]
            profile.save()
            log_activity(u, "profile_updated", target_type="user", target_id=u.id, ip_address=get_client_ip(request))
            messages.success(request, "Profile updated successfully.")
            return redirect("/auth/profile/")
    else:
        form = ProfileUpdateForm(initial={
            "first_name": request.user.first_name,
            "last_name": request.user.last_name,
            "email": request.user.email,
            "department": profile.department,
            "job_title": profile.job_title,
            "phone": profile.phone,
            "bio": profile.bio,
            "theme_preference": profile.theme_preference,
        })
    return render(request, "authentication/profile.html", {"form": form, "profile": profile})


@login_required
def avatar_view(request, user_id: int):
    target = get_object_or_404(CustomUser, id=user_id)
    if not target.avatar_stored_name:
        raise Http404("No avatar")
    path = (settings.PRIVATE_AVATARS_DIR / Path(target.avatar_stored_name).name).resolve()
    if not str(path).startswith(str(settings.PRIVATE_AVATARS_DIR.resolve())) or not path.exists():
        raise Http404("Avatar missing")
    return FileResponse(open(path, "rb"))


@login_required
def change_password_view(request):
    if request.method == "POST":
        form = StyledPasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            log_activity(user, "password_changed", target_type="user", target_id=user.id, ip_address=get_client_ip(request))
            messages.success(request, "Your password has been updated.")
            return redirect("/auth/profile/")
    else:
        form = StyledPasswordChangeForm(request.user)
    return render(request, "authentication/password_change.html", {"form": form})


@login_required
def admin_users_view(request):
    if not request.user.is_admin_role:
        raise PermissionDenied("Administrator access required.")
    users = CustomUser.objects.select_related("profile").order_by("username")
    ds_inspector = build_ds_inspector(
        structure="LRU Cache + HashMap",
        feature="RBAC Permission Resolution & Rate Limiting",
        time_complexity="O(1) average lookup/update",
        space_complexity="O(C) cache capacity + O(U) user buckets",
        last_operation=f"Cached {len(registry.permission_cache)} permission evaluations",
        state_obj=registry.permission_cache.snapshot(),
        lab_url="/lab/hashmap/",
    )
    return render(request, "authentication/admin_users.html", {
        "users_list": users,
        "role_choices": UserRole.ROLE_CHOICES,
        "status_choices": CustomUser.STATUS_CHOICES,
        "ds_inspector": ds_inspector,
    })


@login_required
@require_POST
def admin_user_update_view(request, user_id: int):
    if not request.user.is_admin_role:
        raise PermissionDenied("Administrator access required.")
    target = get_object_or_404(CustomUser, id=user_id)
    new_role = request.POST.get("role", target.role)
    new_status = request.POST.get("status", target.status)
    quota_mb = request.POST.get("quota_mb")

    valid_roles = {c for c, _ in UserRole.ROLE_CHOICES}
    valid_statuses = {c for c, _ in CustomUser.STATUS_CHOICES}
    if new_role not in valid_roles or new_status not in valid_statuses:
        messages.error(request, "Invalid role or status.")
        return redirect("/admin-panel/users/")

    if target.id == request.user.id and new_status != CustomUser.STATUS_ACTIVE:
        messages.error(request, "You cannot suspend your own active admin session.")
        return redirect("/admin-panel/users/")

    roles = ensure_default_roles()
    target.role = new_role
    target.role_ref = roles.get(new_role)
    target.status = new_status
    if quota_mb:
        try:
            mb = max(10, min(102400, int(quota_mb)))
            target.storage_quota_bytes = mb * 1024 * 1024
        except ValueError:
            pass
    target.save()
    registry.permission_cache.clear()
    registry.invalidate_all_tries()
    log_activity(
        request.user,
        "admin_user_updated",
        target_type="user",
        target_id=target.id,
        details={"target_username": target.username, "role": new_role, "status": new_status},
        ip_address=get_client_ip(request),
    )
    messages.success(request, f"Updated {target.username} ({new_role}, {new_status}).")
    return redirect("/admin-panel/users/")
