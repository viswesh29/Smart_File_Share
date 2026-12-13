"""Pure-Python Queue and CircularQueue implementations with operation traces."""
from typing import Any, List, Optional


class Queue:
    """First-In-First-Out (FIFO) Queue."""

    def __init__(self, max_size: Optional[int] = None) -> None:
        self._items: List[Any] = []
        self.max_size = max_size
        self.trace: List[dict] = []

    def _record(self, op: str, element: Any, message: str, **extra) -> None:
        step = {
            "op": op,
            "element": element,
            "message": message,
            "state": list(self._items),
        }
        step.update(extra)
        self.trace.append(step)

    def enqueue(self, item: Any) -> None:
        if self.max_size is not None and len(self._items) >= self.max_size:
            dropped = self._items.pop(0)
            self._record("evict_front", dropped, f"Bounded queue full; dropped oldest {dropped!r}")
        self._items.append(item)
        self._record("enqueue", item, f"Enqueued {item!r} at rear (size={len(self._items)})")

    def dequeue(self) -> Any:
        if not self._items:
            self._record("dequeue_empty", None, "Cannot dequeue: queue is empty")
            raise IndexError("Dequeue from empty queue")
        item = self._items.pop(0)
        self._record("dequeue", item, f"Dequeued {item!r} from front (size={len(self._items)})")
        return item

    def peek(self) -> Any:
        if not self._items:
            return None
        front = self._items[0]
        self._record("peek", front, f"Front element is {front!r}")
        return front

    def is_empty(self) -> bool:
        return len(self._items) == 0

    def clear(self) -> None:
        self._items.clear()
        self._record("clear", None, "Cleared queue")

    def items(self) -> List[Any]:
        return list(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def to_dict(self) -> dict:
        return {
            "structure": "Queue (FIFO)",
            "size": len(self._items),
            "front": self._items[0] if self._items else None,
            "rear": self._items[-1] if self._items else None,
            "items": list(self._items),
        }

    def snapshot(self) -> dict:
        return self.to_dict()


class CircularQueue:
    """Fixed-capacity Circular Queue with head/tail wrap-around and overwrite tracking."""

    def __init__(self, capacity: int = 10, overwrite_on_full: bool = True) -> None:
        if capacity <= 0:
            raise ValueError("Capacity must be positive")
        self.capacity = capacity
        self.overwrite_on_full = overwrite_on_full
        self._buffer: List[Optional[Any]] = [None] * capacity
        self.head = 0
        self.tail = 0
        self.count = 0
        self.overwritten_count = 0
        self.last_overwritten_index: Optional[int] = None
        self.trace: List[dict] = []

    def _record(self, op: str, element: Any, message: str, **extra) -> None:
        step = {
            "op": op,
            "element": element,
            "message": message,
            "head": self.head,
            "tail": self.tail,
            "count": self.count,
            "buffer": list(self._buffer),
            "overwritten_index": self.last_overwritten_index,
        }
        step.update(extra)
        self.trace.append(step)

    def is_full(self) -> bool:
        return self.count == self.capacity

    def is_empty(self) -> bool:
        return self.count == 0

    def enqueue(self, item: Any) -> Optional[Any]:
        overwritten = None
        self.last_overwritten_index = None
        if self.is_full():
            if not self.overwrite_on_full:
                self._record("enqueue_full", item, "CircularQueue is full; rejected enqueue")
                raise OverflowError("CircularQueue is full")
            overwritten = self._buffer[self.head]
            self.last_overwritten_index = self.head
            self._buffer[self.head] = item
            self.head = (self.head + 1) % self.capacity
            self.tail = (self.tail + 1) % self.capacity
            self.overwritten_count += 1
            self._record(
                "overwrite",
                item,
                f"Buffer full at index {self.last_overwritten_index}: overwrote {overwritten!r} with {item!r}, head & tail wrapped",
                overwritten=overwritten,
            )
            return overwritten

        slot = self.tail
        self._buffer[slot] = item
        self.tail = (self.tail + 1) % self.capacity
        self.count += 1
        self._record("enqueue", item, f"Inserted {item!r} at slot {slot}, tail -> {self.tail}")
        return None

    def dequeue(self) -> Any:
        if self.is_empty():
            self._record("dequeue_empty", None, "CircularQueue is empty")
            raise IndexError("Dequeue from empty CircularQueue")
        slot = self.head
        item = self._buffer[slot]
        self._buffer[slot] = None
        self.head = (self.head + 1) % self.capacity
        self.count -= 1
        self.last_overwritten_index = None
        self._record("dequeue", item, f"Dequeued {item!r} from slot {slot}, head -> {self.head}")
        return item

    def peek(self) -> Any:
        if self.is_empty():
            return None
        return self._buffer[self.head]

    def ordered_items(self) -> List[Any]:
        result = []
        for i in range(self.count):
            idx = (self.head + i) % self.capacity
            result.append(self._buffer[idx])
        return result

    def clear(self) -> None:
        self._buffer = [None] * self.capacity
        self.head = 0
        self.tail = 0
        self.count = 0
        self.last_overwritten_index = None
        self._record("clear", None, "Cleared CircularQueue")

    def __len__(self) -> int:
        return self.count

    def to_dict(self) -> dict:
        return {
            "structure": "Circular Queue",
            "capacity": self.capacity,
            "count": self.count,
            "head": self.head,
            "tail": self.tail,
            "overwritten_count": self.overwritten_count,
            "last_overwritten_index": self.last_overwritten_index,
            "buffer": list(self._buffer),
            "ordered": self.ordered_items(),
        }

    def snapshot(self) -> dict:
        return self.to_dict()
