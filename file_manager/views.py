import csv
import io
import json
import shutil
import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_POST

from access_control.models import FilePermission
from access_control.services import can, check_or_log_denied, get_accessible_files, invalidate_permission_cache
from accounts.models import UserRole
from core.clock import now
from core.models import SystemSetting
from core.services import build_ds_inspector, check_rate_limit, get_client_ip, log_activity
from data_structures.registry import registry
from data_structures.searching import binary_search, linear_search
from data_structures.sorting import merge_sort, quick_sort
from file_manager.models import (
    ArchivedFile,
    DeletedFile,
    File,
    FileCategory,
    FileComment,
    FileLink,
    FileTag,
    FileVersion,
    Folder,
    OperationLog,
    SearchHistory,
)
from file_manager.services import (
    acquire_file_lock,
    archive_file,
    build_dependency_graph,
    check_dependency_cycle_and_add,
    ensure_default_categories,
    get_active_lock,
    get_dependency_impact,
    get_recycle_bin_stack,
    get_version_linked_list,
    handle_file_upload,
    permanently_delete_file,
    redo_last_operation,
    release_file_lock,
    restore_archived_file,
    restore_deleted_file,
    sanitize_filename,
    soft_delete_file,
    undo_last_operation,
    upload_new_version,
    restore_file_version,
)
from security_monitor.services import record_download_burst


def _safe_file_path(path_str: str) -> Path:
    p = Path(path_str).resolve()
    root = settings.PRIVATE_STORAGE_ROOT.resolve()
    if not str(p).startswith(str(root)) or not p.exists():
        raise Http404("File blob not found")
    return p


