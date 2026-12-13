"""Pure-Python HashSet built over separate-chaining buckets."""
from typing import Any, Iterator, List
from data_structures.hashmap import HashMap


class HashSet:
    """Custom HashSet with add, remove, contains, union, intersection, and trace."""

    def __init__(self, initial_capacity: int = 8) -> None:
        self._map = HashMap(initial_capacity=initial_capacity)
        self.trace = self._map.trace

    def add(self, item: Any) -> bool:
        if item in self._map:
            return False
        self._map.put(item, True)
        return True

    def remove(self, item: Any) -> bool:
        return self._map.delete(item)

    def contains(self, item: Any) -> bool:
        return self._map.contains(item)

    def union(self, other: "HashSet") -> "HashSet":
        res = HashSet(max(self._map.capacity, other._map.capacity))
        for x in self:
            res.add(x)
        for x in other:
            res.add(x)
        return res

    def intersection(self, other: "HashSet") -> "HashSet":
        res = HashSet()
        for x in self:
            if other.contains(x):
                res.add(x)
        return res

    def items(self) -> List[Any]:
        return self._map.keys()

    def clear(self) -> None:
        self._map.clear()

    def __len__(self) -> int:
        return len(self._map)

    def __contains__(self, item: Any) -> bool:
        return self.contains(item)

    def __iter__(self) -> Iterator[Any]:
        return iter(self._map.keys())

    def to_dict(self) -> dict:
        data = self._map.to_dict()
        data["structure"] = "HashSet"
        data["items"] = self.items()
        return data

    def snapshot(self) -> dict:
        return self.to_dict()
