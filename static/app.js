const $ = (selector) => document.querySelector(selector);
const views = ["dashboard-view", "home-view", "practice-view", "feedback-view", "history-view", "learning-view", "memory-view", "career-view", "progress-view", "profile-view"];
let scenario = null;
let availableScenarios = [];
let selectedScenarioId = "project-explanation";
let activeSession = null;
let activeFeedback = null;
let busy = false;
let profileConfigured = false;

function setStatus(message, isError = false) {
  const element = $("#global-status");
  element.textContent = message || "";
  element.classList.toggle("error", isError);
}

const navigationViews = {
  "home-toggle": "dashboard-view",
  "practice-toggle": "home-view",
  "learning-toggle": "learning-view",
  "career-toggle": "career-view",
  "memory-toggle": "memory-view",
  "progress-toggle": "progress-view",
  "profile-nav-toggle": "profile-view",
  "history-toggle": "history-view",
};

const viewTitles = {
  "dashboard-view": "Today",
  "home-view": "Speaking Practice",
  "practice-view": "Speaking Studio",
  "feedback-view": "Practice Review",
  "learning-view": "Learn",
  "memory-view": "Memory",
  "career-view": "Career Studios",
  "progress-view": "Progress",
  "profile-view": "Profile & Settings",
  "history-view": "History",
};

function showView(viewId, { focus = true } = {}) {
  if (!views.includes(viewId)) return;
  const dirtyBar = $("#settings-unsaved-bar");
  const leavingSettings = viewId !== "profile-view" && !$("#profile-view")?.classList.contains("hidden") && dirtyBar && !dirtyBar.classList.contains("hidden");
  if (leavingSettings) {
    dirtyBar.classList.add("hidden");
    window.PreppedToast?.("Left Settings with unsaved preference edits — return to Profile to save.");
  }
  if (viewId !== "practice-view") window.PreppedVoice?.stopAll();
  for (const id of views) {
    const el = $("#" + id);
    if (!el) continue;
    const isHidden = id !== viewId;
    el.classList.toggle("hidden", isHidden);
    if ("inert" in el) el.inert = isHidden;
  }

  for (const [buttonId, targetView] of Object.entries(navigationViews)) {
    const button = $("#" + buttonId);
    const current = targetView === viewId;
    button.classList.toggle("is-active", current);
    if (current) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }

  const label = viewTitles[viewId] || "Prepped";
  document.title = label + " · Prepped";
  const crumb = $("#topbar-breadcrumb");
  if (crumb) crumb.textContent = label;

  window.dispatchEvent(new CustomEvent("prepped:viewchange", { detail: { view: viewId } }));
  window.dispatchEvent(new CustomEvent("prepped:navigation", { detail: { view: viewId } }));
  setStatus("");
  const reduceMotion =
    window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
    document.documentElement.dataset.reducedMotion === "true";
  window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
  if (focus) $("#" + viewId).focus({ preventScroll: true });
}

const hashAliases = {
  "#today": "home-toggle",
  "#learn": "learning-toggle",
  "#speak": "practice-toggle",
  "#practice": "practice-toggle",
  "#career": "career-toggle",
  "#memory": "memory-toggle",
  "#progress": "progress-toggle",
  "#profile": "profile-nav-toggle",
  "#settings": "profile-nav-toggle",
  "#history": "history-toggle",
};

function routeFromHash() {
  const targetBtn = hashAliases[(window.location.hash || "").toLowerCase()];
  if (targetBtn) document.getElementById(targetBtn)?.click();
}
window.addEventListener("hashchange", routeFromHash);

window.addEventListener("prepped:open-practice", () => showView("home-view"));
window.PreppedApp = { showView, getActiveFeedback: () => activeFeedback, getActiveSession: () => activeSession };

async function api(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  if (response.status === 204) return null;
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof payload.detail === "string" ? payload.detail : "The request could not be completed.";
    throw new Error(detail);
  }
  return payload;
}

function buttonBusy(value) {
  busy = value;
  for (const selector of ["#start-button", "#submit-button", "#skip-button", "#cancel-button", "#retry-button", "#delete-session-button"]) {
    const button = $(selector);
    if (button) button.disabled = value;
  }
  window.PreppedVoice?.setBusy(value);
}

function renderScenarioDetails(loaded) {
  scenario = loaded;
  selectedScenarioId = loaded.id;
  $("#scenario-title").textContent = loaded.title;
  $("#scenario-description").textContent = loaded.description;
  $("#scenario-role").textContent = loaded.role;
  $("#scenario-length").textContent = Number.isFinite(loaded.estimated_minutes) ? "About " + loaded.estimated_minutes + " minutes" : "Not specified";
  $("#scenario-version").textContent = loaded.version;
  const list = $("#question-list");
  list.replaceChildren();
  for (const question of loaded.questions) {
    const item = document.createElement("li");
    item.textContent = question.prompt;
    list.append(item);
  }
  const picker = $("#scenario-picker-bar");
  if (picker) {
    for (const btn of picker.querySelectorAll("button[data-scenario-id]")) {
      const active = btn.dataset.scenarioId === selectedScenarioId;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    }
  }
}

function renderScenarioPicker(list) {
  const picker = $("#scenario-picker-bar");
  if (!picker) return;
  picker.replaceChildren();
  for (const item of list || []) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.role = "tab";
    btn.className = "scenario-chip" + (item.id === selectedScenarioId ? " is-active" : "");
    btn.dataset.scenarioId = item.id;
    btn.setAttribute("aria-selected", String(item.id === selectedScenarioId));
    btn.textContent = item.title;
    btn.addEventListener("click", async () => {
      try {
        const full = await api("/api/scenarios/" + encodeURIComponent(item.id));
        renderScenarioDetails(full);
      } catch (error) {
        setStatus(error.message, true);
      }
    });
    picker.append(btn);
  }
}

async function loadStarterData() {
  try {
    const results = await Promise.all([
      api("/api/health"),
      api("/api/scenarios/project-explanation"),
      api("/api/scenarios").catch(() => ({ scenarios: [] })),
    ]);
    const health = results[0];
    availableScenarios = results[2]?.scenarios || [];
    $("#system-status").textContent = health.status === "ok" ? "Local app ready" : "App status unknown";
    renderScenarioPicker(availableScenarios);
    renderScenarioDetails(results[1]);
    $("#start-button").disabled = false;
    setStatus("Ready. Start when you are comfortable.");
  } catch (error) {
    $("#system-status").textContent = "Could not load local app";
    $("#system-status").classList.add("error");
    setStatus(error.message, true);
  }
}

const goalLabels = {
  english_fluency: "English fluency",
  placement_interviews: "Placement interviews",
  technical_interviews: "Technical interviews",
  project_communication: "Explaining projects",
  professional_communication: "Professional communication",
};

const areaLabels = {
  speaking_fluency: "speaking fluency",
  grammar: "grammar and sentence construction",
  vocabulary: "vocabulary",
  pronunciation: "pronunciation and listening",
  project_explanation: "project explanation",
  technical_interviews: "technical interviews",
  hr_interviews: "HR and behavioural interviews",
  professional_communication: "professional communication",
  confidence: "speaking confidence",
};