@login_required
def file_list_view(request):
    ensure_default_categories()
    folder_id = request.GET.get("folder")
    current_folder = None
    if folder_id:
        current_folder = get_object_or_404(Folder, id=folder_id, is_deleted=False)

    files_qs = get_accessible_files(request.user).filter(is_archived=False).select_related("owner", "category", "folder").prefetch_related("tags")
    if current_folder:
        files_qs = files_qs.filter(folder=current_folder)
    elif not any(request.GET.get(k) for k in ("q", "category", "tag", "ext", "shared", "owner", "date_from", "date_to")):
        files_qs = files_qs.filter(folder__isnull=True)

    # Filters
    q = request.GET.get("q", "").strip()
    cat_slug = request.GET.get("category", "").strip()
    tag_slug = request.GET.get("tag", "").strip()
    ext_filter = request.GET.get("ext", "").strip().lower()
    shared_filter = request.GET.get("shared", "").strip()
    owner_filter = request.GET.get("owner", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()

    if cat_slug:
        files_qs = files_qs.filter(category__slug=cat_slug)
    if tag_slug:
        files_qs = files_qs.filter(tags__slug=tag_slug)
    if ext_filter:
        files_qs = files_qs.filter(extension=ext_filter)
    if owner_filter:
        files_qs = files_qs.filter(owner__username=owner_filter)
    if shared_filter == "yes":
        files_qs = files_qs.filter(Q(permissions__is_revoked=False) | Q(sharing_links__is_revoked=False)).distinct()
    elif shared_filter == "no":
        files_qs = files_qs.filter(permissions__isnull=True, sharing_links__isnull=True)
    if date_from:
        files_qs = files_qs.filter(created_at__date__gte=date_from)
    if date_to:
        files_qs = files_qs.filter(created_at__date__lte=date_to)

    files_list = list(files_qs)

    # Sorting via own Merge Sort or Quick Sort
    sort_by = request.GET.get("sort", "updated_at")
    order = request.GET.get("order", "desc")
    algo = request.GET.get("algo", "merge")
    reverse = order == "desc"

    sort_keys = {
        "name": lambda f: f.original_name.lower(),
        "size": lambda f: f.size_bytes,
        "created_at": lambda f: f.created_at.timestamp(),
        "updated_at": lambda f: f.updated_at.timestamp(),
        "downloads": lambda f: f.download_count,
    }
    key_fn = sort_keys.get(sort_by, sort_keys["updated_at"])
    if algo == "quick":
        sorted_files, sort_stats = quick_sort(files_list, key=key_fn, reverse=reverse, record_trace=True)
    else:
        sorted_files, sort_stats = merge_sort(files_list, key=key_fn, reverse=reverse, record_trace=True)

    # Searching via Binary Search (exact match on sorted name) or Linear Search / substring
    search_stats = None
    if q:
        search_mode = request.GET.get("search_mode", "linear")
        if search_mode == "binary":
            name_sorted, _ = merge_sort(sorted_files, key=lambda f: f.original_name.lower(), reverse=False, record_trace=False)
            idx, search_stats = binary_search(name_sorted, q.lower(), key=lambda f: f.original_name.lower(), record_trace=True)
            sorted_files = [name_sorted[idx]] if idx >= 0 else []
        else:
            # Linear scan with counter + partial match support
            idx, search_stats = linear_search(sorted_files, q.lower(), key=lambda f: f.original_name.lower(), record_trace=True)
            q_low = q.lower()
            sorted_files = [
                f for f in sorted_files
                if q_low in f.original_name.lower()
                or q_low in (f.extracted_keywords or "").lower()
                or any(q_low in t.name.lower() for t in f.tags.all())
            ]
        SearchHistory.objects.create(user=request.user, query=q[:200], result_count=len(sorted_files))

    folders_qs = Folder.objects.filter(is_deleted=False, parent=current_folder)
    if not request.user.is_admin_role:
        folders_qs = folders_qs.filter(owner=request.user)

    categories = FileCategory.objects.all()
    tags = FileTag.objects.all()[:40]
    all_folders = Folder.objects.filter(is_deleted=False)
    if not request.user.is_admin_role:
        all_folders = all_folders.filter(owner=request.user)

    recent_searches = SearchHistory.objects.filter(user=request.user)[:6]
    view_mode = request.GET.get("view", "list")

    ds_inspector = build_ds_inspector(
        structure=f"{sort_stats['algorithm']} + {'Binary Search' if request.GET.get('search_mode') == 'binary' and q else 'Trie / Linear Search'}",
        feature="File Sorting, Filtering & Prefix Search",
        time_complexity="O(n log n) sort | O(log n) binary / O(m) Trie",
        space_complexity="O(n) auxiliary merge / O(log n) stack",
        last_operation=f"Sorted {len(sorted_files)} files with {sort_stats['algorithm']} in {sort_stats['comparisons']} comparisons ({sort_stats['swaps']} swaps/writes)",
        steps=sort_stats["trace"][:8],
        state_obj={
            "algorithm": sort_stats["algorithm"],
            "comparisons": sort_stats["comparisons"],
            "swaps": sort_stats["swaps"],
            "search_stats": {k: v for k, v in (search_stats or {}).items() if k != "trace"},
        },
        lab_url="/lab/merge-sort/" if algo != "quick" else "/lab/quick-sort/",
    )

    return render(request, "files/list.html", {
        "files": sorted_files,
        "folders": folders_qs,
        "all_folders": all_folders,
        "current_folder": current_folder,
        "breadcrumbs": current_folder.get_breadcrumbs() if current_folder else [],
        "categories": categories,
        "tags": tags,
        "sort_by": sort_by,
        "order": order,
        "algo": algo,
        "sort_stats": sort_stats,
        "search_stats": search_stats,
        "view_mode": view_mode,
        "q": q,
        "recent_searches": recent_searches,
        "can_upload": request.user.role != UserRole.GUEST,
        "ds_inspector": ds_inspector,
    })


@login_required
@require_POST
def folder_create_view(request):
    if request.user.role == UserRole.GUEST:
        raise PermissionDenied("Guests cannot create folders.")
    name = sanitize_filename(request.POST.get("name", "New Folder"))
    parent_id = request.POST.get("parent_id")
    parent = None
    if parent_id:
        parent = get_object_or_404(Folder, id=parent_id, is_deleted=False)
        if not request.user.is_admin_role and parent.owner_id != request.user.id:
            raise PermissionDenied("Cannot create subfolder in another user's folder.")
    folder = Folder.objects.create(name=name[:150], parent=parent, owner=request.user)
    log_activity(request.user, "folder_created", target_type="folder", target_id=folder.id, ip_address=get_client_ip(request))
    messages.success(request, f"Folder '{folder.name}' created.")
    return redirect(f"/files/?folder={parent.id}" if parent else "/files/")


@login_required
@require_POST
def file_upload_view(request):
    if request.user.role == UserRole.GUEST:
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"error": "Guests cannot upload files."}, status=403)
        raise PermissionDenied("Guests cannot upload files.")

    folder_id = request.POST.get("folder_id")
    folder = None
    if folder_id:
        folder = get_object_or_404(Folder, id=folder_id, is_deleted=False)
        if not request.user.is_admin_role and folder.owner_id != request.user.id:
            raise PermissionDenied("Cannot upload into another user's folder.")

    category_id = request.POST.get("category_id")
    raw_tags = request.POST.get("tags", "")
    link_existing = request.POST.get("link_existing") in ("1", "true", "on")
    uploaded_files = request.FILES.getlist("files") or ([request.FILES["file"]] if "file" in request.FILES else [])

    if not uploaded_files:
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"error": "No file selected."}, status=400)
        messages.error(request, "Please select at least one file to upload.")
        return redirect("/files/")

    created_items = []
    errors = []
    dup_warnings = []
    ip = get_client_ip(request)
    for uf in uploaded_files:
        f_obj, visible_dups, err = handle_file_upload(
            request.user,
            uf,
            folder=folder,
            category_id=int(category_id) if category_id else None,
            raw_tags=raw_tags,
            link_existing=link_existing,
            ip_address=ip,
        )
        if err:
            errors.append(f"{uf.name}: {err}")
        elif f_obj:
            created_items.append({"id": f_obj.id, "name": f_obj.original_name})
            if visible_dups:
                dup_warnings.append({
                    "uploaded": f_obj.original_name,
                    "matches": [d.original_name for d in visible_dups],
                })

    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        status_code = 200 if created_items else 400
        return JsonResponse({
            "created": created_items,
            "errors": errors,
            "duplicates": dup_warnings,
        }, status=status_code)

    for e in errors:
        messages.error(request, e)
    for w in dup_warnings:
        messages.warning(request, f"Duplicate detected for '{w['uploaded']}' (matches: {', '.join(w['matches'])}). Storage blob deduplicated safely.")
    if created_items:
        messages.success(request, f"Uploaded {len(created_items)} file(s) successfully.")
    return redirect(f"/files/?folder={folder.id}" if folder else "/files/")


