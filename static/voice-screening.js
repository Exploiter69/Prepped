(() => {
  "use strict";
  const $ = (sel, root = document) => root.querySelector(sel);

  const state = {
    forms: [],
    sessions: [],
    activeSession: null,
    itemTimer: null,
    itemRemaining: 0,
    itemStartedAt: 0,
    globalTimer: null,
    globalRemaining: 0,
    replaysUsed: 0,
    promptRevealed: false,
    audio: null,
    audioUrl: null,
    ttsController: null,
    recorder: null,
    stream: null,
    chunks: [],
    recTimer: null,
    transcribing: false,
  };

  const BAND_LABELS = {
    consistent: "Consistent",
    developing: "Developing",
    needs_drill: "Needs Drill",
    skipped: "Skipped",
    incomplete: "Incomplete",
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
      throw new Error(typeof body.detail === "string" ? body.detail : "Voice screening request failed.");
    }
    return body;
  }

  function setStatus(msg, isError = false) {
    const box = $("#screening-status");
    if (!box) return;
    box.textContent = msg;
    box.classList.toggle("error", isError);
  }

  function fmtSec(totalSec) {
    const s = Math.max(0, Math.round(Number(totalSec) || 0));
    const m = Math.floor(s / 60);
    const rem = s % 60;
    return String(m).padStart(2, "0") + ":" + String(rem).padStart(2, "0");
  }

  function stopTimers() {
    if (state.itemTimer) { clearInterval(state.itemTimer); state.itemTimer = null; }
    if (state.globalTimer) { clearInterval(state.globalTimer); state.globalTimer = null; }
  }

  function stopAudio() {
    state.ttsController?.abort();
    state.ttsController = null;
    if (state.audio) { state.audio.pause(); state.audio = null; }
    if (state.audioUrl) { URL.revokeObjectURL(state.audioUrl); state.audioUrl = null; }
  }

  function stopRecording(discard = false) {
    if (state.recTimer) { clearTimeout(state.recTimer); state.recTimer = null; }
    if (state.stream) {
      state.stream.getTracks().forEach((t) => t.stop());
      state.stream = null;
    }
    if (!state.recorder) {
      if ($("#screening-record-btn")) $("#screening-record-btn").disabled = false;
      if ($("#screening-stop-record-btn")) $("#screening-stop-record-btn").disabled = true;
      return;
    }
    const rec = state.recorder;
    if (discard) {
      state.recorder = null;
      state.chunks = [];
      rec.onstop = null;
    }
    if (rec.state !== "inactive") rec.stop();
    else state.recorder = null;
    if ($("#screening-record-btn")) $("#screening-record-btn").disabled = false;
    if ($("#screening-stop-record-btn")) $("#screening-stop-record-btn").disabled = true;
  }

  function cleanupMedia() {
    stopTimers();
    stopAudio();
    stopRecording(true);
  }

  async function loadCatalog() {
    try {
      const [formsRes, sessionsRes] = await Promise.all([
        api("/api/screening/forms"),
        api("/api/screening/sessions"),
      ]);
      state.forms = formsRes.forms || [];
      state.sessions = sessionsRes.sessions || [];
      renderFormCards();
      renderHistory();
      setStatus("Versant · SHL · HirePro local voice screening simulator");
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  function renderFormCards() {
    const list = $("#screening-form-list");
    if (!list) return;
    list.replaceChildren();
    for (const form of state.forms) {
      const card = el("article", null, "screening-form-card");
      card.dataset.formId = form.id;
      const top = el("div", null, "screening-form-head");
      top.append(
        el("span", form.provider_style.toUpperCase(), "chip t"),
        el("span", form.estimated_minutes + " min · " + form.item_count + " prompts", "meta-label")
      );
      card.append(top, el("h4", form.title), el("p", form.description, "section-help"));
      const sc = form.section_counts || {};
      const pills = el("div", null, "screening-section-pills");
      [
        ["A · Read Aloud", sc.read_aloud || 0],
        ["B · Repeat", sc.repeat_sentence || 0],
        ["C · Short Answer", sc.short_answer || 0],
        ["D · Story Retell", sc.story_retell || 0],
        ["E · 40s Opinion", sc.open_opinion || 0],
      ].forEach(([lbl, cnt]) => {
        pills.append(el("span", lbl + " (" + cnt + ")", "chip"));
      });
      card.append(pills);
      const startBtn = el("button", "Start " + form.estimated_minutes + "-min simulation →", "button button-primary");
      startBtn.type = "button";
      startBtn.addEventListener("click", () => startSimulation(form.id));
      card.append(startBtn);
      list.append(card);
    }
  }

  function renderHistory() {
    const list = $("#screening-history-list");
    if (!list) return;
    list.replaceChildren();
    if (!state.sessions.length) {
      list.append(el("p", "No screening runs yet. Start any Versant, SHL, or HirePro simulation above.", "section-help"));
      return;
    }
    for (const sess of state.sessions.slice(0, 8)) {
      const row = el("div", null, "career-history-row");
      const info = el("div", null, "career-history-info");
      const bandText = sess.report?.readiness_band ? " · " + (BAND_LABELS[sess.report.readiness_band] || sess.report.readiness_band) : "";
      info.append(
        el("strong", sess.title),
        el("p", new Date(sess.created_at).toLocaleString() + " · " + sess.answered_count + "/" + sess.total_items + " prompts · " + sess.status.replace("_", " ") + bandText, "section-help")
      );
      const actions = el("div", null, "career-history-actions");
      const openBtn = el("button", sess.status === "completed" ? "View debrief" : "Resume", "button button-secondary");
      openBtn.type = "button";
      openBtn.addEventListener("click", () => openSession(sess.id));
      const delBtn = el("button", "Delete", "button button-quiet button-danger-text");
      delBtn.type = "button";
      delBtn.addEventListener("click", async () => {
        if (!window.confirm("Delete this voice screening run from this device?")) return;
        try {
          await api("/api/screening/sessions/" + encodeURIComponent(sess.id), { method: "DELETE" });
          await loadCatalog();
        } catch (err) {
          setStatus(err.message, true);
        }
      });
      actions.append(openBtn, delBtn);
      row.append(info, actions);
      list.append(row);
    }
  }

  function showSubpanel(mode) {
    $("#screening-setup-panel")?.classList.toggle("hidden", mode !== "setup");
    $("#screening-active-panel")?.classList.toggle("hidden", mode !== "active");
    $("#screening-report-panel")?.classList.toggle("hidden", mode !== "report");
  }

  async function startSimulation(formId) {
    cleanupMedia();
    try {
      const res = await api("/api/screening/sessions", {
        method: "POST",
        body: JSON.stringify({ form_id: formId }),
      });
      state.activeSession = res.session;
      state.globalRemaining = Number(res.session.total_time_limit_sec || 900);
      showSubpanel("active");
      startGlobalTimer();
      renderActiveItem();
      setStatus("Screening simulation in progress · " + res.session.provider_style);
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  async function openSession(sessionId) {
    cleanupMedia();
    try {
      const res = await api("/api/screening/sessions/" + encodeURIComponent(sessionId));
      state.activeSession = res.session;
      if (res.session.status === "completed" && res.session.report) {
        renderReport(res.session);
        showSubpanel("report");
      } else {
        state.globalRemaining = Number(res.session.total_time_limit_sec || 900);
        showSubpanel("active");
        startGlobalTimer();
        renderActiveItem();
      }
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  function startGlobalTimer() {
    if (state.globalTimer) clearInterval(state.globalTimer);
    const label = $("#screening-global-timer");
    if (label) label.textContent = "Session " + fmtSec(state.globalRemaining);
    state.globalTimer = window.setInterval(() => {
      state.globalRemaining = Math.max(0, state.globalRemaining - 1);
      if (label) label.textContent = "Session " + fmtSec(state.globalRemaining);
      if (state.globalRemaining <= 0) {
        clearInterval(state.globalTimer);
        state.globalTimer = null;
      }
    }, 1000);
  }

  function startItemTimer(limitSec) {
    if (state.itemTimer) clearInterval(state.itemTimer);
    state.itemRemaining = Number(limitSec || 20);
    state.itemStartedAt = Date.now();
    const timerEl = $("#screening-item-timer");
    const barEl = $("#screening-item-timer-fill");
    const update = () => {
      if (timerEl) {
        timerEl.textContent = state.itemRemaining + "s left";
        timerEl.classList.toggle("is-urgent", state.itemRemaining <= 5);
      }
      if (barEl) {
        const pct = Math.max(0, Math.min(100, Math.round((state.itemRemaining / Math.max(1, limitSec)) * 100)));
        barEl.style.width = pct + "%";
      }
    };
    update();
    state.itemTimer = window.setInterval(() => {
      state.itemRemaining = Math.max(0, state.itemRemaining - 1);
      update();
      if (state.itemRemaining <= 0) {
        clearInterval(state.itemTimer);
        state.itemTimer = null;
        if ($("#screening-voice-status")) {
          $("#screening-voice-status").textContent = "Time's up for this slot — stop recording or submit your response.";
        }
      }
    }, 1000);
  }

  function renderPartStepper(activeCode) {
    const stepper = $("#screening-part-stepper");
    if (!stepper) return;
    stepper.replaceChildren();
    const parts = [
      ["A", "Read Aloud"],
      ["B", "Repeat"],
      ["C", "Short Answer"],
      ["D", "Story Retell"],
      ["E", "40s Opinion"],
    ];
    const activeIdx = parts.findIndex(([c]) => c === activeCode);
    parts.forEach(([code, label], idx) => {
      const cls = "turn-step-pill" + (idx === activeIdx ? " is-active" : idx < activeIdx ? " is-done" : "");
      stepper.append(el("span", "Part " + code + " · " + label + (idx < activeIdx ? " ✓" : ""), cls));
    });
  }

  function renderActiveItem() {
    const sess = state.activeSession;
    const item = sess?.current_item;
    if (!item) return;
    stopAudio();
    stopRecording(true);
    state.replaysUsed = 0;
    state.promptRevealed = !item.audio_first;

    renderPartStepper(item.part_code);
    $("#screening-part-label").textContent = item.part_label;
    $("#screening-progress-copy").textContent = "Prompt " + (item.index + 1) + " of " + item.total + " · " + sess.provider_style;
    $("#screening-part-goal").textContent = item.part_goal;
    $("#screening-item-hint").textContent = item.display_hint || "";

    const promptEl = $("#screening-prompt-text");
    const revealBtn = $("#screening-reveal-prompt-btn");
    if (item.audio_first) {
      promptEl.textContent = "Audio-first prompt — click 'Play prompt audio' to listen, then respond immediately. (Use 'Show text fallback' if testing silently.)";
      promptEl.classList.add("is-masked");
      revealBtn?.classList.remove("hidden");
      if (revealBtn) revealBtn.textContent = "Show prompt text (fallback)";
    } else {
      promptEl.textContent = item.prompt;
      promptEl.classList.remove("is-masked");
      revealBtn?.classList.add("hidden");
    }

    $("#screening-answer").value = "";
    $("#screening-error").textContent = "";
    $("#screening-voice-status").textContent = item.audio_first
      ? "Listen to the prompt aloud, then record or type your response."
      : "Speak aloud using your mic or type your exact spoken response.";
    $("#screening-last-cue").classList.add("hidden");
    startItemTimer(item.time_limit_sec);
    $("#screening-answer").focus();
  }

  async function playPromptAudio() {
    const item = state.activeSession?.current_item;
    if (!item) return;
    stopAudio();
    state.replaysUsed += 1;
    const ctrl = new AbortController();
    state.ttsController = ctrl;
    $("#screening-voice-status").textContent = "Playing prompt audio…";
    try {
      const res = await fetch("/api/voice/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: item.prompt, speed: Number(window.PreppedPrefs?.ttsSpeed || 1.0) }),
        signal: ctrl.signal,
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || "Local TTS is unavailable — click 'Show prompt text (fallback)' to read the prompt.");
      }
      const blob = await res.blob();
      if (ctrl.signal.aborted) return;
      state.audioUrl = URL.createObjectURL(blob);
      state.audio = new Audio(state.audioUrl);
      state.audio.onended = () => {
        $("#screening-voice-status").textContent = "Prompt finished (play #" + state.replaysUsed + "). Respond now.";
      };
      await state.audio.play();
    } catch (err) {
      if (err.name !== "AbortError") {
        $("#screening-voice-status").textContent = err.message;
        // Automatically reveal prompt text if local TTS is unavailable so the user is never blocked
        if (!state.promptRevealed && item.audio_first) toggleRevealPrompt();
      }
    } finally {
      if (state.ttsController === ctrl) state.ttsController = null;
    }
  }

  function toggleRevealPrompt() {
    const item = state.activeSession?.current_item;
    if (!item) return;
    state.promptRevealed = !state.promptRevealed;
    const promptEl = $("#screening-prompt-text");
    const revealBtn = $("#screening-reveal-prompt-btn");
    if (state.promptRevealed) {
      promptEl.textContent = item.prompt;
      promptEl.classList.remove("is-masked");
      if (revealBtn) revealBtn.textContent = "Hide prompt text";
    } else {
      promptEl.textContent = "Audio-first prompt hidden — click 'Play prompt audio' to listen.";
      promptEl.classList.add("is-masked");
      if (revealBtn) revealBtn.textContent = "Show prompt text (fallback)";
    }
  }

  async function startRecording() {
    if (state.recorder || state.transcribing) return;
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      $("#screening-voice-status").textContent = "Microphone recording is unavailable in this browser. Type your response instead.";
      return;
    }
    try {
      $("#screening-voice-status").textContent = "Requesting microphone…";
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.stream = stream;
      const opts = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? { mimeType: "audio/webm;codecs=opus" } : {};
      const rec = new MediaRecorder(stream, opts);
      state.recorder = rec;
      state.chunks = [];
      rec.ondataavailable = (ev) => { if (ev.data?.size) state.chunks.push(ev.data); };
      rec.onstop = () => {
        if (state.recorder === rec) state.recorder = null;
        void transcribeChunks();
      };
      rec.start();
      $("#screening-record-btn").disabled = true;
      $("#screening-stop-record-btn").disabled = false;
      const limitMs = Math.min(45000, Math.max(12000, Number(state.activeSession?.current_item?.time_limit_sec || 30) * 1000));
      $("#screening-voice-status").textContent = "Recording… speak clearly at a steady pace.";
      state.recTimer = window.setTimeout(() => stopRecording(false), limitMs);
    } catch (err) {
      stopRecording(true);
      $("#screening-voice-status").textContent = (err.message || "Microphone permission denied.") + " Type your response instead.";
    }
  }

  async function transcribeChunks() {
    const chunks = state.chunks;
    state.chunks = [];
    const blob = new Blob(chunks, { type: chunks[0]?.type || "audio/webm" });
    if (!blob.size) {
      $("#screening-voice-status").textContent = "No audio captured. Type your response instead.";
      return;
    }
    state.transcribing = true;
    $("#screening-record-btn").disabled = true;
    $("#screening-voice-status").textContent = "Transcribing locally…";
    try {
      const res = await fetch("/api/voice/transcribe", {
        method: "POST",
        headers: { "Content-Type": blob.type },
        body: blob,
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(body.detail || "Transcription failed.");
      const text = String(body.text || "").trim();
      if (!text) {
        $("#screening-voice-status").textContent = "No speech recognized. Try again or type your response.";
        return;
      }
      const field = $("#screening-answer");
      field.value = (field.value.trim() ? field.value.trim() + " " : "") + text;
      field.focus();
      $("#screening-voice-status").textContent = "Transcript ready. Review quickly and click Submit.";
    } catch (err) {
      $("#screening-voice-status").textContent = err.message + " Type your response instead.";
    } finally {
      state.transcribing = false;
      if ($("#screening-record-btn")) $("#screening-record-btn").disabled = false;
    }
  }

  async function submitResponse() {
    const sess = state.activeSession;
    const item = sess?.current_item;
    if (!sess || !item) return;
    const text = $("#screening-answer").value.trim();
    if (!text) {
      $("#screening-error").textContent = "Speak or type a response before continuing.";
      return;
    }
    stopAudio();
    stopRecording(true);
    const elapsed = Math.max(1.0, (Date.now() - state.itemStartedAt) / 1000);
    $("#screening-submit-btn").disabled = true;
    try {
      const res = await api("/api/screening/sessions/" + encodeURIComponent(sess.id) + "/respond", {
        method: "POST",
        body: JSON.stringify({
          item_id: item.id,
          answer_text: text,
          elapsed_seconds: Number(elapsed.toFixed(1)),
          replays_used: state.replaysUsed,
        }),
      });
      state.activeSession = res.session;
      if (res.session.status === "completed") {
        cleanupMedia();
        renderReport(res.session);
        showSubpanel("report");
        await loadCatalog();
        setStatus("Voice screening simulation complete");
      } else {
        renderActiveItem();
        const cueBox = $("#screening-last-cue");
        if (cueBox && res.evaluation) {
          const msg = res.evaluation.strengths[0] || res.evaluation.fixes[0] || "Recorded.";
          cueBox.textContent = "Previous (" + res.evaluation.part_label + " · " + (BAND_LABELS[res.evaluation.band] || res.evaluation.band) + "): " + msg;
          cueBox.classList.remove("hidden");
        }
      }
    } catch (err) {
      $("#screening-error").textContent = err.message;
    } finally {
      $("#screening-submit-btn").disabled = false;
    }
  }

  async function finishEarly() {
    const sess = state.activeSession;
    if (!sess) return;
    cleanupMedia();
    try {
      const res = await api("/api/screening/sessions/" + encodeURIComponent(sess.id) + "/finish", { method: "POST" });
      state.activeSession = res.session;
      renderReport(res.session);
      showSubpanel("report");
      await loadCatalog();
      setStatus("Screening finished — debrief ready");
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  function renderReport(session) {
    const report = session.report;
    if (!report) return;
    $("#screening-report-title").textContent = report.title + " · " + (BAND_LABELS[report.readiness_band] || report.readiness_band);
    $("#screening-report-disclaimer").textContent = report.disclaimer;

    const kpiRow = $("#screening-report-kpis");
    kpiRow.replaceChildren();
    [
      [report.answered_count + "/" + report.total_items, "Prompts completed"],
      [report.avg_speaking_wpm + " WPM", "Avg speaking pace"],
      [String(report.total_fillers), "Fillers detected"],
      [Math.round((report.consistent_ratio || 0) * 100) + "%", "Consistent turns"],
    ].forEach(([val, lbl]) => {
      const pill = el("div", null, "screening-kpi-card");
      pill.append(el("strong", val), el("span", lbl, "section-help"));
      kpiRow.append(pill);
    });

    const partsGrid = $("#screening-report-parts");
    partsGrid.replaceChildren();
    for (const part of report.part_summaries || []) {
      const card = el("article", null, "screening-part-card");
      const head = el("div", null, "screening-part-card-head");
      head.append(
        el("strong", part.label),
        el("span", BAND_LABELS[part.band] || part.band, "screening-band-pill is-" + part.band)
      );
      card.append(
        head,
        el("p", part.answered + "/" + part.total + " answered · " + part.avg_wpm + " WPM · " + part.filler_count + " fillers", "section-help")
      );
      if (part.top_strength) card.append(el("p", "✓ " + part.top_strength, "screening-strength-line"));
      if (part.top_fix) card.append(el("p", "→ " + part.top_fix, "section-help"));
      partsGrid.append(card);
    }

    const drillsEl = $("#screening-report-drills");
    drillsEl.replaceChildren(el("strong", "Recommended next drills"));
    const ul = el("ul");
    for (const d of report.next_drills || []) ul.append(el("li", d));
    drillsEl.append(ul);

    const itemsWrap = $("#screening-report-items");
    itemsWrap.replaceChildren();
    for (const resp of session.responses || []) {
      const card = el("article", null, "career-review-card");
      const head = el("div", null, "screening-part-card-head");
      head.append(
        el("span", resp.part_label.toUpperCase(), "meta-label"),
        el("span", BAND_LABELS[resp.band] || resp.band, "screening-band-pill is-" + resp.band)
      );
      card.append(head, el("h4", resp.prompt), el("blockquote", "“" + resp.answer_text + "”", "career-answer-quote"));
      const m = resp.metrics || {};
      const metaBits = [m.word_count + " words", m.wpm + " WPM", m.filler_count + " fillers"];
      if (m.word_fidelity != null) metaBits.push("Fidelity " + Math.round(m.word_fidelity * 100) + "%");
      if (m.beat_coverage != null) metaBits.push("Story beats " + Math.round(m.beat_coverage * 100) + "%");
      card.append(el("p", metaBits.join(" · "), "section-help"));
      for (const s of resp.strengths || []) card.append(el("p", "✓ " + s, "screening-strength-line"));
      for (const fx of resp.fixes || []) card.append(el("p", "→ " + fx, "section-help"));
      if (resp.saveable_drill) {
        const saveBtn = el("button", "Save drill to Memory", "button button-quiet");
        saveBtn.type = "button";
        saveBtn.addEventListener("click", () => {
          document.dispatchEvent(new CustomEvent("prepped:memory-save", {
            detail: {
              item_type: resp.saveable_drill.item_type || "phrase",
              front: resp.saveable_drill.front,
              back: resp.saveable_drill.back,
              source_type: "voice_screening",
              source_id: session.id,
              source_title: session.title,
              source_excerpt: resp.answer_text,
            },
          }));
        });
        card.append(saveBtn);
      }
      itemsWrap.append(card);
    }
  }

  function init() {
    if (!$("#career-screening-stage")) return;
    $("#screening-play-btn")?.addEventListener("click", playPromptAudio);
    $("#screening-reveal-prompt-btn")?.addEventListener("click", toggleRevealPrompt);
    $("#screening-record-btn")?.addEventListener("click", startRecording);
    $("#screening-stop-record-btn")?.addEventListener("click", () => stopRecording(false));
    $("#screening-submit-btn")?.addEventListener("click", submitResponse);
    $("#screening-finish-btn")?.addEventListener("click", finishEarly);
    $("#screening-back-setup-btn")?.addEventListener("click", () => {
      cleanupMedia();
      showSubpanel("setup");
      loadCatalog();
    });
    $("#screening-report-back-btn")?.addEventListener("click", () => {
      showSubpanel("setup");
      loadCatalog();
    });
    window.addEventListener("prepped:career-stage", (ev) => {
      if (ev.detail?.stage === "screening") {
        loadCatalog();
      } else {
        cleanupMedia();
      }
    });
    window.addEventListener("prepped:viewchange", (ev) => {
      if (ev.detail?.view !== "career-view") cleanupMedia();
    });
    window.addEventListener("pagehide", cleanupMedia);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
