import json
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_POST

from access_control.models import AccessRequest, FilePermission, GroupMembership, UserGroup
from access_control.services import can, can_approve_request, check_or_log_denied, get_accessible_files, invalidate_permission_cache
from accounts.models import CustomUser, UserRole
from core.clock import now
from core.services import build_ds_inspector, check_rate_limit, get_client_ip, log_activity
from data_structures.graph import Graph
from data_structures.heap import PriorityQueue
from data_structures.registry import registry
from file_manager.models import File
from notifications.models import Notification
from notifications.services import create_notification, notify_admins
from security_monitor.services import record_request_burst


def _sync_request_pq() -> PriorityQueue:
    pq = PriorityQueue()
    pending = AccessRequest.objects.filter(
        status=AccessRequest.STATUS_PENDING
    ).select_related("file", "requester").order_by("priority", "created_at", "id")
    for req in pending:
        pq.enqueue(
            req.priority,
            req.id,
            label=f"#{req.id} [{req.priority_label()}] {req.requester.username} -> {req.file.original_name}",
        )
    with registry._lock:
        registry.request_pq = pq
    return pq


@login_required
def access_requests_view(request):
    if request.method == "POST":
        if request.user.role == UserRole.GUEST:
            raise PermissionDenied("Guests cannot submit access requests.")
        ip = get_client_ip(request)
        allowed, _, retry = check_rate_limit(f"access_req:{request.user.id}", max_requests=15, window_seconds=300)
        if not allowed:
            messages.error(request, f"Rate limit reached. Retry in {retry}s.")
            return redirect("/access/requests/")

        file_id = request.POST.get("file_id")
        file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
        perm = request.POST.get("requested_permission", FilePermission.READ)
        priority = int(request.POST.get("priority", AccessRequest.PRIORITY_MEDIUM))
        justification = request.POST.get("justification", "").strip()
        if not justification:
            messages.error(request, "Justification is required.")
            return redirect("/access/requests/")

        is_emergency = priority == AccessRequest.PRIORITY_CRITICAL
        if is_emergency and request.user.role == UserRole.GUEST:
            raise PermissionDenied("Unauthorized role for Critical request.")

        req = AccessRequest.objects.create(
            file=file_obj,
            requester=request.user,
            requested_permission=perm,
            priority=priority,
            justification=justification[:1000],
            is_emergency_flagged=is_emergency,
        )
        _sync_request_pq()
        record_request_burst(request.user, ip_address=ip)
        log_activity(
            request.user,
            "access_request_submitted",
            file=file_obj,
            target_id=req.id,
            details={"priority": req.priority_label(), "emergency": is_emergency},
            ip_address=ip,
        )
        if is_emergency:
            notify_admins(
                Notification.TYPE_REQUEST,
                f"CRITICAL Access Request: {file_obj.original_name}",
                f"{request.user.username} requested emergency {perm} access: {justification[:120]}",
                link_url="/access/requests/",
            )
        create_notification(
            file_obj.owner,
            Notification.TYPE_REQUEST,
            f"Access Request ({req.priority_label()}): {file_obj.original_name}",
            f"{request.user.username} requested {perm} access.",
            link_url="/access/requests/",
        )
        messages.success(request, f"Access request #{req.id} submitted with {req.priority_label()} priority.")
        return redirect("/access/requests/")

    pq = _sync_request_pq()
    pending_all = list(
        AccessRequest.objects.filter(status=AccessRequest.STATUS_PENDING)
        .select_related("file", "requester")
        .order_by("priority", "created_at", "id")
    )
    approvable_pending = [r for r in pending_all if can_approve_request(request.user, r)]
    next_request = approvable_pending[0] if approvable_pending else None

    my_requests = AccessRequest.objects.filter(requester=request.user).select_related("file", "reviewed_by").order_by("-created_at")[:30]
    history_requests = (
        AccessRequest.objects.exclude(status=AccessRequest.STATUS_PENDING)
        .select_related("file", "requester", "reviewed_by")
        .order_by("-reviewed_at")[:40]
        if request.user.is_admin_role or request.user.role == UserRole.MANAGER
        else my_requests
    )

    # All non-deleted files can be listed by name+owner for access request dropdown
    requestable_files = File.objects.filter(is_deleted=False).select_related("owner").order_by("original_name")[:100]

    ds_inspector = build_ds_inspector(
        structure="Binary Heap Priority Queue",
        feature="Priority-Based Access Requests (Critical -> High -> Medium -> Low, FIFO tie-break)",
        time_complexity="O(log n) enqueue / extract-min | O(1) peek next request",
        space_complexity="O(n) pending requests",
        last_operation=f"Heap holds {len(pq)} pending request(s); next = {next_request or 'none'}",
        steps=pq.trace[-8:],
        state_obj=pq.snapshot(),
        lab_url="/lab/priority-queue/",
    )

    return render(request, "access/requests.html", {
        "next_request": next_request,
        "approvable_pending": approvable_pending,
        "my_requests": my_requests,
        "history_requests": history_requests,
        "requestable_files": requestable_files,
        "priority_choices": AccessRequest.PRIORITY_CHOICES,
        "permission_choices": FilePermission.PERMISSION_CHOICES,
        "pq_snapshot_json": json.dumps(pq.snapshot()),
        "ds_inspector": ds_inspector,
    })


