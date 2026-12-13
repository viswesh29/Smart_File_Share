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


class PureDataStructuresTests(SimpleTestCase):
    def test_stack_lifo_and_trace(self):
        st = Stack()
        st.push(10)
        st.push(20)
        self.assertEqual(st.peek(), 20)
        self.assertEqual(st.pop(), 20)
        self.assertEqual(st.pop(), 10)
        self.assertTrue(st.is_empty())
        self.assertGreaterEqual(len(st.trace), 4)
        with self.assertRaises(IndexError):
            st.pop()

    def test_queue_fifo(self):
        q = Queue()
        q.enqueue("a")
        q.enqueue("b")
        self.assertEqual(q.peek(), "a")
        self.assertEqual(q.dequeue(), "a")
        self.assertEqual(q.dequeue(), "b")
        with self.assertRaises(IndexError):
            q.dequeue()

    def test_circular_queue_wrap_around_and_overwrite(self):
        cq = CircularQueue(capacity=3, overwrite_on_full=True)
        cq.enqueue(1)
        cq.enqueue(2)
        cq.enqueue(3)
        self.assertTrue(cq.is_full())
        overwritten = cq.enqueue(4)
        self.assertEqual(overwritten, 1)
        self.assertEqual(cq.ordered_items(), [2, 3, 4])
        self.assertEqual(cq.dequeue(), 2)
        cq.enqueue(5)
        self.assertEqual(cq.ordered_items(), [3, 4, 5])
        self.assertEqual(cq.overwritten_count, 1)

    def test_singly_linked_list(self):
        ll = SinglyLinkedList()
        ll.append(1)
        ll.append(3)
        ll.insert_at(1, 2)
        ll.prepend(0)
        self.assertEqual(ll.to_list(), [0, 1, 2, 3])
        self.assertEqual(ll.search(2), 2)
        self.assertTrue(ll.delete(2))
        self.assertEqual(ll.to_list(), [0, 1, 3])

    def test_doubly_linked_list_navigation(self):
        dll = DoublyLinkedList(max_size=3)
        dll.prepend("c")
        dll.prepend("b")
        dll.prepend("a")
        self.assertEqual(dll.to_list(), ["a", "b", "c"])
        self.assertEqual(dll.move_next(), "b")
        self.assertEqual(dll.move_next(), "c")
        self.assertEqual(dll.move_prev(), "b")
        dll.prepend("x")  # evicts tail 'c'
        self.assertEqual(dll.to_list(), ["x", "a", "b"])
        self.assertEqual(dll.to_reverse_list(), ["b", "a", "x"])

    def test_min_heap_and_priority_queue_tie_breaking(self):
        h = MinHeap()
        for val in [9, 4, 7, 1, 3]:
            h.push(val)
        self.assertEqual(h.to_sorted_list(), [1, 3, 4, 7, 9])

        pq = PriorityQueue()
        pq.enqueue(4, "low-1")
        pq.enqueue(1, "crit-1")
        pq.enqueue(3, "med-1")
        pq.enqueue(1, "crit-2")
        self.assertEqual(pq.dequeue()[1], "crit-1")
        self.assertEqual(pq.dequeue()[1], "crit-2")
        self.assertEqual(pq.dequeue()[1], "med-1")
        self.assertEqual(pq.dequeue()[1], "low-1")

    def test_hashmap_collisions_and_resize(self):
        hm = HashMap(initial_capacity=4, load_factor_threshold=0.75)
        for i in range(25):
            hm.put(f"key_{i}", i * 10)
        self.assertEqual(len(hm), 25)
        self.assertGreater(hm.capacity, 4)
        self.assertGreater(hm.resize_count, 0)
        for i in range(25):
            self.assertEqual(hm.get(f"key_{i}"), i * 10)
        self.assertTrue(hm.delete("key_5"))
        self.assertIsNone(hm.get("key_5"))

    def test_hashset_operations(self):
        a = HashSet()
        b = HashSet()
        for x in ["pdf", "csv", "txt"]:
            a.add(x)
        for x in ["csv", "png"]:
            b.add(x)
        self.assertEqual(set(a.union(b).items()), {"pdf", "csv", "txt", "png"})
        self.assertEqual(a.intersection(b).items(), ["csv"])

    def test_trie_insert_search_autocomplete_delete(self):
        t = Trie()
        t.insert("report_q3.pdf", {"id": 1, "name": "report_q3.pdf"})
        t.insert("report_q4.pdf", {"id": 2, "name": "report_q4.pdf"})
        t.insert("readme.txt", {"id": 3, "name": "readme.txt"})
        self.assertTrue(t.search("report_q3.pdf"))
        self.assertTrue(t.starts_with("rep"))
        matches = t.autocomplete("rep", limit=5)
        words = [m["word"] for m in matches]
        self.assertIn("report_q3.pdf", words)
        self.assertIn("report_q4.pdf", words)
        self.assertNotIn("readme.txt", words)
        self.assertTrue(t.delete("report_q3.pdf"))
        self.assertFalse(t.search("report_q3.pdf"))
        self.assertTrue(t.search("report_q4.pdf"))

    def test_bst_traversals_and_delete(self):
        bst = BinarySearchTree()
        for k in [50, 30, 70, 20, 40, 60, 80]:
            bst.insert(k)
        self.assertEqual(bst.inorder(), [20, 30, 40, 50, 60, 70, 80])
        self.assertEqual(bst.height(), 3)
        self.assertIsNotNone(bst.search(40))
        self.assertTrue(bst.delete(50))
        self.assertEqual(bst.inorder(), [20, 30, 40, 60, 70, 80])

    def test_graph_bfs_dfs_shortest_path_and_cycle(self):
        g = Graph(directed=True)
        g.add_edge("A", "B")
        g.add_edge("B", "C")
        g.add_edge("A", "D")
        g.add_edge("D", "C")
        self.assertEqual(g.bfs("A")[0], "A")
        self.assertEqual(set(g.dfs("A")), {"A", "B", "C", "D"})
        self.assertEqual(g.shortest_path("A", "C"), ["A", "B", "C"])
        self.assertFalse(g.has_cycle_directed())
        g.add_edge("C", "A")
        self.assertTrue(g.has_cycle_directed())

    def test_sorting_property_against_python_sorted(self):
        rng = random.Random(42)
        for _ in range(15):
            data = [rng.randint(-500, 500) for _ in range(40)]
            m_sorted, m_stats = merge_sort(data, record_trace=False)
            q_sorted, q_stats = quick_sort(data, record_trace=False)
            self.assertEqual(m_sorted, sorted(data))
            self.assertEqual(q_sorted, sorted(data))
            self.assertGreater(m_stats["comparisons"], 0)
            self.assertGreater(q_stats["comparisons"], 0)

    def test_searching_binary_and_linear(self):
        arr = [2, 5, 8, 12, 16, 23, 38, 56, 72]
        b_idx, b_stats = binary_search(arr, 23)
        l_idx, l_stats = linear_search(arr, 23)
        self.assertEqual(b_idx, 5)
        self.assertEqual(l_idx, 5)
        self.assertLessEqual(b_stats["comparisons"], l_stats["comparisons"])
        self.assertEqual(binary_search(arr, 99)[0], -1)

    def test_lru_cache_eviction(self):
        cache = LRUCache(capacity=2)
        cache.put("a", 1)
        cache.put("b", 2)
        self.assertEqual(cache.get("a"), 1)
        cache.put("c", 3)  # evicts 'b'
        self.assertIsNone(cache.get("b"))
        self.assertEqual(cache.get("c"), 3)

    def test_bloom_filter_no_false_negatives(self):
        bf = BloomFilter(bit_size=512, num_hashes=4)
        bf.add("abc123")
        self.assertTrue(bf.might_contain("abc123"))
        self.assertFalse(bf.might_contain("definitely_not_added_99999"))
