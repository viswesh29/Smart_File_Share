# SmartVault — Examiner Viva Guide & 5-Minute Live Demo Script

---

## Part 1: 5-Minute Live Demo Script

Follow this sequence to showcase both the enterprise features and the underlying Data Structures in under 5 minutes:

1. **Login & Dashboard (`/` — `admin` / `Admin@123`)** [45s]
   - Show the 8 live DB-driven KPI cards, Chart.js category/storage/activity charts, and the **Circular Queue (`N=10`) Activity Monitor** with rotating Head (`H`) and Tail (`T`) pointers.
   - Click the **`⚙ Powered by:` DS Inspector badge** in the top bar to reveal the live in-memory snapshot, Big-O complexity, and last operation trace.
   - Press **`Ctrl + K`** to open the Command Palette and toggle Light/Dark mode.
2. **Smart Trie Search & File Manager (`/files/`)** [60s]
   - Type `rep` in the topbar search box -> show instant **Trie** autocomplete matches (`report_q3.pdf`, etc.) and TF-IDF content keywords.
   - On `/files/`, switch the Sort Algorithm between **Merge Sort** and **Quick Sort** and point out the live comparison counter chip (`Sorted with Merge Sort in N comparisons`).
   - Open `report_q3.pdf` (`/files/<id>/`): show **File Locking (`HashMap`)**, **Version History (`Singly Linked List`)**, **Comments**, and **File Dependencies (`DFS cycle detection + BFS impact`)**.
3. **Priority Queue Access Requests (`/access/requests/`)** [45s]
   - Point out the **"Next Request to Process"** card at the top: `Critical` (`1`) beats `High` (`2`), `Medium` (`3`), `Low` (`4`) with FIFO tie-breaking.
   - Scroll to the **Live Priority Queue Heap Tree & Sorted Order** visualization, approve the top request with optional temporary expiry hours, and watch the heap update.
4. **Access Graph & Temporary Links (`/graph/` & `/sharing/`)** [45s]
   - On `/graph/`, click any node, run **BFS** and **DFS** (watch animated yellow traversal), and test **"Who can reach this file?"** and **"Shortest Sharing Path"**.
   - On `/sharing/`, click the **QR icon** on an active link to display the generated QR PNG. Open the Admin **Time Machine** clock button in the top bar, advance `+24 Hours`, and watch the Min-Heap expire due links instantly!
5. **Security Monitor, Analytics & Interactive DS Lab (`/security/`, `/analytics/`, `/lab/`)** [65s]
   - Show `/analytics/` (**7×24 Access Heatmap** + **Least-Squares Storage Prediction**) and `/security/` (**Sliding-Window alerts**).
   - Open **`/lab/trie/`** or **`/lab/priority-queue/`**, click **"Load Real App Data"** to pull live database state straight into the animated Lab canvas, then show **`/lab/benchmark/`** (N=100..10,000 live Python timings) and **`/lab/viva/`**!

---

## Part 2: Complete Data Structure Reference & Viva Q&A

### 1. Array (Dynamic List)
- **Definition**: Contiguous memory sequence supporting `O(1)` index lookup.
- **Used In**: File lists, sorting input buffers, heap array representation.
- **Complexity**: Access `O(1)` | Append `O(1)` amortized | Insert/Delete at index 0 `O(n)` | Space `O(n)`.
- **Viva Questions**:
  1. *Why is random access `O(1)`?* Contiguous layout allows `base_address + index * item_size` arithmetic.
  2. *Why does dynamic array append amortize to `O(1)`?* Geometric capacity doubling spreads `O(n)` copy cost across `n` appends.
  3. *How does a Binary Heap fit in an array without pointers?* Left child is `2i + 1`, right child is `2i + 2`, parent is `(i - 1) // 2`.

### 2. Stack (LIFO)
- **Definition**: Last-In-First-Out linear structure supporting `push`, `pop`, `peek`.
- **Used In**: Recycle Bin (`/files/recycle-bin/`), Operation Undo/Redo, iterative DFS.
- **Complexity**: `push` `O(1)` | `pop` `O(1)` | `peek` `O(1)` | Space `O(n)`.
- **Viva Questions**:
  1. *Why LIFO for Undo and Recycle Bin?* Users almost always undo or restore the most recently performed action first.
  2. *How do two stacks implement Undo + Redo?* Undo pops from `UndoStack` and pushes to `RedoStack`; Redo reverses it.
  3. *What happens when popping an empty stack?* Underflow (`IndexError`).

### 3. Queue (FIFO)
- **Definition**: First-In-First-Out linear structure (`enqueue` at rear, `dequeue` at front).
- **Used In**: Recent activity feed, sliding-window rate limiter, security monitor windows, BFS frontier.
- **Complexity**: `enqueue` `O(1)` | `dequeue` `O(1)` (with linked/deque) | Space `O(n)`.
- **Viva Questions**:
  1. *How does a Queue implement sliding-window rate limiting?* Enqueue request timestamps; while `front <= now - window`, dequeue expired timestamps, then check `len(queue) < limit`.
  2. *Why does BFS need a Queue?* FIFO order explores nodes by increasing hop distance, guaranteeing shortest unweighted paths.
  3. *Contrast Stack vs Queue.* Stack removes newest (`LIFO`); Queue removes oldest (`FIFO`).