@login_required
@require_POST
def access_request_decide_view(request, req_id: int):
    req = get_object_or_404(AccessRequest, id=req_id)
    if not can_approve_request(request.user, req):
        raise PermissionDenied("You are not authorized to approve or reject this request.")
    if req.status != AccessRequest.STATUS_PENDING:
        messages.warning(request, "This request has already been processed.")
        return redirect("/access/requests/")

    decision = request.POST.get("decision")
    comment = request.POST.get("review_comment", "").strip()
    expires_hours = request.POST.get("expires_hours", "").strip()
    ip = get_client_ip(request)

    if decision == "approve":
        req.status = AccessRequest.STATUS_APPROVED
        expires_at = None
        if expires_hours.isdigit() and int(expires_hours) > 0:
            expires_at = now() + timedelta(hours=int(expires_hours))
            req.granted_expires_at = expires_at
        FilePermission.objects.create(
            file=req.file,
            user=req.requester,
            permission=req.requested_permission,
            granted_by=request.user,
            expires_at=expires_at,
        )
        invalidate_permission_cache()
        create_notification(
            req.requester,
            Notification.TYPE_REQUEST,
            f"Access Approved: {req.file.original_name}",
            f"Your {req.priority_label()} request for '{req.requested_permission}' was approved by {request.user.username}.",
            link_url=f"/files/{req.file_id}/",
        )
        log_activity(request.user, "request_approved", file=req.file, target_id=req.id, details={"requester": req.requester.username}, ip_address=ip)
        messages.success(request, f"Approved request #{req.id} and granted {req.requested_permission} to {req.requester.username}.")
    elif decision == "reject":
        req.status = AccessRequest.STATUS_REJECTED
        create_notification(
            req.requester,
            Notification.TYPE_REQUEST,
            f"Access Rejected: {req.file.original_name}",
            f"Your request was rejected by {request.user.username}. {comment}",
            link_url="/access/requests/",
        )
        log_activity(request.user, "request_rejected", file=req.file, target_id=req.id, details={"requester": req.requester.username}, ip_address=ip)
        messages.info(request, f"Rejected request #{req.id}.")
    else:
        messages.error(request, "Invalid decision.")
        return redirect("/access/requests/")

    req.reviewed_by = request.user
    req.review_comment = comment
    req.reviewed_at = now()
    req.save()
    _sync_request_pq()
    return redirect("/access/requests/")


