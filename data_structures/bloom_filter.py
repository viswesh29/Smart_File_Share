"""Pure-Python Bloom Filter for probabilistic fast negative membership checks."""
import hashlib
from typing import List


class BloomFilter:
    """Bit-array Bloom Filter using k salted SHA-256 hash slices."""

    def __init__(self, bit_size: int = 1024, num_hashes: int = 4) -> None:
        self.bit_size = max(16, bit_size)
        self.num_hashes = max(1, num_hashes)
        self._bits: List[int] = [0] * self.bit_size
        self.item_count = 0
        self.trace: List[dict] = []

    def _positions(self, item: str) -> List[int]:
        positions = []
        raw = str(item).encode("utf-8")
        for i in range(self.num_hashes):
            digest = hashlib.sha256(f"{i}:".encode("utf-8") + raw).hexdigest()
            positions.append(int(digest[:12], 16) % self.bit_size)
        return positions

    def add(self, item: str) -> List[int]:
        pos = self._positions(item)
        for p in pos:
            self._bits[p] = 1
        self.item_count += 1
        self.trace.append({"op": "add", "element": item, "positions": pos, "message": f"Set bits {pos} for {item!r}"})
        return pos

    def might_contain(self, item: str) -> bool:
        pos = self._positions(item)
        res = all(self._bits[p] == 1 for p in pos)
        self.trace.append({
            "op": "check",
            "element": item,
            "positions": pos,
            "result": res,
            "message": f"Checked bits {pos} for {item!r}: {'MAYBE PRESENT' if res else 'DEFINITELY ABSENT'}",
        })
        return res

    def clear(self) -> None:
        self._bits = [0] * self.bit_size
        self.item_count = 0

    def to_dict(self) -> dict:
        ones = sum(self._bits)
        return {
            "structure": "Bloom Filter",
            "bit_size": self.bit_size,
            "num_hashes": self.num_hashes,
            "item_count": self.item_count,
            "bits_set": ones,
            "fill_ratio": round(ones / self.bit_size, 3),
        }

    def snapshot(self) -> dict:
        return self.to_dict()
