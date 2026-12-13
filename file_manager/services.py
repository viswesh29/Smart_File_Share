import hashlib
import os
import re
import shutil
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from django.conf import settings
from django.db import transaction
from django.utils.text import slugify

from access_control.services import can, get_accessible_files
from core.clock import now
from core.services import log_activity
from data_structures.graph import Graph
from data_structures.linked_list import SinglyLinkedList
from data_structures.registry import EXTENSION_CATEGORY_MAP, registry
from data_structures.stack import Stack
from file_manager.keywords import extract_text_from_file, extract_tfidf_keywords, validate_magic_bytes
from file_manager.models import (
    ArchivedFile,
    DeletedFile,
    File,
    FileCategory,
    FileLink,
    FileLock,
    FileTag,
    FileVersion,
    Folder,
    OperationLog,
)


def sanitize_filename(raw_name: str) -> str:
    name = os.path.basename(raw_name or "untitled.txt")
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip()
    return name[:240] or "untitled.txt"


def ensure_default_categories() -> Dict[str, FileCategory]:
    palette = {
        "Documents": ("fa-file-lines", "#2563eb"),
        "Spreadsheets": ("fa-file-excel", "#16a34a"),
        "Presentations": ("fa-file-powerpoint", "#ea580c"),
        "Images": ("fa-file-image", "#9333ea"),
        "Archives": ("fa-file-zipper", "#64748b"),
        "Text & Data": ("fa-file-code", "#0284c7"),
        "Other": ("fa-file", "#475569"),
    }
    out = {}
    for name, (icon, color) in palette.items():
        cat, _ = FileCategory.objects.get_or_create(
            slug=slugify(name),
            defaults={"name": name, "icon": icon, "color": color},
        )
        out[name] = cat
    return out


def compute_sha256_uploaded(uploaded_file) -> str:
    hasher = hashlib.sha256()
    for chunk in uploaded_file.chunks(chunk_size=65536):
        hasher.update(chunk)
    uploaded_file.seek(0)
    return hasher.hexdigest()


def compute_sha256_path(file_path: Path) -> str:
    hasher = hashlib.sha256()
    with open(file_path, "rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def get_visible_duplicates(user, sha256_hash: str) -> List[File]:
    """
    Security no-leak rule: only return duplicate files that `user` is authorized to read.
    Never reveal private files owned by other users.
    """
    candidate_ids = registry.sha256_map.get(sha256_hash) or []
    if not candidate_ids:
        qs = File.objects.filter(sha256_hash=sha256_hash, is_deleted=False)
    else:
        qs = File.objects.filter(id__in=candidate_ids, is_deleted=False)
    return [f for f in qs.select_related("owner", "category") if can(user, f, "read")]


def validate_upload(uploaded_file, user) -> Tuple[bool, str, str, str]:
    """Returns (ok, error_message, ext, mime_type)."""
    safe_name = sanitize_filename(uploaded_file.name)
    ext = Path(safe_name).suffix.lower().lstrip(".")
    if ext not in settings.ALLOWED_UPLOAD_EXTENSIONS:
        return False, f"File extension '.{ext}' is not allowed.", ext, ""
    if uploaded_file.size > settings.MAX_UPLOAD_SIZE_BYTES:
        mb = settings.MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)
        return False, f"File exceeds the maximum allowed size of {mb} MB.", ext, ""

    # Check user storage quota
    used_bytes = sum(
        File.objects.filter(owner=user, is_deleted=False).values_list("size_bytes", flat=True)
    )
    if used_bytes + uploaded_file.size > user.storage_quota_bytes:
        return False, "Upload would exceed your allocated storage quota.", ext, ""

    header = uploaded_file.read(2048)
    uploaded_file.seek(0)
    magic_ok, mime_type = validate_magic_bytes(ext, header)
    if not magic_ok:
        return False, f"File signature does not match '.{ext}' format.", ext, mime_type
    return True, "", ext, mime_type


