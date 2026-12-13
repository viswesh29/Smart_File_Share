import random
from django.test import SimpleTestCase

from data_structures.bloom_filter import BloomFilter
from data_structures.bst import BinarySearchTree
from data_structures.graph import Graph
from data_structures.hashmap import HashMap
from data_structures.hashset import HashSet
from data_structures.heap import MinHeap, PriorityQueue
from data_structures.linked_list import DoublyLinkedList, SinglyLinkedList
from data_structures.lru_cache import LRUCache
from data_structures.queue import CircularQueue, Queue
from data_structures.searching import binary_search, linear_search
from data_structures.sorting import merge_sort, quick_sort
from data_structures.stack import Stack
from data_structures.trie import Trie


class ComprehensiveDSTests(SimpleTestCase):
    def test_stack_max_size_eviction(self):
        st = Stack(max_size=2)
        st.push(1)
        st.push(2)
        st.push(3)
        self.assertEqual(st.items(), [2, 3])
        self.assertEqual(st.to_dict()["top"], 3)

    def test_stack_clear_and_peek_empty(self):
        st = Stack()
        self.assertIsNone(st.peek())
        st.push("a")
        st.clear()
        self.assertTrue(st.is_empty())

    def test_queue_max_size_eviction(self):
        q = Queue(max_size=2)
        q.enqueue("x")
        q.enqueue("y")
        q.enqueue("z")
        self.assertEqual(q.items(), ["y", "z"])

    def test_circular_queue_no_overwrite_overflow(self):
        cq = CircularQueue(capacity=2, overwrite_on_full=False)
        cq.enqueue("a")
        cq.enqueue("b")
        with self.assertRaises(OverflowError):
            cq.enqueue("c")

    def test_circular_queue_empty_dequeue_raises(self):
        cq = CircularQueue(capacity=3)
        with self.assertRaises(IndexError):
            cq.dequeue()

    def test_circular_queue_snapshot_fields(self):
        cq = CircularQueue(capacity=4)
        cq.enqueue("e1")
        snap = cq.snapshot()
        self.assertEqual(snap["count"], 1)
        self.assertEqual(snap["head"], 0)
        self.assertEqual(snap["tail"], 1)

    def test_singly_linked_list_edge_cases(self):
        ll = SinglyLinkedList()
        self.assertFalse(ll.delete(99))
        self.assertEqual(ll.search(99), -1)
        ll.insert_at(0, "head")
        ll.insert_at(1, "tail")
        self.assertEqual(ll.to_list(), ["head", "tail"])
        with self.assertRaises(IndexError):
            ll.insert_at(5, "bad")

    def test_doubly_linked_list_move_to_front_and_pop(self):
        dll = DoublyLinkedList()
        dll.append("a")
        dll.append("b")
        dll.append("c")
        self.assertTrue(dll.move_to_front("c"))
        self.assertEqual(dll.to_list(), ["c", "a", "b"])
        self.assertEqual(dll.pop_head(), "c")
        self.assertEqual(dll.pop_tail(), "b")
        self.assertEqual(dll.to_list(), ["a"])

    def test_min_heap_build_heap_floyd(self):
        h = MinHeap()
        h.build_heap([40, 10, 30, 5, 15, 25, 2])
        self.assertEqual(h.peek(), 2)
        self.assertEqual(h.to_sorted_list(), [2, 5, 10, 15, 25, 30, 40])

    def test_min_heap_empty_raises(self):
        h = MinHeap()
        self.assertIsNone(h.peek())
        with self.assertRaises(IndexError):
            h.extract_min()

    def test_priority_queue_fifo_same_priority(self):
        pq = PriorityQueue()
        for i in range(5):
            pq.enqueue(2, f"item_{i}")
        out = [pq.dequeue()[1] for _ in range(5)]
        self.assertEqual(out, [f"item_{i}" for i in range(5)])

    def test_hashmap_update_and_contains(self):
        hm = HashMap(initial_capacity=4)
        hm.put("alpha", 1)
        hm.put("alpha", 2)
        self.assertEqual(len(hm), 1)
        self.assertEqual(hm.get("alpha"), 2)
        self.assertIn("alpha", hm)
        self.assertFalse(hm.delete("missing"))

    def test_hashmap_collision_counter_increments(self):
        hm = HashMap(initial_capacity=8, load_factor_threshold=0.95)
        # Keys 0, 8, 16 all hash to bucket 0 modulo 8
        hm.put(0, "zero")
        hm.put(8, "eight")
        hm.put(16, "sixteen")
        self.assertEqual(hm.collision_count, 2)
        self.assertEqual(hm.get(8), "eight")
        self.assertEqual(hm.get(16), "sixteen")

    def test_hashset_remove_and_clear(self):
        hs = HashSet()
        self.assertTrue(hs.add("tag1"))
        self.assertFalse(hs.add("tag1"))
        self.assertTrue(hs.remove("tag1"))
        self.assertFalse(hs.contains("tag1"))
        hs.add("tag2")
        hs.clear()
        self.assertEqual(len(hs), 0)

    def test_trie_prefix_prune_on_delete(self):
        t = Trie()
        t.insert("cat")
        t.insert("cater")
        self.assertTrue(t.delete("cat"))
        self.assertFalse(t.search("cat"))
        self.assertTrue(t.search("cater"))
        self.assertTrue(t.delete("cater"))
        self.assertFalse(t.starts_with("ca"))

    def test_trie_nearest_suggestions(self):
        t = Trie()
        t.insert("architecture")
        t.insert("archive")
        sugg = t.nearest_suggestions("archzzz", limit=3)
        self.assertIn("archive", sugg)

    def test_bst_traversals_pre_post_level(self):
        bst = BinarySearchTree()
        for k in [20, 10, 30]:
            bst.insert(k)
        self.assertEqual(bst.preorder(), [20, 10, 30])
        self.assertEqual(bst.postorder(), [10, 30, 20])
        self.assertEqual(bst.levelorder(), [20, 10, 30])
        self.assertFalse(bst.delete(999))

    def test_graph_undirected_and_connected_components(self):
        g = Graph(directed=False)
        g.add_edge("u1", "f1")
        g.add_node("orphan_file")
        comps = g.connected_components()
        self.assertEqual(len(comps), 2)
        self.assertIn(["orphan_file"], comps)

    def test_graph_shortest_path_unreachable(self):
        g = Graph(directed=True)
        g.add_node("A")
        g.add_node("B")
        self.assertEqual(g.shortest_path("A", "B"), [])

    def test_sorting_reverse_and_empty_single(self):
        for fn in (merge_sort, quick_sort):
            self.assertEqual(fn([])[0], [])
            self.assertEqual(fn([7])[0], [7])
            arr = [3, 1, 4, 1, 5, 9, 2, 6]
            self.assertEqual(fn(arr, reverse=True)[0], sorted(arr, reverse=True))

    def test_sorting_stability_merge_sort(self):
        items = [("a", 2), ("b", 1), ("c", 2), ("d", 1)]
        res, _ = merge_sort(items, key=lambda x: x[1])
        self.assertEqual(res, [("b", 1), ("d", 1), ("a", 2), ("c", 2)])

    def test_searching_empty_and_boundaries(self):
        self.assertEqual(binary_search([], 5)[0], -1)
        self.assertEqual(linear_search([], 5)[0], -1)
        arr = [10, 20, 30, 40, 50]
        self.assertEqual(binary_search(arr, 10)[0], 0)
        self.assertEqual(binary_search(arr, 50)[0], 4)

    def test_lru_cache_invalidate_prefix(self):
        cache = LRUCache(capacity=5)
        cache.put("1:10:read:1", True)
        cache.put("2:10:read:1", False)
        cache.invalidate_prefix("1:")
        self.assertIsNone(cache.get("1:10:read:1"))
        self.assertFalse(cache.get("2:10:read:1"))

    def test_bloom_filter_multiple_adds_and_clear(self):
        bf = BloomFilter(bit_size=256, num_hashes=3)
        for i in range(20):
            bf.add(f"hash_{i}")
        for i in range(20):
            self.assertTrue(bf.might_contain(f"hash_{i}"))
        bf.clear()
        self.assertEqual(bf.item_count, 0)

    def test_stack_trace_records_push_and_pop(self):
        st = Stack()
        st.push(1)
        st.pop()
        self.assertEqual([t["op"] for t in st.trace], ["push", "pop"])

    def test_queue_peek_empty_returns_none(self):
        q = Queue()
        self.assertIsNone(q.peek())
        q.clear()
        self.assertEqual(q.to_dict()["size"], 0)

    def test_singly_linked_list_clear_resets_head(self):
        ll = SinglyLinkedList()
        ll.append(10)
        ll.clear()
        self.assertIsNone(ll.head)
        self.assertEqual(len(ll), 0)

    def test_doubly_linked_list_empty_pop_raises(self):
        dll = DoublyLinkedList()
        with self.assertRaises(IndexError):
            dll.pop_head()
        with self.assertRaises(IndexError):
            dll.pop_tail()

    def test_priority_queue_peek_empty_and_clear(self):
        pq = PriorityQueue()
        self.assertIsNone(pq.peek())
        pq.enqueue(1, "x")
        self.assertEqual(pq.peek(), (1, "x"))
        pq.clear()
        self.assertEqual(len(pq), 0)

    def test_hashmap_clear_resets_collisions(self):
        hm = HashMap(initial_capacity=8)
        hm.put(0, "a")
        hm.put(8, "b")
        self.assertEqual(hm.collision_count, 1)
        hm.clear()
        self.assertEqual(hm.collision_count, 0)
        self.assertEqual(len(hm), 0)

    def test_bst_clear_and_snapshot_height(self):
        bst = BinarySearchTree()
        bst.insert(5)
        bst.insert(3)
        bst.insert(8)
        self.assertEqual(bst.snapshot()["height"], 2)
        bst.clear()
        self.assertEqual(bst.height(), 0)

    def test_trie_all_words_and_clear(self):
        t = Trie()
        t.insert("beta")
        t.insert("alpha")
        self.assertEqual(t.all_words(), ["alpha", "beta"])
        t.clear()
        self.assertEqual(len(t), 0)

    def test_graph_remove_node_cleans_edges(self):
        g = Graph(directed=True)
        g.add_edge("A", "B")
        g.add_edge("B", "C")
        self.assertTrue(g.remove_node("B"))
        self.assertEqual(g.shortest_path("A", "C"), [])

    def test_lru_cache_hits_and_misses_tracking(self):
        cache = LRUCache(capacity=2)
        cache.put("x", 10)
        self.assertEqual(cache.get("x"), 10)
        self.assertIsNone(cache.get("y"))
        snap = cache.snapshot()
        self.assertEqual(snap["hits"], 1)
        self.assertEqual(snap["misses"], 1)