function renderProfile(result) {
  profileConfigured = result.configured;
  const profile = result.profile;
  if (!profile) {
    $("#profile-summary").textContent = "Not set up yet. Add a few details to help Prepped organise relevant practice. You can skip this and start practising.";
    $("#profile-edit-toggle").textContent = "Set up profile";
    setProfileFormOpen(false);
    return;
  }

  $("#profile-name").value = profile.display_name || "";
  $("#profile-year").value = profile.study_year == null ? "" : String(profile.study_year);
  $("#profile-branch").value = profile.branch || "";
  $("#profile-role").value = profile.target_role || "";
  $("#profile-goal").value = profile.primary_goal;
  $("#profile-confidence").value = profile.confidence_level;
  for (const checkbox of document.querySelectorAll('input[name="improvement_areas"]')) {
    checkbox.checked = profile.improvement_areas.includes(checkbox.value);
  }

  const details = [
    goalLabels[profile.primary_goal] || profile.primary_goal,
    profile.study_year ? "Year " + profile.study_year : null,
    profile.branch || null,
    profile.target_role ? "Target: " + profile.target_role : null,
  ].filter(Boolean);
  const focus = profile.improvement_areas.map((area) => areaLabels[area]).filter(Boolean);
  $("#profile-summary").textContent = details.join(" · ") + (focus.length ? ". Focus: " + focus.join(", ") + "." : ".");
  $("#profile-edit-toggle").textContent = "Edit profile";
  setProfileFormOpen(false);
}

function setProfileFormOpen(open) {
  const form = $("#profile-form");
  const toggle = $("#profile-edit-toggle");
  form.classList.toggle("hidden", !open);
  toggle.setAttribute("aria-expanded", String(open));
  toggle.textContent = open ? "Close profile" : (profileConfigured ? "Edit profile" : "Set up profile");
  if (open) $("#profile-name").focus();
}

async function loadProfile() {
  try {
    const result = await api("/api/profile");
    renderProfile(result);
    $("#profile-save-status").textContent = result.configured ? "Saved locally" : "Not set up";
  } catch (error) {
    $("#profile-save-status").textContent = "Could not load profile";
    $("#profile-error").textContent = error.message;
  }
}

async function saveProfile(event) {
  event.preventDefault();
  const submit = $("#profile-form button[type='submit']");
  submit.disabled = true;
  $("#profile-error").textContent = "";
  const studyYear = $("#profile-year").value;
  const payload = {
    display_name: $("#profile-name").value,
    study_year: studyYear ? Number(studyYear) : null,
    branch: $("#profile-branch").value,
    target_role: $("#profile-role").value,
    primary_goal: $("#profile-goal").value,
    confidence_level: $("#profile-confidence").value,
    improvement_areas: Array.from(document.querySelectorAll('input[name="improvement_areas"]:checked')).map((item) => item.value),
  };
  try {
    const result = await api("/api/profile", { method: "PUT", body: JSON.stringify(payload) });
    renderProfile(result);
    $("#profile-save-status").textContent = "Saved locally";
    setStatus("Your learning profile has been saved on this device.");
  } catch (error) {
    $("#profile-error").textContent = error.message;
  } finally {
    submit.disabled = false;
  }
}

function renderQuestion(session) {
  activeSession = session;
  const current = session.current_question;
  const answered = Math.min(session.answered_count || 0, session.question_count || 0);
  const total = session.question_count || 0;
  const currentNumber = Math.min(answered + 1, total || 1);
  const percent = total ? Math.round((answered / total) * 100) : 0;
  $("#answer-error").textContent = "";
  $("#answer-input").value = "";
  $("#answer-count").textContent = "0 / 6000";
  $("#response-draft-state").textContent = "Nothing saved for this question yet.";
  $("#practice-progress").textContent = "Question " + currentNumber + " of " + total;
  $("#practice-question-index").textContent = String(currentNumber).padStart(2, "0") + " / " + String(total).padStart(2, "0");
  $("#progress-bar").style.width = percent + "%";
  const progress = $("#practice-progress-track");
  progress.setAttribute("aria-valuemin", "0");
  progress.setAttribute("aria-valuemax", String(total));
  progress.setAttribute("aria-valuenow", String(answered));
  progress.setAttribute("aria-valuetext", answered + " of " + total + " questions completed");
  if (!current) {
    $("#practice-title").textContent = "All questions complete";
    $("#question-prompt").textContent = "Preparing your review…";
    $("#answer-form").classList.add("hidden");
    window.PreppedVoice?.setQuestion("");
    return;
  }
  $("#answer-form").classList.remove("hidden");
  $("#practice-title").textContent = "Question " + currentNumber;
  $("#question-prompt").textContent = current.prompt;
  renderPreviousTurnsAccordion(session);
  window.PreppedVoice?.setQuestion(current.prompt);
  syncPhoneScreenMask(true);
  resetPracticeRealworldCards();
}

function renderPreviousTurnsAccordion(session) {
  const details = $("#practice-previous-turns");
  const summary = $("#practice-previous-turns-summary");
  const list = $("#practice-previous-turns-list");
  if (!details || !summary || !list) return;
  const prior = Array.isArray(session?.answers) ? session.answers : [];
  if (!prior.length) {
    details.classList.add("hidden");
    list.replaceChildren();
    return;
  }
  details.classList.remove("hidden");
  summary.textContent = "Previous turns in this session (" + prior.length + ")";
  list.replaceChildren();
  prior.forEach((ans, idx) => {
    const item = document.createElement("div");
    item.className = "previous-turn-item";
    const h = document.createElement("strong");
    h.textContent = "Turn " + (idx + 1) + (ans.skipped ? " · Skipped" : "");
    const p = document.createElement("p");
    p.className = "section-help";
    p.textContent = ans.skipped ? "Skipped this prompt." : String(ans.answer_text || "").slice(0, 180);
    item.append(h, p);
    list.append(item);
  });
}
async function startPractice() {
  if (busy) return;
  buttonBusy(true);
  try {
    const session = await api("/api/sessions", {
      method: "POST",
      body: JSON.stringify({ scenario_id: selectedScenarioId || "project-explanation" }),
    });
    renderQuestion(session);
    showView("practice-view");
    $("#answer-input").focus();
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    buttonBusy(false);
  }
}

async function submitCurrentAnswer(answerText) {
  if (busy || !activeSession || !activeSession.current_question) return;
  window.PreppedVoice?.stopAll();
  buttonBusy(true);
  $("#answer-error").textContent = "";
  try {
    const voiceMetrics = window.PreppedVoice?.consumeLastMetrics?.() || {};
    const session = await api("/api/sessions/" + encodeURIComponent(activeSession.id) + "/answers", {
      method: "POST",
      body: JSON.stringify({
        question_id: activeSession.current_question.id,
        answer_text: answerText,
        speaking_duration_seconds: voiceMetrics.speaking_duration_seconds ?? null,
        pause_count: voiceMetrics.pause_count ?? null,
        silence_seconds: voiceMetrics.silence_seconds ?? null,
      }),
    });
    renderQuestion(session);
    if (session.status === "completed") await showFeedback(session.id);
    else $("#answer-input").focus();
  } catch (error) {
    $("#answer-error").textContent = error.message;
  } finally {
    buttonBusy(false);
  }
}

function makeFeedbackCard(title, status, message, evidence, nextAction, meta = "", sourceResponse = "") {
  const card = document.createElement("article");
  card.className = "feedback-card";
  const heading = document.createElement("div");
  heading.className = "feedback-heading";
  const h = document.createElement("h4");
  h.textContent = title;
  const badge = document.createElement("span");
  badge.className = "feedback-status " + status;
  badge.textContent = status.replaceAll("_", " ");
  heading.append(h, badge);
  card.append(heading);
  if (meta) {
    const detail = document.createElement("p");
    detail.className = "section-help";
    detail.textContent = meta;
    card.append(detail);
  }
  const explanation = document.createElement("p");
  explanation.textContent = message;
  card.append(explanation);
  const quote = document.createElement("p");
  quote.className = "evidence";
  quote.textContent = evidence ? "Evidence: “" + evidence + "”" : "Evidence: not enough text to quote.";
  card.append(quote);
  const next = document.createElement("p");
  next.className = "next-action";
  next.textContent = "Next action: " + nextAction;
  card.append(next);
  const save = document.createElement("button");
  save.type = "button";
  save.className = "button button-quiet memory-save-suggestion";
  save.textContent = "Save a learning note…";
  save.addEventListener("click", () => {
    document.dispatchEvent(new CustomEvent("prepped:memory-save", { detail: {
      item_type: "correction",
      front: (evidence || title).slice(0, 240),
      back: [message, "Next action: " + nextAction].filter(Boolean).join("\n\n").slice(0, 2000),
      source_type: "practice",
      source_id: activeSession?.id || "",
      source_title: "Project explanation · Attempt " + (activeFeedback?.attempt_number || ""),
      source_excerpt: (sourceResponse || evidence || "").slice(0, 6000),
    }}));
  });
  card.append(save);
  return card;
}

