# SmartVault — Smart File Sharing & Intelligent Access Management System

An enterprise-grade cloud storage, access governance, and security monitoring platform powered underneath by **real pure-Python Data Structures and Algorithms** — complete with a live **DS Inspector** on every major page and a **19-structure Interactive Data Structure Lab**.

---

## Architecture Overview

```
+-----------------------------------------------------------------------------+
|            Browser UI (Bootstrap 5 + Font Awesome + Chart.js + Cytoscape)   |
|   Dashboard | File Manager | Sharing | Graph | Analytics | DS Lab | Admin   |
|   Global: Ctrl+K Command Palette | Notifications | Theme | DS Inspector     |
+-------------------------------------+---------------------------------------+
                                      | HTTP / JSON (CSRF + Session Auth)
+-------------------------------------v---------------------------------------+
|                Django 5 Views & DRF / JSON Endpoints                        |
|  - Single unified authorization resolver: access_control.services.can()     |
|  - Sliding-window Rate Limiter (HashMap + Queue)                            |
|  - Time Machine simulated clock: core.clock.now()                           |
+-------------------------------------+---------------------------------------+
                                      |
+-------------------------------------v---------------------------------------+
|                       Service Layer (per Django app)                        |
|  accounts | file_manager | access_control | sharing | recommendations       |
|  security_monitor | analytics | notifications | core                        |
+--------------------+-----------------------------------+--------------------+
                     |                                   |
        +------------v------------+         +------------v------------+
        |  DSRegistry (In-Memory) |         |   SQLite (Source of     |
        |  Per-user Tries, MinHeap|         |   Truth) + Private      |
        |  PriorityQueue, HashMap,|         |   Blob Storage          |
        |  Stack, DLL, Graph,     |         |   (private_storage/)    |
        |  CircularQueue, LRU     |         |                         |
        +-------------------------+         +-------------------------+
```

---

## Feature Modules (30 Modules)

- **Authentication & RBAC**: Custom user model (`Admin`, `Manager`, `Employee`, `Guest`), active/suspended/pending status, session timeout, avatar upload, password change, failed-login tracking (5 failures -> `SecurityEvent`), Admin user management.
- **Role-Scoped Dashboard**: 8 DB-driven KPI cards, Chart.js category/storage/activity charts, Circular Queue monitor, `Ctrl+K` command palette, Light/Dark theme persistence, guided Demo Tour.
- **File Manager**: Drag-and-drop multi-file upload with progress bar, extension + magic-byte MIME validation, UUID private storage (`private_storage/`), inline preview (PDF, PNG/JPG, TXT, CSV table), nested folders & breadcrumbs, tags & categories, bulk actions, grid/list toggle.
- **Smart Search**: Per-user **Trie** indexing filenames, tokens, tags, categories, and **TF-IDF extracted content keywords**, with instant autocomplete & fallback prefix suggestions.
- **Priority-Based Access Requests**: Binary-heap **Priority Queue** (`Critical < High < Medium < Low`, FIFO tie-breaking), live Heap Tree + sorted list visualization, temporary approval grants.
- **Duplicate Detection**: Chunked SHA-256 hashing + custom **HashMap** + **Bloom Filter**, blob deduplication with **zero cross-user leakage**.
- **Version Control**: **Singly Linked List** of `FileVersion` nodes (head = latest), upload new version, restore older version as new head, side-by-side metadata comparison.
- **Recovery & Undo/Redo**: **Stack**-backed Recycle Bin + `OperationLog` Undo/Redo stacks with toast Undo button.
- **Access Relationship Graph**: Cytoscape.js graph (`User`, `Group`, `File`, `Folder`) with interactive **BFS**, **DFS**, **"Who can reach this file?"**, **Shortest sharing path**, and **Connected components**.
- **Temporary Sharing Links**: Secure `secrets.token_urlsafe(32)` tokens, **Min-Heap** expiry scheduler, optional password, max uses, View-Only vs Download modes, pre-expiry 24h/1h notifications, **QR code PNG** modal & download.
- **File Locking & Collaboration**: **HashMap**-backed edit locks with 30-min auto-expiry and Admin force-unlock, comments, contributor summaries, and **File Dependency Graph** with **DFS cycle prevention** and **BFS impact analysis**.
- **Intelligence, Security & Analytics**: Classical Jaccard & co-access recommendations (honestly labelled; no external AI), Top-K popularity ranking, sliding-window **Queue + HashMap** anomaly detection, **Circular Queue** (`N=10`) live monitor, **7×24 Access Heatmap**, **Least-Squares Linear Regression** storage prediction, **Archiving**, Admin Audit Reports & CSV exports, and Admin **Time Machine** clock control.
- **Interactive DS Lab (`/lab/`)**: All 19 animated visualizers powered by real Python DS code, step-by-step playback, **"Load Real App Data"**, **Complexity Benchmark** (`N=100..10,000`), **Viva Quiz Mode**, and **Cheat-Sheet Export**.

