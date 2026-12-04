(() => {
  "use strict";
  const $ = (sel, root = document) => root.querySelector(sel);

  const state = {
    subtab: "cheatsheets",
    cheatsheets: [],
    sheetCategory: "All",
    sheetQuery: "",
    starBank: null,
    selectedSlotId: "flagship-project",
    qMapFilter: "all",
    gdJamCatalog: null,
    gdJamSessions: [],
    gdJamMode: "jam",
    timer: null,
    remaining: 0,
    startedAt: 0,
    recorder: null,
    stream: null,
    chunks: [],
    recTimer: null,
    audio: null,
    audioUrl: null,
  };

  const BAND_LABELS = {
    consistent: "Consistent",
    developing: "Developing",
    needs_drill: "Needs Drill",
    ready: "Ready",
    draft: "Draft",
    empty: "Not started",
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
      throw new Error(typeof body.detail === "string" ? body.detail : "Study library request failed.");
    }
    return body;
  }

  function setStatus(msg, isError = false) {
    const box = $("#study-library-status");
    if (!box) return;
    box.textContent = msg;
    box.classList.toggle("error", isError);
  }

  function stopMedia() {
    if (state.timer) { clearInterval(state.timer); state.timer = null; }
    if (state.recTimer) { clearTimeout(state.recTimer); state.recTimer = null; }
    if (state.audio) { state.audio.pause(); state.audio = null; }
    if (state.audioUrl) { URL.revokeObjectURL(state.audioUrl); state.audioUrl = null; }
    if (state.stream) { state.stream.getTracks().forEach((t) => t.stop()); state.stream = null; }
    if (state.recorder) {
      const r = state.recorder;
      state.recorder = null;
      r.onstop = null;
      if (r.state !== "inactive") r.stop();
    }
    if ($("#gdjam-record-btn")) $("#gdjam-record-btn").disabled = false;
    if ($("#gdjam-stop-record-btn")) $("#gdjam-stop-record-btn").disabled = true;
  }

  function setSubtab(tab) {
    state.subtab = tab;
    $("#study-subtab-cheatsheets")?.classList.toggle("hidden", tab !== "cheatsheets");
    $("#study-subtab-star")?.classList.toggle("hidden", tab !== "star");
    $("#study-subtab-gdjam")?.classList.toggle("hidden", tab !== "gdjam");
    for (const btn of document.querySelectorAll("#study-library-subtabs [data-study-subtab]")) {
      const on = btn.dataset.studySubtab === tab;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-selected", String(on));
    }
    if (tab !== "gdjam") stopMedia();
  }

  async function loadAll() {
    try {
      const [sheetsRes, starRes, gdCat, gdSess] = await Promise.all([
        api("/api/study/cheatsheets"),
        api("/api/study/star-bank"),
        api("/api/study/gd-jam/catalog"),
        api("/api/study/gd-jam/sessions"),
      ]);
      state.cheatsheets = sheetsRes.cheatsheets || [];
      state.starBank = starRes;
      state.gdJamCatalog = gdCat;
      state.gdJamSessions = gdSess.sessions || [];
      renderCheatSheets();
      renderStarBank();
      renderGdJamStudio();
      setStatus("Offline Study Library · Cheat Sheets · 8-Story STAR Bank · GD & JAM");
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  // --- 1. 2-Minute Cheat Sheets ---
  function printMarkdownSheet(title, mdText) {
    const win = window.open("", "_blank", "width=860,height=720");
    if (!win || !win.document) {
      window.PreppedToast?.("Popup blocked — use Copy Markdown instead.");
      return;
    }
    const doc = win.document;
    doc.title = String(title || "Prepped Cheat Sheet");
    const style = doc.createElement("style");
    style.textContent = "body{font-family:system-ui,-apple-system,sans-serif;max-width:780px;margin:28px auto;padding:0 18px;line-height:1.55;color:#111;}pre{white-space:pre-wrap;font-family:inherit;font-size:14px;}";
    doc.head?.appendChild(style);
    const pre = doc.createElement("pre");
    pre.textContent = String(mdText || "");
    doc.body?.replaceChildren(pre);
    win.focus();
    win.print();
  }

  function renderCheatSheets() {
    const filterEl = $("#cheatsheet-category-filters");
    const gridEl = $("#cheatsheet-grid");
    if (!filterEl || !gridEl) return;

    const cats = ["All", ...Array.from(new Set(state.cheatsheets.map((s) => s.category)))];
    filterEl.replaceChildren();
    for (const c of cats) {
      const btn = el("button", c, "starter-deck-filter-btn" + (state.sheetCategory === c ? " is-active" : ""));
      btn.type = "button";
      btn.addEventListener("click", () => {
        state.sheetCategory = c;
        renderCheatSheets();
      });
      filterEl.append(btn);
    }

    const q = state.sheetQuery.trim().toLowerCase();
    const visible = state.cheatsheets.filter((s) => {
      if (state.sheetCategory !== "All" && s.category !== state.sheetCategory) return false;
      if (!q) return true;
      return (s.title + " " + s.tagline + " " + s.markdown).toLowerCase().includes(q);
    });

    gridEl.replaceChildren();
    if (!visible.length) {
      gridEl.append(el("p", "No cheat sheets match that filter.", "section-help"));
      return;
    }

    for (const sheet of visible) {
      const card = el("article", null, "cheatsheet-card");
      const head = el("div", null, "screening-part-card-head");
      head.append(
        el("span", sheet.category.toUpperCase() + " · " + sheet.read_time_min + " MIN READ", "chip t"),
        el("span", sheet.sections.length + " blocks · " + sheet.viva_traps.length + " traps", "meta-label")
      );
      card.append(head, el("h4", sheet.title), el("p", sheet.tagline, "section-help"));

      const opener = el("blockquote", "30s Opener: “" + sheet.spoken_opener + "”", "career-model-quote");
      card.append(opener);

      const details = el("details", null, "cheatsheet-body-details");
      details.append(el("summary", "Open full 2-minute one-pager & viva traps"));
      for (const sec of sheet.sections || []) {
        const secWrap = el("div", null, "cheatsheet-section");
        secWrap.append(el("strong", sec.heading));
        const ul = el("ul", null, "career-model-callouts");
        for (const b of sec.bullets || []) ul.append(el("li", b));
        secWrap.append(ul);
        details.append(secWrap);
      }

      if (sheet.viva_traps?.length) {
        const trapsWrap = el("div", null, "cheatsheet-traps");
        trapsWrap.append(el("span", "TOP VIVA TRAPS (1-CLICK SAVE TO FSRS-6 MEMORY)", "meta-label"));
        for (const [trapQ, trapA] of sheet.viva_traps) {
          const row = el("div", null, "cheatsheet-trap-row");
          const copy = el("div");
          copy.append(el("strong", trapQ), el("p", trapA, "section-help"));
          const saveBtn = el("button", "+ Memory", "button button-quiet");
          saveBtn.type = "button";
          saveBtn.addEventListener("click", () => {
            document.dispatchEvent(new CustomEvent("prepped:memory-save", {
              detail: {
                item_type: "concept",
                front: trapQ.slice(0, 240),
                back: trapA,
                source_type: "cheatsheet",
                source_id: sheet.id,
                source_title: sheet.title,
                source_excerpt: trapQ,
              },
            }));
          });
          row.append(copy, saveBtn);
          trapsWrap.append(row);
        }
        details.append(trapsWrap);
      }
      card.append(details);

      const actions = el("div", null, "form-actions");
      const copyBtn = el("button", "Copy Markdown", "button button-secondary");
      copyBtn.type = "button";
      copyBtn.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(sheet.markdown);
          window.PreppedToast?.("Copied " + sheet.title + " Markdown.");
        } catch {
          window.PreppedToast?.("Clipboard unavailable; open Print view instead.");
        }
      });
      const printBtn = el("button", "Print / Save PDF", "button button-quiet");
      printBtn.type = "button";
      printBtn.addEventListener("click", () => printMarkdownSheet(sheet.title, sheet.markdown));
      actions.append(copyBtn, printBtn);
      card.append(actions);

      gridEl.append(card);
    }
  }

  // --- 2. 8-Story STAR Bank Workbook ---
  function renderStarBank() {
    const bank = state.starBank;
    if (!bank) return;
    const sum = bank.summary || {};
    const kpiEl = $("#star-bank-kpis");
    if (kpiEl) {
      kpiEl.replaceChildren();
      [
        [sum.ready_count + "/8", "Stories interview-ready"],
        [sum.covered_questions + "/" + sum.total_mapped_questions, "HR questions covered"],
        [String(sum.draft_count || 0), "Drafts in progress"],
      ].forEach(([val, lbl]) => {
        const box = el("div", null, "screening-kpi-card");
        box.append(el("strong", val), el("span", lbl, "section-help"));
        kpiEl.append(box);
      });
    }

    const slotsEl = $("#star-bank-slots");
    if (slotsEl) {
      slotsEl.replaceChildren();
      for (const story of bank.stories || []) {
        const st = story.diagnostics?.status || "empty";
        const btn = el("button", null, "star-slot-btn" + (state.selectedSlotId === story.slot_id ? " is-active" : ""));
        btn.type = "button";
        btn.dataset.slotId = story.slot_id;
        const head = el("div", null, "screening-part-card-head");
        head.append(
          el("strong", story.label),
          el("span", BAND_LABELS[st] || st, "screening-band-pill is-" + (st === "ready" ? "consistent" : st === "draft" ? "developing" : "skipped"))
        );
        btn.append(head, el("small", story.mapped_question_count + " mapped HR questions · " + (story.saved?.title || story.subtitle), "section-help"));
        btn.addEventListener("click", () => {
          state.selectedSlotId = story.slot_id;
          renderStarBank();
        });
        slotsEl.append(btn);
      }
    }

    const current = (bank.stories || []).find((s) => s.slot_id === state.selectedSlotId) || (bank.stories || [])[0];
    if (current) {
      $("#star-editor-heading").textContent = current.label;
      $("#star-editor-subtitle").textContent = current.subtitle;
      $("#star-field-title").value = current.saved?.title || "";
      $("#star-field-situation").value = current.saved?.situation || "";
      $("#star-field-task").value = current.saved?.task || "";
      $("#star-field-action").value = current.saved?.action || "";
      $("#star-field-result").value = current.saved?.result || "";
      $("#star-field-reflection").value = current.saved?.reflection || "";

      $("#star-prompt-situation").textContent = current.prompts.situation;
      $("#star-prompt-task").textContent = current.prompts.task;
      $("#star-prompt-action").textContent = current.prompts.action;
      $("#star-prompt-result").textContent = current.prompts.result;
      $("#star-prompt-reflection").textContent = current.prompts.reflection;

      const diagEl = $("#star-editor-diagnostics");
      diagEl.replaceChildren();
      const diag = current.diagnostics || {};
      diagEl.append(el("span", "LIVE STORY DIAGNOSTICS · " + (diag.word_count || 0) + " WORDS (~" + (diag.estimated_seconds || 0) + "s)", "meta-label"));
      for (const chk of diag.checks || []) {
        diagEl.append(el("p", (chk.passed ? "✓ " : "○ ") + chk.label + " — " + chk.hint, chk.passed ? "screening-strength-line" : "section-help"));
      }
    }

    // 48-Question Coverage Matrix
    const filterEl = $("#star-qmap-filters");
    const listEl = $("#star-qmap-list");
    if (filterEl && listEl) {
      const readySet = new Set((bank.stories || []).filter((s) => s.diagnostics?.status === "ready").map((s) => s.slot_id));
      const slotLabels = Object.fromEntries((bank.stories || []).map((s) => [s.slot_id, s.label]));
      const opts = [
        ["all", "All 48 questions"],
        ["selected", "Current story (" + (current?.number || 1) + ")"],
        ["uncovered", "Needs story draft"],
      ];
      filterEl.replaceChildren();
      for (const [k, lbl] of opts) {
        const b = el("button", lbl, "starter-deck-filter-btn" + (state.qMapFilter === k ? " is-active" : ""));
        b.type = "button";
        b.addEventListener("click", () => {
          state.qMapFilter = k;
          renderStarBank();
        });
        filterEl.append(b);
      }
      const rows = (bank.question_map || []).filter((q) => {
        if (state.qMapFilter === "selected") return q.primary === state.selectedSlotId || q.backup === state.selectedSlotId;
        if (state.qMapFilter === "uncovered") return !readySet.has(q.primary) && !readySet.has(q.backup);
        return true;
      });
      listEl.replaceChildren();
      for (const q of rows) {
        const covered = readySet.has(q.primary) || readySet.has(q.backup);
        const item = el("div", null, "star-qmap-row");
        const head = el("div", null, "screening-part-card-head");
        head.append(
          el("strong", q.question),
          el("span", covered ? "Covered ✓" : "Draft story", "screening-band-pill " + (covered ? "is-consistent" : "is-needs_drill"))
        );
        item.append(
          head,
          el("p", "Primary: " + (slotLabels[q.primary] || q.primary) + " · Backup: " + (slotLabels[q.backup] || q.backup), "section-help"),
          el("small", "Pivot: " + q.pivot, "section-help")
        );
        listEl.append(item);
      }
    }
  }

  async function saveCurrentStarStory() {
    const slotId = state.selectedSlotId;
    if (!slotId) return;
    const btn = $("#star-save-btn");
    if (btn) btn.disabled = true;
    try {
      const res = await api("/api/study/star-bank/" + encodeURIComponent(slotId), {
        method: "PUT",
        body: JSON.stringify({
          title: $("#star-field-title").value,
          situation: $("#star-field-situation").value,
          task: $("#star-field-task").value,
          action: $("#star-field-action").value,
          result: $("#star-field-result").value,
          reflection: $("#star-field-reflection").value,
        }),
      });
      window.PreppedToast?.("Saved STAR story (" + (BAND_LABELS[res.diagnostics.status] || res.diagnostics.status) + ").");
      state.starBank = await api("/api/study/star-bank");
      renderStarBank();
    } catch (err) {
      setStatus(err.message, true);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function exportStarWorkbook() {
    try {
      const res = await api("/api/study/star-bank/export");
      printMarkdownSheet("My 8-Story STAR Bank Workbook", res.markdown);
    } catch (err) {
      setStatus(err.message, true);
    }
  }

  // --- 3. GD & JAM (Just A Minute) Studio ---
  function renderGdJamStudio() {
    const cat = state.gdJamCatalog;
    if (!cat) return;

    const phrasesEl = $("#gdjam-polite-phrases");
    if (phrasesEl) {
      phrasesEl.replaceChildren();
      for (const p of cat.polite_phrases || []) {
        const chip = el("div", null, "gdjam-phrase-chip");
        chip.append(el("strong", p.move + ": "), document.createTextNode(p.phrase));
        phrasesEl.append(chip);
      }
    }

    const selectEl = $("#gdjam-topic-select");
    if (selectEl) {
      const items = state.gdJamMode === "jam" ? (cat.jam_topics || []) : (cat.gd_drills || []);
      const prev = selectEl.value;
      selectEl.replaceChildren();
      for (const item of items) {
        const opt = document.createElement("option");
        opt.value = item.id;
        opt.textContent = (item.category || item.scenario_tag) + " — " + item.title;
        selectEl.append(opt);
      }
      if (items.some((x) => x.id === prev)) selectEl.value = prev;
      renderSelectedGdJamPrompt();
    }

    const histEl = $("#gdjam-history-list");
    if (histEl) {
      histEl.replaceChildren();
      if (!state.gdJamSessions.length) {
        histEl.append(el("p", "No JAM or GD room drills logged yet.", "section-help"));
      } else {
        for (const s of state.gdJamSessions.slice(0, 6)) {
          const row = el("div", null, "career-history-row");
          const info = el("div", null, "career-history-info");
          info.append(
            el("strong", (s.mode === "jam" ? "JAM 60s · " : "GD Drill · ") + s.topic_title),
            el("p", new Date(s.created_at).toLocaleString() + " · " + (BAND_LABELS[s.band] || s.band) + " · " + (s.evaluation?.metrics?.word_count || 0) + " words", "section-help")
          );
          const del = el("button", "Delete", "button button-quiet button-danger-text");
          del.type = "button";
          del.addEventListener("click", async () => {
            await api("/api/study/gd-jam/sessions/" + encodeURIComponent(s.id), { method: "DELETE" });
            const refreshed = await api("/api/study/gd-jam/sessions");
            state.gdJamSessions = refreshed.sessions || [];
            renderGdJamStudio();
          });
          row.append(info, del);
          histEl.append(row);
        }
      }
    }
  }

  function currentGdJamItem() {
    const cat = state.gdJamCatalog;
    if (!cat) return null;
    const id = $("#gdjam-topic-select")?.value;
    const list = state.gdJamMode === "jam" ? (cat.jam_topics || []) : (cat.gd_drills || []);
    return list.find((x) => x.id === id) || list[0] || null;
  }

  function renderSelectedGdJamPrompt() {
    const item = currentGdJamItem();
    if (!item) return;
    const isJam = state.gdJamMode === "jam";
    $("#gdjam-mode-badge").textContent = isJam ? "JAM · 60 SECONDS SOLO (NO HESITATION · NO REPETITION · NO DEVIATION)" : "GD ROOM DRILL · 35 SECONDS (" + (item.scenario_tag || "HIGH PRESSURE").toUpperCase() + ")";
    $("#gdjam-prompt-title").textContent = item.title;
    const peerBox = $("#gdjam-peer-box");
    const playPeerBtn = $("#gdjam-play-peer-btn");
    if (isJam) {
      peerBox.classList.add("hidden");
      playPeerBtn?.classList.add("hidden");
      $("#gdjam-prompt-cue").textContent = "60s Blueprint: " + item.cue;
      $("#gdjam-timer-badge").textContent = "60s ready";
    } else {
      peerBox.classList.remove("hidden");
      playPeerBtn?.classList.remove("hidden");
      $("#gdjam-peer-speaker").textContent = item.peer_speaker;
      $("#gdjam-peer-line").textContent = "“" + item.peer_line + "”";
      $("#gdjam-prompt-cue").textContent = "Your Goal: " + item.task;
      $("#gdjam-timer-badge").textContent = "35s ready";
    }
  }

  function startGdJamTimer() {
    stopMedia();
    const limit = state.gdJamMode === "jam" ? 60 : 35;
    state.remaining = limit;
    state.startedAt = Date.now();
    const badge = $("#gdjam-timer-badge");
    badge.textContent = limit + "s left";
    state.timer = window.setInterval(() => {
      state.remaining = Math.max(0, state.remaining - 1);
      badge.textContent = state.remaining + "s left";
      if (state.remaining <= 0) {
        clearInterval(state.timer);
        state.timer = null;
        badge.textContent = "Time's up — submit!";
      }
    }, 1000);
  }

  async function playPeerInterruption() {
    const item = currentGdJamItem();
    if (!item || !item.peer_line) return;
    if (state.audio) { state.audio.pause(); state.audio = null; }
    if (state.audioUrl) { URL.revokeObjectURL(state.audioUrl); state.audioUrl = null; }
    try {
      const res = await fetch("/api/voice/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: item.peer_line, speed: Number(window.PreppedPrefs?.ttsSpeed || 1.05) }),
      });
      if (!res.ok) throw new Error("Local TTS unavailable — read the peer cue above.");
      const blob = await res.blob();
      state.audioUrl = URL.createObjectURL(blob);
      state.audio = new Audio(state.audioUrl);
      await state.audio.play();
    } catch (err) {
      $("#gdjam-voice-status").textContent = err.message;
    }
  }

  async function startGdJamRecord() {
    if (state.recorder) return;
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      $("#gdjam-voice-status").textContent = "Microphone unavailable — type your spoken response instead.";
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.stream = stream;
      const opts = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? { mimeType: "audio/webm;codecs=opus" } : {};
      const rec = new MediaRecorder(stream, opts);
      state.recorder = rec;
      state.chunks = [];
      if (!state.startedAt) startGdJamTimer();
      rec.ondataavailable = (ev) => { if (ev.data?.size) state.chunks.push(ev.data); };
      rec.onstop = async () => {
        if (state.recorder === rec) state.recorder = null;
        const blob = new Blob(state.chunks, { type: state.chunks[0]?.type || "audio/webm" });
        state.chunks = [];
        if (!blob.size) return;
        $("#gdjam-voice-status").textContent = "Transcribing…";
        try {
          const resp = await fetch("/api/voice/transcribe", { method: "POST", headers: { "Content-Type": blob.type }, body: blob });
          const data = await resp.json().catch(() => ({}));
          if (resp.ok && data.text) {
            const ta = $("#gdjam-answer");
            ta.value = (ta.value.trim() ? ta.value.trim() + " " : "") + data.text.trim();
            $("#gdjam-voice-status").textContent = "Transcript added. Click Evaluate.";
          } else {
            $("#gdjam-voice-status").textContent = data.detail || "No speech detected.";
          }
        } catch {
          $("#gdjam-voice-status").textContent = "Local STT unavailable — type your response instead.";
        }
      };
      rec.start();
      $("#gdjam-record-btn").disabled = true;
      $("#gdjam-stop-record-btn").disabled = false;
      $("#gdjam-voice-status").textContent = "Recording… speak smoothly.";
      state.recTimer = window.setTimeout(() => {
        if (state.recorder && state.recorder.state !== "inactive") state.recorder.stop();
        if ($("#gdjam-record-btn")) $("#gdjam-record-btn").disabled = false;
        if ($("#gdjam-stop-record-btn")) $("#gdjam-stop-record-btn").disabled = true;
      }, state.gdJamMode === "jam" ? 62000 : 40000);
    } catch {
      $("#gdjam-voice-status").textContent = "Microphone permission denied. Type your response instead.";
    }
  }

  async function evaluateGdJamTurn() {
    const item = currentGdJamItem();
    const text = $("#gdjam-answer").value.trim();
    if (!item || !text) {
      $("#gdjam-voice-status").textContent = "Speak or type your response before evaluating.";
      return;
    }
    const elapsed = state.startedAt ? Math.max(5.0, (Date.now() - state.startedAt) / 1000) : (state.gdJamMode === "jam" ? 55.0 : 32.0);
    stopMedia();
    state.startedAt = 0;
    try {
      const res = await api("/api/study/gd-jam/evaluate", {
        method: "POST",
        body: JSON.stringify({
          mode: state.gdJamMode,
          topic_id: item.id,
          answer_text: text,
          elapsed_seconds: Number(elapsed.toFixed(1)),
        }),
      });
      const ev = res.session.evaluation;
      const out = $("#gdjam-feedback");
      out.classList.remove("hidden");
      out.replaceChildren();
      const head = el("div", null, "screening-part-card-head");
      head.append(
        el("strong", (ev.mode === "jam" ? "JAM 60s Debrief" : "GD Room Drill Debrief") + " · " + ev.metrics.word_count + " words · " + ev.metrics.wpm + " WPM"),
        el("span", BAND_LABELS[ev.band] || ev.band, "screening-band-pill is-" + ev.band)
      );
      out.append(head);
      for (const s of ev.strengths || []) out.append(el("p", "✓ " + s, "screening-strength-line"));
      for (const f of ev.fixes || []) out.append(el("p", "→ " + f, "section-help"));
      if (ev.model_reference) {
        out.append(el("blockquote", "Model phrasing / cue: “" + ev.model_reference + "”", "career-model-quote"));
      }
      const refreshed = await api("/api/study/gd-jam/sessions");
      state.gdJamSessions = refreshed.sessions || [];
      renderGdJamStudio();
    } catch (err) {
      $("#gdjam-voice-status").textContent = err.message;
    }
  }

  function init() {
    if (!$("#career-library-stage")) return;

    $("#study-library-subtabs")?.addEventListener("click", (ev) => {
      const tab = ev.target.closest("[data-study-subtab]");
      if (!tab) return;
      setSubtab(tab.dataset.studySubtab);
    });

    $("#cheatsheet-search-input")?.addEventListener("input", (ev) => {
      state.sheetQuery = ev.target.value || "";
      renderCheatSheets();
    });

    $("#star-save-btn")?.addEventListener("click", saveCurrentStarStory);
    $("#star-export-btn")?.addEventListener("click", exportStarWorkbook);
    $("#star-save-memory-btn")?.addEventListener("click", () => {
      const current = (state.starBank?.stories || []).find((s) => s.slot_id === state.selectedSlotId);
      if (!current) return;
      const summary = [
        $("#star-field-situation").value.trim(),
        $("#star-field-action").value.trim(),
        $("#star-field-result").value.trim(),
      ].filter(Boolean).join(" -> ");
      document.dispatchEvent(new CustomEvent("prepped:memory-save", {
        detail: {
          item_type: "example",
          front: ("[STAR Story] " + current.label + ($("#star-field-title").value.trim() ? ": " + $("#star-field-title").value.trim() : "")).slice(0, 240),
          back: summary || current.subtitle,
          source_type: "star_bank",
          source_id: current.slot_id,
          source_title: "8-Story STAR Bank Workbook",
          source_excerpt: summary,
        },
      }));
    });
    $("#star-clear-btn")?.addEventListener("click", async () => {
      if (!window.confirm("Clear this STAR story slot?")) return;
      await api("/api/study/star-bank/" + encodeURIComponent(state.selectedSlotId), { method: "DELETE" });
      state.starBank = await api("/api/study/star-bank");
      renderStarBank();
    });

    $("#gdjam-mode-select")?.addEventListener("change", (ev) => {
      state.gdJamMode = ev.target.value === "gd_drill" ? "gd_drill" : "jam";
      stopMedia();
      $("#gdjam-feedback")?.classList.add("hidden");
      $("#gdjam-answer").value = "";
      renderGdJamStudio();
    });
    $("#gdjam-topic-select")?.addEventListener("change", () => {
      stopMedia();
      $("#gdjam-feedback")?.classList.add("hidden");
      renderSelectedGdJamPrompt();
    });
    $("#gdjam-start-timer-btn")?.addEventListener("click", startGdJamTimer);
    $("#gdjam-play-peer-btn")?.addEventListener("click", playPeerInterruption);
    $("#gdjam-record-btn")?.addEventListener("click", startGdJamRecord);
    $("#gdjam-stop-record-btn")?.addEventListener("click", () => {
      if (state.recorder && state.recorder.state !== "inactive") state.recorder.stop();
      if ($("#gdjam-record-btn")) $("#gdjam-record-btn").disabled = false;
      if ($("#gdjam-stop-record-btn")) $("#gdjam-stop-record-btn").disabled = true;
    });
    $("#gdjam-evaluate-btn")?.addEventListener("click", evaluateGdJamTurn);
    $("#gdjam-launch-full-gd-btn")?.addEventListener("click", () => {
      window.PreppedCareerStage?.("mock");
      $("#gd-studio-start-btn")?.click();
    });

    window.addEventListener("prepped:career-stage", (ev) => {
      if (ev.detail?.stage === "library") {
        loadAll();
      } else {
        stopMedia();
      }
    });
    window.addEventListener("prepped:viewchange", (ev) => {
      if (ev.detail?.view !== "career-view") stopMedia();
    });
    window.addEventListener("pagehide", stopMedia);
  }

  document.addEventListener("DOMContentLoaded", init);
})();
