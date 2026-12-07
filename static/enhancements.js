/* Prepped Packs A–D Controller */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  async function api(url, options = {}) {
    const res = await fetch(url, {
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    });
    if (res.status === 204) return null;
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(typeof body.detail === "string" ? body.detail : "The request could not be completed.");
    }
    return body;
  }

  /* 1. Pack B3 & B5: Local Preferences */
  const prefs = { ttsSpeed: 1.0, theme: "light", textSize: "normal", ephemeralAudioReplay: true, l1Language: "hi" };
  let prefsVersion = 0;
  window.PreppedPrefs = prefs;

  function applyPreferencesToDocument() {
    const root = document.documentElement;
    let effectiveTheme = prefs.theme;
    if (effectiveTheme === "system") {
      effectiveTheme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }
    root.dataset.theme = effectiveTheme;
    root.dataset.textSize = prefs.textSize;
    const themeLabel = $("#theme-quick-label");
    if (themeLabel) {
      themeLabel.textContent = prefs.theme === "dark" ? "Dark" : prefs.theme === "system" ? "System" : "Light";
    }
    const themeBtn = $("#theme-quick-toggle");
    if (themeBtn) {
      themeBtn.setAttribute("aria-label", "Theme: " + (prefs.theme === "dark" ? "Obsidian Spruce Dark" : prefs.theme === "system" ? "System" : "Atelier Paper Light") + ". Activate to switch.");
    }
    try {
      const reduced = localStorage.getItem("prepped:reduced_motion") === "true";
      const highContrast = localStorage.getItem("prepped:high_contrast") === "true";
      const readingComfort = localStorage.getItem("prepped:reading_comfort") === "true";
      root.dataset.reducedMotion = reduced ? "true" : "false";
      root.dataset.highContrast = highContrast ? "true" : "false";
      root.dataset.readingComfort = readingComfort ? "true" : "false";
      if ($("#pref-reduced-motion")) $("#pref-reduced-motion").checked = reduced;
      if ($("#pref-high-contrast")) $("#pref-high-contrast").checked = highContrast;
      if ($("#pref-reading-comfort")) $("#pref-reading-comfort").checked = readingComfort;
    } catch {}
    if ($("#pref-tts-speed")) $("#pref-tts-speed").value = String(prefs.ttsSpeed);
    if ($("#pref-tts-speed-label")) $("#pref-tts-speed-label").textContent = Number(prefs.ttsSpeed).toFixed(2).replace(/0$/, "") + "×";
    if ($("#pref-theme")) $("#pref-theme").value = prefs.theme;
    if ($("#pref-text-size")) $("#pref-text-size").value = prefs.textSize;
    if ($("#pref-ephemeral-replay")) $("#pref-ephemeral-replay").checked = prefs.ephemeralAudioReplay;
    if ($("#pref-l1-language")) $("#pref-l1-language").value = prefs.l1Language || "hi";
  }

  async function cycleThemePreference() {
    prefsVersion += 1;
    const order = ["light", "dark", "system"];
    const nextTheme = order[(order.indexOf(prefs.theme) + 1) % order.length];
    prefs.theme = nextTheme;
    applyPreferencesToDocument();
    const label = nextTheme === "dark" ? "Obsidian Spruce (Dark)" : nextTheme === "system" ? "System theme" : "Atelier Paper (Light)";
    window.PreppedToast?.("Theme: " + label);
    try {
      await api("/api/preferences", {
        method: "PUT",
        body: JSON.stringify({
          tts_speed: prefs.ttsSpeed,
          theme: prefs.theme,
          text_size: prefs.textSize,
          ephemeral_audio_replay: prefs.ephemeralAudioReplay,
          l1_language: prefs.l1Language || "hi",
        }),
      });
    } catch {}
  }

  $("#theme-quick-toggle")?.addEventListener("click", cycleThemePreference);
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "d") {
      e.preventDefault();
      cycleThemePreference();
    }
  });
  for (const [elId, storageKey] of [
    ["#pref-reduced-motion", "prepped:reduced_motion"],
    ["#pref-high-contrast", "prepped:high_contrast"],
    ["#pref-reading-comfort", "prepped:reading_comfort"],
  ]) {
    $(elId)?.addEventListener("change", (e) => {
      try { localStorage.setItem(storageKey, e.target.checked ? "true" : "false"); } catch {}
      applyPreferencesToDocument();
      if (storageKey === "prepped:reduced_motion") {
        window.dispatchEvent(new CustomEvent("prepped:reduced-motion-change", { detail: { reduced: e.target.checked } }));
      }
    });
  }

  async function loadPreferences() {
    const loadGen = prefsVersion;
    try {
      const data = await api("/api/preferences");
      if (loadGen !== prefsVersion) return;
      const p = data.preferences || {};
      prefs.ttsSpeed = Number(p.tts_speed || 1.0);
      prefs.theme = p.theme || "light";
      prefs.textSize = p.text_size || "normal";
      prefs.ephemeralAudioReplay = p.ephemeral_audio_replay !== false;
      prefs.l1Language = p.l1_language || "hi";
      applyPreferencesToDocument();
      window.dispatchEvent(new CustomEvent("prepped:l1-changed", { detail: { l1Language: prefs.l1Language } }));
    } catch {
      applyPreferencesToDocument();
    }
  }

  $("#pref-tts-speed")?.addEventListener("input", (e) => {
    const val = Number(e.target.value || 1.0);
    if ($("#pref-tts-speed-label")) $("#pref-tts-speed-label").textContent = val.toFixed(2).replace(/0$/, "") + "×";
  });

  $("#preferences-save-btn")?.addEventListener("click", async () => {
    prefsVersion += 1;
    const status = $("#preferences-status");
    const payload = {
      tts_speed: Number($("#pref-tts-speed")?.value || 1.0),
      theme: $("#pref-theme")?.value || "light",
      text_size: $("#pref-text-size")?.value || "normal",
      ephemeral_audio_replay: Boolean($("#pref-ephemeral-replay")?.checked),
      l1_language: $("#pref-l1-language")?.value || "hi",
    };
    try {
      const data = await api("/api/preferences", { method: "PUT", body: JSON.stringify(payload) });
      const p = data.preferences;
      prefs.ttsSpeed = Number(p.tts_speed);
      prefs.theme = p.theme;
      prefs.textSize = p.text_size;
      prefs.ephemeralAudioReplay = p.ephemeral_audio_replay;
      prefs.l1Language = p.l1_language || "hi";
      applyPreferencesToDocument();
      window.dispatchEvent(new CustomEvent("prepped:l1-changed", { detail: { l1Language: prefs.l1Language } }));
      if (!prefs.ephemeralAudioReplay) window.PreppedVoice?.clearEphemeralReplay?.();
      if (status) { status.textContent = "Preferences saved locally"; status.classList.remove("error"); }
      window.PreppedToast?.("Preferences saved on this device.");
    } catch (err) {
      if (status) { status.textContent = err.message; status.classList.add("error"); }
    }
  });

  window.matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", () => {
    if (prefs.theme === "system") applyPreferencesToDocument();
  });

  /* 2. Pack B2: Safe Keyboard Shortcuts */
  $("#shortcuts-open-btn")?.addEventListener("click", (e) => {
    window.PreppedUI?.openModal?.("shortcuts-modal", e.currentTarget);
  });

  let gPrefixUntil = 0;
  function isEditableTarget(el) {
    if (!el) return false;
    const tag = el.tagName;
    return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
  }

  document.addEventListener("keydown", (e) => {
    const anyModalOpen = Boolean($(".modal-backdrop:not(.hidden)"));
    const typing = isEditableTarget(document.activeElement);

    if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !anyModalOpen) {
      if (!$("#practice-view")?.classList.contains("hidden")) { e.preventDefault(); $("#submit-button")?.click(); return; }
      if (!$("#learning-runner")?.classList.contains("hidden") && !$("#learning-view")?.classList.contains("hidden")) { e.preventDefault(); $("#learning-submit")?.click(); return; }
      if (!$("#mock-active-panel")?.classList.contains("hidden") && !$("#career-view")?.classList.contains("hidden")) { e.preventDefault(); $("#mock-submit-answer-btn")?.click(); return; }
    }

    if (e.altKey && !e.ctrlKey && !e.metaKey && e.key.toLowerCase() === "r" && !anyModalOpen) {
      if (!$("#practice-view")?.classList.contains("hidden")) {
        e.preventDefault();
        const stopBtn = $("#stop-recording-button");
        const recBtn = $("#record-button");
        if (stopBtn && !stopBtn.disabled) stopBtn.click();
        else if (recBtn && !recBtn.disabled) recBtn.click();
        return;
      }
    }

    if (typing || anyModalOpen || e.ctrlKey || e.metaKey || e.altKey) return;

    if (e.key === "?") {
      e.preventDefault();
      window.PreppedUI?.openModal?.("shortcuts-modal", $("#shortcuts-open-btn"));
      return;
    }

    const now = Date.now();
    const k = e.key.toLowerCase();
    if (k === "g") { gPrefixUntil = now + 900; return; }
    if (now <= gPrefixUntil) {
      gPrefixUntil = 0;
      const map = { t: "#home-toggle", p: "#practice-toggle", l: "#learning-toggle", c: "#career-toggle", m: "#memory-toggle", r: "#progress-toggle", h: "#history-toggle" };
      if (map[k]) { e.preventDefault(); $(map[k])?.click(); return; }
    }

    if (!$("#memory-view")?.classList.contains("hidden")) {
      if (e.key === " ") {
        const showBtn = Array.from($$("#memory-review button")).find((b) => b.textContent.trim() === "Show answer");
        if (showBtn) { e.preventDefault(); showBtn.click(); return; }
      }
      if (["1", "2", "3", "4"].includes(e.key)) {
        const ratingBtns = $$("#memory-review .memory-ratings button");
        const idx = Number(e.key) - 1;
        if (ratingBtns[idx]) { e.preventDefault(); ratingBtns[idx].click(); }
      }
    }
  });

  /* 3. Pack D: Optional Cloud AI Settings & Consent Modal */
  let aiConfig = null;
  let pendingAiTask = null;
  let aiFormDirty = false;

  function syncAiEndpointVisibility(provider) {
    const showBase = provider === "ollama" || provider === "openai_compatible";
    $("#ai-base-url-row")?.classList.toggle("hidden", !showBase);
    $("#ai-discover-ollama-btn")?.classList.toggle("hidden", provider !== "ollama");
  }

  async function loadAiConfig(force = false) {
    try {
      const data = await api("/api/ai/config");
      aiConfig = data.ai;
      if (!aiFormDirty || force) {
        if ($("#ai-enabled-toggle")) $("#ai-enabled-toggle").checked = Boolean(aiConfig.enabled);
        if ($("#ai-provider-select")) $("#ai-provider-select").value = aiConfig.provider || "none";
        if ($("#ai-model-input")) $("#ai-model-input").value = aiConfig.model || "";
        if ($("#ai-base-url-input")) $("#ai-base-url-input").value = aiConfig.base_url || "";
        if ($("#ai-daily-limit")) $("#ai-daily-limit").value = String(aiConfig.daily_request_limit || 25);
        syncAiEndpointVisibility(aiConfig.provider || "none");
      }
      if ($("#ai-key-status")) {
        const p = aiConfig.provider;
        if (p === "none") $("#ai-key-status").textContent = "Offline mode active. Select Gemini, Groq, Ollama, or OpenAI-Compatible.";
        else if (p === "ollama") $("#ai-key-status").textContent = "Local Ollama requires no API key (runs locally on 127.0.0.1 or college LAN).";
        else if (aiConfig.has_api_key) $("#ai-key-status").textContent = "API key configured (" + aiConfig.key_source + "). Never displayed in frontend.";
        else if (p === "openai_compatible") $("#ai-key-status").textContent = "Optional API key (required for OpenRouter/DeepSeek/Cerebras; blank for local LAN servers).";
        else $("#ai-key-status").textContent = "No API key found for " + p + ". Paste one above or set environment variable.";
      }
      if ($("#ai-config-status")) {
        $("#ai-config-status").textContent = aiConfig.enabled && aiConfig.provider !== "none"
          ? (aiConfig.is_local_only ? "Local Ollama ready (" : "Optional AI ready (") + aiConfig.provider + " · " + aiConfig.requests_today + "/" + aiConfig.daily_request_limit + " today)"
          : "Offline mode active";
      }
    } catch {}
  }

  $("#ai-enabled-toggle")?.addEventListener("change", () => { aiFormDirty = true; });
  $("#ai-model-input")?.addEventListener("input", () => { aiFormDirty = true; });
  $("#ai-base-url-input")?.addEventListener("input", () => { aiFormDirty = true; });
  $("#ai-provider-select")?.addEventListener("change", () => {
    aiFormDirty = true;
    const provider = $("#ai-provider-select").value;
    syncAiEndpointVisibility(provider);
    const provInfo = aiConfig?.providers?.[provider] || {};
    if ($("#ai-model-input") && provInfo.default_model) $("#ai-model-input").value = provInfo.default_model;
    if ($("#ai-base-url-input") && provInfo.default_base_url) $("#ai-base-url-input").value = provInfo.default_base_url;
  });

  $("#ai-discover-ollama-btn")?.addEventListener("click", async () => {
    const status = $("#ai-ollama-status");
    const urlVal = ($("#ai-base-url-input")?.value || "").trim();
    if (status) status.textContent = "Checking Ollama endpoint…";
    try {
      const data = await api("/api/ai/ollama/models" + (urlVal ? "?base_url=" + encodeURIComponent(urlVal) : ""));
      if (data.reachable && Array.isArray(data.models) && data.models.length) {
        const names = data.models.map((m) => m.name);
        if ($("#ai-model-input") && !names.includes($("#ai-model-input").value)) {
          $("#ai-model-input").value = names[0];
        }
        if (status) status.textContent = "Detected Ollama models: " + names.slice(0, 5).join(", ");
      } else if (status) {
        status.textContent = data.note || "Ollama not detected on that URL.";
      }
    } catch (err) {
      if (status) status.textContent = err.message || "Could not probe Ollama endpoint.";
    }
  });

  $("#ai-save-config-btn")?.addEventListener("click", async () => {
    const status = $("#ai-config-status");
    try {
      const payload = {
        enabled: Boolean($("#ai-enabled-toggle")?.checked),
        provider: $("#ai-provider-select")?.value || "none",
        model: ($("#ai-model-input")?.value || "").trim(),
        base_url: ($("#ai-base-url-input")?.value || "").trim(),
        consent_acknowledged: true,
        daily_request_limit: Number($("#ai-daily-limit")?.value || 25),
      };
      await api("/api/ai/config", { method: "PUT", body: JSON.stringify(payload) });
      aiFormDirty = false;
      await loadAiConfig(true);
      window.PreppedToast?.("AI provider settings saved locally.");
    } catch (err) {
      if (status) { status.textContent = err.message; status.classList.add("error"); }
    }
  });

  $("#ai-save-key-btn")?.addEventListener("click", async () => {
    const provider = $("#ai-provider-select")?.value || "none";
    const keyInput = $("#ai-api-key-input");
    const status = $("#ai-key-status");
    if (!["gemini", "groq", "openai_compatible"].includes(provider)) {
      if (status) status.textContent = "Choose Gemini, Groq, or OpenAI-Compatible before saving an API key.";
      return;
    }
    try {
      const keyVal = keyInput?.value || "";
      await api("/api/ai/key", { method: "POST", body: JSON.stringify({ provider, api_key: keyVal }) });
      if (keyInput) keyInput.value = "";
      await loadAiConfig();
      window.PreppedToast?.(keyVal.trim() ? "API key stored privately on this device (0600)." : "Saved API key cleared.");
    } catch (err) {
      if (status) status.textContent = err.message;
    }
  });

  $("#ai-test-btn")?.addEventListener("click", async () => {
    const status = $("#ai-config-status");
    if (status) { status.textContent = "Testing connection…"; status.classList.remove("error"); }
    try {
      const res = await api("/api/ai/test", { method: "POST" });
      if (status) status.textContent = "Verified: " + res.provider + " (" + res.model + ")";
    } catch (err) {
      if (status) { status.textContent = err.message; status.classList.add("error"); }
    }
  });

  function renderStructuredAiOutput(outputEl, res) {
    outputEl.replaceChildren();
    const header = document.createElement("div");
    header.className = "ai-structured-header";
    const title = document.createElement("strong");
    title.textContent = `Cloud AI (${res.provider} · ${res.model})` + (res.cached ? " · Cached locally" : "");
    header.append(title);
    outputEl.append(header);

    const s = res.structured;
    if (!s || typeof s !== "object" || res.task === "generate_questions") {
      const body = document.createElement("p");
      body.className = "ai-plain-text";
      body.textContent = res.response || "";
      const note = document.createElement("small");
      note.className = "section-help";
      note.textContent = res.note || "";
      outputEl.append(body, note);
      return;
    }

    const addBullets = (heading, items) => {
      if (!Array.isArray(items) || !items.length) return;
      const box = document.createElement("div");
      box.className = "ai-structured-section";
      const h = document.createElement("strong");
      h.textContent = heading;
      const ul = document.createElement("ul");
      for (const item of items) {
        const li = document.createElement("li");
        li.textContent = String(item);
        ul.append(li);
      }
      box.append(h, ul);
      outputEl.append(box);
    };

    addBullets("Strengths", s.strengths);
    addBullets("What to clarify", s.clarifications);

    if (Array.isArray(s.rewrites) && s.rewrites.length) {
      const rwSection = document.createElement("div");
      rwSection.className = "ai-structured-section";
      const h = document.createElement("strong");
      h.textContent = "Clearer spoken rewrites";
      rwSection.append(h);
      for (const rw of s.rewrites) {
        const card = document.createElement("div");
        card.className = "ai-rewrite-item";
        if (rw.original) {
          const orig = document.createElement("small");
          orig.className = "section-help";
          orig.textContent = "Original: " + rw.original;
          card.append(orig);
        }
        const clearer = document.createElement("p");
        clearer.textContent = rw.clearer;
        card.append(clearer);
        if (rw.why) {
          const why = document.createElement("small");
          why.className = "section-help";
          why.textContent = "Why: " + rw.why;
          card.append(why);
        }
        const saveBtn = document.createElement("button");
        saveBtn.type = "button";
        saveBtn.className = "button button-quiet inline-save-btn";
        saveBtn.textContent = "+ Save rewrite to Memory";
        saveBtn.addEventListener("click", async () => {
          saveBtn.disabled = true;
          try {
            const resp = await fetch("/api/memory/items", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                item_type: "phrase",
                front: String(rw.clearer || "").slice(0, 220),
                back: [rw.why, rw.original ? "Replaces: " + rw.original : ""].filter(Boolean).join(" · ").slice(0, 1800) || "Clearer interview phrasing.",
                source_type: "practice",
                source_title: "Cloud AI rewrite",
              }),
            });
            if (resp.ok) {
              saveBtn.textContent = "Saved to Memory ✓";
              window.PreppedToast?.("Saved rewrite to Memory.");
            } else if (resp.status === 409) {
              saveBtn.textContent = "Already in Memory";
            } else {
              throw new Error("Save failed");
            }
          } catch {
            saveBtn.disabled = false;
            window.PreppedToast?.("Could not save rewrite right now.");
          }
        });
        card.append(saveBtn);
        rwSection.append(card);
      }
      outputEl.append(rwSection);
    }

    if (s.followup_question) {
      const fBox = document.createElement("div");
      fBox.className = "ai-structured-section";
      const fh = document.createElement("strong");
      fh.textContent = "Likely follow-up question";
      const fp = document.createElement("p");
      fp.textContent = s.followup_question;
      fBox.append(fh, fp);
      outputEl.append(fBox);
    }

    const note = document.createElement("small");
    note.className = "section-help";
    note.textContent = res.note || "";
    outputEl.append(note);
  }

  async function openAiConsentModal({ task, content, context, outputEl, onSuccess }) {
    if (!aiConfig || !aiConfig.enabled || aiConfig.provider === "none") {
      window.PreppedToast?.("Optional Cloud AI is off. Enable it in Profile to use cloud coaching.");
      return;
    }
    pendingAiTask = { task, context, outputEl, onSuccess };
    const providerLabel = aiConfig.provider === "gemini" ? "Google Gemini" : "Groq";
    if ($("#ai-consent-provider-label")) {
      $("#ai-consent-provider-label").textContent = "Destination: " + providerLabel + " (" + (aiConfig.model || "default") + ")";
    }
    const rawPreview = String(content || "").slice(0, 6000);
    let previewText = rawPreview;
    let redactionMsg = "Automatic local PII check ran before preview. Review or edit freely before sending.";
    try {
      const scrubbed = await api("/api/ai/redact", {
        method: "POST",
        body: JSON.stringify({ text: rawPreview }),
      });
      if (scrubbed && typeof scrubbed.redacted_text === "string") {
        previewText = scrubbed.redacted_text;
        if (scrubbed.total_redacted > 0) {
          const summary = (scrubbed.redactions || []).map((r) => `${r.count} ${r.kind}`).join(", ");
          redactionMsg = `Auto-redacted locally before preview (${summary}). Inspect and edit freely below.`;
        } else {
          redactionMsg = "Local PII check found no emails, phone numbers, URLs, roll numbers, or profile name.";
        }
      }
    } catch {
      redactionMsg = "Review and redact any personal details below before sending.";
    }
    if ($("#ai-consent-redaction-note")) $("#ai-consent-redaction-note").textContent = redactionMsg;
    if ($("#ai-consent-preview")) $("#ai-consent-preview").value = previewText;
    if ($("#ai-consent-checkbox")) $("#ai-consent-checkbox").checked = false;
    if ($("#ai-consent-error")) $("#ai-consent-error").textContent = "";
    window.PreppedUI?.openModal?.("ai-consent-modal");
  }
  window.PreppedRequestAiConsent = openAiConsentModal;

  $("#ai-consent-send-btn")?.addEventListener("click", async () => {
    const err = $("#ai-consent-error");
    if (!$("#ai-consent-checkbox")?.checked) {
      if (err) err.textContent = "Tick the consent box before sending text outside this device.";
      return;
    }
    const text = ($("#ai-consent-preview")?.value || "").trim();
    if (text.length < 5) {
      if (err) err.textContent = "Enter at least 5 characters to send.";
      return;
    }
    const btn = $("#ai-consent-send-btn");
    if (btn) { btn.disabled = true; btn.textContent = "Requesting…"; }
    if (err) err.textContent = "";
    try {
      const res = await api("/api/ai/assist", {
        method: "POST",
        body: JSON.stringify({
          task: pendingAiTask.task,
          content: text,
          context: pendingAiTask.context || "",
          consent_confirmed: true,
        }),
      });
      window.PreppedUI?.closeModal?.("ai-consent-modal");
      if (pendingAiTask.outputEl) {
        renderStructuredAiOutput(pendingAiTask.outputEl, res);
        pendingAiTask.outputEl.classList.remove("hidden");
      }
      if (typeof pendingAiTask.onSuccess === "function") pendingAiTask.onSuccess(res);
      await loadAiConfig();
    } catch (error) {
      if (err) err.textContent = error.message;
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = "Send with consent"; }
    }
  });

  $("#feedback-ai-assist")?.addEventListener("click", () => {
    const fb = window.PreppedApp?.getActiveFeedback?.();
    if (!fb) return;
    const combined = (fb.question_feedback || [])
      .filter((q) => (q.answer_text || "").trim())
      .map((q) => `Q: ${q.prompt}\nA: ${q.answer_text}`)
      .join("\n\n");
    if (!combined) { window.PreppedToast?.("Submit at least one non-empty answer first."); return; }
    openAiConsentModal({
      task: "transcript_feedback",
      content: combined,
      context: "Project explanation practice · Attempt " + fb.attempt_number,
      outputEl: $("#feedback-ai-output"),
    });
  });

  /* 4. Pack C: Project Studio, Resume Prep, Timed Mock, Debrief & Warm-up */
  let savedProjects = [];
  let extractedResumeQuestions = [];
  let activeMock = null;
  let mockTimerId = null;
  let mockStartedAt = 0;
  let mockRecorder = null;
  let mockStream = null;
  let mockChunks = [];
  let mockRecStart = 0;
  let mockLastSpeakingSec = null;
  let lastDebrief = null;

  function formatMmSs(totalSec) {
    const safe = Math.max(0, Math.floor(totalSec));
    return String(Math.floor(safe / 60)).padStart(2, "0") + ":" + String(safe % 60).padStart(2, "0");
  }

  function stopMockTimer() {
    if (mockTimerId) { window.clearInterval(mockTimerId); mockTimerId = null; }
  }

  function stopMockRecording(discard = true) {
    if (mockRecorder && mockRecorder.state !== "inactive") {
      if (discard) mockChunks = [];
      try { mockRecorder.stop(); } catch {}
    }
    if (mockStream) {
      for (const track of mockStream.getTracks()) track.stop();
      mockStream = null;
    }
    mockRecorder = null;
    if ($("#mock-record-btn")) $("#mock-record-btn").disabled = false;
    if ($("#mock-stop-record-btn")) $("#mock-stop-record-btn").disabled = true;
  }

  async function loadProjects() {
    const list = $("#project-studio-list");
    if (!list) return;
    try {
      const data = await api("/api/career/projects");
      savedProjects = data.projects || [];
      list.replaceChildren();
      if (!savedProjects.length) {
        const empty = document.createElement("p");
        empty.className = "section-help";
        empty.textContent = "No projects saved yet. Fill in the framework on the left to build your first personal project studio.";
        list.append(empty);
        return;
      }
      for (const proj of savedProjects) {
        const card = document.createElement("article");
        card.className = "career-project-item";
        const title = document.createElement("strong");
        title.textContent = proj.title;
        const meta = document.createElement("p");
        meta.className = "section-help";
        meta.textContent = [proj.personal_role, proj.tech_stack].filter(Boolean).join(" · ") || "Saved locally";
        const actions = document.createElement("div");
        actions.className = "career-project-actions";
        const practiceBtn = document.createElement("button");
        practiceBtn.type = "button";
        practiceBtn.className = "button button-primary";
        practiceBtn.textContent = "Practise project →";
        practiceBtn.addEventListener("click", () => startMockSession({ mode: "project_studio", project_id: proj.id, time_limit_seconds: 600 }));
        const editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className = "button button-secondary";
        editBtn.textContent = "Edit";
        editBtn.addEventListener("click", () => {
          $("#proj-edit-id").value = proj.id;
          $("#proj-title").value = proj.title || "";
          $("#proj-role").value = proj.personal_role || "";
          $("#proj-stack").value = proj.tech_stack || "";
          $("#proj-problem").value = proj.problem || "";
          $("#proj-approach").value = proj.approach || "";
          $("#proj-implementation").value = proj.implementation || "";
          $("#proj-decisions").value = proj.decisions_tradeoffs || "";
          $("#proj-outcome").value = proj.outcome || "";
          $("#proj-learning").value = proj.learning || "";
          $("#proj-title").focus();
        });
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "button button-quiet";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          if (!window.confirm("Delete this project studio from this device?")) return;
          await api("/api/career/projects/" + encodeURIComponent(proj.id), { method: "DELETE" });
          await loadProjects();
        });
        actions.append(practiceBtn, editBtn, delBtn);
        card.append(title, meta, actions);
        list.append(card);
      }
    } catch (err) {
      list.textContent = err.message;
    }
  }

  $("#proj-reset-btn")?.addEventListener("click", () => {
    $("#project-studio-form")?.reset();
    if ($("#proj-edit-id")) $("#proj-edit-id").value = "";
  });

  $("#project-studio-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const status = $("#proj-status");
    const editId = ($("#proj-edit-id")?.value || "").trim();
    const payload = {
      title: $("#proj-title").value,
      personal_role: $("#proj-role").value,
      tech_stack: $("#proj-stack").value,
      problem: $("#proj-problem").value,
      approach: $("#proj-approach").value,
      implementation: $("#proj-implementation").value,
      decisions_tradeoffs: $("#proj-decisions").value,
      outcome: $("#proj-outcome").value,
      learning: $("#proj-learning").value,
      source_kind: "project",
    };
    try {
      if (editId) await api("/api/career/projects/" + encodeURIComponent(editId), { method: "PUT", body: JSON.stringify(payload) });
      else await api("/api/career/projects", { method: "POST", body: JSON.stringify(payload) });
      $("#project-studio-form").reset();
      if ($("#proj-edit-id")) $("#proj-edit-id").value = "";
      if (status) { status.textContent = "Project saved locally with tailored interview prompts."; status.classList.remove("error"); }
      await loadProjects();
    } catch (err) {
      if (status) { status.textContent = err.message; status.classList.add("error"); }
    }
  });

  $("#resume-file-input")?.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    const status = $("#resume-status");
    if (!file) return;
    const isPdf = /\.pdf$/i.test(file.name) || file.type === "application/pdf";
    const isText = /\.(txt|md)$/i.test(file.name);
    if (!isPdf && !isText) {
      if (status) { status.textContent = "Supported formats: .pdf (≤ 2 MB), .txt, or .md."; status.classList.add("error"); }
      e.target.value = "";
      return;
    }
    const maxBytes = isPdf ? 2 * 1024 * 1024 : 100 * 1024;
    if (file.size > maxBytes) {
      if (status) { status.textContent = isPdf ? "PDF exceeds the 2 MB local limit." : "Text file exceeds the 100 KB limit."; status.classList.add("error"); }
      e.target.value = "";
      return;
    }
    try {
      if (isPdf) {
        if (status) { status.textContent = "Extracting PDF text locally in memory…"; status.classList.remove("error"); }
        const resp = await fetch("/api/career/resume/extract-pdf", {
          method: "POST",
          headers: { "Content-Type": "application/pdf" },
          body: file,
        });
        const body = await resp.json().catch(() => ({}));
        if (!resp.ok) throw new Error(body.detail || "Could not extract text from PDF.");
        $("#resume-text-input").value = String(body.text || "").slice(0, 50000);
        if (status) { status.textContent = "Extracted text from " + file.name + " in memory (file not saved). Click Extract topics & questions."; status.classList.remove("error"); }
      } else {
        const text = await file.text();
        $("#resume-text-input").value = text.slice(0, 50000);
        if (status) { status.textContent = "Loaded " + file.name + " locally. Click Extract topics & questions."; status.classList.remove("error"); }
      }
    } catch (err) {
      if (status) { status.textContent = err.message || "Could not read the selected file."; status.classList.add("error"); }
    }
  });

  $("#resume-prep-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const status = $("#resume-status");
    try {
      const res = await api("/api/career/resume/parse", {
        method: "POST",
        body: JSON.stringify({
          resume_text: $("#resume-text-input").value,
          job_description: ($("#resume-jd-input")?.value || "").trim(),
          save_as_project: Boolean($("#resume-save-project")?.checked),
        }),
      });
      extractedResumeQuestions = res.questions || [];
      const chips = $("#resume-skills-chips");
      if (chips) {
        chips.replaceChildren();
        for (const skill of res.detected_skills || []) {
          const sp = document.createElement("span");
          sp.className = "chip t";
          sp.textContent = skill;
          chips.append(sp);
        }
      }
      const gapBox = $("#resume-jd-gap-box");
      if (gapBox) {
        gapBox.replaceChildren();
        const matched = res.jd_matched_skills || [];
        const gaps = res.jd_gap_skills || [];
        if (matched.length || gaps.length) {
          gapBox.classList.remove("hidden");
          if (matched.length) {
            const mP = document.createElement("p");
            mP.className = "section-help";
            mP.textContent = "Matched with JD: " + matched.join(", ");
            gapBox.append(mP);
          }
          if (gaps.length) {
            const gP = document.createElement("p");
            gP.className = "section-help";
            gP.textContent = "JD skills to bridge honestly: " + gaps.join(", ");
            gapBox.append(gP);
          }
        } else {
          gapBox.classList.add("hidden");
        }
      }
      const qList = $("#resume-questions-list");
      if (qList) {
        qList.replaceChildren();
        for (const q of extractedResumeQuestions) {
          const item = document.createElement("article");
          item.className = "career-project-item";
          const topic = document.createElement("span"); topic.className = "chip"; topic.textContent = q.topic;
          const p = document.createElement("strong"); p.textContent = q.prompt;
          const tip = document.createElement("small"); tip.className = "section-help"; tip.textContent = q.tip;
          item.append(topic, p, tip);
          qList.append(item);
        }
      }
      $("#resume-start-mock-btn")?.classList.toggle("hidden", !extractedResumeQuestions.length);
      $("#resume-ai-questions-btn")?.classList.toggle("hidden", !extractedResumeQuestions.length);
      if (status) { status.textContent = res.note; status.classList.remove("error"); }
      if (res.saved_project) await loadProjects();
    } catch (err) {
      if (status) { status.textContent = err.message; status.classList.add("error"); }
    }
  });

  $("#resume-start-mock-btn")?.addEventListener("click", () => {
    if (!extractedResumeQuestions.length) return;
    startMockSession({ mode: "resume_prep", title: "Resume Practice Round", custom_questions: extractedResumeQuestions, time_limit_seconds: 600 });
  });

  $("#resume-ai-questions-btn")?.addEventListener("click", () => {
    const content = ($("#resume-text-input")?.value || "").trim();
    if (!content) return;
    openAiConsentModal({
      task: "generate_questions",
      content,
      context: "Tailored placement interview questions",
      onSuccess: (res) => {
        const structuredQs = res.structured?.questions;
        if (Array.isArray(structuredQs) && structuredQs.length) {
          extractedResumeQuestions = structuredQs.slice(0, 5).map((q, idx) => ({
            id: "ai_resume_" + (idx + 1),
            topic: q.topic || "AI-assisted prompt",
            prompt: q.prompt,
            tip: q.tip || "Answer with one real example from your work.",
          }));
          window.PreppedToast?.("Updated practice prompts with structured Cloud AI suggestions.");
        } else {
          const lines = String(res.response || "").split("\n").map((l) => l.replace(/^\s*\d+[\).\-\s]+/, "").trim()).filter((l) => l.length > 12);
          if (lines.length) {
            extractedResumeQuestions = lines.slice(0, 5).map((prompt, idx) => ({
              id: "ai_resume_" + (idx + 1), topic: "AI-assisted prompt", prompt, tip: "Answer with one real example from your work.",
            }));
            window.PreppedToast?.("Updated practice prompts with Cloud AI suggestions.");
          }
        }
      },
    });
  });

  function showMockPanel(which) {
    $("#mock-setup-panel")?.classList.toggle("hidden", which !== "setup");
    $("#mock-active-panel")?.classList.toggle("hidden", which !== "active");
    $("#mock-debrief-panel")?.classList.toggle("hidden", which !== "debrief");
    $("#career-view")?.classList.toggle("career-mock-active", which === "active");
  }

  async function loadMockHistory() {
    const target = $("#mock-history-list");
    if (!target) return;
    try {
      const data = await api("/api/career/mocks");
      const mocks = data.mocks || [];
      target.replaceChildren();
      if (!mocks.length) {
        const p = document.createElement("p");
        p.className = "section-help";
        p.textContent = "No timed mocks or warm-ups yet.";
        target.append(p);
        return;
      }
      for (const m of mocks.slice(0, 8)) {
        const row = document.createElement("div");
        row.className = "career-project-item";
        const strong = document.createElement("strong");
        strong.textContent = m.title + " (" + m.answered_count + "/" + m.question_count + " answered)";
        const meta = document.createElement("p");
        meta.className = "section-help";
        meta.textContent = m.status.replace("_", " ") + " · " + formatMmSs(m.elapsed_seconds) + " used · " + new Date(m.created_at).toLocaleString();
        const actions = document.createElement("div");
        actions.className = "career-project-actions";
        const openBtn = document.createElement("button");
        openBtn.type = "button";
        openBtn.className = "button button-secondary";
        openBtn.textContent = m.status === "completed" ? "View debrief" : "Resume";
        openBtn.addEventListener("click", async () => {
          if (m.status === "completed") {
            const d = await api("/api/career/mocks/" + encodeURIComponent(m.id) + "/debrief");
            renderMockDebrief(d.debrief);
          } else {
            activeMock = m;
            renderActiveMock();
          }
        });
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "button button-quiet";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          await api("/api/career/mocks/" + encodeURIComponent(m.id), { method: "DELETE" });
          await loadMockHistory();
        });
        actions.append(openBtn, delBtn);
        row.append(strong, meta, actions);
        target.append(row);
      }
    } catch {}
  }

  function renderActiveMock() {
    if (!activeMock || !activeMock.current_question) return;
    stopMockTimer();
    stopMockRecording(true);
    mockLastSpeakingSec = null;
    showMockPanel("active");
    const q = activeMock.current_question;
    const qNum = activeMock.answered_count + 1;
    $("#mock-active-title").textContent = activeMock.title;
    $("#mock-active-progress").textContent = `Question ${qNum} of ${activeMock.question_count}`;
    $("#mock-question-topic").textContent = (q.topic || "PROMPT").toUpperCase();
    $("#mock-question-prompt").textContent = q.prompt;
    $("#mock-question-tip").textContent = q.tip || "";
    const peerBox = $("#mock-peer-turns");
    if (peerBox) {
      peerBox.replaceChildren();
      const peers = Array.isArray(q.peer_turns) ? q.peer_turns : [];
      if (peers.length) {
        peerBox.classList.remove("hidden");
        const heading = document.createElement("strong");
        heading.textContent = "Simulated GD peer arguments";
        peerBox.append(heading);
        for (const turn of peers) {
          const item = document.createElement("div");
          item.className = "gd-peer-turn-item";
          const spk = document.createElement("span");
          spk.className = "chip";
          spk.textContent = turn.speaker || "Peer";
          const txt = document.createElement("p");
          txt.textContent = turn.text || "";
          const playPeer = document.createElement("button");
          playPeer.type = "button";
          playPeer.className = "button button-quiet inline-save-btn";
          playPeer.textContent = "▶ Play peer voice";
          playPeer.addEventListener("click", async () => {
            try {
              const spd = Number(turn.speed || prefs.ttsSpeed || 1.0);
              const r = await fetch("/api/voice/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: turn.text, speed: Math.max(0.7, Math.min(1.5, spd)) }) });
              if (!r.ok) throw new Error("Local TTS unavailable.");
              const blob = await r.blob();
              const url = URL.createObjectURL(blob);
              const audio = new Audio(url);
              audio.onended = () => URL.revokeObjectURL(url);
              await audio.play();
            } catch {
              window.PreppedToast?.("Read peer argument on screen (local TTS unavailable).");
            }
          });
          item.append(spk, txt, playPeer);
          peerBox.append(item);
        }
      } else {
        peerBox.classList.add("hidden");
      }
    }
    const qId = String(q.id || "");
    const mode = String(activeMock.mode || "");
    const isDsa = mode === "dsa_think_aloud" || qId.startsWith("dsa_");
    const isSd = mode === "system_design" || qId.startsWith("sd_");
    const isGd = mode === "gd_studio" || qId.startsWith("gd_");
    $("#mock-dsa-scratchpad")?.classList.toggle("hidden", !isDsa);
    $("#mock-sd-notes")?.classList.toggle("hidden", !isSd);
    const gdEntryBar = $("#mock-gd-entry-bar");
    if (gdEntryBar) {
      gdEntryBar.classList.toggle("hidden", !isGd);
      resetGdEntryTimer();
    }
    $("#mock-answer-input").value = "";
    $("#mock-error").textContent = "";
    $("#mock-submit-answer-btn").textContent = qNum >= activeMock.question_count ? "Finish & view debrief →" : "Next question →";

    const personaBadge = $("#mock-persona-badge");
    if (personaBadge) {
      if (q.persona_label && q.persona && q.persona !== "standard") {
        personaBadge.textContent = q.persona_label;
        personaBadge.classList.remove("hidden");
      } else {
        personaBadge.classList.add("hidden");
      }
    }
    const pressureBanner = $("#mock-pressure-banner");
    const pressureText = $("#mock-pressure-text");
    if (pressureBanner) pressureBanner.classList.add("hidden");
    const interruptBanner = $("#mock-interruption-banner");
    if (interruptBanner) interruptBanner.classList.add("hidden");
    $("#mock-stateful-box")?.classList.add("hidden");
    const honestyOut = $("#mock-honesty-readout");
    if (honestyOut) { honestyOut.textContent = ""; honestyOut.classList.add("hidden"); }

    const turnStartedAt = Date.now();
    const cutoffSec = Number(q.cutoff_seconds || 90);
    let interruptedThisTurn = false;
    mockStartedAt = Date.now() - (activeMock.elapsed_seconds || 0) * 1000;
    const updateClock = () => {
      const elapsed = Math.floor((Date.now() - mockStartedAt) / 1000);
      const turnElapsed = Math.floor((Date.now() - turnStartedAt) / 1000);
      const clock = $("#mock-timer-clock");
      if (!clock) return;
      if (activeMock.time_limit_seconds) {
        const rem = Math.max(0, activeMock.time_limit_seconds - elapsed);
        clock.textContent = formatMmSs(rem) + " left";
      } else {
        clock.textContent = formatMmSs(elapsed) + " elapsed";
      }
      if (pressureBanner && turnElapsed >= cutoffSec) {
        if (pressureText) {
          pressureText.textContent = `Passed ${cutoffSec}s on this turn — wrap up your concrete outcome in 15 seconds.`;
        }
        pressureBanner.classList.remove("hidden");
      }
      const persona = q.persona || "standard";
      const interruptEnabled = Boolean($("#mock-interruption-toggle")?.checked);
      const intThreshold = persona === "impatient_panelist" ? 45 : 60;
      if (interruptEnabled && !interruptedThisTurn && (persona === "impatient_panelist" || persona === "skeptical_senior") && turnElapsed >= intThreshold) {
        interruptedThisTurn = true;
        triggerMockInterruptionCheck(turnElapsed, persona, true);
      }
    };
    updateClock();
    mockTimerId = window.setInterval(updateClock, 1000);
    $("#mock-answer-input").focus();
  }

  function renderMockDebrief(debrief) {
    lastDebrief = debrief;
    stopMockTimer();
    stopMockRecording(true);
    showMockPanel("debrief");
    $("#mock-debrief-title").textContent = debrief.title;
    $("#mock-debrief-disclaimer").textContent = debrief.disclaimer;
    const aiOut = $("#mock-debrief-ai-output");
    if (aiOut) { aiOut.textContent = ""; aiOut.classList.add("hidden"); }

    const metrics = $("#mock-debrief-metrics");
    metrics.replaceChildren();
    const d = debrief.delivery_summary || {};
    for (const [val, lbl] of [
      [debrief.responses_completed + " / " + debrief.total_questions, "Completed responses"],
      [formatMmSs(debrief.elapsed_seconds), "Time used"],
      [d.total_words ?? 0, "Total words"],
      [d.average_wpm != null ? d.average_wpm + " WPM" : "Typed", d.pace_label || "Pace"],
      [d.total_fillers ?? 0, "Detected fillers"],
      ...(debrief.peer_rubric_summary && Object.keys(debrief.peer_rubric_summary).length
        ? [[
            (Object.values(debrief.peer_rubric_summary).reduce((a, b) => a + b, 0) / Object.values(debrief.peer_rubric_summary).length).toFixed(1) + " / 5",
            "Peer rubric avg",
          ]]
        : []),
    ]) {
      const card = document.createElement("div");
      card.className = "delivery-metric-card";
      const s = document.createElement("strong"); s.textContent = String(val);
      const sp = document.createElement("span"); sp.textContent = lbl;
      card.append(s, sp);
      metrics.append(card);
    }

    const fillList = (id, items) => {
      const ul = $(id);
      ul.replaceChildren();
      for (const text of items || []) {
        const li = document.createElement("li"); li.textContent = text; ul.append(li);
      }
    };
    fillList("#mock-debrief-strengths", debrief.strengths);
    fillList("#mock-debrief-improve", debrief.areas_to_improve);

    const qWrap = $("#mock-debrief-questions");
    qWrap.replaceChildren();
    for (const q of debrief.question_reviews || []) {
      const card = document.createElement("article");
      card.className = "feedback-card";
      const h4 = document.createElement("h4");
      h4.textContent = q.topic + " — " + q.prompt;
      card.append(h4);
      if (q.answer_text && window.PreppedRenderTranscriptEvidence) {
        card.append(window.PreppedRenderTranscriptEvidence(q.answer_text, q.speaking_analytics));
      } else {
        const p = document.createElement("p");
        p.className = "section-help";
        p.textContent = q.answer_text || "Skipped / no response submitted.";
        card.append(p);
      }
      qWrap.append(card);
    }
    loadMockHistory();
  }

  async function startMockSession(payload) {
    window.PreppedApp?.showView?.("career-view");
    window.PreppedCareerStage?.("mock");
    try {
      const res = await api("/api/career/mocks", { method: "POST", body: JSON.stringify(payload) });
      activeMock = res.mock;
      renderActiveMock();
    } catch (err) {
      window.PreppedToast?.(err.message);
    }
  }

  $("#mock-start-btn")?.addEventListener("click", () => {
    const limit = Number($("#mock-time-select")?.value || 600);
    startMockSession({ mode: "timed_mock", focus: $("#mock-focus-select")?.value || "mixed", persona: $("#mock-persona-select")?.value || "standard", question_count: 5, time_limit_seconds: limit > 0 ? limit : null });
  });
  $("#warmup-start-btn")?.addEventListener("click", () => startMockSession({ mode: "warmup", time_limit_seconds: 300 }));
  $("#fluency-432-start-btn")?.addEventListener("click", () => startMockSession({ mode: "fluency_432", time_limit_seconds: 240 }));
  $("#precision-3x60-start-btn")?.addEventListener("click", () => startMockSession({ mode: "precision_3x60", time_limit_seconds: 240 }));
  $("#interleaved-drill-btn")?.addEventListener("click", () => startMockSession({ mode: "interleaved_drill", time_limit_seconds: 360 }));
  $("#gd-studio-start-btn")?.addEventListener("click", () => startMockSession({
    mode: "gd_studio",
    gd_topic_id: $("#gd-topic-select")?.value || "ai-fresher-roles",
    time_limit_seconds: 300,
  }));
  $("#dsa-think-aloud-btn")?.addEventListener("click", () => startMockSession({
    mode: "dsa_think_aloud",
    dsa_problem_id: $("#dsa-problem-select")?.value || "two_sum",
    time_limit_seconds: 480,
  }));
  $("#system-design-btn")?.addEventListener("click", () => startMockSession({
    mode: "system_design",
    system_design_id: $("#sd-prompt-select")?.value || "noticeboard_shorturl",
    time_limit_seconds: 600,
  }));
  $("#btech-viva-btn")?.addEventListener("click", () => startMockSession({ mode: "btech_viva", time_limit_seconds: 480 }));

  /* 4b. Shadowing Micro-Studio (Hamada 5-Step Protocol) */
  let shadowingPassages = [];
  let shadowingPasses = 0;
  let shadowingRecorder = null;
  let shadowingStream = null;
  let shadowingChunks = [];
  let shadowingReplayUrl = null;

  function renderShadowingPassage() {
    const sel = $("#shadowing-passage-select");
    const chosen = shadowingPassages.find((p) => p.id === sel?.value) || shadowingPassages[0];
    if (!chosen) return;
    if ($("#shadowing-meaning-note")) $("#shadowing-meaning-note").textContent = "Step 1 (Meaning check): " + chosen.meaning_check;
    if ($("#shadowing-script-box")) $("#shadowing-script-box").textContent = chosen.script;
    if ($("#shadowing-transfer-prompt")) $("#shadowing-transfer-prompt").textContent = chosen.transfer_prompt;
    if ($("#shadowing-pass-badge")) $("#shadowing-pass-badge").textContent = `Pass ${shadowingPasses} / 6`;
  }

  async function loadShadowingPassages() {
    const sel = $("#shadowing-passage-select");
    if (!sel || shadowingPassages.length) return;
    try {
      const data = await api("/api/career/shadowing-passages");
      shadowingPassages = data.passages || [];
      sel.replaceChildren();
      for (const p of shadowingPassages) {
        const opt = document.createElement("option");
        opt.value = p.id;
        opt.textContent = p.title + " (" + p.level + ")";
        sel.append(opt);
      }
      renderShadowingPassage();
    } catch {}
  }

  async function playShadowingAtSpeed(speed) {
    const script = ($("#shadowing-script-box")?.textContent || "").trim();
    const status = $("#shadowing-status");
    if (!script) return;
    if (shadowingPasses >= 6) {
      if (status) status.textContent = "Reached the 6-pass cap (Hamada rule). Move on to the spontaneous transfer prompt below or reset passes.";
      return;
    }
    try {
      if (status) status.textContent = `Playing at ${speed}×… track the speaker's rhythm simultaneously.`;
      const r = await fetch("/api/voice/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: script, speed }),
      });
      if (!r.ok) throw new Error("Local TTS unavailable. Read the passage aloud steadily.");
      const blob = await r.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audio.onended = () => URL.revokeObjectURL(url);
      await audio.play();
      shadowingPasses = Math.min(6, shadowingPasses + 1);
      if ($("#shadowing-pass-badge")) $("#shadowing-pass-badge").textContent = `Pass ${shadowingPasses} / 6`;
      if (status) status.textContent = shadowingPasses >= 5
        ? `Pass ${shadowingPasses}/6 complete. Hide the script if still visible, then try Step 5 spontaneous speaking.`
        : `Pass ${shadowingPasses}/6 complete (${speed}×).`;
    } catch (err) {
      if (status) status.textContent = err.message;
    }
  }

  $("#shadowing-passage-select")?.addEventListener("change", () => {
    shadowingPasses = 0;
    renderShadowingPassage();
  });
  $("#shadowing-play-fast")?.addEventListener("click", () => playShadowingAtSpeed(1.5));
  $("#shadowing-play-normal")?.addEventListener("click", () => playShadowingAtSpeed(1.0));
  $("#shadowing-reset-passes")?.addEventListener("click", () => {
    shadowingPasses = 0;
    if ($("#shadowing-pass-badge")) $("#shadowing-pass-badge").textContent = "Pass 0 / 6";
    if ($("#shadowing-status")) $("#shadowing-status").textContent = "Pass counter reset.";
  });
  $("#shadowing-toggle-script")?.addEventListener("click", () => {
    const box = $("#shadowing-script-box");
    const btn = $("#shadowing-toggle-script");
    if (!box || !btn) return;
    const hidden = box.classList.toggle("hidden");
    btn.setAttribute("aria-pressed", String(hidden));
    btn.textContent = hidden ? "Show script (Parallel Reading)" : "Hide script (Prosody mode)";
  });
  $("#shadowing-record-btn")?.addEventListener("click", async () => {
    const status = $("#shadowing-status");
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      if (status) status.textContent = "Browser recording unavailable.";
      return;
    }
    try {
      shadowingStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      shadowingChunks = [];
      shadowingRecorder = new MediaRecorder(shadowingStream);
      shadowingRecorder.ondataavailable = (ev) => { if (ev.data?.size) shadowingChunks.push(ev.data); };
      shadowingRecorder.onstop = () => {
        shadowingStream?.getTracks().forEach((t) => t.stop());
        shadowingStream = null;
        const blob = new Blob(shadowingChunks, { type: shadowingRecorder?.mimeType || "audio/webm" });
        shadowingChunks = [];
        const audio = $("#shadowing-replay-audio");
        if (blob.size && audio) {
          if (shadowingReplayUrl) URL.revokeObjectURL(shadowingReplayUrl);
          shadowingReplayUrl = URL.createObjectURL(blob);
          audio.src = shadowingReplayUrl;
          audio.classList.remove("hidden");
          if (status) status.textContent = "Ephemeral self-check ready (in memory only, never saved to disk).";
        }
      };
      shadowingRecorder.start();
      if ($("#shadowing-record-btn")) $("#shadowing-record-btn").disabled = true;
      if ($("#shadowing-stop-btn")) $("#shadowing-stop-btn").disabled = false;
      if (status) status.textContent = "Recording ephemeral self-check… click Stop when done.";
    } catch {
      if (status) status.textContent = "Microphone permission denied.";
    }
  });
  $("#shadowing-stop-btn")?.addEventListener("click", () => {
    if (shadowingRecorder && shadowingRecorder.state !== "inactive") shadowingRecorder.stop();
    if ($("#shadowing-record-btn")) $("#shadowing-record-btn").disabled = false;
    if ($("#shadowing-stop-btn")) $("#shadowing-stop-btn").disabled = true;
  });
  $("#mock-active-exit-top")?.addEventListener("click", () => {
    stopMockTimer();
    stopMockRecording(true);
    showMockPanel("setup");
    loadMockHistory();
    window.PreppedToast?.("Saved your submitted mock responses locally.");
  });
  window.PreppedOpenMockById = async (mockId) => {
    window.PreppedApp?.showView?.("career-view");
    window.PreppedCareerStage?.("mock");
    try {
      const data = await api("/api/career/mocks");
      const found = (data.mocks || []).find((m) => m.id === mockId);
      if (!found) return;
      if (found.status === "completed") {
        const d = await api("/api/career/mocks/" + encodeURIComponent(found.id) + "/debrief");
        renderMockDebrief(d.debrief);
      } else {
        activeMock = found;
        renderActiveMock();
      }
    } catch {}
  };
  $("#dashboard-warmup-button")?.addEventListener("click", () => startMockSession({ mode: "warmup", time_limit_seconds: 300 }));

  $("#mock-submit-answer-btn")?.addEventListener("click", async () => {
    if (!activeMock?.current_question) return;
    stopMockRecording(true);
    const elapsed = Math.floor((Date.now() - mockStartedAt) / 1000);
    try {
      const res = await api("/api/career/mocks/" + encodeURIComponent(activeMock.id) + "/respond", {
        method: "POST",
        body: JSON.stringify({
          question_id: activeMock.current_question.id,
          answer_text: $("#mock-answer-input").value,
          elapsed_seconds: elapsed,
          speaking_duration_seconds: mockLastSpeakingSec,
          peer_rubric: $("#peer-rubric-enabled")?.checked
            ? {
                ownership: Number($("#peer-score-ownership")?.value || 3),
                clarity: Number($("#peer-score-clarity")?.value || 3),
                tradeoffs: Number($("#peer-score-tradeoffs")?.value || 3),
                verification: Number($("#peer-score-verification")?.value || 3),
                conciseness: Number($("#peer-score-conciseness")?.value || 3),
              }
            : null,
        }),
      });
      activeMock = res.mock;
      if (res.debrief) renderMockDebrief(res.debrief);
      else renderActiveMock();
    } catch (err) {
      $("#mock-error").textContent = err.message;
    }
  });

  $("#mock-finish-early-btn")?.addEventListener("click", async () => {
    if (!activeMock) return;
    stopMockRecording(true);
    const elapsed = Math.floor((Date.now() - mockStartedAt) / 1000);
    try {
      const res = await api("/api/career/mocks/" + encodeURIComponent(activeMock.id) + "/finish", {
        method: "POST",
        body: JSON.stringify({ elapsed_seconds: elapsed }),
      });
      activeMock = res.mock;
      renderMockDebrief(res.debrief);
    } catch (err) {
      $("#mock-error").textContent = err.message;
    }
  });

  $("#mock-debrief-back-btn")?.addEventListener("click", () => { showMockPanel("setup"); loadMockHistory(); });
  $("#mock-debrief-print-btn")?.addEventListener("click", () => window.print());
  $("#mock-debrief-mentor-btn")?.addEventListener("click", async () => {
    if (!lastDebrief?.mock_id) return;
    try {
      const packet = await api("/api/career/mocks/" + encodeURIComponent(lastDebrief.mock_id) + "/mentor-packet");
      const blob = new Blob([packet.markdown || ""], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = packet.filename || "prepped-mentor-packet.md";
      document.body.append(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1500);
      window.PreppedToast?.("Downloaded PII-scrubbed Mentor Review Packet (.md).");
    } catch (err) {
      window.PreppedToast?.(err.message || "Could not export mentor packet.");
    }
  });
  $("#mock-debrief-ai-btn")?.addEventListener("click", () => {
    if (!lastDebrief) return;
    const text = (lastDebrief.question_reviews || []).filter((q) => q.answer_text).map((q) => `Q: ${q.prompt}\nA: ${q.answer_text}`).join("\n\n");
    if (!text) { window.PreppedToast?.("No answers available to review."); return; }
    openAiConsentModal({ task: "interview_feedback", content: text, context: lastDebrief.title, outputEl: $("#mock-debrief-ai-output") });
  });

  $("#mock-tts-btn")?.addEventListener("click", async () => {
    const text = $("#mock-question-prompt")?.textContent?.trim();
    const status = $("#mock-voice-status");
    if (!text) return;
    try {
      const res = await fetch("/api/voice/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, speed: Number(prefs.ttsSpeed || 1.0) }) });
      if (!res.ok) throw new Error("Spoken prompt unavailable. Read on screen.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audio.onended = () => URL.revokeObjectURL(url);
      await audio.play();
    } catch (err) {
      if (status) status.textContent = err.message;
    }
  });

  $("#mock-record-btn")?.addEventListener("click", async () => {
    const status = $("#mock-voice-status");
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      if (status) status.textContent = "Recording unavailable in this browser. Type your answer below.";
      return;
    }
    try {
      mockStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mockChunks = [];
      mockRecorder = new MediaRecorder(mockStream);
      mockRecStart = Date.now();
      mockRecorder.ondataavailable = (ev) => { if (ev.data?.size) mockChunks.push(ev.data); };
      mockRecorder.onstop = async () => {
        const durSec = Number(((Date.now() - mockRecStart) / 1000).toFixed(1));
        const blob = new Blob(mockChunks, { type: mockRecorder?.mimeType || "audio/webm" });
        mockChunks = [];
        if (!blob.size) return;
        mockLastSpeakingSec = durSec >= 1 ? durSec : null;
        if (status) status.textContent = "Transcribing… raw audio is not stored.";
        try {
          const res = await fetch("/api/voice/transcribe", { method: "POST", headers: { "Content-Type": blob.type || "application/octet-stream" }, body: blob });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error(data.detail || "Transcription failed. Type your answer instead.");
          const ta = $("#mock-answer-input");
          if (ta && data.text) ta.value = ta.value.trim() ? ta.value.trim() + "\n" + data.text : data.text;
          if (status) status.textContent = "Transcript added. Edit before submitting.";
        } catch (err) {
          if (status) status.textContent = err.message;
        }
      };
      mockRecorder.start();
      $("#mock-record-btn").disabled = true;
      $("#mock-stop-record-btn").disabled = false;
      if (status) status.textContent = "Recording… click Stop recording when done.";
    } catch {
      if (status) status.textContent = "Microphone permission was denied. Type your answer instead.";
    }
  });

  $("#mock-stop-record-btn")?.addEventListener("click", () => stopMockRecording(false));

  window.addEventListener("prepped:career-stage", (e) => {
    const stage = e.detail?.stage;
    if (stage === "projects") loadProjects();
    if (stage === "mock") { showMockPanel("setup"); loadMockHistory(); loadShadowingPassages(); }
    if (stage === "sprint") loadSprints();
    if (stage === "autopsy") loadAutopsies();
    if (stage === "warmup") startMockSession({ mode: "warmup", time_limit_seconds: 300 });
  });

  window.addEventListener("prepped:viewchange", (e) => {
    if (e.detail?.view !== "career-view") { stopMockTimer(); stopMockRecording(true); }
    if (e.detail?.view === "profile-view") { loadPreferences(); loadAiConfig(); }
  });

  /* 5. Pack B6: Safe PWA Service Worker Registration */
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch(() => undefined);
    });
  }

  /* Phase 6: Local Engine Status Card & Sticky Unsaved Changes Bar in Settings */
  function setSettingsDirty(dirty) {
    $("#settings-unsaved-bar")?.classList.toggle("hidden", !dirty);
  }

  async function refreshSettingsVoiceCard() {
    const grid = $("#settings-voice-engine-list");
    if (!grid) return;
    grid.replaceChildren();
    try {
      const data = await api("/api/voice/status");
      const rows = [
        ["Speech-to-Text (STT)", data?.stt?.engine || "Local Vosk", Boolean(data?.stt?.available), data?.stt?.detail || ""],
        ["Text-to-Speech (TTS)", data?.tts?.engine || "Local Piper / espeak-ng", Boolean(data?.tts?.available), data?.tts?.detail || ""],
        ["Audio Storage", "In-memory decode only", true, "Raw microphone audio is discarded immediately after transcription."],
      ];
      for (const [title, engine, ok, detail] of rows) {
        const card = document.createElement("div");
        card.className = "engine-status-card";
        const top = document.createElement("div");
        top.className = "settings-inline-row";
        const strong = document.createElement("strong");
        strong.textContent = title;
        const badge = document.createElement("span");
        badge.className = ok ? "chip g" : "chip a";
        badge.textContent = ok ? "Ready" : "Text fallback";
        top.append(strong, badge);
        const eng = document.createElement("div");
        eng.className = "engine-status-name";
        eng.textContent = String(engine);
        const det = document.createElement("small");
        det.className = "section-help";
        det.textContent = String(detail);
        card.append(top, eng, det);
        grid.append(card);
      }
    } catch {
      const p = document.createElement("p");
      p.className = "section-help";
      p.textContent = "Could not query /api/voice/status. Text mode remains fully functional offline.";
      grid.append(p);
    }
  }

  for (const id of ["#pref-tts-speed", "#pref-theme", "#pref-text-size", "#pref-ephemeral-replay"]) {
    $(id)?.addEventListener("change", () => setSettingsDirty(true));
  }
  $("#settings-discard-btn")?.addEventListener("click", () => {
    applyPreferencesToDocument();
    setSettingsDirty(false);
    window.PreppedToast?.("Reverted unsaved preference changes.");
  });
  $("#settings-sticky-save-btn")?.addEventListener("click", () => {
    $("#preferences-save-btn")?.click();
    setSettingsDirty(false);
  });
  $("#preferences-save-btn")?.addEventListener("click", () => setSettingsDirty(false));
  $("#settings-refresh-voice-btn")?.addEventListener("click", refreshSettingsVoiceCard);
  $("#settings-open-backup-btn")?.addEventListener("click", () => {
    window.PreppedApp?.showView?.("progress-view");
    window.PreppedUI?.setProgressTab?.("data");
  });
  window.addEventListener("prepped:viewchange", (e) => {
    if (e.detail?.view === "profile-view") refreshSettingsVoiceCard();
  });
  /* Phase 7: GD 20-Second Polite Entry Window Timer */
  let gdEntryInterval = null;
  let gdEntryRemaining = 20;
  function resetGdEntryTimer() {
    if (gdEntryInterval) {
      window.clearInterval(gdEntryInterval);
      gdEntryInterval = null;
    }
    gdEntryRemaining = 20;
    const clock = $("#gd-entry-clock");
    if (clock) clock.textContent = "00:20";
    const startBtn = $("#gd-entry-start-btn");
    if (startBtn) startBtn.textContent = "Start 20s window";
  }
  $("#gd-entry-start-btn")?.addEventListener("click", () => {
    if (gdEntryInterval) {
      resetGdEntryTimer();
      return;
    }
    gdEntryRemaining = 20;
    const clock = $("#gd-entry-clock");
    const startBtn = $("#gd-entry-start-btn");
    if (startBtn) startBtn.textContent = "Stop window";
    gdEntryInterval = window.setInterval(() => {
      gdEntryRemaining = Math.max(0, gdEntryRemaining - 1);
      if (clock) clock.textContent = "00:" + String(gdEntryRemaining).padStart(2, "0");
      if (gdEntryRemaining <= 0) {
        window.clearInterval(gdEntryInterval);
        gdEntryInterval = null;
        if (startBtn) startBtn.textContent = "Restart 20s window";
        window.PreppedToast?.("20-second GD entry window complete — finish your closing point.");
      }
    }, 1000);
  });
  $("#gd-entry-reset-btn")?.addEventListener("click", resetGdEntryTimer);

  /* Phase 7: Mobile Topbar Quick Utility Icons */
  $("#topbar-mobile-progress")?.addEventListener("click", () => $("#progress-toggle")?.click());
  $("#topbar-mobile-settings")?.addEventListener("click", () => $("#profile-nav-toggle")?.click());

  /* Phase 7: Live PWA / Service Worker Cache Status Card in Settings */
  async function refreshOfflineStatusCard() {
    const badge = $("#settings-sw-badge");
    const detail = $("#settings-sw-detail");
    if (!badge || !detail) return;
    const onlineText = navigator.onLine === false ? "Offline right now" : "Online (local loopback)";
    if (!("serviceWorker" in navigator)) {
      badge.textContent = onlineText;
      detail.textContent = "Service Worker API unavailable in this browser context. Local SQLite and server assets remain fully functional.";
      return;
    }
    try {
      const reg = await navigator.serviceWorker.getRegistration();
      if (reg && reg.active) {
        badge.className = "chip g";
        badge.textContent = "Offline shell cached";
        detail.textContent = onlineText + " · Service Worker active. Static app shell is cached locally; /api/* personal data is never cached.";
      } else {
        badge.className = "chip t";
        badge.textContent = onlineText;
        detail.textContent = "Service Worker registering for offline shell support. Reload once if you want offline static caching active.";
      }
    } catch {
      badge.textContent = onlineText;
      detail.textContent = "Local application is running on 127.0.0.1 with SQLite storage.";
    }
  }
  $("#settings-open-shortcuts-btn")?.addEventListener("click", (e) => window.PreppedUI?.openModal?.("shortcuts-modal", e.currentTarget));
  $("#settings-open-help-btn")?.addEventListener("click", (e) => window.PreppedUI?.openModal?.("help-modal", e.currentTarget));

  /* Phase 7: Typed-DELETE Purge All Local Data (Uses Validated Empty Schema-6 Restore) */
  $("#settings-purge-open-btn")?.addEventListener("click", (e) => {
    const inp = $("#purge-confirm-input");
    const err = $("#purge-confirm-error");
    const exec = $("#purge-execute-btn");
    if (inp) inp.value = "";
    if (err) err.textContent = "";
    if (exec) exec.disabled = true;
    window.PreppedUI?.openModal?.("purge-confirm-dialog", e.currentTarget);
    $("#purge-cancel-btn")?.focus();
  });
  $("#purge-confirm-input")?.addEventListener("input", (e) => {
    const ok = String(e.target.value || "").trim() === "DELETE";
    const exec = $("#purge-execute-btn");
    if (exec) exec.disabled = !ok;
  });
  $("#purge-execute-btn")?.addEventListener("click", async () => {
    const inp = $("#purge-confirm-input");
    const err = $("#purge-confirm-error");
    if (String(inp?.value || "").trim() !== "DELETE") return;
    try {
      const emptyTables = {};
      for (const tbl of [
        "learner_profile", "sessions", "answers", "learning_attempts", "learning_events",
        "learning_memory", "learning_memory_reviews", "career_sessions", "career_turns",
        "learner_goals", "recommendation_dismissals", "adaptive_plans", "adaptive_plan_items",
        "learner_preferences", "learner_projects", "mock_interviews", "ai_settings",
      ]) {
        emptyTables[tbl] = [];
      }
      await api("/api/data/restore", {
        method: "POST",
        body: JSON.stringify({
          format: "prepped-local-backup",
          format_version: 1,
          database_schema_version: 6,
          app_version: "0.3.0",
          exported_at: new Date().toISOString(),
          tables: emptyTables,
          confirm_replace: true,
        }),
      });
      try { localStorage.clear(); sessionStorage.clear(); } catch {}
      window.PreppedUI?.closeModal?.("purge-confirm-dialog");
      window.PreppedToast?.("All local data purged. Reloading fresh workspace…");
      window.setTimeout(() => window.location.reload(), 450);
    } catch (error) {
      if (err) err.textContent = error.message || "Could not purge local data.";
    }
  });

  window.addEventListener("prepped:viewchange", (e) => {
    if (e.detail?.view === "profile-view") refreshOfflineStatusCard();
  });
  refreshOfflineStatusCard();

    refreshSettingsVoiceCard();

    loadPreferences();
  loadAiConfig();

  /* ==========================================================================
     Phase 9B — Repo Ingestion, Resume Defend-Every-Bullet & Honesty Drill
     ========================================================================== */
  let lastIngestedRepoQuestions = [];
  let activeDefenseBullet = null;
  let bulletTimerId = null;
  let bulletSecondsLeft = 60;

  function applyIngestedRepoResult(data) {
    if (!data) return;
    if ($("#proj-title") && data.title) $("#proj-title").value = data.title;
    if ($("#proj-role") && data.personal_role) $("#proj-role").value = data.personal_role;
    if ($("#proj-stack") && data.tech_stack) $("#proj-stack").value = data.tech_stack;
    if ($("#proj-problem") && data.problem) $("#proj-problem").value = data.problem;
    if ($("#proj-approach") && data.approach) $("#proj-approach").value = data.approach;
    if ($("#proj-implementation") && data.implementation) $("#proj-implementation").value = data.implementation;
    if ($("#proj-decisions") && data.decisions_tradeoffs) $("#proj-decisions").value = data.decisions_tradeoffs;
    if ($("#proj-outcome") && data.outcome) $("#proj-outcome").value = data.outcome;
    if ($("#proj-learning") && data.learning) $("#proj-learning").value = data.learning;

    const statusEl = $("#repo-ingest-status");
    if (statusEl) {
      statusEl.textContent = data.note || "Repository scanned locally.";
      statusEl.classList.remove("error");
    }
    const astGitMeta = $("#repo-ast-git-meta");
    if (astGitMeta) {
      astGitMeta.replaceChildren();
      const syms = Array.isArray(data.ast_symbols) ? data.ast_symbols : [];
      const gitSum = data.git_summary || {};
      if (gitSum.available && gitSum.commit_count) {
        const gc = document.createElement("span");
        gc.className = "chip g";
        gc.textContent = `Git: ${gitSum.commit_count} commit(s)`;
        astGitMeta.append(gc);
      }
      for (const s of syms.slice(0, 5)) {
        const sc = document.createElement("span");
        sc.className = "chip t";
        sc.textContent = `${s.kind === "route" ? "Route" : "AST"}: ${s.name}`;
        astGitMeta.append(sc);
      }
      astGitMeta.classList.toggle("hidden", astGitMeta.childElementCount === 0);
    }

    lastIngestedRepoQuestions = Array.isArray(data.adversarial_questions) ? data.adversarial_questions : [];
    const box = $("#repo-adversarial-box");
    const list = $("#repo-adversarial-list");
    if (box && list) {
      list.replaceChildren();
      if (!lastIngestedRepoQuestions.length) {
        box.classList.add("hidden");
      } else {
        box.classList.remove("hidden");
        for (const q of lastIngestedRepoQuestions) {
          const item = document.createElement("article");
          item.className = "career-project-item";
          const chip = document.createElement("span");
          chip.className = "chip a";
          chip.textContent = q.topic || "Adversarial Probe";
          const strong = document.createElement("strong");
          strong.textContent = q.prompt;
          const tip = document.createElement("small");
          tip.className = "section-help";
          tip.textContent = q.tip || "";
          item.append(chip, strong, tip);
          list.append(item);
        }
      }
    }
  }

  $("#repo-scan-path-btn")?.addEventListener("click", async () => {
    const pathVal = ($("#repo-path-input")?.value || "").trim();
    const statusEl = $("#repo-ingest-status");
    if (!pathVal) {
      if (statusEl) { statusEl.textContent = "Enter a local project directory path first."; statusEl.classList.add("error"); }
      return;
    }
    const btn = $("#repo-scan-path-btn");
    if (btn) btn.disabled = true;
    try {
      const data = await api("/api/realworld/ingest-repo-path", {
        method: "POST",
        body: JSON.stringify({ path: pathVal }),
      });
      applyIngestedRepoResult(data);
      window.PreppedToast?.("Scanned local repository and pre-filled Project Studio.");
    } catch (err) {
      if (statusEl) { statusEl.textContent = err.message || "Could not scan local path."; statusEl.classList.add("error"); }
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  $("#repo-folder-input")?.addEventListener("change", async (e) => {
    const fileList = Array.from(e.target.files || []);
    const statusEl = $("#repo-ingest-status");
    if (!fileList.length) return;
    const interesting = /\b(readme|package\.json|requirements\.txt|pyproject\.toml|dockerfile|docker-compose|makefile|cargo\.toml|go\.mod)\b|\.sql$/i;
    const picked = fileList
      .filter((f) => {
        const rel = String(f.webkitRelativePath || f.name || "");
        if (/(^|\/)(\.git|node_modules|\.venv|venv|__pycache__|dist|build)\//i.test(rel)) return false;
        if (/(^|\/)\.env(\.|$)|\.(pem|key|sqlite3?|db)$/i.test(rel)) return false;
        return interesting.test(rel) || f.size <= 32768;
      })
      .slice(0, 30);

    const files = [];
    for (const f of picked) {
      try {
        const txt = await f.text();
        files.push({ path: String(f.webkitRelativePath || f.name), content: txt.slice(0, 32000) });
      } catch {}
    }
    const rootName = String(fileList[0]?.webkitRelativePath || "").split("/")[0] || "Local Project";
    try {
      const data = await api("/api/realworld/ingest-repo-bundle", {
        method: "POST",
        body: JSON.stringify({ project_name: rootName, files }),
      });
      applyIngestedRepoResult(data);
      window.PreppedToast?.("Scanned selected folder locally.");
    } catch (err) {
      if (statusEl) { statusEl.textContent = err.message || "Could not ingest selected folder."; statusEl.classList.add("error"); }
    }
  });

  $("#repo-start-defense-btn")?.addEventListener("click", () => {
    if (!lastIngestedRepoQuestions.length) return;
    const title = ($("#proj-title")?.value || "Repo").trim();
    startMockSession({
      mode: "timed_mock",
      persona: "skeptical_senior",
      title: "Adversarial Repo Defense · " + title,
      custom_questions: lastIngestedRepoQuestions,
      time_limit_seconds: 600,
    });
  });

  function stopBulletTimer() {
    if (bulletTimerId) {
      window.clearInterval(bulletTimerId);
      bulletTimerId = null;
    }
  }

  function openBulletDefense(bulletObj) {
    activeDefenseBullet = bulletObj;
    stopBulletTimer();
    bulletSecondsLeft = 60;
    const clock = $("#bullet-defense-clock");
    if (clock) clock.textContent = "01:00";
    if ($("#bullet-defense-original")) $("#bullet-defense-original").textContent = "Resume bullet: “" + bulletObj.text + "”";
    if ($("#bullet-defense-question")) $("#bullet-defense-question").textContent = bulletObj.grilling_question;
    if ($("#resume-bullet-defense-input")) $("#resume-bullet-defense-input").value = "";
    $("#resume-bullet-improved-box")?.classList.add("hidden");
    $("#resume-bullet-defense-box")?.classList.remove("hidden");
    $("#resume-bullet-defense-input")?.focus();
  }

  async function runResumeBulletStressAudit() {
    const raw = ($("#resume-text-input")?.value || "").trim();
    if (raw.length < 15) {
      window.PreppedToast?.("Paste or upload your resume bullets on the left first.");
      return;
    }
    const panel = $("#resume-bullet-stress-panel");
    const list = $("#resume-bullets-list");
    const summary = $("#resume-bullets-summary");
    try {
      const res = await api("/api/realworld/resume-bullets/analyze", {
        method: "POST",
        body: JSON.stringify({ resume_text: raw, max_bullets: 8 }),
      });
      if (summary) summary.textContent = res.note || "";
      if (list) {
        list.replaceChildren();
        for (const b of res.bullets || []) {
          const row = document.createElement("article");
          row.className = "rw-habit-row";
          const copy = document.createElement("div");
          copy.className = "rw-habit-copy";
          const meta = document.createElement("div");
          meta.className = "rw-habit-meta";
          if ((b.flags || []).length) {
            for (const f of b.flags) {
              const c = document.createElement("span");
              c.className = "chip a";
              c.textContent = f.label;
              meta.append(c);
            }
          } else {
            const okChip = document.createElement("span");
            okChip.className = "chip g";
            okChip.textContent = "Grounded claim";
            meta.append(okChip);
          }
          const strong = document.createElement("strong");
          strong.textContent = b.text;
          copy.append(meta, strong);

          const defendBtn = document.createElement("button");
          defendBtn.type = "button";
          defendBtn.className = "button button-secondary rw-habit-save-btn";
          defendBtn.textContent = "Defend (60s)";
          defendBtn.addEventListener("click", () => openBulletDefense(b));

          row.append(copy, defendBtn);
          list.append(row);
        }
      }
      panel?.classList.remove("hidden");
    } catch (err) {
      window.PreppedToast?.(err.message || "Could not analyze resume bullets.");
    }
  }

  $("#resume-stress-bullets-btn")?.addEventListener("click", runResumeBulletStressAudit);

  $("#resume-bullet-timer-btn")?.addEventListener("click", () => {
    stopBulletTimer();
    bulletSecondsLeft = 60;
    const clock = $("#bullet-defense-clock");
    if (clock) clock.textContent = "01:00";
    bulletTimerId = window.setInterval(() => {
      bulletSecondsLeft = Math.max(0, bulletSecondsLeft - 1);
      if (clock) clock.textContent = formatMmSs(bulletSecondsLeft);
      if (bulletSecondsLeft === 0) {
        stopBulletTimer();
        window.PreppedToast?.("60s up — synthesize your honest bullet now.");
      }
    }, 1000);
  });

  $("#resume-bullet-close-btn")?.addEventListener("click", () => {
    stopBulletTimer();
    $("#resume-bullet-defense-box")?.classList.add("hidden");
  });

  $("#resume-bullet-synthesize-btn")?.addEventListener("click", async () => {
    if (!activeDefenseBullet) return;
    const defense = ($("#resume-bullet-defense-input")?.value || "").trim();
    if (defense.length < 15) {
      window.PreppedToast?.("Explain your defense in 1–2 concrete sentences first.");
      return;
    }
    stopBulletTimer();
    try {
      const res = await api("/api/realworld/resume-bullets/defend", {
        method: "POST",
        body: JSON.stringify({ bullet: activeDefenseBullet.text, defense_text: defense }),
      });
      $("#resume-bullet-improved-box")?.classList.remove("hidden");
      if ($("#resume-bullet-improved-out")) $("#resume-bullet-improved-out").textContent = "• " + res.improved_bullet;
      window.dispatchEvent(new CustomEvent("prepped:bullet-upgraded", {
        detail: { original: activeDefenseBullet.text, improved: res.improved_bullet, passed: Boolean(res.passed) },
      }));
      if ($("#resume-bullet-defense-status")) {
        const missing = (res.missing_signals || []).length ? " Missing: " + res.missing_signals.join(" · ") : "";
        $("#resume-bullet-defense-status").textContent = res.note + missing;
      }
    } catch (err) {
      window.PreppedToast?.(err.message || "Could not synthesize bullet.");
    }
  });

  $("#honesty-drill-btn")?.addEventListener("click", () => {
    startMockSession({
      mode: "honesty_drill",
      persona: $("#mock-persona-select")?.value || "skeptical_senior",
      time_limit_seconds: 300,
    });
  });

  $("#mock-honesty-check-btn")?.addEventListener("click", async () => {
    const ans = ($("#mock-answer-input")?.value || "").trim();
    const out = $("#mock-honesty-readout");
    if (!ans) {
      window.PreppedToast?.("Speak or type your response first to check boundary framing.");
      return;
    }
    try {
      const res = await api("/api/realworld/honesty-check", {
        method: "POST",
        body: JSON.stringify({ response_text: ans }),
      });
      if (out) {
        out.textContent = res.verdict_note;
        out.classList.remove("hidden");
        out.classList.toggle("is-verified", Boolean(res.honest_boundary && res.first_principles));
      }
    } catch (err) {
      window.PreppedToast?.(err.message || "Could not evaluate response.");
    }
  });

  /* ==========================================================================
     Phase 9C — Countdown Sprint Mode & Post-Interview Autopsy Journal
     ========================================================================== */
  let activeSprintObj = null;

  function launchSprintAction(actionKey) {
    if (actionKey === "resume") {
      window.PreppedCareerStage?.("resume");
    } else if (actionKey === "projects") {
      window.PreppedCareerStage?.("projects");
    } else if (actionKey === "dsa") {
      window.PreppedCareerStage?.("mock");
      $("#dsa-think-aloud-btn")?.click();
    } else if (actionKey === "sd") {
      window.PreppedCareerStage?.("mock");
      $("#system-design-btn")?.click();
    } else if (actionKey === "speak") {
      $("#practice-toggle")?.click();
    } else if (actionKey === "memory") {
      $("#memory-toggle")?.click();
    } else {
      window.PreppedCareerStage?.("mock");
    }
  }

  function renderActiveSprint(sprint) {
    activeSprintObj = sprint || null;
    const heading = $("#sprint-active-heading");
    const badge = $("#sprint-days-badge");
    const chips = $("#sprint-skills-chips");
    const list = $("#sprint-days-list");
    const delBtn = $("#sprint-delete-btn");
    if (!heading || !list) return;

    list.replaceChildren();
    if (chips) chips.replaceChildren();

    if (!sprint) {
      heading.textContent = "No active countdown sprint";
      badge?.classList.add("hidden");
      delBtn?.classList.add("hidden");
      const p = document.createElement("p");
      p.className = "section-help";
      p.textContent = "Create a sprint on the left when you have an upcoming placement drive, internship round, or viva.";
      list.append(p);
      return;
    }

    heading.textContent = `${sprint.company} · ${sprint.role}`;
    if (badge) {
      const rem = Number(sprint.days_remaining ?? 0);
      badge.textContent = rem === 0 ? "Interview Day" : `${rem} day${rem === 1 ? "" : "s"} left · ${sprint.interview_date}`;
      badge.classList.remove("hidden");
    }
    delBtn?.classList.remove("hidden");
    if (chips) {
      for (const sk of sprint.focus_skills || []) {
        const sp = document.createElement("span");
        sp.className = "chip t";
        sp.textContent = sk;
        chips.append(sp);
      }
    }

    for (const day of sprint.days || []) {
      const row = document.createElement("article");
      row.className = "rw-habit-row sprint-day-row" + (day.completed ? " is-complete" : "");
      const copy = document.createElement("div");
      copy.className = "rw-habit-copy";
      const meta = document.createElement("div");
      meta.className = "rw-habit-meta";
      const dayChip = document.createElement("span");
      dayChip.className = "chip " + (day.completed ? "g" : "t");
      dayChip.textContent = `Day ${day.day} · ${day.date}`;
      meta.append(dayChip);
      const title = document.createElement("strong");
      title.textContent = day.title;
      const detail = document.createElement("p");
      detail.className = "section-help";
      detail.textContent = day.detail;
      copy.append(meta, title, detail);

      const actions = document.createElement("div");
      actions.className = "sprint-day-actions";
      const toggleBtn = document.createElement("button");
      toggleBtn.type = "button";
      toggleBtn.className = "button button-quiet";
      toggleBtn.textContent = day.completed ? "Done ✓" : "Mark done";
      toggleBtn.addEventListener("click", async () => {
        try {
          const res = await api(`/api/realworld/sprints/${encodeURIComponent(sprint.id)}/days/${day.day}/toggle`, { method: "POST" });
          renderActiveSprint(res.sprint);
          $("#dashboard-refresh")?.click();
        } catch (err) {
          window.PreppedToast?.(err.message);
        }
      });
      const goBtn = document.createElement("button");
      goBtn.type = "button";
      goBtn.className = "button button-secondary";
      goBtn.textContent = day.action_label || "Open →";
      goBtn.addEventListener("click", () => launchSprintAction(day.action_key));
      actions.append(toggleBtn, goBtn);

      row.append(copy, actions);
      list.append(row);
    }
  }

  async function loadSprints() {
    try {
      const data = await api("/api/realworld/sprints");
      renderActiveSprint(data.active_sprint || (data.sprints || [])[0] || null);
    } catch {}
  }

  $("#sprint-create-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const status = $("#sprint-status");
    try {
      const res = await api("/api/realworld/sprints", {
        method: "POST",
        body: JSON.stringify({
          company: $("#sprint-company").value,
          role: $("#sprint-role").value,
          interview_date: $("#sprint-date").value,
          jd_text: ($("#sprint-jd")?.value || "").trim(),
          resume_summary: ($("#sprint-resume")?.value || "").trim(),
        }),
      });
      renderActiveSprint(res.sprint);
      if (status) { status.textContent = res.note; status.classList.remove("error"); }
      $("#dashboard-refresh")?.click();
      window.PreppedToast?.("Countdown sprint locked & FSRS-6 target date synced.");
    } catch (err) {
      if (status) { status.textContent = err.message; status.classList.add("error"); }
    }
  });

  $("#sprint-delete-btn")?.addEventListener("click", async () => {
    if (!activeSprintObj) return;
    if (!window.confirm("Delete this countdown sprint from your device?")) return;
    try {
      await api(`/api/realworld/sprints/${encodeURIComponent(activeSprintObj.id)}`, { method: "DELETE" });
      await loadSprints();
      $("#dashboard-refresh")?.click();
      window.PreppedToast?.("Deleted countdown sprint.");
    } catch (err) {
      window.PreppedToast?.(err.message);
    }
  });

  async function loadAutopsies() {
    const target = $("#autopsy-history-list");
    if (!target) return;
    try {
      const data = await api("/api/realworld/autopsies");
      const items = data.autopsies || [];
      target.replaceChildren();
      if (!items.length) {
        const p = document.createElement("p");
        p.className = "section-help";
        p.textContent = "No post-interview autopsies logged yet.";
        target.append(p);
        return;
      }
      for (const item of items) {
        const card = document.createElement("article");
        card.className = "career-project-item";
        const head = document.createElement("div");
        head.className = "rw-card-topline";
        const strong = document.createElement("strong");
        strong.textContent = `${item.company} · ${item.role}`;
        const badge = document.createElement("span");
        badge.className = "chip a";
        badge.textContent = `${item.round_name} · ${item.interview_date}`;
        head.append(strong, badge);

        const qList = document.createElement("ul");
        qList.className = "autopsy-q-list";
        for (const q of item.questions || []) {
          const li = document.createElement("li");
          li.textContent = q.question;
          qList.append(li);
        }

        const actions = document.createElement("div");
        actions.className = "career-project-actions";
        const recoverBtn = document.createElement("button");
        recoverBtn.type = "button";
        recoverBtn.className = "button button-primary";
        recoverBtn.textContent = "Launch Recovery Mock →";
        recoverBtn.addEventListener("click", () => {
          startMockSession({
            mode: "timed_mock",
            persona: "skeptical_senior",
            title: `Recovery Mock · ${item.company}`,
            custom_questions: item.recovery_questions || [],
            time_limit_seconds: 480,
          });
        });
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "button button-quiet button-danger-text";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          if (!window.confirm("Delete this post-interview autopsy?")) return;
          await api(`/api/realworld/autopsies/${encodeURIComponent(item.id)}`, { method: "DELETE" });
          await loadAutopsies();
        });
        actions.append(recoverBtn, delBtn);
        card.append(head, qList, actions);
        target.append(card);
      }
    } catch {}
  }

  $("#autopsy-create-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const status = $("#autopsy-status");
    const rawQs = ($("#autopsy-questions-input")?.value || "")
      .split(/\n+/)
      .map((s) => s.replace(/^[-*•\d.)\s]+/, "").trim())
      .filter((s) => s.length >= 3);
    if (!rawQs.length) {
      if (status) { status.textContent = "Add at least one stumped interview question."; status.classList.add("error"); }
      return;
    }
    const whatSaid = ($("#autopsy-what-said")?.value || "").trim();
    const ideal = ($("#autopsy-ideal-angle")?.value || "").trim();
    const stumped = rawQs.slice(0, 8).map((q) => ({
      question: q,
      what_i_said: whatSaid,
      ideal_angle: ideal,
    }));
    try {
      const res = await api("/api/realworld/autopsies", {
        method: "POST",
        body: JSON.stringify({
          company: $("#autopsy-company").value,
          role: $("#autopsy-role").value || "Software Engineer",
          round_name: $("#autopsy-round").value || "Technical Round",
          interview_date: ($("#autopsy-date")?.value || "").trim(),
          stumped_questions: stumped,
          auto_queue_memory: Boolean($("#autopsy-auto-memory")?.checked),
        }),
      });
      $("#autopsy-create-form").reset();
      if (status) { status.textContent = res.note; status.classList.remove("error"); }
      await loadAutopsies();
      $("#dashboard-refresh")?.click();
      window.PreppedToast?.(res.note || "Recovery Studio & Memory cards created.");
    } catch (err) {
      if (status) { status.textContent = err.message; status.classList.add("error"); }
    }
  });

  /* ==========================================================================
     Phase 10B — Stateful Cross-Turn Memory & Acoustic Ramble Interruption Cue
     ========================================================================== */
  async function triggerMockInterruptionCheck(elapsedSec, persona, speakAloud = false) {
    const draft = ($("#mock-answer-input")?.value || "").trim();
    try {
      const res = await api("/api/realworld/interruption-check", {
        method: "POST",
        body: JSON.stringify({ draft_text: draft, elapsed_seconds: elapsedSec, persona }),
      });
      if (!res.should_interrupt && speakAloud) return;
      const banner = $("#mock-interruption-banner");
      const textEl = $("#mock-interruption-text");
      if (textEl) textEl.textContent = res.interruption_cue;
      banner?.classList.remove("hidden");
      if (speakAloud && res.interruption_cue) {
        fetch("/api/voice/tts", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: res.interruption_cue, speed: 1.08 }),
        })
          .then((r) => (r.ok ? r.blob() : null))
          .then((blob) => {
            if (!blob) return;
            const u = URL.createObjectURL(blob);
            const a = new Audio(u);
            a.onended = () => URL.revokeObjectURL(u);
            a.play().catch(() => {});
          })
          .catch(() => {});
      }
    } catch {}
  }

  $("#mock-interruption-dismiss-btn")?.addEventListener("click", () => {
    $("#mock-interruption-banner")?.classList.add("hidden");
  });

  $("#mock-simulate-interrupt-btn")?.addEventListener("click", () => {
    const persona = activeMock?.current_question?.persona || $("#mock-persona-select")?.value || "impatient_panelist";
    triggerMockInterruptionCheck(65, persona, false);
  });

  $("#mock-stateful-close-btn")?.addEventListener("click", () => {
    $("#mock-stateful-box")?.classList.add("hidden");
  });

  $("#mock-stateful-probe-btn")?.addEventListener("click", async () => {
    const current = ($("#mock-answer-input")?.value || "").trim();
    if (current.length < 12) {
      window.PreppedToast?.("Type or speak at least one complete sentence first.");
      return;
    }
    const prevTurns = Array.isArray(activeMock?.responses)
      ? activeMock.responses.map((r) => ({ prompt: r.prompt || "", answer_text: r.answer_text || "" }))
      : [];
    try {
      const res = await api("/api/realworld/stateful-probe", {
        method: "POST",
        body: JSON.stringify({
          previous_turns: prevTurns,
          current_transcript: current,
          current_prompt: activeMock?.current_question?.prompt || "",
        }),
      });
      const badge = $("#mock-stateful-badge");
      const refEl = $("#mock-stateful-ref");
      const qEl = $("#mock-stateful-question");
      if (badge) {
        badge.textContent = res.contradiction_detected
          ? `CROSS-TURN CONTRADICTION (TURN ${res.referenced_turn})`
          : res.referenced_turn
            ? `TURN ${res.referenced_turn} CONTINUITY CALLBACK`
            : "CLAIM FOLLOW-UP";
      }
      if (refEl) {
        refEl.textContent = res.referenced_claim ? `Referenced claim: “${res.referenced_claim}”` : "";
      }
      if (qEl) qEl.textContent = res.question || "";
      $("#mock-stateful-box")?.classList.remove("hidden");
    } catch (err) {
      window.PreppedToast?.(err.message || "Could not run stateful cross-turn probe.");
    }
  });
})();