@transaction.atomic
def handle_file_upload(
    user,
    uploaded_file,
    folder: Optional[Folder] = None,
    category_id: Optional[int] = None,
    raw_tags: str = "",
    link_existing: bool = False,
    ip_address: str = "",
) -> Tuple[Optional[File], List[File], Optional[str]]:
    """
    Validate, hash, deduplicate, categorize, extract keywords, and persist an uploaded file.
    Returns (created_file, visible_duplicates, error_message).
    """
    ok, err, ext, mime_type = validate_upload(uploaded_file, user)
    if not ok:
        return None, [], err

    safe_name = sanitize_filename(uploaded_file.name)
    sha256 = compute_sha256_uploaded(uploaded_file)

    # Check visible duplicates strictly using authorized scope
    visible_dups = get_visible_duplicates(user, sha256)

    # Check if an existing blob already exists on disk (internal storage dedup)
    existing_blob = File.objects.filter(sha256_hash=sha256, is_deleted=False).first()
    is_dedup_ref = False
    if existing_blob and Path(existing_blob.storage_path).exists() and (link_existing or not visible_dups):
        # Share underlying blob internally without leaking existence across users
        stored_name = existing_blob.stored_name
        storage_path = existing_blob.storage_path
        is_dedup_ref = True
    else:
        stored_name = f"{uuid.uuid4().hex}.{ext}"
        dest = settings.PRIVATE_UPLOADS_DIR / stored_name
        with open(dest, "wb") as fh:
            for chunk in uploaded_file.chunks(chunk_size=65536):
                fh.write(chunk)
        storage_path = str(dest)

    categories = ensure_default_categories()
    if category_id:
        category = FileCategory.objects.filter(id=category_id).first()
    else:
        cat_name = registry.extension_map.get(ext) or EXTENSION_CATEGORY_MAP.get(ext, "Other")
        category = categories.get(cat_name) or categories.get("Other")

    # Extract TF-IDF keywords from content
    extracted_text = extract_text_from_file(storage_path, ext)
    corpus_texts = list(
        File.objects.filter(is_deleted=False).exclude(extracted_keywords="").values_list("extracted_keywords", flat=True)[:50]
    )
    keywords = extract_tfidf_keywords(f"{Path(safe_name).stem} {extracted_text}", corpus_texts, top_k=8)

    file_obj = File.objects.create(
        original_name=safe_name,
        stored_name=stored_name,
        storage_path=storage_path,
        extension=ext,
        mime_type=mime_type,
        size_bytes=uploaded_file.size,
        sha256_hash=sha256,
        is_dedup_reference=is_dedup_ref,
        owner=user,
        folder=folder,
        category=category,
        extracted_keywords=" ".join(keywords),
        current_version_number=1,
        last_accessed_at=now(),
    )

    # Create head FileVersion (v1)
    FileVersion.objects.create(
        file=file_obj,
        version_number=1,
        stored_name=stored_name,
        storage_path=storage_path,
        size_bytes=uploaded_file.size,
        sha256_hash=sha256,
        uploaded_by=user,
        comment="Initial upload",
        previous_version=None,
    )

    # Tags (auto-suggest top 2 keywords if none supplied)
    tag_names = [t.strip().lower() for t in raw_tags.split(",") if t.strip()]
    if not tag_names:
        tag_names = keywords[:2]
    for t_name in tag_names[:10]:
        slug = slugify(t_name)[:55]
        if not slug:
            continue
        tag_obj, _ = FileTag.objects.get_or_create(slug=slug, defaults={"name": t_name[:50]})
        file_obj.tags.add(tag_obj)
        registry.tag_trie.insert(tag_obj.name, {"id": tag_obj.id, "name": tag_obj.name})

    # Sync HashMap, BloomFilter & invalidate Tries
    ids = registry.sha256_map.get(sha256) or []
    ids.append(file_obj.id)
    registry.sha256_map.put(sha256, ids)
    registry.sha256_bloom.add(sha256)
    registry.invalidate_all_tries()

    log_activity(
        user,
        "upload",
        target_type="file",
        target_id=file_obj.id,
        file=file_obj,
        details={"size_bytes": file_obj.size_bytes, "dedup": is_dedup_ref},
        ip_address=ip_address,
    )
    return file_obj, visible_dups, None