@login_required
def file_detail_view(request, file_id: int):
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, file_obj, FilePermission.READ):
        raise PermissionDenied("You do not have access to this file.")

    file_obj.open_count += 1
    file_obj.last_accessed_at = now()
    file_obj.save(update_fields=["open_count", "last_accessed_at"])
    registry.push_recent_file(request.user.id, file_obj)
    log_activity(request.user, "open", file=file_obj, target_id=file_obj.id, ip_address=get_client_ip(request))

    lock = get_active_lock(file_obj)
    ll, versions = get_version_linked_list(file_obj)
    comments = file_obj.comments.select_related("author")
    permissions = file_obj.permissions.filter(is_revoked=False).select_related("user", "group")
    impact = get_dependency_impact(file_obj)
    dep_links = FileLink.objects.filter(Q(source_file=file_obj) | Q(target_file=file_obj)).select_related("source_file", "target_file")

    # Contribution summary
    contrib = {}
    for v in versions:
        uname = v.uploaded_by.username if v.uploaded_by else "system"
        contrib.setdefault(uname, {"versions": 0, "comments": 0})
        contrib[uname]["versions"] += 1
    for c in comments:
        uname = c.author.username
        contrib.setdefault(uname, {"versions": 0, "comments": 0})
        contrib[uname]["comments"] += 1

    # Collaborators & accessible files for dependency linking
    accessible = get_accessible_files(request.user).exclude(id=file_obj.id)[:50]
    folders = Folder.objects.filter(is_deleted=False)
    if not request.user.is_admin_role:
        folders = folders.filter(owner=request.user)

    # Dependency Cytoscape data
    dep_graph = build_dependency_graph(get_accessible_files(request.user))

    # Classical co-access / tag similarity recommendations
    from recommendations.services import get_related_files_for_file
    related_files = get_related_files_for_file(request.user, file_obj, limit=4)

    ds_inspector = build_ds_inspector(
        structure="HashMap (Locks) + Linked List (Versions) + Graph (Dependencies)",
        feature="File Locking, Version History & Dependency Impact",
        time_complexity="O(1) lock lookup | O(V) version chain | O(V+E) BFS impact",
        space_complexity="O(L) locks + O(V) versions",
        last_operation=f"Opened '{file_obj.original_name}' (v{file_obj.current_version_number}, lock={'active' if lock else 'free'})",
        steps=impact["bfs_trace"][:6],
        state_obj={
            "active_lock": registry.file_locks_map.get(file_obj.id),
            "version_linked_list": ll.snapshot(),
            "downstream_impact_count": len(impact["downstream_affected"]),
        },
        lab_url="/lab/singly-linked-list/",
    )

    return render(request, "files/detail.html", {
        "file": file_obj,
        "lock": lock,
        "versions": versions,
        "comments": comments,
        "permissions": permissions,
        "contributions": contrib,
        "dep_links": dep_links,
        "impact": impact,
        "dep_graph_json": json.dumps(dep_graph.to_dict()),
        "accessible_files": accessible,
        "folders": folders,
        "related_files": related_files,
        "can_edit": can(request.user, file_obj, FilePermission.EDIT),
        "can_delete": can(request.user, file_obj, FilePermission.DELETE),
        "can_download": can(request.user, file_obj, FilePermission.DOWNLOAD),
        "can_share": can(request.user, file_obj, FilePermission.SHARE),
        "can_manage": can(request.user, file_obj, FilePermission.MANAGE),
        "ds_inspector": ds_inspector,
    })


