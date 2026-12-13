import io
import qrcode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import check_password
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from access_control.models import FilePermission
from access_control.services import can, check_or_log_denied, get_accessible_files
from accounts.models import UserRole
from core.clock import now
from core.services import build_ds_inspector, check_rate_limit, get_client_ip, log_activity
from data_structures.registry import registry
from file_manager.models import File
from file_manager.services import sanitize_filename
from sharing.models import SharingLink
from sharing.services import create_sharing_link, expire_due_links


@login_required
def sharing_list_view(request):
    expire_due_links()
    current = now()

    if request.method == "POST":
        if request.user.role == UserRole.GUEST:
            raise PermissionDenied("Guests cannot create sharing links.")
        file_id = request.POST.get("file_id")
        file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
        if not check_or_log_denied(request, file_obj, FilePermission.SHARE):
            raise PermissionDenied("You do not have Share permission on this file.")
        mode = request.POST.get("mode", SharingLink.MODE_DOWNLOAD)
        hours = int(request.POST.get("hours", 24) or 24)
        max_uses_raw = request.POST.get("max_uses", "").strip()
        max_uses = int(max_uses_raw) if max_uses_raw.isdigit() and int(max_uses_raw) > 0 else None
        password = request.POST.get("password", "").strip()
        link = create_sharing_link(
            file_obj,
            request.user,
            mode=mode,
            hours=hours,
            max_uses=max_uses,
            password=password,
            ip_address=get_client_ip(request),
        )
        messages.success(request, f"Temporary sharing link created for '{file_obj.original_name}' (token: {link.token[:10]}...).")
        return redirect("/sharing/")

    links_qs = SharingLink.objects.select_related("file", "created_by")
    if not request.user.is_admin_role:
        links_qs = links_qs.filter(created_by=request.user) if request.user.role != UserRole.GUEST else links_qs.none()

    active_links = []
    expired_links = []
    revoked_links = []
    for link in links_qs:
        st = link.status_label()
        if st == "Active":
            remaining = link.expires_at - current
            link.remaining_display = f"{int(remaining.total_seconds() // 3600)}h {int((remaining.total_seconds() % 3600) // 60)}m"
            active_links.append(link)
        elif st == "Revoked":
            revoked_links.append(link)
        else:
            expired_links.append(link)

    shareable_files = [
        f for f in get_accessible_files(request.user)
        if can(request.user, f, FilePermission.SHARE)
    ]

    ds_inspector = build_ds_inspector(
        structure="Min-Heap Expiry Scheduler",
        feature="Temporary Link Expiration & Pre-Expiry Alerts",
        time_complexity="O(log n) push/extract expired link | O(1) peek earliest expiry",
        space_complexity="O(L) active scheduled links",
        last_operation=f"Heap size={len(registry.expiry_heap)}; {len(active_links)} active, {len(expired_links)} expired, {len(revoked_links)} revoked",
        steps=registry.expiry_heap.trace[-8:],
        state_obj={
            "heap_size": len(registry.expiry_heap),
            "next_expiry_peek": registry.expiry_heap.peek(),
            "active_count": len(active_links),
        },
        lab_url="/lab/min-heap/",
    )
    return render(request, "sharing/list.html", {
        "active_links": active_links,
        "expired_links": expired_links,
        "revoked_links": revoked_links,
        "shareable_files": shareable_files,
        "can_create": request.user.role != UserRole.GUEST and len(shareable_files) > 0,
        "ds_inspector": ds_inspector,
    })


@login_required
@require_POST
def sharing_revoke_view(request, link_id: int):
    link = get_object_or_404(SharingLink, id=link_id)
    if not request.user.is_admin_role and link.created_by_id != request.user.id and not can(request.user, link.file, FilePermission.MANAGE):
        raise PermissionDenied("Cannot revoke this link.")
    link.is_revoked = True
    link.save(update_fields=["is_revoked"])
    log_activity(request.user, "link_revoked", file=link.file, target_id=link.id, ip_address=get_client_ip(request))
    messages.warning(request, f"Sharing link for '{link.file.original_name}' revoked.")
    return redirect("/sharing/")


