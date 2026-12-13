"""Pure-Python Singly Linked List and Doubly Linked List with operation traces."""
from typing import Any, List, Optional


class SinglyNode:
    def __init__(self, value: Any) -> None:
        self.value = value
        self.next: Optional["SinglyNode"] = None


class SinglyLinkedList:
    """Singly Linked List supporting prepend, append, insert_at, delete, search, and traversal."""

    def __init__(self) -> None:
        self.head: Optional[SinglyNode] = None
        self.size = 0
        self.trace: List[dict] = []

    def _record(self, op: str, element: Any, message: str, **extra) -> None:
        step = {"op": op, "element": element, "message": message, "state": self.to_list()}
        step.update(extra)
        self.trace.append(step)

    def prepend(self, value: Any) -> None:
        node = SinglyNode(value)
        node.next = self.head
        self.head = node
        self.size += 1
        self._record("prepend", value, f"Inserted {value!r} at head (size={self.size})")

    def append(self, value: Any) -> None:
        node = SinglyNode(value)
        if self.head is None:
            self.head = node
        else:
            curr = self.head
            while curr.next is not None:
                curr = curr.next
            curr.next = node
        self.size += 1
        self._record("append", value, f"Appended {value!r} at tail (size={self.size})")

    def insert_at(self, index: int, value: Any) -> None:
        if index < 0 or index > self.size:
            raise IndexError("Index out of range")
        if index == 0:
            self.prepend(value)
            return
        curr = self.head
        for _ in range(index - 1):
            curr = curr.next
        node = SinglyNode(value)
        node.next = curr.next
        curr.next = node
        self.size += 1
        self._record("insert_at", value, f"Inserted {value!r} at index {index}")

    def delete(self, value: Any) -> bool:
        curr = self.head
        prev = None
        idx = 0
        while curr is not None:
            if curr.value == value:
                if prev is None:
                    self.head = curr.next
                else:
                    prev.next = curr.next
                self.size -= 1
                self._record("delete", value, f"Deleted {value!r} at index {idx}")
                return True
            prev = curr
            curr = curr.next
            idx += 1
        self._record("delete_miss", value, f"Value {value!r} not found in list")
        return False

    def search(self, value: Any) -> int:
        curr = self.head
        idx = 0
        while curr is not None:
            if curr.value == value:
                self._record("search_hit", value, f"Found {value!r} at index {idx}", index=idx)
                return idx
            curr = curr.next
            idx += 1
        self._record("search_miss", value, f"Value {value!r} not found", index=-1)
        return -1

    def to_list(self) -> List[Any]:
        res = []
        curr = self.head
        while curr is not None:
            res.append(curr.value)
            curr = curr.next
        return res

    def clear(self) -> None:
        self.head = None
        self.size = 0
        self._record("clear", None, "Cleared SinglyLinkedList")

    def __len__(self) -> int:
        return self.size

    def to_dict(self) -> dict:
        return {
            "structure": "Singly Linked List",
            "size": self.size,
            "head": self.head.value if self.head else None,
            "items": self.to_list(),
        }

    def snapshot(self) -> dict:
        return self.to_dict()


class DoublyNode:
    def __init__(self, value: Any) -> None:
        self.value = value
        self.prev: Optional["DoublyNode"] = None
        self.next: Optional["DoublyNode"] = None