function buildHighlightedTranscript(text, analytics) {
  const wrapper = document.createElement("div");
  wrapper.className = "transcript-evidence-box";
  const legend = document.createElement("div");
  legend.className = "transcript-legend";
  for (const [cls, label] of [
    ["hl-filler", "Filler"],
    ["hl-repeated", "Repeated"],
    ["hl-grammar_hint", "Possible phrasing review"],
    ["hl-vocabulary", "Specific term"],
  ]) {
    const tag = document.createElement("span");
    tag.className = "hl-span " + cls;
    tag.textContent = label;
    legend.append(tag);
  }
  wrapper.append(legend);

  const para = document.createElement("p");
  para.className = "transcript-evidence-text";
  const highlights = (analytics?.highlights || []).slice().sort((a, b) => a.start - b.start);
  let cursor = 0;
  for (const h of highlights) {
    if (h.start < cursor || h.end <= h.start || h.end > text.length) continue;
    if (h.start > cursor) para.append(document.createTextNode(text.slice(cursor, h.start)));
    const mark = document.createElement("mark");
    mark.className = "hl-span hl-" + h.category;
    mark.dataset.hlWord = text.slice(h.start, h.end).trim().toLowerCase();
    mark.title = h.what + " " + h.practice;
    mark.textContent = text.slice(h.start, h.end);
    para.append(mark);
    cursor = h.end;
  }
  if (cursor < text.length) para.append(document.createTextNode(text.slice(cursor)));
  wrapper.append(para);

  const metaBits = [
    analytics.word_count + " words",
    analytics.duration_seconds ? analytics.duration_seconds + "s · " + analytics.wpm + " WPM (" + analytics.pace_label + ")" : "Typed response",
    analytics.mattr != null ? "MATTR " + analytics.mattr : null,
    analytics.readability_observation,
  ].filter(Boolean);
  const metaLine = document.createElement("p");
  metaLine.className = "section-help";
  metaLine.textContent = metaBits.join(" · ");
  wrapper.append(metaLine);
  const fillerEntries = Object.entries(analytics?.filler_counts || {}).filter(([, count]) => Number(count) > 0);
  if (fillerEntries.length) {
    const chipBar = document.createElement("div");
    chipBar.className = "filler-chip-bar";
    chipBar.setAttribute("role", "group");
    chipBar.setAttribute("aria-label", "Highlight filler occurrences in transcript");
    for (const [word, count] of fillerEntries) {
      const chipBtn = document.createElement("button");
      chipBtn.type = "button";
      chipBtn.className = "chip a filler-toggle-chip";
      chipBtn.setAttribute("aria-pressed", "false");
      chipBtn.textContent = word + " ×" + count;
      chipBtn.addEventListener("click", () => {
        const active = chipBtn.classList.toggle("is-active");
        chipBtn.setAttribute("aria-pressed", String(active));
        const targetWord = word.toLowerCase();
        for (const m of para.querySelectorAll("mark.hl-filler")) {
          if ((m.dataset.hlWord || "") === targetWord) {
            m.classList.toggle("is-filler-focused", active);
          }
        }
      });
      chipBar.append(chipBtn);
    }
    wrapper.append(chipBar);
  }

  const obs = (analytics.highlights || []).filter((h) => h.category !== "vocabulary").slice(0, 4);
  if (obs.length) {
    const ul = document.createElement("ul");
    ul.className = "analytics-observation-list";
    for (const h of obs) {
      const li = document.createElement("li");
      li.className = "analytics-observation-item";
      const badge = document.createElement("span");
      badge.className = h.certainty === "confirmed_transcript_evidence" ? "chip t" : "chip a";
      badge.textContent = h.certainty === "confirmed_transcript_evidence" ? "Transcript evidence" : "Worth reviewing";
      const strong = document.createElement("strong");
      strong.textContent = " " + h.what;
      const why = document.createElement("small");
      why.textContent = "Why it matters: " + h.why;
      const next = document.createElement("small");
      next.textContent = "What to practise next: " + h.practice;
      const saveBtn = document.createElement("button");
      saveBtn.type = "button";
      saveBtn.className = "button button-quiet inline-save-btn";
      saveBtn.textContent = "+ Save to Memory";
      saveBtn.addEventListener("click", async () => {
        const front = (h.text || h.what || "").trim().slice(0, 220);
        const back = [h.why, h.practice].filter(Boolean).join(" ").slice(0, 1800);
        if (!front || !back) return;
        saveBtn.disabled = true;
        try {
          const res = await fetch("/api/memory/items", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              item_type: h.category === "grammar_hint" ? "correction" : "phrase",
              front,
              back,
              source_type: "practice",
              source_id: activeSession?.id || null,
              source_title: "Practice transcript evidence",
              source_excerpt: text.slice(0, 600),
            }),
          });
          if (res.ok) {
            saveBtn.textContent = "Saved to Memory ✓";
            window.PreppedToast?.("Saved phrasing note to Memory without leaving review.");
          } else if (res.status === 409) {
            saveBtn.textContent = "Already in Memory";
            window.PreppedToast?.("This phrasing is already in your Memory deck.");
          } else {
            throw new Error("Could not save card.");
          }
        } catch {
          saveBtn.disabled = false;
          window.PreppedToast?.("Could not save card right now.");
        }
      });
      li.append(badge, strong, why, next, saveBtn);
      ul.append(li);
    }
    wrapper.append(ul);
  }
  return wrapper;
}
window.PreppedRenderTranscriptEvidence = buildHighlightedTranscript;

