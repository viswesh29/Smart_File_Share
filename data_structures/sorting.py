"""Pure-Python Merge Sort and Quick Sort with comparison/swap counters and step traces."""
from typing import Any, Callable, Dict, List, Optional, Tuple


def merge_sort(
    items: List[Any],
    key: Optional[Callable[[Any], Any]] = None,
    reverse: bool = False,
    record_trace: bool = True,
) -> Tuple[List[Any], Dict[str, Any]]:
    """
    Merge Sort returning (sorted_list, stats) where stats includes comparisons,
    writes/moves, and optional step trace for visualization.
    """
    key_fn = key or (lambda x: x)
    arr = list(items)
    stats: Dict[str, Any] = {
        "algorithm": "Merge Sort",
        "comparisons": 0,
        "swaps": 0,
        "trace": [],
    }

    def _cmp(a: Any, b: Any) -> bool:
        stats["comparisons"] += 1
        ka, kb = key_fn(a), key_fn(b)
        return ka >= kb if reverse else ka <= kb

    def _merge(left: int, mid: int, right: int) -> None:
        left_part = arr[left : mid + 1]
        right_part = arr[mid + 1 : right + 1]
        i = j = 0
        k = left
        while i < len(left_part) and j < len(right_part):
            if _cmp(left_part[i], right_part[j]):
                arr[k] = left_part[i]
                i += 1
            else:
                arr[k] = right_part[j]
                j += 1
                stats["swaps"] += 1
            if record_trace:
                stats["trace"].append({
                    "op": "merge_write",
                    "indices": [k],
                    "array": list(arr),
                    "message": f"Placed element at index {k} during merge [{left}..{right}]",
                })
            k += 1
        while i < len(left_part):
            arr[k] = left_part[i]
            i += 1
            k += 1
            if record_trace:
                stats["trace"].append({
                    "op": "merge_tail",
                    "indices": [k - 1],
                    "array": list(arr),
                    "message": f"Copied remaining left element to index {k - 1}",
                })
        while j < len(right_part):
            arr[k] = right_part[j]
            j += 1
            k += 1
            if record_trace:
                stats["trace"].append({
                    "op": "merge_tail",
                    "indices": [k - 1],
                    "array": list(arr),
                    "message": f"Copied remaining right element to index {k - 1}",
                })

    def _sort(left: int, right: int) -> None:
        if left >= right:
            return
        mid = (left + right) // 2
        _sort(left, mid)
        _sort(mid + 1, right)
        _merge(left, mid, right)

    if len(arr) > 1:
        _sort(0, len(arr) - 1)
    return arr, stats


def quick_sort(
    items: List[Any],
    key: Optional[Callable[[Any], Any]] = None,
    reverse: bool = False,
    record_trace: bool = True,
) -> Tuple[List[Any], Dict[str, Any]]:
    """
    Quick Sort (Lomuto/Hoare-safe median-of-three pivot to avoid worst-case on sorted input)
    returning (sorted_list, stats).
    """
    key_fn = key or (lambda x: x)
    arr = list(items)
    stats: Dict[str, Any] = {
        "algorithm": "Quick Sort",
        "comparisons": 0,
        "swaps": 0,
        "trace": [],
    }

    def _should_come_before(a: Any, pivot_val: Any) -> bool:
        stats["comparisons"] += 1
        ka = key_fn(a)
        return ka > pivot_val if reverse else ka < pivot_val

    def _partition(low: int, high: int) -> int:
        mid = (low + high) // 2
        # Median-of-three pivot selection moved to high
        piv_candidates = [(key_fn(arr[low]), low), (key_fn(arr[mid]), mid), (key_fn(arr[high]), high)]
        piv_candidates.sort(key=lambda x: x[0])
        piv_idx = piv_candidates[1][1]
        if piv_idx != high:
            arr[piv_idx], arr[high] = arr[high], arr[piv_idx]
            stats["swaps"] += 1

        pivot_val = key_fn(arr[high])
        i = low - 1
        for j in range(low, high):
            if _should_come_before(arr[j], pivot_val):
                i += 1
                if i != j:
                    arr[i], arr[j] = arr[j], arr[i]
                    stats["swaps"] += 1
                    if record_trace:
                        stats["trace"].append({
                            "op": "swap",
                            "indices": [i, j],
                            "pivot": high,
                            "array": list(arr),
                            "message": f"Swapped indices {i} and {j} around pivot at {high}",
                        })
        if i + 1 != high:
            arr[i + 1], arr[high] = arr[high], arr[i + 1]
            stats["swaps"] += 1
        if record_trace:
            stats["trace"].append({
                "op": "pivot_place",
                "indices": [i + 1],
                "array": list(arr),
                "message": f"Placed pivot at final index {i + 1}",
            })
        return i + 1

    # Explicit stack avoids recursion limit on large arrays
    if len(arr) > 1:
        stack = [(0, len(arr) - 1)]
        while stack:
            lo, hi = stack.pop()
            if lo < hi:
                p = _partition(lo, hi)
                stack.append((lo, p - 1))
                stack.append((p + 1, hi))

    return arr, stats
