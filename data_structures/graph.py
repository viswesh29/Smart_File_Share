"""Pure-Python Adjacency-List Graph with BFS, DFS, Shortest Path, Cycle Detection, and Components."""
from typing import Any, Dict, List, Optional, Set, Tuple
from data_structures.queue import Queue
from data_structures.stack import Stack


class Graph:
    """Directed or undirected graph with labelled nodes and edges."""

    def __init__(self, directed: bool = True) -> None:
        self.directed = directed
        self.nodes: Dict[str, dict] = {}
        self.adj: Dict[str, List[dict]] = {}
        self.trace: List[dict] = []

    def _record(self, op: str, element: Any, message: str, **extra) -> None:
        step = {"op": op, "element": element, "message": message}
        step.update(extra)
        self.trace.append(step)

    def add_node(self, node_id: str, **attrs) -> None:
        key = str(node_id)
        if key not in self.nodes:
            self.nodes[key] = {"id": key, **attrs}
            self.adj[key] = []
            self._record("add_node", key, f"Added node {key}")
        else:
            self.nodes[key].update(attrs)

    def remove_node(self, node_id: str) -> bool:
        key = str(node_id)
        if key not in self.nodes:
            return False
        del self.nodes[key]
        del self.adj[key]
        for u in self.adj:
            self.adj[u] = [e for e in self.adj[u] if e["to"] != key]
        self._record("remove_node", key, f"Removed node {key}")
        return True

    def add_edge(self, src: str, dst: str, label: str = "", **attrs) -> None:
        u, v = str(src), str(dst)
        if u not in self.nodes:
            self.add_node(u)
        if v not in self.nodes:
            self.add_node(v)
        edge = {"to": v, "label": label, **attrs}
        if not any(e["to"] == v and e["label"] == label for e in self.adj[u]):
            self.adj[u].append(edge)
        if not self.directed:
            rev = {"to": u, "label": label, **attrs}
            if not any(e["to"] == u and e["label"] == label for e in self.adj[v]):
                self.adj[v].append(rev)
        self._record("add_edge", f"{u}->{v}", f"Added edge {u} -> {v} ({label or 'edge'})")

    def bfs(self, start: str) -> List[str]:
        start_key = str(start)
        if start_key not in self.nodes:
            return []
        visited: Set[str] = {start_key}
        q = Queue()
        q.enqueue(start_key)
        order: List[str] = []
        self._record("bfs_start", start_key, f"Starting BFS from {start_key}", queue=q.items(), visited=list(order))

        while not q.is_empty():
            curr = q.dequeue()
            order.append(curr)
            neighbors = [e["to"] for e in self.adj.get(curr, [])]
            for nb in neighbors:
                if nb not in visited:
                    visited.add(nb)
                    q.enqueue(nb)
            self._record(
                "bfs_visit",
                curr,
                f"Visited {curr}; frontier queue = {q.items()}",
                queue=q.items(),
                visited=list(order),
            )
        return order

    def dfs(self, start: str) -> List[str]:
        start_key = str(start)
        if start_key not in self.nodes:
            return []
        visited: Set[str] = set()
        st = Stack()
        st.push(start_key)
        order: List[str] = []
        self._record("dfs_start", start_key, f"Starting DFS from {start_key}", stack=st.items(), visited=list(order))

        while not st.is_empty():
            curr = st.pop()
            if curr in visited:
                continue
            visited.add(curr)
            order.append(curr)
            neighbors = [e["to"] for e in self.adj.get(curr, [])]
            for nb in reversed(neighbors):
                if nb not in visited:
                    st.push(nb)
            self._record(
                "dfs_visit",
                curr,
                f"Visited {curr}; stack = {st.items()}",
                stack=st.items(),
                visited=list(order),
            )
        return order

    def shortest_path(self, start: str, target: str) -> List[str]:
        u, v = str(start), str(target)
        if u not in self.nodes or v not in self.nodes:
            return []
        if u == v:
            return [u]
        visited: Set[str] = {u}
        parent: Dict[str, Optional[str]] = {u: None}
        q = Queue()
        q.enqueue(u)
        while not q.is_empty():
            curr = q.dequeue()
            for e in self.adj.get(curr, []):
                nb = e["to"]
                if nb not in visited:
                    visited.add(nb)
                    parent[nb] = curr
                    if nb == v:
                        path = []
                        cur_node: Optional[str] = v
                        while cur_node is not None:
                            path.append(cur_node)
                            cur_node = parent[cur_node]
                        path.reverse()
                        self._record("shortest_path", path, f"Shortest path {u} -> {v}: {' -> '.join(path)}")
                        return path
                    q.enqueue(nb)
        self._record("shortest_path_none", [u, v], f"No path from {u} to {v}")
        return []

    def connected_components(self) -> List[List[str]]:
        """Compute weakly connected components (treats directed edges as undirected)."""
        undir: Dict[str, Set[str]] = {k: set() for k in self.nodes}
        for u, edges in self.adj.items():
            for e in edges:
                v = e["to"]
                undir[u].add(v)
                if v in undir:
                    undir[v].add(u)
        visited: Set[str] = set()
        components: List[List[str]] = []
        for node in self.nodes:
            if node in visited:
                continue
            comp = []
            q = [node]
            visited.add(node)
            while q:
                c = q.pop(0)
                comp.append(c)
                for nb in undir[c]:
                    if nb not in visited:
                        visited.add(nb)
                        q.append(nb)
            components.append(sorted(comp))
        return components

    def has_cycle_directed(self) -> bool:
        """DFS 3-color cycle detection (0=unvisited, 1=visiting, 2=visited)."""
        state: Dict[str, int] = {}

        def _dfs(u: str) -> bool:
            state[u] = 1
            for e in self.adj.get(u, []):
                v = e["to"]
                if state.get(v, 0) == 1:
                    self._record("cycle_detected", f"{u}->{v}", f"Back-edge detected: {u} -> {v}")
                    return True
                if state.get(v, 0) == 0 and _dfs(v):
                    return True
            state[u] = 2
            return False

        for node in self.nodes:
            if state.get(node, 0) == 0:
                if _dfs(node):
                    return True
        return False

    def clear(self) -> None:
        self.nodes.clear()
        self.adj.clear()
        self._record("clear", None, "Cleared Graph")

    def to_dict(self) -> dict:
        edges = []
        seen = set()
        for u, elist in self.adj.items():
            for e in elist:
                key = (u, e["to"], e["label"]) if self.directed else (tuple(sorted((u, e["to"]))), e["label"])
                if key not in seen:
                    seen.add(key)
                    edges.append({"source": u, "target": e["to"], "label": e["label"], **{k: v for k, v in e.items() if k not in ("to", "label")}})
        return {
            "structure": "Adjacency List Graph",
            "directed": self.directed,
            "node_count": len(self.nodes),
            "edge_count": len(edges),
            "nodes": list(self.nodes.values()),
            "edges": edges,
        }

    def snapshot(self) -> dict:
        return self.to_dict()
