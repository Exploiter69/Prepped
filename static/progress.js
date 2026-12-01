(() => {
  "use strict";
  const $ = (selector) => document.querySelector(selector);
  const viewIds = ["home-view", "practice-view", "feedback-view", "history-view", "learning-view", "career-view", "progress-view"];
  const state = { overview: null, editingGoalId: null, archivedVisible: false, dismissedVisible: false, dismissedCount: 0 };

  async function request(url, options = {}) {
    const response = await fetch(url, options);
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "The request could not be completed.");
    return body;
  }

  function showProgress() {
    window.PreppedVoice?.stopAll();
    window.PreppedApp?.showView("progress-view");
    load();
  }

  async function waitForElement(selector, matches) {
    for (let frame = 0; frame < 300; frame += 1) {
      const found = [...document.querySelectorAll(selector)].find(matches);
      if (found) return found;
      await new Promise(resolve => requestAnimationFrame(resolve));
    }
    return null;
  }

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = String(text);
    return element;
  }

  function renderSummary(summary) {
    const total = ["lessons_completed", "practice_sessions_completed", "interviews_completed", "memory_reviews_completed"].reduce((sum, key) => sum + Math.max(0, Number(summary[key]) || 0), 0);
    const note = $("#progress-insight-note");
    if (note) note.textContent = total === 0 ? "Your starting point is simple: complete one small activity and it will appear here. Nothing is scored or ranked." : "You have saved " + total + " completed learning and practice activities across this workspace. These records show what you did—not how capable you are.";
    const target = $("#progress-summary");
    target.replaceChildren();
    const stats = [
      [summary.lessons_completed, "Lessons completed"],
      [summary.practice_sessions_completed, "Project sessions"],
      [summary.interviews_completed, "Interviews completed"],
      [summary.memory_reviews_completed, "Memory reviews"],
      [summary.due_memory_items, "Notes due"],
      [summary.active_goals, "Active goals"],
    ];
    for (const [value, label] of stats) {
      const card = node("div", "progress-stat");
      card.append(node("strong", "", value), node("span", "", label));
      target.append(card);
    }
  }

  function skillCoverageStage(skill) {
    const done = Number(skill.completed_lessons || 0);
    const pct = Number(skill.completion_percent || 0);
    if (done <= 0) return { label: "Not Started", cls: "stage-not-started" };
    if (pct >= 100 || done >= 3) return { label: "Evidenced", cls: "stage-evidenced" };
    if (done >= 2 || pct >= 50) return { label: "Reinforced", cls: "stage-reinforced" };
    return { label: "Practiced", cls: "stage-practiced" };
  }

  function renderSkills(skills) {
    const target = $("#progress-skills");
    target.replaceChildren();
    const domainDefs = [
      { key: "english", title: "English Foundations", match: (id) => String(id).startsWith("english.") },
      { key: "communication", title: "Communication & Clarity", match: (id) => String(id).startsWith("communication.") },
      { key: "interview", title: "Interview & Placement", match: (id) => String(id).startsWith("interview.") },
    ];
    for (const domain of domainDefs) {
      const groupSkills = (skills || []).filter((s) => domain.match(s.skill_id || s.id || ""));
      if (!groupSkills.length) continue;
      const groupWrap = node("div", "skill-domain-group");
      groupWrap.dataset.skillDomain = domain.key;
      const heading = node("h4", "skill-domain-heading", domain.title + " (" + groupSkills.length + ")");
      const grid = node("div", "skill-domain-grid");
      for (const skill of groupSkills) {
        const card = node("article", "progress-skill");
        const title = node("h4", "", skill.title);
        const stage = skillCoverageStage(skill);
        const bandLabel = skill.band_label || (skill.completed_lessons > 0 ? "Lesson evidence recorded" : "Evidence not yet recorded");
        const headerRow = node("div", "skill-card-badges");
        const stateLabel = node("span", "progress-skill-state olm-band-" + (skill.evidence_band || "not_yet_evidenced"), bandLabel);
        const stagePill = node("span", "chip skill-stage-pill " + stage.cls, stage.label);
        headerRow.append(stateLabel, stagePill);
        const description = node("p", "", skill.description);
        const count = node("p", "", skill.completed_lessons + " of " + skill.available_lessons + " linked lessons completed");
        const track = node("div", "progress-track-small");
        track.setAttribute("role", "progressbar");
        track.setAttribute("aria-label", skill.title + " lesson coverage");
        track.setAttribute("aria-valuemin", "0");
        track.setAttribute("aria-valuemax", "100");
        track.setAttribute("aria-valuenow", String(skill.completion_percent));
        const fill = node("span");
        fill.style.width = skill.completion_percent + "%";
        track.append(fill);
        const evidence = node("p", "progress-skill-evidence", skill.evidence.length
          ? "Completed lesson evidence: " + skill.evidence.map((item) => item.title).join(", ")
          : "No completed lesson evidence yet. Try a linked lesson to begin a record.");
        card.append(headerRow, title, description, count, track, evidence);
        if (skill.evidence.length) {
          const links = node("div", "olm-evidence-links");
          for (const ev of skill.evidence.slice(0, 3)) {
            const btn = node("button", "button button-quiet inline-save-btn", "Open: " + ev.title);
            btn.type = "button";
            btn.addEventListener("click", () => window.dispatchEvent(new CustomEvent("prepped:start-lesson", { detail: { lessonId: ev.lesson_id } })));
            links.append(btn);
          }
          card.append(links);
        }
        grid.append(card);
      }
      groupWrap.append(heading, grid);
      target.append(groupWrap);
    }
  }

  function renderWeek(days) {
    const weekTotal = days.reduce((sum, item) => sum + Math.max(0, Number(item.count) || 0), 0);
    const weekSummary = $("#progress-week-summary");
    if (weekSummary) weekSummary.textContent = weekTotal === 0 ? "No completed activities are recorded in this seven-day window yet. Your earlier work remains in history." : weekTotal + " completed " + (weekTotal === 1 ? "activity" : "activities") + " recorded in the last seven days. This is activity, not a streak or learning-gain measure.";
    const target = $("#progress-week");
    target.replaceChildren();
    const max = Math.max(1, ...days.map(item => item.count));
    for (const day of days) {
      const cell = node("div", "progress-day");
      cell.setAttribute("role", "img");
      cell.setAttribute("aria-label", day.date + ": " + day.count + " completed activities");
      const bar = node("div", "progress-day-bar");
      bar.setAttribute("aria-hidden", "true");
      const fill = node("span");
      fill.style.height = (day.count ? Math.max(8, (day.count / max) * 100) : 0) + "%";
      bar.append(fill);
      const label = node("small", "", new Date(day.date + "T12:00:00").toLocaleDateString(undefined, { weekday: "short" }));
      label.title = day.date + " · " + day.count + " completed activities";
      cell.append(bar, label);
      target.append(cell);
    }
  }

  function renderHeatmap(days) {
    const grid = $("#progress-heatmap");
    const readout = $("#progress-heatmap-readout");
    if (!grid) return;
    grid.replaceChildren();
    if (!days.length) {
      if (readout) readout.textContent = "Complete a lesson, practice session, interview, or review to populate your 12-week calendar.";
      return;
    }
    const totalActiveDays = days.filter((d) => d.count > 0).length;
    if (readout) {
      readout.textContent = totalActiveDays
        ? totalActiveDays + " active day(s) in the last 12 weeks. Select any square for details."
        : "No saved learning activity in the last 12 weeks yet. Page visits are never counted.";
    }
    for (let weekIdx = 0; weekIdx < days.length; weekIdx += 7) {
      const col = node("div", "heatmap-week-col");
      for (const day of days.slice(weekIdx, weekIdx + 7)) {
        const cell = node("button", "heatmap-cell");
        cell.type = "button";
        const level = day.count === 0 ? 0 : day.count === 1 ? 1 : day.count <= 3 ? 2 : day.count <= 5 ? 3 : 4;
        cell.dataset.level = String(level);
        const parts = [];
        if (day.lessons) parts.push(day.lessons + " lesson(s)");
        if (day.practice) parts.push(day.practice + " practice");
        if (day.interviews) parts.push(day.interviews + " interview(s)");
        if (day.reviews) parts.push(day.reviews + " review(s)");
        const summary = day.date + ": " + (parts.length ? parts.join(" · ") : "No saved activity");
        cell.title = summary;
        cell.setAttribute("aria-label", summary);
        cell.addEventListener("click", () => {
          if (readout) readout.textContent = summary;
          if (day.count > 0 && window.PreppedFilterHistoryDate) {
            window.PreppedFilterHistoryDate(day.date);
          }
        });
        cell.addEventListener("focus", () => { if (readout) readout.textContent = summary; });
        col.append(cell);
      }
      grid.append(col);
    }
  }

  function buildSparklineSvg(values, color) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 120 34");
    svg.setAttribute("class", "trend-sparkline");
    svg.setAttribute("aria-hidden", "true");
    const valid = values.filter((v) => typeof v === "number" && Number.isFinite(v));
    if (!valid.length) return svg;
    const min = Math.min(...valid);
    const max = Math.max(...valid);
    const span = max - min || 1;
    const pts = valid.map((val, idx) => {
      const x = valid.length === 1 ? 60 : Math.round((idx / (valid.length - 1)) * 112 + 4);
      const y = Math.round(30 - ((val - min) / span) * 24);
      return `${x},${y}`;
    });
    const poly = document.createElementNS(ns, "polyline");
    poly.setAttribute("fill", "none");
    poly.setAttribute("stroke", color);
    poly.setAttribute("stroke-width", "2.2");
    poly.setAttribute("stroke-linecap", "round");
    poly.setAttribute("stroke-linejoin", "round");
    poly.setAttribute("points", pts.join(" "));
    svg.append(poly);
    return svg;
  }

  function renderDeliveryTrends(trends) {
    const grid = $("#progress-trends-grid");
    const badge = $("#progress-trends-sample");
    const note = $("#progress-trends-note");
    if (!grid) return;
    const pts = trends?.points || [];
    const n = Number(trends?.sample_count || pts.length || 0);
    if (badge) badge.textContent = n + (n === 1 ? " session" : " sessions");
    if (note && trends?.note) note.textContent = trends.note;
    if (window.PreppedCharts?.renderDeliveryTrends) {
      window.PreppedCharts.renderDeliveryTrends(grid, trends);
      return;
    }
    grid.replaceChildren();
    if (!pts.length) return;

    const series = [
      { label: "Speaking pace (WPM)", vals: pts.map((p) => p.wpm), unit: " WPM", color: "#0F766E" },
      { label: "Detected fillers", vals: pts.map((p) => p.fillers), unit: "", color: "#B26A00" },
      { label: "Lexical variety (MATTR)", vals: pts.map((p) => p.mattr), unit: "", color: "#2E7D45" },
      { label: "Pauses / min", vals: pts.map((p) => p.pauses_per_minute), unit: "/m", color: "#7C4DCC" },
    ];
    for (const s of series) {
      const nums = s.vals.filter((v) => typeof v === "number" && Number.isFinite(v));
      const card = node("div", "trend-card");
      const latest = nums.length ? nums[nums.length - 1] + s.unit : "—";
      card.append(node("span", "section-help", s.label), node("strong", "", latest), buildSparklineSvg(nums, s.color));
      grid.append(card);
    }
  }


  function renderGoals(goals, archived = []) {
    const target = $("#progress-goals");
    target.replaceChildren();
    const archivedTarget = $("#progress-archived-goals");
    archivedTarget.replaceChildren();
    archivedTarget.classList.toggle("hidden", !state.archivedVisible);
    $("#goal-archive-toggle").textContent = state.archivedVisible ? "Hide archived goals" : "Show archived goals";
    $("#goal-archive-toggle").setAttribute("aria-expanded", String(state.archivedVisible));
    $("#goal-count").textContent = goals.length + " active";
    if (!goals.length) {
      target.append(node("p", "progress-empty", "No active goals yet. Add a small target above; it will count saved activity, not estimate ability."));
    }
    for (const goal of goals) {
      const row = node("article", "progress-row");
      const details = node("div");
      details.append(node("strong", "", goal.title));
      const type = goal.goal_type.replaceAll("_", " ");
      details.append(node("p", "", goal.current_count + " / " + goal.target_count + " " + type +
        (goal.reached_target ? " · target reached" : " · " + goal.remaining + " to go") +
        (goal.due_date ? " · target date " + goal.due_date : "")));
      if (goal.description) details.append(node("p", "", goal.description));
      const actions = node("div", "progress-row-actions");
      const edit = node("button", "button button-quiet", "Edit");
      edit.type = "button";
      edit.addEventListener("click", () => {
        state.editingGoalId = goal.id;
        $("#goal-title").value = goal.title;
        $("#goal-description").value = goal.description || "";
        $("#goal-type").value = goal.goal_type;
        $("#goal-target").value = String(goal.target_count);
        $("#goal-date").value = goal.due_date || "";
        $("#goal-form button[type='submit']").textContent = "Save goal";
        $("#goal-cancel-edit").classList.remove("hidden");
        $("#goal-title").focus();
      });
      const archive = node("button", "button button-quiet", "Archive");
      archive.type = "button";
      archive.addEventListener("click", async () => {
        try { await request("/api/goals/" + encodeURIComponent(goal.id) + "/archive", { method: "POST" }); await load(); }
        catch (error) { setStatus(error.message, true); }
      });
      const remove = node("button", "button button-quiet", "Delete");
      remove.type = "button";
      remove.addEventListener("click", async () => {
        if (!window.confirm("Permanently delete this goal? Activity records will not be deleted.")) return;
        try { await request("/api/goals/" + encodeURIComponent(goal.id), { method: "DELETE" }); await load(); }
        catch (error) { setStatus(error.message, true); }
      });
      actions.append(edit, archive, remove);
      row.append(details, actions);
      target.append(row);
    }
    for (const goal of archived) {
      const row = node("article", "progress-row");
      const details = node("div");
      details.append(node("strong", "", goal.title), node("p", "", "Archived · " + goal.current_count + " / " + goal.target_count + " " + goal.goal_type.replaceAll("_", " ")));
      const actions = node("div", "progress-row-actions");
      const restore = node("button", "button button-secondary", "Restore");
      restore.type = "button";
      restore.addEventListener("click", async () => {
        try { await request("/api/goals/" + encodeURIComponent(goal.id) + "/restore", { method: "POST" }); await load(); }
        catch (error) { setStatus(error.message, true); }
      });
      const remove = node("button", "button button-quiet", "Delete");
      remove.type = "button";
      remove.addEventListener("click", async () => {
        if (!window.confirm("Permanently delete this archived goal? Activity records will not be deleted.")) return;
        try { await request("/api/goals/" + encodeURIComponent(goal.id), { method: "DELETE" }); await load(); }
        catch (error) { setStatus(error.message, true); }
      });
      actions.append(restore, remove);
      row.append(details, actions);
      archivedTarget.append(row);
    }
    if (!archived.length) archivedTarget.append(node("p", "progress-empty", "No archived goals."));
  }

  function renderActivity(items) {
    const target = $("#progress-activity");
    target.replaceChildren();
    if (!items.length) {
      target.append(node("p", "progress-empty", "Your completed lessons, practice, interviews and memory reviews will appear here."));
      return;
    }
    for (const item of items) {
      const row = node("div", "progress-row");
      const date = item.occurred_at ? new Date(item.occurred_at).toLocaleString() : "Date unavailable";
      row.append(node("strong", "", item.title), node("p", "", date));
      target.append(row);
    }
  }

  async function openRecommendation(item) {
    if (item.kind === "goal" || item.kind === "choose_goal") {
      $("#goal-title").focus();
      return;
    }
    if (item.kind === "resume_practice") {
      $("#history-toggle").click();
      const button = await waitForElement("#history-list button[data-session-id]", el => el.dataset.sessionId === item.target_id);
      if (button) button.click();
      return;
    }
    if (item.kind === "resume_interview") {
      $("#career-toggle").click();
      const button = await waitForElement("#career-history-list button[data-session-id]", el => el.dataset.sessionId === item.target_id);
      if (button) button.click();
      return;
    }
    if (item.kind === "resume_lesson" || item.kind === "lesson" || item.kind === "review_memory") {
      $("#learning-toggle").click();
      if (item.kind === "resume_lesson") {
        const button = await waitForElement("#learning-resume-list button[data-attempt-id]", el => el.dataset.attemptId === item.target_id);
        if (button) button.click();
      } else if (item.kind === "lesson") {
        const button = await waitForElement("[data-lesson-id]", el => el.dataset.lessonId === item.target_id);
        if (button) button.click();
      } else {
        $("#memory-view")?.scrollIntoView({ behavior: "smooth", block: "start" });
      }
      return;
    }
    if (item.kind === "practice") $("#start-button")?.click();
    if (item.kind === "career") $("#career-toggle")?.click();
  }

  function renderRecommendations(items, dismissed) {
    const target = $("#progress-recommendations");
    target.replaceChildren();
    for (const item of items) {
      const row = node("div", "progress-row");
      const details = node("div");
      details.append(node("strong", "", item.title), node("p", "", item.reason));
      const actions = node("div", "progress-row-actions");
      const action = node("button", "button button-secondary", "Open");
      action.type = "button";
      action.addEventListener("click", () => openRecommendation(item));
      const dismiss = node("button", "button button-quiet", "Dismiss");
      dismiss.type = "button";
      dismiss.addEventListener("click", async () => {
        try {
          await request("/api/progress/recommendations/dismiss", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify(item),
          });
          await load();
        } catch (error) { setStatus(error.message, true); }
      });
      actions.append(action, dismiss);
      row.append(details, actions);
      target.append(row);
    }
    if (!items.length) target.append(node("p", "progress-empty", "No suggested next steps right now. Your saved work remains available from Learning, Career, and History."));
    const dismissedTarget = $("#progress-dismissed-recommendations");
    state.dismissedCount = dismissed.length;
    dismissedTarget.replaceChildren();
    dismissedTarget.classList.toggle("hidden", !state.dismissedVisible);
    $("#progress-dismissed-toggle").textContent = (state.dismissedVisible ? "Hide dismissed suggestions (" : "Show dismissed suggestions (") + dismissed.length + ")";
    $("#progress-dismissed-toggle").setAttribute("aria-expanded", String(state.dismissedVisible));
    for (const item of dismissed) {
      const row = node("div", "progress-row");
      const details = node("div");
      details.append(node("strong", "", item.title), node("p", "", item.reason));
      const restore = node("button", "button button-secondary", "Restore suggestion");
      restore.type = "button";
      restore.addEventListener("click", async () => {
        try {
          await request("/api/progress/recommendations/restore", {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ kind: item.kind, target_id: item.target_id }),
          });
          await load();
        } catch (error) { setStatus(error.message, true); }
      });
      row.append(details, restore);
      dismissedTarget.append(row);
    }
    if (!dismissed.length) dismissedTarget.append(node("p", "progress-empty", "No dismissed suggestions."));
  }

  function setStatus(message, isError = false) {
    $("#progress-status").textContent = message;
    $("#progress-status").classList.toggle("error", isError);
  }

  async function load() {
    setStatus("Updating saved activity…");
    try {
      const [overview, goals, dismissed] = await Promise.all([
        request("/api/progress/overview"),
        request("/api/goals?include_archived=true"),
        request("/api/progress/recommendations/dismissed"),
      ]);
      state.overview = overview;
      renderSummary(overview.summary);
      renderSkills(overview.skills);
      renderWeek(overview.weekly_activity);
      renderHeatmap(overview.activity_heatmap || []);
      renderBenchmarkVault();
      renderDeliveryTrends(overview.delivery_trends);
      renderGoals(goals.goals.filter(goal => goal.status === "active"),
        goals.goals.filter(goal => goal.status === "archived"));
      renderActivity(overview.recent_activity);
      renderRecommendations(overview.recommendations, dismissed.recommendations);
      setStatus("Updated " + new Date(overview.generated_at).toLocaleTimeString());
    } catch (error) {
      setStatus(error.message, true);
    }
  }

  async function createGoal(event) {
    event.preventDefault();
    const submit = $("#goal-form button[type='submit']");
    submit.disabled = true;
    $("#goal-error").textContent = "";
    try {
      await request(state.editingGoalId ? "/api/goals/" + encodeURIComponent(state.editingGoalId) : "/api/goals", {
        method: state.editingGoalId ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: $("#goal-title").value,
          description: $("#goal-description").value,
          goal_type: $("#goal-type").value,
          target_count: Number($("#goal-target").value),
          due_date: $("#goal-date").value || null,
        }),
      });
      $("#goal-form").reset();
      $("#goal-target").value = "3";
      state.editingGoalId = null;
      $("#goal-form button[type='submit']").textContent = "Add my goal";
      $("#goal-cancel-edit").classList.add("hidden");
      await load();
    } catch (error) {
      $("#goal-error").textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  }

  async function exportBackup() {
    const button = $("#data-export");
    button.disabled = true;
    $("#data-status").textContent = "Preparing a local backup…";
    try {
      const response = await fetch("/api/data/export");
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(body.detail || "Backup export failed.");
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "prepped-backup-" + new Date().toISOString().replaceAll(":", "-").slice(0, 19) + ".json";
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1500);
      $("#data-status").textContent = "Backup downloaded. Keep it private: it contains your saved answers and learning notes.";
    } catch (error) {
      $("#data-status").textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }

  async function importBackup(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    event.target.value = "";
    if (file.size > 25 * 1024 * 1024) {
      $("#data-status").textContent = "This file exceeds the 25 MB restore limit.";
      return;
    }
    if (!window.confirm("Restore this Prepped backup? This replaces ALL current local profile, practice, lesson, memory, interview and goal data. Export a backup of the current database first if you may need it.")) return;
    $("#data-status").textContent = "Validating backup before replacing local data…";
    try {
      const backup = JSON.parse(await file.text());
      backup.confirm_replace = true;
      const result = await request("/api/data/restore", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(backup),
      });
      $("#data-status").textContent = "Restored " + result.records_restored + " records. Reloading Prepped…";
      window.setTimeout(() => window.location.reload(), 700);
    } catch (error) {
      $("#data-status").textContent = error instanceof SyntaxError ? "The selected file is not valid JSON." : error.message;
    }
  }

  $("#progress-toggle")?.addEventListener("click", showProgress);
  $("#progress-refresh")?.addEventListener("click", load);
  $("#progress-dismissed-toggle")?.addEventListener("click", () => {
    state.dismissedVisible = !state.dismissedVisible;
    const target = $("#progress-dismissed-recommendations");
    const toggle = $("#progress-dismissed-toggle");
    target?.classList.toggle("hidden", !state.dismissedVisible);
    toggle?.setAttribute("aria-expanded", String(state.dismissedVisible));
    toggle.textContent = (state.dismissedVisible ? "Hide dismissed suggestions (" : "Show dismissed suggestions (") + state.dismissedCount + ")";
    if (state.overview) load();
  });
  $("#progress-home")?.addEventListener("click", () => window.PreppedApp?.showView("home-view"));
  $("#goal-form")?.addEventListener("submit", createGoal);
  $("#goal-cancel-edit")?.addEventListener("click", () => {
    state.editingGoalId = null;
    $("#goal-form").reset();
    $("#goal-target").value = "3";
    $("#goal-form button[type='submit']").textContent = "Add my goal";
    $("#goal-cancel-edit").classList.add("hidden");
    $("#goal-error").textContent = "";
  });
  $("#goal-archive-toggle")?.addEventListener("click", () => {
    state.archivedVisible = !state.archivedVisible;
    if (state.overview) load();
  });
  $("#data-export")?.addEventListener("click", exportBackup);
  $("#data-import")?.addEventListener("change", importBackup);
  document.addEventListener("DOMContentLoaded", () => {
    if ($("#progress-view")) {
      $("#progress-view").addEventListener("focusin", () => {});
    }
  });


  /* ==========================================================================
     Phase 9D — Opt-In Browser-Local "Day 1 vs. Today" Audio Benchmark Vault
     Stored strictly in browser IndexedDB (zero server uploads or disk files).
     ========================================================================== */
  const VAULT_DB_NAME = "prepped_audio_vault_v1";
  const VAULT_STORE = "benchmarks";
  let vaultAudioUrls = [];

  function openVaultDb() {
    return new Promise((resolve, reject) => {
      if (!window.indexedDB) { reject(new Error("IndexedDB unavailable.")); return; }
      const req = window.indexedDB.open(VAULT_DB_NAME, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(VAULT_STORE)) {
          db.createObjectStore(VAULT_STORE, { keyPath: "slot" });
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error || new Error("Could not open local vault."));
    });
  }

  async function saveBenchmarkSlot(slot, record) {
    const db = await openVaultDb();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(VAULT_STORE, "readwrite");
      tx.objectStore(VAULT_STORE).put({ slot, ...record });
      tx.oncomplete = () => { db.close(); resolve(); };
      tx.onerror = () => { db.close(); reject(tx.error); };
    });
  }

  async function loadAllBenchmarks() {
    const db = await openVaultDb();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(VAULT_STORE, "readonly");
      const req = tx.objectStore(VAULT_STORE).getAll();
      req.onsuccess = () => { db.close(); resolve(req.result || []); };
      req.onerror = () => { db.close(); reject(req.error); };
    });
  }

  async function deleteBenchmarkSlot(slot) {
    const db = await openVaultDb();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(VAULT_STORE, "readwrite");
      tx.objectStore(VAULT_STORE).delete(slot);
      tx.oncomplete = () => { db.close(); resolve(); };
      tx.onerror = () => { db.close(); reject(tx.error); };
    });
  }

  async function wipeBenchmarkVault() {
    const db = await openVaultDb();
    return new Promise((resolve, reject) => {
      const tx = db.transaction(VAULT_STORE, "readwrite");
      tx.objectStore(VAULT_STORE).clear();
      tx.oncomplete = () => { db.close(); resolve(); };
      tx.onerror = () => { db.close(); reject(tx.error); };
    });
  }

  async function renderBenchmarkVault() {
    const grid = $("#benchmark-vault-grid");
    const wipeBtn = $("#vault-wipe-btn");
    if (!grid) return;
    vaultAudioUrls.forEach((u) => URL.revokeObjectURL(u));
    vaultAudioUrls = [];

    let items = [];
    try { items = await loadAllBenchmarks(); } catch { items = []; }
    const bySlot = Object.fromEntries(items.map((it) => [it.slot, it]));
    wipeBtn?.classList.toggle("hidden", items.length === 0);

    grid.replaceChildren();
    const defs = [
      { slot: "day1", title: "Day 1 Baseline", empty: "Record a 60s pitch in Speak and click 'Pin Day 1 Baseline' (or log a snapshot above) to lock your starting point." },
      { slot: "latest", title: "Latest Benchmark", empty: "Pin a newer take weeks later to hear and compare your pacing and clarity side-by-side." },
    ];
    for (const def of defs) {
      const rec = bySlot[def.slot];
      const card = node("article", "benchmark-slot-card");
      const head = node("div", "rw-card-topline");
      head.append(node("strong", "", def.title));
      if (rec) {
        head.append(node("span", "chip t", new Date(rec.savedAt).toLocaleDateString()));
      } else {
        head.append(node("span", "chip", "Not pinned yet"));
      }
      card.append(head);

      if (!rec) {
        card.append(node("p", "section-help", def.empty));
      } else {
        const metaBits = [rec.label || "Speaking benchmark"];
        if (rec.durationSeconds) metaBits.push(`${Math.round(rec.durationSeconds)}s`);
        if (rec.wpm) metaBits.push(`${rec.wpm} WPM`);
        card.append(node("p", "section-help", metaBits.join(" · ")));
        if (rec.excerpt) {
          card.append(node("p", "benchmark-excerpt", "“" + String(rec.excerpt).slice(0, 180) + "”"));
        }
        if (rec.audioBlob instanceof Blob && rec.audioBlob.size > 0) {
          const url = URL.createObjectURL(rec.audioBlob);
          vaultAudioUrls.push(url);
          const audio = document.createElement("audio");
          audio.controls = true;
          audio.preload = "metadata";
          audio.src = url;
          card.append(audio);
        }
        const del = node("button", "button button-quiet button-danger-text", "Remove clip");
        del.type = "button";
        del.addEventListener("click", async () => {
          await deleteBenchmarkSlot(def.slot);
          await renderBenchmarkVault();
          window.PreppedToast?.(`Removed ${def.title} from browser vault.`);
        });
        card.append(del);
      }
      grid.append(card);
    }
  }

  async function pinCurrentSpeakTake(slot) {
    const snap = window.PreppedVoice?.getEphemeralSnapshot?.() || {};
    const draft = ($("#answer-input")?.value || "").trim();
    const words = draft ? draft.split(/\s+/).filter(Boolean).length : 0;
    const wpm = snap.durationSeconds && words ? Math.round((words / snap.durationSeconds) * 60) : null;
    try {
      await saveBenchmarkSlot(slot, {
        label: $("#scenario-title")?.textContent || "Speaking practice",
        savedAt: new Date().toISOString(),
        durationSeconds: snap.durationSeconds || null,
        wpm,
        excerpt: draft.slice(0, 240),
        audioBlob: snap.blob || null,
      });
      await renderBenchmarkVault();
      window.PreppedToast?.(`Pinned ${slot === "day1" ? "Day 1 Baseline" : "Latest Benchmark"} privately in browser vault.`);
    } catch {
      window.PreppedToast?.("Could not access browser IndexedDB vault.");
    }
  }

  $("#ephemeral-pin-day1-btn")?.addEventListener("click", () => pinCurrentSpeakTake("day1"));
  $("#ephemeral-pin-latest-btn")?.addEventListener("click", () => pinCurrentSpeakTake("latest"));
  $("#vault-pin-snapshot-btn")?.addEventListener("click", async () => {
    let existing = [];
    try { existing = await loadAllBenchmarks(); } catch {}
    const slot = existing.some((x) => x.slot === "day1") ? "latest" : "day1";
    const summary = state.overview?.summary || {};
    await saveBenchmarkSlot(slot, {
      label: `Progress Snapshot (${summary.practice_sessions_completed || 0} sessions)`,
      savedAt: new Date().toISOString(),
      durationSeconds: null,
      wpm: state.overview?.delivery_trends?.points?.slice(-1)?.[0]?.wpm || null,
      excerpt: `Logged ${summary.lessons_completed || 0} lessons, ${summary.practice_sessions_completed || 0} practice sessions, and ${summary.memory_reviews_completed || 0} memory reviews.`,
      audioBlob: null,
    });
    await renderBenchmarkVault();
    window.PreppedToast?.(`Saved ${slot === "day1" ? "Day 1 Baseline" : "Latest Benchmark"} snapshot privately in browser vault.`);
  });
  $("#vault-wipe-btn")?.addEventListener("click", async () => {
    if (!window.confirm("Wipe all pinned Day 1 / Today benchmark clips from this browser?")) return;
    await wipeBenchmarkVault();
    await renderBenchmarkVault();
    window.PreppedToast?.("Browser audio benchmark vault wiped.");
  });
  window.PreppedWipeBenchmarkVault = wipeBenchmarkVault;
})();
