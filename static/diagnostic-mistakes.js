(() => {
  "use strict";
  const $ = (sel, root = document) => root.querySelector(sel);

  const state = {
    blueprint: null,
    latest: null,
    mistakeDeck: null,
    raStartedAt: 0,
    introStartedAt: 0,
    recorder: null,
    stream: null,
    chunks: [],
    audio: null,
    audioUrl: null,
  };

  window.PreppedAdaptiveLevel = {
    level: null,
    hideBeginnerClutter: false,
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
      throw new Error(typeof body.detail === "string" ? body.detail : "Diagnostic request failed.");
    }
    return body;
  }

  function stopMedia() {
    if (state.audio) { state.audio.pause(); state.audio = null; }
    if (state.audioUrl) { URL.revokeObjectURL(state.audioUrl); state.audioUrl = null; }
    if (state.stream) { state.stream.getTracks().forEach((t) => t.stop()); state.stream = null; }
    if (state.recorder) {
      const r = state.recorder;
      state.recorder = null;
      r.onstop = null;
      if (r.state !== "inactive") r.stop();
    }
  }

  function syncAdaptiveGlobal(latest) {
    if (latest) {
      window.PreppedAdaptiveLevel = {
        level: Number(latest.placed_level),
        hideBeginnerClutter: Boolean(latest.hide_beginner_clutter),
      };
    } else {
      window.PreppedAdaptiveLevel = { level: null, hideBeginnerClutter: false };
    }
    window.dispatchEvent(new CustomEvent("prepped:adaptive-level", { detail: window.PreppedAdaptiveLevel }));
  }

  async function loadDiagnostic() {
    if (!$("#onboarding-diagnostic-card")) return;
    try {
      const res = await api("/api/diagnostic/blueprint");
      state.blueprint = res;
      state.latest = res.latest || null;
      syncAdaptiveGlobal(state.latest);
      renderDiagnosticBanner();
      renderDiagnosticForm();
    } catch (err) {
      const st = $("#diag-status");
      if (st) st.textContent = err.message;
    }
  }

  function renderDiagnosticBanner() {
    const latest = state.latest;
    const badge = $("#diag-level-badge");
    const summaryEl = $("#diag-placement-summary");
    const controlsRow = $("#diag-adaptive-controls");
    const levelSel = $("#diag-level-select");
    const clutterCb = $("#diag-hide-beginner-toggle");
    const toggleBtn = $("#diag-open-btn");

    if (!latest) {
      if (badge) badge.textContent = "Not taken yet · Optional 3-min check";
      if (summaryEl) summaryEl.textContent = "Take a 3-minute Speaking & Clarity check (1 Read Aloud, 1 Self-Intro, 5 quick phrasing checks) to place into Level 1, 2, or 3 and hide beginner clutter.";
      controlsRow?.classList.add("hidden");
      if (toggleBtn) toggleBtn.textContent = "Start 3-Min Diagnostic →";
      return;
    }

    const prof = latest.level_profile || {};
    if (badge) badge.textContent = latest.level_label || ("Level " + latest.placed_level);
    if (summaryEl) summaryEl.textContent = prof.summary || "Adaptive placement active. You can switch levels or view all 150 lessons anytime.";
    controlsRow?.classList.remove("hidden");
    if (levelSel) levelSel.value = String(latest.placed_level);
    if (clutterCb) clutterCb.checked = Boolean(latest.hide_beginner_clutter);
    if (toggleBtn) toggleBtn.textContent = "Retake 3-Min Diagnostic";

    const resultBox = $("#diag-latest-breakdown");
    if (resultBox && latest.diagnostics?.rationale?.length) {
      resultBox.classList.remove("hidden");
      resultBox.replaceChildren();
      resultBox.append(el("span", "DIAGNOSTIC BREAKDOWN", "meta-label"));
      for (const line of latest.diagnostics.rationale) {
        resultBox.append(el("p", "• " + line, "section-help"));
      }
      if (prof.recommended_decks?.length) {
        resultBox.append(el("small", "Recommended FSRS-6 decks: " + prof.recommended_decks.join(", "), "screening-strength-line"));
      }
    }
  }

  function renderDiagnosticForm() {
    const bp = state.blueprint;
    if (!bp) return;
    const raText = $("#diag-read-aloud-prompt");
    const introText = $("#diag-self-intro-prompt");
    const checksWrap = $("#diag-phrasing-checks");
    if (raText) raText.textContent = "“" + bp.read_aloud_prompt + "”";
    if (introText) introText.textContent = bp.self_intro_prompt;
    if (!checksWrap) return;
    checksWrap.replaceChildren();
    (bp.phrasing_checks || []).forEach((q, idx) => {
      const fs = document.createElement("fieldset");
      fs.className = "diag-check-fieldset";
      const lg = document.createElement("legend");
      lg.textContent = (idx + 1) + ". " + q.prompt;
      fs.append(lg);
      for (const opt of q.options || []) {
        const lbl = document.createElement("label");
        lbl.className = "diag-radio-option";
        const inp = document.createElement("input");
        inp.type = "radio";
        inp.name = "diag-phrasing-" + q.id;
        inp.value = opt.id;
        lbl.append(inp, document.createTextNode(" " + opt.label));
        fs.append(lbl);
      }
      checksWrap.append(fs);
    });
  }

  async function recordIntoField(fieldId, statusId, buttonEl) {
    if (state.recorder) {
      state.recorder.stop();
      return;
    }
    const statusEl = $(statusId);
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      if (statusEl) statusEl.textContent = "Mic unavailable in this browser — type your spoken response instead.";
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.stream = stream;
      if (fieldId === "#diag-read-aloud-input") state.raStartedAt = Date.now();
      if (fieldId === "#diag-self-intro-input") state.introStartedAt = Date.now();
      const opts = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? { mimeType: "audio/webm;codecs=opus" } : {};
      const rec = new MediaRecorder(stream, opts);
      state.recorder = rec;
      state.chunks = [];
      const origLabel = buttonEl.textContent;
      buttonEl.textContent = "Stop recording";
      if (statusEl) statusEl.textContent = "Recording… click again to stop and transcribe.";
      rec.ondataavailable = (ev) => { if (ev.data?.size) state.chunks.push(ev.data); };
      rec.onstop = async () => {
        if (state.recorder === rec) state.recorder = null;
        if (state.stream) { state.stream.getTracks().forEach((t) => t.stop()); state.stream = null; }
        buttonEl.textContent = origLabel;
        const blob = new Blob(state.chunks, { type: state.chunks[0]?.type || "audio/webm" });
        state.chunks = [];
        if (!blob.size) return;
        if (statusEl) statusEl.textContent = "Transcribing locally…";
        try {
          const resp = await fetch("/api/voice/transcribe", { method: "POST", headers: { "Content-Type": blob.type }, body: blob });
          const data = await resp.json().catch(() => ({}));
          if (resp.ok && data.text) {
            const ta = $(fieldId);
            if (ta) ta.value = data.text.trim();
            if (statusEl) statusEl.textContent = "Transcript ready — edit if needed.";
          } else if (statusEl) {
            statusEl.textContent = data.detail || "No speech recognized — type instead.";
          }
        } catch {
          if (statusEl) statusEl.textContent = "Local STT unavailable — type your response instead.";
        }
      };
      rec.start();
    } catch {
      if (statusEl) statusEl.textContent = "Microphone permission denied — type instead.";
    }
  }

  async function submitDiagnostic() {
    const raVal = ($("#diag-read-aloud-input")?.value || "").trim();
    const introVal = ($("#diag-self-intro-input")?.value || "").trim();
    const errEl = $("#diag-form-error");
    if (!raVal || !introVal) {
      if (errEl) errEl.textContent = "Complete both the Read Aloud and Self-Intro fields before submitting.";
      return;
    }
    const answers = {};
    for (const q of state.blueprint?.phrasing_checks || []) {
      const checked = $('input[name="diag-phrasing-' + q.id + '"]:checked');
      if (checked) answers[q.id] = checked.value;
    }
    if (errEl) errEl.textContent = "";
    const btn = $("#diag-submit-btn");
    if (btn) btn.disabled = true;
    try {
      const raSec = state.raStartedAt ? Math.max(4, (Date.now() - state.raStartedAt) / 1000) : 12;
      const introSec = state.introStartedAt ? Math.max(10, (Date.now() - state.introStartedAt) / 1000) : 32;
      const res = await api("/api/diagnostic/submit", {
        method: "POST",
        body: JSON.stringify({
          read_aloud_text: raVal,
          read_aloud_seconds: Number(Math.min(120, raSec).toFixed(1)),
          self_intro_text: introVal,
          self_intro_seconds: Number(Math.min(180, introSec).toFixed(1)),
          phrasing_answers: answers,
        }),
      });
      state.latest = res.assessment;
      syncAdaptiveGlobal(state.latest);
      $("#diag-form-panel")?.classList.add("hidden");
      renderDiagnosticBanner();
      const extra = res.mistake_cards_queued ? ` Added ${res.mistake_cards_queued} missed phrasing card(s) to your Mistake Deck.` : "";
      window.PreppedToast?.("Placed into " + res.assessment.level_label + "." + extra);
      void loadMistakeDeck();
    } catch (err) {
      if (errEl) errEl.textContent = err.message;
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function saveAdaptiveSettings() {
    const lvl = Number($("#diag-level-select")?.value || 1);
    const hideBeg = Boolean($("#diag-hide-beginner-toggle")?.checked);
    try {
      const res = await api("/api/diagnostic/level", {
        method: "PATCH",
        body: JSON.stringify({ placed_level: lvl, hide_beginner_clutter: hideBeg }),
      });
      state.latest = {
        ...(state.latest || {}),
        placed_level: res.placed_level,
        level_slug: res.level_slug,
        level_label: res.level_label,
        hide_beginner_clutter: res.hide_beginner_clutter,
        level_profile: res.level_profile,
      };
      syncAdaptiveGlobal(state.latest);
      renderDiagnosticBanner();
      window.PreppedToast?.("Adaptive focus updated: " + res.level_label);
    } catch (err) {
      const st = $("#diag-status");
      if (st) st.textContent = err.message;
    }
  }

  async function loadMistakeDeck() {
    const card = $("#memory-mistake-deck-card");
    if (!card) return;
    try {
      const res = await api("/api/memory/mistake-deck");
      state.mistakeDeck = res;
      renderMistakeDeckCard();
    } catch (_) {
      /* keep Memory usable */
    }
  }

  function renderMistakeDeckCard() {
    const deck = state.mistakeDeck;
    const summaryEl = $("#mistake-deck-summary");
    const chipsEl = $("#mistake-deck-origin-chips");
    if (!deck || !summaryEl || !chipsEl) return;
    summaryEl.textContent = deck.count
      ? `${deck.count} active weakness card(s) (${deck.due_count} due now) auto-coupled from your failed drills, mocks, voice screens, and autopsies.`
      : "Zero mistake cards yet — any missed lesson drill, low-signal mock turn, or interview autopsy automatically appears here.";
    const origins = deck.by_origin || {};
    chipsEl.replaceChildren();
    [
      ["Lessons", origins.lesson || 0],
      ["Mocks", origins.mock || 0],
      ["Voice Screen", origins.screening || 0],
      ["Autopsies", origins.autopsy || 0],
      ["Diagnostic", origins.diagnostic || 0],
    ].forEach(([lbl, n]) => {
      chipsEl.append(el("span", lbl + ": " + n, n > 0 ? "chip a" : "chip"));
    });
  }

  async function syncMistakeDeckNow() {
    const btn = $("#mistake-deck-sync-btn");
    if (btn) btn.disabled = true;
    try {
      const res = await api("/api/memory/mistake-deck/sync", { method: "POST" });
      state.mistakeDeck = res.mistake_deck;
      renderMistakeDeckCard();
      window.PreppedToast?.(
        res.total_added
          ? `Synced ${res.total_added} new card(s) into your Personal Mistake Deck.`
          : "Personal Mistake Deck is already up to date."
      );
      $("#memory-refresh")?.click();
    } catch (err) {
      window.PreppedToast?.(err.message);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function init() {
    $("#diag-open-btn")?.addEventListener("click", () => {
      const panel = $("#diag-form-panel");
      if (!panel) return;
      panel.classList.toggle("hidden");
    });
    $("#diag-cancel-btn")?.addEventListener("click", () => {
      stopMedia();
      $("#diag-form-panel")?.classList.add("hidden");
    });
    $("#diag-ra-record-btn")?.addEventListener("click", (ev) => {
      recordIntoField("#diag-read-aloud-input", "#diag-ra-voice-status", ev.currentTarget);
    });
    $("#diag-intro-record-btn")?.addEventListener("click", (ev) => {
      recordIntoField("#diag-self-intro-input", "#diag-intro-voice-status", ev.currentTarget);
    });
    $("#diag-submit-btn")?.addEventListener("click", submitDiagnostic);
    $("#diag-level-select")?.addEventListener("change", saveAdaptiveSettings);
    $("#diag-hide-beginner-toggle")?.addEventListener("change", saveAdaptiveSettings);

    $("#mistake-deck-sync-btn")?.addEventListener("click", syncMistakeDeckNow);
    $("#mistake-deck-filter-btn")?.addEventListener("click", () => {
      document.querySelector('#memory-filter-bar button[data-memory-filter="mistake_deck"]')?.click();
    });

    $("#learning-toggle")?.addEventListener("click", loadDiagnostic);
    $("#memory-toggle")?.addEventListener("click", loadMistakeDeck);
    window.addEventListener("prepped:viewchange", (ev) => {
      if (ev.detail?.view === "learning-view") loadDiagnostic();
      if (ev.detail?.view === "memory-view") loadMistakeDeck();
      if (ev.detail?.view !== "learning-view") stopMedia();
    });
    window.addEventListener("pagehide", stopMedia);

    loadDiagnostic();
    loadMistakeDeck();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