@login_required
def file_permissions_view(request, file_id: int):
    file_obj = get_object_or_404(File, id=file_id, is_deleted=False)
    if not (request.user.is_admin_role or file_obj.owner_id == request.user.id or can(request.user, file_obj, FilePermission.MANAGE)):
        check_or_log_denied(request, file_obj, FilePermission.MANAGE)
        raise PermissionDenied("Manage permission required.")

    if request.method == "POST":
        target_type = request.POST.get("target_type")
        permission = request.POST.get("permission", FilePermission.READ)
        hours_raw = request.POST.get("expires_hours", "").strip()
        expires_at = (now() + timedelta(hours=int(hours_raw))) if (hours_raw.isdigit() and int(hours_raw) > 0) else None

        kwargs = {"file": file_obj, "permission": permission, "granted_by": request.user, "expires_at": expires_at}
        if target_type == "user":
            u = get_object_or_404(CustomUser, id=request.POST.get("user_id"))
            kwargs["user"] = u
        elif target_type == "group":
            g = get_object_or_404(UserGroup, id=request.POST.get("group_id"))
            kwargs["group"] = g
        elif target_type == "role":
            role_name = request.POST.get("role_name")
            kwargs["role_name"] = role_name
        else:
            messages.error(request, "Select a valid target.")
            return redirect(f"/access/permissions/{file_id}/")

        perm_obj = FilePermission.objects.create(**kwargs)
        invalidate_permission_cache()
        if perm_obj.user:
            create_notification(
                perm_obj.user,
                Notification.TYPE_PERMISSION,
                f"Permission Granted: {file_obj.original_name}",
                f"You were granted '{permission}' access by {request.user.username}.",
                link_url=f"/files/{file_obj.id}/",
            )
        log_activity(request.user, "permission_granted", file=file_obj, target_id=perm_obj.id, details={"permission": permission, "target": perm_obj.target_label()}, ip_address=get_client_ip(request))
        messages.success(request, f"Granted {permission} to {perm_obj.target_label()}.")
        return redirect(f"/access/permissions/{file_id}/")

    grants = file_obj.permissions.select_related("user", "group", "granted_by").order_by("-created_at")
    users = CustomUser.objects.filter(status=CustomUser.STATUS_ACTIVE).order_by("username")
    groups = UserGroup.objects.all()

    ds_inspector = build_ds_inspector(
        structure="LRU Cache (Effective Permission Resolver)",
        feature="User / Group / Role Temporary Permission Grants",
        time_complexity="O(1) cached resolution | O(G) grant evaluation on miss",
        space_complexity="O(C) LRU cache entries",
        last_operation=f"Managing {grants.count()} grant(s) for '{file_obj.original_name}'",
        state_obj=registry.permission_cache.snapshot(),
        lab_url="/lab/hashmap/",
    )
    return render(request, "access/permissions.html", {
        "file": file_obj,
        "grants": grants,
        "users": users,
        "groups": groups,
        "role_choices": UserRole.ROLE_CHOICES,
        "permission_choices": FilePermission.PERMISSION_CHOICES,
        "ds_inspector": ds_inspector,
    })


@login_required
@require_POST
def permission_revoke_view(request, perm_id: int):
    perm = get_object_or_404(FilePermission, id=perm_id)
    file_obj = perm.file
    if not (request.user.is_admin_role or file_obj.owner_id == request.user.id or can(request.user, file_obj, FilePermission.MANAGE)):
        raise PermissionDenied("Manage permission required.")
    perm.is_revoked = True
    perm.save(update_fields=["is_revoked"])
    invalidate_permission_cache()
    log_activity(request.user, "permission_revoked", file=file_obj, target_id=perm.id, details={"target": perm.target_label()}, ip_address=get_client_ip(request))
    messages.warning(request, "Permission grant revoked.")
    return redirect(f"/access/permissions/{file_obj.id}/")