---

## Data Structure → Feature Mapping

| Data Structure | Module (`data_structures/`) | Real Application Feature |
|---|---|---|
| **Trie (Prefix Tree)** | `trie.py` | Smart file, tag, category & TF-IDF keyword autocomplete |
| **Min-Heap** | `heap.py` | Sharing link expiry scheduler, Top-K large & popular files |
| **Priority Queue** | `heap.py` | Access Requests (`Critical -> High -> Medium -> Low`, FIFO tie-break) |
| **Stack (LIFO)** | `stack.py` | Recycle Bin & Operation Undo/Redo; iterative DFS |
| **Queue (FIFO)** | `queue.py` | Recent activity stream, rate limiter & security sliding windows, BFS |
| **Circular Queue** | `queue.py` | Fixed-capacity (`N=10`) live activity ring-buffer monitor |
| **Singly Linked List** | `linked_list.py` | File Version Control chain (head = latest) & audit timeline |
| **Doubly Linked List** | `linked_list.py` | Recently opened/downloaded files with Prev/Next navigation |
| **HashMap (Chaining)** | `hashmap.py` | SHA-256 duplicate index, extension->category map, active file locks, user profiles |
| **HashSet** | `hashset.py` | Unique tag tracking & BFS/DFS visited sets |
| **Binary Search Tree** | `bst.py` | Ordered key indexing & Lab traversals |
| **Graph (Adj List)** | `graph.py` | User-File-Group sharing graph & File Dependency DAG (DFS cycle check, BFS impact) |
| **Merge Sort & Quick Sort** | `sorting.py` | File list sorting with live comparison/swap counters & popularity ranking |
| **Binary & Linear Search** | `searching.py` | File searching with comparison counters |
| **LRU Cache** | `lru_cache.py` | O(1) cached `can(user, file, perm)` permission resolution |
| **Bloom Filter** | `bloom_filter.py` | Fast probabilistic SHA-256 membership pre-check |

---

## Quick Setup & Run

```bash
python -m venv venv
venv\Scripts\activate        # Windows   |   source venv/bin/activate   (macOS/Linux)
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo
python manage.py test
python manage.py runserver
```

Optional maintenance command (also runs lazily on requests):
```bash
python manage.py run_maintenance
```

---

## Demo Credentials (`seed_demo`)

| Username | Password | Role |
|---|---|---|
| `admin` | `Admin@123` | Administrator |
| `manager_maya` | `Manager@123` | Manager |
| `manager_raj` | `Manager@123` | Manager |
| `emp_alice` | `Employee@123` | Employee |
| `emp_bob` | `Employee@123` | Employee |
| `emp_carol` | `Employee@123` | Employee |
| `emp_david` | `Employee@123` | Employee |
| `emp_eve` | `Employee@123` | Employee |
| `guest_1` | `Guest@123` | Guest |
| `guest_2` | `Guest@123` | Guest |

---

## Testing & Verification

Run the full automated suite (104 unit, property, RBAC, IDOR, workflow, and Lab tests):
```bash
python manage.py test
```
Latest verified result: **104 tests passed (`OK`)** and `python manage.py check` clean (`0 silenced`).

---

## Security Notes

- All private files are stored with UUID filenames in `private_storage/` (never mapped to `MEDIA_URL` or `STATIC_URL`) and served strictly through `FileResponse` after `access_control.services.can(user, file, permission)`.
- Uploads validate declared extensions, magic-byte signatures, file sizes, and user storage quotas, and sanitize display filenames against path traversal.
- Deduplication never leaks private hashes across users: duplicate warnings only report files the uploader already has permission to read.
- Custom sliding-window rate limiting (`HashMap + Queue`) protects login, registration, link access, access requests, and downloads.
- All user-supplied values in templates and client JS are escaped (no unescaped `innerHTML`).

---

## Known Limitations

1. **Single-Process In-Memory Registry**: `DSRegistry` holds structures in process memory synchronized with SQLite on startup and writes; deploying with multiple WSGI/ASGI worker processes without an external shared cache would give each worker its own in-memory cache/registry copy.
2. **Lightweight Built-in Document Text Extraction**: To satisfy the zero-external-service / minimal-dependency requirement (`Django`, `DRF`, `Pillow`, `qrcode`), TXT/CSV/DOCX XML and uncompressed ASCII PDF literals are indexed via pure Python; heavily compressed/scanned PDFs or legacy binary `.doc`/`.ppt` files skip content text extraction gracefully and fall back to filename, tag, and category indexing.
3. **Offline Asset Bundling**: Bootstrap, Font Awesome, Chart.js, and Cytoscape.js are vendored directly in `static/vendor/`. If any asset needs refreshing, re-run `scripts/download_vendor.ps1`.
4. **Live Chrome UI Click-Through**: Automated tests (104/104) and live HTTP endpoint checks across all 4 roles succeeded, while interactive headless Chrome click-through was not run because the `chrome_devtools` MCP server was unavailable in this session.