@login_required
def sharing_qr_view(request, token: str):
    link = get_object_or_404(SharingLink, token=token)
    if not request.user.is_admin_role and link.created_by_id != request.user.id and not can(request.user, link.file, FilePermission.MANAGE):
        raise PermissionDenied("You are not authorized to generate a QR code for this link.")

    share_url = request.build_absolute_uri(f"/s/{link.token}/")
    img = qrcode.make(share_url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    resp = HttpResponse(buf.getvalue(), content_type="image/png")
    if request.GET.get("download") == "1":
        resp["Content-Disposition"] = f'attachment; filename="qr_{link.id}.png"'
    return resp


def public_link_view(request, token: str):
    ip = get_client_ip(request)
    allowed, _, retry = check_rate_limit(f"share_link:{ip}", max_requests=30, window_seconds=60)
    if not allowed:
        return render(request, "sharing/public_error.html", {"reason": f"Rate limit exceeded. Try again in {retry}s."}, status=429)

    expire_due_links()
    link = get_object_or_404(SharingLink.objects.select_related("file", "created_by"), token=token)

    if link.file.is_deleted:
        return render(request, "sharing/public_error.html", {"reason": "The shared file is no longer available."}, status=410)
    if link.is_revoked:
        return render(request, "sharing/public_error.html", {"reason": "This sharing link has been revoked by its owner."}, status=410)
    if link.is_expired_marked or link.expires_at <= now():
        link.is_expired_marked = True
        link.save(update_fields=["is_expired_marked"])
        return render(request, "sharing/public_error.html", {"reason": "This sharing link has expired."}, status=410)
    if link.max_uses is not None and link.current_uses >= link.max_uses:
        return render(request, "sharing/public_error.html", {"reason": "This sharing link has reached its maximum usage limit."}, status=410)

    # Password check if protected
    session_key = f"link_unlocked_{link.id}"
    if link.is_password_protected and not request.session.get(session_key):
        if request.method == "POST":
            pw = request.POST.get("password", "")
            if check_password(pw, link.password_hash):
                request.session[session_key] = True
            else:
                messages.error(request, "Incorrect link password.")
                return render(request, "sharing/public_password.html", {"link": link}, status=403)
        else:
            return render(request, "sharing/public_password.html", {"link": link})

    # Download action
    if request.GET.get("action") == "download":
        if link.mode != SharingLink.MODE_DOWNLOAD:
            raise PermissionDenied("This link is View-Only.")
        from pathlib import Path
        p = Path(link.file.storage_path).resolve()
        if not p.exists():
            return render(request, "sharing/public_error.html", {"reason": "File blob missing."}, status=404)
        link.current_uses += 1
        link.save(update_fields=["current_uses"])
        link.file.download_count += 1
        link.file.save(update_fields=["download_count"])
        log_activity(request.user if request.user.is_authenticated else None, "public_link_download", file=link.file, target_id=link.id, ip_address=ip)
        resp = FileResponse(open(p, "rb"), as_attachment=True, filename=sanitize_filename(link.file.original_name))
        resp["X-Content-Type-Options"] = "nosniff"
        return resp

    # Preview action for view-only safe formats (PDF, PNG, JPG, TXT)
    if request.GET.get("action") == "preview":
        from pathlib import Path
        p = Path(link.file.storage_path).resolve()
        ext = link.file.extension.lower()
        if p.exists() and ext in ("pdf", "png", "jpg", "jpeg", "txt"):
            link.current_uses += 1
            link.save(update_fields=["current_uses"])
            log_activity(request.user if request.user.is_authenticated else None, "public_link_view", file=link.file, target_id=link.id, ip_address=ip)
            ctype = {
                "pdf": "application/pdf",
                "png": "image/png",
                "jpg": "image/jpeg",
                "jpeg": "image/jpeg",
                "txt": "text/plain; charset=utf-8",
            }[ext]
            resp = FileResponse(open(p, "rb"), content_type=ctype)
            resp["X-Content-Type-Options"] = "nosniff"
            return resp

    # Page view counts as a view use if view-only
    if link.mode == SharingLink.MODE_VIEW and request.GET.get("counted") != "1":
        link.current_uses += 1
        link.save(update_fields=["current_uses"])
        log_activity(request.user if request.user.is_authenticated else None, "public_link_view", file=link.file, target_id=link.id, ip_address=ip)

    return render(request, "sharing/public_view.html", {
        "link": link,
        "file": link.file,
        "can_inline_preview": link.file.extension.lower() in ("pdf", "png", "jpg", "jpeg", "txt"),
    })
