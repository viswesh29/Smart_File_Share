import json
import random
import time

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from access_control.models import AccessRequest
from access_control.services import get_accessible_files
from access_control.views import _build_access_graph
from core.services import build_ds_inspector
from data_structures.bst import BinarySearchTree
from data_structures.graph import Graph
from data_structures.hashmap import HashMap
from data_structures.hashset import HashSet
from data_structures.heap import MinHeap, PriorityQueue
from data_structures.lab_catalog import LAB_MAP, LAB_STRUCTURES
from data_structures.linked_list import DoublyLinkedList, SinglyLinkedList
from data_structures.queue import CircularQueue, Queue
from data_structures.registry import registry
from data_structures.searching import binary_search, linear_search
from data_structures.sorting import merge_sort, quick_sort
from data_structures.stack import Stack
from data_structures.trie import Trie
from file_manager.services import get_recycle_bin_stack


def _get_session_lab_store(request) -> dict:
    return request.session.setdefault("ds_lab_state", {})


def _load_or_init_state(request, slug: str, force_reset: bool = False):
    store = _get_session_lab_store(request)
    if force_reset or slug not in store:
        if slug == "array":
            store[slug] = [12, 25, 7, 42, 19]
        elif slug == "stack":
            store[slug] = [10, 20, 30]
        elif slug == "queue":
            store[slug] = ["req1", "req2", "req3"]
        elif slug == "circular-queue":
            store[slug] = {"capacity": 8, "items": ["login", "upload", "share", "open"]}
        elif slug in ("priority-queue",):
            store[slug] = [[3, "Medium_Req"], [1, "Critical_Req"], [4, "Low_Req"]]
        elif slug in ("singly-linked-list", "doubly-linked-list"):
            store[slug] = ["v1", "v2", "v3"]
        elif slug == "hashmap":
            store[slug] = [["pdf", "Docs"], ["csv", "Sheets"], ["png", "Images"], ["zip", "Archives"]]
        elif slug == "hashset":
            store[slug] = ["security", "audit", "finance", "q3"]
        elif slug == "bst":
            store[slug] = [50, 30, 70, 20, 40, 60, 80]
        elif slug == "min-heap":
            store[slug] = [15, 30, 22, 45, 50]
        elif slug == "trie":
            store[slug] = ["report", "readme", "request", "archive", "analytics"]
        elif slug in ("graph", "bfs", "dfs"):
            store[slug] = {
                "directed": True,
                "nodes": ["alice", "bob", "eng_group", "q3_report.pdf", "budget.xlsx"],
                "edges": [
                    ["alice", "q3_report.pdf", "owns"],
                    ["bob", "eng_group", "member"],
                    ["eng_group", "q3_report.pdf", "read"],
                    ["alice", "budget.xlsx", "owns"],
                ],
            }
        elif slug in ("merge-sort", "quick-sort"):
            store[slug] = [64, 25, 12, 22, 11, 90, 45, 33]
        elif slug in ("binary-search", "linear-search"):
            store[slug] = [5, 12, 19, 25, 33, 42, 58, 74, 89, 95]
        request.session.modified = True
    return store[slug]


def _serialize_snapshot(slug: str, data) -> dict:
    if slug == "array":
        return {"structure": "Array", "size": len(data), "items": list(data)}
    if slug == "stack":
        st = Stack()
        for x in data:
            st.push(x)
        return st.snapshot()
    if slug == "queue":
        q = Queue()
        for x in data:
            q.enqueue(x)
        return q.snapshot()
    if slug == "circular-queue":
        cq = CircularQueue(capacity=data.get("capacity", 8))
        for x in data.get("items", []):
            cq.enqueue(x)
        return cq.snapshot()
    if slug == "priority-queue":
        pq = PriorityQueue()
        for p, val in data:
            pq.enqueue(int(p), val, label=str(val))
        return pq.snapshot()
    if slug == "singly-linked-list":
        ll = SinglyLinkedList()
        for x in data:
            ll.append(x)
        return ll.snapshot()
    if slug == "doubly-linked-list":
        dll = DoublyLinkedList()
        for x in data:
            dll.append(x)
        return dll.snapshot()
    if slug == "hashmap":
        hm = HashMap(initial_capacity=8)
        for k, v in data:
            hm.put(k, v)
        return hm.snapshot()
    if slug == "hashset":
        hs = HashSet(initial_capacity=8)
        for x in data:
            hs.add(x)
        return hs.snapshot()
    if slug == "bst":
        bst = BinarySearchTree()
        for k in data:
            bst.insert(k)
        return bst.snapshot()
    if slug == "min-heap":
        h = MinHeap()
        for x in data:
            h.push(x)
        return h.snapshot()
    if slug == "trie":
        t = Trie()
        for w in data:
            t.insert(str(w), {"id": w, "name": w})
        return t.snapshot()
    if slug in ("graph", "bfs", "dfs"):
        g = Graph(directed=data.get("directed", True))
        for n in data.get("nodes", []):
            g.add_node(n, label=n)
        for src, dst, lbl in data.get("edges", []):
            g.add_edge(src, dst, label=lbl)
        return g.snapshot()
    if slug in ("merge-sort", "quick-sort"):
        return {"structure": LAB_MAP[slug]["name"], "array": list(data), "size": len(data)}
    if slug in ("binary-search", "linear-search"):
        return {"structure": LAB_MAP[slug]["name"], "array": list(data), "size": len(data)}
    return {}


