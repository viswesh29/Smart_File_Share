"""
Central in-memory Data Structures Registry synchronized with SQLite.
All structures are rebuilt safely from the database on startup via `rebuild_all()`
and kept in sync by the service layer on every write.
"""
import re
import sys
import threading
from typing import Dict, List, Optional

from data_structures.bloom_filter import BloomFilter
from data_structures.graph import Graph
from data_structures.hashmap import HashMap
from data_structures.hashset import HashSet
from data_structures.heap import MinHeap, PriorityQueue
from data_structures.linked_list import DoublyLinkedList
from data_structures.lru_cache import LRUCache
from data_structures.queue import CircularQueue, Queue
from data_structures.stack import Stack
from data_structures.trie import Trie


EXTENSION_CATEGORY_MAP = {
    "pdf": "Documents",
    "doc": "Documents",
    "docx": "Documents",
    "txt": "Text & Data",
    "csv": "Spreadsheets",
    "xls": "Spreadsheets",
    "xlsx": "Spreadsheets",
    "ppt": "Presentations",
    "pptx": "Presentations",
    "jpg": "Images",
    "jpeg": "Images",
    "png": "Images",
    "zip": "Archives",
}


class DSRegistry:
    """Thread-safe holder of all live in-memory Data Structures for SmartVault."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.user_tries: Dict[int, Trie] = {}
        self.tag_trie = Trie()
        self.request_pq = PriorityQueue()
        self.expiry_heap = MinHeap(key=lambda entry: entry[0])  # (expires_timestamp, link_id)
        self.sha256_map = HashMap(initial_capacity=32)  # sha256 -> list[file_id]
        self.sha256_bloom = BloomFilter(bit_size=2048, num_hashes=4)
        self.extension_map = HashMap(initial_capacity=32)
        for ext, cat in EXTENSION_CATEGORY_MAP.items():
            self.extension_map.put(ext, cat)
        self.file_locks_map = HashMap(initial_capacity=32)  # file_id -> lock dict
        self.permission_cache = LRUCache(capacity=512)
        self.activity_circular_queue = CircularQueue(capacity=10, overwrite_on_full=True)
        self.recent_files_dll: Dict[int, DoublyLinkedList] = {}
        self.rate_limit_map = HashMap(initial_capacity=64)  # key -> Queue[timestamp]
        self.security_window_map = HashMap(initial_capacity=64)  # user_id:event -> Queue[timestamp]
        self.initialized = False

    def _tokenize(self, text: str) -> List[str]:
        if not text:
            return []
        return [t for t in re.split(r"[^a-zA-Z0-9]+", text.lower()) if len(t) >= 2]

    def rebuild_all(self) -> None:
        """Rebuild all live data structures from SQLite safely."""
        with self._lock:
            from django.db import connection
            try:
                existing_tables = set(connection.introspection.table_names())
            except Exception:
                return

            required = {
                "file_manager_file",
                "file_manager_filetag",
                "file_manager_filelock",
                "access_control_accessrequest",
                "sharing_sharinglink",
                "analytics_activitylog",
            }
            if not required.issubset(existing_tables):
                return

            from access_control.models import AccessRequest
            from analytics.models import ActivityLog
            from core.clock import now
            from file_manager.models import File, FileLock, FileTag
            from sharing.models import SharingLink

            # Clear structures
            self.user_tries.clear()
            self.tag_trie.clear()
            self.request_pq.clear()
            self.expiry_heap.clear()
            self.sha256_map.clear()
            self.sha256_bloom.clear()
            self.file_locks_map.clear()
            self.permission_cache.clear()
            self.activity_circular_queue.clear()

            # 1. Tags Trie
            for tag in FileTag.objects.all():
                self.tag_trie.insert(tag.name, {"id": tag.id, "name": tag.name})

            # 2. Active Files -> SHA-256 HashMap & BloomFilter
            active_files = File.objects.filter(is_deleted=False).select_related("category", "owner").prefetch_related("tags")
            for f in active_files:
                ids = self.sha256_map.get(f.sha256_hash) or []
                if f.id not in ids:
                    ids.append(f.id)
                    self.sha256_map.put(f.sha256_hash, ids)
                self.sha256_bloom.add(f.sha256_hash)

            # 3. Access Requests Priority Queue (pending)
            pending_reqs = AccessRequest.objects.filter(
                status=AccessRequest.STATUS_PENDING
            ).select_related("file", "requester").order_by("priority", "created_at", "id")
            for req in pending_reqs:
                self.request_pq.enqueue(
                    req.priority,
                    req.id,
                    label=f"{req.requester.username} -> {req.file.original_name} ({req.priority_label()})",
                )

            # 4. Sharing Link Expiry Min-Heap
            active_links = SharingLink.objects.filter(is_revoked=False, is_expired_marked=False)
            for link in active_links:
                self.expiry_heap.push((link.expires_at.timestamp(), link.id))

            # 5. Active File Locks HashMap
            current_time = now()
            for lock in FileLock.objects.filter(expires_at__gt=current_time).select_related("locked_by", "file"):
                self.file_locks_map.put(
                    lock.file_id,
                    {
                        "file_id": lock.file_id,
                        "locked_by_id": lock.locked_by_id,
                        "locked_by": lock.locked_by.username,
                        "expires_at": lock.expires_at.isoformat(),
                        "reason": lock.reason,
                    },
                )

            # 6. Circular Queue Activity Monitor (newest N=10 chronologically)
            recent_logs = list(
                ActivityLog.objects.select_related("user", "file").order_by("-created_at", "-id")[:10]
            )
            for log in reversed(recent_logs):
                self.activity_circular_queue.enqueue({
                    "id": log.id,
                    "user": log.user.username if log.user else "anonymous",
                    "action": log.action,
                    "file": log.file.original_name if log.file else None,
                    "success": log.success,
                    "created_at": log.created_at.isoformat(),
                })

            self.initialized = True

    def rebuild_user_trie(self, user) -> Trie:
        """Build or refresh the personalized Trie for `user` from files they can read."""
        from access_control.services import get_accessible_files
        trie = Trie()
        files = get_accessible_files(user).select_related("category").prefetch_related("tags")
        for f in files:
            meta = {
                "id": f.id,
                "name": f.original_name,
                "extension": f.extension,
                "category": f.category.name if f.category else "Other",
            }
            trie.insert(f.original_name, {**meta, "match_type": "Filename"})
            for tok in self._tokenize(f.original_name):
                trie.insert(tok, {**meta, "match_type": "Token"})
            if f.category:
                trie.insert(f.category.name, {**meta, "match_type": "Category"})
            for tag in f.tags.all():
                trie.insert(tag.name, {**meta, "match_type": "Tag"})
            for kw in self._tokenize(f.extracted_keywords):
                trie.insert(kw, {**meta, "match_type": "Content Keyword"})
        with self._lock:
            self.user_tries[user.id] = trie
        return trie

    def get_user_trie(self, user) -> Trie:
        with self._lock:
            trie = self.user_tries.get(user.id)
        if trie is None:
            return self.rebuild_user_trie(user)
        return trie

    def invalidate_all_tries(self) -> None:
        with self._lock:
            self.user_tries.clear()

    def get_recent_dll(self, user_id: int) -> DoublyLinkedList:
        with self._lock:
            dll = self.recent_files_dll.get(user_id)
            if dll is None:
                dll = DoublyLinkedList(max_size=15)
                self.recent_files_dll[user_id] = dll
            return dll

    def push_recent_file(self, user_id: int, file_obj) -> DoublyLinkedList:
        dll = self.get_recent_dll(user_id)
        entry = {
            "id": file_obj.id,
            "name": file_obj.original_name,
            "extension": file_obj.extension,
            "size_bytes": file_obj.size_bytes,
        }
        # Remove existing entry for same file_id so it moves cleanly to head
        dll.remove(lambda item: isinstance(item, dict) and item.get("id") == file_obj.id)
        dll.prepend(entry)
        return dll

    def record_activity_in_cq(self, log) -> None:
        with self._lock:
            self.activity_circular_queue.enqueue({
                "id": log.id,
                "user": log.user.username if log.user else "anonymous",
                "action": log.action,
                "file": log.file.original_name if log.file else None,
                "success": log.success,
                "created_at": log.created_at.isoformat() if log.created_at else "",
            })


registry = DSRegistry()


def safe_startup_rebuild() -> None:
    """Invoke `registry.rebuild_all()` safely when Django runs server/tests."""
    mgmt_cmds = {"makemigrations", "migrate", "collectstatic", "shell", "check"}
    if any(cmd in sys.argv for cmd in mgmt_cmds):
        return
    try:
        registry.rebuild_all()
    except Exception:
        pass