@login_required
def groups_view(request):
    if request.user.role == UserRole.GUEST:
        raise PermissionDenied("Guests cannot manage groups.")
    if request.method == "POST":
        if not (request.user.is_admin_role or request.user.role == UserRole.MANAGER):
            raise PermissionDenied("Only Administrators or Managers can create groups.")
        name = request.POST.get("name", "").strip()
        desc = request.POST.get("description", "").strip()
        if name:
            grp, created = UserGroup.objects.get_or_create(name=name[:100], defaults={"description": desc, "created_by": request.user})
            if created:
                GroupMembership.objects.get_or_create(group=grp, user=request.user, defaults={"role_in_group": GroupMembership.LEAD})
                messages.success(request, f"Group '{grp.name}' created.")
            else:
                messages.info(request, "Group with that name already exists.")
        return redirect("/access/groups/")

    groups = UserGroup.objects.prefetch_related("memberships__user", "file_permissions__file").order_by("name")
    return render(request, "access/groups.html", {
        "groups": groups,
        "can_create": request.user.is_admin_role or request.user.role == UserRole.MANAGER,
    })


@login_required
def group_detail_view(request, group_id: int):
    if request.user.role == UserRole.GUEST:
        raise PermissionDenied("Guests cannot access groups.")
    group = get_object_or_404(UserGroup, id=group_id)
    can_manage = request.user.is_admin_role or group.created_by_id == request.user.id
    if request.method == "POST":
        if not can_manage:
            raise PermissionDenied("You cannot edit this group's membership.")
        action = request.POST.get("action")
        if action == "add_member":
            u = get_object_or_404(CustomUser, id=request.POST.get("user_id"))
            GroupMembership.objects.get_or_create(group=group, user=u)
            invalidate_permission_cache()
            messages.success(request, f"Added {u.username} to {group.name}.")
        elif action == "remove_member":
            u = get_object_or_404(CustomUser, id=request.POST.get("user_id"))
            GroupMembership.objects.filter(group=group, user=u).delete()
            invalidate_permission_cache()
            messages.info(request, f"Removed {u.username} from {group.name}.")
        return redirect(f"/access/groups/{group.id}/")

    memberships = group.memberships.select_related("user")
    shared_perms = group.file_permissions.filter(is_revoked=False).select_related("file")
    all_users = CustomUser.objects.filter(status=CustomUser.STATUS_ACTIVE).order_by("username")
    return render(request, "access/group_detail.html", {
        "group": group,
        "memberships": memberships,
        "shared_perms": shared_perms,
        "all_users": all_users,
        "can_manage": can_manage,
    })


def _build_access_graph(user, scope: str = "mine", focus_file_id: str = "", focus_user_id: str = "") -> Graph:
    g = Graph(directed=True)
    current_time = now()
    if user.is_admin_role and scope == "all":
        files = list(File.objects.filter(is_deleted=False).select_related("owner", "folder"))
    else:
        files = list(get_accessible_files(user).select_related("owner", "folder"))

    if focus_file_id.isdigit():
        files = [f for f in files if f.id == int(focus_file_id)]

    file_ids = {f.id for f in files}
    for f in files:
        fn_id = f"file:{f.id}"
        un_id = f"user:{f.owner_id}"
        g.add_node(fn_id, label=f.original_name, kind="file", db_id=f.id)
        g.add_node(un_id, label=f.owner.username, kind="user", db_id=f.owner_id)
        g.add_edge(un_id, fn_id, label="owns")
        if f.folder:
            fld_id = f"folder:{f.folder_id}"
            g.add_node(fld_id, label=f.folder.name, kind="folder", db_id=f.folder_id)
            g.add_edge(fld_id, fn_id, label="contains")

    perms = FilePermission.objects.filter(
        file_id__in=file_ids, is_revoked=False
    ).select_related("user", "group", "file")
    for p in perms:
        if p.expires_at and p.expires_at <= current_time:
            continue
        fn_id = f"file:{p.file_id}"
        if p.user:
            un_id = f"user:{p.user_id}"
            g.add_node(un_id, label=p.user.username, kind="user", db_id=p.user_id)
            g.add_edge(un_id, fn_id, label=f"shared:{p.permission}")
        elif p.group:
            gn_id = f"group:{p.group_id}"
            g.add_node(gn_id, label=p.group.name, kind="group", db_id=p.group_id)
            g.add_edge(gn_id, fn_id, label=f"shared:{p.permission}")
            for gm in p.group.memberships.select_related("user"):
                un_id = f"user:{gm.user_id}"
                g.add_node(un_id, label=gm.user.username, kind="user", db_id=gm.user_id)
                g.add_edge(un_id, gn_id, label="member_of")

    if focus_user_id.isdigit():
        start_id = f"user:{focus_user_id}"
        if start_id in g.nodes:
            reach = set(g.bfs(start_id))
            for nid in list(g.nodes.keys()):
                if nid not in reach:
                    g.remove_node(nid)
    return g