@login_required
def file_download_view(request, file_id: int):
    ip = get_client_ip(request)
    allowed, _, retry = check_rate_limit(f"download:{request.user.id}", max_requests=40, window_seconds=60)
    if not allowed:
        return JsonResponse({"error": f"Download rate limit reached. Retry in {retry}s."}, status=429)

    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, file_obj, FilePermission.DOWNLOAD):
        raise PermissionDenied("You do not have download permission.")

    path = _safe_file_path(file_obj.storage_path)
    file_obj.download_count += 1
    file_obj.last_accessed_at = now()
    file_obj.save(update_fields=["download_count", "last_accessed_at"])
    registry.push_recent_file(request.user.id, file_obj)
    log_activity(request.user, "download", file=file_obj, target_id=file_obj.id, ip_address=ip)
    record_download_burst(request.user, ip_address=ip)

    resp = FileResponse(open(path, "rb"), as_attachment=True, filename=sanitize_filename(file_obj.original_name))
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


@login_required
def file_preview_view(request, file_id: int):
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, file_obj, FilePermission.READ):
        raise PermissionDenied("You do not have preview permission.")

    path = _safe_file_path(file_obj.storage_path)
    ext = file_obj.extension.lower()
    registry.push_recent_file(request.user.id, file_obj)

    if ext == "pdf":
        resp = FileResponse(open(path, "rb"), content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{sanitize_filename(file_obj.original_name)}"'
        resp["X-Content-Type-Options"] = "nosniff"
        return resp
    if ext in ("png", "jpg", "jpeg"):
        ctype = "image/png" if ext == "png" else "image/jpeg"
        resp = FileResponse(open(path, "rb"), content_type=ctype)
        resp["X-Content-Type-Options"] = "nosniff"
        return resp
    if ext == "txt":
        content = path.read_text(encoding="utf-8", errors="replace")[:50000]
        return render(request, "files/preview_text.html", {"file": file_obj, "text_content": content})
    if ext == "csv":
        raw = path.read_text(encoding="utf-8", errors="replace")[:100000]
        rows = list(csv.reader(io.StringIO(raw)))[:200]
        return render(request, "files/preview_csv.html", {"file": file_obj, "rows": rows})

    return render(request, "files/preview_unsupported.html", {"file": file_obj})


@login_required
@require_POST
def file_rename_view(request, file_id: int):
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, file_obj, FilePermission.EDIT):
        raise PermissionDenied("You cannot rename this file.")
    lock = get_active_lock(file_obj)
    if lock and lock.locked_by_id != request.user.id:
        messages.error(request, f"File is locked by {lock.locked_by.username}.")
        return redirect(f"/files/{file_id}/")

    new_name = sanitize_filename(request.POST.get("new_name", ""))
    if not new_name:
        messages.error(request, "Invalid filename.")
        return redirect(f"/files/{file_id}/")

    old_name = file_obj.original_name
    file_obj.original_name = new_name
    file_obj.save(update_fields=["original_name", "updated_at"])
    OperationLog.objects.create(
        user=request.user,
        action_type="rename",
        target_file=file_obj,
        payload_json={"new_name": new_name},
        inverse_payload_json={"old_name": old_name},
    )
    registry.invalidate_all_tries()
    log_activity(request.user, "rename", file=file_obj, target_id=file_obj.id, details={"old": old_name, "new": new_name}, ip_address=get_client_ip(request))
    messages.success(request, f"Renamed to '{new_name}'.")
    return redirect(f"/files/{file_id}/")


@login_required
@require_POST
def file_move_view(request, file_id: int):
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, file_obj, FilePermission.EDIT):
        raise PermissionDenied("You cannot move this file.")
    lock = get_active_lock(file_obj)
    if lock and lock.locked_by_id != request.user.id:
        messages.error(request, f"File is locked by {lock.locked_by.username}.")
        return redirect(f"/files/{file_id}/")

    target_folder_id = request.POST.get("folder_id")
    target_folder = None
    if target_folder_id:
        target_folder = get_object_or_404(Folder, id=target_folder_id, is_deleted=False)
    old_folder_id = file_obj.folder_id
    file_obj.folder = target_folder
    file_obj.save(update_fields=["folder", "updated_at"])
    OperationLog.objects.create(
        user=request.user,
        action_type="move",
        target_file=file_obj,
        payload_json={"new_folder_id": target_folder.id if target_folder else None},
        inverse_payload_json={"old_folder_id": old_folder_id},
    )
    log_activity(request.user, "move", file=file_obj, target_id=file_obj.id, ip_address=get_client_ip(request))
    messages.success(request, "File moved.")
    return redirect(f"/files/{file_id}/")