def get_active_lock(file_obj: File) -> Optional[FileLock]:
    lock = FileLock.objects.filter(file=file_obj).select_related("locked_by").first()
    if lock is None:
        registry.file_locks_map.delete(file_obj.id)
        return None
    if not lock.is_active():
        lock.delete()
        registry.file_locks_map.delete(file_obj.id)
        return None
    return lock


def acquire_file_lock(file_obj: File, user, reason: str = "Editing", duration_minutes: int = 30) -> Tuple[bool, str, Optional[FileLock]]:
    existing = get_active_lock(file_obj)
    if existing and existing.locked_by_id != user.id:
        return False, f"File is currently locked by {existing.locked_by.username} until {existing.expires_at.strftime('%H:%M UTC')}.", existing
    expires = now() + timedelta(minutes=duration_minutes)
    lock, _ = FileLock.objects.update_or_create(
        file=file_obj,
        defaults={"locked_by": user, "reason": reason[:255], "expires_at": expires, "locked_at": now()},
    )
    registry.file_locks_map.put(
        file_obj.id,
        {
            "file_id": file_obj.id,
            "locked_by_id": user.id,
            "locked_by": user.username,
            "expires_at": expires.isoformat(),
            "reason": lock.reason,
        },
    )
    return True, "Lock acquired.", lock


def release_file_lock(file_obj: File, user, force: bool = False) -> Tuple[bool, str]:
    lock = get_active_lock(file_obj)
    if lock is None:
        return True, "No active lock."
    if lock.locked_by_id != user.id and not (force and user.is_admin_role):
        return False, f"Only {lock.locked_by.username} or an Administrator can release this lock."
    lock.delete()
    registry.file_locks_map.delete(file_obj.id)
    return True, "Lock released."


@transaction.atomic
def upload_new_version(file_obj: File, user, uploaded_file, comment: str = "", ip_address: str = "") -> Tuple[Optional[FileVersion], Optional[str]]:
    lock = get_active_lock(file_obj)
    if lock and lock.locked_by_id != user.id:
        return None, f"Cannot upload new version: file is locked by {lock.locked_by.username}."
    ok, err, ext, mime_type = validate_upload(uploaded_file, user)
    if not ok:
        return None, err

    sha256 = compute_sha256_uploaded(uploaded_file)
    stored_name = f"{uuid.uuid4().hex}.{ext}"
    dest = settings.PRIVATE_VERSIONS_DIR / stored_name
    with open(dest, "wb") as fh:
        for chunk in uploaded_file.chunks(chunk_size=65536):
            fh.write(chunk)

    head_version = file_obj.versions.order_by("-version_number").first()
    next_num = (head_version.version_number if head_version else file_obj.current_version_number) + 1

    ver = FileVersion.objects.create(
        file=file_obj,
        version_number=next_num,
        stored_name=stored_name,
        storage_path=str(dest),
        size_bytes=uploaded_file.size,
        sha256_hash=sha256,
        uploaded_by=user,
        comment=comment[:300] or f"Version {next_num}",
        previous_version=head_version,
    )

    file_obj.stored_name = stored_name
    file_obj.storage_path = str(dest)
    file_obj.size_bytes = uploaded_file.size
    file_obj.sha256_hash = sha256
    file_obj.extension = ext
    file_obj.mime_type = mime_type
    file_obj.current_version_number = next_num
    file_obj.save()

    registry.invalidate_all_tries()
    log_activity(user, "version_uploaded", file=file_obj, target_id=file_obj.id, details={"version": next_num}, ip_address=ip_address)
    return ver, None