### 4. Circular Queue (Ring Buffer)
- **Definition**: Fixed-capacity queue wrapping `head` and `tail` modulo `capacity`.
- **Used In**: Live Activity Monitor (`N=10`) on Dashboard and Security Monitor (`/security/`).
- **Complexity**: `enqueue` `O(1)` | `dequeue` `O(1)` | Space `O(K)` fixed.
- **Viva Questions**:
  1. *How does wrap-around work?* `next_idx = (idx + 1) % capacity`.
  2. *Why fixed capacity for an activity monitor?* Bounded `O(1)` memory prevents unbounded log growth in RAM.
  3. *What happens when overwriting on full?* The new item replaces `buffer[head]` and both `head` and `tail` advance modulo `K`.

### 5. Priority Queue (Binary Heap)
- **Definition**: Abstract queue dequeuing the highest-priority item first (`Critical=1 < High=2 < Medium=3 < Low=4`) with sequence tie-breaking.
- **Used In**: Priority-Based Access Requests (`/access/requests/`).
- **Complexity**: `enqueue` `O(log n)` | `dequeue` `O(log n)` | `peek` `O(1)` | Space `O(n)`.
- **Viva Questions**:
  1. *How is FIFO preserved for equal priorities?* Key tuple `(priority, sequence_number)`.
  2. *Why Heap over unsorted/sorted array?* Unsorted array gives `O(n)` dequeue; sorted array gives `O(n)` insert; Heap gives `O(log n)` for both.
  3. *Trace insertion order Low, Critical, Medium.* Root becomes Critical, dequeue order is Critical -> Medium -> Low.

### 6. Singly Linked List
- **Definition**: Nodes containing `value` and `next` pointer.
- **Used In**: File Version Control chain (`/files/<id>/versions/`) and Audit Timeline.
- **Complexity**: Prepend `O(1)` | Search `O(n)` | Space `O(n)`.
- **Viva Questions**:
  1. *How is version restoration non-destructive?* Restoring `v1` creates a new head `v3` whose `previous_version` points to `v2`, preserving full history.
  2. *Why `O(1)` prepend?* Only `node.next = head; head = node` is needed.
  3. *Main limitation vs Array?* No `O(1)` random index access.

### 7. Doubly Linked List
- **Definition**: Nodes with both `prev` and `next` pointers plus a cursor.
- **Used In**: Recent Files Prev/Next navigation (`/files/recent/`) and LRU Cache eviction list.
- **Complexity**: Prepend / Remove known node / Move Prev/Next `O(1)` | Search `O(n)` | Space `O(n)`.
- **Viva Questions**:
  1. *Why does LRU Cache require a Doubly Linked List?* Promoting a middle node to MRU head requires updating `node.prev.next` in `O(1)` without scanning from head.
  2. *How is the recent list capped?* When `size > max_size`, `pop_tail()` evicts the least-recent node in `O(1)`.
  3. *Memory trade-off?* One extra `prev` reference per node.

### 8. HashMap (Separate Chaining)
- **Definition**: Bucket array indexed by `hash(key) % capacity`, handling collisions via bucket chains and resizing when load factor > `0.75`.
- **Used In**: SHA-256 duplicate index (`/files/duplicates/`), active File Locks, Extension->Category map, User activity profiles.
- **Complexity**: `put`/`get`/`delete` `O(1)` average, `O(n)` worst-case | Space `O(n + B)`.
- **Viva Questions**:
  1. *How do you prevent duplicate detection from leaking other users' private files?* The HashMap indexes blobs internally, while API/UI filters every returned `File` through `access_control.services.can(user, file, 'read')`.
  2. *Why rehash at load factor 0.75?* Keeps expected chain length small so lookups stay `O(1)`.
  3. *Separate Chaining vs Open Addressing?* Chaining handles higher load factors gracefully without clustering.

### 9. HashSet
- **Definition**: Set of unique keys backed by hashed buckets.
- **Used In**: Graph visited tracking (`BFS`/`DFS`), unique file tags, deduplicated notifications.
- **Complexity**: `add`/`contains`/`remove` `O(1)` average | Space `O(n)`.
- **Viva Questions**:
  1. *Why use HashSet for `visited` in BFS/DFS?* `O(1)` membership prevents revisiting cyclic nodes in `O(V + E)` total traversal time.
  2. *Complexity of `A.intersection(B)`?* `O(min(|A|, |B|))` average.
  3. *Can a HashSet store mutable unhashable dicts?* No; keys must be hashable/immutable.