function renderFeedback(feedback) {
  activeFeedback = feedback;
  $("#attempt-label").textContent = "Attempt " + feedback.attempt_number;
  $("#feedback-summary").textContent = feedback.answered_questions + " of " + feedback.total_questions + " questions had non-empty answers. " + feedback.total_words + " words submitted. There is no overall score.";
  const limitations = $("#feedback-limitations");
  limitations.replaceChildren();
  const title = document.createElement("strong");
  title.textContent = "Read this honestly";
  limitations.append(title);
  const list = document.createElement("ul");
  for (const item of feedback.limitations) {
    const li = document.createElement("li");
    li.textContent = item;
    list.append(li);
  }
  limitations.append(list);

  const deliveryTarget = $("#feedback-delivery-metrics");
  if (deliveryTarget) {
    deliveryTarget.replaceChildren();
    const d = feedback.delivery_summary || {};
    const cards = [
      [d.total_words ?? feedback.total_words ?? 0, "Total words"],
      [d.total_duration_seconds != null ? d.total_duration_seconds + "s" : "Text-only", d.total_duration_seconds != null ? "Speaking duration" : "Delivery timing captured on spoken turns"],
      [d.average_wpm != null ? d.average_wpm + " WPM" : "Spoken only", d.pace_label || "Pace"],
      [d.total_fillers ?? 0, "Detected fillers"],
      [d.total_repeated ?? 0, "Repeated words"],
      [d.average_mattr != null ? String(d.average_mattr) : "—", "Lexical variety (MATTR)"],
      [d.total_pauses != null ? String(d.total_pauses) : "—", d.total_silence_seconds != null ? d.total_silence_seconds + "s quiet pauses" : "Voice pauses"],
    ];
    for (const [val, label] of cards) {
      const box = document.createElement("div");
      box.className = "delivery-metric-card";
      const strong = document.createElement("strong");
      strong.textContent = String(val);
      const span = document.createElement("span");
      span.textContent = label;
      box.append(strong, span);
      deliveryTarget.append(box);
    }
    const audioNote = $("#feedback-audio-retention-note");
    if (audioNote && d.audio_note) audioNote.textContent = d.audio_note;

    const gramSummary = $("#feedback-grammar-summary");
    const gramList = $("#feedback-grammar-list");
    if (gramSummary && gramList) {
      gramList.replaceChildren();
      const obs = d.grammar_observations || [];
      gramSummary.textContent = obs.length
        ? obs.length + " phrasing pattern(s) flagged for self-review (not a graded grammar score)."
        : "No common workplace phrasing or L1-transfer slips flagged across your answers.";
      for (const item of obs.slice(0, 4)) {
        const row = document.createElement("div");
        row.className = "feedback-signal-item phrasing-3part-card";
        const origLine = document.createElement("div");
        origLine.className = "phrasing-part";
        const origLbl = document.createElement("span");
        origLbl.className = "phrasing-tag";
        origLbl.textContent = "You said";
        const ex = document.createElement("strong");
        ex.textContent = "“" + item.excerpt + "”";
        origLine.append(origLbl, ex);

        const betterLine = document.createElement("div");
        betterLine.className = "phrasing-part";
        const betterLbl = document.createElement("span");
        betterLbl.className = "phrasing-tag is-better";
        betterLbl.textContent = "Try saying";
        const tip = document.createElement("span");
        tip.textContent = item.practice || "";
        betterLine.append(betterLbl, tip);

        row.append(origLine, betterLine);
        if (item.what) {
          const whyLine = document.createElement("small");
          whyLine.textContent = "Why: " + item.what;
          row.append(whyLine);
        }
        const savePhraseBtn = document.createElement("button");
        savePhraseBtn.type = "button";
        savePhraseBtn.className = "button button-quiet inline-save-btn";
        savePhraseBtn.textContent = "Save phrasing to Memory";
        savePhraseBtn.addEventListener("click", () => {
          document.dispatchEvent(new CustomEvent("prepped:memory-save", {
            detail: {
              item_type: "correction",
              front: String(item.excerpt || "").slice(0, 240),
              back: [item.practice, item.what].filter(Boolean).join("\n\n").slice(0, 2000),
              source_type: "practice",
              source_id: activeSession?.id || "",
              source_title: "Phrasing reflection · Attempt " + (activeFeedback?.attempt_number || ""),
              source_excerpt: String(item.excerpt || "").slice(0, 600),
            },
          }));
        });
        row.append(savePhraseBtn);
        if (item.hindi_hint) {
          const hiToggle = document.createElement("button");
          hiToggle.type = "button";
          hiToggle.className = "button button-quiet inline-save-btn";
          hiToggle.textContent = "हिंदी सहायता";
          hiToggle.setAttribute("aria-expanded", "false");
          const hiP = document.createElement("p");
          hiP.className = "learning-hindi-hint hidden";
          hiP.setAttribute("lang", "hi");
          hiP.textContent = item.hindi_hint;
          hiToggle.addEventListener("click", () => {
            const open = hiP.classList.toggle("hidden") === false;
            hiToggle.setAttribute("aria-expanded", String(open));
          });
          row.append(hiToggle, hiP);
        }
        gramList.append(row);
      }
    }

    const vocabSummary = $("#feedback-vocab-summary");
    const vocabChips = $("#feedback-vocab-chips");
    const starRow = $("#feedback-star-beats");
    if (vocabSummary && vocabChips) {
      vocabChips.replaceChildren();
      const terms = d.relevant_vocabulary || [];
      const signposts = d.signposting_markers || [];
      const bits = [];
      bits.push(terms.length ? terms.length + " engineering term(s)" : "No tracked engineering terms yet");
      if (signposts.length) bits.push(signposts.length + " signpost(s)");
      if (d.average_mattr != null) bits.push("MATTR " + d.average_mattr);
      if (d.average_mtld != null) bits.push("MTLD " + d.average_mtld);
      vocabSummary.textContent = bits.join(" · ") + ".";
      for (const term of terms.slice(0, 8)) {
        const chip = document.createElement("span");
        chip.className = "chip t";
        chip.textContent = term;
        vocabChips.append(chip);
      }
      for (const sp of signposts.slice(0, 4)) {
        const chip = document.createElement("span");
        chip.className = "chip";
        chip.textContent = "Signpost: " + sp;
        vocabChips.append(chip);
      }
    }
    if (starRow) {
      starRow.replaceChildren();
      for (const beat of d.star_beats_summary || []) {
        const pill = document.createElement("span");
        pill.className = beat.found ? "star-beat-pill is-found" : "star-beat-pill";
        pill.textContent = (beat.found ? "✓ " : "○ ") + beat.label;
        if (beat.quote) pill.title = beat.quote;
        starRow.append(pill);
      }
    }
  }

  const aiOut = $("#feedback-ai-output");
  if (aiOut) { aiOut.textContent = ""; aiOut.classList.add("hidden"); }

  const turnTabs = $("#feedback-turn-tabs");
  const questionTarget = $("#question-feedback");
  questionTarget.replaceChildren();
  feedback.question_feedback.forEach((item, turnIdx) => {
    const sourceResponse = item.answer_text || activeSession?.answers?.find((answer) => answer.question_id === item.question_id)?.answer_text || "";
    const card = makeFeedbackCard(
      item.prompt, item.status, item.message, item.evidence, item.next_action,
      item.word_count + " words", sourceResponse
    );
    card.dataset.turnIndex = String(turnIdx);
    if (sourceResponse && item.speaking_analytics) {
      card.append(buildHighlightedTranscript(sourceResponse, item.speaking_analytics));
    }
    questionTarget.append(card);
  });

  if (turnTabs) {
    turnTabs.replaceChildren();
    const mkTab = (key, label, active) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "seg-tab" + (active ? " is-active" : "");
      b.setAttribute("role", "tab");
      b.setAttribute("aria-selected", String(active));
      b.dataset.turnTab = key;
      b.textContent = label;
      b.addEventListener("click", () => {
        for (const t of turnTabs.querySelectorAll("[data-turn-tab]")) {
          const on = t === b;
          t.classList.toggle("is-active", on);
          t.setAttribute("aria-selected", String(on));
        }
        for (const c of questionTarget.querySelectorAll(".feedback-card")) {
          c.classList.toggle("hidden", key !== "all" && c.dataset.turnIndex !== key);
        }
      });
      return b;
    };
    turnTabs.append(mkTab("all", "Full Summary", true));
    feedback.question_feedback.forEach((_, idx) => {
      turnTabs.append(mkTab(String(idx), "Turn " + (idx + 1), false));
    });
  }

  const topFixEl = $("#feedback-top-fix");
  if (topFixEl) {
    topFixEl.replaceChildren();
    const priorityItem =
      (feedback.rubric_feedback || []).find((r) => r.status !== "evidence_found" && r.next_action) ||
      (feedback.question_feedback || []).find((q) => q.next_action);
    if (priorityItem && priorityItem.next_action) {
      topFixEl.classList.remove("hidden");
      const badge = document.createElement("span");
      badge.className = "chip a";
      badge.textContent = "1 Focused Next Fix";
      const heading = document.createElement("strong");
      heading.textContent = priorityItem.label || "Highest-impact next retry focus";
      const body = document.createElement("p");
      body.textContent = priorityItem.next_action;
      topFixEl.append(badge, heading, body);
    } else {
      topFixEl.classList.add("hidden");
    }
  }
  const rubricTarget = $("#rubric-feedback");
  rubricTarget.replaceChildren();
  for (const item of feedback.rubric_feedback) {
    const card = makeFeedbackCard(item.label, item.status, item.message, item.evidence, item.next_action, item.question);
    if (item.evidence) {
      const locateBtn = document.createElement("button");
      locateBtn.type = "button";
      locateBtn.className = "button button-quiet locate-quote-btn";
      locateBtn.textContent = "Locate quote in transcript ↑";
      locateBtn.addEventListener("click", () => highlightQuoteInTranscripts(item.evidence));
      card.append(locateBtn);
    }
    rubricTarget.append(card);
  }
  renderFeedbackPrescriptions(feedback);
  renderFeedbackHabitsAndSharper(feedback);
  syncFeedbackMobileTab("all");
}