@transaction.atomic
def restore_file_version(file_obj: File, version_obj: FileVersion, user, ip_address: str = "") -> Tuple[Optional[FileVersion], Optional[str]]:
    lock = get_active_lock(file_obj)
    if lock and lock.locked_by_id != user.id:
        return None, f"Cannot restore version: file is locked by {lock.locked_by.username}."

    head_version = file_obj.versions.order_by("-version_number").first()
    next_num = (head_version.version_number if head_version else file_obj.current_version_number) + 1
    new_ver = FileVersion.objects.create(
        file=file_obj,
        version_number=next_num,
        stored_name=version_obj.stored_name,
        storage_path=version_obj.storage_path,
        size_bytes=version_obj.size_bytes,
        sha256_hash=version_obj.sha256_hash,
        uploaded_by=user,
        comment=f"Restored from v{version_obj.version_number}",
        previous_version=head_version,
    )
    file_obj.stored_name = version_obj.stored_name
    file_obj.storage_path = version_obj.storage_path
    file_obj.size_bytes = version_obj.size_bytes
    file_obj.sha256_hash = version_obj.sha256_hash
    file_obj.current_version_number = next_num
    file_obj.save()

    log_activity(user, "version_restored", file=file_obj, target_id=file_obj.id, details={"restored_from": version_obj.version_number, "new_version": next_num}, ip_address=ip_address)
    return new_ver, None


def get_version_linked_list(file_obj: File) -> Tuple[SinglyLinkedList, List[FileVersion]]:
    versions = list(file_obj.versions.select_related("uploaded_by").order_by("-version_number"))
    ll = SinglyLinkedList()
    # Append from head (latest) to oldest
    for v in versions:
        ll.append({
            "version_number": v.version_number,
            "size_bytes": v.size_bytes,
            "sha256_short": v.sha256_hash[:12],
            "uploaded_by": v.uploaded_by.username if v.uploaded_by else "system",
            "comment": v.comment,
        })
    return ll, versions


@transaction.atomic
def soft_delete_file(file_obj: File, user, ip_address: str = "") -> Tuple[bool, str]:
    lock = get_active_lock(file_obj)
    if lock and lock.locked_by_id != user.id:
        return False, f"File is locked by {lock.locked_by.username}."

    max_order = DeletedFile.objects.order_by("-stack_order").values_list("stack_order", flat=True).first() or 0
    file_obj.is_deleted = True
    file_obj.save(update_fields=["is_deleted"])
    DeletedFile.objects.update_or_create(
        file=file_obj,
        defaults={
            "deleted_by": user,
            "original_folder": file_obj.folder,
            "stack_order": max_order + 1,
            "deleted_at": now(),
        },
    )
    OperationLog.objects.create(
        user=user,
        action_type="delete",
        target_file=file_obj,
        payload_json={"file_id": file_obj.id},
        inverse_payload_json={"file_id": file_obj.id, "folder_id": file_obj.folder_id},
    )
    registry.invalidate_all_tries()
    log_activity(user, "delete", file=file_obj, target_id=file_obj.id, ip_address=ip_address)
    return True, "Moved to Recycle Bin."


@transaction.atomic
def restore_deleted_file(deleted_record: DeletedFile, user, ip_address: str = "") -> File:
    file_obj = deleted_record.file
    file_obj.is_deleted = False
    if deleted_record.original_folder and not deleted_record.original_folder.is_deleted:
        file_obj.folder = deleted_record.original_folder
    file_obj.save(update_fields=["is_deleted", "folder"])
    deleted_record.delete()
    registry.invalidate_all_tries()
    log_activity(user, "restore", file=file_obj, target_id=file_obj.id, ip_address=ip_address)
    return file_obj


@transaction.atomic
def permanently_delete_file(deleted_record: DeletedFile, user, ip_address: str = "") -> None:
    file_obj = deleted_record.file
    file_name = file_obj.original_name
    paths_to_check = {file_obj.storage_path}
    for v in file_obj.versions.all():
        paths_to_check.add(v.storage_path)

    log_activity(user, "permanent_delete", target_type="file", target_id=file_obj.id, details={"name": file_name}, ip_address=ip_address)
    file_obj.delete()
    registry.invalidate_all_tries()

    for p in paths_to_check:
        if p and not File.objects.filter(storage_path=p).exists() and not FileVersion.objects.filter(storage_path=p).exists():
            try:
                Path(p).unlink(missing_ok=True)
            except Exception:
                pass


