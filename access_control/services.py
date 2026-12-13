from django.db.models import Q

from access_control.models import FilePermission, GroupMembership
from accounts.models import UserRole
from core.clock import now
from core.services import get_client_ip, log_activity
from data_structures.registry import registry
from file_manager.models import File
from security_monitor.services import record_unauthorized_attempt


_IMPLICATION_MAP = {
    FilePermission.READ: {
        FilePermission.READ,
        FilePermission.DOWNLOAD,
        FilePermission.EDIT,
        FilePermission.DELETE,
        FilePermission.SHARE,
        FilePermission.MANAGE,
    },
    FilePermission.DOWNLOAD: {FilePermission.DOWNLOAD, FilePermission.MANAGE},
    FilePermission.EDIT: {FilePermission.EDIT, FilePermission.MANAGE},
    FilePermission.DELETE: {FilePermission.DELETE, FilePermission.MANAGE},
    FilePermission.SHARE: {FilePermission.SHARE, FilePermission.MANAGE},
    FilePermission.UPLOAD: {FilePermission.UPLOAD, FilePermission.EDIT, FilePermission.MANAGE},
    FilePermission.MANAGE: {FilePermission.MANAGE},
}


def invalidate_permission_cache(user_id=None, file_id=None) -> None:
    if user_id is None and file_id is None:
        registry.permission_cache.clear()
    else:
        registry.permission_cache.clear()
    registry.invalidate_all_tries()


def can(user, file_obj: File, permission: str) -> bool:
    """
    Single unified authorization resolver for all views and API endpoints.
    Combines RBAC rules with union of active (non-revoked, non-expired) grants
    and caches decisions in an O(1) LRU Cache.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if not getattr(user, "can_login_status", False):
        return False
    if file_obj is None:
        return False

    # Admin always passes
    if getattr(user, "is_admin_role", False):
        return True

    # Deleted files are only manageable/restorable by owner/admin
    if file_obj.is_deleted:
        return file_obj.owner_id == user.id and permission in {
            FilePermission.READ,
            FilePermission.DELETE,
            FilePermission.MANAGE,
        }

    # Guest role cannot share or upload via normal workspace routes
    if user.role == UserRole.GUEST and permission in {FilePermission.UPLOAD, FilePermission.SHARE, FilePermission.DELETE, FilePermission.MANAGE}:
        return False

    # Owner check
    if file_obj.owner_id == user.id:
        if permission == FilePermission.SHARE and user.role == UserRole.EMPLOYEE:
            # Employee can share only if granted Share or if explicitly allowed; wait: table says "Employee: Share files: only if granted Share"
            pass
        else:
            return True

    # Cache lookup (minute-granular bucket so expired grants auto-expire cleanly)
    current_time = now()
    time_bucket = int(current_time.timestamp() // 30)
    cache_key = f"{user.id}:{file_obj.id}:{permission}:{time_bucket}"
    cached = registry.permission_cache.get(cache_key)
    if cached is not None:
        return bool(cached)

    accepted_perms = _IMPLICATION_MAP.get(permission, {permission})
    group_ids = list(
        GroupMembership.objects.filter(user=user).values_list("group_id", flat=True)
    )

    has_grant = (
        FilePermission.objects.filter(
            file=file_obj,
            is_revoked=False,
            permission__in=accepted_perms,
        )
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=current_time))
        .filter(Q(user=user) | Q(group_id__in=group_ids) | Q(role_name=user.role))
        .exists()
    )

    registry.permission_cache.put(cache_key, has_grant)
    return has_grant


def check_or_log_denied(request, file_obj: File, permission: str) -> bool:
    """Evaluate `can(request.user, file_obj, permission)` and audit-log any denial."""
    allowed = can(request.user, file_obj, permission)
    if not allowed:
        ip = get_client_ip(request)
        log_activity(
            request.user,
            action=f"denied_{permission}",
            target_type="file",
            target_id=file_obj.id if file_obj else None,
            file=file_obj,
            details={"permission": permission},
            ip_address=ip,
            success=False,
        )
        if file_obj is not None:
            record_unauthorized_attempt(request.user, file_obj, permission, ip_address=ip)
    return allowed


def get_accessible_files(user):
    """Return queryset of non-deleted Files the user can at least read."""
    base = File.objects.filter(is_deleted=False)
    if user is None or not getattr(user, "is_authenticated", False):
        return base.none()
    if getattr(user, "is_admin_role", False):
        return base

    current_time = now()
    group_ids = list(GroupMembership.objects.filter(user=user).values_list("group_id", flat=True))
    permitted_file_ids = (
        FilePermission.objects.filter(is_revoked=False)
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=current_time))
        .filter(Q(user=user) | Q(group_id__in=group_ids) | Q(role_name=user.role))
        .values_list("file_id", flat=True)
    )
    return base.filter(Q(owner=user) | Q(id__in=permitted_file_ids)).distinct()


def can_approve_request(user, access_request) -> bool:
    if not user or not user.is_authenticated or not user.can_login_status:
        return False
    if user.is_admin_role:
        return True
    if user.role == UserRole.MANAGER:
        return (
            access_request.file.owner_id == user.id
            or can(user, access_request.file, FilePermission.MANAGE)
        )
    return False
