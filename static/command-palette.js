/* Prepped Atelier — Raycast-Inspired Command Palette (Cmd/Ctrl+K)
   Non-reordering group headers, full ArrowUp/ArrowDown/Enter/Esc keyboard
   navigation, boxed keycaps, 36px dynamic footer bar, zero HTML string sinks. */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);

  const GROUP_ORDER = [
    "Continue",
    "Scenarios",
    "Career Studios",
    "Lessons",
    "Memory",
    "Actions",
  ];

  let indexItems = null;
  let visibleItems = [];
  let activeIndex = 0;

  function mk(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined && text !== null) el.textContent = String(text);
    return el;
  }

  function closePalette() {
    window.PreppedUI?.closeModal?.("search-modal");
  }

  function buildStaticActions() {
    return [
      {
        id: "act-theme",
        group: "Actions",
        title: "Switch appearance theme (Light / Dark / System)",
        meta: "Atelier Paper & Obsidian Spruce",
        shortcut: "Ctrl Shift D",
        action: () => {
          closePalette();
          $("#theme-quick-toggle")?.click();
        },
      },
      {
        id: "act-sidebar",
        group: "Actions",
        title: "Toggle sidebar rail width",
        meta: "Collapse or expand left navigation",
        shortcut: "[",
        action: () => {
          closePalette();
          $("#sidebar-collapse-btn")?.click();
        },
      },
      {
        id: "act-sound",
        group: "Actions",
        title: "Toggle subtle interface sound effects",
        meta: "Audio feedback preference",
        action: () => {
          closePalette();
          $("#sound-toggle-btn")?.click();
        },
      },
      {
        id: "act-setup",
        group: "Actions",
        title: "Open Quick setup onboarding",
        meta: "Goals, comfort level, daily target",
        action: () => {
          closePalette();
          $("#onboarding-open-btn")?.click();
        },
      },
      {
        id: "act-progress-backup",
        group: "Actions",
        title: "Progress, Goals & Local JSON Backup",
        meta: "Export or restore local SQLite data",
        action: () => {
          closePalette();
          $("#progress-toggle")?.click();
          window.PreppedUI?.setProgressTab?.("data");
        },
      },
      {
        id: "act-shortcuts",
        group: "Actions",
        title: "Keyboard shortcuts reference",
        meta: "View all navigation and studio keys",
        shortcut: "?",
        action: () => {
          closePalette();
          window.PreppedUI?.openModal?.("shortcuts-modal");
        },
      },
      {
        id: "act-help",
        group: "Actions",
        title: "Privacy, local storage & feedback limits",
        meta: "Help & honest assessment boundaries",
        action: () => {
          closePalette();
          window.PreppedUI?.openModal?.("help-modal");
        },
      },
    ];
  }

  async function buildIndex(force = false) {
    if (indexItems && !force) {
      renderResults($("#global-search-input")?.value || "");
      return;
    }
    const status = $("#global-search-status");
    if (status) status.textContent = "Indexing local lessons, scenarios, studios, and memory…";
    const items = [];

    try {
      const [catalogRes, studiosRes, memRes, scenRes, progressRes] = await Promise.allSettled([
        fetch("/api/learning/catalog").then((r) => (r.ok ? r.json() : null)),
        fetch("/api/career/studios").then((r) => (r.ok ? r.json() : null)),
        fetch("/api/memory/items?status=all").then((r) => (r.ok ? r.json() : null)),
        fetch("/api/scenarios").then((r) => (r.ok ? r.json() : null)),
        fetch("/api/progress/overview").then((r) => (r.ok ? r.json() : null)),
      ]);

      // 1. Continue (unfinished work or quick resume destinations)
      const recs = progressRes.status === "fulfilled" ? (progressRes.value?.recommendations || []) : [];
      for (const rec of recs.slice(0, 3)) {
        items.push({
          id: "cont-" + (rec.id || rec.title || items.length),
          group: "Continue",
          title: rec.title || "Continue recommended practice",
          meta: rec.reason || "Recommended next step",
          action: () => {
            closePalette();
            if (rec.action_type === "lesson" && rec.target_id) {
              $("#learning-toggle")?.click();
              window.dispatchEvent(new CustomEvent("prepped:start-lesson", { detail: { lessonId: rec.target_id } }));
            } else if (rec.action_type === "memory") {
              $("#memory-toggle")?.click();
            } else if (rec.action_type === "career") {
              $("#career-toggle")?.click();
            } else {
              $("#practice-toggle")?.click();
            }
          },
        });
      }

      // 2. Scenarios
      const scenarios = scenRes.status === "fulfilled" ? (scenRes.value?.scenarios || []) : [];
      if (scenarios.length) {
        for (const sc of scenarios) {
          items.push({
            id: "scen-" + sc.id,
            group: "Scenarios",
            title: sc.title || sc.id,
            meta: sc.role || "Speaking practice scenario",
            action: () => {
              closePalette();
              $("#practice-toggle")?.click();
              const chip = document.querySelector('#scenario-picker-bar button[data-scenario-id="' + sc.id + '"]');
              if (chip) chip.click();
            },
          });
        }
      } else {
        items.push({
          id: "scen-default",
          group: "Scenarios",
          title: "Explain your project to a placement interviewer",
          meta: "Speaking practice scenario",
          action: () => {
            closePalette();
            $("#practice-toggle")?.click();
          },
        });
      }

      // 3. Career Studios
      if (studiosRes.status === "fulfilled" && Array.isArray(studiosRes.value?.studios)) {
        for (const studio of studiosRes.value.studios) {
          items.push({
            id: "studio-" + studio.id,
            group: "Career Studios",
            title: studio.title || studio.id,
            meta: studio.description || "Interview studio",
            action: () => {
              closePalette();
              $("#career-toggle")?.click();
            },
          });
        }
      }

      // 4. Lessons
      if (catalogRes.status === "fulfilled" && Array.isArray(catalogRes.value?.tracks)) {
        for (const track of catalogRes.value.tracks) {
          const trackLessons = track.lessons || [];
          for (const lesson of trackLessons) {
            items.push({
              id: "lesson-" + lesson.id,
              group: "Lessons",
              title: lesson.title || lesson.id,
              meta: (track.title || "Curriculum") + (lesson.estimated_minutes ? " · " + lesson.estimated_minutes + " min" : ""),
              action: () => {
                closePalette();
                $("#learning-toggle")?.click();
                window.dispatchEvent(new CustomEvent("prepped:start-lesson", { detail: { lessonId: lesson.id } }));
              },
            });
          }
        }
      }

      // 5. Memory
      const memList = memRes.status === "fulfilled" ? (memRes.value?.items || memRes.value || []) : [];
      if (Array.isArray(memList)) {
        for (const mem of memList.slice(0, 40)) {
          items.push({
            id: "mem-" + (mem.id || items.length),
            group: "Memory",
            title: mem.front || "Saved memory card",
            meta: (mem.item_type || "card") + " · " + (mem.back || "").slice(0, 72),
            action: () => {
              closePalette();
              $("#memory-toggle")?.click();
            },
          });
        }
      }

      // 6. Actions
      items.push(...buildStaticActions());
      indexItems = items;
      renderResults($("#global-search-input")?.value || "");
    } catch {
      indexItems = buildStaticActions();
      renderResults($("#global-search-input")?.value || "");
      if (status) status.textContent = "Showing offline quick actions.";
    }
  }

  function syncActiveRow() {
    const container = $("#global-search-results");
    const input = $("#global-search-input");
    if (!container) return;
    const buttons = Array.from(container.querySelectorAll(".palette-item"));
    buttons.forEach((btn, idx) => {
      const isSelected = idx === activeIndex;
      btn.classList.toggle("is-selected", isSelected);
      btn.setAttribute("aria-selected", String(isSelected));
      if (isSelected) {
        if (input) input.setAttribute("aria-activedescendant", btn.id);
        btn.scrollIntoView({ block: "nearest" });
      }
    });
    const footerHint = $("#palette-footer-context");
    const active = visibleItems[activeIndex];
    if (footerHint) {
      footerHint.textContent = active ? active.group + " · " + active.title : "Type to filter workspaces and actions";
    }
  }

  function renderResults(rawQuery) {
    const container = $("#global-search-results");
    const status = $("#global-search-status");
    if (!container) return;

    const q = rawQuery.trim().toLowerCase();
    const matched = (indexItems || []).filter((item) => {
      if (!q) return true;
      return (item.title + " " + item.meta + " " + item.group).toLowerCase().includes(q);
    });

    container.replaceChildren();
    visibleItems = [];
    activeIndex = 0;

    if (!matched.length) {
      if (status) status.textContent = 'No matches for "' + rawQuery.trim() + '". Try searching a lesson, studio, or action.';
      const empty = mk("p", "palette-empty", "No matching commands or content found.");
      container.append(empty);
      syncActiveRow();
      return;
    }

    // Strict non-reordering group buckets (Raycast spatial muscle memory)
    const perGroupCap = q ? 8 : 3;
    let totalRendered = 0;
    for (const groupName of GROUP_ORDER) {
      const groupItems = matched.filter((item) => item.group === groupName).slice(0, perGroupCap);
      if (!groupItems.length) continue;

      const header = mk("div", "palette-group-header", groupName);
      header.setAttribute("role", "presentation");
      container.append(header);

      for (const item of groupItems) {
        const idx = visibleItems.length;
        visibleItems.push(item);
        const btn = mk("button", "search-result-item palette-item");
        btn.type = "button";
        btn.id = "palette-opt-" + idx;
        btn.setAttribute("role", "option");
        btn.setAttribute("aria-selected", String(idx === 0));

        const body = mk("span", "search-result-copy");
        body.append(mk("strong", "", item.title), mk("small", "", item.meta));
        btn.append(body);

        if (item.shortcut) {
          btn.append(mk("kbd", "kbd palette-keycap", item.shortcut));
        }

        btn.addEventListener("mouseenter", () => {
          activeIndex = idx;
          syncActiveRow();
        });
        btn.addEventListener("click", () => item.action());
        container.append(btn);
        totalRendered += 1;
      }
    }

    if (status) {
      status.textContent = q
        ? matched.length + " matching items"
        : "Showing " + totalRendered + " quick destinations across Prepped";
    }
    syncActiveRow();
  }

  function openPalette(trigger = null) {
    window.PreppedUI?.openModal?.("search-modal", trigger || $("#global-search-trigger"));
    const input = $("#global-search-input");
    if (input) {
      input.value = "";
      input.focus();
    }
    buildIndex(false);
  }

  $("#global-search-input")?.addEventListener("input", (e) => {
    renderResults(e.target.value);
  });

  $("#global-search-input")?.addEventListener("keydown", (e) => {
    if (!visibleItems.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      activeIndex = (activeIndex + 1) % visibleItems.length;
      syncActiveRow();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      activeIndex = (activeIndex - 1 + visibleItems.length) % visibleItems.length;
      syncActiveRow();
    } else if (e.key === "Enter") {
      e.preventDefault();
      visibleItems[activeIndex]?.action?.();
    }
  });

  window.addEventListener("prepped:memory-changed", () => { indexItems = null; });
  window.PreppedCommandPalette = {
    open: openPalette,
    refresh: () => buildIndex(true),
  };
})();