@login_required
@require_POST
def file_copy_view(request, file_id: int):
    if request.user.role == UserRole.GUEST:
        raise PermissionDenied("Guests cannot copy files.")
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, file_obj, FilePermission.READ):
        raise PermissionDenied("Cannot copy file without read permission.")
    src = _safe_file_path(file_obj.storage_path)
    new_stored = f"{uuid.uuid4().hex}.{file_obj.extension}"
    dest = settings.PRIVATE_UPLOADS_DIR / new_stored
    shutil.copy2(src, dest)
    copy_obj = File.objects.create(
        original_name=f"Copy of {file_obj.original_name}"[:240],
        stored_name=new_stored,
        storage_path=str(dest),
        extension=file_obj.extension,
        mime_type=file_obj.mime_type,
        size_bytes=file_obj.size_bytes,
        sha256_hash=file_obj.sha256_hash,
        owner=request.user,
        folder=file_obj.folder if file_obj.owner_id == request.user.id else None,
        category=file_obj.category,
        extracted_keywords=file_obj.extracted_keywords,
    )
    for t in file_obj.tags.all():
        copy_obj.tags.add(t)
    FileVersion.objects.create(
        file=copy_obj,
        version_number=1,
        stored_name=new_stored,
        storage_path=str(dest),
        size_bytes=copy_obj.size_bytes,
        sha256_hash=copy_obj.sha256_hash,
        uploaded_by=request.user,
        comment=f"Copied from {file_obj.original_name}",
    )
    registry.invalidate_all_tries()
    log_activity(request.user, "copy", file=copy_obj, target_id=copy_obj.id, ip_address=get_client_ip(request))
    messages.success(request, f"Copied to '{copy_obj.original_name}'.")
    return redirect(f"/files/{copy_obj.id}/")


@login_required
@require_POST
def file_tags_update_view(request, file_id: int):
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, file_obj, FilePermission.EDIT):
        raise PermissionDenied("You cannot edit tags on this file.")
    old_tags = list(file_obj.tags.values_list("id", flat=True))
    raw_tags = request.POST.get("tags", "")
    file_obj.tags.clear()
    new_tags = []
    for t_name in [t.strip().lower() for t in raw_tags.split(",") if t.strip()][:12]:
        slug = slugify(t_name)[:55]
        if not slug:
            continue
        tag_obj, _ = FileTag.objects.get_or_create(slug=slug, defaults={"name": t_name[:50]})
        file_obj.tags.add(tag_obj)
        new_tags.append(tag_obj.id)
        registry.tag_trie.insert(tag_obj.name, {"id": tag_obj.id, "name": tag_obj.name})
    OperationLog.objects.create(
        user=request.user,
        action_type="tag",
        target_file=file_obj,
        payload_json={"new_tags": new_tags},
        inverse_payload_json={"old_tags": old_tags},
    )
    registry.invalidate_all_tries()
    log_activity(request.user, "tags_updated", file=file_obj, target_id=file_obj.id, ip_address=get_client_ip(request))
    messages.success(request, "Tags updated.")
    return redirect(f"/files/{file_id}/")


@login_required
@require_POST
def file_delete_view(request, file_id: int):
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, file_obj, FilePermission.DELETE):
        raise PermissionDenied("You do not have delete permission.")
    ok, msg = soft_delete_file(file_obj, request.user, ip_address=get_client_ip(request))
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": ok, "message": msg, "undo_url": "/files/undo/"}, status=200 if ok else 409)
    if ok:
        messages.success(request, f"'{file_obj.original_name}' moved to Recycle Bin. Use Undo in Recycle Bin to restore.")
    else:
        messages.error(request, msg)
    return redirect("/files/")


@login_required
@require_POST
def file_bulk_action_view(request):
    action = request.POST.get("bulk_action")
    file_ids = request.POST.getlist("file_ids")
    if not file_ids:
        messages.warning(request, "No files selected.")
        return redirect("/files/")
    ip = get_client_ip(request)
    count = 0
    for fid in file_ids:
        f = File.objects.filter(id=fid, is_deleted=False).first()
        if not f:
            continue
        if action == "delete" and can(request.user, f, FilePermission.DELETE):
            ok, _ = soft_delete_file(f, request.user, ip_address=ip)
            if ok:
                count += 1
        elif action == "move" and can(request.user, f, FilePermission.EDIT):
            target_fid = request.POST.get("target_folder_id")
            f.folder_id = int(target_fid) if target_fid else None
            f.save(update_fields=["folder"])
            count += 1
        elif action == "tag" and can(request.user, f, FilePermission.EDIT):
            t_name = request.POST.get("bulk_tag", "").strip().lower()
            if t_name:
                slug = slugify(t_name)[:55]
                if slug:
                    tag_obj, _ = FileTag.objects.get_or_create(slug=slug, defaults={"name": t_name[:50]})
                    f.tags.add(tag_obj)
                    count += 1
        elif action == "share" and can(request.user, f, FilePermission.SHARE):
            from sharing.services import create_sharing_link
            create_sharing_link(f, request.user, mode="view", hours=24, ip_address=ip)
            count += 1
    registry.invalidate_all_tries()
    messages.success(request, f"Bulk action '{action}' applied to {count} file(s).")
    return redirect("/files/")