function highlightQuoteInTranscripts(quoteText) {
  const raw = String(quoteText || "").trim();
  if (!raw) return;
  for (const prev of document.querySelectorAll("#question-feedback .is-quote-linked")) {
    prev.classList.remove("is-quote-linked");
  }
  const boxes = Array.from(document.querySelectorAll("#question-feedback .feedback-card"));
  if (!boxes.length) return;

  // Strip rubric label prefixes like 'Problem: “...' or straight quotes before matching.
  const quoted = raw.match(/[“"]([^”"]+)[”"]?/);
  const cleaned = (quoted ? quoted[1] : raw.replace(/^[a-z0-9 _-]+:\s*/i, ""))
    .replace(/[“”"…]/g, "")
    .trim()
    .toLowerCase();

  let match = null;
  if (cleaned.length >= 6) {
    const probe = cleaned.slice(0, 36);
    match = boxes.find((box) => box.textContent.toLowerCase().includes(probe));
  }
  if (!match && cleaned) {
    const words = cleaned.split(/\s+/).filter((w) => w.length >= 4);
    let bestScore = 0;
    for (const box of boxes) {
      const hay = box.textContent.toLowerCase();
      const score = words.reduce((acc, w) => acc + (hay.includes(w) ? 1 : 0), 0);
      if (score > bestScore) {
        bestScore = score;
        match = box;
      }
    }
  }
  if (!match) match = boxes[0];

  match.classList.add("is-quote-linked");
  const reduced =
    window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
    document.documentElement.dataset.reducedMotion === "true";
  match.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "center" });
  window.PreppedToast?.("Highlighted matching evidence in your answer.");
}

function syncFeedbackMobileTab(tabKey) {
  const bar = $("#feedback-mobile-tabs");
  if (!bar) return;
  for (const btn of bar.querySelectorAll("[data-fb-tab]")) {
    const on = btn.dataset.fbTab === tabKey;
    btn.classList.toggle("is-active", on);
    btn.setAttribute("aria-selected", String(on));
  }
  for (const el of document.querySelectorAll("#feedback-view [data-fb-zone]")) {
    const zone = el.dataset.fbZone;
    if (tabKey === "all") {
      el.classList.remove("fb-tab-hidden");
    } else {
      el.classList.toggle("fb-tab-hidden", zone !== tabKey);
    }
  }
}

async function renderComparison(feedback) {
  const section = $("#comparison-section");
  const history = await api("/api/sessions");
  const groupId = activeSession ? activeSession.attempt_group_id : feedback.session_id;
  const previous = history.sessions
    .filter((item) => item.attempt_group_id === groupId && item.status === "completed" && item.attempt_number < feedback.attempt_number)
    .sort((a, b) => b.attempt_number - a.attempt_number)[0];
  if (!previous) {
    section.classList.add("hidden");
    return;
  }
  const priorFeedback = await api("/api/sessions/" + encodeURIComponent(previous.id) + "/feedback");
  section.classList.remove("hidden");
  $("#comparison-note").textContent = "Attempt " + previous.attempt_number + " compared with attempt " + feedback.attempt_number + ". Status labels describe checklist signals, not a validated measure of improvement.";
  const oldMap = new Map(priorFeedback.rubric_feedback.map((item) => [item.criterion_id, item]));
  const table = document.createElement("table");
  table.className = "comparison-table";
  const thead = document.createElement("thead");
  const header = document.createElement("tr");
  for (const label of ["Checklist", "Attempt " + previous.attempt_number, "Attempt " + feedback.attempt_number]) {
    const th = document.createElement("th");
    th.textContent = label;
    header.append(th);
  }
  thead.append(header);
  const tbody = document.createElement("tbody");
  for (const current of feedback.rubric_feedback) {
    const old = oldMap.get(current.criterion_id);
    const tr = document.createElement("tr");
    for (const value of [current.label, old ? old.status.replaceAll("_", " ") : "—", current.status.replaceAll("_", " ")]) {
      const td = document.createElement("td");
      td.textContent = value;
      tr.append(td);
    }
    tbody.append(tr);
  }
  table.append(thead, tbody);
  const compWrap = document.createElement("div");
  try {
    const compData = await api("/api/sessions/" + encodeURIComponent(feedback.session_id) + "/comparison");
    const cmp = compData?.comparison;
    if (cmp?.metrics) {
      const m = cmp.metrics;
      const mGrid = document.createElement("div");
      mGrid.className = "comparison-metrics-grid";
      const fmtDelta = (d, unit = "") => d == null ? "—" : (d > 0 ? "+" + d : String(d)) + unit;
      for (const [val, lbl] of [
        [m.previous_words + " → " + m.current_words, "Words (" + fmtDelta(m.word_delta) + ")"],
        [m.current_wpm != null ? (m.previous_wpm ?? "—") + " → " + m.current_wpm : "Typed", "Pace WPM (" + fmtDelta(m.wpm_delta) + ")"],
        [m.previous_fillers + " → " + m.current_fillers, "Fillers (" + fmtDelta(m.filler_delta) + ")"],
        [m.previous_long_sentences + " → " + m.current_long_sentences, "Long sentences"],
      ]) {
        const box = document.createElement("div");
        box.className = "delivery-metric-card";
        const s = document.createElement("strong"); s.textContent = val;
        const sp = document.createElement("span"); sp.textContent = lbl;
        box.append(s, sp);
        mGrid.append(box);
      }
      compWrap.append(mGrid);
      if ((cmp.improvements?.length || 0) + (cmp.recurring_difficulties?.length || 0) > 0) {
        const notes = document.createElement("div");
        notes.className = "comparison-notes-grid";
        const impBox = document.createElement("div");
        impBox.className = "debrief-card";
        const impTitle = document.createElement("strong"); impTitle.textContent = "Improvements observed"; impBox.append(impTitle);
        const impUl = document.createElement("ul");
        (cmp.improvements.length ? cmp.improvements : ["Keep repeating this prompt to build steadier evidence."]).forEach((t) => {
          const li = document.createElement("li"); li.textContent = t; impUl.append(li);
        });
        impBox.append(impUl);
        const recBox = document.createElement("div");
        recBox.className = "debrief-card";
        const recTitle = document.createElement("strong"); recTitle.textContent = "Still worth practising"; recBox.append(recTitle);
        const recUl = document.createElement("ul");
        (cmp.recurring_difficulties.length ? cmp.recurring_difficulties : ["No recurring checklist gaps flagged."]).forEach((t) => {
          const li = document.createElement("li"); li.textContent = t; recUl.append(li);
        });
        recBox.append(recUl);
        notes.append(impBox, recBox);
        compWrap.append(notes);
      }
      if (Array.isArray(cmp.word_diffs) && cmp.word_diffs.length) {
        const diffSection = document.createElement("div");
        diffSection.className = "attempt-diff-section";
        const diffHeading = document.createElement("h4");
        diffHeading.textContent = "Word-level diff (Attempt " + cmp.previous_attempt + " → Attempt " + cmp.current_attempt + ")";
        diffSection.append(diffHeading);
        for (const qDiff of cmp.word_diffs) {
          const card = document.createElement("article");
          card.className = "diff-card";
          const qTitle = document.createElement("strong");
          qTitle.textContent = qDiff.prompt || qDiff.question_id || "Question";
          const line = document.createElement("p");
          line.className = "diff-line";
          for (const seg of qDiff.segments || []) {
            if (seg.op === "delete") {
              const delEl = document.createElement("del");
              delEl.className = "diff-del";
              delEl.textContent = seg.text;
              line.append(delEl, document.createTextNode(" "));
            } else if (seg.op === "insert") {
              const insEl = document.createElement("ins");
              insEl.className = "diff-ins";
              insEl.textContent = seg.text;
              line.append(insEl, document.createTextNode(" "));
            } else {
              line.append(document.createTextNode(seg.text + " "));
            }
          }
          card.append(qTitle, line);
          diffSection.append(card);
        }
        compWrap.append(diffSection);
      }
    }
  } catch (_) {}
  compWrap.append(table);
  $("#comparison-content").replaceChildren(compWrap);
}

async function showFeedback(sessionId) {
  try {
    const feedback = await api("/api/sessions/" + encodeURIComponent(sessionId) + "/feedback");
    activeSession = await api("/api/sessions/" + encodeURIComponent(sessionId));
    renderFeedback(feedback);
    await renderComparison(feedback);
    showView("feedback-view");
  } catch (error) {
    setStatus(error.message, true);
  }
}

async function cancelPractice() {
  if (!activeSession || busy) return;
  if (!window.confirm("End this session? Your saved answers will remain in local history.")) return;
  buttonBusy(true);
  try {
    await api("/api/sessions/" + encodeURIComponent(activeSession.id) + "/cancel", { method: "POST" });
    activeSession = null;
    showView("home-view");
    setStatus("Session ended. Its saved answers remain in local history.");
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    buttonBusy(false);
  }
}

async function retryPractice() {
  if (!activeSession || busy) return;
  buttonBusy(true);
  try {
    const session = await api("/api/sessions/" + encodeURIComponent(activeSession.id) + "/retry", { method: "POST" });
    renderQuestion(session);
    showView("practice-view");
    $("#answer-form").classList.remove("hidden");
    $("#answer-input").focus();
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    buttonBusy(false);
  }
}

async function deleteSession(sessionId) {
  if (!window.confirm("Permanently delete this session and its saved answers from this local database? This cannot be undone.")) return;
  try {
    await api("/api/sessions/" + encodeURIComponent(sessionId), { method: "DELETE" });
    activeSession = null;
    showView("history-view");
    await loadHistory();
    setStatus("Session and its answers were deleted from local storage.");
  } catch (error) {
    setStatus(error.message, true);
  }
}

async function loadHistory() {
  const target = $("#history-list");
  target.replaceChildren();
  try {
    const result = await api("/api/sessions");
    if (!result.sessions.length) {
      const empty = document.createElement("p");
      empty.className = "history-empty";
      empty.textContent = "No saved practice sessions yet. Start the first one when you are ready.";
      target.append(empty);
      return;
    }
    for (const session of result.sessions) {
      const item = document.createElement("article");
      item.className = "history-item";
      const detail = document.createElement("div");
      const title = document.createElement("strong");
      title.textContent = session.scenario_id.replaceAll("-", " ") + " · attempt " + session.attempt_number;
      const meta = document.createElement("p");
      meta.textContent = session.status.replaceAll("_", " ") + " · " + new Date(session.created_at).toLocaleString() + " · scenario " + session.scenario_version;
      detail.append(title, meta);
      const actions = document.createElement("div");
      actions.className = "history-actions";
      if (session.status === "completed") {
        const open = document.createElement("button");
        open.type = "button";
        open.className = "button button-secondary";
        open.textContent = "Review";
        open.dataset.sessionId = session.id;
        open.addEventListener("click", () => showFeedback(session.id));
        actions.append(open);
      } else if (session.status === "in_progress") {
        const resume = document.createElement("button");
        resume.type = "button";
        resume.className = "button button-secondary";
        resume.dataset.sessionId = session.id;
        resume.textContent = "Resume";
        resume.addEventListener("click", async () => {
          try {
            const loaded = await api("/api/sessions/" + encodeURIComponent(session.id));
            renderQuestion(loaded);
            showView("practice-view");
          } catch (error) { setStatus(error.message, true); }
        });
        actions.append(resume);
      }
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "button button-quiet";
      remove.textContent = "Delete";
      remove.addEventListener("click", () => deleteSession(session.id));
      actions.append(remove);
      item.append(detail, actions);
      target.append(item);
    }
  } catch (error) {
    setStatus(error.message, true);
  }
}

$("#profile-nav-toggle").addEventListener("click", () => {
  showView("profile-view", { focus: false });
  setProfileFormOpen(true);
});
$("#profile-edit-toggle").addEventListener("click", () => {
  setProfileFormOpen($("#profile-form").classList.contains("hidden"));
});
$("#profile-cancel").addEventListener("click", async () => {
  if (profileConfigured) await loadProfile();
  else $("#profile-form").classList.add("hidden");
});
$("#profile-form").addEventListener("submit", saveProfile);
$("#start-button").addEventListener("click", startPractice);
$("#answer-form").addEventListener("submit", (event) => {
  event.preventDefault();
  submitCurrentAnswer($("#answer-input").value);
});
$("#skip-button").addEventListener("click", () => submitCurrentAnswer(""));
$("#cancel-button").addEventListener("click", cancelPractice);
$("#retry-button").addEventListener("click", retryPractice);
$("#delete-session-button").addEventListener("click", () => { if (activeSession) deleteSession(activeSession.id); });
$("#back-home-button").addEventListener("click", () => { activeSession = null; showView("home-view"); });
$("#memory-toggle").addEventListener("click", () => {
  showView("memory-view");
});
$("#history-toggle").addEventListener("click", async () => { await loadHistory(); showView("history-view"); });
$("#history-home-button").addEventListener("click", () => showView("home-view"));
$("#answer-input").addEventListener("input", () => {
  $("#answer-count").textContent = $("#answer-input").value.length + " / 6000";
  $("#response-draft-state").textContent = $("#answer-input").value.trim()
    ? "Draft in progress · not saved"
    : "Nothing saved for this question yet.";
});

$("#preflight-mic-btn")?.addEventListener("click", async () => {
  const btn = $("#preflight-mic-btn");
  const statusEl = $("#preflight-mic-status");
  const fill = $("#preflight-vu-fill");
  if (!navigator.mediaDevices?.getUserMedia) {
    if (statusEl) statusEl.textContent = "Browser microphone access is unavailable. Text input works normally.";
    return;
  }
  btn.disabled = true;
  if (statusEl) statusEl.textContent = "Listening for 5 seconds… speak a test sentence.";
  let stream = null;
  let audioCtx = null;
  let rafId = 0;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    audioCtx = new AudioCtx();
    const src = audioCtx.createMediaStreamSource(stream);
    const analyser = audioCtx.createAnalyser();
    analyser.fftSize = 256;
    src.connect(analyser);
    const data = new Uint8Array(analyser.frequencyBinCount);
    let peak = 0;
    const stopAt = Date.now() + 5000;
    const tick = () => {
      analyser.getByteTimeDomainData(data);
      let sum = 0;
      for (let i = 0; i < data.length; i += 1) {
        const v = (data[i] - 128) / 128;
        sum += v * v;
      }
      const rms = Math.sqrt(sum / data.length);
      if (rms > peak) peak = rms;
      if (fill) fill.style.width = Math.min(100, Math.round(rms * 380)) + "%";
      if (Date.now() < stopAt) {
        rafId = window.requestAnimationFrame(tick);
      } else {
        stream.getTracks().forEach((t) => t.stop());
        audioCtx.close().catch(() => undefined);
        if (fill) fill.style.width = "0%";
        btn.disabled = false;
        if (statusEl) {
          statusEl.textContent = peak >= 0.025
            ? "Microphone signal confirmed. You are ready to record."
            : "Very low microphone signal detected. Move closer to your mic or use Type instead.";
        }
      }
    };
    tick();
  } catch {
    if (rafId) window.cancelAnimationFrame(rafId);
    stream?.getTracks().forEach((t) => t.stop());
    audioCtx?.close().catch(() => undefined);
    if (fill) fill.style.width = "0%";
    btn.disabled = false;
    if (statusEl) statusEl.textContent = "Microphone permission was denied. Text input always works.";
  }
});