def get_recycle_bin_stack(user) -> Tuple[Stack, List[DeletedFile]]:
    qs = DeletedFile.objects.select_related("file", "deleted_by", "original_folder")
    if not user.is_admin_role:
        qs = qs.filter(file__owner=user)
    # Push oldest first so top of stack = most recently deleted
    records_asc = list(qs.order_by("stack_order", "deleted_at"))
    st = Stack()
    for rec in records_asc:
        st.push({"deleted_id": rec.id, "file_id": rec.file_id, "name": rec.file.original_name})
    return st, list(reversed(records_asc))


@transaction.atomic
def undo_last_operation(user, ip_address: str = "") -> Tuple[bool, str]:
    op = OperationLog.objects.filter(user=user, is_undone=False).order_by("-created_at", "-id").first()
    if op is None:
        return False, "Nothing to undo."

    f = op.target_file
    if op.action_type == "delete" and f is not None:
        rec = DeletedFile.objects.filter(file=f).first()
        if rec:
            restore_deleted_file(rec, user, ip_address=ip_address)
        else:
            f.is_deleted = False
            f.save(update_fields=["is_deleted"])
    elif op.action_type == "rename" and f is not None:
        old_name = op.inverse_payload_json.get("old_name")
        if old_name:
            f.original_name = old_name
            f.save(update_fields=["original_name"])
    elif op.action_type == "move" and f is not None:
        old_folder_id = op.inverse_payload_json.get("old_folder_id")
        f.folder_id = old_folder_id
        f.save(update_fields=["folder"])
    elif op.action_type == "tag" and f is not None:
        old_tags = op.inverse_payload_json.get("old_tags", [])
        f.tags.clear()
        for tid in old_tags:
            t = FileTag.objects.filter(id=tid).first()
            if t:
                f.tags.add(t)

    op.is_undone = True
    op.save(update_fields=["is_undone"])
    registry.invalidate_all_tries()
    log_activity(user, "undo", file=f, target_id=f.id if f else None, details={"undid": op.action_type}, ip_address=ip_address)
    return True, f"Undid {op.action_type} operation."


@transaction.atomic
def redo_last_operation(user, ip_address: str = "") -> Tuple[bool, str]:
    op = OperationLog.objects.filter(user=user, is_undone=True).order_by("created_at", "id").last()
    if op is None:
        return False, "Nothing to redo."
    f = op.target_file
    if op.action_type == "delete" and f is not None:
        soft_delete_file(f, user, ip_address=ip_address)
    elif op.action_type == "rename" and f is not None:
        new_name = op.payload_json.get("new_name")
        if new_name:
            f.original_name = new_name
            f.save(update_fields=["original_name"])
    elif op.action_type == "move" and f is not None:
        new_folder_id = op.payload_json.get("new_folder_id")
        f.folder_id = new_folder_id
        f.save(update_fields=["folder"])
    elif op.action_type == "tag" and f is not None:
        new_tags = op.payload_json.get("new_tags", [])
        f.tags.clear()
        for tid in new_tags:
            t = FileTag.objects.filter(id=tid).first()
            if t:
                f.tags.add(t)
    op.is_undone = False
    op.save(update_fields=["is_undone"])
    registry.invalidate_all_tries()
    log_activity(user, "redo", file=f, target_id=f.id if f else None, details={"redid": op.action_type}, ip_address=ip_address)
    return True, f"Redid {op.action_type} operation."


def build_dependency_graph(files_queryset) -> Graph:
    """Build directed dependency Graph from FileLink edges."""
    g = Graph(directed=True)
    file_ids = set(files_queryset.values_list("id", flat=True))
    for f in files_queryset:
        g.add_node(str(f.id), label=f.original_name, extension=f.extension)
    for link in FileLink.objects.filter(source_file_id__in=file_ids, target_file_id__in=file_ids):
        g.add_edge(str(link.source_file_id), str(link.target_file_id), label=link.link_type)
    return g