@login_required
def file_versions_view(request, file_id: int):
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, file_obj, FilePermission.READ):
        raise PermissionDenied("Access denied.")

    if request.method == "POST":
        if not check_or_log_denied(request, file_obj, FilePermission.EDIT):
            raise PermissionDenied("Edit permission required to upload versions.")
        uf = request.FILES.get("file")
        comment = request.POST.get("comment", "")
        if uf:
            ver, err = upload_new_version(file_obj, request.user, uf, comment=comment, ip_address=get_client_ip(request))
            if err:
                messages.error(request, err)
            else:
                messages.success(request, f"Uploaded version v{ver.version_number}.")
        return redirect(f"/files/{file_id}/versions/")

    ll, versions = get_version_linked_list(file_obj)
    v1_id = request.GET.get("v1")
    v2_id = request.GET.get("v2")
    compare_data = None
    if v1_id and v2_id:
        v1 = FileVersion.objects.filter(file=file_obj, id=v1_id).select_related("uploaded_by").first()
        v2 = FileVersion.objects.filter(file=file_obj, id=v2_id).select_related("uploaded_by").first()
        if v1 and v2:
            compare_data = {
                "v1": v1,
                "v2": v2,
                "size_delta": v1.size_bytes - v2.size_bytes,
                "hash_equal": v1.sha256_hash == v2.sha256_hash,
            }

    ds_inspector = build_ds_inspector(
        structure="Singly Linked List",
        feature="File Version Control Chain (Head = Latest)",
        time_complexity="O(1) prepend new head | O(k) traverse history",
        space_complexity="O(V) version nodes",
        last_operation=f"Traversed {len(versions)} version nodes for '{file_obj.original_name}'",
        steps=ll.trace[:8],
        state_obj=ll.snapshot(),
        lab_url="/lab/singly-linked-list/",
    )
    return render(request, "files/versions.html", {
        "file": file_obj,
        "versions": versions,
        "compare_data": compare_data,
        "can_edit": can(request.user, file_obj, FilePermission.EDIT),
        "ds_inspector": ds_inspector,
    })


@login_required
@require_POST
def file_version_restore_view(request, file_id: int, version_id: int):
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, file_obj, FilePermission.EDIT):
        raise PermissionDenied("Edit permission required.")
    version_obj = get_object_or_404(FileVersion, id=version_id, file=file_obj)
    new_ver, err = restore_file_version(file_obj, version_obj, request.user, ip_address=get_client_ip(request))
    if err:
        messages.error(request, err)
    else:
        messages.success(request, f"Restored v{version_obj.version_number} as new head v{new_ver.version_number}.")
    return redirect(f"/files/{file_id}/versions/")


@login_required
@require_POST
def file_lock_action_view(request, file_id: int):
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    action = request.POST.get("action")
    ip = get_client_ip(request)
    if action == "acquire":
        if not check_or_log_denied(request, file_obj, FilePermission.EDIT):
            raise PermissionDenied("Edit permission required to lock.")
        ok, msg, _ = acquire_file_lock(file_obj, request.user, reason=request.POST.get("reason", "Editing"))
        messages.success(request, msg) if ok else messages.error(request, msg)
    elif action == "release":
        ok, msg = release_file_lock(file_obj, request.user, force=False)
        messages.success(request, msg) if ok else messages.error(request, msg)
    elif action == "force_unlock":
        if not request.user.is_admin_role:
            raise PermissionDenied("Only Administrators can force-unlock.")
        ok, msg = release_file_lock(file_obj, request.user, force=True)
        log_activity(request.user, "force_unlock", file=file_obj, target_id=file_obj.id, ip_address=ip)
        messages.warning(request, "Admin force-unlock executed and audit-logged.")
    return redirect(f"/files/{file_id}/")


@login_required
@require_POST
def file_comment_create_view(request, file_id: int):
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, file_obj, FilePermission.READ):
        raise PermissionDenied("Access denied.")
    content = request.POST.get("content", "").strip()
    if content:
        FileComment.objects.create(file=file_obj, author=request.user, content=content[:2000])
        log_activity(request.user, "comment_added", file=file_obj, target_id=file_obj.id, ip_address=get_client_ip(request))
        messages.success(request, "Comment posted.")
    return redirect(f"/files/{file_id}/")


