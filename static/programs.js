(() => {
  "use strict";
  const $ = (sel, root = document) => root.querySelector(sel);

  const state = {
    programs: [],
    selectedId: "accelerator-30d",
    activeProgram: null,
    phaseFilter: "All",
  };

  function el(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  async function api(url, options = {}) {
    const res = await fetch(url, {
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    });
    if (res.status === 204) return null;
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(typeof body.detail === "string" ? body.detail : "Program request failed.");
    }
    return body;
  }

  function setStatus(msg, isError = false) {
    const box = $("#programs-status");
    if (!box) return;
    box.textContent = msg;
    box.classList.toggle("error", isError);
  }

  function printSyllabusMarkdown(title, mdText) {
    const win = window.open("", "_blank", "width=920,height=740");
    if (!win || !win.document) {
      window.PreppedToast?.("Popup blocked — download the CSV syllabus instead.");
      return;
    }
    const doc = win.document;
    doc.title = String(title || "Prepped Syllabus");
    const style = doc.createElement("style");
    style.textContent = "body{font-family:system-ui,-apple-system,sans-serif;max-width:860px;margin:28px auto;padding:0 18px;line-height:1.5;color:#111;}pre{white-space:pre-wrap;font-family:ui-monospace,SFMono-Regular,monospace;font-size:12.5px;}";
    doc.head?.appendChild(style);
    const pre = doc.createElement("pre");
    pre.textContent = String(mdText || "");
    doc.body?.replaceChildren(pre);
    win.focus();
    win.print();
  }

  async function loadPrograms() {
    try {
      const res = await api("/api/programs");
      state.programs = res.programs || [];
      renderProgramCards();
      await loadProgramDetail(state.selectedId);
      setStatus("Turnkey Placement & AICTE Semester Syllabi · Stored locally");
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  async function loadProgramDetail(programId) {
    state.selectedId = programId;
    state.phaseFilter = "All";
    try {
      const res = await api("/api/programs/" + encodeURIComponent(programId));
      state.activeProgram = res.program;
      renderProgramCards();
      renderProgramDetail();
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  function renderProgramCards() {
    const grid = $("#programs-catalog-grid");
    if (!grid) return;
    grid.replaceChildren();
    for (const prog of state.programs) {
      const active = prog.id === state.selectedId;
      const card = el("article", null, "program-card" + (active ? " is-selected" : ""));
      card.dataset.programId = prog.id;
      const top = el("div", null, "screening-part-card-head");
      top.append(
        el("span", prog.duration_label.toUpperCase(), "chip t"),
        el("span", prog.enrolled ? (prog.completion_pct + "% done") : prog.cadence, "meta-label")
      );
      card.append(
        top,
        el("h4", prog.title),
        el("p", prog.description, "section-help"),
        el("small", prog.credit_mapping, "section-help")
      );
      const bar = el("div", null, "program-progress-track");
      const fill = el("span", null, "program-progress-fill");
      fill.style.width = (prog.completion_pct || 0) + "%";
      bar.append(fill);
      card.append(bar);
      const row = el("div", null, "form-actions");
      const openBtn = el("button", active ? "Viewing Syllabus" : "Open Syllabus →", active ? "button button-secondary" : "button button-primary");
      openBtn.type = "button";
      openBtn.addEventListener("click", () => loadProgramDetail(prog.id));
      row.append(openBtn);
      card.append(row);
      grid.append(card);
    }
  }

  function renderProgramDetail() {
    const prog = state.activeProgram;
    const panel = $("#program-detail-panel");
    if (!prog || !panel) return;
    panel.classList.remove("hidden");

    $("#program-detail-title").textContent = prog.title;
    $("#program-detail-credit").textContent = prog.credit_mapping + " · " + prog.audience;
    $("#program-detail-next").textContent = "Next milestone: " + prog.next_step_label;

    const csvLink = $("#program-export-csv-link");
    if (csvLink) csvLink.href = "/api/programs/" + encodeURIComponent(prog.id) + "/syllabus.csv";

    const enrollBtn = $("#program-enroll-btn");
    if (enrollBtn) {
      enrollBtn.textContent = prog.enrolled ? "Active Plan ✓ (Update Dates)" : "Start This Program →";
    }

    const kpis = $("#program-detail-kpis");
    kpis.replaceChildren();
    [
      [prog.completed_steps + "/" + prog.total_steps, "Milestones completed"],
      [prog.completion_pct + "%", "Syllabus progress"],
      [prog.total_hours + " hrs", "Structured practice"],
      [prog.cadence, "Recommended pace"],
    ].forEach(([val, lbl]) => {
      const box = el("div", null, "screening-kpi-card");
      box.append(el("strong", val), el("span", lbl, "section-help"));
      kpis.append(box);
    });

    const phases = ["All", ...Array.from(new Set((prog.steps || []).map((s) => s.phase)))];
    const filterEl = $("#program-phase-filters");
    filterEl.replaceChildren();
    for (const ph of phases) {
      const b = el("button", ph, "starter-deck-filter-btn" + (state.phaseFilter === ph ? " is-active" : ""));
      b.type = "button";
      b.addEventListener("click", () => {
        state.phaseFilter = ph;
        renderProgramDetail();
      });
      filterEl.append(b);
    }

    const listEl = $("#program-steps-list");
    listEl.replaceChildren();
    const visibleSteps = state.phaseFilter === "All"
      ? (prog.steps || [])
      : (prog.steps || []).filter((s) => s.phase === state.phaseFilter);

    for (const step of visibleSteps) {
      const card = el("article", null, "program-step-card" + (step.completed ? " is-done" : ""));
      const top = el("div", null, "screening-part-card-head");

      const checkLabel = el("label", null, "program-step-check");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = Boolean(step.completed);
      cb.addEventListener("change", async () => {
        cb.disabled = true;
        try {
          const updated = await api(
            "/api/programs/" + encodeURIComponent(prog.id) + "/steps/" + encodeURIComponent(step.id),
            { method: "POST", body: JSON.stringify({ completed: cb.checked, notes: step.notes || "" }) }
          );
          state.activeProgram = updated.program;
          const idx = state.programs.findIndex((p) => p.id === prog.id);
          if (idx >= 0) {
            state.programs[idx] = {
              ...state.programs[idx],
              completed_steps: updated.program.completed_steps,
              completion_pct: updated.program.completion_pct,
              enrolled: updated.program.enrolled,
              next_step_label: updated.program.next_step_label,
            };
          }
          renderProgramCards();
          renderProgramDetail();
        } catch (err) {
          setStatus(err.message, true);
          cb.checked = !cb.checked;
        } finally {
          cb.disabled = false;
        }
      });
      const labelText = step.unit_label + (step.aicte_code ? " · " + step.aicte_code : "") + " — " + step.title;
      checkLabel.append(cb, el("strong", labelText));
      top.append(checkLabel, el("span", step.estimated_minutes + " min · " + step.phase, "meta-label"));
      card.append(top, el("p", step.objective, "section-help"));

      const assets = el("div", null, "program-asset-chips");
      if (step.lessons?.length) assets.append(el("span", "Lessons: " + step.lessons.length, "chip"));
      if (step.decks?.length) assets.append(el("span", "Decks: " + step.decks.join(", "), "chip t"));
      if (step.cheatsheets?.length) assets.append(el("span", "Cheat Sheets: " + step.cheatsheets.length, "chip"));
      if (step.star_slots?.length) assets.append(el("span", "STAR Slots: " + step.star_slots.length, "chip"));
      if (step.studio_ref) assets.append(el("span", "Studio: " + step.studio_ref, "chip a"));
      if (step.screening_form) assets.append(el("span", "Voice Screen: " + step.screening_form, "chip a"));
      if (step.gd_jam_mode) assets.append(el("span", "GD/JAM: " + step.gd_jam_mode, "chip"));
      card.append(assets);

      card.append(el("small", "Deliverable: " + step.deliverable, "section-help"));

      if (step.auto_signals?.length) {
        card.append(el("p", "✓ Local activity detected: " + step.auto_signals.slice(0, 3).join(" · "), "screening-strength-line"));
      }

      const actions = el("div", null, "form-actions");
      if (step.lessons?.length) {
        const btn = el("button", "Open Learn", "button button-quiet");
        btn.type = "button";
        btn.addEventListener("click", () => $("#learning-toggle")?.click());
        actions.append(btn);
      }
      if (step.decks?.length) {
        const btn = el("button", "Install step deck(s)", "button button-quiet");
        btn.type = "button";
        btn.addEventListener("click", async () => {
          btn.disabled = true;
          let addedTotal = 0;
          try {
            for (const deckId of step.decks) {
              const r = await api("/api/memory/starter-decks/" + encodeURIComponent(deckId) + "/install", { method: "POST" });
              addedTotal += Number(r.added || 0);
            }
            window.PreppedToast?.(addedTotal ? `Installed ${addedTotal} FSRS-6 cards for ${step.unit_label}.` : "Decks already installed in Memory.");
            await loadProgramDetail(prog.id);
          } catch (err) {
            setStatus(err.message, true);
          } finally {
            btn.disabled = false;
          }
        });
        actions.append(btn);
      }
      if (step.cheatsheets?.length || step.star_slots?.length || step.gd_jam_mode) {
        const btn = el("button", "Open Study & STAR", "button button-quiet");
        btn.type = "button";
        btn.addEventListener("click", () => window.PreppedCareerStage?.("library"));
        actions.append(btn);
      }
      if (step.screening_form) {
        const btn = el("button", "Open Voice Screening", "button button-quiet");
        btn.type = "button";
        btn.addEventListener("click", () => window.PreppedCareerStage?.("screening"));
        actions.append(btn);
      }
      if (step.studio_ref) {
        const btn = el("button", "Open Studios", "button button-quiet");
        btn.type = "button";
        btn.addEventListener("click", () => window.PreppedCareerStage?.("studios"));
        actions.append(btn);
      }
      if (actions.children.length) card.append(actions);

      listEl.append(card);
    }
  }

  async function enrollCurrentProgram() {
    const prog = state.activeProgram;
    if (!prog) return;
    try {
      const targetDate = ($("#program-target-date")?.value || "").trim() || null;
      const res = await api("/api/programs/" + encodeURIComponent(prog.id) + "/enroll", {
        method: "POST",
        body: JSON.stringify({ target_date: targetDate, status: "active" }),
      });
      state.activeProgram = res.program;
      window.PreppedToast?.("Enrolled in " + prog.title + " locally.");
      await loadPrograms();
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  async function exportCurrentMarkdown() {
    const prog = state.activeProgram;
    if (!prog) return;
    try {
      const res = await api("/api/programs/" + encodeURIComponent(prog.id) + "/syllabus");
      printSyllabusMarkdown(res.title, res.markdown);
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  function init() {
    if (!$("#career-programs-stage")) return;
    $("#program-enroll-btn")?.addEventListener("click", enrollCurrentProgram);
    $("#program-export-md-btn")?.addEventListener("click", exportCurrentMarkdown);
    $("#campus-open-aicte-syllabus-btn")?.addEventListener("click", () => {
      state.selectedId = "semester-16w-aicte";
      window.PreppedCareerStage?.("programs");
    });
    window.addEventListener("prepped:career-stage", (ev) => {
      if (ev.detail?.stage === "programs") loadPrograms();
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
