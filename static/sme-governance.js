(() => {
  "use strict";
  const $ = (sel, root = document) => root.querySelector(sel);

  const state = {
    summary: null,
    changelog: [],
    reviews: [],
    activeLessonId: null,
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
      throw new Error(typeof body.detail === "string" ? body.detail : "Governance request failed.");
    }
    return body;
  }

  async function loadGovernance() {
    if (!$("#sme-governance-drawer")) return;
    try {
      const [sumRes, chRes, revRes] = await Promise.all([
        api("/api/governance/summary"),
        api("/api/governance/changelog"),
        api("/api/governance/reviews"),
      ]);
      state.summary = sumRes;
      state.changelog = chRes.versions || [];
      state.reviews = revRes.reviews || [];
      renderGovernance();
      if (state.activeLessonId) {
        renderLessonBadge(state.activeLessonId);
      }
    } catch (err) {
      const st = $("#sme-governance-status");
      if (st) st.textContent = err.message;
    }
  }

  function renderLessonBadge(lessonId) {
    const badge = $("#learning-sme-badge");
    if (!badge) return;
    const match = state.reviews.find((r) => r.target_type === "lesson" && r.target_id === lessonId);
    badge.classList.remove("hidden", "g", "t", "a");
    if (!match) {
      badge.classList.add("t");
      badge.textContent = "Editorial: AI-assisted audit · Human SME sign-off pending";
      return;
    }
    if (match.verification_tier === "needs_revision") {
      badge.classList.add("a");
      badge.textContent = "Flagged for revision · " + match.reviewer_name + " (" + match.reviewer_role + ")";
    } else {
      badge.classList.add("g");
      const aff = match.reviewer_affiliation ? " · " + match.reviewer_affiliation : "";
      badge.textContent = "✓ " + match.badge_label + " · " + match.reviewer_name + " (" + match.reviewer_role + aff + ")";
    }
  }

  function renderGovernance() {
    const sum = state.summary;
    if (!sum) return;
    const inv = sum.inventory || {};
    const cov = sum.human_review_coverage || {};

    const kpis = $("#sme-governance-kpis");
    if (kpis) {
      kpis.replaceChildren();
      [
        [sum.current_content_version, "Content release"],
        [inv.lessons + " lessons · " + inv.exercises + " drills", "Curriculum depth"],
        [cov.lessons_human_verified + " / " + inv.lessons, "Human SME verified lessons"],
        [inv.curated_community_packs + " packs · " + inv.starter_deck_cards + " cards", "Packs & FSRS-6 decks"],
      ].forEach(([val, lbl]) => {
        const box = el("div", null, "screening-kpi-card");
        box.append(el("strong", val), el("span", lbl, "section-help"));
        kpis.append(box);
      });
    }

    const policy = $("#sme-transparency-note");
    if (policy) policy.textContent = sum.transparency_policy || "";

    const revList = $("#sme-reviews-list");
    if (revList) {
      revList.replaceChildren();
      if (!state.reviews.length) {
        revList.append(el("p", "No human SME or faculty reviews logged on this device yet. Log a placed-senior or faculty review below to upgrade an item's badge.", "section-help"));
      } else {
        for (const rev of state.reviews.slice(0, 15)) {
          const card = el("article", null, "sme-review-card");
          const top = el("div", null, "screening-part-card-head");
          const chipClass = rev.verification_tier === "needs_revision" ? "chip a" : "chip g";
          top.append(
            el("span", rev.badge_label, chipClass),
            el("span", rev.target_type + ":" + rev.target_id + " · " + rev.reviewed_on, "meta-label")
          );
          const who = rev.reviewer_name + " — " + rev.reviewer_role + (rev.reviewer_affiliation ? " (" + rev.reviewer_affiliation + ")" : "");
          card.append(top, el("strong", who));
          if (rev.notes) card.append(el("p", rev.notes, "section-help"));
          const actions = el("div", null, "form-actions");
          const delBtn = el("button", "Remove", "button button-quiet");
          delBtn.type = "button";
          delBtn.addEventListener("click", async () => {
            try {
              await api("/api/governance/reviews/" + encodeURIComponent(rev.id), { method: "DELETE" });
              window.PreppedToast?.("Removed review record.");
              await loadGovernance();
            } catch (err) {
              window.PreppedToast?.(err.message);
            }
          });
          actions.append(delBtn);
          card.append(actions);
          revList.append(card);
        }
      }
    }

    const chList = $("#sme-changelog-list");
    if (chList) {
      chList.replaceChildren();
      for (const entry of state.changelog) {
        const card = el("article", null, "sme-changelog-card");
        const top = el("div", null, "screening-part-card-head");
        top.append(el("span", entry.version, "chip t"), el("span", entry.date, "meta-label"));
        card.append(top, el("strong", entry.milestone), el("p", entry.summary, "section-help"));
        const ul = document.createElement("ul");
        ul.className = "sme-changelog-ul";
        for (const h of entry.highlights || []) {
          ul.append(el("li", h));
        }
        card.append(ul);
        chList.append(card);
      }
    }
  }

  async function submitSMEReview(ev) {
    ev.preventDefault();
    const statusEl = $("#sme-form-status");
    const targetType = ($("#sme-target-type")?.value || "lesson").trim();
    const targetId = ($("#sme-target-id")?.value || "").trim();
    const name = ($("#sme-reviewer-name")?.value || "").trim();
    const role = ($("#sme-reviewer-role")?.value || "").trim();
    const aff = ($("#sme-reviewer-affiliation")?.value || "").trim();
    const tier = ($("#sme-verification-tier")?.value || "placed_senior_reviewed").trim();
    const notes = ($("#sme-review-notes")?.value || "").trim();
    if (!targetId || !name || !role) {
      if (statusEl) statusEl.textContent = "Target ID, reviewer name, and reviewer role are required.";
      return;
    }
    const btn = $("#sme-submit-btn");
    if (btn) btn.disabled = true;
    try {
      await api("/api/governance/reviews", {
        method: "POST",
        body: JSON.stringify({
          target_type: targetType,
          target_id: targetId,
          reviewer_name: name,
          reviewer_role: role,
          reviewer_affiliation: aff,
          verification_tier: tier,
          notes,
        }),
      });
      if ($("#sme-review-notes")) $("#sme-review-notes").value = "";
      if (statusEl) statusEl.textContent = "Human review saved locally.";
      window.PreppedToast?.("Logged SME verification for " + targetType + ":" + targetId);
      await loadGovernance();
    } catch (err) {
      if (statusEl) statusEl.textContent = err.message;
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function init() {
    $("#sme-review-form")?.addEventListener("submit", submitSMEReview);
    $("#learning-toggle")?.addEventListener("click", loadGovernance);
    $("#sme-governance-drawer")?.addEventListener("toggle", (ev) => {
      if (ev.currentTarget.open && !state.summary) loadGovernance();
    });
    window.addEventListener("prepped:lesson-opened", (ev) => {
      const lid = ev.detail?.lessonId;
      state.activeLessonId = lid || null;
      if (lid) {
        if ($("#sme-target-id") && !$("#sme-target-id").value) $("#sme-target-id").value = lid;
        renderLessonBadge(lid);
      }
    });
    window.addEventListener("prepped:viewchange", (ev) => {
      if (ev.detail?.view === "learning-view") loadGovernance();
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