$("#feedback-mobile-tabs")?.addEventListener("click", (event) => {
  const btn = event.target.closest("[data-fb-tab]");
  if (btn) syncFeedbackMobileTab(btn.dataset.fbTab);
});

window.PreppedVoice?.init();
showView("dashboard-view");
if (window.location.hash) routeFromHash();
loadStarterData();
loadProfile();


/* ==========================================================================
   Phase 9A — Audio-Only Phone Screen, Claim Follow-Ups, Say It Sharper,
   and Auto-Captured Spoken Habits -> Memory
   ========================================================================== */
let phoneScreenMode = false;
let currentFollowups = [];
let currentFollowupIndex = 0;
let currentPracticeSharper = null;

function syncPhoneScreenMask(autoSpeak = false) {
  const wrap = $("#practice-prompt-text-wrap");
  const mask = $("#phone-screen-mask");
  const toggleBtn = $("#phone-screen-toggle");
  if (toggleBtn) {
    toggleBtn.setAttribute("aria-pressed", String(phoneScreenMode));
    toggleBtn.textContent = phoneScreenMode ? "Phone Screen: On" : "Phone Screen: Off";
    toggleBtn.classList.toggle("is-active", phoneScreenMode);
  }
  window.PreppedVoice?.setAutoStopOnSilence?.(phoneScreenMode);
  if (!wrap || !mask) return;
  if (phoneScreenMode) {
    wrap.classList.add("hidden");
    mask.classList.remove("hidden");
    if (autoSpeak) {
      window.setTimeout(() => {
        window.PreppedVoice?.playQuestion?.();
      }, 180);
    }
  } else {
    wrap.classList.remove("hidden");
    mask.classList.add("hidden");
  }
}

