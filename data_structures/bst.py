"""Pure-Python Binary Search Tree with traversals, height, and operation traces."""
from typing import Any, List, Optional


class BSTNode:
    def __init__(self, key: Any, payload: Any = None) -> None:
        self.key = key
        self.payload = payload
        self.left: Optional["BSTNode"] = None
        self.right: Optional["BSTNode"] = None


class BinarySearchTree:
    """Binary Search Tree supporting insert, search, delete, traversals, and height."""

    def __init__(self) -> None:
        self.root: Optional[BSTNode] = None
        self.size = 0
        self.trace: List[dict] = []

    def _record(self, op: str, key: Any, message: str, **extra) -> None:
        step = {"op": op, "element": key, "message": message}
        step.update(extra)
        self.trace.append(step)

    def insert(self, key: Any, payload: Any = None) -> None:
        path = []
        if self.root is None:
            self.root = BSTNode(key, payload)
            self.size += 1
            self._record("insert", key, f"Inserted {key!r} as root", path=[key])
            return
        curr = self.root
        while True:
            path.append(curr.key)
            if key < curr.key:
                if curr.left is None:
                    curr.left = BSTNode(key, payload)
                    self.size += 1
                    path.append(key)
                    self._record("insert", key, f"Inserted {key!r} to left of {curr.key!r}", path=path)
                    return
                curr = curr.left
            elif key > curr.key:
                if curr.right is None:
                    curr.right = BSTNode(key, payload)
                    self.size += 1
                    path.append(key)
                    self._record("insert", key, f"Inserted {key!r} to right of {curr.key!r}", path=path)
                    return
                curr = curr.right
            else:
                curr.payload = payload
                self._record("update", key, f"Key {key!r} already exists; updated payload", path=path)
                return

    def search(self, key: Any) -> Optional[BSTNode]:
        curr = self.root
        path = []
        while curr is not None:
            path.append(curr.key)
            if key == curr.key:
                self._record("search_hit", key, f"Found {key!r} after visiting {path}", path=path)
                return curr
            curr = curr.left if key < curr.key else curr.right
        self._record("search_miss", key, f"Key {key!r} not found (path {path})", path=path)
        return None

    def delete(self, key: Any) -> bool:
        deleted = False

        def _min_node(node: BSTNode) -> BSTNode:
            while node.left is not None:
                node = node.left
            return node

        def _delete(node: Optional[BSTNode], target: Any) -> Optional[BSTNode]:
            nonlocal deleted
            if node is None:
                return None
            if target < node.key:
                node.left = _delete(node.left, target)
            elif target > node.key:
                node.right = _delete(node.right, target)
            else:
                deleted = True
                if node.left is None:
                    return node.right
                if node.right is None:
                    return node.left
                succ = _min_node(node.right)
                node.key, node.payload = succ.key, succ.payload
                node.right = _delete(node.right, succ.key)
            return node

        self.root = _delete(self.root, key)
        if deleted:
            self.size -= 1
            self._record("delete", key, f"Deleted {key!r} from BST")
        else:
            self._record("delete_miss", key, f"Key {key!r} not found for deletion")
        return deleted

    def inorder(self) -> List[Any]:
        res = []
        def _go(n: Optional[BSTNode]) -> None:
            if not n:
                return
            _go(n.left)
            res.append(n.key)
            _go(n.right)
        _go(self.root)
        return res

    def preorder(self) -> List[Any]:
        res = []
        def _go(n: Optional[BSTNode]) -> None:
            if not n:
                return
            res.append(n.key)
            _go(n.left)
            _go(n.right)
        _go(self.root)
        return res

    def postorder(self) -> List[Any]:
        res = []
        def _go(n: Optional[BSTNode]) -> None:
            if not n:
                return
            _go(n.left)
            _go(n.right)
            res.append(n.key)
        _go(self.root)
        return res

    def levelorder(self) -> List[Any]:
        if not self.root:
            return []
        res = []
        q = [self.root]
        while q:
            n = q.pop(0)
            res.append(n.key)
            if n.left:
                q.append(n.left)
            if n.right:
                q.append(n.right)
        return res

    def height(self) -> int:
        def _h(n: Optional[BSTNode]) -> int:
            if not n:
                return 0
            return 1 + max(_h(n.left), _h(n.right))
        return _h(self.root)

    def clear(self) -> None:
        self.root = None
        self.size = 0
        self._record("clear", None, "Cleared BST")

    def _serialize(self, node: Optional[BSTNode]) -> Optional[dict]:
        if node is None:
            return None
        return {
            "key": node.key,
            "left": self._serialize(node.left),
            "right": self._serialize(node.right),
        }

    def __len__(self) -> int:
        return self.size

    def to_dict(self) -> dict:
        return {
            "structure": "Binary Search Tree",
            "size": self.size,
            "height": self.height(),
            "inorder": self.inorder(),
            "preorder": self.preorder(),
            "postorder": self.postorder(),
            "levelorder": self.levelorder(),
            "tree": self._serialize(self.root),
        }

    def snapshot(self) -> dict:
        return self.to_dict()
