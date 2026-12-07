(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const state = { catalog: null, progress: null, diagnostic: null, attempt: null, busy: false, voiceStatus: null,
    recorder: null, stream: null, chunks: [], recordTimer: null, discardRecording: false, transcribing: false, listeningAudio: null, audioUrl: null, recordingRequestId: 0, recordingPending: false, transcriptionController: null, selectedTrackId: null, previewLessonId: null, showAllResume: false, showAllRecommended: false };
  const viewIds = ["home-view", "practice-view", "feedback-view", "history-view", "learning-view", "memory-view", "career-view", "progress-view", "profile-view"];

  async function request(url, options = {}) {
    const response = await fetch(url, {
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "The learning request failed.");
    return body;
  }

  window.addEventListener("prepped:open-learning-source", async event => {
    const attemptId = event.detail?.attemptId;
    if (typeof attemptId !== "string" || !attemptId) return;
    if ($("#learning-view").classList.contains("hidden")) showLearning();
    try {
      const attempt = await request("/api/learning/attempts/" + encodeURIComponent(attemptId));
      renderAttempt(attempt);
    } catch (error) {
      $("#learning-status").textContent = error.message;
    }
  });

  function showLearning() {
    window.PreppedVoice?.stopAll();
    stopLearningRecording(true);
    stopListeningAudio();
    $("#global-status")?.classList.add("hidden");
    window.PreppedApp?.showView("learning-view");
    loadWorkspace();
  }

  function showHome() {
    stopLearningRecording(true);
    stopListeningAudio();
    $("#learning-runner")?.classList.add("hidden");
    $("#global-status")?.classList.remove("hidden");
    window.PreppedApp?.showView("home-view");
  }

  function makeButton(label, lessonId, className = "button button-secondary", disabled = false) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = className;
    button.textContent = label;
    button.dataset.lessonId = lessonId;
    button.disabled = disabled;
    button.addEventListener("click", () => startLesson(lessonId));
    return button;
  }

  function renderRecommendations(recommendations, progress) {
    const completed = new Set(progress.completed_lesson_ids || []);
    const lessons = new Map((state.catalog?.tracks || []).flatMap((track) => track.lessons.map((lesson) => [lesson.id, lesson])));
    const humanizeSlugs = (text) => {
      if (!text) return "";
      const map = {
        hr_interviews: "HR interviews",
        technical_interviews: "technical interviews",
        project_explanation: "project explanation",
        speaking_fluency: "speaking fluency",
        professional_communication: "professional communication",
        placement_interviews: "placement interviews",
        english_fluency: "English fluency",
        project_communication: "project communication",
      };
      return String(text).replace(/\b[a-z]+_[a-z_]+\b/g, (slug) => map[slug] || slug.replaceAll("_", " "));
    };
    $("#learning-route-title").textContent = recommendations.track_title;
    $("#learning-route-goal").textContent = humanizeSlugs(recommendations.goal);
    $("#learning-route-description").textContent = recommendations.track_description;
    $("#learning-route-note").textContent = humanizeSlugs(recommendations.note);
    const container = $("#learning-recommendations");
    container.replaceChildren();
    const allItems = recommendations.items || [];
    const ordered = [
      ...allItems.filter((item) => !completed.has(item.lesson_id)),
      ...allItems.filter((item) => completed.has(item.lesson_id)),
    ];
    const visibleItems = state.showAllRecommended ? ordered : ordered.slice(0, 2);
    for (const item of visibleItems) {
      const card = document.createElement("article");
      card.className = "learning-card";
      const isDone = completed.has(item.lesson_id);
      const topRow = document.createElement("div");
      topRow.className = "learning-card-top";
      const meta = document.createElement("span");
      meta.className = "meta-label";
      meta.textContent = "ABOUT " + item.estimated_minutes + " MIN";
      const badge = document.createElement("span");
      badge.className = isDone ? "chip g" : "chip t";
      badge.textContent = isDone ? "Completed" : "Up next";
      topRow.append(meta, badge);
      const heading = document.createElement("h4");
      heading.textContent = item.title;
      const description = document.createElement("p");
      description.textContent = item.summary;
      const why = document.createElement("p");
      why.className = "learning-why";
      why.textContent = humanizeSlugs(item.why);
      const lesson = lessons.get(item.lesson_id);
      const missing = (lesson?.prerequisites || []).filter((id) => !completed.has(id));
      const action = makeButton(isDone ? "Practise again →" : "Start lesson →",
        item.lesson_id, "button button-primary");
      card.append(topRow, heading, description, why, action);
      if (missing.length) {
        const prerequisite = document.createElement("p");
        prerequisite.className = "learning-prerequisite";
        prerequisite.textContent = "Suggested first: " + missing.map((id) => lessons.get(id)?.title || id.replaceAll("-", " ")).join(", ") + ". You can still open this lesson now.";
        card.append(prerequisite);
      }
      container.append(card);
    }
    const existingToggle = document.getElementById("learning-rec-toggle");
    if (existingToggle) existingToggle.remove();
    if (ordered.length > 2) {
      const toggleBtn = document.createElement("button");
      toggleBtn.id = "learning-rec-toggle";
      toggleBtn.type = "button";
      toggleBtn.className = "button button-quiet learning-rec-toggle";
      toggleBtn.textContent = state.showAllRecommended
        ? "Show fewer recommendations"
        : "Show all recommended (" + ordered.length + ")";
      toggleBtn.addEventListener("click", () => {
        state.showAllRecommended = !state.showAllRecommended;
        renderRecommendations(recommendations, progress);
      });
      container.after(toggleBtn);
    }
  }

  function renderTracks(tracks, progress) {
    tracks = tracks.filter((track) => track.id !== "starting-point-check");
    const container = $("#learning-track-list");
    const tabsContainer = $("#learning-track-tabs");
    const completed = new Set(progress.completed_lesson_ids || []);
    const titles = Object.fromEntries(tracks.flatMap((track) => track.lessons.map((lesson) => [lesson.id, lesson.title])));
    const units = new Map((state.catalog?.units || []).map((unit) => [unit.id, unit]));
    const levels = new Map((state.catalog?.levels || []).map((level) => [level.id, level]));
    if (!state.selectedTrackId || !tracks.some((t) => t.id === state.selectedTrackId)) {
      const recId = state.catalog?.recommendations?.track_id;
      state.selectedTrackId = tracks.some((t) => t.id === recId) ? recId : (tracks[0]?.id || null);
    }

    if (tabsContainer) {
      tabsContainer.replaceChildren();
      for (const track of tracks) {
        const done = track.lessons.filter((lesson) => completed.has(lesson.id)).length;
        const tab = document.createElement("button");
        tab.type = "button";
        tab.role = "tab";
        tab.dataset.trackId = track.id;
        const isActive = track.id === state.selectedTrackId;
        tab.className = "seg-tab" + (isActive ? " is-active" : "");
        tab.setAttribute("aria-selected", String(isActive));
        tab.textContent = track.title + " (" + done + "/" + track.lessons.length + ")";
        tab.addEventListener("click", () => {
          state.selectedTrackId = track.id;
          renderTracks(tracks, progress);
        });
        tabsContainer.append(tab);
      }
    }

    container.replaceChildren();
    for (const track of tracks) {
      const isSelected = track.id === state.selectedTrackId;
      const section = document.createElement("section");
      section.className = "learning-track" + (isSelected ? "" : " hidden");
      section.dataset.trackId = track.id;
      const heading = document.createElement("h4");
      heading.textContent = track.title;
      const level = document.createElement("span");
      level.className = "meta-label";
      level.textContent = levels.get(track.level_id)?.title || "Curriculum";
      const description = document.createElement("p");
      description.textContent = track.description;
      const trackDone = track.lessons.filter((lesson) => completed.has(lesson.id)).length;
      const trackProgress = document.createElement("div");
      trackProgress.className = "learning-track-progress";
      const trackProgressLabel = document.createElement("span");
      trackProgressLabel.textContent = trackDone + " of " + track.lessons.length + " lessons completed";
      const trackProgressBar = document.createElement("div");
      trackProgressBar.className = "learning-track-progressbar";
      trackProgressBar.setAttribute("role", "progressbar");
      trackProgressBar.setAttribute("aria-label", track.title + " completion");
      trackProgressBar.setAttribute("aria-valuemin", "0");
      trackProgressBar.setAttribute("aria-valuemax", "100");
      const trackPercent = track.lessons.length ? Math.round((trackDone / track.lessons.length) * 100) : 0;
      trackProgressBar.setAttribute("aria-valuenow", String(trackPercent));
      const trackProgressFill = document.createElement("span");
      trackProgressFill.style.width = trackPercent + "%";
      trackProgressBar.append(trackProgressFill);
      trackProgress.append(trackProgressLabel, trackProgressBar);
      const list = document.createElement("div");
      list.className = "learning-track-units";

      const validUnitIds = (track.unit_ids || []).filter((uid) => {
        const u = units.get(uid);
        return u && track.lessons.some((l) => l.unit_id === uid);
      });
      const firstUnfinishedUnitId = validUnitIds.find((uid) =>
        track.lessons.some((l) => l.unit_id === uid && !completed.has(l.id))
      ) || validUnitIds[0];

      validUnitIds.forEach((unitId, unitIndex) => {
        const unit = units.get(unitId);
        const adaptive = window.PreppedAdaptiveLevel || {};
        if (adaptive.hideBeginnerClutter && Number(adaptive.level || 1) >= 2 && unit.level_id === "foundation") {
          return;
        }
        const activeFilter = state.lessonFilter || "all";
        const allUnitLessons = track.lessons.filter((lesson) => lesson.unit_id === unitId);
        const activeSkill = state.skillFilter || "all";
        const lessons = allUnitLessons.filter((lesson) => {
          if (activeSkill !== "all" && !(lesson.skill_ids || []).includes(activeSkill)) return false;
          if (activeFilter === "unfinished") return !completed.has(lesson.id);
          if (activeFilter === "quick") return (lesson.estimated_minutes || 8) <= 5;
          return true;
        });
        if (!lessons.length) return;
        const unitDone = lessons.filter((l) => completed.has(l.id)).length;
        const unitComplete = lessons.length > 0 && unitDone === lessons.length;
        const unitPercent = lessons.length ? Math.round((unitDone / lessons.length) * 100) : 0;
        const unitSection = document.createElement("details");
        unitSection.className = "learning-unit" + (unitComplete ? " is-complete" : "");
        unitSection.dataset.unitId = unitId;
        if (unitId === firstUnfinishedUnitId) unitSection.open = true;

        const summaryEl = document.createElement("summary");
        summaryEl.className = "learning-unit-summary";
        const leftGroup = document.createElement("div");
        leftGroup.className = "unit-summary-left";
        const stepCircle = document.createElement("span");
        stepCircle.className = "unit-step-badge" + (unitComplete ? " is-complete" : unitDone > 0 ? " is-active" : "");
        stepCircle.setAttribute("aria-hidden", "true");
        stepCircle.textContent = unitComplete ? "✓" : String(unitIndex + 1).padStart(2, "0");
        const unitHeading = document.createElement("h5");
        unitHeading.textContent = unit.title;
        const stageMap = { foundation: "Stage 1 · Foundation", developing: "Stage 2 · Developing", interview_ready: "Stage 3 · Placement-Ready" };
        const stageChip = document.createElement("span");
        stageChip.className = "chip unit-stage-chip";
        stageChip.textContent = stageMap[unit.level_id] || levels.get(unit.level_id)?.title || "Stage";
        leftGroup.append(stepCircle, unitHeading, stageChip);

        const rightGroup = document.createElement("div");
        rightGroup.className = "unit-summary-right";
        const miniBar = document.createElement("span");
        miniBar.className = "unit-mini-bar";
        miniBar.setAttribute("aria-hidden", "true");
        const miniFill = document.createElement("i");
        miniFill.style.width = unitPercent + "%";
        miniBar.append(miniFill);
        const unitBadge = document.createElement("span");
        unitBadge.className = "chip" + (unitComplete ? " g" : unitDone > 0 ? " t" : "");
        unitBadge.textContent = unitDone + " / " + lessons.length + " done";
        rightGroup.append(miniBar, unitBadge);
        summaryEl.append(leftGroup, rightGroup);

        const unitBody = document.createElement("div");
        unitBody.className = "learning-unit-body";
        const unitDescription = document.createElement("p");
        unitDescription.className = "learning-unit-description";
        unitDescription.textContent = unit.description;
        const outcomes = document.createElement("ul");
        outcomes.className = "learning-unit-outcomes";
        outcomes.setAttribute("aria-label", unit.title + " outcomes");
        for (const outcome of unit.learning_outcomes || []) {
          const item = document.createElement("li");
          item.textContent = outcome;
          outcomes.append(item);
        }
        const cards = document.createElement("div");
        cards.className = "learning-card-list";
        for (const lesson of lessons) {
          const card = document.createElement("article");
          card.className = "learning-card compact";
          const title = document.createElement("h6");
          title.textContent = lesson.title;
          const summary = document.createElement("p");
          summary.textContent = lesson.summary;
          const meta = document.createElement("span");
          meta.className = "meta-label";
          meta.textContent = (completed.has(lesson.id) ? "COMPLETED · " : "") +
            lesson.exercise_count + " EXERCISES · " + lesson.estimated_minutes + " MIN";
          const missing = (lesson.prerequisites || []).filter((id) => !completed.has(id));
          const prerequisite = document.createElement("p");
          prerequisite.className = "learning-prerequisite";
          prerequisite.textContent = missing.length
            ? "Suggested first: " + missing.map((id) => titles[id] || id.replaceAll("-", " ")).join(", ") + ". This lesson is still open."
            : (completed.has(lesson.id) ? "You can repeat this lesson at any time." : "Ready to start.");
          const cardActions = document.createElement("div");
          cardActions.className = "learning-card-actions";
          const openBtn = makeButton(
            completed.has(lesson.id) ? "Practise again" : "Open lesson",
            lesson.id,
            completed.has(lesson.id) ? "button button-secondary" : "button button-primary"
          );
          const previewBtn = document.createElement("button");
          previewBtn.type = "button";
          previewBtn.className = "button button-quiet learn-preview-trigger";
          previewBtn.textContent = "Preview";
          previewBtn.addEventListener("click", (e) => {
            e.stopPropagation();
            state.previewLessonId = lesson.id;
            renderLessonPreview(lesson, completed);
            for (const c of container.querySelectorAll(".learning-card.is-previewed")) {
              c.classList.remove("is-previewed");
            }
            card.classList.add("is-previewed");
          });
          cardActions.append(openBtn, previewBtn);
          if (state.previewLessonId === lesson.id) card.classList.add("is-previewed");
          card.append(meta, title, summary, prerequisite, cardActions);
          cards.append(card);
        }
        unitBody.append(unitDescription, outcomes, cards);
        unitSection.append(summaryEl, unitBody);
        list.append(unitSection);
      });
      section.append(heading, level, description, trackProgress, list);
      container.append(section);
    }

    const activeTrack = tracks.find((t) => t.id === state.selectedTrackId) || tracks[0];
    if (activeTrack && activeTrack.lessons.length) {
      const chosen =
        activeTrack.lessons.find((l) => l.id === state.previewLessonId) ||
        activeTrack.lessons.find((l) => !completed.has(l.id)) ||
        activeTrack.lessons[0];
      state.previewLessonId = chosen.id;
      renderLessonPreview(chosen, completed);
    }
  }

  function renderLessonPreview(lesson, completed) {
    const titleEl = $("#learn-preview-title");
    const metaEl = $("#learn-preview-meta");
    const bodyEl = $("#learn-preview-body");
    const startBtn = $("#learn-preview-start-btn");
    if (!titleEl || !metaEl || !bodyEl || !startBtn || !lesson) return;

    const isDone = completed.has(lesson.id);
    titleEl.textContent = lesson.title;
    metaEl.textContent =
      (lesson.estimated_minutes || 6) + " min · " +
      (lesson.exercise_count || (lesson.exercises || []).length) + " exercises · " +
      (isDone ? "Completed" : "Ready to practise");

    bodyEl.replaceChildren();
    const firstEx = Array.isArray(lesson.exercises) && lesson.exercises.length ? lesson.exercises[0] : null;
    if (firstEx && firstEx.prompt) {
      const promptP = document.createElement("p");
      promptP.className = "learn-preview-prompt";
      promptP.textContent = firstEx.prompt;
      bodyEl.append(promptP);
    } else if (lesson.summary) {
      const sumP = document.createElement("p");
      sumP.className = "learn-preview-prompt";
      sumP.textContent = lesson.summary;
      bodyEl.append(sumP);
    }

    const opts = Array.isArray(firstEx?.options) ? firstEx.options : [];
    if (opts.length) {
      const cap = document.createElement("span");
      cap.className = "meta-label learn-preview-subcap";
      cap.textContent = "SAMPLE EXERCISE PREVIEW · CLICK ANY OPTION TO LAUNCH";
      bodyEl.append(cap);
      const list = document.createElement("div");
      list.className = "learn-preview-choices";
      opts.slice(0, 4).forEach((opt, idx) => {
        const row = document.createElement("button");
        row.type = "button";
        row.className = "learn-preview-choice-pill is-launchable";
        const keycap = document.createElement("span");
        keycap.className = "learn-preview-keycap";
        keycap.textContent = String(idx + 1);
        const text = document.createElement("span");
        text.textContent = typeof opt === "string" ? opt : (opt.label || opt.text || "");
        row.append(keycap, text);
        row.addEventListener("click", () => startLesson(lesson.id));
        list.append(row);
      });
      bodyEl.append(list);
    } else if (Array.isArray(lesson.learning_outcomes) && lesson.learning_outcomes.length) {
      const list = document.createElement("div");
      list.className = "learn-preview-choices";
      lesson.learning_outcomes.slice(0, 4).forEach((outText, idx) => {
        const row = document.createElement("div");
        row.className = "learn-preview-choice-pill";
        const keycap = document.createElement("span");
        keycap.className = "learn-preview-keycap";
        keycap.textContent = String(idx + 1);
        const text = document.createElement("span");
        text.textContent = outText;
        row.append(keycap, text);
        list.append(row);
      });
      bodyEl.append(list);
    }

    startBtn.disabled = false;
    startBtn.dataset.previewLessonId = lesson.id;
    startBtn.textContent = isDone ? "Practise Lesson Again →" : "Continue Lesson →";
  }

  function renderSkills(skills) {
    const skillSelect = $("#learning-skill-filter");
    if (skillSelect && Array.isArray(skills)) {
      const currentVal = state.skillFilter || "all";
      skillSelect.replaceChildren();
      const allOpt = document.createElement("option");
      allOpt.value = "all";
      allOpt.textContent = "All " + skills.length + " skills";
      skillSelect.append(allOpt);
      for (const sk of skills) {
        const opt = document.createElement("option");
        opt.value = sk.id;
        opt.textContent = sk.title;
        if (sk.id === currentVal) opt.selected = true;
        skillSelect.append(opt);
      }
    }
    const container = $("#learning-skill-list");
    container.replaceChildren();
    for (const skill of skills) {
      const card = document.createElement("article");
      card.className = "learning-skill";
      const heading = document.createElement("h4");
      heading.textContent = skill.title;
      const status = document.createElement("span");
      status.className = "learning-skill-status " + skill.status;
      status.textContent = skill.status;
      const description = document.createElement("p");
      description.textContent = skill.description;
      const progress = document.createElement("p");
      progress.className = "meta-label";
      progress.textContent = skill.completed_lessons + " completed lessons · " + skill.available_lessons + " available lessons";
      card.append(heading, status, description, progress);
      if (skill.outcomes?.length) {
        const list = document.createElement("ul");
        for (const outcome of skill.outcomes) {
          const item = document.createElement("li");
          item.textContent = outcome;
          list.append(item);
        }
        card.append(list);
      }
      container.append(card);
    }
  }

  function renderDiagnostic(diagnostic) {
    state.diagnostic = diagnostic;
    const button = $("#learning-diagnostic-start");
    if (!diagnostic?.configured) {
      $("#learning-diagnostic-status").textContent = "Unavailable";
      button.disabled = true;
      return;
    }
    const latest = diagnostic.latest;
    const history = $("#learning-diagnostic-history");
    history.replaceChildren();
    for (const item of diagnostic.history || []) {
      const review = document.createElement("button");
      review.type = "button";
      review.className = "button button-quiet";
      const date = item.started_at ? new Date(item.started_at).toLocaleString() : "saved attempt";
      review.textContent = (item.status === "completed" ? "Review saved check · " : "Resume saved check · ") + date;
      review.addEventListener("click", () => resumeAttempt(item.id));
      history.append(review);
    }
    if (latest?.status === "in_progress") {
      $("#learning-diagnostic-status").textContent = "In progress";
      button.textContent = "Resume starting-point check →";
      button.onclick = () => resumeAttempt(latest.id);
    } else if (latest?.status === "completed") {
      $("#learning-diagnostic-status").textContent = "Completed · no level assigned";
      button.textContent = "Repeat starting-point check →";
      button.onclick = () => startLesson("baseline-check");
    } else {
      $("#learning-diagnostic-status").textContent = "Not started";
      button.textContent = "Start starting-point check →";
      button.onclick = () => startLesson("baseline-check");
    }
    button.disabled = false;
  }

  function renderProgress(progress) {
    $("#learning-progress").replaceChildren();
    const facts = [
      ["Lessons completed", progress.lessons_completed],
      ["Baseline checks completed", progress.diagnostics_completed || 0],
      ["Attempts started", progress.attempts_started],
      ["Recorded events", progress.learning_events],
    ];
    for (const [label, value] of facts) {
      const item = document.createElement("div");
      item.className = "learning-progress-item";
      const strong = document.createElement("strong");
      strong.textContent = String(value);
      const span = document.createElement("span");
      span.textContent = label;
      item.append(strong, span);
      $("#learning-progress").append(item);
    }
    $("#learning-progress-note").textContent = progress.note;
    const resume = $("#learning-resume-list");
    resume.replaceChildren();
    const rawActive = progress.active_attempts || progress.recent_attempts.filter((item) => item.status === "in_progress");
    const seenLessons = new Set();
    const active = rawActive.filter((item) => {
      if (seenLessons.has(item.lesson_id)) return false;
      seenLessons.add(item.lesson_id);
      return true;
    });
    if (active.length) {
      const heading = document.createElement("h4");
      heading.textContent = "Continue learning";
      resume.append(heading);
      const visible = state.showAllResume ? active : active.slice(0, 2);
      for (const item of visible) {
        const lesson = progress.lesson_titles?.[item.lesson_id] || item.lesson_id.replaceAll("-", " ");
        const button = document.createElement("button");
        button.type = "button";
        button.className = "button button-secondary";
        button.dataset.attemptId = item.id;
        button.textContent = "Resume: " + lesson;
        button.addEventListener("click", () => resumeAttempt(item.id));
        resume.append(button);
      }
      if (active.length > 2) {
        const more = document.createElement("button");
        more.type = "button";
        more.className = "button button-quiet";
        more.textContent = state.showAllResume ? "Show fewer" : "Show all (" + active.length + ")";
        more.addEventListener("click", () => {
          state.showAllResume = !state.showAllResume;
          renderProgress(progress);
        });
        resume.append(more);
      }
    }
  }

  async function loadWorkspace() {
    $("#learning-status").textContent = "Loading curriculum…";
    try {
      const [catalog, progress, diagnostic] = await Promise.all([
        request("/api/learning/catalog"),
        request("/api/learning/progress"),
        request("/api/learning/diagnostic/latest"),
      ]);
      state.voiceStatus = await request("/api/voice/status").catch(() => null);
      state.catalog = catalog;
      state.progress = progress;
      $("#learning-summary-completed").textContent = String(progress.lessons_completed);
      $("#learning-summary-attempts").textContent = String(progress.attempts_started);
      $("#learning-summary-skills").textContent = (progress.skills || []).filter((skill) => skill.status !== "planned").length + " / " + catalog.skills.length;
      renderRecommendations(catalog.recommendations, progress);
      renderTracks(catalog.tracks, progress);
      renderSkills(progress.skills);
      renderDiagnostic(diagnostic);
      const titles = {};
      for (const track of catalog.tracks) for (const lesson of track.lessons) titles[lesson.id] = lesson.title;
      progress.lesson_titles = titles;
      renderProgress(progress);
      $("#learning-status").textContent = catalog.skills.length + " skills · " + catalog.tracks.length + " paths";
      loadTechClarityDeck();
    } catch (error) {
      $("#learning-status").textContent = "Could not load curriculum";
      $("#learning-route-note").textContent = error.message;
    }
  }

  function renderExample(lesson) {
    const target = $("#learning-example");
    target.replaceChildren();
    if (!lesson.example) return;
    const title = document.createElement("strong");
    title.textContent = lesson.example.label || "Example";
    const before = document.createElement("p");
    before.textContent = "Before: " + lesson.example.before;
    const after = document.createElement("p");
    after.textContent = "After: " + lesson.example.after;
    const explanation = document.createElement("p");
    explanation.textContent = lesson.example.explanation;
    target.append(title, before, after, explanation);
  }

  function renderExercise(exercise, index, total) {
    $("#learning-exercise-count").textContent = "Exercise " + (index + 1) + " of " + total;
    $("#learning-exercise-error").textContent = "";
    $("#learning-exercise").replaceChildren();
    const prompt = document.createElement("h4");
    prompt.textContent = exercise.prompt;
    $("#learning-exercise").append(prompt);
    if (exercise.context) {
      const context = document.createElement("p");
      context.className = "learning-context";
      context.textContent = exercise.context;
      $("#learning-exercise").append(context);
    }
    if (exercise.type === "rapid_rephrase" && exercise.source_text) {
      const box = document.createElement("div");
      box.className = "learning-drill-callout is-rephrase";
      const head = document.createElement("div");
      head.className = "learning-drill-head";
      const badge = document.createElement("span");
      badge.className = "chip a";
      badge.textContent = "RAPID REPHRASE · " + (exercise.target_seconds || 25) + "s TARGET";
      const timerBtn = document.createElement("button");
      timerBtn.type = "button";
      timerBtn.className = "button button-quiet";
      timerBtn.textContent = "Start " + (exercise.target_seconds || 25) + "s timer";
      timerBtn.addEventListener("click", () => {
        let left = Number(exercise.target_seconds || 25);
        timerBtn.disabled = true;
        timerBtn.textContent = left + "s left";
        const tick = window.setInterval(() => {
          left -= 1;
          if (left <= 0 || !document.body.contains(timerBtn)) {
            window.clearInterval(tick);
            timerBtn.disabled = false;
            timerBtn.textContent = "Restart " + (exercise.target_seconds || 25) + "s timer";
          } else {
            timerBtn.textContent = left + "s left";
          }
        }, 1000);
      });
      head.append(badge, timerBtn);
      const quote = document.createElement("blockquote");
      quote.className = "learning-drill-quote";
      quote.textContent = "“" + exercise.source_text + "”";
      box.append(head, quote);
      $("#learning-exercise").append(box);
    }

    if (["listening", "pronunciation", "shadowing", "spot_the_slip", "listening_comprehension"].includes(exercise.type)) {
      const pronunciation = exercise.type === "pronunciation" || exercise.type === "shadowing";
      const isSlip = exercise.type === "spot_the_slip";
      const isBriefing = exercise.type === "listening_comprehension";
      const controls = document.createElement("div");
      controls.className = "learning-listening-controls";
      if (isSlip && exercise.slip_focus) {
        const slipBanner = document.createElement("div");
        slipBanner.className = "learning-drill-callout is-slip";
        const badge = document.createElement("span");
        badge.className = "chip a";
        badge.textContent = "SPOT-THE-SLIP AUDIO · " + (exercise.target_seconds || 15) + "s";
        const focusP = document.createElement("p");
        focusP.className = "section-help";
        focusP.textContent = "Listen for: " + exercise.slip_focus;
        slipBanner.append(badge, focusP);
        controls.append(slipBanner);
      } else if (exercise.type === "shadowing" && exercise.pause_marked_text) {
        const shadowBanner = document.createElement("div");
        shadowBanner.className = "learning-drill-callout is-shadow";
        const badge = document.createElement("span");
        badge.className = "chip t";
        badge.textContent = "SHADOWING CADENCE · PAUSE AT EACH |";
        const markedP = document.createElement("p");
        markedP.className = "learning-shadow-marked";
        markedP.textContent = exercise.pause_marked_text;
        shadowBanner.append(badge, markedP);
        controls.append(shadowBanner);
      } else if (isBriefing) {
        const briefBanner = document.createElement("div");
        briefBanner.className = "learning-drill-callout is-briefing";
        const badge = document.createElement("span");
        badge.className = "chip t";
        badge.textContent = "TECH-LEAD BRIEFING (" + (exercise.playback_speed || 1.05) + "×) · 20s SUMMARY";
        briefBanner.append(badge);
        controls.append(briefBanner);
      }
      const play = document.createElement("button");
      play.type = "button";
      play.className = "button button-secondary";
      play.textContent = isSlip
        ? "Play flawed student clip"
        : isBriefing
          ? "Play spoken briefing"
          : pronunciation ? "Play model phrase" : "Play spoken message";
      play.addEventListener("click", () => {
        if (isBriefing && exercise.playback_speed && window.PreppedPrefs) {
          window.PreppedPrefs.ttsSpeed = Number(exercise.playback_speed);
        }
        playListeningAudio(exercise.audio_text);
      });
      const stop = document.createElement("button");
      stop.type = "button";
      stop.className = "button button-quiet";
      stop.textContent = "Stop audio";
      stop.addEventListener("click", stopListeningAudio);
      const reveal = document.createElement("button");
      reveal.type = "button";
      reveal.className = "button button-quiet";
      reveal.textContent = pronunciation ? "Show phrase text" : "Show text alternative";
      const transcript = document.createElement("p");
      transcript.className = "learning-transcript hidden";
      transcript.textContent = exercise.transcript || exercise.audio_text;
      reveal.setAttribute("aria-expanded", "false");
      reveal.addEventListener("click", () => {
        const open = transcript.classList.toggle("hidden") === false;
        reveal.setAttribute("aria-expanded", String(open));
        reveal.textContent = open
          ? (pronunciation ? "Hide phrase text" : "Hide text alternative")
          : (pronunciation ? "Show phrase text" : "Show text alternative");
      });
      const status = document.createElement("p");
      status.className = "section-help";
      status.textContent = pronunciation
        ? "Listen-and-repeat practice uses the configured local text-to-speech engine when available. The phrase text is always available; no pronunciation score is calculated."
        : "Audio uses the configured local text-to-speech engine when available. The text alternative is always available.";
      const speedGroup = document.createElement("div");
      speedGroup.className = "speed-pill-group";
      speedGroup.setAttribute("role", "group");
      speedGroup.setAttribute("aria-label", "Listening playback speed");
      const currentRate = Number(window.PreppedPrefs?.ttsSpeed || 1.0);
      for (const rate of [0.75, 1.0, 1.25]) {
        const spBtn = document.createElement("button");
        spBtn.type = "button";
        const isCurrent = Math.abs(currentRate - rate) < 0.05;
        spBtn.className = "speed-pill" + (isCurrent ? " is-active" : "");
        spBtn.textContent = rate + "×";
        spBtn.setAttribute("aria-pressed", String(isCurrent));
        spBtn.addEventListener("click", () => {
          if (window.PreppedPrefs) window.PreppedPrefs.ttsSpeed = rate;
          if (state.audio) state.audio.playbackRate = rate;
          for (const b of speedGroup.querySelectorAll(".speed-pill")) {
            const on = b === spBtn;
            b.classList.toggle("is-active", on);
            b.setAttribute("aria-pressed", String(on));
          }
        });
        speedGroup.append(spBtn);
      }
      play.dataset.learnPlayAudio = "true";
      controls.append(play, stop, speedGroup, reveal, transcript, status);
      $("#learning-exercise").append(controls);
    }

    if (["choice", "vocabulary", "listening"].includes(exercise.type)) {
      const group = document.createElement("fieldset");
      group.className = "learning-choice-list";
      const legend = document.createElement("legend");
      legend.textContent = "Choose one answer";
      group.append(legend);
      for (const option of exercise.options) {
        const label = document.createElement("label");
        const input = document.createElement("input");
        input.type = "radio";
        input.name = "learning-choice";
        input.value = option.id;
        const keycap = document.createElement("kbd");
        keycap.className = "kbd choice-keycap";
        keycap.setAttribute("aria-hidden", "true");
        keycap.textContent = String(group.querySelectorAll("label").length + 1);
        label.append(input, keycap, document.createTextNode(option.label));
        group.append(label);
      }
      $("#learning-exercise").append(group);
    } else if (exercise.type === "ordering") {
      const group = document.createElement("div");
      group.className = "learning-order-list";
      const hint = document.createElement("p");
      hint.textContent = "Choose the item for each position. Use every item once.";
      group.append(hint);
      for (let i = 0; i < exercise.tokens.length; i += 1) {
        const label = document.createElement("label");
        label.textContent = "Position " + (i + 1);
        const select = document.createElement("select");
        select.className = "learning-order-select";
        select.required = true;
        select.dataset.position = String(i);
        const empty = document.createElement("option");
        empty.value = "";
        empty.textContent = "Choose an item";
        select.append(empty);
        for (const token of exercise.tokens) {
          const option = document.createElement("option");
          option.value = token.id;
          option.textContent = token.label;
          select.append(option);
        }
        const rowWrap = document.createElement("div");
        rowWrap.className = "ordering-row-controls";
        rowWrap.append(select);
        const upBtn = document.createElement("button");
        upBtn.type = "button";
        upBtn.className = "button button-quiet ordering-swap-btn";
        upBtn.textContent = "↑";
        upBtn.setAttribute("aria-label", "Swap position " + (i + 1) + " up");
        upBtn.disabled = i === 0;
        upBtn.addEventListener("click", () => {
          const allSelects = Array.from(group.querySelectorAll(".learning-order-select"));
          if (i > 0 && allSelects[i - 1]) {
            const tmp = allSelects[i - 1].value;
            allSelects[i - 1].value = allSelects[i].value;
            allSelects[i].value = tmp;
            allSelects[i - 1].focus();
          }
        });
        const downBtn = document.createElement("button");
        downBtn.type = "button";
        downBtn.className = "button button-quiet ordering-swap-btn";
        downBtn.textContent = "↓";
        downBtn.setAttribute("aria-label", "Swap position " + (i + 1) + " down");
        downBtn.disabled = i === exercise.tokens.length - 1;
        downBtn.addEventListener("click", () => {
          const allSelects = Array.from(group.querySelectorAll(".learning-order-select"));
          if (i + 1 < allSelects.length && allSelects[i + 1]) {
            const tmp = allSelects[i + 1].value;
            allSelects[i + 1].value = allSelects[i].value;
            allSelects[i].value = tmp;
            allSelects[i + 1].focus();
          }
        });
        rowWrap.append(upBtn, downBtn);
        label.append(rowWrap);
        group.append(label);
      }
      $("#learning-exercise").append(group);
    } else if (exercise.type === "cloze_completion") {
      const group = document.createElement("div");
      group.className = "learning-cloze-box";
      const parts = String(exercise.template || "").split("___");
      const p = document.createElement("p");
      p.className = "learning-cloze-line";
      parts.forEach((chunk, idx) => {
        p.append(document.createTextNode(chunk));
        if (idx < parts.length - 1) {
          const inp = document.createElement("input");
          inp.type = "text";
          inp.className = "learning-cloze-input";
          inp.placeholder = "Blank " + (idx + 1);
          inp.setAttribute("aria-label", "Blank " + (idx + 1));
          p.append(inp);
        }
      });
      group.append(p);
      $("#learning-exercise").append(group);
    } else {
      const label = document.createElement("label");
      label.textContent = "Your response";
      const textarea = document.createElement("textarea");
      textarea.id = "learning-reflection";
      textarea.rows = 5;
      textarea.maxLength = 6000;
      textarea.placeholder = exercise.placeholder || "Write your response…";
      label.append(textarea);
      const guidance = document.createElement("p");
      guidance.className = "section-help";
      guidance.textContent = exercise.guidance;
      $("#learning-exercise").append(label, guidance);
      const voice = document.createElement("div");
      voice.className = "learning-voice-controls";
      const privacy = document.createElement("p");
      privacy.className = "section-help";
      const record = document.createElement("button");
      record.type = "button";
      record.className = "button button-secondary";
      record.textContent = "Record spoken response";
      const stop = document.createElement("button");
      stop.type = "button";
      stop.className = "button button-quiet";
      stop.textContent = "Stop recording";
      stop.disabled = true;
      const status = document.createElement("p");
      status.id = "learning-voice-status";
      status.className = "voice-status";
      const available = Boolean(state.voiceStatus?.stt?.available) &&
        Boolean(navigator.mediaDevices?.getUserMedia) && typeof MediaRecorder !== "undefined";
      record.disabled = !available;
      privacy.textContent = state.voiceStatus?.stt?.engine === "groq-whisper"
        ? "Optional voice input sends the recording to Groq for transcription. Prepped does not save raw audio. Review and edit the transcript before submitting."
        : "Optional voice input is transcribed by the configured speech engine. Prepped does not save raw audio. Review and edit the transcript before submitting.";
      status.textContent = available
        ? "You can type or record. Text input always remains available."
        : "Voice input is unavailable in this browser or configuration. Type your response instead.";
      record.addEventListener("click", startLearningRecording);
      stop.addEventListener("click", () => stopLearningRecording(false));
      voice.append(privacy, record, stop, status);
      $("#learning-exercise").append(voice);
    }
    $("#learning-submit").disabled = false;
    $("#learning-submit").textContent = "Check and continue →";
  }

  function renderFeedback(items) {
    const container = $("#learning-feedback");
    container.replaceChildren();
    const heading = document.createElement("h4");
    heading.textContent = "Lesson review";
    const note = document.createElement("p");
    note.textContent = "These notes relate to your submitted answers. Open responses are saved for your own review and are not automatically graded.";
    container.append(heading, note);
    for (const item of items) {
      const card = document.createElement("article");
      card.className = "feedback-card";
      const title = document.createElement("h5");
      title.textContent = item.prompt;
      const status = document.createElement("span");
      status.className = "feedback-status " + item.status;
      status.textContent = item.status.replaceAll("_", " ");
      card.append(title, status);
      const detail = document.createElement("p");
      const openTypes = ["reflection", "short_response", "pronunciation", "shadowing", "spot_the_slip", "rapid_rephrase", "listening_comprehension"];
      if (openTypes.includes(item.type)) {
        detail.textContent = "Your response: " + (item.original_response || "(empty)") + (item.drill_check ? " · " + item.drill_check : "");
      } else if (["choice", "vocabulary", "listening"].includes(item.type)) {
        detail.textContent = "Your choice: " + item.selected + ". Suggested answer: " + item.correct_answer + ". " + item.explanation;
      } else if (item.type === "cloze_completion") {
        detail.textContent = "Your blanks: " + (item.submitted_blanks || []).join(" | ") + ". Suggested: " + (item.expected_blanks || []).join(" | ") + ". " + item.explanation;
      } else {
        detail.textContent = "Your order: " + (item.your_order || []).join(" → ") + ". Suggested order: " + (item.suggested_order || []).join(" → ") + ". " + item.explanation;
      }
      card.append(detail);
      const save = document.createElement("button");
      save.type = "button";
      save.className = "button button-quiet memory-save-suggestion";
      save.textContent = "Save a learning note…";
      save.addEventListener("click", () => {
        const openResponse = openTypes.includes(item.type);
        const back = openResponse
          ? [item.guidance, item.example_to_compare ? "Example to compare: " + item.example_to_compare : ""].filter(Boolean).join("\\n\\n")
          : ["Suggested answer: " + (item.correct_answer || (item.suggested_order || []).join(" → ")), item.explanation].filter(Boolean).join("\\n\\n");
        document.dispatchEvent(new CustomEvent("prepped:memory-save", { detail: {
          item_type: openResponse ? "example" : "correction",
          front: (openResponse ? (item.original_response || item.prompt) : item.prompt).slice(0, 240),
          back: (back || "Review this response and add your own explanation.").slice(0, 2000),
          source_type: "lesson",
          source_id: state.attempt?.id || "",
          source_title: state.attempt?.lesson?.title || "Learning lesson",
          source_excerpt: (openResponse ? (item.original_response || item.prompt) : (item.prompt || "")).slice(0, 6000),
        }}));
      });
      card.append(save);
      if (item.guidance) {
        const guidance = document.createElement("p");
        guidance.textContent = item.guidance;
        card.append(guidance);
      }
      if (item.measurement_note) {
        const measurement = document.createElement("p");
        measurement.className = "section-help";
        measurement.textContent = item.measurement_note;
        card.append(measurement);
      }
      if (item.example_to_compare) {
        const example = document.createElement("p");
        example.textContent = "Example to compare (not a correction): " + item.example_to_compare;
        card.append(example);
      }
      container.append(card);
    }
    const back = document.createElement("button");
    back.type = "button";
    back.className = "button button-secondary";
    back.textContent = "Back to lesson list";
    back.addEventListener("click", exitLesson);
    container.append(back);
    container.classList.remove("hidden");
  }

  function renderAttempt(attempt) {
    stopListeningAudio();
    state.attempt = attempt;
    $("#learning-runner").classList.remove("hidden");
    $("#learning-runner-title").textContent = attempt.lesson.title;
    window.dispatchEvent(new CustomEvent("prepped:lesson-opened", { detail: { lessonId: attempt.lesson.id } }));
    $("#learning-runner-intro").textContent = attempt.lesson.introduction;
    const methodBox = $("#learning-method-box");
    if (methodBox) {
      methodBox.replaceChildren();
      if (attempt.lesson.method_tag && attempt.lesson.method_note) {
        const badge = document.createElement("strong");
        badge.textContent = "Learning method · " + attempt.lesson.method_tag + ":";
        const detail = document.createElement("span");
        detail.textContent = " " + attempt.lesson.method_note;
        methodBox.append(badge, detail);
        methodBox.classList.remove("hidden");
      } else {
        methodBox.classList.add("hidden");
      }
    }
    const hindiWrap = $("#learning-hindi-wrap");
    const hindiBtn = $("#learning-hindi-toggle");
    const hindiText = $("#learning-hindi-hint");
    if (hindiWrap && hindiBtn && hindiText) {
      const isFoundation = attempt.lesson.level_id === "foundation";
      if (isFoundation) {
        const lid = String(attempt.lesson.id || "");
        const titleLower = String(attempt.lesson.title || "").toLowerCase();
        let hiHint = "अंग्रेज़ी में स्पष्ट बोलने के लिए पहले मुख्य बात (Subject + Verb + Object) छोटे वाक्य में कहें, फिर कारण या उदाहरण जोड़ें।";
        if (lid.includes("grammar") || titleLower.includes("tense") || titleLower.includes("verb")) {
          hiHint = "हिंदी में हम अक्सर 'मेरे पास है' के लिए 'I am having' बोल देते हैं, लेकिन मानक अंग्रेज़ी में अनुभव या कौशल के लिए 'I have...' और 'did/didn\'t' के बाद हमेशा क्रिया का पहला रूप (base verb) प्रयोग होता है।";
        } else if (lid.includes("intro") || titleLower.includes("introduce")) {
          hiHint = "औपचारिक इंटरव्यू में 'Myself [Name]' के बजाय सीधे 'I am [Name]' या 'My name is [Name]' से शुरुआत करें और एक ठोस प्रोजेक्ट उदाहरण जोड़ें।";
        } else if (lid.includes("pronunciation") || lid.includes("fluency") || titleLower.includes("pause")) {
          hiHint = "तेज़ बोलने से ज़्यादा ज़रूरी स्पष्ट उच्चारण और वाक्यांशों के बीच आधा सेकंड का शांत विराम (pause) है। 'um/basically' की जगह छोटा विराम लें।";
        } else if (lid.includes("article") || lid.includes("sentence")) {
          hiHint = "हिंदी में 'a/an/the' अलग से नहीं होते, इसलिए अंग्रेज़ी में किसी एकल पद या भूमिका से पहले 'a/an' लगाना याद रखें (जैसे: 'I am a B.Tech student')।";
        }
        hindiText.textContent = hiHint;
        hindiText.classList.add("hidden");
        hindiBtn.setAttribute("aria-expanded", "false");
        hindiBtn.textContent = "Show Hindi concept hint (हिंदी सहायता)";
        hindiWrap.classList.remove("hidden");
      } else {
        hindiWrap.classList.add("hidden");
      }
    }
    const stepProgress = $("#learning-step-progress");
    const stepFill = $("#learning-step-progress-fill");
    const completedExercises = attempt.status === "completed" ? attempt.exercise_count : attempt.response_count;
    const stepPercent = attempt.exercise_count ? Math.round((completedExercises / attempt.exercise_count) * 100) : 0;
    stepProgress.setAttribute("aria-valuenow", String(stepPercent));
    stepFill.style.width = stepPercent + "%";
    $("#learning-step-label").textContent = attempt.status === "completed"
      ? "Lesson complete"
      : "Step " + Math.min(attempt.response_count + 1, attempt.exercise_count) + " of " + attempt.exercise_count;
    const outcomes = $("#learning-outcomes");
    outcomes.replaceChildren();
    for (const outcome of attempt.lesson.learning_outcomes || []) {
      const item = document.createElement("li");
      item.textContent = outcome;
      outcomes.append(item);
    }
    renderExample(attempt.lesson);
    $("#learning-feedback").classList.add("hidden");
    if (attempt.status === "completed") {
      $("#learning-exercise").replaceChildren();
      const completionNote = document.createElement("p");
      completionNote.className = "learning-completion-note";
      completionNote.textContent = "You completed this lesson. Take a moment to review what you practised, then choose your next small step.";
      $("#learning-exercise-count").textContent = "Completed";
      $("#learning-submit").disabled = true;
      $("#learning-submit").textContent = "Lesson completed";
      renderFeedback(attempt.feedback);
      $("#learning-feedback").prepend(completionNote);
      if (attempt.next_lesson) {
        const next = document.createElement("button");
        next.type = "button";
        next.className = "button button-primary";
        next.textContent = "Next lesson: " + attempt.next_lesson.title + " →";
        next.addEventListener("click", () => startLesson(attempt.next_lesson.lesson_id));
        $("#learning-feedback").append(next);
      }
    } else {
      renderExercise(attempt.current_exercise, attempt.response_count, attempt.exercise_count);
    }
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
  }

  async function playListeningAudio(text) {
    stopListeningAudio();
    const controls = $("#learning-exercise");
    const status = controls.querySelector(".learning-listening-controls .section-help");
    try {
      status.textContent = "Preparing spoken message…";
      const response = await fetch("/api/voice/tts", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, speed: Number(window.PreppedPrefs?.ttsSpeed || 1.0) }),
      });
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.detail || "Local speech playback is unavailable.");
      }
      const blob = await response.blob();
      state.audioUrl = URL.createObjectURL(blob);
      state.listeningAudio = new Audio(state.audioUrl);
      state.listeningAudio.addEventListener("ended", stopListeningAudio, { once: true });
      await state.listeningAudio.play();
      status.textContent = "Playing the spoken message.";
    } catch (error) {
      status.textContent = error.message + " Use the text alternative.";
    }
  }

  function stopListeningAudio() {
    if (state.listeningAudio) {
      state.listeningAudio.pause();
      state.listeningAudio = null;
    }
    if (state.audioUrl) {
      URL.revokeObjectURL(state.audioUrl);
      state.audioUrl = null;
    }
  }

  function learningRecordingRequestIsCurrent(requestId) {
    return requestId === state.recordingRequestId &&
      !$("#learning-view").classList.contains("hidden") &&
      !$("#learning-runner").classList.contains("hidden");
  }

  async function startLearningRecording() {
    if (state.recorder || state.recordingPending || state.transcribing || !state.voiceStatus?.stt?.available) return;
    const requestId = ++state.recordingRequestId;
    state.recordingPending = true;
    const status = $("#learning-voice-status");
    let stream = null;
    try {
      status.textContent = "Requesting microphone permission…";
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      if (!learningRecordingRequestIsCurrent(requestId)) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      state.recordingPending = false;
      state.stream = stream;
      const recorder = new MediaRecorder(stream);
      state.recorder = recorder;
      state.chunks = [];
      state.discardRecording = false;
      recorder.addEventListener("dataavailable", event => {
        if (requestId === state.recordingRequestId && event.data?.size) state.chunks.push(event.data);
      });
      recorder.addEventListener("stop", async () => {
        if (state.recorder === recorder) state.recorder = null;
        for (const track of stream.getTracks()) track.stop();
        if (state.stream === stream) state.stream = null;
        if (state.recordTimer) window.clearTimeout(state.recordTimer);
        state.recordTimer = null;
        const blob = new Blob(state.chunks, { type: recorder.mimeType || "audio/webm" });
        state.chunks = [];
        if (requestId !== state.recordingRequestId) return;
        if (!learningRecordingRequestIsCurrent(requestId)) return;
        if (!blob.size) {
          status.textContent = "No audio was captured. Type your response instead.";
          return;
        }
        state.transcribing = true;
        state.transcriptionController = new AbortController();
        $("#learning-submit").disabled = true;
        status.textContent = state.voiceStatus?.stt?.engine === "groq-whisper"
          ? "Sending recording to Groq for transcription…"
          : "Transcribing locally…";
        try {
          const response = await fetch("/api/voice/transcribe", {
            method: "POST",
            headers: { "Content-Type": blob.type || "application/octet-stream" },
            body: blob,
            signal: state.transcriptionController.signal,
          });
          const payload = await response.json().catch(() => ({}));
          if (!response.ok) throw new Error(payload.detail || "Speech transcription failed.");
          if (!learningRecordingRequestIsCurrent(requestId)) return;
          const textarea = $("#learning-reflection");
          if (textarea) textarea.value = String(payload.text || "");
          status.textContent = textarea?.value
            ? "Transcript added. Edit recognition errors before submitting."
            : "No speech was recognised. Type your response instead.";
        } catch (error) {
          if (error.name !== "AbortError" && learningRecordingRequestIsCurrent(requestId)) {
            status.textContent = error.message + " You can type your response instead.";
          }
        } finally {
          if (requestId === state.recordingRequestId) {
            state.transcribing = false;
            state.transcriptionController = null;
            if (state.attempt?.status === "in_progress" && learningRecordingRequestIsCurrent(requestId)) {
              $("#learning-submit").disabled = false;
            }
          }
          const stopButton = $("#learning-exercise button:nth-of-type(2)");
          if (stopButton && learningRecordingRequestIsCurrent(requestId)) stopButton.disabled = true;
        }
      });
      recorder.start();
      status.textContent = "Recording… press Stop recording when finished (60-second limit).";
      const stopButton = $("#learning-exercise button:nth-of-type(2)");
      if (stopButton) stopButton.disabled = false;
      state.recordTimer = window.setTimeout(() => stopLearningRecording(false), 60000);
    } catch (error) {
      stream?.getTracks().forEach(track => track.stop());
      if (state.stream === stream) state.stream = null;
      if (requestId === state.recordingRequestId) {
        state.recordingPending = false;
        state.recorder = null;
        if (learningRecordingRequestIsCurrent(requestId)) {
          status.textContent = "Microphone unavailable: " + error.message + ". Type your response instead.";
        }
      }
    }
  }

  function stopLearningRecording(discard = false) {
    if (state.recordingPending || discard) {
      state.recordingRequestId += 1;
      state.recordingPending = false;
    }
    state.discardRecording = discard;
    if (state.recordTimer) window.clearTimeout(state.recordTimer);
    state.recordTimer = null;
    if (discard) {
      state.transcriptionController?.abort();
      state.transcriptionController = null;
      state.transcribing = false;
      state.chunks = [];
    }
    for (const track of state.stream?.getTracks() || []) track.stop();
    if (state.recorder && state.recorder.state !== "inactive") {
      state.recorder.stop();
    } else {
      state.recorder = null;
      state.stream = null;
      if (!state.transcribing) state.chunks = [];
      if (!state.recordingPending) state.discardRecording = false;
    }
    const stopButton = $("#learning-exercise button:nth-of-type(2)");
    if (stopButton) stopButton.disabled = true;
  }

  window.addEventListener("prepped:viewchange", event => {
    if (event.detail?.view !== "learning-view") stopLearningRecording(true);
  });
  window.addEventListener("pagehide", () => stopLearningRecording(true));

  async function startLesson(lessonId) {
    if (state.busy) return;
    state.busy = true;
    try {
      const attempt = await request("/api/learning/attempts", {
        method: "POST", body: JSON.stringify({ lesson_id: lessonId }),
      });
      renderAttempt(attempt);
    } catch (error) {
      $("#learning-status").textContent = error.message;
    } finally {
      state.busy = false;
    }
  }

  window.addEventListener("prepped:start-lesson",event=>{
    const lessonId=event.detail?.lessonId;
    if(typeof lessonId!=="string"||!lessonId)return;
    showLearning();
    void startLesson(lessonId);
  });

  async function resumeAttempt(attemptId) {
    try {
      const attempt = await request("/api/learning/attempts/" + encodeURIComponent(attemptId));
      renderAttempt(attempt);
    } catch (error) {
      $("#learning-status").textContent = error.message;
    }
  }

  async function submitCurrent() {
    if (!state.attempt || state.attempt.status !== "in_progress" || state.busy) return;
    const exercise = state.attempt.current_exercise;
    let answer;
    if (["choice", "vocabulary", "listening"].includes(exercise.type)) {
      answer = $('input[name="learning-choice"]:checked', $("#learning-exercise"))?.value || "";
    } else if (exercise.type === "ordering") {
      answer = Array.from(document.querySelectorAll(".learning-order-select")).map((select) => select.value);
      if (answer.some((value) => !value) || new Set(answer).size !== answer.length) {
        $("#learning-exercise-error").textContent = "Choose every item once, without duplicates.";
        return;
      }
    } else if (exercise.type === "cloze_completion") {
      answer = Array.from(document.querySelectorAll(".learning-cloze-input")).map((inp) => inp.value.trim());
      if (answer.some((v) => !v)) {
        $("#learning-exercise-error").textContent = "Fill in every blank before continuing.";
        return;
      }
    } else {
      answer = $("#learning-reflection")?.value || "";
    }
    if ((!answer || (typeof answer === "string" && !answer.trim())) && !["pronunciation", "shadowing"].includes(exercise.type)) {
      $("#learning-exercise-error").textContent = "Add your answer before continuing.";
      return;
    }
    state.busy = true;
    $("#learning-submit").disabled = true;
    $("#learning-exercise-error").textContent = "";
    try {
      const attempt = await request("/api/learning/attempts/" + encodeURIComponent(state.attempt.id) + "/responses", {
        method: "POST", body: JSON.stringify({ exercise_id: exercise.id, answer }),
      });
      if (attempt.status === "completed") {
        state.busy = false;
        renderAttempt(attempt);
        void loadWorkspace();
      } else {
        renderAttempt(attempt);
      }
    } catch (error) {
      $("#learning-exercise-error").textContent = error.message;
      $("#learning-submit").disabled = false;
    } finally {
      state.busy = false;
    }
  }

  function exitLesson() {
    stopLearningRecording(true);
    stopListeningAudio();
    $("#learning-runner").classList.add("hidden");
    state.attempt = null;
    loadWorkspace();
    $("#learning-title").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  window.addEventListener("prepped:adaptive-level", () => {
    if (state.catalog && state.progress) renderTracks(state.catalog.tracks, state.progress);
  });

  document.addEventListener("DOMContentLoaded", () => {
    $("#learning-toggle")?.addEventListener("click", showLearning);
    $("#learning-lesson-filters")?.addEventListener("click", (event) => {
      const btn = event.target.closest("[data-lesson-filter]");
      if (!btn) return;
      state.lessonFilter = btn.dataset.lessonFilter || "all";
      for (const tab of document.querySelectorAll("#learning-lesson-filters [data-lesson-filter]")) {
        const on = tab.dataset.lessonFilter === state.lessonFilter;
        tab.classList.toggle("is-active", on);
        tab.setAttribute("aria-selected", String(on));
      }
      if (state.catalog && state.progress) renderTracks(state.catalog.tracks, state.progress);
    });
    $("#learn-preview-start-btn")?.addEventListener("click", (event) => {
      const id = event.currentTarget?.dataset?.previewLessonId;
      if (id) startLesson(id);
    });
    $("#learn-preview-speed-bar")?.addEventListener("click", (event) => {
      const pill = event.target.closest("[data-learn-speed]");
      if (!pill) return;
      const rate = Number(pill.dataset.learnSpeed || 1.0);
      for (const b of document.querySelectorAll("#learn-preview-speed-bar [data-learn-speed]")) {
        const on = b === pill;
        b.classList.toggle("is-active", on);
        b.setAttribute("aria-pressed", String(on));
      }
      try {
        localStorage.setItem("prepped_tts_speed", String(rate));
      } catch {}
      window.PreppedVoice?.setPlaybackRate?.(rate);
      const speedInput = document.getElementById("pref-tts-speed");
      if (speedInput) speedInput.value = String(rate);
    });
        $("#learning-home")?.addEventListener("click", showHome);
    $("#learning-exit")?.addEventListener("click", exitLesson);
    $("#learning-hindi-toggle")?.addEventListener("click", () => {
      const hint = $("#learning-hindi-hint");
      const btn = $("#learning-hindi-toggle");
      if (!hint || !btn) return;
      const open = hint.classList.toggle("hidden") === false;
      btn.setAttribute("aria-expanded", String(open));
      btn.textContent = open ? "Hide Hindi concept hint (हिंदी सहायता)" : "Show Hindi concept hint (हिंदी सहायता)";
    });
    $("#learning-skill-filter")?.addEventListener("change", (event) => {
      state.skillFilter = event.target.value || "all";
      if (state.catalog && state.progress) renderTracks(state.catalog.tracks, state.progress);
    });
    document.addEventListener("keydown", (event) => {
      const runner = $("#learning-runner");
      if (!runner || runner.classList.contains("hidden") || $("#learning-view")?.classList.contains("hidden")) return;
      if (document.querySelector(".modal-backdrop:not(.hidden)")) return;
      const tag = (document.activeElement?.tagName || "").toUpperCase();
      if (tag === "TEXTAREA" || tag === "SELECT" || (tag === "INPUT" && document.activeElement?.type !== "radio")) return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (["1", "2", "3", "4"].includes(event.key)) {
        const radios = Array.from(document.querySelectorAll('#learning-exercise input[name="learning-choice"]'));
        const idx = Number(event.key) - 1;
        if (radios[idx]) {
          event.preventDefault();
          radios[idx].checked = true;
          radios[idx].focus();
        }
      } else if (event.key.toLowerCase() === "r") {
        const playBtn = document.querySelector('#learning-exercise [data-learn-play-audio="true"]');
        if (playBtn) {
          event.preventDefault();
          playBtn.click();
        }
      }
    });
    $("#learning-submit")?.addEventListener("click", submitCurrent);
    window.addEventListener("beforeunload", () => {
      stopLearningRecording(true);
      stopListeningAudio();
    });
  });

  let techClarityTerms = [];
  let techClarityCategory = "All";

  async function speakClarityTerm(text, speed, btn) {
    const orig = btn ? btn.textContent : "";
    if (btn) { btn.disabled = true; btn.textContent = "…"; }
    try {
      const res = await fetch("/api/voice/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, speed }),
      });
      if (!res.ok) throw new Error("Local TTS unavailable.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audio.onended = () => URL.revokeObjectURL(url);
      await audio.play();
    } catch {
      window.PreppedToast?.("Local TTS unavailable — practice the stressed syllables aloud.");
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = orig; }
    }
  }

  function renderTechClarityDeck() {
    const grid = $("#tech-clarity-grid");
    if (!grid) return;
    grid.replaceChildren();
    const visible = techClarityTerms.filter((t) => techClarityCategory === "All" || t.category === techClarityCategory);
    for (const item of visible) {
      const card = document.createElement("article");
      card.className = "tech-clarity-card";
      const top = document.createElement("div");
      top.className = "rw-card-topline";
      const term = document.createElement("strong");
      term.className = "tech-clarity-term";
      term.textContent = item.term;
      const cat = document.createElement("span");
      cat.className = "chip";
      cat.textContent = item.category;
      top.append(term, cat);

      const stress = document.createElement("div");
      stress.className = "tech-clarity-stress";
      stress.textContent = `${item.stress} · ${item.ipa}`;
      const slip = document.createElement("p");
      slip.className = "section-help";
      slip.textContent = item.common_slip;
      const ex = document.createElement("p");
      ex.className = "tech-clarity-example";
      ex.textContent = "“" + item.example + "”";

      const actions = document.createElement("div");
      actions.className = "rw-card-actions";
      const playNormal = document.createElement("button");
      playNormal.type = "button";
      playNormal.className = "button button-secondary";
      playNormal.textContent = "▶ 1.0×";
      playNormal.addEventListener("click", () => speakClarityTerm(item.term + ". " + item.example, 1.0, playNormal));
      const playSlow = document.createElement("button");
      playSlow.type = "button";
      playSlow.className = "button button-quiet";
      playSlow.textContent = "0.75×";
      playSlow.addEventListener("click", () => speakClarityTerm(item.term, 0.75, playSlow));
      const saveBtn = document.createElement("button");
      saveBtn.type = "button";
      saveBtn.className = "button button-quiet";
      saveBtn.textContent = "+ Memory";
      saveBtn.addEventListener("click", async () => {
        saveBtn.disabled = true;
        try {
          await request("/api/memory/items", {
            method: "POST",
            body: JSON.stringify({
              item_type: "word",
              front: `Pronounce clearly: ${item.term}`,
              back: `${item.stress} (${item.ipa}). ${item.common_slip} Example: ${item.example}`,
              source_type: "learning",
              source_title: "Tech-Term Clarity Coach",
              source_excerpt: item.example,
            }),
          });
          saveBtn.textContent = "Saved ✓";
          window.PreppedToast?.(`Saved '${item.term}' to FSRS-6 Memory.`);
        } catch (err) {
          saveBtn.textContent = String(err.message || "").toLowerCase().includes("already exists") ? "In Memory ✓" : "+ Memory";
          if (saveBtn.textContent === "+ Memory") saveBtn.disabled = false;
        }
      });
      actions.append(playNormal, playSlow, saveBtn);
      card.append(top, stress, slip, ex, actions);
      grid.append(card);
    }
  }

  async function loadTechClarityDeck() {
    if (techClarityTerms.length) {
      renderTechClarityDeck();
      return;
    }
    try {
      const data = await request("/api/realworld/tech-clarity-deck");
      techClarityTerms = Array.isArray(data.terms) ? data.terms : [];
      renderTechClarityDeck();
    } catch {}
  }

  $("#tech-clarity-filters")?.addEventListener("click", (event) => {
    const btn = event.target.closest("[data-clarity-cat]");
    if (!btn) return;
    techClarityCategory = btn.dataset.clarityCat || "All";
    for (const tab of document.querySelectorAll("#tech-clarity-filters [data-clarity-cat]")) {
      const on = tab === btn;
      tab.classList.toggle("is-active", on);
      tab.setAttribute("aria-selected", String(on));
    }
    renderTechClarityDeck();
  });
})();