function resetPracticeRealworldCards() {
  currentFollowups = [];
  currentFollowupIndex = 0;
  currentPracticeSharper = null;
  $("#practice-followup-box")?.classList.add("hidden");
  $("#practice-sharper-box")?.classList.add("hidden");
  const sharperInput = $("#practice-sharper-input");
  if (sharperInput) sharperInput.value = "";
  const sharperStatus = $("#practice-sharper-status");
  if (sharperStatus) sharperStatus.textContent = "";
}

function renderPracticeFollowupItem() {
  const box = $("#practice-followup-box");
  if (!box || !currentFollowups.length) return;
  const item = currentFollowups[currentFollowupIndex % currentFollowups.length];
  const angleEl = $("#practice-followup-angle");
  const claimEl = $("#practice-followup-claim");
  const qEl = $("#practice-followup-question");
  const nextBtn = $("#practice-followup-next-btn");
  if (angleEl) angleEl.textContent = item.claim_label + " · " + item.probe_angle;
  if (claimEl) claimEl.textContent = "Your claim: “" + item.matched_claim + "”";
  if (qEl) qEl.textContent = item.question;
  if (nextBtn) {
    nextBtn.classList.toggle("hidden", currentFollowups.length <= 1);
  }
  box.classList.remove("hidden");
}