def check_dependency_cycle_and_add(source_file: File, target_file: File, link_type: str, user) -> Tuple[bool, str]:
    if source_file.id == target_file.id:
        return False, "A file cannot depend on itself."
    if link_type == FileLink.DEPENDS_ON:
        g = Graph(directed=True)
        for link in FileLink.objects.filter(link_type=FileLink.DEPENDS_ON):
            g.add_edge(str(link.source_file_id), str(link.target_file_id), label=link.link_type)
        g.add_edge(str(source_file.id), str(target_file.id), label=FileLink.DEPENDS_ON)
        if g.has_cycle_directed():
            return False, "Cannot add dependency: DFS cycle detection found a circular dependency!"
    FileLink.objects.get_or_create(
        source_file=source_file,
        target_file=target_file,
        link_type=link_type,
        defaults={"created_by": user},
    )
    return True, "File relationship added."


def get_dependency_impact(file_obj: File) -> dict:
    """Use BFS on incoming/outgoing dependency edges to find affected files."""
    dep_links = list(FileLink.objects.select_related("source_file", "target_file"))
    # Downstream: files that depend on file_obj (edges target -> source)
    rev_g = Graph(directed=True)
    fwd_g = Graph(directed=True)
    for link in dep_links:
        fwd_g.add_node(str(link.source_file_id), label=link.source_file.original_name)
        fwd_g.add_node(str(link.target_file_id), label=link.target_file.original_name)
        fwd_g.add_edge(str(link.source_file_id), str(link.target_file_id), label=link.link_type)

        rev_g.add_node(str(link.target_file_id), label=link.target_file.original_name)
        rev_g.add_node(str(link.source_file_id), label=link.source_file.original_name)
        rev_g.add_edge(str(link.target_file_id), str(link.source_file_id), label=link.link_type)

    fid = str(file_obj.id)
    downstream_ids = [x for x in rev_g.bfs(fid) if x != fid]
    upstream_ids = [x for x in fwd_g.bfs(fid) if x != fid]
    downstream_files = list(File.objects.filter(id__in=[int(i) for i in downstream_ids], is_deleted=False))
    upstream_files = list(File.objects.filter(id__in=[int(i) for i in upstream_ids], is_deleted=False))
    return {
        "downstream_affected": downstream_files,
        "upstream_dependencies": upstream_files,
        "bfs_trace": rev_g.trace,
    }


@transaction.atomic
def archive_file(file_obj: File, user, reason: str = "Inactive archive", ip_address: str = "") -> Tuple[bool, str]:
    if file_obj.is_archived:
        return False, "File is already archived."
    src = Path(file_obj.storage_path)
    archive_name = f"{uuid.uuid4().hex}_{Path(file_obj.stored_name).name}"
    dest = settings.PRIVATE_ARCHIVE_DIR / archive_name
    if src.exists() and not file_obj.is_dedup_reference:
        shutil.move(str(src), str(dest))
    elif src.exists():
        shutil.copy2(str(src), str(dest))

    ArchivedFile.objects.update_or_create(
        file=file_obj,
        defaults={
            "archived_by": user,
            "original_path": file_obj.storage_path,
            "archive_path": str(dest),
            "reason": reason[:255],
            "archived_at": now(),
            "restored_at": None,
        },
    )
    file_obj.is_archived = True
    file_obj.storage_path = str(dest)
    file_obj.save(update_fields=["is_archived", "storage_path"])
    log_activity(user, "archive", file=file_obj, target_id=file_obj.id, ip_address=ip_address)
    return True, "File archived safely."


@transaction.atomic
def restore_archived_file(file_obj: File, user, ip_address: str = "") -> Tuple[bool, str]:
    arch = ArchivedFile.objects.filter(file=file_obj).first()
    if not file_obj.is_archived or not arch:
        return False, "File is not archived."
    src = Path(arch.archive_path)
    dest = Path(arch.original_path) if arch.original_path else (settings.PRIVATE_UPLOADS_DIR / file_obj.stored_name)
    if src.exists() and not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
    file_obj.is_archived = False
    file_obj.storage_path = str(dest)
    file_obj.save(update_fields=["is_archived", "storage_path"])
    arch.restored_at = now()
    arch.save(update_fields=["restored_at"])
    log_activity(user, "unarchive", file=file_obj, target_id=file_obj.id, ip_address=ip_address)
    return True, "File restored from archive."
