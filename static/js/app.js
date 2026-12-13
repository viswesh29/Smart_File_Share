/* SmartVault Global Client Runtime */
(function () {
  "use strict";

  window.SmartVault = window.SmartVault || {};

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  function escapeHtml(value) {
    const str = String(value == null ? "" : value);
    return str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  async function apiFetch(url, options = {}) {
    const headers = Object.assign({}, options.headers || {});
    if (options.method && options.method.toUpperCase() !== "GET") {
      headers["X-CSRFToken"] = getCsrfToken();
    }
    if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }
    const resp = await fetch(url, Object.assign({}, options, { headers }));
    const contentType = resp.headers.get("content-type") || "";
    const data = contentType.includes("application/json") ? await resp.json() : await resp.text();
    if (!resp.ok) {
      const msg = (data && data.error) || (data && data.detail) || `Request failed (${resp.status})`;
      throw new Error(msg);
    }
    return data;
  }

  function showToast(message, variant = "info", undoUrl = null) {
    const container = document.getElementById("toastContainer");
    if (!container) return;
    const toastEl = document.createElement("div");
    toastEl.className = `toast align-items-center text-bg-${variant} border-0`;
    toastEl.setAttribute("role", "alert");

    const bodyWrap = document.createElement("div");
    bodyWrap.className = "d-flex align-items-center";

    const body = document.createElement("div");
    body.className = "toast-body flex-grow-1";
    body.textContent = message;
    bodyWrap.appendChild(body);

    if (undoUrl) {
      const undoBtn = document.createElement("button");
      undoBtn.type = "button";
      undoBtn.className = "btn btn-sm btn-light me-2 fw-semibold";
      undoBtn.textContent = "Undo";
      undoBtn.addEventListener("click", async () => {
        try {
          await apiFetch(undoUrl, { method: "POST" });
          window.location.reload();
        } catch (err) {
          showToast(err.message, "danger");
        }
      });
      bodyWrap.appendChild(undoBtn);
    }

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn-close btn-close-white me-2 m-auto";
    closeBtn.setAttribute("data-bs-dismiss", "toast");
    bodyWrap.appendChild(closeBtn);
    toastEl.appendChild(bodyWrap);
    container.appendChild(toastEl);

    const toast = new bootstrap.Toast(toastEl, { delay: undoUrl ? 7000 : 4000 });
    toast.show();
    toastEl.addEventListener("hidden.bs.toast", () => toastEl.remove());
  }

  window.SmartVault.escapeHtml = escapeHtml;
  window.SmartVault.apiFetch = apiFetch;
  window.SmartVault.showToast = showToast;
  window.SmartVault.getCsrfToken = getCsrfToken;

  document.addEventListener("DOMContentLoaded", function () {
    // Sidebar toggle
    const appShell = document.getElementById("appShell");
    const sidebarToggleBtn = document.getElementById("sidebarToggleBtn");
    if (sidebarToggleBtn && appShell) {
      if (localStorage.getItem("sv_sidebar_collapsed") === "1" && window.innerWidth >= 992) {
        appShell.classList.add("sidebar-collapsed");
      }
      sidebarToggleBtn.addEventListener("click", () => {
        if (window.innerWidth < 992) {
          appShell.classList.toggle("mobile-sidebar-open");
        } else {
          appShell.classList.toggle("sidebar-collapsed");
          localStorage.setItem(
            "sv_sidebar_collapsed",
            appShell.classList.contains("sidebar-collapsed") ? "1" : "0"
          );
        }
      });
    }

    // Theme toggle
    const themeToggleBtn = document.getElementById("themeToggleBtn");
    const themeIcon = document.getElementById("themeIcon");
    async function toggleTheme() {
      const html = document.documentElement;
      const next = html.getAttribute("data-theme") === "dark" ? "light" : "dark";
      html.setAttribute("data-theme", next);
      if (themeIcon) {
        themeIcon.className = next === "dark" ? "fa-solid fa-sun" : "fa-solid fa-moon";
      }
      try {
        await apiFetch("/api/core/theme/", {
          method: "POST",
          body: JSON.stringify({ theme: next }),
        });
      } catch (_) {}
    }
    if (themeToggleBtn) {
      themeToggleBtn.addEventListener("click", toggleTheme);
    }

    // DS Inspector drawer
    const dsInspectorBtn = document.getElementById("dsInspectorBtn");
    const dsInspectorEl = document.getElementById("dsInspectorOffcanvas");
    if (dsInspectorBtn && dsInspectorEl) {
      const offcanvas = new bootstrap.Offcanvas(dsInspectorEl);
      dsInspectorBtn.addEventListener("click", () => offcanvas.show());
    }

    // Global Trie Search Autocomplete
    const searchInput = document.getElementById("globalSearchInput");
    const searchResults = document.getElementById("globalSearchResults");
    let searchTimer = null;
    if (searchInput && searchResults) {
      searchInput.addEventListener("input", () => {
        const q = searchInput.value.trim();
        clearTimeout(searchTimer);
        if (!q) {
          searchResults.classList.remove("show");
          searchResults.innerHTML = "";
          return;
        }
        searchTimer = setTimeout(async () => {
          try {
            const data = await apiFetch(`/api/search/autocomplete/?q=${encodeURIComponent(q)}`);
            searchResults.innerHTML = "";
            if (data.matches && data.matches.length > 0) {
              data.matches.forEach((item) => {
                const a = document.createElement("a");
                a.href = `/files/${item.id}/`;
                a.className = "cmd-item";
                const left = document.createElement("div");
                left.innerHTML = `<i class="fa-solid fa-file me-2 text-primary"></i><span class="fw-semibold">${escapeHtml(item.name)}</span>`;
                const right = document.createElement("span");
                right.className = "badge bg-secondary-subtle text-secondary-emphasis";
                right.textContent = item.match_type || "Trie";
                a.appendChild(left);
                a.appendChild(right);
                searchResults.appendChild(a);
              });
            } else {
              const empty = document.createElement("div");
              empty.className = "p-3 small text-muted";
              empty.textContent = "No Trie matches found.";
              if (data.suggestions && data.suggestions.length) {
                empty.textContent += " Try: " + data.suggestions.join(", ");
              }
              searchResults.appendChild(empty);
            }
            searchResults.classList.add("show");
          } catch (_) {}
        }, 160);
      });
      document.addEventListener("click", (e) => {
        if (!searchInput.contains(e.target) && !searchResults.contains(e.target)) {
          searchResults.classList.remove("show");
        }
      });
    }

    // Command Palette (Ctrl+K)
    const cmdBackdrop = document.getElementById("cmdPaletteBackdrop");
    const cmdInput = document.getElementById("cmdPaletteInput");
    const cmdList = document.getElementById("cmdPaletteList");
    const openCmdBtn = document.getElementById("openCmdPaletteBtn");

    async function loadCmdItems(q = "") {
      if (!cmdList) return;
      try {
        const data = await apiFetch(`/api/core/command-palette/?q=${encodeURIComponent(q)}`);
        cmdList.innerHTML = "";
        (data.items || []).forEach((item) => {
          const a = document.createElement("a");
          a.href = item.url;
          a.className = "cmd-item";
          const left = document.createElement("div");
          left.innerHTML = `<i class="fa-solid ${escapeHtml(item.icon || "fa-arrow-right")} me-2 text-primary"></i><span>${escapeHtml(item.label)}</span>`;
          const right = document.createElement("span");
          right.className = "small text-muted";
          right.textContent = item.category || "";
          a.appendChild(left);
          a.appendChild(right);
          cmdList.appendChild(a);
        });
      } catch (_) {}
    }

    function openCmdPalette() {
      if (!cmdBackdrop) return;
      cmdBackdrop.classList.add("open");
      if (cmdInput) {
        cmdInput.value = "";
        cmdInput.focus();
      }
      loadCmdItems("");
    }
    function closeCmdPalette() {
      if (cmdBackdrop) cmdBackdrop.classList.remove("open");
    }

    if (openCmdBtn) openCmdBtn.addEventListener("click", openCmdPalette);
    if (cmdBackdrop) {
      cmdBackdrop.addEventListener("click", (e) => {
        if (e.target === cmdBackdrop) closeCmdPalette();
      });
    }
    if (cmdInput) {
      cmdInput.addEventListener("input", () => loadCmdItems(cmdInput.value.trim()));
    }

    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (cmdBackdrop && cmdBackdrop.classList.contains("open")) closeCmdPalette();
        else openCmdPalette();
      } else if (e.key === "Escape") {
        closeCmdPalette();
      } else if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
        if (searchInput) {
          e.preventDefault();
          searchInput.focus();
        }
      } else if (e.altKey && e.key.toLowerCase() === "t") {
        e.preventDefault();
        toggleTheme();
      } else if (e.key === "?" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
        const modalEl = document.getElementById("shortcutsModal");
        if (modalEl) new bootstrap.Modal(modalEl).show();
      }
    });

    // Notification polling (~20s)
    const notifBadge = document.getElementById("notifBadgeCount");
    let lastUnreadCount = notifBadge ? parseInt(notifBadge.textContent || "0", 10) : 0;
    if (notifBadge) {
      setInterval(async () => {
        try {
          const data = await apiFetch("/notifications/api/unread/");
          if (typeof data.unread_count === "number") {
            if (data.unread_count > lastUnreadCount && data.latest_title) {
              showToast(`New notification: ${data.latest_title}`, "info");
            }
            lastUnreadCount = data.unread_count;
            notifBadge.textContent = String(data.unread_count);
            notifBadge.classList.toggle("d-none", data.unread_count === 0);
          }
        } catch (_) {}
      }, 20000);
    }

    // Time Machine buttons
    document.querySelectorAll(".tm-advance-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const minutes = parseInt(btn.getAttribute("data-minutes"), 10);
          await apiFetch("/api/core/time-machine/", {
            method: "POST",
            body: JSON.stringify({ action: "advance", minutes }),
          });
          window.location.reload();
        } catch (err) {
          showToast(err.message, "danger");
        }
      });
    });
    document.querySelectorAll(".tm-reset-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiFetch("/api/core/time-machine/", {
            method: "POST",
            body: JSON.stringify({ action: "reset" }),
          });
          window.location.reload();
        } catch (err) {
          showToast(err.message, "danger");
        }
      });
    });

    // Guided Demo Tour
    const tourBtn = document.getElementById("startDemoTourBtn");
    if (tourBtn) {
      const steps = [
        { selector: '[data-tour="nav-dashboard"]', title: "1. Role-Scoped Dashboard", text: "Live KPIs, charts, storage prediction, and recent activity from SQLite and in-memory structures." },
        { selector: '[data-tour="topbar-search"]', title: "2. Smart Trie Autocomplete", text: "Per-user Trie indexing filenames, tags, categories, and TF-IDF keywords for instant prefix search." },
        { selector: '[data-tour="nav-files"]', title: "3. File Manager & Deduplication", text: "Drag-and-drop uploads with SHA-256 HashMap dedup, Linked List versions, Stack recycle bin, and Merge/Quick Sort." },
        { selector: '[data-tour="nav-requests"]', title: "4. Priority Queue Access Requests", text: "Critical, High, Medium, Low requests ordered by a real Binary Min-Heap with FIFO tie-breaking." },
        { selector: '[data-tour="nav-graph"]', title: "5. Access Relationship Graph", text: "Cytoscape.js graph with live BFS, DFS, shortest sharing path, and orphan detection." },
        { selector: '[data-tour="ds-inspector"]', title: "6. DS Inspector Badge", text: "Click this badge on any page to inspect the live data structure state, operation trace, and Big-O complexity." },
        { selector: '[data-tour="nav-lab"]', title: "7. Interactive DS Lab (19 Visualizers)", text: "Step-by-step animated algorithms, Complexity Benchmark, Viva Mode, and 'Load real data' from the live app." },
      ];
      tourBtn.addEventListener("click", () => startTour(steps));
    }

    function startTour(steps) {
      let idx = 0;
      const existing = document.getElementById("demoTourPopover");
      if (existing) existing.remove();

      const pop = document.createElement("div");
      pop.id = "demoTourPopover";
      pop.className = "tour-popover";
      document.body.appendChild(pop);

      function clearHighlight() {
        document.querySelectorAll(".tour-highlight").forEach((el) => el.classList.remove("tour-highlight"));
      }

      function render() {
        clearHighlight();
        const step = steps[idx];
        const target = document.querySelector(step.selector);
        if (target) {
          target.classList.add("tour-highlight");
          target.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
        pop.innerHTML = `
          <div class="d-flex justify-content-between align-items-center mb-2">
            <span class="fw-bold text-primary">${escapeHtml(step.title)}</span>
            <button type="button" class="btn-close btn-sm" id="tourCloseBtn"></button>
          </div>
          <p class="small mb-3">${escapeHtml(step.text)}</p>
          <div class="d-flex justify-content-between align-items-center">
            <span class="small text-muted">Step ${idx + 1} / ${steps.length}</span>
            <div class="d-flex gap-2">
              <button class="btn btn-sm btn-outline-secondary" id="tourPrevBtn" ${idx === 0 ? "disabled" : ""}>Prev</button>
              <button class="btn btn-sm btn-primary" id="tourNextBtn">${idx === steps.length - 1 ? "Finish" : "Next"}</button>
            </div>
          </div>
        `;
        pop.querySelector("#tourCloseBtn").addEventListener("click", () => {
          clearHighlight();
          pop.remove();
        });
        pop.querySelector("#tourPrevBtn").addEventListener("click", () => {
          if (idx > 0) { idx--; render(); }
        });
        pop.querySelector("#tourNextBtn").addEventListener("click", () => {
          if (idx < steps.length - 1) { idx++; render(); }
          else { clearHighlight(); pop.remove(); }
        });
      }
      render();
    }
  });
})();
