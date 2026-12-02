/* Phase 10E — B2B Campus / TPO Batch Readiness Dashboard,
   Faculty External Viva Grader CSV/PDF & Verifiable Readiness Dossier. */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      cache: "no-store",
      headers: { Accept: "application/json", ...(opts.body ? { "Content-Type": "application/json" } : {}), ...(opts.headers || {}) },
      ...opts,
    });
    if (res.status === 204) return null;
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Request failed.");
    return body;
  }

  /* ========================================================================
     1. Verifiable Readiness Dossier (Progress -> Overview)
     ======================================================================== */
  let latestDossier = null;

  async function loadReadinessDossier() {
    const box = $("#progress-dossier-summary");
    if (!box) return;
    try {
      const data = await api("/api/realworld/dossier");
      latestDossier = data.dossier;
      renderDossierSummary(latestDossier);
    } catch {}
  }

  function renderDossierSummary(dossier) {
    const box = $("#progress-dossier-summary");
    const tierEl = $("#dossier-tier-badge");
    const fpEl = $("#dossier-fingerprint-note");
    if (!box || !dossier) return;

    if (tierEl) {
      tierEl.textContent = dossier.readiness_tier || "In Progress";
      tierEl.className = "chip " + (dossier.readiness_tier === "Interview-Ready" ? "g" : "t");
    }
    const m = dossier.metrics || {};
    box.replaceChildren();
    const stats = [
      ["Active Days", String(m.active_practice_days ?? 0)],
      ["Spoken Sessions", String(m.spoken_sessions_completed ?? 0)],
      ["Mock Rounds", String(m.mock_interviews_completed ?? 0)],
      ["Peer Debriefs", String(m.peer_mocks_completed ?? 0)],
      ["Latest Pace", m.latest_wpm != null ? `${m.latest_wpm} WPM` : "—"],
      ["Filler Rate", m.avg_filler_per_100_words != null ? `${m.avg_filler_per_100_words}/100w` : "—"],
    ];
    for (const [label, val] of stats) {
      const item = document.createElement("div");
      item.className = "dossier-mini-stat";
      const strong = document.createElement("strong");
      strong.textContent = val;
      const span = document.createElement("span");
      span.textContent = label;
      item.append(strong, span);
      box.append(item);
    }
    if (fpEl) {
      const fp = String(dossier.sha256_fingerprint || "");
      fpEl.textContent = fp
        ? `SHA-256 Proof: ${fp.slice(0, 24)}… · DPDP Local-First (Zero raw audio retained)`
        : "";
    }
  }

  /* ========================================================================
     2. B2B Campus / TPO Batch Readiness Dashboard (Career -> Campus / TPO)
     ======================================================================== */
  let cohortsCache = [];
  let selectedCohortId = null;

  async function loadCampusCohorts() {
    const list = $("#campus-cohorts-list");
    if (!list) return;
    try {
      const data = await api("/api/realworld/campus/cohorts");
      cohortsCache = Array.isArray(data.cohorts) ? data.cohorts : [];
      if (!selectedCohortId && cohortsCache.length) {
        selectedCohortId = cohortsCache[0].id;
      } else if (selectedCohortId && !cohortsCache.some((c) => c.id === selectedCohortId)) {
        selectedCohortId = cohortsCache[0]?.id || null;
      }
      renderCohortsList();
      renderSelectedCohortDetail();
    } catch {}
  }

  function renderCohortsList() {
    const list = $("#campus-cohorts-list");
    if (!list) return;
    list.replaceChildren();
    if (!cohortsCache.length) {
      const p = document.createElement("p");
      p.className = "section-help";
      p.textContent = "No campus cohorts yet. Create a batch (e.g., VGU-CSE-2027) on the left to track readiness funnels and export NAAC/AICTE CSV reports.";
      list.append(p);
      return;
    }
    for (const c of cohortsCache) {
      const card = document.createElement("article");
      card.className = "career-project-item campus-cohort-row" + (c.id === selectedCohortId ? " is-selected" : "");
      const head = document.createElement("div");
      head.className = "rw-card-topline";
      const title = document.createElement("strong");
      title.textContent = `${c.college_name} · ${c.cohort_name}`;
      const code = document.createElement("span");
      code.className = "chip t";
      code.textContent = c.invite_code;
      head.append(title, code);

      const meta = document.createElement("p");
      meta.className = "section-help";
      meta.textContent = `${c.department} · ${c.member_count} student(s) · ${c.funnel?.interview_ready || 0} Interview-Ready`
        + (c.assigned_pack_slug ? ` · Pack: ${c.assigned_pack_slug}` : "");

      const actions = document.createElement("div");
      actions.className = "career-project-actions";
      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "button button-secondary";
      openBtn.textContent = c.id === selectedCohortId ? "Viewing ✓" : "Inspect Batch";
      openBtn.addEventListener("click", () => {
        selectedCohortId = c.id;
        renderCohortsList();
        renderSelectedCohortDetail();
      });
      const csvLink = document.createElement("a");
      csvLink.className = "button button-quiet";
      csvLink.href = `/api/realworld/campus/cohorts/${encodeURIComponent(c.id)}/report.csv`;
      csvLink.download = `prepped-naac-cohort-${c.invite_code}.csv`;
      csvLink.textContent = "Export NAAC CSV";
      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "button button-quiet button-danger-text";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", async () => {
        if (!window.confirm(`Delete cohort ${c.invite_code}?`)) return;
        await api(`/api/realworld/campus/cohorts/${encodeURIComponent(c.id)}`, { method: "DELETE" });
        await loadCampusCohorts();
      });
      actions.append(openBtn, csvLink, delBtn);
      card.append(head, meta, actions);
      list.append(card);
    }
  }

  function renderSelectedCohortDetail() {
    const panel = $("#campus-cohort-detail");
    if (!panel) return;
    const cohort = cohortsCache.find((c) => c.id === selectedCohortId);
    if (!cohort) {
      panel.classList.add("hidden");
      return;
    }
    panel.classList.remove("hidden");

    if ($("#campus-detail-heading")) {
      $("#campus-detail-heading").textContent = `${cohort.college_name} — ${cohort.cohort_name} (${cohort.invite_code})`;
    }
    if ($("#campus-detail-sub")) {
      $("#campus-detail-sub").textContent = `${cohort.tpo_label} · Department: ${cohort.department}`
        + (cohort.assigned_pack_slug ? ` · Assigned Pack: ${cohort.assigned_pack_slug}` : "")
        + (cohort.assigned_due_date ? ` (Due ${cohort.assigned_due_date})` : "");
    }
    const csvBtn = $("#campus-detail-csv-link");
    if (csvBtn) {
      csvBtn.href = `/api/realworld/campus/cohorts/${encodeURIComponent(cohort.id)}/report.csv`;
      csvBtn.download = `prepped-naac-cohort-${cohort.invite_code}.csv`;
    }

    const funnelEl = $("#campus-funnel-grid");
    if (funnelEl) {
      funnelEl.replaceChildren();
      const f = cohort.funnel || {};
      const items = [
        ["Total Students", String(cohort.member_count || 0), ""],
        ["Interview-Ready", String(f.interview_ready || 0), "g"],
        ["In Progress", String(f.in_progress || 0), "t"],
        ["Needs Activation", String(f.needs_activation || 0), "a"],
        ["Resume Defended", `${f.resume_defended_pct ?? 0}%`, ""],
        ["Avg Fillers/100w", f.avg_filler_rate != null ? String(f.avg_filler_rate) : "—", ""],
      ];
      for (const [label, value] of items) {
        const box = document.createElement("div");
        box.className = "dossier-mini-stat";
        const strong = document.createElement("strong");
        strong.textContent = value;
        const span = document.createElement("span");
        span.textContent = label;
        box.append(strong, span);
        funnelEl.append(box);
      }
    }

    const deptEl = $("#campus-dept-chips");
    if (deptEl) {
      deptEl.replaceChildren();
      for (const d of cohort.departments || []) {
        const sp = document.createElement("span");
        sp.className = "chip t";
        sp.textContent = `${d.department}: ${d.interview_ready}/${d.students} ready`;
        deptEl.append(sp);
      }
    }

    const membersEl = $("#campus-members-list");
    if (membersEl) {
      membersEl.replaceChildren();
      const members = cohort.members || [];
      if (!members.length) {
        const p = document.createElement("p");
        p.className = "section-help";
        p.textContent = "No student snapshots imported into this cohort yet. Click 'Add My Device Snapshot' or import a student's Readiness Dossier JSON.";
        membersEl.append(p);
      } else {
        for (const m of members) {
          const row = document.createElement("div");
          row.className = "campus-member-row";
          const left = document.createElement("div");
          const name = document.createElement("strong");
          name.textContent = `${m.display_name} (${m.department})`;
          const sub = document.createElement("small");
          sub.className = "section-help";
          sub.textContent = `${m.sessions_completed} sessions · ${m.mocks_completed} mocks · ${m.lessons_completed} lessons`
            + (m.resume_defended ? " · Resume defended ✓" : "");
          left.append(name, sub);

          const tier = document.createElement("span");
          tier.className = "chip " + (m.readiness_tier === "Interview-Ready" ? "g" : m.readiness_tier === "In Progress" ? "t" : "a");
          tier.textContent = m.readiness_tier;
          row.append(left, tier);
          membersEl.append(row);
        }
      }
    }
  }

  async function printFacultyVivaRubricPdf() {
    try {
      const data = await api("/api/realworld/peer-mocks");
      const items = data.peer_mocks || [];
      if (!items.length) {
        window.PreppedToast?.("Complete at least one 2-Person Peer Mock / Viva debrief first.");
        return;
      }
      const w = window.open("", "_blank", "noopener,noreferrer");
      if (!w || !w.document?.body) {
        window.PreppedToast?.("Popup blocked — use Export NAAC Viva Rubric CSV instead.");
        return;
      }
      const doc = w.document;
      doc.title = "Prepped — Faculty External Viva & NAAC Rubric Sheet";
      const body = doc.body;
      body.replaceChildren();
      body.style.fontFamily = "system-ui, sans-serif";
      body.style.maxWidth = "820px";
      body.style.margin = "24px auto";
      body.style.padding = "0 16px";

      const h1 = doc.createElement("h1");
      h1.textContent = "Faculty External Viva & Placement Assessment Rubric";
      const sub = doc.createElement("p");
      sub.textContent = "Generated locally by Prepped (NAAC / NBA / AICTE Evidence Summary).";
      body.append(h1, sub);

      for (const pm of items) {
        const card = doc.createElement("div");
        card.style.margin = "14px 0";
        card.style.padding = "12px 14px";
        card.style.border = "1px solid #ccc";
        card.style.borderRadius = "8px";
        const head = doc.createElement("strong");
        head.textContent = `${pm.title} — Candidate: ${pm.candidate_name} · Examiner: ${pm.interviewer_name}`;
        const verdict = doc.createElement("p");
        verdict.textContent = pm.summary?.verdict_note || "";
        const st = doc.createElement("p");
        st.textContent = "Strengths: " + ((pm.summary?.strengths || []).map((x) => `${x.label} (${x.count}x)`).join(", ") || "None logged");
        const gp = doc.createElement("p");
        gp.textContent = "Improvement Focus: " + ((pm.summary?.gaps || []).map((x) => `${x.label} (${x.count}x)`).join(", ") || "None flagged");
        card.append(head, verdict, st, gp);
        body.append(card);
      }
      w.print();
    } catch (err) {
      window.PreppedToast?.(err.message || "Could not prepare rubric print view.");
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("#progress-toggle")?.addEventListener("click", loadReadinessDossier);
    $("#dossier-refresh-btn")?.addEventListener("click", loadReadinessDossier);

    window.addEventListener("prepped:career-stage", (e) => {
      if (e.detail?.stage === "campus") loadCampusCohorts();
    });

    $("#campus-cohort-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const status = $("#campus-create-status");
      try {
        const res = await api("/api/realworld/campus/cohorts", {
          method: "POST",
          body: JSON.stringify({
            college_name: $("#campus-college-name").value,
            cohort_name: $("#campus-cohort-name").value,
            invite_code: ($("#campus-invite-code")?.value || "").trim(),
            department: ($("#campus-department")?.value || "CSE").trim(),
            assigned_pack_slug: ($("#campus-assigned-pack")?.value || "").trim(),
            assigned_due_date: ($("#campus-assigned-due")?.value || "").trim(),
          }),
        });
        selectedCohortId = res.cohort.id;
        $("#campus-cohort-form").reset();
        if (status) { status.textContent = res.note; status.classList.remove("error"); }
        window.PreppedToast?.(res.note);
        await loadCampusCohorts();
      } catch (err) {
        if (status) { status.textContent = err.message; status.classList.add("error"); }
      }
    });

    $("#campus-enroll-self-btn")?.addEventListener("click", async () => {
      if (!selectedCohortId) return;
      try {
        const res = await api(`/api/realworld/campus/cohorts/${encodeURIComponent(selectedCohortId)}/enroll-self`, { method: "POST" });
        window.PreppedToast?.(res.note || "Synced local student snapshot into cohort.");
        await loadCampusCohorts();
      } catch (err) {
        window.PreppedToast?.(err.message);
      }
    });

    $("#campus-demo-batch-btn")?.addEventListener("click", async () => {
      if (!selectedCohortId) return;
      const sampleBatch = [
        { student_ref: "25CSE012", display_name: "Aarav Sharma", department: "CSE", lessons_completed: 14, sessions_completed: 6, mocks_completed: 3, peer_mocks_completed: 2, resume_defended: true, avg_filler_rate: 2.8, latest_wpm: 136, streak_days: 9 },
        { student_ref: "25CSE047", display_name: "Priya Verma", department: "CSE", lessons_completed: 8, sessions_completed: 2, mocks_completed: 1, peer_mocks_completed: 1, resume_defended: true, avg_filler_rate: 4.5, latest_wpm: 128, streak_days: 5 },
        { student_ref: "25ECE019", display_name: "Rohan Nair", department: "ECE", lessons_completed: 4, sessions_completed: 1, mocks_completed: 0, peer_mocks_completed: 0, resume_defended: false, avg_filler_rate: 7.4, latest_wpm: 162, streak_days: 2 },
        { student_ref: "25IT031", display_name: "Sneha Kulkarni", department: "IT", lessons_completed: 1, sessions_completed: 0, mocks_completed: 0, peer_mocks_completed: 0, resume_defended: false, avg_filler_rate: null, latest_wpm: null, streak_days: 0 },
      ];
      try {
        const res = await api(`/api/realworld/campus/cohorts/${encodeURIComponent(selectedCohortId)}/import-snapshots`, {
          method: "POST",
          body: JSON.stringify({ snapshots: sampleBatch }),
        });
        window.PreppedToast?.(res.note || "Imported sample batch snapshots.");
        await loadCampusCohorts();
      } catch (err) {
        window.PreppedToast?.(err.message);
      }
    });

    $("#campus-snapshot-file-input")?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file || !selectedCohortId) return;
      try {
        const parsed = JSON.parse(await file.text());
        let snaps = [];
        if (parsed.dossier_format === "prepped-verifiable-readiness-dossier") {
          const m = parsed.metrics || {};
          const l = parsed.learner || {};
          snaps = [{
            student_ref: (parsed.sha256_fingerprint || file.name).slice(0, 24),
            display_name: l.display_name || "Imported Student",
            department: l.branch || "Engineering",
            lessons_completed: Number(m.lessons_completed || 0),
            sessions_completed: Number(m.spoken_sessions_completed || 0),
            mocks_completed: Number(m.mock_interviews_completed || 0),
            peer_mocks_completed: Number(m.peer_mocks_completed || 0),
            resume_defended: Boolean(m.resume_or_project_defended),
            avg_filler_rate: m.avg_filler_per_100_words ?? null,
            latest_wpm: m.latest_wpm ?? null,
            streak_days: Number(m.active_practice_days || 0),
            dossier_fingerprint: String(parsed.sha256_fingerprint || "").slice(0, 24),
          }];
        } else if (Array.isArray(parsed.snapshots)) {
          snaps = parsed.snapshots;
        } else if (Array.isArray(parsed)) {
          snaps = parsed;
        }
        if (!snaps.length) throw new Error("Select a Prepped Dossier JSON or batch snapshots JSON file.");
        const res = await api(`/api/realworld/campus/cohorts/${encodeURIComponent(selectedCohortId)}/import-snapshots`, {
          method: "POST",
          body: JSON.stringify({ snapshots: snaps }),
        });
        window.PreppedToast?.(res.note);
        await loadCampusCohorts();
      } catch (err) {
        window.PreppedToast?.(err.message || "Could not import student snapshot JSON.");
      } finally {
        e.target.value = "";
      }
    });

    $("#peer-viva-print-pdf-btn")?.addEventListener("click", printFacultyVivaRubricPdf);
    $("#campus-viva-print-pdf-btn")?.addEventListener("click", printFacultyVivaRubricPdf);

    loadReadinessDossier();
  });
})();