### 10. Binary Search Tree (BST)
- **Definition**: Binary tree satisfying `left < root < right` at every node.
- **Used In**: Ordered key exploration in the DS Lab (`/lab/bst/`).
- **Complexity**: `O(log n)` average | `O(n)` worst-case skewed | Space `O(n)`.
- **Viva Questions**:
  1. *Which traversal produces sorted keys?* Inorder (`Left -> Root -> Right`).
  2. *How do you delete a node with two children?* Replace with its inorder successor (minimum of right subtree).
  3. *When does BST degrade to `O(n)`?* Sorted insertions create a degenerate chain.

### 11. Binary Min-Heap
- **Definition**: Complete binary tree where each parent `<=` its children.
- **Used In**: Sharing Link Expiry Scheduler (`/sharing/`), Top-K Large Files (`/analytics/`), Top-K Popularity (`/recommendations/`).
- **Complexity**: `push`/`extract_min` `O(log n)` | `peek` `O(1)` | Floyd `build_heap` `O(n)` | Space `O(n)`.
- **Viva Questions**:
  1. *How does the Link Expiry Scheduler avoid scanning all links?* On request, `while heap.peek().expires_at <= now(): heap.extract_min()`.
  2. *Why is Floyd's heapify `O(n)`?* Half the nodes are leaves (0 work), a quarter sift down at most 1 level, etc.
  3. *How do you find Top-K largest with a Min-Heap?* Keep a Min-Heap of size `K`; replace root whenever a new item is larger (`O(N log K)`).

### 12. Trie (Prefix Tree)
- **Definition**: Tree of characters where root-to-node paths represent prefixes.
- **Used In**: Per-user Smart Search Autocomplete (`/api/search/autocomplete/`) indexing filenames, tags, categories, and TF-IDF keywords.
- **Complexity**: `insert`/`search`/`starts_with` `O(m)` (`m` = word length) | Space `O(N * m)`.
- **Viva Questions**:
  1. *Why Trie over SQL `LIKE 'rep%'`?* Lookup depends only on prefix length `m`, not total corpus size `N`.
  2. *How does per-user authorization work with the Trie?* Each user gets a Trie built strictly from files they can read.
  3. *How does `delete` avoid breaking longer words sharing the prefix?* It unmarks `is_end = False` and only prunes childless non-end nodes bottom-up.

### 13. Graph (Adjacency List), BFS & DFS
- **Definition**: Vertices and directed/undirected edges stored as neighbor lists; traversed level-by-level (`BFS` + Queue) or depth-first (`DFS` + Stack).
- **Used In**: User-Group-File Access Graph (`/graph/`) and File Dependency DAG (`/files/<id>/`).
- **Complexity**: Traversal / Shortest Path / Cycle Detection `O(V + E)` | Space `O(V + E)`.
- **Viva Questions**:
  1. *How does SmartVault block circular dependencies?* DFS 3-color cycle detection (`0=unvisited, 1=visiting, 2=done`) rejects any edge reaching a color-1 ancestor.
  2. *How does "Who can reach this file?" work?* Reverse edge directions and run BFS starting from the target file node.
  3. *Why Adjacency List over Matrix?* Access graphs are sparse; `O(V + E)` beats `O(V^2)`.

### 14. Merge Sort & Quick Sort
- **Definition**: `O(n log n)` divide-and-conquer comparison sorts (Merge Sort = stable guaranteed `O(n log n)`; Quick Sort = median-of-three pivot in-place partition).
- **Used In**: File Explorer sorting (`/files/`) with live comparison/swap badge and Lab Race Mode.
- **Complexity**: Merge `O(n log n)` worst, `O(n)` space | Quick `O(n log n)` avg, `O(n^2)` worst, `O(log n)` stack space.
- **Viva Questions**:
  1. *Why use median-of-three pivot in Quick Sort?* Prevents `O(n^2)` worst-case on already-sorted lists.
  2. *Which is stable and why?* Merge Sort, because ties pick from the left subarray first.
  3. *Why show live comparison counts?* Demonstrates real algorithmic differences on identical datasets.

### 15. Binary Search & Linear Search
- **Definition**: Binary Search halves a sorted array (`O(log n)`); Linear Search scans sequentially (`O(n)`).
- **Used In**: File Explorer search mode toggle (`/files/`) and Lab Search Race (`/lab/binary-search/`).
- **Complexity**: Binary `O(log n)` time, `O(1)` space | Linear `O(n)` time, `O(1)` space.
- **Viva Questions**:
  1. *What precondition does Binary Search require?* Sorted input by the target key.
  2. *When is Linear Search better?* Small or unsorted lists searched once.
  3. *Comparisons for 1,024 items?* Binary <= 11; Linear up to 1,024.

### 16. LRU Cache & Bloom Filter (Supporting Structures)
- **LRU Cache (`lru_cache.py`)**: `HashMap + Doubly Linked List` giving `O(1)` get/put; caches `access_control.services.can()`.
- **Bloom Filter (`bloom_filter.py`)**: `k` salted SHA-256 hashes over a bit array; fast negative check (`definitely absent` vs `maybe present`, zero false negatives) for known SHA-256 blobs.
