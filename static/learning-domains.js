/* Phase 10D — 6 Regional Indian L1-Transfer Hint Packs &
   Audio-Only "Podcast Revision" Hands-Free Memory Playlist. */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      cache: "no-store",
      headers: { Accept: "application/json", ...(opts.body ? { "Content-Type": "application/json" } : {}), ...(opts.headers || {}) },
      ...opts,
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Request failed.");
    return body;
  }

  async function speakTextLocal(text, speed = 1.0) {
    const clean = String(text || "").trim();
    if (!clean) return false;
    try {
      const res = await fetch("/api/voice/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: clean.slice(0, 600), speed }),
      });
      if (!res.ok) return false;
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      podcastState.activeAudio = audio;
      podcastState.activeUrl = url;
      await new Promise((resolve) => {
        audio.onended = resolve;
        audio.onerror = resolve;
        audio.play().catch(resolve);
      });
      if (podcastState.activeUrl === url) {
        URL.revokeObjectURL(url);
        podcastState.activeUrl = null;
        podcastState.activeAudio = null;
      }
      return true;
    } catch {
      return false;
    }
  }

  /* ========================================================================
     1. 6 Regional Indian L1-Transfer Hint Packs (Learn Workspace)
     ======================================================================== */
  let currentL1Lang = "hi";

  async function loadL1TransferPack(langCode) {
    const grid = $("#l1-transfer-grid");
    const introEl = $("#l1-transfer-intro");
    if (!grid) return;
    currentL1Lang = langCode || window.PreppedPrefs?.l1Language || "hi";
    if (currentL1Lang === "en") currentL1Lang = "hi";

    for (const tab of document.querySelectorAll("#l1-lang-tabs [data-l1-lang]")) {
      const on = tab.dataset.l1Lang === currentL1Lang;
      tab.classList.toggle("is-active", on);
      tab.setAttribute("aria-selected", String(on));
    }

    try {
      const data = await api("/api/realworld/l1-transfer-pack?lang=" + encodeURIComponent(currentL1Lang));
      const pack = data.pack;
      if (!pack) return;
      if (introEl) introEl.textContent = `${pack.name} (${pack.native_name}) · ${pack.region} — ${pack.intro}`;
      grid.replaceChildren();

      for (const h of pack.hints || []) {
        const card = document.createElement("article");
        card.className = "l1-hint-card";

        const title = document.createElement("strong");
        title.textContent = h.pattern;

        const nativeNote = document.createElement("p");
        nativeNote.className = "l1-native-note";
        nativeNote.textContent = h.native_note;

        const slip = document.createElement("p");
        slip.className = "l1-slip-line";
        slip.textContent = "✗ " + h.common_slip;

        const better = document.createElement("p");
        better.className = "l1-better-line";
        better.textContent = "✓ " + h.better_english;

        const actions = document.createElement("div");
        actions.className = "rw-card-actions";

        const playBtn = document.createElement("button");
        playBtn.type = "button";
        playBtn.className = "button button-secondary";
        playBtn.textContent = "▶ Listen";
        playBtn.addEventListener("click", async () => {
          playBtn.disabled = true;
          const ok = await speakTextLocal(h.better_english, Number(window.PreppedPrefs?.ttsSpeed || 1.0));
          if (!ok) window.PreppedToast?.("Practice saying the ✓ sentence aloud cleanly.");
          playBtn.disabled = false;
        });

        const saveBtn = document.createElement("button");
        saveBtn.type = "button";
        saveBtn.className = "button button-quiet";
        saveBtn.textContent = "+ Memory";
        saveBtn.addEventListener("click", async () => {
          saveBtn.disabled = true;
          try {
            await api("/api/memory/items", {
              method: "POST",
              body: JSON.stringify({
                item_type: "correction",
                front: `[${pack.name} L1] Instead of: ${h.common_slip}`.slice(0, 240),
                back: `${h.better_english} — ${h.native_note}`.slice(0, 2000),
                source_type: "learning",
                source_title: `${pack.name} L1-Transfer Coach`,
                source_excerpt: h.common_slip,
              }),
            });
            saveBtn.textContent = "Saved ✓";
            window.PreppedToast?.("Saved L1 hint card to FSRS-6 Memory.");
          } catch (err) {
            saveBtn.textContent = String(err.message || "").toLowerCase().includes("already exists") ? "In Memory ✓" : "+ Memory";
            if (saveBtn.textContent === "+ Memory") saveBtn.disabled = false;
          }
        });

        actions.append(playBtn, saveBtn);
        card.append(title, nativeNote, slip, better, actions);
        grid.append(card);
      }
    } catch {}
  }

  /* ========================================================================
     2. Audio-Only "Podcast Revision" Hands-Free Memory Playlist
     (TTS Front Prompt -> Silent Recall Gap -> TTS Ideal Phrasing -> Auto-Next)
     ======================================================================== */
  const podcastState = {
    playing: false,
    runToken: 0,
    cards: [],
    index: 0,
    activeAudio: null,
    activeUrl: null,
    gapTimerId: null,
  };

  function setPodcastStatus(phaseText, promptText, answerText = "") {
    const statusEl = $("#memory-podcast-status");
    const promptEl = $("#memory-podcast-prompt");
    const answerEl = $("#memory-podcast-answer");
    if (statusEl) statusEl.textContent = phaseText;
    if (promptEl) promptEl.textContent = promptText;
    if (answerEl) {
      answerEl.textContent = answerText;
      answerEl.classList.toggle("hidden", !answerText);
    }
  }

  function stopPodcastPlaylist(resetLabel = true) {
    podcastState.playing = false;
    podcastState.runToken += 1;
    if (podcastState.gapTimerId) {
      window.clearTimeout(podcastState.gapTimerId);
      podcastState.gapTimerId = null;
    }
    if (podcastState.activeAudio) {
      try { podcastState.activeAudio.pause(); } catch {}
      podcastState.activeAudio = null;
    }
    if (podcastState.activeUrl) {
      URL.revokeObjectURL(podcastState.activeUrl);
      podcastState.activeUrl = null;
    }
    const playBtn = $("#memory-podcast-play-btn");
    const stopBtn = $("#memory-podcast-stop-btn");
    const nextBtn = $("#memory-podcast-next-btn");
    if (playBtn) playBtn.textContent = "▶ Play Podcast Revision";
    if (stopBtn) stopBtn.disabled = true;
    if (nextBtn) nextBtn.disabled = true;
    if (resetLabel) {
      $("#memory-podcast-now-playing")?.classList.add("hidden");
    }
  }

  function sleepInterruptible(ms, token) {
    return new Promise((resolve) => {
      podcastState.gapTimerId = window.setTimeout(() => {
        podcastState.gapTimerId = null;
        resolve(podcastState.runToken === token && podcastState.playing);
      }, ms);
    });
  }

  async function runPodcastCard(token) {
    if (!podcastState.playing || podcastState.runToken !== token) return;
    if (!podcastState.cards.length) {
      setPodcastStatus("No cards in Memory yet", "Add a card or install a starter deck to start Podcast Revision.");
      stopPodcastPlaylist(false);
      return;
    }
    if (podcastState.index >= podcastState.cards.length) {
      setPodcastStatus("Playlist complete ✓", `Reviewed all ${podcastState.cards.length} card(s) hands-free!`);
      stopPodcastPlaylist(false);
      return;
    }

    const card = podcastState.cards[podcastState.index];
    const total = podcastState.cards.length;
    const gapSec = Math.max(1, Math.min(10, Number($("#memory-podcast-gap")?.value || 4)));
    const speed = Number(window.PreppedPrefs?.ttsSpeed || 1.0);

    $("#memory-podcast-now-playing")?.classList.remove("hidden");
    setPodcastStatus(`Card ${podcastState.index + 1} of ${total} · Reading prompt…`, card.front, "");
    await speakTextLocal(card.front, speed);
    if (!podcastState.playing || podcastState.runToken !== token) return;

    setPodcastStatus(`Card ${podcastState.index + 1} of ${total} · Recall aloud (${gapSec}s silent gap)…`, card.front, "");
    const stillRunning = await sleepInterruptible(gapSec * 1000, token);
    if (!stillRunning) return;

    setPodcastStatus(`Card ${podcastState.index + 1} of ${total} · Ideal phrasing`, card.front, card.back);
    await speakTextLocal(card.back, speed);
    if (!podcastState.playing || podcastState.runToken !== token) return;

    const okNext = await sleepInterruptible(1200, token);
    if (!okNext) return;
    podcastState.index += 1;
    runPodcastCard(token);
  }

  async function startPodcastPlaylist() {
    if (podcastState.playing) {
      stopPodcastPlaylist(true);
      return;
    }
    const playBtn = $("#memory-podcast-play-btn");
    const stopBtn = $("#memory-podcast-stop-btn");
    const nextBtn = $("#memory-podcast-next-btn");
    if (playBtn) playBtn.disabled = true;
    try {
      let cards = [];
      try {
        const q = await api("/api/memory/review/queue");
        if (Array.isArray(q.items) && q.items.length) cards = q.items;
      } catch {}
      if (!cards.length) {
        const all = await api("/api/memory/items");
        cards = (all.items || []).filter((it) => it.status === "active").slice(0, 20);
      }
      if (!cards.length) {
        $("#memory-podcast-now-playing")?.classList.remove("hidden");
        setPodcastStatus("Memory queue empty", "Install a starter deck on the right or save a phrasing card first.");
        return;
      }
      podcastState.cards = cards;
      podcastState.index = 0;
      podcastState.playing = true;
      podcastState.runToken += 1;
      if (playBtn) playBtn.textContent = "⏸ Pause Podcast";
      if (stopBtn) stopBtn.disabled = false;
      if (nextBtn) nextBtn.disabled = false;
      runPodcastCard(podcastState.runToken);
    } finally {
      if (playBtn) playBtn.disabled = false;
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("#l1-lang-tabs")?.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-l1-lang]");
      if (!btn) return;
      loadL1TransferPack(btn.dataset.l1Lang);
    });
    $("#learning-toggle")?.addEventListener("click", () => {
      loadL1TransferPack(window.PreppedPrefs?.l1Language || currentL1Lang);
    });
    window.addEventListener("prepped:l1-changed", (e) => {
      const lang = e.detail?.l1Language || "hi";
      loadL1TransferPack(lang);
    });

    $("#memory-podcast-play-btn")?.addEventListener("click", startPodcastPlaylist);
    $("#memory-podcast-stop-btn")?.addEventListener("click", () => stopPodcastPlaylist(true));
    $("#memory-podcast-next-btn")?.addEventListener("click", () => {
      if (!podcastState.playing) return;
      podcastState.runToken += 1;
      if (podcastState.gapTimerId) { window.clearTimeout(podcastState.gapTimerId); podcastState.gapTimerId = null; }
      if (podcastState.activeAudio) { try { podcastState.activeAudio.pause(); } catch {} }
      podcastState.index += 1;
      runPodcastCard(podcastState.runToken);
    });

    // Stop audio playlist cleanly when leaving Memory
    ["#home-toggle", "#learning-toggle", "#practice-toggle", "#career-toggle", "#progress-toggle", "#history-toggle", "#profile-nav-toggle"].forEach((sel) => {
      $(sel)?.addEventListener("click", () => stopPodcastPlaylist(true));
    });
    window.addEventListener("beforeunload", () => stopPodcastPlaylist(false));

    loadL1TransferPack("hi");
  });
})();
