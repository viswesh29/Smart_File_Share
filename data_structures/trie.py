"""Pure-Python Trie (Prefix Tree) for smart autocomplete, tag suggestions, and search."""
from typing import Any, Dict, List, Optional, Tuple


class TrieNode:
    def __init__(self, char: str = "") -> None:
        self.char = char
        self.children: Dict[str, "TrieNode"] = {}
        self.is_end = False
        self.items: List[dict] = []  # associated file/tag metadata dicts


class Trie:
    """Trie supporting insert, search, starts_with, autocomplete(prefix, limit), and delete."""

    def __init__(self) -> None:
        self.root = TrieNode()
        self.word_count = 0
        self.trace: List[dict] = []

    def _record(self, op: str, word: str, message: str, **extra) -> None:
        step = {
            "op": op,
            "element": word,
            "message": message,
        }
        step.update(extra)
        self.trace.append(step)

    def insert(self, word: str, metadata: Optional[dict] = None) -> None:
        normalized = word.strip().lower()
        if not normalized:
            return
        node = self.root
        path = []
        for ch in normalized:
            if ch not in node.children:
                node.children[ch] = TrieNode(ch)
            node = node.children[ch]
            path.append(ch)
        if not node.is_end:
            node.is_end = True
            self.word_count += 1
        if metadata is not None:
            # Avoid duplicating same id in node.items
            item_id = metadata.get("id")
            if item_id is None or all(it.get("id") != item_id for it in node.items):
                node.items.append(metadata)
        self._record(
            "insert",
            normalized,
            f"Inserted '{normalized}' along path {' -> '.join(path)}",
            path=path,
        )

    def _find_node(self, prefix: str) -> Tuple[Optional[TrieNode], List[str]]:
        normalized = prefix.strip().lower()
        node = self.root
        path = []
        for ch in normalized:
            if ch not in node.children:
                return None, path
            node = node.children[ch]
            path.append(ch)
        return node, path

    def search(self, word: str) -> bool:
        node, path = self._find_node(word)
        found = bool(node and node.is_end)
        self._record(
            "search",
            word.lower(),
            f"Search '{word.lower()}': {'FOUND' if found else 'NOT FOUND'} via path {' -> '.join(path) or '(root)'}",
            path=path,
            found=found,
        )
        return found

    def starts_with(self, prefix: str) -> bool:
        node, path = self._find_node(prefix)
        ok = node is not None
        self._record(
            "starts_with",
            prefix.lower(),
            f"Prefix '{prefix.lower()}': {'EXISTS' if ok else 'NO MATCH'}",
            path=path,
        )
        return ok

    def _collect(self, node: TrieNode, prefix: str, results: List[dict], limit: Optional[int]) -> None:
        if limit is not None and len(results) >= limit:
            return
        if node.is_end:
            results.append({
                "word": prefix,
                "items": list(node.items),
            })
        for ch in sorted(node.children.keys()):
            if limit is not None and len(results) >= limit:
                break
            self._collect(node.children[ch], prefix + ch, results, limit)

    def autocomplete(self, prefix: str, limit: int = 10) -> List[dict]:
        normalized = prefix.strip().lower()
        if not normalized:
            return []
        node, path = self._find_node(normalized)
        if node is None:
            self._record(
                "autocomplete_miss",
                normalized,
                f"No branch found for prefix '{normalized}'",
                path=path,
            )
            return []
        results: List[dict] = []
        self._collect(node, normalized, results, limit)
        self._record(
            "autocomplete",
            normalized,
            f"Traversed prefix '{' -> '.join(path)}' and collected {len(results)} match(es)",
            path=path,
            matches=[r["word"] for r in results],
        )
        return results

    def nearest_suggestions(self, query: str, limit: int = 5) -> List[str]:
        """Fallback prefix shrinking when an exact prefix misses."""
        q = query.strip().lower()
        while len(q) > 1:
            q = q[:-1]
            matches = self.autocomplete(q, limit=limit)
            if matches:
                return [m["word"] for m in matches]
        # Return top alphabetical words from root
        all_words: List[dict] = []
        self._collect(self.root, "", all_words, limit)
        return [w["word"] for w in all_words]

    def delete(self, word: str) -> bool:
        normalized = word.strip().lower()
        if not normalized:
            return False
        deleted = False

        def _delete(node: TrieNode, idx: int) -> bool:
            nonlocal deleted
            if idx == len(normalized):
                if not node.is_end:
                    return False
                node.is_end = False
                node.items.clear()
                deleted = True
                return len(node.children) == 0
            ch = normalized[idx]
            child = node.children.get(ch)
            if child is None:
                return False
            should_prune = _delete(child, idx + 1)
            if should_prune:
                del node.children[ch]
                return not node.is_end and len(node.children) == 0
            return False

        _delete(self.root, 0)
        if deleted:
            self.word_count = max(0, self.word_count - 1)
            self._record("delete", normalized, f"Deleted '{normalized}' from Trie")
        else:
            self._record("delete_miss", normalized, f"Word '{normalized}' not found for deletion")
        return deleted

    def all_words(self, limit: int = 100) -> List[str]:
        out: List[dict] = []
        self._collect(self.root, "", out, limit)
        return [x["word"] for x in out]

    def clear(self) -> None:
        self.root = TrieNode()
        self.word_count = 0
        self._record("clear", "", "Cleared Trie")

    def _serialize_tree(self, node: TrieNode, label: str = "root", depth: int = 0, max_depth: int = 6) -> dict:
        children = []
        if depth < max_depth:
            for ch in sorted(node.children.keys())[:12]:
                children.append(self._serialize_tree(node.children[ch], ch, depth + 1, max_depth))
        return {
            "char": label,
            "is_end": node.is_end,
            "children": children,
        }

    def __len__(self) -> int:
        return self.word_count

    def to_dict(self) -> dict:
        return {
            "structure": "Trie (Prefix Tree)",
            "word_count": self.word_count,
            "sample_words": self.all_words(limit=30),
            "tree": self._serialize_tree(self.root),
        }

    def snapshot(self) -> dict:
        return self.to_dict()
