"""Pure-Python Separate-Chaining HashMap with dynamic resizing and collision tracking."""
from typing import Any, Iterator, List, Optional, Tuple


class HashMap:
    """Custom HashMap using polynomial/built-in hash compression, separate chaining, and auto-resize."""

    def __init__(self, initial_capacity: int = 8, load_factor_threshold: float = 0.75) -> None:
        self.capacity = max(4, initial_capacity)
        self.load_factor_threshold = load_factor_threshold
        self._buckets: List[List[Tuple[Any, Any]]] = [[] for _ in range(self.capacity)]
        self.size = 0
        self.collision_count = 0
        self.resize_count = 0
        self.trace: List[dict] = []

    def _record(self, op: str, key: Any, message: str, **extra) -> None:
        step = {
            "op": op,
            "element": key,
            "message": message,
            "size": self.size,
            "capacity": self.capacity,
            "load_factor": round(self.load_factor, 3),
            "collisions": self.collision_count,
        }
        step.update(extra)
        self.trace.append(step)

    @property
    def load_factor(self) -> float:
        return self.size / self.capacity if self.capacity else 0.0

    def _hash_index(self, key: Any, cap: Optional[int] = None) -> int:
        target_cap = cap or self.capacity
        # Deterministic polynomial hash for strings so Lab displays consistent bucket indices
        if isinstance(key, str):
            h = 0
            for ch in key:
                h = (h * 31 + ord(ch)) & 0x7FFFFFFF
            return h % target_cap
        return (hash(key) & 0x7FFFFFFF) % target_cap

    def _resize(self, new_capacity: int) -> None:
        old_buckets = self._buckets
        self.capacity = new_capacity
        self._buckets = [[] for _ in range(self.capacity)]
        self.resize_count += 1
        old_size = self.size
        self.size = 0
        for bucket in old_buckets:
            for k, v in bucket:
                idx = self._hash_index(k)
                self._buckets[idx].append((k, v))
                self.size += 1
        self._record(
            "resize",
            None,
            f"Load factor exceeded {self.load_factor_threshold}; resized buckets to {self.capacity} (rehashed {old_size} entries)",
        )

    def put(self, key: Any, value: Any) -> None:
        if (self.size + 1) / self.capacity > self.load_factor_threshold:
            self._resize(self.capacity * 2)

        idx = self._hash_index(key)
        bucket = self._buckets[idx]
        for i, (k, _v) in enumerate(bucket):
            if k == key:
                bucket[i] = (key, value)
                self._record("update", key, f"Updated key {key!r} in bucket {idx}", bucket=idx)
                return

        if len(bucket) > 0:
            self.collision_count += 1
            self._record(
                "collision_insert",
                key,
                f"Collision at bucket {idx} (chain length {len(bucket)+1}); chained {key!r}",
                bucket=idx,
            )
        else:
            self._record("insert", key, f"Inserted {key!r} into empty bucket {idx}", bucket=idx)
        bucket.append((key, value))
        self.size += 1

    def get(self, key: Any, default: Any = None) -> Any:
        idx = self._hash_index(key)
        bucket = self._buckets[idx]
        for k, v in bucket:
            if k == key:
                self._record("get_hit", key, f"Found {key!r} in bucket {idx}", bucket=idx)
                return v
        self._record("get_miss", key, f"Key {key!r} not in bucket {idx}", bucket=idx)
        return default

    def delete(self, key: Any) -> bool:
        idx = self._hash_index(key)
        bucket = self._buckets[idx]
        for i, (k, _v) in enumerate(bucket):
            if k == key:
                bucket.pop(i)
                self.size -= 1
                self._record("delete", key, f"Deleted {key!r} from bucket {idx}", bucket=idx)
                return True
        self._record("delete_miss", key, f"Cannot delete {key!r}: not found", bucket=idx)
        return False

    def contains(self, key: Any) -> bool:
        idx = self._hash_index(key)
        return any(k == key for k, _ in self._buckets[idx])

    def keys(self) -> List[Any]:
        return [k for bucket in self._buckets for k, _ in bucket]

    def items(self) -> List[Tuple[Any, Any]]:
        return [(k, v) for bucket in self._buckets for k, v in bucket]

    def clear(self) -> None:
        self._buckets = [[] for _ in range(self.capacity)]
        self.size = 0
        self.collision_count = 0
        self._record("clear", None, "Cleared HashMap")

    def __len__(self) -> int:
        return self.size

    def __contains__(self, key: Any) -> bool:
        return self.contains(key)

    def __iter__(self) -> Iterator[Any]:
        return iter(self.keys())

    def to_dict(self) -> dict:
        return {
            "structure": "HashMap (Separate Chaining)",
            "size": self.size,
            "capacity": self.capacity,
            "load_factor": round(self.load_factor, 3),
            "collision_count": self.collision_count,
            "resize_count": self.resize_count,
            "buckets": [
                [{"key": str(k), "value": v} for k, v in bucket]
                for bucket in self._buckets
            ],
        }

    def snapshot(self) -> dict:
        return self.to_dict()
