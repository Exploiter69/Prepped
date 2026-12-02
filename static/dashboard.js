(() => {
  "use strict";

  const $ = (selector) => document.querySelector(selector);
  const SVG_NS = "http://www.w3.org/2000/svg";
  let loading = false;
  let activeHeroRecommendation = null;

  async function request(url) {
    const response = await fetch(url, { headers: { Accept: "application/json" } });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(typeof body.detail === "string" ? body.detail : "This dashboard section could not be loaded.");
    }
    return body;
  }

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined && text !== null) element.textContent = String(text);
    return element;
  }

  function svgEl(tag, attrs = {}, children = []) {
    const el = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    for (const child of children) el.append(child);
    return el;
  }

  function localDate() {
    const now = new Date();
    const offset = now.getTimezoneOffset();
    return new Date(now.getTime() - offset * 60000).toISOString().slice(0, 10);
  }

  function timeGreeting(name) {
    const hour = new Date().getHours();
    const salutation = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
    return name ? salutation + ", " + name : salutation;
  }

  function checkReentryBanner() {
    const banner = $("#today-reentry-banner");
    if (!banner) return;
    const KEY = "prepped:last_visit_ts";
    try {
      const prev = Number(localStorage.getItem(KEY) || 0);
      const now = Date.now();
      const sevenDays = 7 * 24 * 60 * 60 * 1000;
      if (prev > 0 && now - prev >= sevenDays) {
        banner.classList.remove("hidden");
      }
      localStorage.setItem(KEY, String(now));
    } catch {}
  }

  function syncDurationTabs(minutes) {
    const target = String(minutes);
    for (const btn of document.querySelectorAll("#today-duration-bar .today-plan-pick")) {
      const on = btn.dataset.quickPlan === target;
      btn.classList.toggle("is-active", on);
      btn.setAttribute("aria-selected", String(on));
    }
  }

  function renderPath(catalog, progress) {
    const target = $("#dashboard-path-preview");
    target.replaceChildren();
    const recommendation = catalog.recommendations || {};
    const track = (catalog.tracks || []).find((item) => item.id === recommendation.track_id) || catalog.tracks?.[0];
    if (!track) {
      target.append(node("p", "dashboard-muted", "Your learning path is not available yet. Open Learn to explore the curriculum."));
      return;
    }
    $("#dashboard-track-description").textContent =
      track.title + " · " + (track.description || recommendation.track_description || "A path built around your learning goals.");
    const completed = new Set(progress.completed_lesson_ids || []);
    const lessons = track.lessons || [];
    const next = lessons.filter((item) => !completed.has(item.id)).slice(0, 3);
    const visible = next.length ? next : lessons.slice(0, 3);

    visible.forEach((lesson, index) => {
      const done = completed.has(lesson.id);
      const row = node("article", "dashboard-lesson" + (done ? " is-complete" : ""));
      const marker = node("span", "dashboard-lesson-marker", done ? "✓" : String(index + 1));
      marker.setAttribute("aria-hidden", "true");
      const copy = node("div");
      copy.append(
        node("h3", "", lesson.title),
        node("p", "", lesson.summary || "A short guided practice session.")
      );
      row.append(marker, copy, node("span", "dashboard-lesson-status", done ? "COMPLETED" : (lesson.estimated_minutes || 8) + " MIN"));
      if (index === 0 && !done) {
        const action = node("button", "button button-secondary dashboard-lesson-action", "Start lesson");
        action.type = "button";
        action.setAttribute("aria-label", "Start lesson: " + lesson.title);
        action.addEventListener("click", () =>
          window.dispatchEvent(new CustomEvent("prepped:start-lesson", { detail: { lessonId: lesson.id } }))
        );
        row.append(action);
      }
      target.append(row);
    });

    if (!visible.length) {
      target.append(node("p", "dashboard-muted", "No lessons are available in this path yet."));
    }
    if (!next.length && lessons.length) {
      target.append(
        node("p", "dashboard-complete-note", "You have completed the lessons currently listed in this path. You can revisit them in Learn.")
      );
    }
  }

  function renderPlan(result) {
    const target = $("#dashboard-plan-preview");
    target.replaceChildren();
    const items = result.plan?.items || [];
    if (result.plan?.available_minutes) {
      const m = Number(result.plan.available_minutes);
      if ([5, 10, 20].includes(m)) syncDurationTabs(m);
    }
    if (!items.length) {
      target.append(
        node("p", "dashboard-muted", "No plan yet for today. Pick 5, 10, or 20 min above to generate today’s checklist in one click.")
      );
      return;
    }
    const allDone = items.every((item) => item.status === "completed");
    if (allDone) {
      target.append(node("p", "dashboard-complete-note", "Today’s plan is complete. Take a break or pick an optional drill."));
    }
    items.slice(0, 3).forEach((item, index) => {
      const row = node("div", "dashboard-plan-item");
      const copy = node("div");
      row.append(node("span", "", item.status === "completed" ? "✓" : String(index + 1)));
      copy.append(
        node("strong", "", item.title),
        node("small", "", (item.estimated_minutes || 0) + " min · " + String(item.status || "planned").replaceAll("_", " "))
      );
      row.append(copy);
      target.append(row);
    });
    if (items.length > 3) {
      target.append(node("p", "dashboard-muted", (items.length - 3) + " more activities in your plan."));
    }
  }

  function buildSparklineTile(label, valueText, values, ariaSummary) {
    const tile = node("div", "today-spark-tile");
    const head = node("div", "today-spark-head");
    head.append(node("span", "today-spark-label", label), node("strong", "today-spark-val", valueText));
    tile.append(head);

    const nums = values.filter((v) => typeof v === "number" && Number.isFinite(v));
    if (nums.length < 2) {
      tile.append(node("span", "today-spark-empty", "Builds after 2+ sessions"));
      return tile;
    }

    const w = 120;
    const h = 28;
    const min = Math.min(...nums);
    const max = Math.max(...nums);
    const span = max - min || 1;
    const pts = nums.map((val, i) => {
      const x = (i / (nums.length - 1)) * (w - 6) + 3;
      const y = h - 4 - ((val - min) / span) * (h - 8);
      return x.toFixed(1) + "," + y.toFixed(1);
    });
    const lastPt = pts[pts.length - 1].split(",");
    const areaPts = pts.join(" ") + " " + lastPt[0] + "," + (h - 2) + " 3," + (h - 2);
    const svg = svgEl(
      "svg",
      { class: "today-spark-svg", viewBox: "0 0 " + w + " " + h, role: "img", "aria-label": ariaSummary },
      [
        svgEl("polygon", { class: "today-spark-area", points: areaPts }),
        svgEl("polyline", { fill: "none", stroke: "currentColor", "stroke-width": "2", "stroke-linecap": "round", "stroke-linejoin": "round", points: pts.join(" ") }),
        svgEl("circle", { cx: lastPt[0], cy: lastPt[1], r: "3", fill: "currentColor" }),
      ]
    );
    tile.append(svg);
    return tile;
  }

  function renderRhythmAndSparklines(progressOverview) {
    const strip = $("#dashboard-7day-strip");
    const goalBox = $("#dashboard-active-goal");
    const sparkBox = $("#dashboard-sparklines");
    if (!strip || !goalBox || !sparkBox) return;

    // 1. Forgiving 7-day consistency pills (glyph + label, never punitive)
    strip.replaceChildren();
    const weekly = Array.isArray(progressOverview?.weekly_activity) ? progressOverview.weekly_activity : [];
    const dayLetters = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];
    if (weekly.length) {
      weekly.slice(-7).forEach((entry) => {
        const count = Number(entry.count || 0);
        const dt = new Date(entry.date + "T12:00:00");
        const dayName = Number.isNaN(dt.getTime()) ? "·" : dayLetters[dt.getDay()];
        const pill = node("div", "today-day-pill" + (count > 0 ? " is-active" : ""));
        pill.setAttribute("aria-label", entry.date + ": " + count + " recorded activities");
        pill.append(
          node("span", "today-day-mark", count > 0 ? "✓" : "·"),
          node("span", "today-day-label", dayName)
        );
        strip.append(pill);
      });
    } else {
      strip.append(node("p", "dashboard-muted", "Your last 7 days of activity appear here."));
    }

    // 2. Active learner-owned goal
    goalBox.replaceChildren();
    const goals = Array.isArray(progressOverview?.goals) ? progressOverview.goals : [];
    if (goals.length) {
      const g = goals[0];
      const cur = Number(g.current_count || 0);
      const tgt = Math.max(1, Number(g.target_count || 1));
      const pct = Math.min(100, Math.round((cur / tgt) * 100));
      const head = node("div", "today-goal-head");
      head.append(node("strong", "", g.title || "Active goal"), node("span", "today-goal-count", cur + " / " + tgt));
      const barTrack = node("div", "pb");
      barTrack.setAttribute("role", "progressbar");
      barTrack.setAttribute("aria-label", g.title || "Active goal progress");
      barTrack.setAttribute("aria-valuemin", "0");
      barTrack.setAttribute("aria-valuemax", String(tgt));
      barTrack.setAttribute("aria-valuenow", String(cur));
      const fill = document.createElement("i");
      fill.style.width = pct + "%";
      barTrack.append(fill);
      goalBox.append(head, barTrack);
    } else {
      const empty = node("p", "dashboard-muted", "No active goal yet. Set a personal target in Progress → Plan & Goals.");
      goalBox.append(empty);
    }

    // 3. Stripe-style monochrome inline SVG sparklines (Weekly Activity + WPM stability)
    sparkBox.replaceChildren();
    const weekCounts = weekly.slice(-7).map((d) => Number(d.count || 0));
    const weekTotal = weekCounts.reduce((a, b) => a + b, 0);
    sparkBox.append(
      buildSparklineTile(
        "7d activity",
        weekTotal + " events",
        weekCounts,
        "Seven day activity trend: " + weekTotal + " total saved events"
      )
    );

    const trendPts = Array.isArray(progressOverview?.delivery_trends?.points) ? progressOverview.delivery_trends.points : [];
    const wpms = trendPts.map((p) => p.wpm).filter((v) => typeof v === "number" && v > 0);
    const latestWpm = wpms.length ? Math.round(wpms[wpms.length - 1]) + " WPM" : "—";
    sparkBox.append(
      buildSparklineTile(
        "Pace (WPM)",
        latestWpm,
        wpms,
        wpms.length ? "Speaking pace trend, latest " + latestWpm : "No spoken WPM trend yet"
      )
    );

    // 4. Compact 12-week Consistency Matrix on Today
    const hmTarget = $("#dashboard-mini-heatmap");
    const hmNote = $("#dashboard-mini-heatmap-note");
    if (hmTarget) {
      hmTarget.replaceChildren();
      const cells = Array.isArray(progressOverview?.activity_heatmap) ? progressOverview.activity_heatmap : [];
      if (!cells.length) {
        hmTarget.append(node("p", "dashboard-muted", "Complete your first session to light up your 12-week matrix."));
      } else {
        let activeDays = 0;
        for (const cell of cells.slice(-84)) {
          const count = Number(cell.count || 0);
          if (count > 0) activeDays += 1;
          const level = count === 0 ? 0 : count === 1 ? 1 : count <= 3 ? 2 : 3;
          const sq = node("span", "mini-hm-cell lvl-" + level);
          sq.title = (cell.date || "") + " · " + count + " activities";
          sq.setAttribute("aria-label", (cell.date || "Day") + ": " + count + " activities");
          hmTarget.append(sq);
        }
        if (hmNote) {
          hmNote.textContent = activeDays + " active day(s) recorded across the last 12 weeks.";
        }
      }
    }
  }

  async function generateQuickPlan(minutes) {
    syncDurationTabs(minutes);
    const target = $("#dashboard-plan-preview");
    const status = $("#dashboard-load-status");
    if (target) target.replaceChildren(node("p", "dashboard-muted", "Building a " + minutes + "-minute plan…"));
    try {
      const res = await fetch("/api/intelligence/plan/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ plan_date: localDate(), available_minutes: Number(minutes) }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(body.detail || "Could not generate plan.");
      renderPlan(body);
      if (status) status.textContent = "Updated today’s plan for a " + minutes + "-minute session.";
      window.PreppedToast?.("Generated today’s " + minutes + "-minute plan locally.");
    } catch (error) {
      if (target) target.replaceChildren(node("p", "dashboard-muted", error.message));
    }
  }

  function renderStats(progress, overview) {
    $("#dashboard-lessons-completed").textContent = String(progress.lessons_completed ?? 0);
    $("#dashboard-skills-active").textContent = String(overview.summary?.skills_with_activity ?? 0);
    $("#dashboard-reviews-due").textContent = String(overview.summary?.due_memory_items ?? 0);
  }

  function renderHeroAndEmptyState(progress, plan, progressOverview, profilePayload) {
    const heroTitle = $("#dashboard-hero-title");
    const heroNote = $("#dashboard-hero-note");
    const heroWhy = $("#dashboard-hero-why");
    const heroDismiss = $("#dashboard-hero-dismiss");
    const firstTimeCard = $("#dashboard-first-time-card");
    const profileCallout = $("#dashboard-profile-callout");

    const doneLessons = Number(progress?.lessons_completed || 0);
    const donePractice = Number(progressOverview?.summary?.practice_sessions_completed || 0);
    const doneInterviews = Number(progressOverview?.summary?.interviews_completed || 0);
    const totalCompleted = doneLessons + donePractice + doneInterviews;

    // Show non-blocking optional profile callout when unconfigured (unless dismissed this session)
    if (profileCallout) {
      const configured = Boolean(profilePayload?.configured);
      let calloutDismissed = false;
      try { calloutDismissed = sessionStorage.getItem("prepped:hide_profile_callout") === "1"; } catch {}
      profileCallout.classList.toggle("hidden", configured || calloutDismissed);
    }

    // Teaching empty state for brand-new learners
    if (firstTimeCard) {
      firstTimeCard.classList.toggle("hidden", totalCompleted > 0);
    }

    // Explainable Hero Next Action
    const recs = Array.isArray(progressOverview?.recommendations) ? progressOverview.recommendations : [];
    const topRec = recs[0] || null;
    activeHeroRecommendation = topRec;
    const planItems = plan?.plan?.items || [];
    const planDone = planItems.length > 0 && planItems.every((i) => i.status === "completed");

    if (heroTitle) {
      if (planDone) {
        heroTitle.textContent = "Today’s checklist is complete";
      } else if (topRec && topRec.title) {
        heroTitle.textContent = topRec.title;
      } else if (doneLessons === 0) {
        heroTitle.textContent = "Start your first 5-minute practice";
      } else {
        heroTitle.textContent = "Pick up where you left off";
      }
    }

    if (heroWhy && heroDismiss) {
      if (topRec && topRec.reason && !planDone) {
        heroWhy.textContent = "Why this: " + topRec.reason;
        heroWhy.classList.remove("hidden");
        const canDismiss = Boolean(topRec.kind && topRec.target_id);
        heroDismiss.classList.toggle("hidden", !canDismiss);
      } else {
        heroWhy.textContent = "";
        heroWhy.classList.add("hidden");
        heroDismiss.classList.add("hidden");
      }
    }

    if (heroNote && planDone) {
      heroNote.textContent = "You finished every planned item for today. Take a breather or run an optional speaking rep.";
    }

    const heroLearnBtn = $("#dashboard-learn-button");
    if (heroLearnBtn) {
      const recTitle = String(topRec?.title || "").toLowerCase();
      const recKind = String(topRec?.kind || "").toLowerCase();
      if (!planDone && (recKind.includes("resume") || recTitle.includes("resume"))) {
        heroLearnBtn.textContent = "Resume lesson →";
      } else if (!planDone && recKind.includes("lesson") && topRec?.target_id) {
        heroLearnBtn.textContent = "Start recommended lesson →";
      } else {
        heroLearnBtn.textContent = "Explore learning path →";
      }
    }

    const stepper = $("#dashboard-hero-stepper");
    const badge = $("#dashboard-hero-progress-badge");
    if (stepper) {
      stepper.replaceChildren();
      const totalSteps = Math.max(3, Math.min(5, planItems.length || 5));
      const completedSteps = planItems.length
        ? planItems.filter((i) => i.status === "completed").length
        : Math.min(totalSteps, doneLessons);
      if (badge) {
        badge.textContent = planDone
          ? "Completed"
          : "Step " + Math.min(completedSteps + 1, totalSteps) + " of " + totalSteps;
      }
      for (let i = 1; i <= totalSteps; i += 1) {
        const isDone = i <= completedSteps;
        const isCurrent = !planDone && i === completedSteps + 1;
        const item = node("div", "hero-step-node" + (isDone ? " is-done" : isCurrent ? " is-current" : ""));
        const circle = node("span", "hero-step-circle", isDone ? "✓" : String(i).padStart(2, "0"));
        const lbl = node("span", "hero-step-idx", String(i).padStart(2, "0"));
        item.append(circle, lbl);
        stepper.append(item);
      }
    }
  }

  async function loadDashboard() {
    if (loading) return;
    loading = true;
    try {
      const results = await Promise.allSettled([
        request("/api/profile"),
        request("/api/learning/catalog"),
        request("/api/learning/progress"),
        request("/api/intelligence/overview"),
        request("/api/intelligence/plan?plan_date=" + encodeURIComponent(localDate())),
        request("/api/memory/review/queue"),
        request("/api/progress/overview"),
        request("/api/realworld/sprints"),
      ]);
      const [
        profileResult,
        catalogResult,
        progressResult,
        overviewResult,
        planResult,
        memoryQueueResult,
        progressOverviewResult,
        sprintsResult,
      ] = results;

      const failedSections = results
        .slice(0, 5)
        .flatMap((result, index) =>
          result.status === "rejected"
            ? [["profile", "learning path", "lesson activity", "learning summary", "today’s plan"][index]]
            : []
        );
      const status = $("#dashboard-load-status");
      if (status) {
        status.textContent = failedSections.length
          ? "Some dashboard details could not be refreshed: " + failedSections.join(", ") + ". Refresh to try again."
          : "Dashboard refreshed. Your saved activity is up to date.";
      }

      if (profileResult.status === "fulfilled") {
        const profile = profileResult.value.profile;
        const name = profile?.display_name?.trim();
        $("#dashboard-greeting").textContent = name ? "WELCOME BACK, " + name.toUpperCase() : "TODAY";
        const pageTitle = $("#page-title");
        if (pageTitle) pageTitle.textContent = timeGreeting(name);
        const labels = {
          english_fluency: "Build confidence and fluency in everyday English.",
          placement_interviews: "Prepare to communicate clearly in placement conversations.",
          technical_interviews: "Practise explaining technical ideas with clarity.",
          project_communication: "Get better at explaining the work you do.",
          professional_communication: "Build clear, confident professional communication.",
        };
        if (profile?.primary_goal) {
          $("#dashboard-goal").textContent =
            labels[profile.primary_goal] || "Build clear English and interview confidence, one short session at a time.";
        }
      }

      if (catalogResult.status === "fulfilled" && progressResult.status === "fulfilled") {
        renderPath(catalogResult.value, progressResult.value);
      } else {
        $("#dashboard-track-description").textContent =
          "Your learning path could not be loaded. You can still open Learn from the navigation.";
      }

      if (progressResult.status === "fulfilled" && overviewResult.status === "fulfilled") {
        renderStats(progressResult.value, overviewResult.value);
      }
      if (planResult.status === "fulfilled") {
        renderPlan(planResult.value);
      } else {
        $("#dashboard-plan-preview").replaceChildren(node("p", "dashboard-muted", "Your saved plan could not be loaded right now."));
      }

      const memTarget = $("#dashboard-memory-preview");
      if (memTarget) {
        memTarget.replaceChildren();
        const qPayload = memoryQueueResult.status === "fulfilled" ? memoryQueueResult.value : {};
        const q = qPayload.items || [];
        const estMin = qPayload.estimated_minutes || 0;
        if (!q.length) {
          memTarget.append(node("p", "dashboard-muted", "No cards due right now. Open Memory to install a 1-click Starter Deck."));
        } else {
          if (estMin) memTarget.append(node("p", "dashboard-muted", q.length + " FSRS-6 card(s) due · ~" + estMin + " min"));
          q.slice(0, 3).forEach((item) => {
            const row = node("div", "dashboard-memory-item");
            row.append(node("span", "chip t", item.item_type || "card"), node("strong", "dashboard-memory-front", item.front));
            memTarget.append(row);
          });
          if (q.length > 3) memTarget.append(node("p", "dashboard-muted", (q.length - 3) + " more due in Memory."));
          const memCta = node("button", "button button-quiet dashboard-memory-cta", "Start review queue →");
          memCta.type = "button";
          memCta.addEventListener("click", () => $("#memory-toggle")?.click());
          memTarget.append(memCta);
        }
      }

      if (progressOverviewResult.status === "fulfilled") {
        renderRhythmAndSparklines(progressOverviewResult.value);
      }

      renderHeroAndEmptyState(
        progressResult.status === "fulfilled" ? progressResult.value : null,
        planResult.status === "fulfilled" ? planResult.value : null,
        progressOverviewResult.status === "fulfilled" ? progressOverviewResult.value : null,
        profileResult.status === "fulfilled" ? profileResult.value : null
      );

      const sprintBanner = $("#dashboard-sprint-banner");
      const activeSprint = sprintsResult?.status === "fulfilled" ? sprintsResult.value?.active_sprint : null;
      if (sprintBanner) {
        if (!activeSprint) {
          sprintBanner.classList.add("hidden");
        } else {
          sprintBanner.classList.remove("hidden");
          const daysLeft = Number(activeSprint.days_remaining ?? 0);
          const countEl = $("#dashboard-sprint-countdown");
          const titleEl = $("#dashboard-sprint-title");
          const mileEl = $("#dashboard-sprint-milestone");
          if (countEl) {
            countEl.textContent = daysLeft === 0 ? "INTERVIEW DAY" : `INTERVIEW IN ${daysLeft} DAY${daysLeft === 1 ? "" : "S"}`;
          }
          if (titleEl) {
            titleEl.textContent = `${activeSprint.company} · ${activeSprint.role} (${activeSprint.completed_days}/${activeSprint.total_days} days done)`;
          }
          if (mileEl && activeSprint.today_milestone) {
            mileEl.textContent = `Next focus — Day ${activeSprint.today_milestone.day}: ${activeSprint.today_milestone.title}`;
          }
        }
      }
    } catch (error) {
      $("#dashboard-track-description").textContent = error.message;
    } finally {
      loading = false;
    }
  }

  function openView(view) {
    window.PreppedApp?.showView(view);
  }

  $("#home-toggle")?.addEventListener("click", () => openView("dashboard-view"));
  $("#practice-toggle")?.addEventListener("click", () => openView("home-view"));
  $("#dashboard-learn-button")?.addEventListener("click", () => {
    const rec = activeHeroRecommendation;
    const recKind = String(rec?.kind || "").toLowerCase();
    if (rec?.target_id && recKind.includes("resume")) {
      window.dispatchEvent(new CustomEvent("prepped:open-learning-source", { detail: { attemptId: rec.target_id } }));
      return;
    }
    if (rec?.target_id && recKind.includes("lesson")) {
      window.dispatchEvent(new CustomEvent("prepped:start-lesson", { detail: { lessonId: rec.target_id } }));
      return;
    }
    $("#learning-toggle")?.click();
  });
  $("#dashboard-refresh")?.addEventListener("click",loadDashboard);
  $("#dashboard-sprint-open-btn")?.addEventListener("click", () => {
    window.PreppedApp?.showView?.("career-view");
    window.PreppedCareerStage?.("sprint");
  });
  $("#dashboard-path-link")?.addEventListener("click", () => $("#learning-toggle")?.click());
  $("#dashboard-practice-button")?.addEventListener("click", () => openView("home-view"));
  $("#dashboard-progress-link")?.addEventListener("click", () => {
    window.PreppedApp?.showView("progress-view");
    window.PreppedUI?.setProgressTab?.("plan");
  });
  $("#dashboard-rhythm-link")?.addEventListener("click", () => {
    window.PreppedApp?.showView("progress-view");
    window.PreppedUI?.setProgressTab?.("overview");
  });
  $("#dashboard-memory-link")?.addEventListener("click", () => $("#memory-toggle")?.click());
  $("#dashboard-quick-setup-btn")?.addEventListener("click", (e) => {
    window.PreppedUI?.openOnboarding?.(e.currentTarget);
  });
  $("#dashboard-profile-callout-dismiss")?.addEventListener("click", () => {
    try { sessionStorage.setItem("prepped:hide_profile_callout", "1"); } catch {}
    $("#dashboard-profile-callout")?.classList.add("hidden");
  });
  $("#today-reentry-dismiss")?.addEventListener("click", () => {
    $("#today-reentry-banner")?.classList.add("hidden");
  });
  $("#today-start-baseline-btn")?.addEventListener("click", () => {
    $("#learning-toggle")?.click();
    window.setTimeout(() => $("#learning-diagnostic-start")?.click(), 220);
  });
  $("#today-start-intro-btn")?.addEventListener("click", () => {
    $("#practice-toggle")?.click();
    window.setTimeout(() => {
      const chip = document.querySelector('#scenario-picker-bar button[data-scenario-id="self-introduction-60s"]');
      if (chip) chip.click();
    }, 180);
  });
  $("#dashboard-hero-dismiss")?.addEventListener("click", async () => {
    if (!activeHeroRecommendation?.kind || !activeHeroRecommendation?.target_id) return;
    try {
      await fetch("/api/progress/recommendations/dismiss", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          kind: activeHeroRecommendation.kind,
          target_id: activeHeroRecommendation.target_id,
          title: activeHeroRecommendation.title || "",
          reason: activeHeroRecommendation.reason || "",
        }),
      });
      window.PreppedToast?.("Suggestion hidden. You can restore it in Progress.");
      loadDashboard();
    } catch {}
  });

  for (const btn of document.querySelectorAll(".today-plan-pick")) {
    btn.addEventListener("click", () => generateQuickPlan(Number(btn.dataset.quickPlan || 10)));
  }

  $("#dashboard-hostel-warmup")?.addEventListener("click", () => {
    const due = Number($("#dashboard-reviews-due")?.textContent || 0);
    if (due > 0) {
      $("#memory-toggle")?.click();
      window.PreppedToast?.("2-Min Speaking Warm-Up: flip 2 Memory cards aloud, then try a quick speaking rep.");
    } else {
      $("#dashboard-warmup-button")?.click();
    }
  });

  function updateNavigation(view) {
    const active =
      view === "dashboard-view"
        ? "home-toggle"
        : view === "learning-view"
        ? "learning-toggle"
        : view === "memory-view"
        ? "memory-toggle"
        : view === "career-view"
        ? "career-toggle"
        : view === "progress-view"
        ? "progress-toggle"
        : view === "profile-view"
        ? "profile-nav-toggle"
        : view === "history-view"
        ? "history-toggle"
        : ["home-view", "practice-view", "feedback-view"].includes(view)
        ? "practice-toggle"
        : null;
    for (const id of [
      "home-toggle",
      "learning-toggle",
      "practice-toggle",
      "career-toggle",
      "memory-toggle",
      "progress-toggle",
      "profile-nav-toggle",
      "history-toggle",
    ]) {
      const button = $("#" + id);
      if (!button) continue;
      button.classList.toggle("is-active", id === active);
      if (id === active) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    }
  }

  window.addEventListener("prepped:viewchange", (event) => {
    const view = event.detail?.view;
    if (view !== "dashboard-view") $("#dashboard-view")?.classList.add("hidden");
    updateNavigation(view);
  });
  window.addEventListener("prepped:navigation", (event) => {
    const view = event.detail?.view;
    updateNavigation(view);
    if (view === "dashboard-view") {
      $("#dashboard-view")?.classList.remove("hidden");
      loadDashboard();
    }
  });

  checkReentryBanner();
  loadDashboard();
  window.PreppedDashboard = { refresh: loadDashboard };
})();