@login_required
@require_POST
def file_dependency_add_view(request, file_id: int):
    source_file = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, source_file, FilePermission.EDIT):
        raise PermissionDenied("Edit permission required.")
    target_id = request.POST.get("target_file_id")
    link_type = request.POST.get("link_type", FileLink.DEPENDS_ON)
    target_file = get_object_or_404(File, id=target_id, is_deleted=False)
    if not can(request.user, target_file, FilePermission.READ):
        raise PermissionDenied("You cannot link to an inaccessible file.")
    ok, msg = check_dependency_cycle_and_add(source_file, target_file, link_type, request.user)
    messages.success(request, msg) if ok else messages.error(request, msg)
    return redirect(f"/files/{file_id}/")


@login_required
@require_POST
def file_dependency_remove_view(request, file_id: int, link_id: int):
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, file_obj, FilePermission.EDIT):
        raise PermissionDenied("Edit permission required.")
    FileLink.objects.filter(id=link_id, source_file=file_obj).delete()
    messages.info(request, "Dependency removed.")
    return redirect(f"/files/{file_id}/")


@login_required
def recycle_bin_view(request):
    if request.user.role == UserRole.GUEST:
        raise PermissionDenied("Guests do not have a recycle bin.")
    st, deleted_records = get_recycle_bin_stack(request.user)
    undo_available = OperationLog.objects.filter(user=request.user, is_undone=False).exists()
    redo_available = OperationLog.objects.filter(user=request.user, is_undone=True).exists()
    ds_inspector = build_ds_inspector(
        structure="Stack (LIFO)",
        feature="Recycle Bin & Operation Undo/Redo",
        time_complexity="O(1) push / pop / peek",
        space_complexity="O(N) deleted items",
        last_operation=f"Stack holds {len(st)} deleted file(s); top = {st.peek()['name'] if st.peek() else 'empty'}",
        steps=st.trace[:8],
        state_obj=st.snapshot(),
        lab_url="/lab/stack/",
    )
    return render(request, "files/recycle_bin.html", {
        "deleted_records": deleted_records,
        "undo_available": undo_available,
        "redo_available": redo_available,
        "ds_inspector": ds_inspector,
    })


@login_required
@require_POST
def recycle_restore_view(request, deleted_id: int):
    rec = get_object_or_404(DeletedFile, id=deleted_id)
    if not request.user.is_admin_role and rec.file.owner_id != request.user.id:
        raise PermissionDenied("Access denied.")
    restore_deleted_file(rec, request.user, ip_address=get_client_ip(request))
    messages.success(request, "File restored from Recycle Bin.")
    return redirect("/files/recycle-bin/")


@login_required
@require_POST
def recycle_permanent_delete_view(request, deleted_id: int):
    rec = get_object_or_404(DeletedFile, id=deleted_id)
    if not request.user.is_admin_role and rec.file.owner_id != request.user.id:
        raise PermissionDenied("Access denied.")
    permanently_delete_file(rec, request.user, ip_address=get_client_ip(request))
    messages.warning(request, "File permanently deleted.")
    return redirect("/files/recycle-bin/")


@login_required
@require_POST
def undo_view(request):
    ok, msg = undo_last_operation(request.user, ip_address=get_client_ip(request))
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"ok": ok, "message": msg})
    messages.info(request, msg)
    return redirect(request.META.get("HTTP_REFERER", "/files/recycle-bin/"))


@login_required
@require_POST
def redo_view(request):
    ok, msg = redo_last_operation(request.user, ip_address=get_client_ip(request))
    messages.info(request, msg)
    return redirect(request.META.get("HTTP_REFERER", "/files/recycle-bin/"))


@login_required
def duplicates_view(request):
    if request.user.role == UserRole.GUEST:
        raise PermissionDenied("Access denied.")
    # Build visible-only SHA-256 HashMap groups (no cross-user private leak)
    visible_files = get_accessible_files(request.user).select_related("owner", "category")
    groups_map = {}
    for f in visible_files:
        groups_map.setdefault(f.sha256_hash, []).append(f)
    duplicate_groups = [
        {"hash": h, "files": flist, "wasted_bytes": sum(x.size_bytes for x in flist[1:])}
        for h, flist in groups_map.items()
        if len(flist) > 1
    ]
    ds_inspector = build_ds_inspector(
        structure="HashMap (SHA-256 -> File IDs) + Bloom Filter",
        feature="Chunked SHA-256 Duplicate Detection (Zero-Leak Scope)",
        time_complexity="O(1) average hash lookup",
        space_complexity="O(N) unique hashes",
        last_operation=f"Scanned {len(visible_files)} authorized files; found {len(duplicate_groups)} duplicate group(s)",
        steps=registry.sha256_map.trace[-8:],
        state_obj={
            "hashmap_size": len(registry.sha256_map),
            "collisions": registry.sha256_map.collision_count,
            "load_factor": round(registry.sha256_map.load_factor, 3),
            "bloom_filter": registry.sha256_bloom.snapshot(),
        },
        lab_url="/lab/hashmap/",
    )
    return render(request, "files/duplicates.html", {
        "duplicate_groups": duplicate_groups,
        "ds_inspector": ds_inspector,
    })


