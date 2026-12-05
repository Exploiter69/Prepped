/* Prepped UI Shell — Claude Design System v1 interactions
   Offline banner, Ctrl/Cmd+K search overlay, mobile bottom navigation & sheet,
   6-step guided onboarding backed by /api/profile, lesson focus mode & exit dialog,
   Career/Memory segmented filters, Help & Privacy modal, and accessible toasts. */
(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  /* --- Toast helper --- */
  let toastTimer = null;
  function showToast(message) {
    const el = $("#app-toast");
    if (!el || !message) return;
    el.textContent = message;
    el.classList.remove("hidden");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => el.classList.add("hidden"), 4500);
  }
  window.PreppedToast = showToast;

  /* --- Offline banner --- */
  function syncOnlineStatus() {
    const banner = $("#offline-banner");
    if (!banner) return;
    banner.classList.toggle("hidden", navigator.onLine !== false);
  }
  window.addEventListener("online", syncOnlineStatus);
  window.addEventListener("offline", syncOnlineStatus);
  syncOnlineStatus();

  /* --- Accessible Modal Manager --- */
  let lastTrigger = null;
  function modalFocusableElements(modal) {
    return Array.from(modal.querySelectorAll(
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    )).filter((element) =>
      !element.hidden &&
      element.getAttribute("aria-hidden") !== "true" &&
      element.getClientRects().length > 0
    );
  }

  function openModal(modalId, trigger = null) {
    const modal = document.getElementById(modalId);
    if (!modal) return;
    lastTrigger = trigger || document.activeElement;
    modal.classList.remove("hidden");
    modal.setAttribute("tabindex", "-1");
    const focusable = modalFocusableElements(modal);
    if (focusable.length) focusable[0].focus();
    else modal.focus();
  }

  function closeModal(modalId) {
    const modal = document.getElementById(modalId);
    if (!modal || modal.classList.contains("hidden")) return;
    modal.classList.add("hidden");
    if (lastTrigger && typeof lastTrigger.focus === "function") {
      lastTrigger.focus();
      lastTrigger = null;
    }
  }

  function closeAllModals() {
    for (const el of $$(".modal-backdrop:not(.hidden)")) {
      el.classList.add("hidden");
    }
    if (lastTrigger && typeof lastTrigger.focus === "function") {
      lastTrigger.focus();
      lastTrigger = null;
    }
  }

  for (const btn of $$("[data-close-modal]")) {
    btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
  }
  for (const backdrop of $$(".modal-backdrop")) {
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) closeModal(backdrop.id);
    });
  }
  document.addEventListener("keydown", (e) => {
    const openModals = $$(".modal-backdrop:not(.hidden)");
    const activeModal = openModals[openModals.length - 1];

    if (e.key === "Escape" && activeModal) {
      closeModal(activeModal.id);
      return;
    }

    if (e.key === "Tab" && activeModal) {
      const focusable = modalFocusableElements(activeModal);
      if (!focusable.length) {
        e.preventDefault();
        activeModal.focus();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (e.shiftKey && (document.activeElement === first || !activeModal.contains(document.activeElement))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (document.activeElement === last || !activeModal.contains(document.activeElement))) {
        e.preventDefault();
        first.focus();
      }
      return;
    }

    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (window.PreppedCommandPalette) window.PreppedCommandPalette.open($("#global-search-trigger"));
      else { openModal("search-modal", $("#global-search-trigger")); loadSearchIndex(); }
      return;
    }

    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === "b") {
      e.preventDefault();
      toggleSidebarCollapse();
      return;
    }

    const activeTag = (document.activeElement?.tagName || "").toUpperCase();
    const typing = activeTag === "INPUT" || activeTag === "TEXTAREA" || activeTag === "SELECT" || document.activeElement?.isContentEditable;
    if (!typing && !activeModal && e.key === "[" && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      toggleSidebarCollapse();
    }
  });

  /* --- Collapsible 224px <-> 68px Sidebar Rail + Auto-Studio Rail on <=1366px --- */
  const SIDEBAR_KEY = "prepped:sidebar_collapsed";
  let userCollapsedSidebar = false;
  try { userCollapsedSidebar = localStorage.getItem(SIDEBAR_KEY) === "true"; } catch {}

  function applySidebarRailState(activeView = null) {
    const view = activeView || document.querySelector(".app-main > section:not(.hidden)")?.id || "dashboard-view";
    const careerActive = view === "career-view" && !$("#career-active")?.classList.contains("hidden");
    const isStudioCompact = window.innerWidth >= 1081 && window.innerWidth <= 1366 && (view === "practice-view" || careerActive);
    const collapsed = userCollapsedSidebar || isStudioCompact;
    document.body.classList.toggle("sidebar-collapsed", collapsed);
    const btn = $("#sidebar-collapse-btn");
    if (btn) {
      btn.setAttribute("aria-pressed", String(userCollapsedSidebar));
      btn.setAttribute("aria-label", collapsed ? "Expand sidebar" : "Collapse sidebar");
    }
  }

  function toggleSidebarCollapse() {
    userCollapsedSidebar = !userCollapsedSidebar;
    try { localStorage.setItem(SIDEBAR_KEY, userCollapsedSidebar ? "true" : "false"); } catch {}
    applySidebarRailState();
  }

  $("#sidebar-collapse-btn")?.addEventListener("click", toggleSidebarCollapse);
  window.addEventListener("resize", () => applySidebarRailState());
  window.addEventListener("prepped:viewchange", (e) => applySidebarRailState(e.detail?.view));
  applySidebarRailState("dashboard-view");

  /* --- Live Sidebar Footer Voice/Offline Status Pill --- */
  async function syncSidebarEngineStatus() {
    const label = $("#sidebar-engine-status");
    const dot = $("#sidebar-status-dot");
    if (!label) return;
    if (navigator.onLine === false) {
      label.textContent = "Offline Ready";
      if (dot) dot.dataset.mode = "offline";
      return;
    }
    try {
      const res = await fetch("/api/voice/status");
      if (!res.ok) return;
      const data = await res.json();
      const engine = String(data?.stt?.engine || "").toLowerCase();
      if (engine.includes("groq")) {
        label.textContent = "Groq Voice Active";
        if (dot) dot.dataset.mode = "remote";
      } else {
        label.textContent = "Local Mode · Private";
        if (dot) dot.dataset.mode = "local";
      }
    } catch {
      label.textContent = "Local Mode · Private";
    }
  }
  window.addEventListener("online", syncSidebarEngineStatus);
  window.addEventListener("offline", syncSidebarEngineStatus);
  syncSidebarEngineStatus();

  /* --- Calm Neutral Memory Due Badge (capped at 99+) --- */
  async function syncMemoryNavBadge() {
    const badge = $("#nav-memory-badge");
    if (!badge) return;
    try {
      const res = await fetch("/api/memory/stats");
      if (!res.ok) return;
      const stats = await res.json();
      const due = Number(stats?.due_count ?? stats?.due ?? 0);
      if (due > 0) {
        badge.textContent = due > 99 ? "99+" : String(due);
        badge.classList.remove("hidden");
      } else {
        badge.textContent = "";
        badge.classList.add("hidden");
      }
    } catch {}
  }
  window.addEventListener("prepped:memory-changed", syncMemoryNavBadge);
  window.addEventListener("prepped:viewchange", (e) => {
    if (e.detail?.view === "dashboard-view" || e.detail?.view === "memory-view") syncMemoryNavBadge();
  });
  syncMemoryNavBadge();

  /* --- Topbar & Dashboard Quick Links --- */
  $("#global-search-trigger")?.addEventListener("click", (e) => {
    if (window.PreppedCommandPalette) window.PreppedCommandPalette.open(e.currentTarget);
    else { openModal("search-modal", e.currentTarget); loadSearchIndex(); }
  });
  $("#help-open-btn")?.addEventListener("click", (e) => openModal("help-modal", e.currentTarget));
  $("#onboarding-open-btn")?.addEventListener("click", (e) => openOnboarding(e.currentTarget));

  /* --- Profile & Memory quick actions --- */
  $("#dashboard-career-button")?.addEventListener("click", () => $("#career-toggle")?.click());
  $("#feedback-save-memory")?.addEventListener("click", () => {
    const fb = window.PreppedApp?.getActiveFeedback?.();
    const firstAns = (fb?.question_feedback || []).find((q) => (q.answer_text || "").trim());
    document.dispatchEvent(new CustomEvent("prepped:memory-save", {
      detail: {
        stayInView: true,
        item_type: "phrase",
        front: "",
        back: "",
        source_type: "practice",
        source_title: fb ? "Project explanation · Attempt " + fb.attempt_number : "Practice feedback",
        source_excerpt: firstAns ? firstAns.answer_text.slice(0, 600) : "",
      },
    }));
  });

  /* --- Mobile Bottom Navigation & More Sheet --- */
  const mobileBtns = $$(".mobile-nav-btn[data-mobile-target]");
  for (const btn of mobileBtns) {
    btn.addEventListener("click", () => {
      const target = document.getElementById(btn.dataset.mobileTarget);
      if (target) target.click();
    });
  }
  $("#mobile-more-trigger")?.addEventListener("click", (e) => openModal("mobile-more-sheet", e.currentTarget));
  for (const btn of $$("[data-sheet-target]")) {
    btn.addEventListener("click", () => {
      closeModal("mobile-more-sheet");
      document.getElementById(btn.dataset.sheetTarget)?.click();
    });
  }
  for (const btn of $$("[data-sheet-modal]")) {
    btn.addEventListener("click", () => {
      closeModal("mobile-more-sheet");
      openModal(btn.dataset.sheetModal);
      if (btn.dataset.sheetModal === "search-modal") { if (window.PreppedCommandPalette) window.PreppedCommandPalette.open(); else loadSearchIndex(); }
    });
  }

  function syncMobileNav(activeView) {
    const viewToTarget = {
      "dashboard-view": "home-toggle",
      "learning-view": "learning-toggle",
      "memory-view": "memory-toggle",
      "home-view": "practice-toggle",
      "practice-view": "practice-toggle",
      "feedback-view": "practice-toggle",
    };
    const activeTarget = viewToTarget[activeView] || "";
    for (const btn of mobileBtns) {
      btn.classList.toggle("is-active", btn.dataset.mobileTarget === activeTarget);
    }
    const moreBtn = $("#mobile-more-trigger");
    if (moreBtn) {
      moreBtn.classList.toggle("is-active", ["career-view", "progress-view", "history-view", "profile-view"].includes(activeView));
    }
  }
  window.addEventListener("prepped:viewchange", (e) => syncMobileNav(e.detail?.view || "dashboard-view"));

  /* --- Global Search Overlay (Ctrl/Cmd+K) --- */
  let searchCache = null;
  async function loadSearchIndex() {
    if (searchCache) {
      renderSearchResults($("#global-search-input")?.value || "");
      return;
    }
    const status = $("#global-search-status");
    if (status) status.textContent = "Loading local curriculum, studios, and memory…";
    const items = [];
    try {
      const [catalogRes, studiosRes, memRes] = await Promise.allSettled([
        fetch("/api/learning/catalog").then((r) => (r.ok ? r.json() : null)),
        fetch("/api/career/studios").then((r) => (r.ok ? r.json() : null)),
        fetch("/api/memory/items?status=all").then((r) => (r.ok ? r.json() : null)),
      ]);
      if (catalogRes.status === "fulfilled" && catalogRes.value?.tracks) {
        for (const track of catalogRes.value.tracks) {
          for (const lesson of track.lessons || []) {
            items.push({
              group: "Lessons",
              title: lesson.title || lesson.id,
              meta: track.title || "Curriculum",
              action: () => {
                closeModal("search-modal");
                $("#learning-toggle")?.click();
                window.dispatchEvent(new CustomEvent("prepped:start-lesson", { detail: { lessonId: lesson.id } }));
              },
            });
          }
        }
      }
      if (studiosRes.status === "fulfilled" && Array.isArray(studiosRes.value?.studios)) {
        for (const studio of studiosRes.value.studios) {
          items.push({
            group: "Career Studios",
            title: studio.title || studio.id,
            meta: studio.description || "Interview studio",
            action: () => {
              closeModal("search-modal");
              $("#career-toggle")?.click();
            },
          });
        }
      }
      const memList = memRes.status === "fulfilled" ? (memRes.value?.items || memRes.value || []) : [];
      if (Array.isArray(memList)) {
        for (const mem of memList) {
          items.push({
            group: "Memory",
            title: mem.front || "Saved item",
            meta: (mem.item_type || "item") + " · " + (mem.back || "").slice(0, 72),
            action: () => {
              closeModal("search-modal");
              $("#memory-toggle")?.click();
            },
          });
        }
      }
      items.push({
        group: "Practice",
        title: "Explain your project to a placement interviewer",
        meta: "Project practice scenario",
        action: () => {
          closeModal("search-modal");
          $("#practice-toggle")?.click();
        },
      });
      items.push({
        group: "Help",
        title: "Privacy, local storage & feedback limits",
        meta: "Help & trust",
        action: () => {
          closeModal("search-modal");
          openModal("help-modal");
        },
      });
      searchCache = items;
      renderSearchResults($("#global-search-input")?.value || "");
    } catch {
      if (status) status.textContent = "Could not load local search index.";
    }
  }

  function renderSearchResults(rawQuery) {
    const container = $("#global-search-results");
    const status = $("#global-search-status");
    if (!container) return;
    const q = rawQuery.trim().toLowerCase();
    const list = (searchCache || []).filter((item) => {
      if (!q) return true;
      return (item.title + " " + item.meta + " " + item.group).toLowerCase().includes(q);
    });
    container.replaceChildren();
    if (!list.length) {
      if (status) status.textContent = 'No matches for "' + rawQuery.trim() + '".';
      return;
    }
    if (status) status.textContent = q ? list.length + " matching items" : "Showing " + Math.min(list.length, 12) + " quick destinations";
    for (const item of list.slice(0, 12)) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "search-result-item";
      const badge = document.createElement("span");
      badge.className = "chip t";
      badge.textContent = item.group;
      const body = document.createElement("span");
      body.className = "search-result-copy";
      const strong = document.createElement("strong");
      strong.textContent = item.title;
      const small = document.createElement("small");
      small.textContent = item.meta;
      body.append(strong, small);
      btn.append(badge, body);
      btn.addEventListener("click", item.action);
      container.append(btn);
    }
  }
  $("#global-search-input")?.addEventListener("input", (e) => renderSearchResults(e.target.value));

  /* --- Lesson Focus Mode & Exit Confirmation Dialog --- */
  const runner = $("#learning-runner");
  const learningViewEl = $("#learning-view");
  if (runner) {
    const syncLessonFocus = () => {
      const active = !runner.classList.contains("hidden") && !learningViewEl?.classList.contains("hidden");
      document.body.classList.toggle("lesson-focus-mode", active);
    };
    const focusObserver = new MutationObserver(syncLessonFocus);
    focusObserver.observe(runner, { attributes: true, attributeFilter: ["class"] });
    if (learningViewEl) focusObserver.observe(learningViewEl, { attributes: true, attributeFilter: ["class"] });
    window.addEventListener("prepped:viewchange", syncLessonFocus);
    syncLessonFocus();
  }
  $("#learning-focus-exit")?.addEventListener("click", (e) => {
    openModal("lesson-exit-dialog", e.currentTarget);
  });
  $("#lesson-exit-keep")?.addEventListener("click", () => closeModal("lesson-exit-dialog"));
  $("#lesson-exit-confirm")?.addEventListener("click", () => {
    closeModal("lesson-exit-dialog");
    $("#learning-exit")?.click();
  });

  /* --- Career Studios Category Filter --- */
  const careerFilterBar = $("#career-filter-bar");
  if (careerFilterBar) {
    careerFilterBar.addEventListener("click", (e) => {
      const tab = e.target.closest("[data-career-filter]");
      if (!tab) return;
      const filter = tab.dataset.careerFilter;
      for (const btn of careerFilterBar.querySelectorAll("[data-career-filter]")) {
        const on = btn === tab;
        btn.classList.toggle("is-active", on);
        btn.setAttribute("aria-selected", String(on));
      }
      for (const card of $$("#career-studio-list .career-studio-card")) {
        const group = (card.dataset.filterGroup || "").toLowerCase();
        const titleText = (card.querySelector("h3")?.textContent || "").toLowerCase();
        const catText = (card.dataset.studioCategory || "").toLowerCase();
        const show =
          filter === "all" ||
          group === filter ||
          (!group && (
            (filter === "project" && (titleText.includes("project") || catText.includes("project"))) ||
            (filter === "hr" && (titleText.includes("hr") || catText.includes("behaviour"))) ||
            (filter === "technical" && (titleText.includes("technical") || catText.includes("computer-science")))
          ));
        card.classList.toggle("hidden", !show);
      }
    });
  }

  /* --- Memory Segmented Filter --- */
  const memoryFilterBar = $("#memory-filter-bar");
  if (memoryFilterBar) {
    memoryFilterBar.addEventListener("click", (e) => {
      const tab = e.target.closest("[data-memory-filter]");
      if (!tab) return;
      const filter = tab.dataset.memoryFilter;
      for (const btn of memoryFilterBar.querySelectorAll("[data-memory-filter]")) {
        const on = btn === tab;
        btn.classList.toggle("is-active", on);
        btn.setAttribute("aria-selected", String(on));
      }
      const reviewSection = $(".memory-review-section");
      if (filter === "due" && reviewSection) {
        reviewSection.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
      }
      for (const card of $$("#memory-items > *")) {
        const text = card.textContent.toLowerCase();
        const srcType = (card.dataset?.sourceType || "").toLowerCase();
        const show = filter === "all" || filter === "due"
          || (filter === "mistake_deck" ? (srcType === "mistake_deck" || srcType === "autopsy") : text.includes(filter));
        card.classList.toggle("hidden", !show);
      }
    });
  }

  /* --- Progress 4-Tab Workspace (Overview · Plan & Goals · Skills · Backup & Data) --- */
  function setProgressTab(tabKey) {
    const bar = $("#progress-tabs");
    if (!bar) return;
    for (const btn of bar.querySelectorAll("[data-progress-tab]")) {
      const on = btn.dataset.progressTab === tabKey;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-selected", String(on));
    }
    for (const panel of $$("#progress-view [data-progress-panel]")) {
      panel.classList.toggle("hidden", panel.dataset.progressPanel !== tabKey);
    }
  }
  $("#progress-tabs")?.addEventListener("click", (e) => {
    const tab = e.target.closest("[data-progress-tab]");
    if (tab) setProgressTab(tab.dataset.progressTab);
  });

  /* --- History 2-Tab Workspace (All activity · Project sessions) --- */
  function setHistoryTab(tabKey) {
    const bar = $("#history-tabs");
    if (!bar) return;
    for (const btn of bar.querySelectorAll("[data-history-tab]")) {
      const on = btn.dataset.historyTab === tabKey;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-selected", String(on));
    }
    for (const panel of $$("#history-view [data-history-panel]")) {
      panel.classList.toggle("hidden", panel.dataset.historyPanel !== tabKey);
    }
  }
  $("#history-tabs")?.addEventListener("click", (e) => {
    const tab = e.target.closest("[data-history-tab]");
    if (tab) setHistoryTab(tab.dataset.historyTab);
  });

  window.PreppedUI = { setProgressTab, setHistoryTab, openModal, closeModal };

  /* --- 4-Step Non-Blocking Guided Onboarding (Screen A · Prepped Atelier) --- */
  const ONBOARD_KEY = "prepped:onboarding_draft_v2";
  let onboardStep = 1;
  let onboardVoiceStatus = null;
  let onboardMicState = "idle"; // idle | checking | ready | denied | unavailable
  let onboardData = {
    goals: ["english_fluency", "placement_interviews"],
    confidence: "developing",
    dailyMinutes: 10,
    studyYear: "",
    branch: "",
  };

  function saveOnboardDraft() {
    try {
      localStorage.setItem(ONBOARD_KEY, JSON.stringify({ step: onboardStep, data: onboardData }));
    } catch {}
  }

  function loadOnboardDraft() {
    try {
      const raw = localStorage.getItem(ONBOARD_KEY);
      if (!raw) return false;
      const parsed = JSON.parse(raw);
      if (parsed && parsed.step >= 2 && parsed.step <= 4) {
        onboardStep = parsed.step;
        onboardData = { ...onboardData, ...(parsed.data || {}) };
        return true;
      }
    } catch {}
    return false;
  }

  async function refreshOnboardVoiceStatus() {
    try {
      const res = await fetch("/api/voice/status");
      if (res.ok) onboardVoiceStatus = await res.json();
    } catch {
      onboardVoiceStatus = null;
    }
    if (onboardStep === 3) renderOnboardingStep();
  }

  function openOnboarding(trigger) {
    const resumed = loadOnboardDraft();
    if (!resumed) onboardStep = 1;
    onboardMicState = "idle";
    $("#onboarding-resume-banner")?.classList.toggle("hidden", !resumed);
    renderOnboardingStep();
    openModal("onboarding-modal", trigger);
    refreshOnboardVoiceStatus();
  }
  window.PreppedUI.openOnboarding = openOnboarding;

  async function persistOnboardingProfile() {
    const primaryGoal = onboardData.goals[0] || "placement_interviews";
    const areaMap = {
      english_fluency: "speaking_fluency",
      placement_interviews: "hr_interviews",
      professional_communication: "professional_communication",
      project_communication: "project_explanation",
      technical_interviews: "technical_interviews",
    };
    const improvementAreas = onboardData.goals.map((g) => areaMap[g]).filter(Boolean);
    const payload = {
      primary_goal: primaryGoal,
      confidence_level: onboardData.confidence,
      improvement_areas: improvementAreas,
    };
    if (onboardData.studyYear) payload.study_year = Number(onboardData.studyYear);
    if ((onboardData.branch || "").trim()) payload.branch = onboardData.branch.trim();

    const res = await fetch("/api/profile", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error("Could not save profile settings.");
    try {
      localStorage.removeItem(ONBOARD_KEY);
      localStorage.setItem("prepped:preferred_minutes", String(onboardData.dailyMinutes || 10));
    } catch {}
  }

  function renderOnboardingStep() {
    const body = $("#onboarding-step-body");
    const err = $("#onboarding-error");
    const pb = $("#onboarding-pb-fill");
    const count = $("#onboarding-step-count");
    const backBtn = $("#onboarding-back");
    const skipBtn = $("#onboarding-skip");
    const nextBtn = $("#onboarding-next");
    if (!body) return;
    if (err) err.textContent = "";
    if (pb) pb.style.width = Math.round((onboardStep / 4) * 100) + "%";
    if (count) count.textContent = onboardStep + "/4";
    if (backBtn) backBtn.disabled = onboardStep <= 1;
    if (skipBtn) {
      skipBtn.classList.remove("hidden");
      skipBtn.textContent = onboardStep === 1 ? "Skip setup for now" : "Skip this step";
    }
    if (nextBtn) {
      nextBtn.textContent =
        onboardStep === 1
          ? "Personalize (60s) →"
          : onboardStep === 4
          ? "Save & enter Today →"
          : "Continue →";
    }

    const mk = (tag, cls, text) => {
      const n = document.createElement(tag);
      if (cls) n.className = cls;
      if (text !== undefined && text !== null) n.textContent = String(text);
      return n;
    };
    body.replaceChildren();

    if (onboardStep === 1) {
      const wrap = mk("div", "onboarding-welcome onboarding-atelier-hero");
      const h2 = mk("h2", "", "Speak clearly. Interview with evidence.");
      h2.id = "onboarding-title";
      const facts = mk("ul", "onboarding-trust-list");
      for (const [lead, detail] of [
        ["Private SQLite storage: ", "Your profile, answers, and memory stay locally on this device."],
        ["Voice-first, text-equal: ", "Speak aloud or type anytime. Raw audio is never persisted."],
        ["Honest evidence, no fake scores: ", "Feedback quotes your exact words instead of inventing grades."],
      ]) {
        const li = mk("li", "");
        li.append(mk("strong", "", lead), document.createTextNode(detail));
        facts.append(li);
      }
      wrap.append(
        mk("span", "chip t", "Local-first · ₹0 mandatory spend"),
        h2,
        mk("p", "", "A calm speaking and placement rehearsal studio built for engineering students."),
        facts
      );
      body.append(wrap);
    } else if (onboardStep === 2) {
      const opts = [
        ["english_fluency", "English fluency", "Speak naturally without freezing"],
        ["placement_interviews", "Placement interviews", "HR and behavioural rounds"],
        ["technical_interviews", "Technical explanations", "DSA, CS fundamentals & trade-offs"],
        ["project_communication", "Project defense", "Explain your work and ownership"],
      ];
      const h2 = mk("h2", "", "Shape your starting path");
      h2.id = "onboarding-title";
      const grid = mk("div", "opt-grid-2");
      for (const [val, title, desc] of opts) {
        const on = onboardData.goals.includes(val);
        const btn = mk("button", "opt" + (on ? " on" : ""));
        btn.type = "button";
        btn.dataset.goal = val;
        btn.setAttribute("aria-pressed", String(on));
        const bx = mk("span", "bx" + (on ? " on" : ""), on ? "✓" : "");
        bx.setAttribute("aria-hidden", "true");
        const copy = mk("span");
        copy.append(mk("strong", "", title), mk("small", "", desc));
        btn.append(bx, copy);
        btn.addEventListener("click", () => {
          if (onboardData.goals.includes(val)) onboardData.goals = onboardData.goals.filter((g) => g !== val);
          else onboardData.goals.push(val);
          saveOnboardDraft();
          renderOnboardingStep();
        });
        grid.append(btn);
      }

      const comfortLabel = mk("p", "lab onboarding-sublabel", "SPEAKING COMFORT RIGHT NOW");
      const comfortRow = mk("div", "time-choice-row");
      for (const [val, label] of [
        ["beginner", "Just starting"],
        ["developing", "Comfortable, pause often"],
        ["confident", "Polishing delivery"],
      ]) {
        const b = mk("button", "button " + (onboardData.confidence === val ? "button-primary" : "button-secondary"), label);
        b.type = "button";
        b.setAttribute("aria-pressed", String(onboardData.confidence === val));
        b.addEventListener("click", () => {
          onboardData.confidence = val;
          saveOnboardDraft();
          renderOnboardingStep();
        });
        comfortRow.append(b);
      }

      const durLabel = mk("p", "lab onboarding-sublabel", "DAILY STUDY BUDGET");
      const durRow = mk("div", "time-choice-row");
      for (const m of [5, 10, 20]) {
        const b = mk("button", "button " + (onboardData.dailyMinutes === m ? "button-primary" : "button-secondary"), m + " min / day");
        b.type = "button";
        b.setAttribute("aria-pressed", String(onboardData.dailyMinutes === m));
        b.addEventListener("click", () => {
          onboardData.dailyMinutes = m;
          saveOnboardDraft();
          renderOnboardingStep();
        });
        durRow.append(b);
      }

      const optRow = mk("div", "profile-fields onboarding-optional-fields");
      const yWrap = mk("div");
      const yLbl = mk("label", "", "Study year (optional)");
      yLbl.setAttribute("for", "onboard-year");
      const ySel = mk("select");
      ySel.id = "onboard-year";
      for (const [v, t] of [["", "Leave blank"], ["1", "1st year"], ["2", "2nd year"], ["3", "3rd year"], ["4", "4th year"]]) {
        const o = mk("option", "", t);
        o.value = v;
        if (String(onboardData.studyYear) === v) o.selected = true;
        ySel.append(o);
      }
      ySel.addEventListener("change", (e) => { onboardData.studyYear = e.target.value; saveOnboardDraft(); });
      yWrap.append(yLbl, ySel);

      const bWrap = mk("div");
      const bLbl = mk("label", "", "Branch / discipline (optional)");
      bLbl.setAttribute("for", "onboard-branch");
      const bIn = mk("input");
      bIn.id = "onboard-branch";
      bIn.maxLength = 100;
      bIn.placeholder = "e.g. CSE, ECE, Mechanical";
      bIn.value = onboardData.branch || "";
      bIn.addEventListener("input", (e) => { onboardData.branch = e.target.value; saveOnboardDraft(); });
      bWrap.append(bLbl, bIn);
      optRow.append(yWrap, bWrap);

      body.append(h2, mk("p", "section-help", "Optional — change anytime in Profile without losing progress."), grid, comfortLabel, comfortRow, durLabel, durRow, optRow);
    } else if (onboardStep === 3) {
      const h2 = mk("h2", "", "Optional voice & speaker check");
      h2.id = "onboarding-title";
      const engineName = String(onboardVoiceStatus?.stt?.engine || "local");
      const isGroq = engineName.toLowerCase().includes("groq");
      const sttAvailable = Boolean(onboardVoiceStatus?.stt?.available);
      const ttsAvailable = Boolean(onboardVoiceStatus?.tts?.available);

      const statusBox = mk("div", "onboarding-voice-card");
      statusBox.append(
        mk("span", isGroq ? "chip a" : "chip t", isGroq ? "Groq Whisper · Disclosed remote audio" : sttAvailable ? "Offline Voice · Local Vosk" : "Text Mode Ready"),
        mk("p", "section-help", sttAvailable
          ? (isGroq
              ? "When you record, audio is sent to Groq for transcription and never stored by Prepped. You always review and edit the transcript before submitting."
              : "Transcription runs privately on this device with zero cloud audio upload.")
          : "Local speech recognition is not installed yet. Every lesson, scenario, and interview studio works 100% by typing.")
      );

      if (isGroq) {
        const disc = mk("div", "al al-info");
        disc.append(mk("div", "", "Pre-permission notice: Granting microphone access sends recorded clips to Groq Whisper solely for transcription. Prepped never persists raw audio."));
        statusBox.append(disc);
      }

      const actions = mk("div", "career-project-actions");
      const micBtn = mk("button", "button button-secondary", onboardMicState === "checking" ? "Checking microphone…" : "Test microphone");
      micBtn.type = "button";
      micBtn.disabled = onboardMicState === "checking";
      micBtn.addEventListener("click", async () => {
        if (!navigator.mediaDevices?.getUserMedia) {
          onboardMicState = "unavailable";
          renderOnboardingStep();
          return;
        }
        onboardMicState = "checking";
        renderOnboardingStep();
        try {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          stream.getTracks().forEach((t) => t.stop());
          onboardMicState = "ready";
        } catch (e) {
          onboardMicState = e?.name === "NotAllowedError" ? "denied" : "unavailable";
        }
        renderOnboardingStep();
      });

      const spkBtn = mk("button", "button button-quiet", ttsAvailable ? "Play sample prompt" : "Speaker check (TTS optional)");
      spkBtn.type = "button";
      spkBtn.disabled = !ttsAvailable;
      spkBtn.addEventListener("click", async () => {
        try {
          const res = await fetch("/api/voice/tts", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text: "Welcome to Prepped. Describe one project you built and what you personally owned." }),
          });
          if (!res.ok) return;
          const blob = await res.blob();
          const url = URL.createObjectURL(blob);
          const audio = new Audio(url);
          audio.onended = () => URL.revokeObjectURL(url);
          audio.play().catch(() => URL.revokeObjectURL(url));
        } catch {}
      });
      actions.append(micBtn, spkBtn);
      statusBox.append(actions);

      if (onboardMicState === "ready") {
        statusBox.append(mk("div", "al al-success", "Microphone connected and released cleanly. You're ready for voice or text practice."));
      } else if (onboardMicState === "denied") {
        statusBox.append(mk("div", "al al-attention", "Microphone permission was blocked. Text mode is ready—you can unblock the microphone anytime in browser settings."));
      } else if (onboardMicState === "unavailable") {
        statusBox.append(mk("div", "al al-info", "No microphone detected right now. Text mode is ready across every lesson and studio."));
      }

      body.append(h2, mk("p", "section-help", "Check audio now or skip straight ahead—text input is always equal."), statusBox);
    } else {
      const wrap = mk("div", "onboarding-ready");
      const h2 = mk("h2", "", "Your starter plan is ready");
      h2.id = "onboarding-title";
      const goalNames = {
        english_fluency: "English fluency",
        placement_interviews: "Placement interviews",
        technical_interviews: "Technical explanations",
        project_communication: "Project defense",
        professional_communication: "Professional communication",
      };
      const primaryTitle = goalNames[onboardData.goals[0]] || "Placement interviews";

      const summary = mk("div", "opt-stack");
      const card1 = mk("div", "opt");
      const c1 = mk("span");
      c1.append(mk("strong", "", "Primary focus: " + primaryTitle), mk("small", "", (onboardData.dailyMinutes || 10) + " min/day budget · Transparent route in Learn & Today"));
      card1.append(c1);

      const card2 = mk("div", "opt");
      const c2 = mk("span");
      c2.append(mk("strong", "", "Optional 3-Minute Baseline Check"), mk("small", "", "Records a private starting snapshot — never assigns a level or score"));
      card2.append(c2);
      summary.append(card1, card2);

      const baselineBtn = mk("button", "button button-secondary", "Start 3-minute baseline check →");
      baselineBtn.type = "button";
      baselineBtn.addEventListener("click", async () => {
        try {
          await persistOnboardingProfile();
          closeModal("onboarding-modal");
          showToast("Profile saved. Launching baseline check…");
          $("#learning-toggle")?.click();
          window.setTimeout(() => $("#learning-diagnostic-start")?.click(), 220);
        } catch (error) {
          if (err) err.textContent = error.message || "Could not save profile.";
        }
      });

      wrap.append(
        mk("span", "chip g", "Ready on this device"),
        h2,
        mk("p", "section-help", "Choose whether to take a low-stakes baseline snapshot or head straight into Today."),
        summary,
        baselineBtn
      );
      body.append(wrap);
    }
  }

  $("#onboarding-back")?.addEventListener("click", () => {
    if (onboardStep > 1) {
      onboardStep -= 1;
      saveOnboardDraft();
      renderOnboardingStep();
    }
  });
  $("#onboarding-skip")?.addEventListener("click", () => {
    if (onboardStep === 1) {
      closeModal("onboarding-modal");
      return;
    }
    if (onboardStep < 4) {
      onboardStep += 1;
      saveOnboardDraft();
      renderOnboardingStep();
    } else {
      closeModal("onboarding-modal");
    }
  });
  $("#onboarding-next")?.addEventListener("click", async () => {
    if (onboardStep === 2 && onboardData.goals.length === 0) {
      const err = $("#onboarding-error");
      if (err) err.textContent = "Choose at least one goal to continue, or skip this step.";
      return;
    }
    if (onboardStep < 4) {
      onboardStep += 1;
      saveOnboardDraft();
      renderOnboardingStep();
      return;
    }
    try {
      await persistOnboardingProfile();
      closeModal("onboarding-modal");
      showToast("Profile saved locally.");
      $("#dashboard-refresh")?.click();
    } catch (error) {
      const err = $("#onboarding-error");
      if (err) err.textContent = error.message || "Could not save profile.";
    }
  });

  /* --- Settings Anchor Rail Click & Scroll-Spy Active Tracking --- */
  const anchorLinks = Array.from(document.querySelectorAll(".settings-anchor-rail .settings-anchor-link"));
  if (anchorLinks.length) {
    const setAnchorActive = (href) => {
      anchorLinks.forEach((lnk) => lnk.classList.toggle("is-active", lnk.getAttribute("href") === href));
    };
    anchorLinks.forEach((lnk) => {
      lnk.addEventListener("click", () => setAnchorActive(lnk.getAttribute("href")));
    });
    if ("IntersectionObserver" in window) {
      const targets = anchorLinks
        .map((lnk) => document.querySelector(lnk.getAttribute("href")))
        .filter(Boolean);
      const spy = new IntersectionObserver(
        (entries) => {
          const visible = entries.find((e) => e.isIntersecting);
          if (visible && visible.target.id) {
            setAnchorActive("#" + visible.target.id);
          }
        },
        { rootMargin: "-90px 0px -65% 0px", threshold: 0 }
      );
      targets.forEach((t) => spy.observe(t));
    }
  }
})();
