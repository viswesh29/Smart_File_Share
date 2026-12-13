"""Pure-Python O(1) LRU Cache using HashMap + Doubly Linked List."""
from typing import Any, Dict, List, Optional


class _LRUNode:
    def __init__(self, key: Any, value: Any) -> None:
        self.key = key
        self.value = value
        self.prev: Optional["_LRUNode"] = None
        self.next: Optional["_LRUNode"] = None


class LRUCache:
    """Least Recently Used Cache with O(1) get/put and hit/miss counters."""

    def __init__(self, capacity: int = 256) -> None:
        if capacity <= 0:
            raise ValueError("Capacity must be positive")
        self.capacity = capacity
        self._map: Dict[Any, _LRUNode] = {}
        self.head = _LRUNode(None, None)  # sentinel MRU
        self.tail = _LRUNode(None, None)  # sentinel LRU
        self.head.next = self.tail
        self.tail.prev = self.head
        self.hits = 0
        self.misses = 0
        self.trace: List[dict] = []

    def _remove_node(self, node: _LRUNode) -> None:
        prev_n, next_n = node.prev, node.next
        if prev_n:
            prev_n.next = next_n
        if next_n:
            next_n.prev = prev_n

    def _add_front(self, node: _LRUNode) -> None:
        first = self.head.next
        node.prev = self.head
        node.next = first
        self.head.next = node
        if first:
            first.prev = node

    def get(self, key: Any, default: Any = None) -> Any:
        node = self._map.get(key)
        if node is None:
            self.misses += 1
            return default
        self.hits += 1
        self._remove_node(node)
        self._add_front(node)
        return node.value

    def put(self, key: Any, value: Any) -> None:
        node = self._map.get(key)
        if node is not None:
            node.value = value
            self._remove_node(node)
            self._add_front(node)
            return
        if len(self._map) >= self.capacity:
            lru = self.tail.prev
            if lru and lru is not self.head:
                self._remove_node(lru)
                self._map.pop(lru.key, None)
        new_node = _LRUNode(key, value)
        self._map[key] = new_node
        self._add_front(new_node)

    def invalidate_prefix(self, prefix: str) -> None:
        to_del = [k for k in self._map if str(k).startswith(prefix)]
        for k in to_del:
            node = self._map.pop(k)
            self._remove_node(node)

    def clear(self) -> None:
        self._map.clear()
        self.head.next = self.tail
        self.tail.prev = self.head
        self.hits = 0
        self.misses = 0

    def __len__(self) -> int:
        return len(self._map)

    def to_dict(self) -> dict:
        keys = []
        curr = self.head.next
        while curr and curr is not self.tail:
            keys.append(str(curr.key))
            curr = curr.next
        return {
            "structure": "LRU Cache (HashMap + Doubly Linked List)",
            "capacity": self.capacity,
            "size": len(self._map),
            "hits": self.hits,
            "misses": self.misses,
            "mru_to_lru_keys": keys[:25],
        }

    def snapshot(self) -> dict:
        return self.to_dict()
