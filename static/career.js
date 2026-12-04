(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const MAX_ANSWER_CHARS = 6000;
  const state = { studios: [], selected: null, session: null, currentPrompt: null, simplifiedPrompt: false, clarificationVisible: false, bankCache: {}, bankFilter: "all", recorder: null, stream: null, chunks: [], timer: null, audioUrl: null, audio: null, ttsController: null, ttsRequestId: 0, stt: null, recordingRequestId: 0, recordingPending: false, transcriptionController: null, transcribing: false };
  const viewIds = ["home-view", "practice-view", "feedback-view", "history-view", "learning-view", "career-view", "progress-view"];
  async function api(url, options = {}) {
    const response = await fetch(url, { ...options, headers: { "Content-Type": "application/json", ...(options.headers || {}) } });
    if (response.status === 204) return null;
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Career request failed.");
    return body;
  }
  function status(message, error = false) {
    $("#career-status").textContent = message;
    $("#career-status").classList.toggle("error", error);
  }
  function setCareerStage(stage) {
    const view = $("#career-view");
    if (view) {
      view.dataset.careerStage = stage;
      if (stage !== "mock" && stage !== "warmup") view.classList.remove("career-mock-active");
    }
    $("#career-catalog-stage")?.classList.toggle("hidden", stage !== "studios");
    $("#career-setup")?.classList.toggle("hidden", stage !== "setup");
    $("#career-active")?.classList.toggle("hidden", stage !== "session");
    $("#career-review")?.classList.toggle("hidden", stage !== "review");
    $("#career-projects-stage")?.classList.toggle("hidden", stage !== "projects");
    $("#career-resume-stage")?.classList.toggle("hidden", stage !== "resume");
    $("#career-mock-stage")?.classList.toggle("hidden", stage !== "mock" && stage !== "warmup");
    $("#career-sprint-stage")?.classList.toggle("hidden", stage !== "sprint");
    $("#career-autopsy-stage")?.classList.toggle("hidden", stage !== "autopsy");
    $("#career-peer-stage")?.classList.toggle("hidden", stage !== "peer");
    $("#career-packs-stage")?.classList.toggle("hidden", stage !== "packs");
    $("#career-campus-stage")?.classList.toggle("hidden", stage !== "campus");
    $("#career-screening-stage")?.classList.toggle("hidden", stage !== "screening");
    $("#career-library-stage")?.classList.toggle("hidden", stage !== "library");
    $("#career-programs-stage")?.classList.toggle("hidden", stage !== "programs");
    $("#career-history-stage")?.classList.toggle("hidden", stage !== "history");
    const stageTabs = $("#career-stage-tabs");
    if (stageTabs) {
      stageTabs.classList.toggle("hidden", stage === "session");
      const activeNav = ["history", "projects", "resume", "mock", "warmup", "screening", "library", "programs", "sprint", "autopsy", "peer", "packs", "campus"].includes(stage) ? stage : "studios";
      for (const tab of stageTabs.querySelectorAll("[data-career-nav]")) {
        const on = tab.dataset.careerNav === activeNav;
        tab.classList.toggle("is-active", on);
        tab.setAttribute("aria-selected", String(on));
      }
    }
    window.dispatchEvent(new CustomEvent("prepped:career-stage", { detail: { stage } }));
  }
  window.PreppedCareerStage = setCareerStage;
  function showCareer() {
    stopRecording(true);
    stopPrompt(false);
    window.PreppedVoice?.stopAll();
    window.PreppedApp?.showView("career-view");
    loadWorkspace();
  }
  function showHome() {
    stopRecording(true);
    stopPrompt(false);
    window.PreppedApp?.showView("home-view");
  }
  function make(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined && text !== null) element.textContent = text;
    if (className) element.className = className;
    return element;
  }
  async function loadWorkspace() {
    try {
      const [catalog, history, mocksData] = await Promise.all([
        api("/api/career/studios"),
        api("/api/career/sessions"),
        api("/api/career/mocks").catch(() => ({ mocks: [] })),
      ]);
      state.studios = catalog.studios;
      renderStudios();
      renderHistory(history.sessions, mocksData.mocks || []);
      status("Three interview studios · local practice");
    } catch (error) { status(error.message, true); }
  }
  function renderStudios() {
    const list = $("#career-studio-list");
    list.replaceChildren();
    for (const studio of state.studios) {
      const category = String(studio.category || "career").toLowerCase();
      const studioId = String(studio.id || "").toLowerCase();
      const filterGroup = studioId.includes("technical") || category.includes("computer science") || category.includes("technical")
        ? "technical"
        : studioId.includes("hr") || studioId.includes("behaviour") || category.includes("behaviour") || category.includes("hr")
          ? "hr"
          : "project";
      const card = make("article", null, "career-studio-card");
      card.dataset.studioId = studioId;
      card.dataset.studioCategory = category.replace(/[^a-z0-9_-]/g, "-");
      card.dataset.filterGroup = filterGroup;
      const icon = make("span", category.includes("technical") ? "⌘" : category.includes("hr") || category.includes("behaviour") ? "✦" : "↗", "career-studio-icon");
      icon.setAttribute("aria-hidden", "true");
      card.append(icon);
      card.append(make("span", studio.category.toUpperCase().replace(/[_-]+/g, " "), "career-studio-category"));
      card.append(make("h3", studio.title));
      card.append(make("p", studio.description, "section-help"));
      const meta = make("p", null, "career-studio-meta");
      meta.append(make("span", studio.estimated_minutes + " min"));
      meta.append(make("span", "·"));
      meta.append(make("span", studio.question_count + " per round · " + (studio.bank_question_count || studio.question_count) + "-question bank"));
      card.append(meta);
      const diffRow = make("div", null, "career-studio-modes");
      diffRow.setAttribute("aria-hidden", "true");
      diffRow.append(
        make("span", "Guided", "chip"),
        make("span", "Standard", "chip t"),
        make("span", "Challenging", "chip")
      );
      card.append(diffRow);
      card.append(make("p", studio.skills.join(" · "), "career-studio-skills"));
      const button = make("button", "Start Studio →", "button button-primary career-studio-cta");
      button.type = "button";
      button.setAttribute("aria-label", "Choose " + studio.title);
      button.addEventListener("click", () => selectStudio(studio));
      card.append(button);
      list.append(card);
    }
  }
  const TIER_LABELS = { easy: "Easy", medium: "Medium", bar_raiser: "Bar-Raiser" };

  function buildModelAnswersPanel(modelAnswers, followupTree) {
    if (!modelAnswers) return null;
    const details = make("details", null, "career-model-answers");
    details.append(make("summary", "Compare Weak → Average → Strong spoken transcripts & follow-up tree"));
    const grid = make("div", null, "career-model-grid");
    const levels = [
      ["weak", "Weak (Needs work)", "is-weak"],
      ["average", "Average (Borderline)", "is-average"],
      ["strong", "Strong (Shortlisted)", "is-strong"],
    ];
    for (const [key, label, cls] of levels) {
      const sample = modelAnswers[key];
      if (!sample) continue;
      const col = make("div", null, "career-model-col " + cls);
      col.append(make("span", label, "career-model-badge"));
      col.append(make("blockquote", "“" + sample.transcript + "”", "career-model-quote"));
      if (Array.isArray(sample.callouts) && sample.callouts.length) {
        const ul = make("ul", null, "career-model-callouts");
        for (const callout of sample.callouts) ul.append(make("li", callout));
        col.append(ul);
      }
      grid.append(col);
    }
    details.append(grid);
    if (followupTree?.bar_raiser_probe) {
      const probe = make("div", null, "career-probe-box");
      probe.append(
        make("span", "BAR-RAISER FOLLOW-UP PROBE", "meta-label"),
        make("p", followupTree.bar_raiser_probe, "section-help")
      );
      if (followupTree.if_vague?.prompt) {
        probe.append(
          make("span", "IF ANSWER LACKS " + String(followupTree.if_vague.cue_label || "DETAIL").toUpperCase(), "meta-label"),
          make("p", followupTree.if_vague.prompt, "section-help")
        );
      }
      details.append(probe);
    }
    return details;
  }

  async function renderStudioBank(studio) {
    const filtersEl = $("#career-bank-filters");
    const listEl = $("#career-bank-list");
    if (!filtersEl || !listEl || !studio) return;
    listEl.replaceChildren(make("p", "Loading tiered question bank…", "section-help"));
    try {
      let data = state.bankCache[studio.id];
      if (!data) {
        data = await api("/api/career/studios/" + encodeURIComponent(studio.id) + "/questions");
        state.bankCache[studio.id] = data;
      }
      const counts = data.tier_counts || {};
      filtersEl.replaceChildren();
      const tiers = [
        ["all", "All (" + data.count + ")"],
        ["easy", "Easy (" + (counts.easy || 0) + ")"],
        ["medium", "Medium (" + (counts.medium || 0) + ")"],
        ["bar_raiser", "Bar-Raiser (" + (counts.bar_raiser || 0) + ")"],
      ];
      for (const [key, label] of tiers) {
        const chip = make("button", label, "starter-deck-filter-btn" + (state.bankFilter === key ? " is-active" : ""));
        chip.type = "button";
        chip.setAttribute("role", "tab");
        chip.setAttribute("aria-selected", String(state.bankFilter === key));
        chip.addEventListener("click", () => {
          state.bankFilter = key;
          renderStudioBank(studio);
        });
        filtersEl.append(chip);
      }
      const visible = state.bankFilter === "all"
        ? (data.questions || [])
        : (data.questions || []).filter((q) => q.tier === state.bankFilter);
      listEl.replaceChildren();
      for (const q of visible) {
        const card = make("article", null, "career-bank-item");
        const top = make("div", null, "career-bank-item-head");
        top.append(
          make("span", TIER_LABELS[q.tier] || "Standard", "career-tier-pill is-" + (q.tier || "medium")),
          make("span", q.topic || "Interview prompt", "meta-label")
        );
        card.append(top, make("strong", q.prompt), make("p", q.learning_outcome || "", "section-help"));
        const panel = buildModelAnswersPanel(q.model_answers, q.followup_tree);
        if (panel) card.append(panel);
        listEl.append(card);
      }
    } catch (err) {
      listEl.replaceChildren(make("p", err.message || "Could not load question bank.", "section-help"));
    }
  }

  function selectStudio(studio) {
    state.selected = studio;
    state.bankFilter = "all";
    $("#career-selected-title").textContent = studio.title;
    $("#career-selected-description").textContent = studio.description;
    const tierEl = $("#career-tier");
    const counts = studio.tier_counts || {};
    if (tierEl) {
      tierEl.value = "all";
      const opts = {
        all: "All tiers (" + (studio.bank_question_count || studio.question_count) + " questions)",
        easy: "Easy · Foundations (" + (counts.easy || 0) + ")",
        medium: "Medium · Placement Ready (" + (counts.medium || 0) + ")",
        bar_raiser: "Bar-Raiser · Product SDE-1 (" + (counts.bar_raiser || 0) + ")",
      };
      for (const opt of tierEl.options) {
        if (opts[opt.value]) opt.textContent = opts[opt.value];
      }
    }
    if ($("#career-question-count")) $("#career-question-count").value = "4";
    if ($("#career-selection-mode")) $("#career-selection-mode").value = "core";
    const bankDetails = $("#career-bank-details");
    const bankSummary = $("#career-bank-summary");
    if (bankSummary) {
      bankSummary.textContent = "Browse " + (studio.bank_question_count || studio.question_count) + "-question tiered bank & Weak → Average → Strong model answers";
    }
    if (bankDetails) {
      bankDetails.open = false;
      $("#career-bank-list")?.replaceChildren();
    }
    setCareerStage("setup");
    $("#career-setup")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
  async function startInterview() {
    if (!state.selected) return;
    try {
      const body = {
        studio_id: state.selected.id,
        difficulty: $("#career-difficulty").value,
        tier: $("#career-tier")?.value || "all",
        question_count: Number($("#career-question-count")?.value || 4),
        selection_mode: $("#career-selection-mode")?.value || "core",
      };
      state.session = await api("/api/career/sessions", { method: "POST", body: JSON.stringify(body) });
      setCareerStage("session");
      renderPrompt();
      status("Interview in progress");
    } catch (error) { status(error.message, true); }
  }
  function renderPrompt() {
    const prompt = state.session?.current_prompt;
    if (!prompt) return;
    stopRecording(true);
    stopPrompt(false);
    state.currentPrompt = prompt;
    state.simplifiedPrompt = false;
    state.clarificationVisible = false;
    $("#career-prompt-title").textContent = prompt.prompt;
    $("#career-followup-context").textContent = prompt.context_note || "";
    $("#career-followup-context").classList.toggle("hidden", !prompt.context_note);
    $("#career-simpler-prompt").classList.toggle("hidden", !prompt.simpler_prompt || prompt.simpler_prompt === prompt.prompt);
    $("#career-simpler-prompt").textContent = "Show simpler wording";
    $("#career-simpler-prompt").setAttribute("aria-pressed", "false");
    $("#career-clarify-prompt").classList.toggle("hidden", !prompt.clarification);
    $("#career-clarify-prompt").textContent = "Show prompt hint";
    $("#career-clarify-prompt").setAttribute("aria-expanded", "false");
    $("#career-prompt-help").textContent = prompt.clarification || "";
    $("#career-prompt-help").classList.add("hidden");
    const primary = prompt.turn_type === "primary";
    const current = state.session.answered_primary_count + (primary ? 1 : 0);
    const tierTag = prompt.tier ? " · " + (TIER_LABELS[prompt.tier] || prompt.tier).toUpperCase() : "";
    $("#career-turn-label").textContent = (primary ? "MAIN QUESTION " + current : "FOLLOW-UP · QUESTION " + state.session.answered_primary_count) + tierTag;
    const total = Math.max(1, Number(state.session.primary_question_count) || 1);
    const answered = Math.min(Number(state.session.answered_primary_count) || 0, total);
    const percent = Math.round(answered / total * 100);
    const followup = !primary;
    const progressText = "Main question " + Math.min(current, total) + " of " + total + (followup ? " · follow-up" : "");
    $("#career-progress").textContent = progressText;
    $("#career-progress-track").setAttribute("aria-valuemax", String(total));
    $("#career-progress-track").setAttribute("aria-valuenow", String(answered));
    $("#career-progress-track").setAttribute("aria-valuetext", progressText + (followup ? "; main question progress held while you explore the follow-up" : ""));
    $("#career-progress-fill").style.width = percent + "%";
    $("#career-draft-status").textContent = "Nothing saved for this question yet";
    $("#career-answer").value = "";
    $("#career-answer-error").textContent = "";
    $("#career-voice-status").textContent = "Speak or type. Review and edit any transcript before submitting.";
    renderTurnStepper(total, current, followup);
    renderStudioScaffolding(state.session.studio_id, state.session.difficulty);
    $("#career-answer").focus();
  }

  function renderTurnStepper(total, currentPrimary, isFollowup) {
    const stepper = $("#career-turn-stepper");
    if (!stepper) return;
    stepper.replaceChildren();
    for (let i = 1; i <= total; i += 1) {
      const done = i < currentPrimary;
      const active = i === currentPrimary;
      const pill = make(
        "span",
        "Q" + i + (active ? (isFollowup ? " · Follow-up" : " · Primary") : done ? " ✓" : ""),
        "turn-step-pill" + (active ? " is-active" : done ? " is-done" : "")
      );
      if (active) pill.setAttribute("aria-current", "step");
      stepper.append(pill);
    }
  }

  function renderStudioScaffolding(studioId, difficulty) {
    const cuesEl = $("#career-star-cues");
    const summaryEl = $("#career-star-summary");
    const beatsEl = $("#career-star-beats");
    const pinEl = $("#career-project-pin");
    const pinNotes = $("#career-pin-notes");

    if (cuesEl && beatsEl) {
      const mode = String(difficulty || "standard");
      if (mode === "challenging") {
        cuesEl.classList.add("hidden");
      } else {
        cuesEl.classList.remove("hidden");
        cuesEl.open = mode === "guided";
        if (summaryEl) {
          summaryEl.textContent = mode === "guided"
            ? "Structure cues (Guided · open by default)"
            : "Structure cues (Standard · expand if needed)";
        }
        beatsEl.replaceChildren();
        const cueSets = {
          "hr-behavioural": [
            ["Situation", "Set the team context and constraint in 1–2 sentences."],
            ["Task", "State the specific responsibility or conflict you owned."],
            ["Action", "Use 'I' statements for what you personally decided and executed."],
            ["Result", "Share a truthful outcome and one lesson you kept."],
          ],
          "technical-fundamentals": [
            ["Concept", "Define the core mechanism in plain language first."],
            ["Example", "Walk through one concrete operation or trace step by step."],
            ["Trade-Off", "Contrast memory, latency, or failure-mode downsides."],
          ],
          "project-explanation": [
            ["Problem & User", "Who faced the problem and what changed for them?"],
            ["Personal Ownership", "Separate what you built from the rest of the team."],
            ["Decision & Trade-Off", "Name one rejected alternative and the constraint behind it."],
            ["Verification", "Point to a real test, log, or metric — and one honest limit."],
          ],
        };
        for (const [heading, detail] of cueSets[studioId] || cueSets["project-explanation"]) {
          const line = make("span");
          line.append(make("strong", heading + " — "), document.createTextNode(detail));
          beatsEl.append(line);
        }
      }
    }

    if (pinEl) {
      const showPin = studioId === "project-explanation";
      pinEl.classList.toggle("hidden", !showPin);
      if (showPin && pinNotes && !pinNotes.dataset.bound) {
        pinNotes.dataset.bound = "1";
        try { pinNotes.value = localStorage.getItem("prepped:career_project_pin") || ""; } catch {}
        pinNotes.addEventListener("input", () => {
          try { localStorage.setItem("prepped:career_project_pin", pinNotes.value); } catch {}
        });
      }
    }
  }
  function toggleSimplerPrompt() {
    if (!state.currentPrompt?.simpler_prompt) return;
    state.simplifiedPrompt = !state.simplifiedPrompt;
    $("#career-prompt-title").textContent = state.simplifiedPrompt
      ? state.currentPrompt.simpler_prompt
      : state.currentPrompt.prompt;
    $("#career-simpler-prompt").textContent = state.simplifiedPrompt
      ? "Show original wording" : "Show simpler wording";
    $("#career-simpler-prompt").setAttribute("aria-pressed", String(state.simplifiedPrompt));
  }

  function togglePromptClarification() {
    if (!state.currentPrompt?.clarification) return;
    state.clarificationVisible = !state.clarificationVisible;
    $("#career-prompt-help").classList.toggle("hidden", !state.clarificationVisible);
    $("#career-clarify-prompt").textContent = state.clarificationVisible
      ? "Hide prompt hint" : "Show prompt hint";
    $("#career-clarify-prompt").setAttribute("aria-expanded", String(state.clarificationVisible));
  }

  async function submitAnswer() {
    const answer = $("#career-answer").value.trim();
    if (!answer) { $("#career-answer-error").textContent = "Write or transcribe an answer before continuing."; return; }
    $("#career-submit").disabled = true;
    try {
      state.session = await api("/api/career/sessions/" + state.session.id + "/answers", {
        method: "POST",
        body: JSON.stringify({ answer_text: answer, prompt_variant: state.simplifiedPrompt ? "simplified" : "original" }),
      });
      if (state.session.status === "completed") {
        const feedback = await api("/api/career/sessions/" + state.session.id + "/feedback");
        renderReview(feedback);
        setCareerStage("review");
        await loadHistory();
      } else renderPrompt();
    } catch (error) { $("#career-answer-error").textContent = error.message; }
    finally { $("#career-submit").disabled = false; }
  }
  function renderReview(feedback) {
    $("#career-review-disclaimer").textContent = feedback.disclaimer;
    $("#career-add-plan").disabled = false;
    $("#career-add-plan").textContent = "Add next practice to today's plan";
    const comparison = $("#career-attempt-comparison");
    comparison.replaceChildren();
    const comparisons = feedback.attempt_comparison || [];
    comparison.classList.toggle("hidden", !comparisons.length);
    if (comparisons.length) {
      comparison.append(make("h4", "Compare with your previous attempt"));
      comparison.append(make("p", feedback.comparison_note || "Compare the wording yourself; no improvement score is calculated.", "section-help"));
      for (const item of comparisons) {
        const pair = make("article", null, "career-comparison-card");
        pair.append(make("strong", item.question_id.replace(/-/g, " ") + " · " + item.turn_type));
        pair.append(make("span", "Previous prompt", "meta-label"));
        pair.append(make("p", item.previous_prompt, "section-help"));
        pair.append(make("span", "Previous attempt", "meta-label"));
        pair.append(make("blockquote", item.previous_answer, "career-answer-quote"));
        pair.append(make("span", "Current prompt", "meta-label"));
        pair.append(make("p", item.current_prompt, "section-help"));
        pair.append(make("span", "This attempt", "meta-label"));
        pair.append(make("blockquote", item.current_answer, "career-answer-quote"));
        comparison.append(pair);
      }
    }
    const notes = $("#career-review-notes");
    notes.replaceChildren();
    for (const note of feedback.notes) {
      const card = make("article", null, "career-review-card");
      card.append(make("span", note.turn_type === "primary" ? "MAIN QUESTION" : "FOLLOW-UP", "meta-label"));
      card.append(make("h4", note.prompt));
      card.append(make("blockquote", "“" + note.answer + "”", "career-answer-quote"));
      for (const check of note.checks) {
        const item = make("div", null, "career-check");
        const heading = make("strong", check.criterion + (check.observed ? " · signal found" : " · consider reviewing"));
        item.append(heading);
        if (check.evidence) item.append(make("p", "Evidence: " + check.evidence, "career-evidence"));
        item.append(make("p", check.guidance, "section-help"));
        card.append(item);
      }
      if (note.coaching) {
        const coaching = make("div", null, "notice career-coaching");
        coaching.append(make("strong", "One possible next improvement"));
        coaching.append(make("p", note.coaching.action, "section-help"));
        coaching.append(make("p", note.coaching.basis, "section-help"));
        if (note.coaching.evidence) coaching.append(make("p", "Relevant answer text: " + note.coaching.evidence, "career-evidence"));
        card.append(coaching);
      }
      const save = make("button", "Save answer to learning memory", "button button-quiet");
      save.type = "button";
      save.addEventListener("click", () => {
        document.dispatchEvent(new CustomEvent("prepped:memory-save", { detail: {
          item_type: "example",
          front: note.prompt,
          back: note.answer.slice(0, 2000),
          source_type: "career_interview",
          source_id: state.session?.id || "",
          source_title: state.session?.studio_title || "Career interview",
          source_excerpt: note.answer,
        }}));
      });
      card.append(save);
      if (note.coaching) {
        const saveCoaching = make("button", "Save coaching action to learning memory", "button button-quiet");
        saveCoaching.type = "button";
        saveCoaching.addEventListener("click", () => {
          document.dispatchEvent(new CustomEvent("prepped:memory-save", { detail: {
            item_type: "correction",
            front: ("Next step for: " + note.prompt).slice(0, 240),
            back: note.coaching.action,
            source_type: "career_coaching",
            source_id: state.session?.id || "",
            source_title: state.session?.studio_title || "Career coaching",
            source_excerpt: note.answer,
          }}));
        });
        card.append(saveCoaching);
      }
      if (note.model_answers) {
        const modelPanel = buildModelAnswersPanel(note.model_answers, note.followup_tree);
        if (modelPanel) card.append(modelPanel);
      }
      notes.append(card);
    }
    const steps = $("#career-next-steps");
    steps.replaceChildren(make("strong", "Suggested next steps"));
    const list = make("ul");
    for (const step of feedback.next_steps) list.append(make("li", step));
    steps.append(list);
  }
  function localPlanDate() {
    const now = new Date();
    return [now.getFullYear(), String(now.getMonth() + 1).padStart(2, "0"), String(now.getDate()).padStart(2, "0")].join("-");
  }

  async function addNextPracticeToPlan() {
    if (!state.session?.studio_id) return;
    const button = $("#career-add-plan");
    button.disabled = true;
    const original = button.textContent;
    button.textContent = "Adding to today's plan…";
    try {
      const planDate = localPlanDate();
      let plan = (await api("/api/intelligence/plan?plan_date=" + encodeURIComponent(planDate))).plan;
      if (!plan) {
        plan = (await api("/api/intelligence/plan/generate", {
          method: "POST",
          body: JSON.stringify({ plan_date: planDate, available_minutes: 30 }),
        })).plan;
      }
      const existing = plan.items.find(item =>
        item.item_type === "career_practice" && item.target_id === state.session.studio_id
      );
      let outcome = "added";
      if (existing?.status === "skipped") {
        await api("/api/intelligence/plan/items/" + existing.id, {
          method: "PATCH",
          body: JSON.stringify({ skipped: false }),
        });
        outcome = "restored";
      } else if (existing) {
        outcome = "already-present";
      } else {
        await api("/api/intelligence/plan/items", {
          method: "POST",
          body: JSON.stringify({ plan_date: planDate, item_type: "career_practice", target_id: state.session.studio_id }),
        });
      }
      status(outcome === "already-present"
        ? "This studio is already in today's plan."
        : outcome === "restored"
          ? "Restored this studio to today's plan. Complete a new session to finish it."
          : "Added a new " + state.session.studio_title + " practice to today's plan. Complete a new session to finish it.");
      button.textContent = outcome === "already-present"
        ? "Already in today's plan"
        : outcome === "restored" ? "Restored to today's plan" : "Added to today's plan";
    } catch (error) {
      status(error.message + " You can add this studio from the Progress plan instead.", true);
      button.textContent = original;
    } finally {
      button.disabled = false;
    }
  }

  async function loadHistory() {
    const [result, mocksData] = await Promise.all([
      api("/api/career/sessions"),
      api("/api/career/mocks").catch(() => ({ mocks: [] })),
    ]);
    renderHistory(result.sessions || [], mocksData.mocks || []);
  }
  function renderHistory(sessions, mocks = []) {
    const resumeBanner = $("#career-resume-banner");
    const resumeCopy = $("#career-resume-copy");
    const resumeBtn = $("#career-resume-btn");
    const unfinished = (sessions || []).find((s) => s.status === "in_progress");
    if (resumeBanner && resumeCopy && resumeBtn) {
      if (unfinished) {
        resumeBanner.classList.remove("hidden");
        resumeCopy.replaceChildren();
        resumeCopy.append(
          make("strong", "Unfinished interview: " + unfinished.studio_title + " "),
          document.createTextNode("(" + unfinished.answered_primary_count + " of " + unfinished.primary_question_count + " main questions answered · " + unfinished.difficulty + " pace)")
        );
        resumeBtn.onclick = () => openSession(unfinished.id);
      } else {
        resumeBanner.classList.add("hidden");
      }
    }
    const list = $("#career-history-list");
    list.replaceChildren();
    const unified = [
      ...(sessions || []).map((s) => ({ kind: "studio", created_at: s.created_at || "", data: s })),
      ...(mocks || []).map((m) => ({ kind: "mock", created_at: m.created_at || "", data: m })),
    ].sort((a, b) => String(b.created_at).localeCompare(String(a.created_at)));
    if (!unified.length) {
      list.append(make("p", "No interview sessions or timed mocks yet. Start with any studio or drill above.", "section-help"));
      return;
    }
    const maxVisible = state.showAllCareerHistory ? unified.length : 6;
    for (const entry of unified.slice(0, maxVisible)) {
      const row = make("div", null, "career-history-row");
      const info = make("div", null, "career-history-info");
      const actions = make("div", null, "career-history-actions");
      if (entry.kind === "studio") {
        const session = entry.data;
        info.append(make("strong", session.studio_title));
        info.append(make("p", "Studio · " + new Date(session.created_at).toLocaleString() + " · " + session.status.replace("_", " ") + " · attempt " + session.attempt_number, "section-help"));
        const open = make("button", "Open", "button button-secondary");
        open.type = "button";
        open.dataset.sessionId = session.id;
        open.addEventListener("click", () => openSession(session.id));
        const remove = make("button", "Delete", "button button-quiet button-danger-text");
        remove.type = "button";
        remove.addEventListener("click", async () => {
          if (!window.confirm("Delete this interview and its answers from this device?")) return;
          try { await api("/api/career/sessions/" + session.id, { method: "DELETE" }); await loadHistory(); }
          catch (error) { status(error.message, true); }
        });
        actions.append(open, remove);
      } else {
        const mock = entry.data;
        info.append(make("strong", mock.title + " (" + mock.answered_count + "/" + mock.question_count + " answered)"));
        info.append(make("p", "Timed Mock / Drill · " + new Date(mock.created_at).toLocaleString() + " · " + mock.status.replace("_", " "), "section-help"));
        const openMock = make("button", mock.status === "completed" ? "View debrief" : "Resume mock", "button button-secondary");
        openMock.type = "button";
        openMock.dataset.mockId = mock.id;
        openMock.addEventListener("click", () => window.PreppedOpenMockById?.(mock.id));
        const removeMock = make("button", "Delete", "button button-quiet button-danger-text");
        removeMock.type = "button";
        removeMock.addEventListener("click", async () => {
          if (!window.confirm("Delete this mock round from this device?")) return;
          try { await api("/api/career/mocks/" + encodeURIComponent(mock.id), { method: "DELETE" }); await loadHistory(); }
          catch (error) { status(error.message, true); }
        });
        actions.append(openMock, removeMock);
      }
      row.append(info, actions);
      list.append(row);
    }
    if (unified.length > 6) {
      const toggleBtn = make("button", state.showAllCareerHistory ? "Show fewer rounds" : "Show all rounds (" + unified.length + ")", "button button-quiet career-history-toggle");
      toggleBtn.type = "button";
      toggleBtn.addEventListener("click", () => {
        state.showAllCareerHistory = !state.showAllCareerHistory;
        renderHistory(sessions, mocks);
      });
      list.append(toggleBtn);
    }
  }
  async function openSession(id) {
    try {
      const session = await api("/api/career/sessions/" + id);
      state.session = session;
      state.selected = state.studios.find(item => item.id === session.studio_id) || null;
      if (session.status === "completed") {
        renderReview(await api("/api/career/sessions/" + id + "/feedback"));
        setCareerStage("review");
        $("#career-retry").classList.remove("hidden");
      } else if (session.status === "in_progress") {
        setCareerStage("session");
        renderPrompt();
      } else status("This interview was cancelled.");
      $("#career-active").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) { status(error.message, true); }
  }
  async function retryInterview() {
    if (!state.session) return;
    try {
      state.session = await api("/api/career/sessions/" + state.session.id + "/retry", { method: "POST" });
      setCareerStage("session");
      renderPrompt();
      await loadHistory();
    } catch (error) { status(error.message, true); }
  }
  function stopPrompt(announce = true) {
    state.ttsRequestId += 1;
    state.ttsController?.abort();
    state.ttsController = null;
    if (state.audio) {
      state.audio.pause();
      state.audio.currentTime = 0;
      state.audio = null;
    }
    if (state.audioUrl) {
      URL.revokeObjectURL(state.audioUrl);
      state.audioUrl = null;
    }
    if (announce) $("#career-voice-status").textContent = "Prompt playback stopped.";
  }
  function careerTtsRequestIsCurrent(requestId) {
    return requestId === state.ttsRequestId &&
      !$("#career-view").classList.contains("hidden") &&
      !$("#career-active").classList.contains("hidden");
  }
  async function playPrompt() {
    const text = $("#career-prompt-title").textContent;
    stopPrompt(false);
    const requestId = ++state.ttsRequestId;
    const controller = new AbortController();
    state.ttsController = controller;
    $("#career-voice-status").textContent = "Preparing the local spoken prompt…";
    try {
      const response = await fetch("/api/voice/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, speed: Number(window.PreppedPrefs?.ttsSpeed || 1.0) }),
        signal: controller.signal,
      });
      if (!response.ok) {
        const body = await response.json().catch(() => ({}));
        throw new Error(body.detail || "Local speech playback is unavailable. Read the prompt instead.");
      }
      const blob = await response.blob();
      if (!careerTtsRequestIsCurrent(requestId) || controller.signal.aborted) return;
      state.audioUrl = URL.createObjectURL(blob);
      state.audio = new Audio(state.audioUrl);
      state.audio.onended = () => {
        if (careerTtsRequestIsCurrent(requestId)) $("#career-voice-status").textContent = "Prompt finished. Use Replay to hear it again.";
      };
      state.audio.onerror = () => {
        if (careerTtsRequestIsCurrent(requestId)) $("#career-voice-status").textContent = "Prompt audio could not be played. Read the prompt instead.";
      };
      await state.audio.play();
      if (careerTtsRequestIsCurrent(requestId)) $("#career-voice-status").textContent = "Playing the prompt using the configured local voice engine.";
    } catch (error) {
      if (error.name !== "AbortError" && careerTtsRequestIsCurrent(requestId)) {
        $("#career-voice-status").textContent = error.message + " Read the prompt instead.";
      }
    } finally {
      if (state.ttsController === controller) state.ttsController = null;
    }
  }
  function careerRecordingRequestIsCurrent(requestId) {
    return requestId === state.recordingRequestId &&
      !$("#career-view").classList.contains("hidden") &&
      !$("#career-active").classList.contains("hidden");
  }

  async function startRecording() {
    if (state.recorder || state.recordingPending || state.transcribing) return;
    const requestId = ++state.recordingRequestId;
    state.recordingPending = true;
    if (!state.stt) {
      try {
        state.stt = (await api("/api/voice/status")).stt || null;
      } catch (error) {
        if (careerRecordingRequestIsCurrent(requestId)) {
          state.recordingPending = false;
          $("#career-voice-status").textContent = error.message + " Type your answer instead.";
        }
        return;
      }
    }
    if (!careerRecordingRequestIsCurrent(requestId)) return;
    if (state.stt && !state.stt.available) {
      state.recordingPending = false;
      $("#career-voice-status").textContent = (state.stt.detail || "Speech transcription is unavailable.") + " Type your answer instead.";
      return;
    }
    if (state.stt?.engine === "groq-whisper") {
      $("#career-voice-status").textContent = "Remote transcription is enabled: after recording, audio is sent to Groq Whisper. Prepped does not retain the raw recording. Continue only with a non-sensitive answer; text entry is available instead.";
    } else {
      $("#career-voice-status").textContent = "Local speech transcription is selected. Prepped does not retain the raw recording. Text entry is available instead.";
    }
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      state.recordingPending = false;
      $("#career-voice-status").textContent = "Microphone recording is unavailable in this browser. Type your answer instead.";
      return;
    }
    let stream = null;
    try {
      $("#career-voice-status").textContent = "Requesting microphone permission…";
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!careerRecordingRequestIsCurrent(requestId)) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      state.recordingPending = false;
      state.stream = stream;
      const options = {};
      if (MediaRecorder.isTypeSupported("audio/webm;codecs=opus")) options.mimeType = "audio/webm;codecs=opus";
      state.recorder = new MediaRecorder(stream, options);
      const recorder = state.recorder;
      state.chunks = [];
      recorder.ondataavailable = event => {
        if (requestId === state.recordingRequestId && event.data.size) state.chunks.push(event.data);
      };
      recorder.onstop = () => {
        if (state.recorder === recorder) state.recorder = null;
        void transcribeRecording(requestId);
      };
      recorder.onerror = () => {
        if (requestId !== state.recordingRequestId) return;
        if (careerRecordingRequestIsCurrent(requestId)) {
          $("#career-voice-status").textContent = "Recording failed. Try again or type your answer instead.";
        }
        stopRecording(true);
      };
      recorder.start();
      $("#career-record").disabled = true;
      $("#career-stop-record").disabled = false;
      $("#career-voice-status").textContent = "Recording… up to 60 seconds. Stop when you are ready. Raw audio is not saved by Prepped.";
      state.timer = window.setTimeout(() => stopRecording(false), 60000);
    } catch (error) {
      stream?.getTracks().forEach(track => track.stop());
      if (state.stream === stream) state.stream = null;
      if (requestId === state.recordingRequestId) {
        state.recordingPending = false;
        state.recorder = null;
        state.chunks = [];
        if (careerRecordingRequestIsCurrent(requestId)) {
          $("#career-voice-status").textContent = (error.message || "Microphone permission was not available.") + " You can type instead.";
        }
      }
    }
  }

  function releaseStream() {
    if (state.stream) state.stream.getTracks().forEach(track => track.stop());
    state.stream = null;
  }

  function stopRecording(discard = false) {
    if (state.timer) clearTimeout(state.timer);
    state.timer = null;
    if (state.recordingPending || discard) {
      state.recordingRequestId += 1;
      state.recordingPending = false;
    }
    if (discard) {
      state.transcriptionController?.abort();
      state.transcriptionController = null;
      state.transcribing = false;
      state.chunks = [];
    }
    if (!state.recorder) {
      releaseStream();
      if (discard) {
        $("#career-record") && ($("#career-record").disabled = false);
        $("#career-stop-record") && ($("#career-stop-record").disabled = true);
      }
      return;
    }
    const recorder = state.recorder;
    releaseStream();
    if (discard) {
      state.recorder = null;
      state.chunks = [];
      recorder.onstop = null;
    }
    if (recorder.state !== "inactive") recorder.stop();
    else state.recorder = null;
    $("#career-record").disabled = false;
    $("#career-stop-record").disabled = true;
  }

  async function transcribeRecording(requestId) {
    if (!careerRecordingRequestIsCurrent(requestId)) {
      state.chunks = [];
      return;
    }
    const chunks = state.chunks;
    state.chunks = [];
    const blob = new Blob(chunks, { type: chunks[0]?.type || "audio/webm" });
    if (!blob.size) {
      $("#career-voice-status").textContent = "No audio captured. Type your answer instead.";
      $("#career-record").disabled = false;
      return;
    }
    state.transcribing = true;
    state.transcriptionController = new AbortController();
    $("#career-record").disabled = true;
    $("#career-voice-status").textContent = "Transcribing… review and edit the text before submitting.";
    try {
      const response = await fetch("/api/voice/transcribe", {
        method: "POST",
        headers: { "Content-Type": blob.type },
        body: blob,
        signal: state.transcriptionController.signal,
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || "Transcription failed.");
      if (!careerRecordingRequestIsCurrent(requestId)) return;
      const transcript = String(body.text || "").trim();
      if (!transcript) {
        $("#career-voice-status").textContent = "No speech was recognised. Try again or type your answer instead.";
        return;
      }
      const field = $("#career-answer");
      const combined = (field.value.trim() ? field.value.trim() + "\n" : "") + transcript;
      const truncated = combined.length > MAX_ANSWER_CHARS;
      field.value = combined.slice(0, MAX_ANSWER_CHARS);
      field.dispatchEvent(new Event("input", { bubbles: true }));
      field.focus();
      field.setSelectionRange(field.value.length, field.value.length);
      $("#career-voice-status").textContent = truncated
        ? "Transcript added, but it was cut at the 6,000-character limit. Edit before submitting."
        : "Transcript added. Edit recognition errors before submitting.";
    } catch (error) {
      if (error.name !== "AbortError" && careerRecordingRequestIsCurrent(requestId)) {
        $("#career-voice-status").textContent = error.message + " You can type your answer instead.";
      }
    } finally {
      if (requestId === state.recordingRequestId) {
        state.transcribing = false;
        state.transcriptionController = null;
        if (careerRecordingRequestIsCurrent(requestId)) $("#career-record").disabled = false;
      }
    }
  }

  window.addEventListener("prepped:viewchange", event => {
    if (event.detail?.view !== "career-view") {
      stopRecording(true);
      stopPrompt(false);
    }
  });
  window.addEventListener("pagehide", () => {
    stopRecording(true);
    stopPrompt(false);
  });

  async function refreshVoiceStatus() {
    try {
      const result = await api("/api/voice/status");
      state.stt = result.stt || null;
      const detail = result.stt?.detail || "Text answers are available.";
      $("#career-voice-status").textContent = detail + " Transcript text can be edited before submission.";
    } catch (_) { /* text entry remains available */ }
  }
  function init() {
    $("#career-toggle").addEventListener("click", showCareer);
    $("#career-home").addEventListener("click", showHome);
    $("#career-start").addEventListener("click", startInterview);
    $("#career-submit").addEventListener("click", submitAnswer);
    $("#career-answer").addEventListener("input", () => {
      $("#career-draft-status").textContent = $("#career-answer").value.trim()
        ? "Draft in progress · not saved"
        : "Nothing saved for this question yet";
    });
    $("#career-speak").addEventListener("click", playPrompt);
    $("#career-simpler-prompt").addEventListener("click", toggleSimplerPrompt);
    $("#career-clarify-prompt").addEventListener("click", togglePromptClarification);
    $("#career-replay").addEventListener("click", playPrompt);
    $("#career-stop-speak").addEventListener("click", () => stopPrompt(true));
    $("#career-add-plan").addEventListener("click", addNextPracticeToPlan);
    $("#career-record").addEventListener("click", startRecording);
    $("#career-stop-record").addEventListener("click", () => stopRecording(false));
    $("#career-setup-back")?.addEventListener("click", () => setCareerStage("studios"));
    $("#career-bank-details")?.addEventListener("toggle", (event) => {
      if (event.currentTarget.open && state.selected) renderStudioBank(state.selected);
    });
    $("#career-specialized-strip")?.addEventListener("click", (event) => {
      const btn = event.target.closest("[data-special-studio]");
      if (!btn) return;
      const targetKey = btn.dataset.specialStudio;
      const map = {
        dsa: "#dsa-think-aloud-btn",
        sd: "#system-design-btn",
        gd: "#gd-studio-start-btn",
        viva: "#btech-viva-btn",
      };
      setCareerStage("mock");
      const trigger = map[targetKey] ? $(map[targetKey]) : null;
      if (trigger) trigger.click();
    });
        $("#career-stage-tabs")?.addEventListener("click", (event) => {
      const tab = event.target.closest("[data-career-nav]");
      if (!tab) return;
      const target = tab.dataset.careerNav || "studios";
      setCareerStage(target);
      if (target === "history" || target === "studios") loadHistory();
    });
    $("#career-exit").addEventListener("click", async () => {
      if (state.session?.status === "in_progress" && window.confirm("Leave this interview? Your saved answers remain in history and you can resume later.")) {
        stopRecording(true);
        setCareerStage("history");
        status("Interview saved. Resume it from History.");
        await loadHistory();
      }
    });
    const leaveActiveRoundTo = async (targetStage) => {
      stopRecording(true);
      stopPrompt(false);
      setCareerStage(targetStage);
      status("Round saved locally. You can resume it anytime from Studios or History.");
      if (targetStage === "history" || targetStage === "studios") await loadHistory();
    };
    $("#career-active-exit-top")?.addEventListener("click", () => leaveActiveRoundTo("history"));
    $("#career-active-switch-mock")?.addEventListener("click", () => leaveActiveRoundTo("mock"));
    $("#career-active-switch-studios")?.addEventListener("click", () => leaveActiveRoundTo("studios"));
    $("#career-back").addEventListener("click", () => {
      setCareerStage("studios");
      $("#career-studio-list")?.scrollIntoView({ behavior: "smooth" });
    });
    $("#career-retry").addEventListener("click", retryInterview);
    $("#career-refresh").addEventListener("click", loadHistory);
    window.addEventListener("beforeunload", () => { stopRecording(true); if (state.audio) state.audio.pause(); if (state.audioUrl) URL.revokeObjectURL(state.audioUrl); });
    refreshVoiceStatus();
  }
  document.addEventListener("DOMContentLoaded", init);
})();