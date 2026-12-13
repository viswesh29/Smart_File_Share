"""Pure-Python Binary Search and Linear Search with comparison counters and step traces."""
from typing import Any, Callable, Dict, List, Optional, Tuple


def linear_search(
    items: List[Any],
    target: Any,
    key: Optional[Callable[[Any], Any]] = None,
    record_trace: bool = True,
) -> Tuple[int, Dict[str, Any]]:
    """Linear Search scanning sequentially; returns (index_or_-1, stats)."""
    key_fn = key or (lambda x: x)
    stats: Dict[str, Any] = {
        "algorithm": "Linear Search",
        "comparisons": 0,
        "found_index": -1,
        "trace": [],
    }
    for idx, item in enumerate(items):
        stats["comparisons"] += 1
        val = key_fn(item)
        matched = val == target
        if record_trace:
            stats["trace"].append({
                "op": "check",
                "index": idx,
                "value": val,
                "matched": matched,
                "message": f"Checked index {idx} ({val!r}) == {target!r}: {'MATCH' if matched else 'no'}",
            })
        if matched:
            stats["found_index"] = idx
            return idx, stats
    return -1, stats


def binary_search(
    sorted_items: List[Any],
    target: Any,
    key: Optional[Callable[[Any], Any]] = None,
    record_trace: bool = True,
) -> Tuple[int, Dict[str, Any]]:
    """Binary Search on an ascending sorted list; returns (index_or_-1, stats)."""
    key_fn = key or (lambda x: x)
    stats: Dict[str, Any] = {
        "algorithm": "Binary Search",
        "comparisons": 0,
        "found_index": -1,
        "trace": [],
    }
    low = 0
    high = len(sorted_items) - 1
    while low <= high:
        mid = (low + high) // 2
        val = key_fn(sorted_items[mid])
        stats["comparisons"] += 1
        if val == target:
            stats["found_index"] = mid
            if record_trace:
                stats["trace"].append({
                    "op": "found",
                    "low": low,
                    "mid": mid,
                    "high": high,
                    "value": val,
                    "message": f"Found {target!r} at mid={mid} (range [{low}..{high}])",
                })
            return mid, stats
        elif val < target:
            if record_trace:
                stats["trace"].append({
                    "op": "go_right",
                    "low": low,
                    "mid": mid,
                    "high": high,
                    "value": val,
                    "message": f"mid={mid} ({val!r}) < {target!r}; narrowing to [{mid + 1}..{high}]",
                })
            low = mid + 1
        else:
            if record_trace:
                stats["trace"].append({
                    "op": "go_left",
                    "low": low,
                    "mid": mid,
                    "high": high,
                    "value": val,
                    "message": f"mid={mid} ({val!r}) > {target!r}; narrowing to [{low}..{mid - 1}]",
                })
            high = mid - 1
    return -1, stats