@login_required
def recent_files_view(request):
    if request.user.role == UserRole.GUEST:
        raise PermissionDenied("Access denied.")
    dll = registry.get_recent_dll(request.user.id)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "next":
            dll.move_next()
        elif action == "prev":
            dll.move_prev()
        elif action == "remove":
            fid = int(request.POST.get("file_id", 0))
            dll.remove(lambda item: isinstance(item, dict) and item.get("id") == fid)
        elif action == "clear":
            dll.clear()
        return redirect("/files/recent/")

    ds_inspector = build_ds_inspector(
        structure="Doubly Linked List",
        feature="Recently Opened & Downloaded Files with Prev/Next Cursor",
        time_complexity="O(1) prepend / cursor move / delete node",
        space_complexity="O(K) capped list (K=15)",
        last_operation=f"Cursor at: {dll.cursor.value['name'] if dll.cursor else 'empty'}",
        steps=dll.trace[-8:],
        state_obj=dll.snapshot(),
        lab_url="/lab/doubly-linked-list/",
    )
    return render(request, "files/recent.html", {
        "recent_items": dll.to_list(),
        "cursor_item": dll.cursor.value if dll.cursor else None,
        "ds_inspector": ds_inspector,
    })


@login_required
def archive_view(request):
    if request.user.role == UserRole.GUEST:
        raise PermissionDenied("Access denied.")
    days = int(request.GET.get("days", SystemSetting.get_value("archive_inactive_days", 30)))
    cutoff = now() - timedelta(days=days)
    base_qs = get_accessible_files(request.user)
    suggestions = base_qs.filter(is_archived=False).filter(
        Q(last_accessed_at__lt=cutoff) | Q(last_accessed_at__isnull=True, created_at__lt=cutoff)
    ).select_related("owner", "category")
    archived = ArchivedFile.objects.filter(
        file__is_archived=True, file__is_deleted=False
    ).select_related("file", "archived_by")
    if not request.user.is_admin_role:
        archived = archived.filter(file__owner=request.user)

    ds_inspector = build_ds_inspector(
        structure="Min-Heap (Access Age Ordering)",
        feature="Inactive File Archive Suggestions",
        time_complexity="O(n log n) age scan",
        space_complexity="O(n) candidate list",
        last_operation=f"Evaluated files inactive >= {days} days: {suggestions.count()} suggestion(s)",
        state_obj={"cutoff": cutoff.isoformat(), "suggestions": suggestions.count(), "archived": archived.count()},
        lab_url="/lab/min-heap/",
    )
    return render(request, "files/archive.html", {
        "days": days,
        "suggestions": suggestions,
        "archived_records": archived,
        "ds_inspector": ds_inspector,
    })


@login_required
@require_POST
def archive_action_view(request, file_id: int):
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not check_or_log_denied(request, file_obj, FilePermission.MANAGE):
        raise PermissionDenied("Only owner or admin can archive/restore.")
    action = request.POST.get("action")
    ip = get_client_ip(request)
    if action == "archive":
        ok, msg = archive_file(file_obj, request.user, reason=request.POST.get("reason", "Inactive archive"), ip_address=ip)
    else:
        ok, msg = restore_archived_file(file_obj, request.user, ip_address=ip)
    messages.success(request, msg) if ok else messages.error(request, msg)
    return redirect("/files/archive/")


@login_required
@require_GET
def api_search_autocomplete(request):
    q = request.GET.get("q", "").strip()
    if not q:
        return JsonResponse({"matches": [], "suggestions": []})
    trie = registry.get_user_trie(request.user)
    raw_matches = trie.autocomplete(q, limit=15)
    seen_ids = set()
    matches = []
    for entry in raw_matches:
        for item in entry.get("items", []):
            fid = item.get("id")
            if fid and fid not in seen_ids:
                seen_ids.add(fid)
                matches.append({
                    "id": fid,
                    "name": item.get("name"),
                    "match_type": item.get("match_type", "Trie"),
                    "matched_token": entry["word"],
                })
    suggestions = [] if matches else trie.nearest_suggestions(q, limit=5)
    return JsonResponse({
        "matches": matches[:10],
        "suggestions": suggestions,
        "trace": trie.trace[-5:],
    })