@login_required
def lab_home_view(request):
    return lab_visualizer_view(request, slug="stack")


@login_required
def lab_visualizer_view(request, slug: str):
    meta = LAB_MAP.get(slug)
    if meta is None:
        raise Http404("Unknown DS visualizer.")
    state_data = _load_or_init_state(request, slug)
    snapshot = _serialize_snapshot(slug, state_data)

    ds_inspector = build_ds_inspector(
        structure=meta["name"],
        feature=f"Interactive Lab -> {meta['used_in']}",
        time_complexity=f"Best: {meta['time_best']} | Avg: {meta['time_avg']} | Worst: {meta['time_worst']}",
        space_complexity=meta["space"],
        last_operation=f"Loaded {meta['name']} interactive workspace",
        state_obj=snapshot,
        lab_url=f"/lab/{slug}/",
    )
    return render(request, "visualizer/lab.html", {
        "structures": LAB_STRUCTURES,
        "meta": meta,
        "meta_json": json.dumps(meta),
        "initial_snapshot_json": json.dumps(snapshot),
        "ds_inspector": ds_inspector,
    })


@login_required
@require_POST
def api_lab_operation(request, slug: str, operation: str):
    if slug not in LAB_MAP:
        return JsonResponse({"error": "Unknown structure"}, status=404)
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        payload = {}

    store = _get_session_lab_store(request)
    data = _load_or_init_state(request, slug)
    trace = []
    result_info = {}

    def _save(new_data):
        store[slug] = new_data
        request.session.modified = True

    if operation == "clear":
        if slug == "circular-queue":
            _save({"capacity": data.get("capacity", 8), "items": []})
        elif slug in ("graph", "bfs", "dfs"):
            _save({"directed": data.get("directed", True), "nodes": [], "edges": []})
        else:
            _save([])
        trace = [{"op": "clear", "message": f"Cleared {LAB_MAP[slug]['name']}."}]

    elif operation == "random_fill":
        if slug in ("array", "stack", "min-heap", "bst", "merge-sort", "quick-sort"):
            arr = random.sample(range(5, 99), 8)
            _save(arr)
            trace = [{"op": "random_fill", "message": f"Generated random values: {arr}"}]
        elif slug in ("binary-search", "linear-search"):
            arr = sorted(random.sample(range(5, 99), 10))
            _save(arr)
            trace = [{"op": "random_fill", "message": f"Generated sorted array: {arr}"}]
        elif slug == "queue":
            _save([f"job_{i}" for i in range(1, 6)])
        elif slug == "circular-queue":
            _save({"capacity": 8, "items": [f"ev_{i}" for i in range(1, 7)]})
        elif slug == "priority-queue":
            _save([[4, "Low_Task"], [1, "Critical_Task"], [2, "High_Task"], [3, "Med_Task"]])
        elif slug in ("singly-linked-list", "doubly-linked-list"):
            _save(["n1", "n2", "n3", "n4"])
        elif slug == "hashmap":
            _save([[f"k{i}", f"val{i}"] for i in range(1, 7)])
        elif slug == "hashset":
            _save(["pdf", "csv", "txt", "png", "zip"])
        elif slug == "trie":
            _save(["report", "request", "review", "archive", "audit", "access"])
        elif slug in ("graph", "bfs", "dfs"):
            _save({
                "directed": True,
                "nodes": ["A", "B", "C", "D", "E", "F"],
                "edges": [["A", "B", "1"], ["A", "C", "1"], ["B", "D", "1"], ["C", "E", "1"], ["D", "F", "1"]],
            })
        trace = trace or [{"op": "random_fill", "message": "Loaded sample randomized data."}]

    elif operation == "load_real_data":
        # Pull real data from live SmartVault app!
        if slug == "stack":
            st, _ = get_recycle_bin_stack(request.user)
            _save([x["name"] for x in st.items()] or ["(empty recycle bin)"])
            trace = [{"op": "load_real_data", "message": "Loaded real Recycle Bin Stack from database."}]
        elif slug == "circular-queue":
            cq_snap = registry.activity_circular_queue.snapshot()
            _save({"capacity": cq_snap["capacity"], "items": [f"{x.get('user')}:{x.get('action')}" for x in cq_snap["ordered"]]})
            trace = [{"op": "load_real_data", "message": "Loaded live Circular Queue (N=10) activity monitor."}]
        elif slug == "priority-queue":
            reqs = AccessRequest.objects.filter(status=AccessRequest.STATUS_PENDING).select_related("file", "requester").order_by("priority", "created_at")[:10]
            _save([[r.priority, f"{r.requester.username}->{r.file.original_name[:14]}"] for r in reqs] or [[1, "No_Pending"]])
            trace = [{"op": "load_real_data", "message": f"Loaded {len(reqs)} live pending AccessRequest(s) into Priority Queue."}]
        elif slug == "trie":
            trie = registry.get_user_trie(request.user)
            words = trie.all_words(limit=15)
            _save(words or ["empty"])
            trace = [{"op": "load_real_data", "message": f"Loaded {len(words)} words from {request.user.username}'s live Trie."}]
        elif slug in ("graph", "bfs", "dfs"):
            g = _build_access_graph(request.user, scope="all" if request.user.is_admin_role else "mine")
            g_dict = g.to_dict()
            nodes = [n["label"] for n in g_dict["nodes"][:15]]
            label_by_id = {n["id"]: n["label"] for n in g_dict["nodes"]}
            edges = [
                [label_by_id.get(e["source"], e["source"]), label_by_id.get(e["target"], e["target"]), e.get("label", "")]
                for e in g_dict["edges"][:25]
                if label_by_id.get(e["source"]) in nodes and label_by_id.get(e["target"]) in nodes
            ]
            _save({"directed": True, "nodes": nodes, "edges": edges})
            trace = [{"op": "load_real_data", "message": f"Loaded live User-File Access Graph ({len(nodes)} nodes, {len(edges)} edges)."}]
        elif slug == "hashmap":
            pairs = [[f.sha256_hash[:8], f.original_name[:16]] for f in get_accessible_files(request.user)[:10]]
            _save(pairs)
            trace = [{"op": "load_real_data", "message": f"Loaded {len(pairs)} real SHA-256 -> File entries into HashMap."}]
        elif slug == "min-heap":
            files = list(get_accessible_files(request.user)[:10])
            _save([int(f.size_bytes) for f in files] or [100, 200])
            trace = [{"op": "load_real_data", "message": "Loaded real accessible file sizes (bytes) into Min-Heap."}]
        elif slug in ("merge-sort", "quick-sort", "bst"):
            files = list(get_accessible_files(request.user)[:10])
            _save([int(f.size_bytes) for f in files] or [50, 20, 80, 10])
            trace = [{"op": "load_real_data", "message": "Loaded real file sizes from your workspace."}]
        elif slug in ("binary-search", "linear-search"):
            files = list(get_accessible_files(request.user)[:12])
            _save(sorted([int(f.size_bytes) for f in files]) or [100, 200, 400])
            trace = [{"op": "load_real_data", "message": "Loaded sorted file sizes from your workspace."}]
        elif slug in ("singly-linked-list", "doubly-linked-list"):
            dll = registry.get_recent_dll(request.user.id)
            items = [x["name"][:18] for x in dll.to_list()]
            if not items:
                items = [f.original_name[:18] for f in get_accessible_files(request.user)[:6]]
            _save(items)
            trace = [{"op": "load_real_data", "message": "Loaded recent/accessible files into Linked List."}]
        else:
            files = list(get_accessible_files(request.user)[:8])
            _save([f.original_name[:16] for f in files] or ["sample.pdf"])
            trace = [{"op": "load_real_data", "message": "Loaded real workspace items."}]

    else:
        # Structure-specific operations
        val = str(payload.get("value", "")).strip()
        key = str(payload.get("key", "")).strip()
        idx_raw = payload.get("index", "")

        try:
            if slug == "array":
                arr = list(data)
                if operation == "append" and val:
                    v = int(val) if val.lstrip("-").isdigit() else val
                    arr.append(v)
                    trace = [{"op": "append", "message": f"Appended {v!r} at index {len(arr) - 1}", "highlight": [len(arr) - 1]}]
                elif operation == "insert_at" and val and str(idx_raw).isdigit():
                    i = min(len(arr), int(idx_raw))
                    v = int(val) if val.lstrip("-").isdigit() else val
                    arr.insert(i, v)
                    trace = [{"op": "insert_at", "message": f"Shifted tail and inserted {v!r} at index {i}", "highlight": [i]}]
                elif operation == "delete_at" and str(idx_raw).isdigit():
                    i = int(idx_raw)
                    if 0 <= i < len(arr):
                        rem = arr.pop(i)
                        trace = [{"op": "delete_at", "message": f"Deleted {rem!r} from index {i}"}]
                elif operation == "search" and val:
                    v = int(val) if val.lstrip("-").isdigit() else val
                    pos = arr.index(v) if v in arr else -1
                    trace = [{"op": "search", "message": f"Linear scan for {v!r}: {'index ' + str(pos) if pos >= 0 else 'not found'}", "highlight": [pos] if pos >= 0 else []}]
                _save(arr)

            elif slug == "stack":
                st = Stack()
                for x in data:
                    st.push(x)
                st.trace.clear()
                if operation == "push" and val:
                    st.push(val)
                elif operation == "pop":
                    st.pop()
                elif operation == "peek":
                    st.peek()
                trace = st.trace
                _save(st.items())

            elif slug == "queue":
                q = Queue()
                for x in data:
                    q.enqueue(x)
                q.trace.clear()
                if operation == "enqueue" and val:
                    q.enqueue(val)
                elif operation == "dequeue":
                    q.dequeue()
                elif operation == "peek":
                    q.peek()
                trace = q.trace
                _save(q.items())

            elif slug == "circular-queue":
                cap = data.get("capacity", 8)
                cq = CircularQueue(capacity=cap)
                for x in data.get("items", []):
                    cq.enqueue(x)
                cq.trace.clear()
                if operation == "enqueue" and val:
                    cq.enqueue(val)
                elif operation == "dequeue":
                    cq.dequeue()
                trace = cq.trace
                _save({"capacity": cap, "items": cq.ordered_items()})

            elif slug == "priority-queue":
                pq = PriorityQueue()
                for p, item_val in data:
                    pq.enqueue(int(p), item_val, label=str(item_val))
                pq.trace.clear()
                if operation == "enqueue_prio" and val:
                    prio = int(payload.get("priority", 3))
                    pq.enqueue(prio, val, label=val)
                    data.append([prio, val])
                    _save(data)
                elif operation == "dequeue":
                    prio, item_val = pq.dequeue()
                    # Remove matching first item from session list
                    for idx, entry in enumerate(data):
                        if entry[0] == prio and entry[1] == item_val:
                            data.pop(idx)
                            break
                    _save(data)
                trace = pq.trace

            elif slug in ("singly-linked-list", "doubly-linked-list"):
                ll = SinglyLinkedList() if slug == "singly-linked-list" else DoublyLinkedList()
                for x in data:
                    ll.append(x)
                ll.trace.clear()
                if operation == "prepend" and val:
                    ll.prepend(val)
                elif operation == "append" and val:
                    ll.append(val)
                elif operation == "delete_val" and val:
                    if isinstance(ll, SinglyLinkedList):
                        ll.delete(val)
                    else:
                        ll.remove(val)
                elif operation == "search_val" and val and isinstance(ll, SinglyLinkedList):
                    ll.search(val)
                elif operation == "move_next" and isinstance(ll, DoublyLinkedList):
                    ll.move_next()
                elif operation == "move_prev" and isinstance(ll, DoublyLinkedList):
                    ll.move_prev()
                trace = ll.trace
                _save(ll.to_list())

            elif slug == "hashmap":
                hm = HashMap(initial_capacity=8)
                for k, v in data:
                    hm.put(k, v)
                hm.trace.clear()
                if operation == "put" and key:
                    hm.put(key, val or "val")
                    updated = [p for p in data if p[0] != key] + [[key, val or "val"]]
                    _save(updated)
                elif operation == "get" and key:
                    res = hm.get(key)
                    result_info["value"] = res
                elif operation == "delete_key" and key:
                    hm.delete(key)
                    _save([p for p in data if p[0] != key])
                trace = hm.trace

            elif slug == "hashset":
                hs = HashSet(initial_capacity=8)
                for x in data:
                    hs.add(x)
                hs.trace.clear()
                if operation == "add" and val:
                    hs.add(val)
                elif operation == "remove" and val:
                    hs.remove(val)
                elif operation == "contains" and val:
                    hs.contains(val)
                trace = hs.trace
                _save(hs.items())

            elif slug == "bst":
                bst = BinarySearchTree()
                for k in data:
                    bst.insert(int(k))
                bst.trace.clear()
                if operation == "insert" and val.lstrip("-").isdigit():
                    num = int(val)
                    bst.insert(num)
                    if num not in data:
                        data.append(num)
                        _save(data)
                elif operation == "search" and val.lstrip("-").isdigit():
                    bst.search(int(val))
                elif operation == "delete" and val.lstrip("-").isdigit():
                    num = int(val)
                    if bst.delete(num):
                        _save([x for x in data if x != num])
                trace = bst.trace

            elif slug == "min-heap":
                h = MinHeap()
                for x in data:
                    h.push(int(x))
                h.trace.clear()
                if operation == "push" and val.lstrip("-").isdigit():
                    num = int(val)
                    h.push(num)
                    _save(h._heap)
                elif operation == "extract_min":
                    h.extract_min()
                    _save(h._heap)
                elif operation == "build_heap":
                    raw_arr = [int(s.strip()) for s in (val or "9,4,7,1,3,6").split(",") if s.strip().lstrip("-").isdigit()]
                    h.build_heap(raw_arr)
                    _save(h._heap)
                trace = h.trace

            elif slug == "trie":
                t = Trie()
                for w in data:
                    t.insert(str(w), {"id": w, "name": w})
                t.trace.clear()
                if operation == "insert" and val:
                    t.insert(val, {"id": val, "name": val})
                    if val.lower() not in [x.lower() for x in data]:
                        data.append(val.lower())
                        _save(data)
                elif operation == "search" and val:
                    t.search(val)
                elif operation == "autocomplete" and val:
                    matches = t.autocomplete(val, limit=10)
                    result_info["matches"] = [m["word"] for m in matches]
                elif operation == "delete_word" and val:
                    if t.delete(val):
                        _save([w for w in data if w.lower() != val.lower()])
                trace = t.trace

            elif slug in ("graph", "bfs", "dfs"):
                g = Graph(directed=data.get("directed", True))
                for n in data.get("nodes", []):
                    g.add_node(n, label=n)
                for src, dst, lbl in data.get("edges", []):
                    g.add_edge(src, dst, label=lbl)
                g.trace.clear()
                if operation == "add_node" and val:
                    if val not in data["nodes"]:
                        data["nodes"].append(val)
                        g.add_node(val, label=val)
                        _save(data)
                elif operation == "add_edge" and key and val:
                    if key not in data["nodes"]:
                        data["nodes"].append(key)
                    if val not in data["nodes"]:
                        data["nodes"].append(val)
                    data["edges"].append([key, val, payload.get("label", "edge")])
                    g.add_edge(key, val, label=payload.get("label", "edge"))
                    _save(data)
                elif operation == "run_bfs":
                    start = val or (data["nodes"][0] if data["nodes"] else "")
                    order = g.bfs(start)
                    result_info["order"] = order
                elif operation == "run_dfs":
                    start = val or (data["nodes"][0] if data["nodes"] else "")
                    order = g.dfs(start)
                    result_info["order"] = order
                elif operation == "shortest_path" and key and val:
                    result_info["path"] = g.shortest_path(key, val)
                elif operation == "cycle_check":
                    result_info["has_cycle"] = g.has_cycle_directed()
                trace = g.trace

            elif slug in ("merge-sort", "quick-sort"):
                arr = list(data)
                if val:
                    parsed = [int(s.strip()) for s in val.split(",") if s.strip().lstrip("-").isdigit()]
                    if parsed:
                        arr = parsed
                if operation == "race":
                    m_sorted, m_stats = merge_sort(arr, record_trace=True)
                    q_sorted, q_stats = quick_sort(arr, record_trace=True)
                    _save(m_sorted)
                    result_info["race"] = {
                        "merge": {"comparisons": m_stats["comparisons"], "swaps": m_stats["swaps"]},
                        "quick": {"comparisons": q_stats["comparisons"], "swaps": q_stats["swaps"]},
                    }
                    trace = m_stats["trace"] if slug == "merge-sort" else q_stats["trace"]
                else:
                    fn = merge_sort if slug == "merge-sort" else quick_sort
                    sorted_arr, stats = fn(arr, record_trace=True)
                    _save(sorted_arr)
                    trace = stats["trace"]
                    result_info["stats"] = {"comparisons": stats["comparisons"], "swaps": stats["swaps"]}

            elif slug in ("binary-search", "linear-search"):
                arr = list(data)
                target = int(val) if val.lstrip("-").isdigit() else (arr[len(arr) // 2] if arr else 0)
                if operation == "race_search":
                    b_idx, b_stats = binary_search(sorted(arr), target, record_trace=True)
                    l_idx, l_stats = linear_search(arr, target, record_trace=True)
                    result_info["race"] = {
                        "binary": {"index": b_idx, "comparisons": b_stats["comparisons"]},
                        "linear": {"index": l_idx, "comparisons": l_stats["comparisons"]},
                    }
                    trace = b_stats["trace"] if slug == "binary-search" else l_stats["trace"]
                else:
                    fn = binary_search if slug == "binary-search" else linear_search
                    idx, stats = fn(sorted(arr) if slug == "binary-search" else arr, target, record_trace=True)
                    trace = stats["trace"]
                    result_info["found_index"] = idx
                    result_info["comparisons"] = stats["comparisons"]

        except IndexError as exc:
            return JsonResponse({"error": str(exc)}, status=400)

    snapshot = _serialize_snapshot(slug, _load_or_init_state(request, slug))
    return JsonResponse({
        "snapshot": snapshot,
        "trace": trace,
        "result": result_info,
    })


@login_required
def lab_benchmark_view(request):
    return render(request, "visualizer/benchmark.html", {"structures": LAB_STRUCTURES})


@login_required
@require_GET
def api_lab_benchmark(request):
    sizes = [100, 500, 1000, 2500, 5000, 10000]
    rng = random.Random(123)
    merge_ms = []
    quick_ms = []
    binary_us = []
    linear_us = []

    for n in sizes:
        arr = [rng.randint(1, 100000) for _ in range(n)]
        t0 = time.perf_counter()
        merge_sort(arr, record_trace=False)
        merge_ms.append(round((time.perf_counter() - t0) * 1000, 3))

        t0 = time.perf_counter()
        quick_sort(arr, record_trace=False)
        quick_ms.append(round((time.perf_counter() - t0) * 1000, 3))

        sorted_arr = sorted(arr)
        target = sorted_arr[-1]
        t0 = time.perf_counter()
        for _ in range(20):
            binary_search(sorted_arr, target, record_trace=False)
        binary_us.append(round(((time.perf_counter() - t0) / 20) * 1_000_000, 2))

        t0 = time.perf_counter()
        linear_search(sorted_arr, target, record_trace=False)
        linear_us.append(round((time.perf_counter() - t0) * 1_000_000, 2))

    return JsonResponse({
        "sizes": sizes,
        "merge_ms": merge_ms,
        "quick_ms": quick_ms,
        "binary_us": binary_us,
        "linear_us": linear_us,
    })


@login_required
def lab_viva_view(request):
    return render(request, "visualizer/viva.html", {
        "structures": LAB_STRUCTURES,
        "structures_json": json.dumps(LAB_STRUCTURES),
    })


@login_required
def lab_cheatsheet_view(request):
    fmt = request.GET.get("format", "html")
    if fmt == "md":
        lines = ["# SmartVault — Data Structures & Complexity Cheat-Sheet\n"]
        lines.append("| Structure | Used In | Best | Average | Worst | Space |")
        lines.append("|---|---|---|---|---|---|")
        for s in LAB_STRUCTURES:
            lines.append(f"| {s['name']} | {s['used_in']} | {s['time_best']} | {s['time_avg']} | {s['time_worst']} | {s['space']} |")
        resp = HttpResponse("\n".join(lines), content_type="text/markdown; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="smartvault_ds_cheatsheet.md"'
        return resp
    return render(request, "visualizer/cheatsheet.html", {"structures": LAB_STRUCTURES})
