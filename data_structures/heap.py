"""Pure-Python Binary Min-Heap and Priority Queue with full sift-up/sift-down traces."""
from typing import Any, Callable, List, Optional, Tuple


class MinHeap:
    """Binary Min-Heap storing items keyed by a comparison key or natural order."""

    def __init__(self, key: Optional[Callable[[Any], Any]] = None) -> None:
        self._heap: List[Any] = []
        self._key = key or (lambda x: x)
        self.trace: List[dict] = []

    def _record(self, op: str, element: Any, message: str, **extra) -> None:
        step = {
            "op": op,
            "element": element,
            "message": message,
            "heap": list(self._heap),
        }
        step.update(extra)
        self.trace.append(step)

    def _k(self, item: Any) -> Any:
        return self._key(item)

    def push(self, item: Any) -> None:
        self._heap.append(item)
        idx = len(self._heap) - 1
        self._record("insert", item, f"Appended {item!r} at index {idx}", index=idx)
        self._sift_up(idx)

    def _sift_up(self, idx: int) -> None:
        while idx > 0:
            parent = (idx - 1) // 2
            cur_val = self._heap[idx]
            par_val = self._heap[parent]
            if self._k(cur_val) < self._k(par_val):
                self._heap[idx], self._heap[parent] = self._heap[parent], self._heap[idx]
                self._record(
                    "sift_up_swap",
                    cur_val,
                    f"Swapped {cur_val!r} (idx {idx}) with parent {par_val!r} (idx {parent})",
                    indices=[idx, parent],
                )
                idx = parent
            else:
                self._record(
                    "sift_up_stop",
                    cur_val,
                    f"Heap property satisfied: {cur_val!r} >= parent {par_val!r}",
                    indices=[idx, parent],
                )
                break

    def _sift_down(self, idx: int) -> None:
        n = len(self._heap)
        while True:
            left = 2 * idx + 1
            right = 2 * idx + 2
            smallest = idx
            if left < n and self._k(self._heap[left]) < self._k(self._heap[smallest]):
                smallest = left
            if right < n and self._k(self._heap[right]) < self._k(self._heap[smallest]):
                smallest = right
            if smallest != idx:
                a, b = self._heap[idx], self._heap[smallest]
                self._heap[idx], self._heap[smallest] = self._heap[smallest], self._heap[idx]
                self._record(
                    "sift_down_swap",
                    a,
                    f"Swapped {a!r} (idx {idx}) with smaller child {b!r} (idx {smallest})",
                    indices=[idx, smallest],
                )
                idx = smallest
            else:
                break

    def build_heap(self, items: List[Any]) -> None:
        self._heap = list(items)
        self._record("build_start", None, f"Building Min-Heap from {len(self._heap)} items (Floyd O(n) heapify)")
        for i in range((len(self._heap) // 2) - 1, -1, -1):
            self._sift_down(i)

    def peek(self) -> Any:
        return self._heap[0] if self._heap else None

    def extract_min(self) -> Any:
        if not self._heap:
            self._record("extract_empty", None, "Heap is empty")
            raise IndexError("Extract from empty MinHeap")
        min_item = self._heap[0]
        last = self._heap.pop()
        if self._heap:
            self._heap[0] = last
            self._record("extract_min", min_item, f"Extracted min {min_item!r}; moved {last!r} to root")
            self._sift_down(0)
        else:
            self._record("extract_min", min_item, f"Extracted last item {min_item!r}")
        return min_item

    def to_sorted_list(self) -> List[Any]:
        clone = MinHeap(key=self._key)
        clone._heap = list(self._heap)
        out = []
        while clone._heap:
            out.append(clone.extract_min())
        return out

    def clear(self) -> None:
        self._heap.clear()
        self._record("clear", None, "Cleared Min-Heap")

    def __len__(self) -> int:
        return len(self._heap)

    def to_dict(self) -> dict:
        return {
            "structure": "Binary Min-Heap",
            "size": len(self._heap),
            "min": self._heap[0] if self._heap else None,
            "array": list(self._heap),
        }

    def snapshot(self) -> dict:
        return self.to_dict()


class PriorityQueue:
    """
    Min-Priority Queue with FIFO tie-breaking: lower priority number = higher urgency.
    Stores tuples (priority, seq, payload).
    """

    def __init__(self) -> None:
        self._seq = 0
        self._heap = MinHeap(key=lambda entry: (entry[0], entry[1]))
        self.trace: List[dict] = self._heap.trace

    def enqueue(self, priority: int, item: Any, label: Optional[str] = None) -> int:
        self._seq += 1
        entry = (int(priority), self._seq, item, label)
        self._heap.push(entry)
        return self._seq

    def dequeue(self) -> Tuple[int, Any]:
        if len(self._heap) == 0:
            raise IndexError("Dequeue from empty PriorityQueue")
        prio, _seq, item, _label = self._heap.extract_min()
        return prio, item

    def peek(self) -> Optional[Tuple[int, Any]]:
        top = self._heap.peek()
        if top is None:
            return None
        return top[0], top[2]

    def ordered_items(self) -> List[dict]:
        items = self._heap.to_sorted_list()
        return [
            {"priority": p, "seq": s, "item": it, "label": lbl}
            for (p, s, it, lbl) in items
        ]

    def clear(self) -> None:
        self._seq = 0
        self._heap.clear()

    def __len__(self) -> int:
        return len(self._heap)

    def to_dict(self) -> dict:
        ordered = self.ordered_items()
        return {
            "structure": "Heap Priority Queue",
            "size": len(self._heap),
            "next_item": ordered[0] if ordered else None,
            "heap_array": [
                {"priority": e[0], "seq": e[1], "item": e[2], "label": e[3]}
                for e in self._heap._heap
            ],
            "ordered": ordered,
        }

    def snapshot(self) -> dict:
        return self.to_dict()