class DoublyLinkedList:
    """Doubly Linked List with O(1) head/tail operations and Prev/Next cursor navigation."""

    def __init__(self, max_size: Optional[int] = None) -> None:
        self.head: Optional[DoublyNode] = None
        self.tail: Optional[DoublyNode] = None
        self.cursor: Optional[DoublyNode] = None
        self.size = 0
        self.max_size = max_size
        self.trace: List[dict] = []

    def _record(self, op: str, element: Any, message: str, **extra) -> None:
        step = {
            "op": op,
            "element": element,
            "message": message,
            "state": self.to_list(),
            "cursor": self.cursor.value if self.cursor else None,
        }
        step.update(extra)
        self.trace.append(step)

    def prepend(self, value: Any) -> DoublyNode:
        node = DoublyNode(value)
        if self.head is None:
            self.head = self.tail = node
        else:
            node.next = self.head
            self.head.prev = node
            self.head = node
        self.cursor = self.head
        self.size += 1
        if self.max_size is not None and self.size > self.max_size:
            self.pop_tail()
        self._record("prepend", value, f"Added {value!r} at head (MRU)")
        return node

    def append(self, value: Any) -> DoublyNode:
        node = DoublyNode(value)
        if self.tail is None:
            self.head = self.tail = node
        else:
            node.prev = self.tail
            self.tail.next = node
            self.tail = node
        if self.cursor is None:
            self.cursor = self.head
        self.size += 1
        if self.max_size is not None and self.size > self.max_size:
            self.pop_head()
        self._record("append", value, f"Appended {value!r} at tail")
        return node

    def pop_head(self) -> Any:
        if self.head is None:
            raise IndexError("Pop from empty DoublyLinkedList")
        val = self.head.value
        if self.cursor is self.head:
            self.cursor = self.head.next
        if self.head is self.tail:
            self.head = self.tail = None
        else:
            self.head = self.head.next
            self.head.prev = None
        self.size -= 1
        self._record("pop_head", val, f"Removed head {val!r}")
        return val

    def pop_tail(self) -> Any:
        if self.tail is None:
            raise IndexError("Pop from empty DoublyLinkedList")
        val = self.tail.value
        if self.cursor is self.tail:
            self.cursor = self.tail.prev
        if self.head is self.tail:
            self.head = self.tail = None
        else:
            self.tail = self.tail.prev
            self.tail.next = None
        self.size -= 1
        self._record("pop_tail", val, f"Removed tail {val!r}")
        return val

    def remove(self, predicate_or_value: Any) -> bool:
        curr = self.head
        is_fn = callable(predicate_or_value)
        while curr is not None:
            matched = predicate_or_value(curr.value) if is_fn else (curr.value == predicate_or_value)
            if matched:
                val = curr.value
                if curr.prev:
                    curr.prev.next = curr.next
                else:
                    self.head = curr.next
                if curr.next:
                    curr.next.prev = curr.prev
                else:
                    self.tail = curr.prev
                if self.cursor is curr:
                    self.cursor = curr.next or curr.prev
                self.size -= 1
                self._record("remove", val, f"Removed {val!r} and relinked prev/next pointers")
                return True
            curr = curr.next
        return False

    def move_to_front(self, predicate_or_value: Any) -> bool:
        curr = self.head
        is_fn = callable(predicate_or_value)
        while curr is not None:
            matched = predicate_or_value(curr.value) if is_fn else (curr.value == predicate_or_value)
            if matched:
                if curr is not self.head:
                    if curr.prev:
                        curr.prev.next = curr.next
                    if curr.next:
                        curr.next.prev = curr.prev
                    if curr is self.tail:
                        self.tail = curr.prev
                    curr.prev = None
                    curr.next = self.head
                    if self.head:
                        self.head.prev = curr
                    self.head = curr
                self.cursor = self.head
                self._record("move_to_front", curr.value, f"Moved {curr.value!r} to head")
                return True
            curr = curr.next
        return False

    def move_next(self) -> Any:
        if self.cursor and self.cursor.next:
            self.cursor = self.cursor.next
            self._record("move_next", self.cursor.value, f"Cursor moved next to {self.cursor.value!r}")
            return self.cursor.value
        return self.cursor.value if self.cursor else None

    def move_prev(self) -> Any:
        if self.cursor and self.cursor.prev:
            self.cursor = self.cursor.prev
            self._record("move_prev", self.cursor.value, f"Cursor moved prev to {self.cursor.value!r}")
            return self.cursor.value
        return self.cursor.value if self.cursor else None

    def to_list(self) -> List[Any]:
        res = []
        curr = self.head
        while curr is not None:
            res.append(curr.value)
            curr = curr.next
        return res

    def to_reverse_list(self) -> List[Any]:
        res = []
        curr = self.tail
        while curr is not None:
            res.append(curr.value)
            curr = curr.prev
        return res

    def clear(self) -> None:
        self.head = self.tail = self.cursor = None
        self.size = 0
        self._record("clear", None, "Cleared DoublyLinkedList")

    def __len__(self) -> int:
        return self.size

    def to_dict(self) -> dict:
        return {
            "structure": "Doubly Linked List",
            "size": self.size,
            "head": self.head.value if self.head else None,
            "tail": self.tail.value if self.tail else None,
            "cursor": self.cursor.value if self.cursor else None,
            "items": self.to_list(),
        }

    def snapshot(self) -> dict:
        return self.to_dict()
