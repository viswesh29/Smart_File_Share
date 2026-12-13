/* SmartVault Interactive DS Lab Client Renderer & Animator */
(function () {
  "use strict";

  const meta = window.__LAB_META__;
  let snapshot = window.__LAB_INITIAL__;
  if (!meta) return;

  const esc = SmartVault.escapeHtml;
  const canvas = document.getElementById("labCanvas");
  const stepExp = document.getElementById("labStepExplanation");
  const stateJson = document.getElementById("labStateJson");
  const historyLog = document.getElementById("labHistoryLog");
  const opButtonsWrap = document.getElementById("labOpButtons");

  const opLabels = {
    append: ["Append", "btn-primary"],
    insert_at: ["Insert @ Idx", "btn-outline-primary"],
    delete_at: ["Delete @ Idx", "btn-outline-danger"],
    search: ["Search", "btn-info"],
    push: ["Push", "btn-primary"],
    pop: ["Pop", "btn-danger"],
    peek: ["Peek", "btn-outline-info"],
    enqueue: ["Enqueue", "btn-primary"],
    enqueue_prio: ["Enqueue Priority", "btn-primary"],
    dequeue: ["Dequeue", "btn-danger"],
    prepend: ["Prepend Head", "btn-primary"],
    delete_val: ["Delete", "btn-outline-danger"],
    search_val: ["Search", "btn-outline-info"],
    move_prev: ["Cursor Prev", "btn-outline-secondary"],
    move_next: ["Cursor Next", "btn-outline-secondary"],
    put: ["Put (Key, Val)", "btn-primary"],
    get: ["Get (Key)", "btn-outline-info"],
    delete_key: ["Delete (Key)", "btn-outline-danger"],
    add: ["Add", "btn-primary"],
    remove: ["Remove", "btn-outline-danger"],
    contains: ["Contains", "btn-outline-info"],
    insert: ["Insert", "btn-primary"],
    delete: ["Delete", "btn-outline-danger"],
    extract_min: ["Extract Min", "btn-danger"],
    build_heap: ["Build Heap", "btn-outline-primary"],
    autocomplete: ["Autocomplete", "btn-success"],
    delete_word: ["Delete Word", "btn-outline-danger"],
    add_node: ["Add Node", "btn-primary"],
    add_edge: ["Add Edge", "btn-outline-primary"],
    run_bfs: ["Run BFS", "btn-success"],
    run_dfs: ["Run DFS", "btn-success"],
    shortest_path: ["Shortest Path", "btn-info"],
    cycle_check: ["Check Cycle (DFS)", "btn-warning"],
    sort: ["Run Sort", "btn-primary"],
    race: ["Race: Merge vs Quick", "btn-warning"],
    race_search: ["Race: Binary vs Linear", "btn-warning"],
    random_fill: ["Random Fill", "btn-outline-secondary"],
    clear: ["Clear", "btn-outline-danger"],
  };

  // Build operation buttons
  (meta.ops || []).forEach((op) => {
    const [label, cls] = opLabels[op] || [op, "btn-outline-primary"];
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `btn btn-sm ${cls}`;
    btn.textContent = label;
    btn.addEventListener("click", () => runOp(op));
    opButtonsWrap.appendChild(btn);
  });

  document.getElementById("labLoadRealBtn").addEventListener("click", () => runOp("load_real_data"));

  // Playback state
  let traceSteps = [];
  let traceIdx = -1;
  let playTimer = null;

  function renderTraceStep(idx) {
    if (!traceSteps.length) return;
    traceIdx = Math.max(0, Math.min(traceSteps.length - 1, idx));
    const step = traceSteps[traceIdx];
    stepExp.textContent = `[Step ${traceIdx + 1}/${traceSteps.length}] ${step.message || step.op}`;
    renderVisualization(snapshot, step);
  }

  document.getElementById("playNextBtn").addEventListener("click", () => {
    stopPlayback();
    renderTraceStep(traceIdx + 1);
  });
  document.getElementById("playBackBtn").addEventListener("click", () => {
    stopPlayback();
    renderTraceStep(traceIdx - 1);
  });
  const playToggleBtn = document.getElementById("playToggleBtn");
  function stopPlayback() {
    if (playTimer) {
      clearInterval(playTimer);
      playTimer = null;
      playToggleBtn.innerHTML = '<i class="fa-solid fa-play"></i>';
    }
  }
  playToggleBtn.addEventListener("click", () => {
    if (playTimer) {
      stopPlayback();
      return;
    }
    if (!traceSteps.length) return;
    if (traceIdx >= traceSteps.length - 1) traceIdx = -1;
    playToggleBtn.innerHTML = '<i class="fa-solid fa-pause"></i>';
    const delay = parseInt(document.getElementById("playSpeedRange").value, 10) || 500;
    playTimer = setInterval(() => {
      if (traceIdx + 1 >= traceSteps.length) {
        stopPlayback();
        return;
      }
      renderTraceStep(traceIdx + 1);
    }, delay);
  });

  async function runOp(operation) {
    stopPlayback();
    const valInput = document.getElementById("labValInput");
    const keyInput = document.getElementById("labKeyInput");
    const idxInput = document.getElementById("labIndexInput");
    const prioSelect = document.getElementById("labPrioSelect");

    const body = {
      value: valInput ? valInput.value : "",
      key: keyInput ? keyInput.value : "",
      index: idxInput ? idxInput.value : "",
      priority: prioSelect ? prioSelect.value : 3,
    };

    try {
      const resp = await SmartVault.apiFetch(`/api/lab/${meta.slug}/${operation}/`, {
        method: "POST",
        body: JSON.stringify(body),
      });
      snapshot = resp.snapshot;
      traceSteps = resp.trace || [];
      traceIdx = traceSteps.length ? 0 : -1;

      stateJson.textContent = JSON.stringify(snapshot, null, 2);

      // History log entry
      const li = document.createElement("li");
      li.className = "list-group-item px-0 py-1";
      const summaryMsg = (traceSteps[traceSteps.length - 1] && traceSteps[traceSteps.length - 1].message) || operation;
      li.textContent = `${operation}: ${summaryMsg}`;
      historyLog.prepend(li);

      if (resp.result && resp.result.race) {
        const r = resp.result.race;
        if (r.merge) {
          SmartVault.showToast(`Race -> Merge: ${r.merge.comparisons} cmp | Quick: ${r.quick.comparisons} cmp`, "info");
        } else if (r.binary) {
          SmartVault.showToast(`Race -> Binary: ${r.binary.comparisons} cmp | Linear: ${r.linear.comparisons} cmp`, "info");
        }
      } else if (resp.result && resp.result.matches) {
        SmartVault.showToast(`Autocomplete matches: ${resp.result.matches.join(", ") || "none"}`, "success");
      } else if (resp.result && typeof resp.result.has_cycle === "boolean") {
        SmartVault.showToast(resp.result.has_cycle ? "Cycle DETECTED by DFS!" : "Graph is Acyclic (DAG)", resp.result.has_cycle ? "danger" : "success");
      }

      if (traceSteps.length > 1) {
        // Auto-play multi-step traces
        renderTraceStep(0);
        playToggleBtn.click();
      } else {
        if (traceSteps.length === 1) stepExp.textContent = traceSteps[0].message;
        renderVisualization(snapshot, traceSteps[0] || null);
      }
    } catch (err) {
      SmartVault.showToast(err.message, "danger");
    }
  }

  function renderBinaryTreeLevels(arr, highlightSet = new Set()) {
    if (!arr || !arr.length) return '<div class="text-muted text-center py-4">Empty</div>';
    let idx = 0, level = 0, html = "";
    while (idx < arr.length) {
      const count = Math.pow(2, level);
      html += '<div class="d-flex justify-content-center gap-2 mb-3 flex-wrap">';
      for (let i = 0; i < count && idx < arr.length; i++, idx++) {
        const cls = highlightSet.has(idx) ? "highlight" : "";
        const lbl = typeof arr[idx] === "object" ? `P${arr[idx].priority}:${arr[idx].label || arr[idx].item}` : arr[idx];
        html += `<div class="ds-node ${cls} small">${esc(lbl)}</div>`;
      }
      html += "</div>";
      level++;
    }
    return html;
  }

  function renderBSTNode(node, pathSet = new Set()) {
    if (!node) return "";
    const cls = pathSet.has(node.key) ? "highlight" : "";
    return `<div class="d-flex flex-column align-items-center mx-2">
      <div class="ds-node ${cls} mb-2">${esc(node.key)}</div>
      <div class="d-flex">${renderBSTNode(node.left, pathSet)}${renderBSTNode(node.right, pathSet)}</div>
    </div>`;
  }

  function renderTrieNode(node, pathSet = new Set()) {
    if (!node) return "";
    const cls = node.is_end ? "found" : (pathSet.has(node.char) ? "highlight" : "");
    const kids = (node.children || []).map((c) => renderTrieNode(c, pathSet)).join("");
    return `<div class="d-flex flex-column align-items-center mx-1">
      <div class="ds-node ${cls} mb-2" style="min-width:34px;height:34px;font-size:0.8rem;">${esc(node.char)}</div>
      <div class="d-flex">${kids}</div>
    </div>`;
  }

  function renderVisualization(snap, step) {
    const slug = meta.slug;
    if (!snap) return;

    if (slug === "array") {
      const hi = new Set((step && step.highlight) || []);
      const items = snap.items || [];
      canvas.innerHTML = `<div class="d-flex flex-wrap gap-2 align-items-end justify-content-center py-4">` +
        items.map((v, i) => `<div class="text-center"><div class="ds-node ${hi.has(i) ? "highlight" : ""}">${esc(v)}</div><div class="small text-muted mt-1">[${i}]</div></div>`).join("") +
        `</div>`;
    } else if (slug === "stack") {
      const items = (step && step.state) || snap.items || [];
      canvas.innerHTML = `<div class="d-flex flex-column-reverse align-items-center gap-2 py-2">` +
        (items.length ? items.map((v, i) => `<div class="ds-node ${i === items.length - 1 ? "highlight" : ""}" style="width:180px;">${esc(v)} ${i === items.length - 1 ? '<span class="badge bg-primary ms-2">TOP</span>' : ""}</div>`).join("") : '<div class="text-muted">Stack is empty</div>') +
        `</div>`;
    } else if (slug === "queue") {
      const items = (step && step.state) || snap.items || [];
      canvas.innerHTML = `<div class="d-flex flex-wrap align-items-center justify-content-center gap-2 py-4">` +
        (items.length ? items.map((v, i) => `<div class="ds-node ${i === 0 ? "found" : ""}">${esc(v)}</div>`).join('<i class="fa-solid fa-arrow-right text-muted"></i>') : '<div class="text-muted">Queue is empty</div>') +
        `</div>`;
    } else if (slug === "circular-queue") {
      const buf = (step && step.buffer) || snap.buffer || [];
      const h = step && step.head !== undefined ? step.head : snap.head;
      const t = step && step.tail !== undefined ? step.tail : snap.tail;
      const ov = step ? step.overwritten_index : snap.last_overwritten_index;
      canvas.innerHTML = `<div class="d-flex flex-wrap justify-content-center gap-2 py-4">` +
        buf.map((v, i) => `<div class="cq-slot ${i === h ? "head" : ""} ${i === t ? "tail" : ""} ${i === ov ? "overwritten" : ""}">
          <div class="fw-bold">#${i} ${i === h ? "H" : ""} ${i === t ? "T" : ""}</div>
          <div class="text-truncate">${v !== null ? esc(v) : '<span class="text-muted">empty</span>'}</div>
        </div>`).join("") + `</div>`;
    } else if (slug === "min-heap" || slug === "priority-queue") {
      const arr = slug === "min-heap" ? ((step && step.heap) || snap.array || []) : (snap.heap_array || []);
      const hi = new Set((step && step.indices) || []);
      canvas.innerHTML = `<div class="mb-2 small fw-semibold text-muted">Heap Tree View:</div>` +
        renderBinaryTreeLevels(arr, hi) +
        `<div class="mt-3 small fw-semibold text-muted">Backing Array: [${arr.map((x) => esc(typeof x === "object" ? `P${x.priority}:${x.item}` : x)).join(", ")}]</div>`;
    } else if (slug === "singly-linked-list" || slug === "doubly-linked-list") {
      const items = (step && step.state) || snap.items || [];
      const cursor = (step && step.cursor) || snap.cursor;
      const arrow = slug === "doubly-linked-list" ? '<i class="fa-solid fa-arrows-left-right text-muted"></i>' : '<i class="fa-solid fa-arrow-right text-muted"></i>';
      canvas.innerHTML = `<div class="d-flex flex-wrap align-items-center justify-content-center gap-2 py-4">` +
        (items.length ? items.map((v) => `<div class="ds-node ${cursor === v ? "highlight" : ""}">${esc(v)}</div>`).join(arrow) : '<div class="text-muted">Empty List</div>') +
        `</div>`;
    } else if (slug === "hashmap" || slug === "hashset") {
      const buckets = snap.buckets || [];
      const activeB = step && step.bucket;
      canvas.innerHTML = `<div class="d-flex flex-column gap-2">` +
        buckets.map((b, i) => `<div class="d-flex align-items-center gap-2">
          <div class="badge ${activeB === i ? "bg-warning text-dark" : "bg-secondary"}" style="width: 48px;">B[${i}]</div>
          <div class="d-flex flex-wrap gap-1">${b.length ? b.map((entry) => `<span class="ds-node" style="height:32px;font-size:0.8rem;">${esc(slug === "hashset" ? entry.key : entry.key + ":" + entry.value)}</span>`).join('<i class="fa-solid fa-link text-muted align-self-center"></i>') : '<span class="small text-muted">empty</span>'}</div>
        </div>`).join("") + `</div>`;
    } else if (slug === "bst") {
      const pathSet = new Set((step && step.path) || []);
      canvas.innerHTML = `<div class="d-flex justify-content-center overflow-auto py-2">${snap.tree ? renderBSTNode(snap.tree, pathSet) : '<div class="text-muted">Empty BST</div>'}</div>`;
    } else if (slug === "trie") {
      const pathSet = new Set((step && step.path) || []);
      canvas.innerHTML = `<div class="d-flex justify-content-center overflow-auto py-2">${snap.tree ? renderTrieNode(snap.tree, pathSet) : '<div class="text-muted">Empty Trie</div>'}</div>`;
    } else if (slug === "graph" || slug === "bfs" || slug === "dfs") {
      if (typeof cytoscape === "undefined") return;
      canvas.innerHTML = '<div id="labGraphCy" style="height: 270px; width: 100%;"></div>';
      const visitedSet = new Set((step && step.visited) || []);
      const elements = [];
      (snap.nodes || []).forEach((n) => elements.push({ data: { id: n.id, label: n.label || n.id } }));
      (snap.edges || []).forEach((e, i) => elements.push({ data: { id: "e" + i, source: e.source, target: e.target, label: e.label || "" } }));
      const cy = cytoscape({
        container: document.getElementById("labGraphCy"),
        elements,
        style: [
          { selector: "node", style: { "background-color": "#2563eb", "label": "data(label)", "color": "#475569", "font-size": "11px" } },
          { selector: "node.visited", style: { "background-color": "#eab308", "border-width": 3, "border-color": "#0f172a" } },
          { selector: "edge", style: { "width": 2, "line-color": "#94a3b8", "target-arrow-color": "#94a3b8", "target-arrow-shape": snap.directed ? "triangle" : "none", "curve-style": "bezier", "label": "data(label)", "font-size": "9px" } }
        ],
        layout: { name: "circle", padding: 16 }
      });
      visitedSet.forEach((nid) => cy.getElementById(nid).addClass("visited"));
    } else if (slug === "merge-sort" || slug === "quick-sort") {
      const arr = (step && step.array) || snap.array || [];
      const hi = new Set((step && step.indices) || []);
      const maxV = Math.max(...arr, 1);
      canvas.innerHTML = `<div class="d-flex align-items-end justify-content-center gap-2" style="height: 240px;">` +
        arr.map((v, i) => {
          const pct = Math.max(12, Math.round((v / maxV) * 190));
          const bg = hi.has(i) ? "#d97706" : "#2563eb";
          return `<div class="d-flex flex-column align-items-center" style="width: 34px;">
            <span class="small fw-bold mb-1">${esc(v)}</span>
            <div style="width: 100%; height: ${pct}px; background: ${bg}; border-radius: 6px 6px 0 0; transition: height 0.2s;"></div>
          </div>`;
        }).join("") + `</div>`;
    } else if (slug === "binary-search" || slug === "linear-search") {
      const arr = snap.array || [];
      canvas.innerHTML = `<div class="d-flex flex-wrap justify-content-center gap-2 py-4">` +
        arr.map((v, i) => {
          let cls = "";
          if (step) {
            if (step.mid === i || step.index === i) cls = step.op === "found" || step.matched ? "found" : "highlight";
            else if (typeof step.low === "number" && (i < step.low || i > step.high)) cls = "opacity-25";
          }
          return `<div class="text-center"><div class="ds-node ${cls}">${esc(v)}</div><div class="small text-muted mt-1">[${i}]</div></div>`;
        }).join("") + `</div>`;
    }
  }

  stateJson.textContent = JSON.stringify(snapshot, null, 2);
  renderVisualization(snapshot, null);
})();
