/* Phase 9F — Shareable .prepped-pack.json Community Packs &
   2-Person Peer-Mock Facilitator Mode. */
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

  function formatMmSs(sec) {
    const s = Math.max(0, Math.floor(sec || 0));
    return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
  }

  const DEFAULT_PEER_DECKS = {
    core_placement: {
      title: "Core Placement Round (Project · Tech · HR)",
      questions: [
        {
          topic: "60s Pitch",
          prompt: "Walk me through your strongest project in 60 seconds: problem, architecture, and what YOU personally owned.",
          followups: [
            "Which exact module or bug fix in git was 100% yours?",
            "What measurable outcome or automated test verified it worked?",
          ],
        },
        {
          topic: "Technical Trade-Off",
          prompt: "Describe one database, framework, or caching choice you made—and one realistic alternative you rejected.",
          followups: [
            "What breaks first in your design if traffic grows 10x?",
            "How would you observe and roll back a regression?",
          ],
        },
        {
          topic: "Behavioral & Conflict",
          prompt: "Tell me about a time a technical approach failed or a teammate disagreed with your design. How did you resolve it?",
          followups: [
            "What concrete evidence convinced the team—or made you change your mind?",
          ],
        },
      ],
    },
    backend_systems: {
      title: "Backend & Systems Defense",
      questions: [
        {
          topic: "API Latency & Load",
          prompt: "An endpoint that ran in 40ms locally suddenly spikes to 2.5s under load. How do you diagnose the bottleneck step by step?",
          followups: [
            "How do you separate DB lock wait from CPU saturation or downstream timeouts?",
          ],
        },
        {
          topic: "Data Durability",
          prompt: "Explain how transactions, indexes, and idempotency keys keep payment or booking writes safe during retries.",
          followups: [
            "What happens if a client times out right after the DB commits?",
          ],
        },
      ],
    },
  };

  let installedPacks = [];
  let checklistSignals = [];
  const peerState = {
    active: false,
    deckTitle: "",
    candidateName: "Candidate",
    interviewerName: "Peer Interviewer",
    questions: [],
    turnIndex: 0,
    turnLogs: [],
    currentTags: new Set(),
    turnStartedAt: 0,
    timerId: null,
  };

  /* ========================================================================
     1. Community Packs (.prepped-pack.json) Import, Export & Authoring
     ======================================================================== */
  async function loadCommunityPacks() {
    try {
      const data = await api("/api/realworld/packs");
      installedPacks = Array.isArray(data.installed) ? data.installed : [];
      renderBuiltinPacks(data.builtins || []);
      renderInstalledPacks(installedPacks);
      syncPeerDeckDropdown();
    } catch {}
  }

  function renderBuiltinPacks(builtins) {
    const list = $("#packs-builtin-list");
    if (!list) return;
    list.replaceChildren();
    for (const bp of builtins) {
      const card = document.createElement("article");
      card.className = "career-project-item";
      const head = document.createElement("div");
      head.className = "rw-card-topline";
      const title = document.createElement("strong");
      title.textContent = bp.title;
      const badge = document.createElement("span");
      badge.className = "chip " + (bp.installed ? "g" : "t");
      badge.textContent = bp.installed ? "Installed ✓" : `${bp.question_count} Qs · ${bp.card_count} cards`;
      head.append(title, badge);

      const desc = document.createElement("p");
      desc.className = "section-help";
      desc.textContent = bp.description;

      const actions = document.createElement("div");
      actions.className = "career-project-actions";
      const installBtn = document.createElement("button");
      installBtn.type = "button";
      installBtn.className = "button button-primary";
      installBtn.dataset.installBuiltin = bp.id;
      installBtn.textContent = bp.installed ? "Re-sync pack" : "1-click install";
      installBtn.addEventListener("click", async () => {
        installBtn.disabled = true;
        try {
          const res = await api(`/api/realworld/packs/install-builtin/${encodeURIComponent(bp.id)}`, { method: "POST" });
          window.PreppedToast?.(res.note || "Community pack installed locally.");
          await loadCommunityPacks();
        } catch (err) {
          window.PreppedToast?.(err.message);
          installBtn.disabled = false;
        }
      });
      const exportLink = document.createElement("a");
      exportLink.className = "button button-quiet";
      exportLink.href = `/api/realworld/packs/${encodeURIComponent(bp.id)}/export`;
      exportLink.download = `${bp.id}.prepped-pack.json`;
      exportLink.textContent = "Export .json";
      actions.append(installBtn, exportLink);

      card.append(head, desc, actions);
      list.append(card);
    }
  }

  function renderInstalledPacks(packs) {
    const list = $("#packs-installed-list");
    if (!list) return;
    list.replaceChildren();
    if (!packs.length) {
      const p = document.createElement("p");
      p.className = "section-help";
      p.textContent = "No custom or community packs installed yet. Install a curated pack above or import any .prepped-pack.json file.";
      list.append(p);
      return;
    }
    for (const pack of packs) {
      const card = document.createElement("article");
      card.className = "career-project-item";
      const head = document.createElement("div");
      head.className = "rw-card-topline";
      const title = document.createElement("strong");
      title.textContent = pack.title;
      const badges = document.createElement("div");
      badges.className = "rw-habit-meta";
      if (pack.is_verified && pack.verified_publisher) {
        const verChip = document.createElement("span");
        verChip.className = "chip g";
        verChip.textContent = `Verified: ${pack.verified_publisher} ✓`;
        badges.append(verChip);
      }
      const meta = document.createElement("span");
      meta.className = "chip";
      meta.textContent = `v${pack.version} · ${pack.author} · ${pack.question_count} Qs`;
      badges.append(meta);
      head.append(title, badges);

      const desc = document.createElement("p");
      desc.className = "section-help";
      desc.textContent = pack.description || "Validated local community pack.";

      const actions = document.createElement("div");
      actions.className = "career-project-actions";

      const peerBtn = document.createElement("button");
      peerBtn.type = "button";
      peerBtn.className = "button button-primary";
      peerBtn.textContent = "Launch Peer Mock →";
      peerBtn.addEventListener("click", () => {
        window.PreppedCareerStage?.("peer");
        const sel = $("#peer-deck-select");
        if (sel) sel.value = "pack:" + pack.pack_slug;
        startPeerFacilitatorSession();
      });

      const exportLink = document.createElement("a");
      exportLink.className = "button button-secondary";
      exportLink.href = `/api/realworld/packs/${encodeURIComponent(pack.pack_slug)}/export`;
      exportLink.download = `${pack.pack_slug}.prepped-pack.json`;
      exportLink.textContent = "Export .prepped-pack.json";

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "button button-quiet button-danger-text";
      delBtn.textContent = "Remove";
      delBtn.addEventListener("click", async () => {
        if (!window.confirm(`Remove '${pack.title}' from your local packs?`)) return;
        await api(`/api/realworld/packs/${encodeURIComponent(pack.id)}`, { method: "DELETE" });
        await loadCommunityPacks();
      });

      actions.append(peerBtn, exportLink, delBtn);
      card.append(head, desc, actions);
      list.append(card);
    }
  }

  async function importPackJsonText(rawText) {
    const status = $("#packs-import-status");
    let parsed = null;
    try {
      parsed = JSON.parse(rawText);
    } catch {
      if (status) { status.textContent = "Invalid JSON syntax. Select a valid .prepped-pack.json file."; status.classList.add("error"); }
      return;
    }
    try {
      const res = await api("/api/realworld/packs/import", {
        method: "POST",
        body: JSON.stringify({
          pack: parsed,
          install_memory_cards: Boolean($("#packs-import-memory")?.checked ?? true),
          verify_passphrase: ($("#packs-verify-passphrase")?.value || "").trim(),
        }),
      });
      if (status) { status.textContent = res.note; status.classList.remove("error"); }
      if ($("#packs-json-input")) $("#packs-json-input").value = "";
      window.PreppedToast?.(res.note || "Pack validated and installed locally.");
      await loadCommunityPacks();
    } catch (err) {
      if (status) { status.textContent = err.message; status.classList.add("error"); }
    }
  }

  /* ========================================================================
     2. 2-Person Peer-Mock Facilitator Mode
     ======================================================================== */
  function syncPeerDeckDropdown() {
    const sel = $("#peer-deck-select");
    if (!sel) return;
    const prev = sel.value;
    sel.replaceChildren();
    for (const [key, deck] of Object.entries(DEFAULT_PEER_DECKS)) {
      const opt = document.createElement("option");
      opt.value = key;
      opt.textContent = deck.title;
      sel.append(opt);
    }
    for (const pack of installedPacks) {
      const opt = document.createElement("option");
      opt.value = "pack:" + pack.pack_slug;
      opt.textContent = `Pack · ${pack.title} (${pack.question_count} Qs)`;
      sel.append(opt);
    }
    if (prev && Array.from(sel.options).some((o) => o.value === prev)) {
      sel.value = prev;
    }
  }

  function stopPeerTimer() {
    if (peerState.timerId) {
      window.clearInterval(peerState.timerId);
      peerState.timerId = null;
    }
  }

  function resolvePeerDeck(key) {
    if (String(key).startsWith("pack:")) {
      const slug = String(key).slice(5);
      const pack = installedPacks.find((p) => p.pack_slug === slug);
      if (pack && pack.studio?.questions?.length) {
        return { title: pack.title, questions: pack.studio.questions };
      }
    }
    return DEFAULT_PEER_DECKS[key] || DEFAULT_PEER_DECKS.core_placement;
  }

  function renderPeerActiveTurn() {
    const q = peerState.questions[peerState.turnIndex];
    if (!q) return;
    stopPeerTimer();
    peerState.currentTags = new Set();
    peerState.turnStartedAt = Date.now();

    $("#peer-setup-grid")?.classList.add("hidden");
    $("#peer-live-stage")?.classList.remove("hidden");

    const total = peerState.questions.length;
    if ($("#peer-live-heading")) {
      $("#peer-live-heading").textContent = `${peerState.candidateName} interviewed by ${peerState.interviewerName}`;
    }
    if ($("#peer-live-progress")) {
      $("#peer-live-progress").textContent = `Prompt ${peerState.turnIndex + 1} of ${total}`;
    }
    if ($("#peer-live-topic")) $("#peer-live-topic").textContent = (q.topic || "QUESTION").toUpperCase();
    if ($("#peer-live-prompt")) $("#peer-live-prompt").textContent = q.prompt;
    if ($("#peer-turn-notes")) $("#peer-turn-notes").value = "";

    const cues = $("#peer-followup-cues");
    if (cues) {
      cues.replaceChildren();
      const fups = Array.isArray(q.followups) && q.followups.length
        ? q.followups
        : ["Ask for one concrete metric or test that verified their claim.", "Ask what alternative they rejected and why."];
      for (const fq of fups) {
        const li = document.createElement("li");
        li.textContent = fq;
        cues.append(li);
      }
    }

    const checklist = $("#peer-evidence-checklist");
    if (checklist) {
      checklist.replaceChildren();
      const signals = checklistSignals.length ? checklistSignals : [
        { id: "owned_it", label: "Owned it ('I' action)", kind: "strength" },
        { id: "good_tradeoff", label: "Good trade-off", kind: "strength" },
        { id: "verified_proof", label: "Verified with test/metric", kind: "strength" },
        { id: "honest_boundary", label: "Honest boundary", kind: "strength" },
        { id: "vague_claim", label: "Vague claim", kind: "gap" },
        { id: "rambling", label: "Rambling (>90s)", kind: "gap" },
        { id: "passive_we", label: "Passive 'we' only", kind: "gap" },
        { id: "filler_overload", label: "Filler overload", kind: "gap" },
      ];
      for (const sig of signals) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "peer-tag-btn kind-" + sig.kind;
        btn.dataset.peerTag = sig.id;
        btn.setAttribute("aria-pressed", "false");
        btn.textContent = sig.label;
        btn.addEventListener("click", () => {
          if (peerState.currentTags.has(sig.id)) {
            peerState.currentTags.delete(sig.id);
            btn.classList.remove("is-selected");
            btn.setAttribute("aria-pressed", "false");
          } else {
            peerState.currentTags.add(sig.id);
            btn.classList.add("is-selected");
            btn.setAttribute("aria-pressed", "true");
          }
        });
        checklist.append(btn);
      }
    }

    const nextBtn = $("#peer-next-turn-btn");
    if (nextBtn) {
      nextBtn.textContent = peerState.turnIndex + 1 >= total ? "Finish & Save Debrief →" : "Log Turn & Next Prompt →";
    }

    const clock = $("#peer-turn-clock");
    const tick = () => {
      const sec = Math.floor((Date.now() - peerState.turnStartedAt) / 1000);
      if (clock) {
        clock.textContent = formatMmSs(sec) + (sec >= 90 ? " · wrap up" : "");
        clock.classList.toggle("is-overtime", sec >= 90);
      }
    };
    tick();
    peerState.timerId = window.setInterval(tick, 1000);
  }

  function startPeerFacilitatorSession() {
    const deck = resolvePeerDeck($("#peer-deck-select")?.value || "core_placement");
    peerState.active = true;
    peerState.deckTitle = deck.title;
    peerState.candidateName = ($("#peer-candidate-name")?.value || "").trim() || "Candidate";
    peerState.interviewerName = ($("#peer-interviewer-name")?.value || "").trim() || "Peer Interviewer";
    peerState.questions = deck.questions;
    peerState.turnIndex = 0;
    peerState.turnLogs = [];
    renderPeerActiveTurn();
  }

  async function advancePeerTurn() {
    const q = peerState.questions[peerState.turnIndex];
    if (!q) return;
    const elapsed = Math.floor((Date.now() - peerState.turnStartedAt) / 1000);
    peerState.turnLogs.push({
      prompt: q.prompt,
      topic: q.topic || "Question",
      tags: Array.from(peerState.currentTags),
      notes: ($("#peer-turn-notes")?.value || "").trim(),
      duration_seconds: elapsed,
    });

    if (peerState.turnIndex + 1 < peerState.questions.length) {
      peerState.turnIndex += 1;
      renderPeerActiveTurn();
      return;
    }

    stopPeerTimer();
    const btn = $("#peer-next-turn-btn");
    if (btn) btn.disabled = true;
    try {
      const res = await api("/api/realworld/peer-mocks", {
        method: "POST",
        body: JSON.stringify({
          title: peerState.deckTitle,
          candidate_name: peerState.candidateName,
          interviewer_name: peerState.interviewerName,
          pack_title: peerState.deckTitle,
          turns: peerState.turnLogs,
          auto_queue_memory: Boolean($("#peer-auto-memory")?.checked ?? true),
        }),
      });
      peerState.active = false;
      $("#peer-live-stage")?.classList.add("hidden");
      $("#peer-setup-grid")?.classList.remove("hidden");
      window.PreppedToast?.(res.note || "Saved peer debrief to History & Memory.");
      await loadPeerMocks();
      $("#dashboard-refresh")?.click();
    } catch (err) {
      window.PreppedToast?.(err.message || "Could not save peer debrief.");
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function loadPeerMocks() {
    const list = $("#peer-debrief-history");
    try {
      const data = await api("/api/realworld/peer-mocks");
      if (Array.isArray(data.checklist_signals)) checklistSignals = data.checklist_signals;
      const items = data.peer_mocks || [];
      if (!list) return;
      list.replaceChildren();
      if (!items.length) {
        const p = document.createElement("p");
        p.className = "section-help";
        p.textContent = "No 2-person peer debriefs saved yet. Run a live peer mock on the left to record structured human feedback.";
        list.append(p);
        return;
      }
      for (const pm of items) {
        const card = document.createElement("article");
        card.className = "career-project-item";
        const head = document.createElement("div");
        head.className = "rw-card-topline";
        const title = document.createElement("strong");
        title.textContent = `${pm.title} · ${pm.candidate_name}`;
        const badge = document.createElement("span");
        badge.className = "chip t";
        badge.textContent = `Interviewer: ${pm.interviewer_name}`;
        head.append(title, badge);

        const verdict = document.createElement("p");
        verdict.className = "section-help";
        verdict.textContent = pm.summary?.verdict_note || "";

        const chips = document.createElement("div");
        chips.className = "rw-habit-meta";
        for (const s of pm.summary?.strengths || []) {
          const sp = document.createElement("span");
          sp.className = "chip g";
          sp.textContent = `${s.label} (${s.count})`;
          chips.append(sp);
        }
        for (const g of pm.summary?.gaps || []) {
          const sp = document.createElement("span");
          sp.className = "chip a";
          sp.textContent = `${g.label} (${g.count})`;
          chips.append(sp);
        }

        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "button button-quiet button-danger-text";
        delBtn.textContent = "Delete debrief";
        delBtn.addEventListener("click", async () => {
          if (!window.confirm("Delete this saved peer mock debrief?")) return;
          await api(`/api/realworld/peer-mocks/${encodeURIComponent(pm.id)}`, { method: "DELETE" });
          await loadPeerMocks();
        });

        card.append(head, verdict, chips, delBtn);
        list.append(card);
      }
    } catch {}
  }

  document.addEventListener("DOMContentLoaded", () => {
    window.addEventListener("prepped:career-stage", (e) => {
      const stage = e.detail?.stage;
      if (stage === "packs") loadCommunityPacks();
      if (stage === "peer") {
        loadCommunityPacks();
        loadPeerMocks();
      }
    });

    $("#packs-file-input")?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const text = await file.text();
      await importPackJsonText(text);
      e.target.value = "";
    });

    $("#packs-import-btn")?.addEventListener("click", async () => {
      const raw = ($("#packs-json-input")?.value || "").trim();
      if (!raw) {
        window.PreppedToast?.("Paste a .prepped-pack.json payload or choose a file first.");
        return;
      }
      await importPackJsonText(raw);
    });

    $("#packs-author-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const title = ($("#pack-author-title")?.value || "").trim();
      const author = ($("#pack-author-name")?.value || "").trim() || "Student Community";
      const rawQs = ($("#pack-author-questions")?.value || "")
        .split(/\n+/)
        .map((s) => s.replace(/^[-*•\d.)\s]+/, "").trim())
        .filter((s) => s.length >= 6);
      if (!title || !rawQs.length) {
        window.PreppedToast?.("Enter a pack title and at least one interview question.");
        return;
      }
      const slug = title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60) || "custom-pack";
      const packObj = {
        format: "prepped-community-pack",
        format_version: 1,
        id: slug,
        title,
        author,
        version: "1.0.0",
        description: ($("#pack-author-desc")?.value || "").trim() || `Custom community interview pack authored by ${author}.`,
        tags: ["custom", "community"],
        studio: {
          role: "Peer / Panel Interviewer",
          rubric_focus: ["Personal ownership", "Trade-off clarity", "Concrete verification"],
          questions: rawQs.slice(0, 12).map((q, idx) => ({
            id: `custom_q_${idx + 1}`,
            topic: `Question ${idx + 1}`,
            prompt: q,
            tip: "Lead with the direct answer, name one trade-off, and cite how you verified it.",
            followups: ["What alternative did you reject and why?"],
          })),
        },
        memory_cards: [],
      };
      await importPackJsonText(JSON.stringify(packObj));
      $("#packs-author-form").reset();
    });

    $("#peer-start-btn")?.addEventListener("click", startPeerFacilitatorSession);
    $("#peer-next-turn-btn")?.addEventListener("click", advancePeerTurn);
    $("#peer-cancel-btn")?.addEventListener("click", () => {
      stopPeerTimer();
      peerState.active = false;
      $("#peer-live-stage")?.classList.add("hidden");
      $("#peer-setup-grid")?.classList.remove("hidden");
    });

    $("#packs-sign-btn")?.addEventListener("click", async () => {
      const raw = ($("#packs-json-input")?.value || "").trim();
      const pubId = ($("#pack-sign-pub-id")?.value || "").trim();
      const passphrase = ($("#pack-sign-passphrase")?.value || "").trim();
      const status = $("#packs-sign-status");
      if (!raw || !pubId || passphrase.length < 8) {
        if (status) { status.textContent = "Paste pack JSON above, enter a publisher ID, and use an 8+ character passphrase."; status.classList.add("error"); }
        return;
      }
      let parsed = null;
      try { parsed = JSON.parse(raw); } catch {
        if (status) { status.textContent = "Invalid JSON in pack box above."; status.classList.add("error"); }
        return;
      }
      try {
        const res = await api("/api/realworld/packs/sign", {
          method: "POST",
          body: JSON.stringify({ pack: parsed, publisher_id: pubId, publisher_name: pubId, passphrase }),
        });
        if ($("#packs-json-input")) $("#packs-json-input").value = JSON.stringify(res.pack, null, 2);
        if (status) { status.textContent = res.note; status.classList.remove("error"); }
        window.PreppedToast?.("Pack cryptographically signed (HMAC-SHA256).");
      } catch (err) {
        if (status) { status.textContent = err.message; status.classList.add("error"); }
      }
    });
  });
})();
