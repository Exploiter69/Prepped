(() => {
  "use strict";
  const $ = (selector) => document.querySelector(selector);
  const state = { items: [], queue: [], editingId: null, revealed: false, audio: null, audioUrl: null, calmBatchLimit: null, voiceVerifyMode: false, lastRecallVerification: null, starterCategory: "All" };

  async function speakMemoryText(text, triggerButton) {
    const clean = String(text || "").trim();
    if (!clean) return;
    if (state.audio) { state.audio.pause(); state.audio = null; }
    if (state.audioUrl) { URL.revokeObjectURL(state.audioUrl); state.audioUrl = null; }
    const origLabel = triggerButton ? triggerButton.textContent : "";
    if (triggerButton) { triggerButton.disabled = true; triggerButton.textContent = "Loading audio…"; }
    try {
      const speed = Number(window.PreppedPrefs?.ttsSpeed || 1.0);
      const res = await fetch("/api/voice/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: clean.slice(0, 1000), speed }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(typeof body.detail === "string" ? body.detail : "Spoken audio is unavailable right now.");
      }
      const blob = await res.blob();
      state.audioUrl = URL.createObjectURL(blob);
      const audio = new Audio(state.audioUrl);
      state.audio = audio;
      audio.onended = () => {
        if (triggerButton) { triggerButton.disabled = false; triggerButton.textContent = origLabel; }
      };
      audio.onerror = () => {
        setStatus("Audio playback could not start. You can continue reviewing by reading.", true);
        if (triggerButton) { triggerButton.disabled = false; triggerButton.textContent = origLabel; }
      };
      await audio.play();
      if (triggerButton) { triggerButton.disabled = false; triggerButton.textContent = origLabel; }
    } catch (error) {
      setStatus(error.message || "Audio is unavailable. Review remains fully usable by reading.", true);
      if (triggerButton) { triggerButton.disabled = false; triggerButton.textContent = origLabel; }
    }
  }
  const typeLabels = { word: "Word", phrase: "Phrase", correction: "Correction", concept: "Concept", example: "Example" };

  async function request(url, options = {}) {
    const response = await fetch(url, {
      ...options,
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    });
    if (response.status === 204) return null;
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = body.detail;
      const message = typeof detail === "string" ? detail : detail?.message || "The request could not be completed.";
      const error = new Error(message);
      error.detail = detail;
      throw error;
    }
    return body;
  }

  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
  }

  function setStatus(message, isError = false) {
    const status = $("#memory-status");
    if (!status) return;
    status.textContent = message;
    status.classList.toggle("error", isError);
  }

  async function load() {
    try {
      const [items, queue, stats, decksRes, prefsRes] = await Promise.all([
        request("/api/memory/items?status=all"),
        request("/api/memory/review/queue"),
        request("/api/memory/stats"),
        request("/api/memory/starter-decks").catch(() => ({ decks: [] })),
        request("/api/preferences").catch(() => ({ preferences: {} })),
      ]);
      state.items = items.items;
      state.queue = queue.items;
      state.starterDecks = decksRes.decks || [];
      const p = prefsRes.preferences || {};
      if ($("#memory-target-date")) $("#memory-target-date").value = p.placement_target_date || "";
      if ($("#memory-daily-cap")) $("#memory-daily-cap").value = String(p.daily_review_cap || 30);
      if ($("#memory-enable-fuzz")) $("#memory-enable-fuzz").checked = p.enable_fuzz !== false;
      const easySet = new Set(Array.isArray(p.easy_days) ? p.easy_days : []);
      for (const cb of document.querySelectorAll('input[name="memory-easy-day"]')) {
        cb.checked = easySet.has(cb.value);
      }
      renderStats(stats);
      renderStarterDecks();
      renderItems();
      renderQueue();
      setStatus("FSRS-6 · Stored locally");
    } catch (error) {
      setStatus(error.message, true);
    }
  }

  function openMemoryEditorModal() {
    const modal = $("#memory-editor-modal");
    if (!modal) return;
    modal.classList.remove("hidden");
    $("#memory-front")?.focus();
  }

  function closeMemoryEditorModal() {
    $("#memory-editor-modal")?.classList.add("hidden");
  }

  function renderStarterDecks() {
    const target = $("#memory-starter-decks");
    if (!target) return;
    const detailsEl = $("#memory-starter-decks-details");
    if (detailsEl) {
      if (!detailsEl.dataset.toggleBound) {
        detailsEl.dataset.toggleBound = "1";
        detailsEl.addEventListener("toggle", () => {
          if (detailsEl.dataset.programmatic !== "1") detailsEl.dataset.userToggled = "1";
        });
      }
      if (!detailsEl.dataset.userToggled) {
        detailsEl.dataset.programmatic = "1";
        detailsEl.open = state.items.length === 0;
        detailsEl.dataset.programmatic = "";
      }
    }
    target.replaceChildren();
    const decks = state.starterDecks || [];
    const categories = ["All", ...Array.from(new Set(decks.map((d) => d.category || "Foundations")))];
    if (!categories.includes(state.starterCategory)) state.starterCategory = "All";

    if (categories.length > 2) {
      const filterBar = node("div", undefined, "starter-deck-filters");
      filterBar.setAttribute("role", "tablist");
      filterBar.setAttribute("aria-label", "Filter starter decks by category");
      for (const cat of categories) {
        const chip = node("button", cat, "starter-deck-filter-btn" + (state.starterCategory === cat ? " is-active" : ""));
        chip.type = "button";
        chip.setAttribute("role", "tab");
        chip.setAttribute("aria-selected", String(state.starterCategory === cat));
        chip.addEventListener("click", () => {
          state.starterCategory = cat;
          renderStarterDecks();
        });
        filterBar.append(chip);
      }
      target.append(filterBar);
    }

    const visibleDecks = state.starterCategory === "All"
      ? decks
      : decks.filter((d) => (d.category || "Foundations") === state.starterCategory);

    const listWrap = node("div", undefined, "starter-deck-scroll");
    for (const deck of visibleDecks) {
      const row = node("div", undefined, "starter-deck-item");
      row.dataset.deckId = deck.id;
      const copy = node("div");
      const metaParts = [deck.category || "Foundations", deck.card_count + " cards"];
      if (Number(deck.installed_count || 0) > 0) {
        metaParts.push(deck.installed_count + "/" + deck.card_count + " saved");
      }
      copy.append(
        node("span", metaParts.join(" · "), "starter-deck-meta"),
        node("strong", deck.title),
        node("small", deck.description, "section-help")
      );
      const fullyInstalled = Number(deck.installed_count || 0) >= Number(deck.card_count || 0) && Number(deck.card_count || 0) > 0;
      const btn = node("button", fullyInstalled ? "Saved ✓" : "Install", "button button-quiet");
      btn.type = "button";
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          const res = await request("/api/memory/starter-decks/" + encodeURIComponent(deck.id) + "/install", { method: "POST" });
          window.PreppedToast?.(res.added ? `Added ${res.added} cards from ${deck.title}.` : `${deck.title} is already in your deck.`);
          await load();
        } catch (err) {
          setStatus(err.message, true);
        } finally {
          btn.disabled = false;
        }
      });
      row.append(copy, btn);
      listWrap.append(row);
    }
    target.append(listWrap);
  }

  function renderStats(stats) {
    const target = $("#memory-stats");
    target.replaceChildren();
    const pills = [
      [stats.due, "Due today", stats.due > 0 ? "chip a" : "chip t"],
      [stats.active, "Active cards", "chip"],
      [stats.reviews_completed, "Reviews completed", "chip g"],
    ];
    if (stats.suspended > 0) pills.push([stats.suspended, "Paused", "chip"]);
    if (stats.dismissed > 0) pills.push([stats.dismissed, "Dismissed", "chip"]);
    pills.forEach(([value, label, cls]) => {
      const pill = node("span", undefined, cls);
      pill.append(node("strong", String(value)), document.createTextNode(" " + label));
      target.append(pill);
    });
  }

  function resetForm(closeModal = true) {
    state.editingId = null;
    $("#memory-form").reset();
    $("#memory-form-title").textContent = "Save something worth remembering";
    $("#memory-form-submit").textContent = "Save to memory";
    $("#memory-form-cancel").classList.add("hidden");
    $("#memory-source-note").textContent = "Saved locally on this device. Items from lessons keep a link to their source.";
    if (closeModal) closeMemoryEditorModal();
  }

  function renderItems() {
    const detailsEl = $("#memory-starter-decks-details");
    if (detailsEl && !detailsEl.dataset.userToggled) {
      detailsEl.dataset.programmatic = "1";
      detailsEl.open = state.items.length === 0;
      detailsEl.dataset.programmatic = "";
    }
    const target = $("#memory-items");
    target.replaceChildren();
    if (!state.items.length) {
      target.append(node("p", "No saved items yet. Save a useful word, phrase, correction, or concept when you choose to keep it.", "history-empty"));
      return;
    }
    for (const item of state.items) {
      const card = node("article", undefined, "memory-item");
      card.dataset.sourceType = item.source_type || "manual";
      const header = node("div", undefined, "memory-item-heading");
      header.append(node("span", typeLabels[item.item_type] || item.item_type, "meta-label"));
      header.append(node("span", item.dismissed_at ? "Dismissed" : item.status === "suspended" ? "Paused" : "Active", "status"));
      card.append(header, node("h4", item.front), node("p", item.back));
      if (item.source_title || item.source_excerpt) {
        const source = node("p", [item.source_title, item.source_excerpt].filter(Boolean).join(" · "), "section-help");
        card.append(source);
      }
      const due = item.dismissed_at
        ? "Dismissed from active memory"
        : item.status === "active"
          ? "Next review: " + new Date(item.due_at).toLocaleDateString()
          : "Reviews paused until resumed";
      card.append(node("p", due, "section-help"));
      const actions = node("div", undefined, "memory-actions");
      const primaryGroup = node("div", undefined, "memory-actions-primary");
      const secondaryGroup = node("div", undefined, "memory-actions-secondary");
      const listen = node("button", "Listen", "button button-secondary memory-primary-act");
      listen.type = "button";
      listen.addEventListener("click", () => speakMemoryText(item.front + ". " + item.back, listen));
      const edit = node("button", "Edit", "button button-secondary memory-primary-act");
      edit.type = "button";
      edit.addEventListener("click", () => editItem(item));
      primaryGroup.append(listen, edit);
      if (item.dismissed_at) {
        const restore = node("button", "Restore", "button button-quiet memory-secondary-act");
        restore.type = "button";
        restore.addEventListener("click", () => restoreItem(item));
        secondaryGroup.append(restore);
      } else {
        const pause = node("button", item.status === "active" ? "Suspend" : "Resume", "button button-quiet memory-secondary-act");
        pause.type = "button";
        pause.addEventListener("click", () => changeStatus(item, item.status === "active" ? "suspended" : "active"));
        const dismiss = node("button", "Dismiss", "button button-quiet memory-secondary-act");
        dismiss.type = "button";
        dismiss.addEventListener("click", () => dismissItem(item));
        secondaryGroup.append(pause, dismiss);
      }
      actions.append(primaryGroup, secondaryGroup);
      const history = node("button", "Review history", "button button-quiet");
      history.type = "button";
      history.addEventListener("click", async () => {
        const existing = card.querySelector(".memory-history");
        if (existing) { existing.remove(); return; }
        try {
          const result = await request("/api/memory/items/" + encodeURIComponent(item.id) + "/reviews");
          const list = node("div", undefined, "memory-history");
          list.append(node("strong", "Review history (" + result.count + ")"));
          if (!result.reviews.length) list.append(node("p", "No reviews yet.", "section-help"));
          result.reviews.forEach((review) => {
            list.append(node("p", review.rating.toUpperCase() + " · " +
              new Date(review.reviewed_at).toLocaleString() + " · next: " +
              new Date(review.next_due_at).toLocaleDateString(), "section-help"));
          });
          card.append(list);
        } catch (error) { setStatus(error.message, true); }
      });
      history.className = "button button-quiet memory-secondary-act";
      const remove = node("button", "Delete", "button button-quiet memory-secondary-act button-danger-text");
      remove.type = "button";
      remove.addEventListener("click", () => deleteItem(item));
      secondaryGroup.append(history, remove);
      card.append(actions);
      target.append(card);
    }
  }

  function editItem(item) {
    state.editingId = item.id;
    $("#memory-type").value = item.item_type;
    $("#memory-front").value = item.front;
    $("#memory-back").value = item.back;
    $("#memory-form-title").textContent = "Edit saved item";
    $("#memory-form-submit").textContent = "Save changes";
    $("#memory-form-cancel").textContent = "Cancel edit";
    $("#memory-form-cancel").classList.remove("hidden");
    $("#memory-source-note").textContent = "Editing preserves the original source and review history.";
    openMemoryEditorModal();
  }

  async function changeStatus(item, status) {
    try {
      await request("/api/memory/items/" + encodeURIComponent(item.id) + "/status?status=" + status, { method: "PATCH" });
      await load();
    } catch (error) { setStatus(error.message, true); }
  }

  async function dismissItem(item) {
    try {
      await request("/api/memory/items/" + encodeURIComponent(item.id) + "/dismiss", { method: "POST" });
      await load();
      setStatus("Dismissed. The item and its review history remain available in your library.");
    } catch (error) { setStatus(error.message, true); }
  }

  async function restoreItem(item) {
    try {
      await request("/api/memory/items/" + encodeURIComponent(item.id) + "/restore", { method: "POST" });
      await load();
      setStatus("Restored. The previous review schedule is preserved.");
    } catch (error) { setStatus(error.message, true); }
  }

  let lastDeletedItem = null;
  let undoHideTimer = null;

  async function deleteItem(item) {
    if (!window.confirm("Delete this saved item and its review history? You can undo right after deleting.")) return;
    try {
      await request("/api/memory/items/" + encodeURIComponent(item.id), { method: "DELETE" });
      lastDeletedItem = {
        item_type: item.item_type || "phrase",
        front: item.front || "",
        back: item.back || "",
        source_type: item.source_type || "manual",
        source_id: item.source_id || null,
        source_title: item.source_title || null,
        source_excerpt: item.source_excerpt || null,
      };
      if (state.editingId === item.id) resetForm();
      await load();
      const undoBar = $("#memory-undo-bar");
      const undoText = $("#memory-undo-text");
      if (undoBar && undoText) {
        undoText.textContent = "Deleted “" + lastDeletedItem.front.slice(0, 60) + "”.";
        undoBar.classList.remove("hidden");
        window.clearTimeout(undoHideTimer);
        undoHideTimer = window.setTimeout(() => { undoBar.classList.add("hidden"); lastDeletedItem = null; }, 8000);
      }
    } catch (error) { setStatus(error.message, true); }
  }

  function renderQueue() {
    const target = $("#memory-review");
    const backlogBanner = $("#memory-backlog-banner");
    const backlogText = $("#memory-backlog-text");
    const calmBtn = $("#memory-calm-batch-btn");
    const fullBtn = $("#memory-show-all-due-btn");
    const capPill = $("#memory-queue-cap-pill");
    target.replaceChildren();

    const totalDue = state.queue.length;
    if (backlogBanner && backlogText) {
      if (totalDue > 30) {
        backlogBanner.classList.remove("hidden");
        if (state.calmBatchLimit) {
          backlogText.textContent = "Calm batch active: reviewing 15 of " + totalDue + " due cards today so you rebuild momentum without burnout.";
          calmBtn?.classList.add("hidden");
          fullBtn?.classList.remove("hidden");
        } else {
          backlogText.textContent = "You have " + totalDue + " due cards after a break — review a calm batch of 15 today?";
          calmBtn?.classList.remove("hidden");
          fullBtn?.classList.add("hidden");
        }
      } else {
        backlogBanner.classList.add("hidden");
        state.calmBatchLimit = null;
      }
    }

    const effectiveTotal = state.calmBatchLimit ? Math.min(totalDue, state.calmBatchLimit) : totalDue;
    if (capPill) {
      if (totalDue > 0) {
        capPill.textContent = effectiveTotal + " in session" + (state.calmBatchLimit ? " · capped" : "");
        capPill.classList.remove("hidden");
      } else {
        capPill.classList.add("hidden");
      }
    }

    if (!totalDue) {
      const emptyBox = node("div", undefined, "memory-caught-up");
      if (!state.items.length) {
        emptyBox.append(
          node("span", "GETTING STARTED", "chip t"),
          node("h4", "Save phrases from your real speaking turns"),
          node("p", "When feedback flags a sharper phrasing or correction in Speak, Learn, or Career, click Save to Memory — or add your first card now.", "section-help")
        );
        const addBtn = node("button", "+ Add your first card", "button button-primary");
        addBtn.type = "button";
        addBtn.addEventListener("click", () => $("#memory-open-editor")?.click());
        emptyBox.append(addBtn);
      } else {
        emptyBox.append(
          node("span", "ALL CAUGHT UP", "chip g"),
          node("h4", "You're clear for today"),
          node("p", "You're clear for now. Saved active cards will appear here when their review date arrives.", "history-empty")
        );
        const speakBtn = node("button", "Practice speaking aloud →", "button button-secondary");
        speakBtn.type = "button";
        speakBtn.addEventListener("click", () => $("#practice-toggle")?.click());
        emptyBox.append(speakBtn);
      }
      target.append(emptyBox);
      return;
    }

    const item = state.queue[0];
    const deckWrap = node("div", undefined, "memory-deck-stack" + (effectiveTotal > 1 ? " has-stack" : ""));
    const card = node("article", undefined, "memory-review-card");
    const topMeta = node("div", undefined, "memory-card-top");
    const typeChip = node("span", (typeLabels[item.item_type] || item.item_type || "Card").toUpperCase() + " · CARD 1 OF " + effectiveTotal, "chip a memory-type-pill");
    topMeta.append(typeChip);
    card.append(topMeta);
    const promptH3 = node("h3", undefined, "memory-deck-prompt");
    if (item.item_type === "correction") {
      promptH3.append(node("span", "Instead of: ", "memory-prefix-instead"), document.createTextNode(item.front));
    } else {
      promptH3.textContent = item.front;
    }
    card.append(promptH3);
    const listenPrompt = node("button", "▶ Listen to prompt", "button button-quiet memory-audio-btn");
    listenPrompt.type = "button";
    listenPrompt.addEventListener("click", () => speakMemoryText(item.front, listenPrompt));
    card.append(listenPrompt);
    if (state.voiceVerifyMode) {
      card.append(buildRecallVerifyPanel(item));
    }

    if (!state.revealed) {
      const reveal = node("button", "Show answer", "button button-secondary");
      reveal.type = "button";
      reveal.addEventListener("click", () => { state.revealed = true; renderQueue(); });
      card.append(reveal);
    } else {
      const ansEl = node("p", undefined, "memory-review-answer");
      if (item.item_type === "correction") {
        ansEl.append(node("span", "Say: ", "memory-prefix-say"), document.createTextNode(item.back));
      } else {
        ansEl.textContent = item.back;
      }
      card.append(ansEl);
      const listenAnswer = node("button", "▶ Listen to answer", "button button-quiet memory-audio-btn");
      listenAnswer.type = "button";
      listenAnswer.addEventListener("click", () => speakMemoryText(item.back, listenAnswer));
      card.append(listenAnswer);
      if (item.source_title || item.source_excerpt) {
        const srcChip = node("div", undefined, "memory-source-chip");
        srcChip.append(
          node("span", "Source: " + (item.source_title || item.source_type || "Local session"), "meta-label")
        );
        if (item.source_excerpt) {
          srcChip.append(node("p", "“" + String(item.source_excerpt).slice(0, 180) + "”", "section-help"));
        }
        card.append(srcChip);
      }
      const prompt = node("p", "Say the phrasing aloud once, then rate your recall honestly:", "section-help");
      card.append(prompt);
      const fsrsMeta = [];
      if (item.fsrs_stability > 0) fsrsMeta.push("Stability " + Number(item.fsrs_stability).toFixed(1) + "d");
      if (item.retrievability != null) fsrsMeta.push("Recall " + Math.round(item.retrievability * 100) + "%");
      if (fsrsMeta.length) card.append(node("p", "FSRS-6 · " + fsrsMeta.join(" · "), "section-help"));

      const spokenWrap = node("div", undefined, "memory-spoken-recall");
      const spokenBtn = node("button", "Check aloud (mic)", "button button-quiet memory-audio-btn");
      spokenBtn.type = "button";
      const spokenOut = node("p", "", "section-help");
      spokenBtn.addEventListener("click", async () => {
        if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
          spokenOut.textContent = "Microphone check unavailable in this browser.";
          return;
        }
        spokenBtn.disabled = true;
        spokenOut.textContent = "Listening for 4 seconds… speak the phrase aloud.";
        try {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          const rec = new MediaRecorder(stream);
          const chunks = [];
          rec.ondataavailable = (ev) => { if (ev.data?.size) chunks.push(ev.data); };
          rec.onstop = async () => {
            stream.getTracks().forEach((t) => t.stop());
            const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
            try {
              const resp = await fetch("/api/voice/transcribe", { method: "POST", headers: { "Content-Type": blob.type || "application/octet-stream" }, body: blob });
              const data = await resp.json().catch(() => ({}));
              spokenOut.textContent = resp.ok && data.text ? "Heard: “" + data.text + "”" : (data.detail || "No speech detected.");
            } catch {
              spokenOut.textContent = "Local STT unavailable right now.";
            } finally {
              spokenBtn.disabled = false;
            }
          };
          rec.start();
          window.setTimeout(() => { if (rec.state !== "inactive") rec.stop(); }, 4000);
        } catch {
          spokenOut.textContent = "Microphone permission denied.";
          spokenBtn.disabled = false;
        }
      });
      spokenWrap.append(spokenBtn, spokenOut);
      card.append(spokenWrap);

      const previews = item.interval_previews || {};
      const suggestedRating = state.lastRecallVerification?.suggested_rating || "";
      const ratings = node("div", undefined, "memory-ratings memory-rating-dock");
      [["again", "Again", "1"], ["hard", "Hard", "2"], ["good", "Good", "3"], ["easy", "Easy", "4"]].forEach(([rating, label, key]) => {
        const days = previews[rating];
        const intervalText = days != null ? (Number(days) === 0 ? "10m" : days + "d") : "";
        const isSuggested = suggestedRating === rating;
        const button = node("button", undefined, "button button-secondary memory-rate-btn rate-" + rating + (isSuggested ? " is-suggested" : ""));
        button.type = "button";
        button.dataset.rating = rating;
        button.append(
          node("kbd", key, "memory-rate-key"),
          node("span", label, "memory-rate-label")
        );
        if (intervalText) {
          button.append(node("span", "· " + intervalText, "memory-rate-interval"));
        }
        button.addEventListener("click", () => submitReview(item, rating));
        ratings.append(button);
      });
      card.append(ratings);
    }
    deckWrap.append(card);
    target.append(deckWrap);
  }


  function buildRecallVerifyPanel(item) {
    const wrap = node("div", undefined, "memory-verify-panel");
    wrap.id = "memory-recall-verify-box";
    const head = node("div", undefined, "memory-verify-head");
    head.append(
      node("span", "RECALL VERIFICATION", "meta-label"),
      node("span", "Speak or type the target phrasing before rating", "section-help")
    );
    const row = node("div", undefined, "memory-verify-row");
    const input = document.createElement("input");
    input.type = "text";
    input.id = "memory-recall-verify-input";
    input.maxLength = 600;
    input.placeholder = "Type or speak the target phrasing from memory…";
    const checkBtn = node("button", "Verify recall", "button button-secondary");
    checkBtn.type = "button";
    checkBtn.id = "memory-recall-verify-btn";
    row.append(input, checkBtn);

    const out = node("p", "", "section-help memory-verify-result");
    out.id = "memory-recall-verify-result";
    out.setAttribute("role", "status");
    out.setAttribute("aria-live", "polite");
    if (state.lastRecallVerification) {
      out.textContent = state.lastRecallVerification.verdict_note;
    }

    checkBtn.addEventListener("click", async () => {
      const spoken = input.value.trim();
      if (!spoken) {
        out.textContent = "Enter or speak your recall attempt first.";
        return;
      }
      checkBtn.disabled = true;
      try {
        const res = await request("/api/realworld/verify-recall", {
          method: "POST",
          body: JSON.stringify({
            front: item.front,
            back: item.back,
            spoken_response: spoken,
            item_type: item.item_type || "phrase",
          }),
        });
        state.lastRecallVerification = res;
        state.revealed = true;
        renderQueue();
      } catch (error) {
        out.textContent = error.message || "Could not verify recall.";
        checkBtn.disabled = false;
      }
    });

    wrap.append(head, row, out);
    return wrap;
  }

  $("#memory-voice-verify-toggle")?.addEventListener("click", () => {
    state.voiceVerifyMode = !state.voiceVerifyMode;
    state.lastRecallVerification = null;
    const btn = $("#memory-voice-verify-toggle");
    if (btn) {
      btn.setAttribute("aria-pressed", String(state.voiceVerifyMode));
      btn.textContent = state.voiceVerifyMode ? "Voice-Verified Recall: On" : "Voice-Verified Recall: Off";
      btn.classList.toggle("is-active", state.voiceVerifyMode);
    }
    renderQueue();
  });

  async function submitReview(item, rating) {
    try {
      const result = await request("/api/memory/items/" + encodeURIComponent(item.id) + "/review", {
        method: "POST", body: JSON.stringify({ rating }),
      });
      state.revealed = false;
      state.lastRecallVerification = null;
      await load();
      setStatus(result.schedule_note);
    } catch (error) { setStatus(error.message, true); }
  }

  $("#memory-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = {
      item_type: $("#memory-type").value,
      front: $("#memory-front").value,
      back: $("#memory-back").value,
    };
    try {
      if (state.editingId) {
        await request("/api/memory/items/" + encodeURIComponent(state.editingId), {
          method: "PUT", body: JSON.stringify(payload),
        });
        setStatus("Saved changes. Existing review history was kept.");
      } else {
        await request("/api/memory/items", {
          method: "POST",
          body: JSON.stringify({
            ...payload,
            source_type: $("#memory-source-type").value || "manual",
            source_id: $("#memory-source-id").value || null,
            source_title: $("#memory-source-title").value || null,
            source_excerpt: $("#memory-source-excerpt").value || null,
          }),
        });
        setStatus("Saved locally. Your first review is due now.");
      }
      resetForm();
      await load();
    } catch (error) {
      if (error.detail?.existing_id) {
        const existing = state.items.find((item) => item.id === error.detail.existing_id);
        if (existing) {
          editItem(existing);
          setStatus("That item already exists. Its editor is open so you can update it instead.", true);
          return;
        }
      }
      setStatus(error.message, true);
    }
  });

  $("#memory-open-editor")?.addEventListener("click", () => {
    resetForm(false);
    openMemoryEditorModal();
  });
  $("#memory-form-cancel").addEventListener("click", () => resetForm(true));
  $("#memory-refresh").addEventListener("click", load);
  document.addEventListener("prepped:memory-save", (event) => {
    const detail = event.detail || {};
    if (!detail.stayInView && $("#memory-view")?.classList.contains("hidden")) {
      window.PreppedApp?.showView("memory-view", { focus: false });
      load();
    }
    resetForm(false);
    $("#memory-type").value = detail.item_type || "correction";
    $("#memory-form-cancel").textContent = "Discard suggestion";
    $("#memory-form-cancel").classList.remove("hidden");
    $("#memory-front").value = detail.front || "";
    $("#memory-back").value = detail.back || "";
    $("#memory-source-type").value = detail.source_type || "lesson";
    $("#memory-source-id").value = detail.source_id || "";
    $("#memory-source-title").value = detail.source_title || "";
    $("#memory-source-excerpt").value = detail.source_excerpt || "";
    $("#memory-source-note").textContent = "Review this suggestion, edit it, then choose Save to memory. Nothing is saved until you submit.";
    openMemoryEditorModal();
  });

  document.addEventListener("DOMContentLoaded", () => {
    if ($("#memory-view")) load();
    $("#memory-toggle")?.addEventListener("click", () => load());
    $("#memory-mode-tabs")?.addEventListener("click", (event) => {
      const tab = event.target.closest("[data-memory-mode]");
      if (!tab) return;
      const mode = tab.dataset.memoryMode || "all";
      for (const b of document.querySelectorAll("#memory-mode-tabs [data-memory-mode]")) {
        const on = b === tab;
        b.classList.toggle("is-active", on);
        b.setAttribute("aria-selected", String(on));
      }
      $(".memory-review-grid")?.classList.toggle("hidden", mode === "library");
      $(".memory-library-section")?.classList.toggle("hidden", mode === "queue");
    });
    $("#memory-undo-btn")?.addEventListener("click", async () => {
      if (!lastDeletedItem) return;
      const restoreCopy = lastDeletedItem;
      lastDeletedItem = null;
      window.clearTimeout(undoHideTimer);
      $("#memory-undo-bar")?.classList.add("hidden");
      try {
        await request("/api/memory/items", { method: "POST", body: JSON.stringify(restoreCopy) });
        await load();
        window.PreppedToast?.("Card restored to Memory.");
      } catch (err) {
        setStatus(err.message, true);
      }
    });
        $("#memory-calm-batch-btn")?.addEventListener("click", () => {
      state.calmBatchLimit = 15;
      renderQueue();
      window.PreppedToast?.("Calm review batch set to 15 cards.");
    });
    $("#memory-show-all-due-btn")?.addEventListener("click", () => {
      state.calmBatchLimit = null;
      renderQueue();
    });
    document.addEventListener("keydown", (event) => {
      if ($("#memory-view")?.classList.contains("hidden")) return;
      if (document.querySelector(".modal-backdrop:not(.hidden)")) return;
      const tag = (document.activeElement?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (!event.ctrlKey && !event.metaKey && !event.altKey && event.key.toLowerCase() === "e" && state.queue.length) {
        event.preventDefault();
        editItem(state.queue[0]);
      }
    });
    $("#memory-save-schedule-btn")?.addEventListener("click", async () => {
      const st = $("#memory-schedule-status");
      try {
        const cur = (await request("/api/preferences")).preferences || {};
        await request("/api/preferences", {
          method: "PUT",
          body: JSON.stringify({
            tts_speed: cur.tts_speed || 1.0,
            theme: cur.theme || "light",
            text_size: cur.text_size || "normal",
            ephemeral_audio_replay: cur.ephemeral_audio_replay !== false,
            placement_target_date: ($("#memory-target-date")?.value || "").trim() || null,
            daily_review_cap: Number($("#memory-daily-cap")?.value || 30),
            easy_days: Array.from(document.querySelectorAll('input[name="memory-easy-day"]:checked')).map((el) => el.value),
            enable_fuzz: Boolean($("#memory-enable-fuzz")?.checked),
          }),
        });
        if (st) st.textContent = "FSRS-6 schedule cap saved locally.";
        await load();
      } catch (err) {
        if (st) st.textContent = err.message;
      }
    });
  });
})();
