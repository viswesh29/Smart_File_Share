"""Pure-Python LIFO Stack with operation trace recording."""
from typing import Any, List, Optional


class Stack:
    """Last-In-First-Out (LIFO) Stack supporting push, pop, peek, and undo/recycle snapshots."""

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

    def push(self, item: Any) -> None:
        if self.max_size is not None and len(self._items) >= self.max_size:
            evicted = self._items.pop(0)
            self._record("evict_bottom", evicted, f"Max size {self.max_size} reached; evicted oldest {evicted!r}")
        self._items.append(item)
        self._record("push", item, f"Pushed {item!r} onto top of stack (size={len(self._items)})")

    def pop(self) -> Any:
        if not self._items:
            self._record("pop_empty", None, "Cannot pop: stack is empty")
            raise IndexError("Pop from empty stack")
        item = self._items.pop()
        self._record("pop", item, f"Popped {item!r} from top of stack (size={len(self._items)})")
        return item

    def peek(self) -> Any:
        if not self._items:
            self._record("peek_empty", None, "Stack is empty; peek returned None")
            return None
        top = self._items[-1]
        self._record("peek", top, f"Peeked top element {top!r}")
        return top

    def is_empty(self) -> bool:
        return len(self._items) == 0

    def clear(self) -> None:
        self._items.clear()
        self._record("clear", None, "Cleared all elements from stack")

    def items(self) -> List[Any]:
        return list(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def to_dict(self) -> dict:
        return {
            "structure": "Stack (LIFO)",
            "size": len(self._items),
            "top": self._items[-1] if self._items else None,
            "items": list(self._items),
        }

    def snapshot(self) -> dict:
        return self.to_dict()