@login_required
def access_graph_view(request):
    if request.user.role == UserRole.GUEST:
        raise PermissionDenied("Guests cannot access the relationship graph.")
    scope = request.GET.get("scope", "all" if request.user.is_admin_role else "mine")
    focus_file = request.GET.get("file_id", "")
    focus_user = request.GET.get("user_id", "")
    g = _build_access_graph(request.user, scope=scope, focus_file_id=focus_file, focus_user_id=focus_user)

    files = get_accessible_files(request.user).order_by("original_name")[:60]
    users = CustomUser.objects.filter(status=CustomUser.STATUS_ACTIVE).order_by("username")[:40]
    components = g.connected_components()

    ds_inspector = build_ds_inspector(
        structure="Adjacency List Graph (BFS + DFS + Shortest Path)",
        feature="User-Group-File Access Relationship Graph",
        time_complexity="O(V + E) BFS / DFS / Shortest Path / Connected Components",
        space_complexity="O(V + E) adjacency list",
        last_operation=f"Built graph with {len(g.nodes)} nodes, {len(g.to_dict()['edges'])} edges, {len(components)} component(s)",
        steps=g.trace[-8:],
        state_obj={"nodes": len(g.nodes), "edges": len(g.to_dict()["edges"]), "components": len(components)},
        lab_url="/lab/graph/",
    )
    return render(request, "access/graph.html", {
        "graph_json": json.dumps(g.to_dict()),
        "files": files,
        "users": users,
        "scope": scope,
        "components_count": len(components),
        "ds_inspector": ds_inspector,
    })


@login_required
@require_GET
def api_graph_analyze(request):
    if request.user.role == UserRole.GUEST:
        return JsonResponse({"error": "Forbidden"}, status=403)
    mode = request.GET.get("mode", "bfs")
    start = request.GET.get("start", "")
    target = request.GET.get("target", "")
    scope = request.GET.get("scope", "all" if request.user.is_admin_role else "mine")
    g = _build_access_graph(request.user, scope=scope)

    if mode == "bfs":
        order = g.bfs(start)
        return JsonResponse({"order": order, "trace": g.trace})
    if mode == "dfs":
        order = g.dfs(start)
        return JsonResponse({"order": order, "trace": g.trace})
    if mode == "shortest":
        path = g.shortest_path(start, target)
        return JsonResponse({"path": path, "trace": g.trace})
    if mode == "who_can_reach":
        # Reverse graph BFS from file node
        rev = Graph(directed=True)
        for nid, attrs in g.nodes.items():
            rev.add_node(nid, **attrs)
        for u, edges in g.adj.items():
            for e in edges:
                rev.add_edge(e["to"], u, label=e["label"])
        order = rev.bfs(start)
        users_reaching = [g.nodes[n]["label"] for n in order if n.startswith("user:") and n in g.nodes]
        return JsonResponse({"order": order, "users": users_reaching, "trace": rev.trace})
    if mode == "orphans":
        # Files with only owner or isolated single-file components
        comps = g.connected_components()
        return JsonResponse({"components": comps})
    return JsonResponse({"error": "Unknown mode"}, status=400)