async function probePracticeClaims() {
  const text = ($("#answer-input")?.value || "").trim();
  if (text.length < 12) {
    window.PreppedToast?.("Speak or type at least one sentence first so Prepped can probe a specific claim.");
    return;
  }
  const btn = $("#practice-probe-claims-btn");
  if (btn) btn.disabled = true;
  try {
    const priorAnswers = Array.isArray(activeSession?.answers)
      ? activeSession.answers.map((a) => ({ prompt: a.question_prompt || "", answer_text: a.answer_text || "" }))
      : [];
    const [data, stateful] = await Promise.all([
      api("/api/realworld/claim-followups", {
        method: "POST",
        body: JSON.stringify({
          transcript: text,
          question_prompt: $("#question-prompt")?.textContent || "",
          max_items: 3,
        }),
      }),
      priorAnswers.length
        ? api("/api/realworld/stateful-probe", {
            method: "POST",
            body: JSON.stringify({
              previous_turns: priorAnswers,
              current_transcript: text,
              current_prompt: $("#question-prompt")?.textContent || "",
            }),
          }).catch(() => null)
        : Promise.resolve(null),
    ]);
    currentFollowups = Array.isArray(data.followups) ? data.followups : [];
    if (stateful && stateful.referenced_turn && stateful.question) {
      currentFollowups.unshift({
        id: stateful.mode || "stateful_memory",
        claim_label: stateful.contradiction_detected
          ? `Turn ${stateful.referenced_turn} Contradiction`
          : `Turn ${stateful.referenced_turn} Callback`,
        matched_claim: stateful.referenced_claim || `Turn ${stateful.referenced_turn} claim`,
        question: stateful.question,
        probe_angle: stateful.contradiction_detected ? "Cross-turn consistency" : "Multi-turn continuity",
      });
    }
    currentFollowupIndex = 0;
    if (!currentFollowups.length) {
      window.PreppedToast?.(data.limitations || "Add a concrete technical detail to generate a cross-question.");
      return;
    }
    renderPracticeFollowupItem();
  } catch (error) {
    window.PreppedToast?.(error.message || "Could not generate claim follow-up.");
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function openPracticeSharperBox() {
  const text = ($("#answer-input")?.value || "").trim();
  if (!text) {
    window.PreppedToast?.("Speak or type a draft sentence first to tighten it.");
    return;
  }
  const btn = $("#practice-sharper-btn");
  if (btn) btn.disabled = true;
  try {
    const data = await api("/api/realworld/sharper-retake", {
      method: "POST",
      body: JSON.stringify({ transcript: text }),
    });
    currentPracticeSharper = data;
    const targetEl = $("#practice-sharper-target");
    const changesEl = $("#practice-sharper-changes");
    if (targetEl) targetEl.textContent = data.target_phrasing || text;
    if (changesEl) changesEl.textContent = (data.changes_applied || []).join(" · ");
    $("#practice-sharper-box")?.classList.remove("hidden");
  } catch (error) {
    window.PreppedToast?.(error.message || "Could not prepare sharper phrasing.");
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function saveHabitProposalToMemory(habit, sessionId, btnEl) {
  if (btnEl) btnEl.disabled = true;
  try {
    await api("/api/memory/items", {
      method: "POST",
      body: JSON.stringify({
        item_type: habit.item_type || "phrase",
        front: habit.front,
        back: habit.back,
        source_type: "practice",
        source_id: sessionId || null,
        source_title: habit.source_title || "Speaking practice",
        source_excerpt: habit.source_excerpt || null,
      }),
    });
    if (btnEl) {
      btnEl.textContent = "Saved ✓";
      btnEl.classList.add("is-saved");
    }
    return true;
  } catch (error) {
    const msg = String(error.message || "");
    if (msg.toLowerCase().includes("already exists") && btnEl) {
      btnEl.textContent = "In Memory ✓";
      btnEl.classList.add("is-saved");
      return true;
    }
    if (btnEl) btnEl.disabled = false;
    window.PreppedToast?.(msg || "Could not save habit card.");
    return false;
  }
}

function renderFeedbackHabitsAndSharper(feedback) {
  const habitsCard = $("#feedback-habits-card");
  const habitsList = $("#feedback-habit-proposals");
  const saveAllBtn = $("#feedback-save-all-habits-btn");
  const proposals = Array.isArray(feedback?.habit_proposals) ? feedback.habit_proposals : [];

  if (habitsCard && habitsList) {
    habitsList.replaceChildren();
    if (!proposals.length) {
      habitsCard.classList.add("hidden");
    } else {
      habitsCard.classList.remove("hidden");
      proposals.forEach((habit) => {
        const row = document.createElement("article");
        row.className = "rw-habit-row";
        const copy = document.createElement("div");
        copy.className = "rw-habit-copy";
        const top = document.createElement("div");
        top.className = "rw-habit-meta";
        const chip = document.createElement("span");
        chip.className = "chip " + (habit.item_type === "correction" ? "a" : "t");
        chip.textContent = habit.item_type === "correction" ? "Correction" : "Spoken Habit";
        const reason = document.createElement("span");
        reason.className = "section-help";
        reason.textContent = habit.reason || "";
        top.append(chip, reason);

        const front = document.createElement("strong");
        front.textContent = habit.front;
        const back = document.createElement("p");
        back.className = "section-help";
        back.textContent = habit.back.split("\n\nHindi note:")[0];
        copy.append(top, front, back);

        const saveBtn = document.createElement("button");
        saveBtn.type = "button";
        saveBtn.className = "button button-secondary rw-habit-save-btn";
        saveBtn.textContent = "Save card";
        saveBtn.addEventListener("click", async () => {
          const ok = await saveHabitProposalToMemory(habit, feedback.session_id, saveBtn);
          if (ok) window.PreppedToast?.("Saved habit card to Memory.");
        });

        row.append(copy, saveBtn);
        habitsList.append(row);
      });

      if (saveAllBtn) {
        saveAllBtn.disabled = false;
        saveAllBtn.textContent = "Save all to Memory";
        saveAllBtn.onclick = async () => {
          saveAllBtn.disabled = true;
          const btns = Array.from(habitsList.querySelectorAll(".rw-habit-save-btn"));
          let saved = 0;
          for (let i = 0; i < proposals.length; i += 1) {
            if (await saveHabitProposalToMemory(proposals[i], feedback.session_id, btns[i])) {
              saved += 1;
            }
          }
          saveAllBtn.textContent = "Saved (" + saved + ") ✓";
          window.PreppedToast?.("Saved " + saved + " spoken habit card(s) to FSRS-6 Memory.");
        };
      }
    }
  }

  const sharperCard = $("#feedback-sharper-card");
  const sharper = feedback?.sharper_retake;
  if (sharperCard) {
    if (!sharper || !sharper.target_phrasing) {
      sharperCard.classList.add("hidden");
    } else {
      sharperCard.classList.remove("hidden");
      const targetEl = $("#feedback-sharper-target");
      const changesEl = $("#feedback-sharper-changes");
      const inputEl = $("#feedback-sharper-input");
      const statusEl = $("#feedback-sharper-status");
      if (targetEl) targetEl.textContent = sharper.target_phrasing;
      if (changesEl) changesEl.textContent = (sharper.changes_applied || []).join(" · ");
      if (inputEl) inputEl.value = "";
      if (statusEl) statusEl.textContent = "";
    }
  }
}

$("#phone-screen-toggle")?.addEventListener("click", () => {
  phoneScreenMode = !phoneScreenMode;
  syncPhoneScreenMask(phoneScreenMode);
});
$("#phone-screen-peek-btn")?.addEventListener("click", () => {
  $("#practice-prompt-text-wrap")?.classList.remove("hidden");
  $("#phone-screen-mask")?.classList.add("hidden");
});
$("#practice-probe-claims-btn")?.addEventListener("click", probePracticeClaims);
$("#practice-followup-next-btn")?.addEventListener("click", () => {
  currentFollowupIndex += 1;
  renderPracticeFollowupItem();
});
$("#practice-followup-close-btn")?.addEventListener("click", () => {
  $("#practice-followup-box")?.classList.add("hidden");
});
$("#practice-followup-reply-btn")?.addEventListener("click", () => {
  const q = $("#practice-followup-question")?.textContent || "";
  const ta = $("#answer-input");
  if (!ta) return;
  const prefix = ta.value.trim() ? ta.value.trim() + "\n\nFollow-up (" + q + "): " : "";
  ta.value = prefix;
  ta.dispatchEvent(new Event("input", { bubbles: true }));
  ta.focus();
  $("#practice-followup-box")?.classList.add("hidden");
});

$("#practice-sharper-btn")?.addEventListener("click", openPracticeSharperBox);
$("#practice-sharper-close-btn")?.addEventListener("click", () => {
  $("#practice-sharper-box")?.classList.add("hidden");
});
$("#practice-sharper-check-btn")?.addEventListener("click", async () => {
  const original = ($("#answer-input")?.value || "").trim();
  const retake = ($("#practice-sharper-input")?.value || "").trim();
  const statusEl = $("#practice-sharper-status");
  if (!retake) {
    if (statusEl) statusEl.textContent = "Type or dictate your sharper 1–2 sentence retake above first.";
    return;
  }
  try {
    const res = await api("/api/realworld/sharper-retake", {
      method: "POST",
      body: JSON.stringify({ transcript: original, retake_text: retake }),
    });
    if (statusEl && res.retake_verification) {
      statusEl.textContent = res.retake_verification.verdict_note;
      statusEl.classList.toggle("is-verified", Boolean(res.retake_verification.passed));
    }
  } catch (error) {
    if (statusEl) statusEl.textContent = error.message || "Verification failed.";
  }
});
$("#practice-sharper-apply-btn")?.addEventListener("click", () => {
  const chosen = ($("#practice-sharper-input")?.value || "").trim() || ($("#practice-sharper-target")?.textContent || "").trim();
  const ta = $("#answer-input");
  if (ta && chosen) {
    ta.value = chosen;
    ta.dispatchEvent(new Event("input", { bubbles: true }));
    $("#practice-sharper-box")?.classList.add("hidden");
    window.PreppedToast?.("Updated draft with sharper phrasing.");
  }
});

$("#feedback-sharper-verify-btn")?.addEventListener("click", async () => {
  const target = ($("#feedback-sharper-target")?.textContent || "").trim();
  const retake = ($("#feedback-sharper-input")?.value || "").trim();
  const statusEl = $("#feedback-sharper-status");
  if (!retake) {
    if (statusEl) statusEl.textContent = "Type or speak your tighter 1-sentence phrasing first.";
    return;
  }
  try {
    const res = await api("/api/realworld/sharper-retake", {
      method: "POST",
      body: JSON.stringify({ transcript: target, retake_text: retake }),
    });
    if (statusEl && res.retake_verification) {
      statusEl.textContent = res.retake_verification.verdict_note;
      statusEl.classList.toggle("is-verified", Boolean(res.retake_verification.passed));
    }
  } catch (error) {
    if (statusEl) statusEl.textContent = error.message || "Could not verify phrasing.";
  }
});


function renderFeedbackPrescriptions(feedback) {
  const card = $("#feedback-prescriptions-card");
  const list = $("#feedback-prescriptions-list");
  if (!card || !list) return;
  const items = Array.isArray(feedback?.micro_prescriptions) ? feedback.micro_prescriptions : [];
  list.replaceChildren();
  if (!items.length) {
    card.classList.add("hidden");
    return;
  }
  card.classList.remove("hidden");
  items.forEach((rx) => {
    const row = document.createElement("article");
    row.className = "rw-habit-row";
    const copy = document.createElement("div");
    copy.className = "rw-habit-copy";
    const meta = document.createElement("div");
    meta.className = "rw-habit-meta";
    const chip = document.createElement("span");
    chip.className = "chip t";
    chip.textContent = `${rx.trigger_label || "Targeted drill"} · ${rx.minutes || 3} min`;
    meta.append(chip);
    const title = document.createElement("strong");
    title.textContent = rx.title;
    const reason = document.createElement("p");
    reason.className = "section-help";
    reason.textContent = rx.reason || "";
    copy.append(meta, title, reason);

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "button button-primary rw-habit-save-btn";
    btn.dataset.prescriptionLessonId = rx.lesson_id;
    btn.textContent = "Start 3-min drill →";
    btn.addEventListener("click", () => {
      window.dispatchEvent(new CustomEvent("prepped:start-lesson", { detail: { lessonId: rx.lesson_id } }));
    });
    row.append(copy, btn);
    list.append(row);
  });
}
