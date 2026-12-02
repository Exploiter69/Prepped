/* Phase 9E — Local-Only Webcam Presence Mirror (RAM-only, zero upload/disk)
   & Hands-Free Walk / Commute Mobile Voice Loop. */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);

  /* ========================================================================
     1. Local-Only Webcam Presence Mirror (Strictly RAM-only, Zero Disk/Upload)
     ======================================================================== */
  const activeMirrors = [];

  function createPresenceMirror(cfg) {
    const toggleBtn = $(cfg.toggleSel);
    const panel = $(cfg.panelSel);
    const liveVideo = $(cfg.liveVideoSel);
    const liveWrap = $(cfg.liveWrapSel);
    const hideLiveChk = $(cfg.hideLiveSel);
    const recordBtn = $(cfg.recordBtnSel);
    const stopBtn = $(cfg.stopBtnSel);
    const discardBtn = $(cfg.discardBtnSel);
    const replayWrap = $(cfg.replayWrapSel);
    const replayVideo = $(cfg.replayVideoSel);
    const statusEl = $(cfg.statusSel);
    if (!toggleBtn || !panel) return null;

    let enabled = false;
    let stream = null;
    let recorder = null;
    let chunks = [];
    let replayUrl = null;
    let limitTimer = null;

    function setStatus(msg, isErr = false) {
      if (!statusEl) return;
      statusEl.textContent = msg || "";
      statusEl.classList.toggle("error", Boolean(isErr));
    }

    function clearReplay() {
      if (replayVideo) {
        replayVideo.pause();
        replayVideo.removeAttribute("src");
        replayVideo.load();
      }
      if (replayUrl) {
        URL.revokeObjectURL(replayUrl);
        replayUrl = null;
      }
      replayWrap?.classList.add("hidden");
    }

    function stopCameraStream() {
      if (limitTimer) { window.clearTimeout(limitTimer); limitTimer = null; }
      if (recorder && recorder.state !== "inactive") {
        try { recorder.stop(); } catch {}
      }
      recorder = null;
      chunks = [];
      if (stream) {
        stream.getTracks().forEach((t) => t.stop());
        stream = null;
      }
      if (liveVideo) {
        liveVideo.pause();
        liveVideo.srcObject = null;
      }
      if (recordBtn) recordBtn.disabled = false;
      if (stopBtn) stopBtn.disabled = true;
    }

    function teardownAll() {
      stopCameraStream();
      clearReplay();
      enabled = false;
      panel.classList.add("hidden");
      toggleBtn.setAttribute("aria-pressed", "false");
      toggleBtn.textContent = "Presence Mirror: Off";
      toggleBtn.classList.remove("is-active");
    }

    async function enableCamera() {
      if (!navigator.mediaDevices?.getUserMedia) {
        setStatus("Camera API is unavailable in this browser. Voice and text practice continue normally.", true);
        if (recordBtn) recordBtn.disabled = true;
        return;
      }
      setStatus("Requesting local camera access (stays in RAM only)…");
      try {
        try {
          stream = await navigator.mediaDevices.getUserMedia({
            video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 360 } },
            audio: true,
          });
        } catch {
          stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
        }
        if (!enabled) {
          stopCameraStream();
          return;
        }
        if (liveVideo) {
          liveVideo.srcObject = stream;
          liveVideo.play().catch(() => {});
        }
        if (recordBtn) recordBtn.disabled = false;
        if (stopBtn) stopBtn.disabled = true;
        setStatus("Camera ready (RAM-only). Check eye-level framing, then record an optional 60s presence clip.");
      } catch {
        setStatus("Camera unavailable or permission denied. Voice and text continue normally.", true);
        if (recordBtn) recordBtn.disabled = true;
      }
    }

    toggleBtn.addEventListener("click", () => {
      if (enabled) {
        teardownAll();
      } else {
        enabled = true;
        panel.classList.remove("hidden");
        toggleBtn.setAttribute("aria-pressed", "true");
        toggleBtn.textContent = "Presence Mirror: On";
        toggleBtn.classList.add("is-active");
        enableCamera();
      }
    });

    hideLiveChk?.addEventListener("change", () => {
      liveWrap?.classList.toggle("is-self-hidden", Boolean(hideLiveChk.checked));
    });

    recordBtn?.addEventListener("click", () => {
      if (!stream || typeof window.MediaRecorder !== "function") {
        setStatus("In-memory video recording is unavailable in this browser.", true);
        return;
      }
      clearReplay();
      chunks = [];
      try {
        const mime = MediaRecorder.isTypeSupported?.("video/webm;codecs=vp8,opus")
          ? "video/webm;codecs=vp8,opus"
          : MediaRecorder.isTypeSupported?.("video/webm")
            ? "video/webm"
            : "";
        recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
      } catch {
        setStatus("Could not start local video capture.", true);
        return;
      }
      recorder.ondataavailable = (ev) => { if (ev.data?.size) chunks.push(ev.data); };
      recorder.onstop = () => {
        if (limitTimer) { window.clearTimeout(limitTimer); limitTimer = null; }
        if (recordBtn) recordBtn.disabled = !stream;
        if (stopBtn) stopBtn.disabled = true;
        if (hideLiveChk?.checked) liveWrap?.classList.remove("is-self-hidden");
        const blob = new Blob(chunks, { type: recorder?.mimeType || "video/webm" });
        chunks = [];
        if (blob.size && replayVideo && replayWrap) {
          replayUrl = URL.createObjectURL(blob);
          replayVideo.src = replayUrl;
          replayWrap.classList.remove("hidden");
          setStatus("60s presence clip ready in RAM — review your eye contact, posture, and pacing, then discard.");
        }
      };
      if (hideLiveChk?.checked) liveWrap?.classList.add("is-self-hidden");
      recorder.start();
      if (recordBtn) recordBtn.disabled = true;
      if (stopBtn) stopBtn.disabled = false;
      setStatus("Recording presence clip in memory (max 60s · never saved to disk)…");
      limitTimer = window.setTimeout(() => {
        if (recorder && recorder.state !== "inactive") recorder.stop();
      }, 60_000);
    });

    stopBtn?.addEventListener("click", () => {
      if (recorder && recorder.state !== "inactive") recorder.stop();
    });

    discardBtn?.addEventListener("click", () => {
      clearReplay();
      setStatus("Temporary video clip wiped from memory.");
    });

    const apiObj = { teardownAll, clearReplay };
    activeMirrors.push(apiObj);
    return apiObj;
  }

  /* ========================================================================
     2. Hands-Free Walk / Commute Voice Mode (PWA Mobile-First Loop)
     ======================================================================== */
  const commute = {
    open: false,
    scenarioId: "self-introduction-60s",
    questions: [],
    qIndex: 0,
    phase: "idle", // idle | speaking | listening | thinking | cue
    stream: null,
    recorder: null,
    chunks: [],
    audioCtx: null,
    rafId: null,
    ttsAudio: null,
    ttsUrl: null,
    lastFollowup: "",
  };

  function setCommuteState(phase, statusLabel, btnLabel) {
    commute.phase = phase;
    const pill = $("#commute-state-pill");
    const btn = $("#commute-main-btn");
    if (pill) pill.textContent = statusLabel;
    if (btn) {
      btn.textContent = btnLabel;
      btn.classList.toggle("is-listening", phase === "listening");
      btn.classList.toggle("is-speaking", phase === "speaking");
    }
  }

  function stopCommuteAudioAndMic() {
    if (commute.rafId) { window.cancelAnimationFrame(commute.rafId); commute.rafId = null; }
    if (commute.recorder && commute.recorder.state !== "inactive") {
      try { commute.recorder.stop(); } catch {}
    }
    commute.recorder = null;
    if (commute.stream) {
      commute.stream.getTracks().forEach((t) => t.stop());
      commute.stream = null;
    }
    if (commute.audioCtx) {
      commute.audioCtx.close().catch(() => {});
      commute.audioCtx = null;
    }
    if (commute.ttsAudio) {
      commute.ttsAudio.pause();
      commute.ttsAudio = null;
    }
    if (commute.ttsUrl) {
      URL.revokeObjectURL(commute.ttsUrl);
      commute.ttsUrl = null;
    }
  }

  async function speakCommuteLine(text) {
    const clean = String(text || "").trim();
    if (!clean || !commute.open) return;
    if (commute.ttsAudio) { commute.ttsAudio.pause(); commute.ttsAudio = null; }
    if (commute.ttsUrl) { URL.revokeObjectURL(commute.ttsUrl); commute.ttsUrl = null; }
    try {
      const speed = Number(window.PreppedPrefs?.ttsSpeed || 1.0);
      const res = await fetch("/api/voice/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: clean.slice(0, 900), speed }),
      });
      if (!res.ok) return;
      const blob = await res.blob();
      if (!commute.open) return;
      commute.ttsUrl = URL.createObjectURL(blob);
      const audio = new Audio(commute.ttsUrl);
      commute.ttsAudio = audio;
      await new Promise((resolve) => {
        audio.onended = resolve;
        audio.onerror = resolve;
        audio.play().catch(resolve);
      });
    } catch {
      // Graceful fallback when local TTS engine is absent
    }
  }

  async function loadCommuteScenario(scenarioId) {
    commute.scenarioId = scenarioId || "self-introduction-60s";
    commute.qIndex = 0;
    commute.lastFollowup = "";
    $("#commute-cue-box")?.classList.add("hidden");
    $("#commute-followup-btn")?.classList.add("hidden");
    try {
      const res = await fetch("/api/scenarios/" + encodeURIComponent(commute.scenarioId), { cache: "no-store" });
      const data = await res.json();
      commute.questions = Array.isArray(data.questions) ? data.questions : [];
    } catch {
      commute.questions = [{ id: "walk_1", prompt: "Give a 45-second summary of your strongest engineering project and one trade-off." }];
    }
    showCommutePrompt();
  }

  function showCommutePrompt(customPrompt = "") {
    const q = customPrompt || commute.questions[commute.qIndex % Math.max(1, commute.questions.length)]?.prompt || "Explain your project clearly in 45 seconds.";
    const promptEl = $("#commute-prompt-text");
    const counterEl = $("#commute-turn-counter");
    if (promptEl) promptEl.textContent = q;
    if (counterEl) {
      counterEl.textContent = customPrompt
        ? "Claim Follow-Up Turn"
        : `Prompt ${(commute.qIndex % Math.max(1, commute.questions.length)) + 1} of ${Math.max(1, commute.questions.length)}`;
    }
    setCommuteState("idle", "Ready · Tap to listen & speak", "Tap to speak prompt & listen");
  }

  async function processCommuteTranscript(transcript) {
    const clean = String(transcript || "").trim();
    const promptText = $("#commute-prompt-text")?.textContent || "";
    setCommuteState("thinking", "Analyzing for 10s spoken coaching cue…", "Working…");
    try {
      const res = await fetch("/api/realworld/commute-cue", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ transcript: clean, question_prompt: promptText }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Could not generate coaching cue.");
      commute.lastFollowup = data.followup_question || "";
      const cueBox = $("#commute-cue-box");
      const cueText = $("#commute-cue-text");
      const cueFollow = $("#commute-cue-followup");
      if (cueText) cueText.textContent = data.spoken_cue || "";
      if (cueFollow) cueFollow.textContent = commute.lastFollowup ? "Follow-up ready: " + commute.lastFollowup : "";
      cueBox?.classList.remove("hidden");
      $("#commute-followup-btn")?.classList.toggle("hidden", !commute.lastFollowup);

      setCommuteState("speaking", "Playing 10s spoken coaching cue…", "Playing cue…");
      await speakCommuteLine(data.spoken_cue);
      if (commute.open) {
        setCommuteState("cue", "Cue complete · Tap for Follow-Up or Next", "Tap to answer follow-up");
      }
    } catch (err) {
      setCommuteState("idle", err.message || "Could not process turn.", "Try again");
    }
  }

  async function startCommuteVoiceCapture() {
    if (!navigator.mediaDevices?.getUserMedia || typeof window.MediaRecorder !== "function") {
      setCommuteState("idle", "Microphone unavailable — use quick text input below.", "Tap to speak prompt");
      return;
    }
    setCommuteState("listening", "Listening… (auto-stops 3.2s after you finish)", "Tap to stop listening");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      if (!commute.open) { stream.getTracks().forEach((t) => t.stop()); return; }
      commute.stream = stream;
      commute.chunks = [];
      const rec = new MediaRecorder(stream);
      commute.recorder = rec;
      rec.ondataavailable = (ev) => { if (ev.data?.size) commute.chunks.push(ev.data); };
      rec.onstop = async () => {
        if (commute.rafId) { window.cancelAnimationFrame(commute.rafId); commute.rafId = null; }
        if (commute.audioCtx) { commute.audioCtx.close().catch(() => {}); commute.audioCtx = null; }
        if (commute.stream) { commute.stream.getTracks().forEach((t) => t.stop()); commute.stream = null; }
        const blob = new Blob(commute.chunks, { type: rec.mimeType || "audio/webm" });
        commute.chunks = [];
        if (!commute.open || !blob.size) return;
        setCommuteState("thinking", "Transcribing locally…", "Transcribing…");
        try {
          const resp = await fetch("/api/voice/transcribe", {
            method: "POST",
            headers: { "Content-Type": blob.type || "application/octet-stream" },
            body: blob,
          });
          const data = await resp.json().catch(() => ({}));
          if (!resp.ok || !data.text) throw new Error(data.detail || "No speech detected.");
          await processCommuteTranscript(data.text);
        } catch (err) {
          setCommuteState("idle", (err.message || "STT unavailable") + " — use quick text below or retry.", "Tap to retry");
        }
      };

      // Lightweight VAD loop: auto-stop 3.2s after speech ends
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) {
        const ctx = new AudioCtx();
        commute.audioCtx = ctx;
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 128;
        ctx.createMediaStreamSource(stream).connect(analyser);
        const buf = new Uint8Array(analyser.fftSize);
        let hadSpeech = false;
        let silentSince = 0;
        const tick = () => {
          if (commute.phase !== "listening" || !commute.recorder) return;
          analyser.getByteTimeDomainData(buf);
          let sum = 0;
          for (let i = 0; i < buf.length; i += 1) {
            const v = (buf[i] - 128) / 128;
            sum += v * v;
          }
          const rms = Math.sqrt(sum / buf.length);
          const now = performance.now();
          if (rms >= 0.024) {
            hadSpeech = true;
            silentSince = 0;
          } else if (hadSpeech) {
            if (!silentSince) silentSince = now;
            else if (now - silentSince >= 3200) {
              if (commute.recorder.state !== "inactive") commute.recorder.stop();
              return;
            }
          }
          commute.rafId = window.requestAnimationFrame(tick);
        };
        commute.rafId = window.requestAnimationFrame(tick);
      }

      rec.start();
    } catch {
      setCommuteState("idle", "Microphone permission denied — use quick text below.", "Tap to retry");
    }
  }

  function openCommuteOverlay() {
    window.PreppedVoice?.stopAll?.();
    activeMirrors.forEach((m) => m.teardownAll());
    commute.open = true;
    const overlay = $("#commute-mode-overlay");
    overlay?.classList.remove("hidden");
    const sel = $("#commute-scenario-select");
    loadCommuteScenario(sel?.value || "self-introduction-60s");
    $("#commute-main-btn")?.focus();
  }

  function closeCommuteOverlay() {
    commute.open = false;
    stopCommuteAudioAndMic();
    $("#commute-mode-overlay")?.classList.add("hidden");
  }

  document.addEventListener("DOMContentLoaded", () => {
    // 1. Mount Webcam Presence Mirror in Speak & Career Timed Mock
    createPresenceMirror({
      toggleSel: "#webcam-mirror-toggle",
      panelSel: "#webcam-mirror-panel",
      liveVideoSel: "#webcam-live-video",
      liveWrapSel: "#webcam-live-wrap",
      hideLiveSel: "#webcam-hide-live",
      recordBtnSel: "#webcam-record-btn",
      stopBtnSel: "#webcam-stop-btn",
      discardBtnSel: "#webcam-discard-btn",
      replayWrapSel: "#webcam-replay-wrap",
      replayVideoSel: "#webcam-replay-video",
      statusSel: "#webcam-mirror-status",
    });
    createPresenceMirror({
      toggleSel: "#mock-webcam-toggle",
      panelSel: "#mock-webcam-panel",
      liveVideoSel: "#mock-webcam-live-video",
      liveWrapSel: "#mock-webcam-live-wrap",
      hideLiveSel: "#mock-webcam-hide-live",
      recordBtnSel: "#mock-webcam-record-btn",
      stopBtnSel: "#mock-webcam-stop-btn",
      discardBtnSel: "#mock-webcam-discard-btn",
      replayWrapSel: "#mock-webcam-replay-wrap",
      replayVideoSel: "#mock-webcam-replay-video",
      statusSel: "#mock-webcam-status",
    });

    // Ensure camera tracks & RAM clips are released whenever user navigates away
    ["#home-toggle", "#learning-toggle", "#practice-toggle", "#career-toggle", "#memory-toggle", "#progress-toggle", "#history-toggle", "#profile-nav-toggle", "#cancel-button", "#mock-active-exit-top"].forEach((sel) => {
      $(sel)?.addEventListener("click", () => {
        activeMirrors.forEach((m) => m.teardownAll());
      });
    });
    window.addEventListener("beforeunload", () => {
      activeMirrors.forEach((m) => m.teardownAll());
      stopCommuteAudioAndMic();
    });

    // 2. Wire Hands-Free Walk / Commute Mode
    $("#commute-mode-open-btn")?.addEventListener("click", openCommuteOverlay);
    $("#commute-exit-btn")?.addEventListener("click", closeCommuteOverlay);
    $("#commute-scenario-select")?.addEventListener("change", (e) => {
      stopCommuteAudioAndMic();
      loadCommuteScenario(e.target.value);
    });
    $("#commute-main-btn")?.addEventListener("click", async () => {
      if (commute.phase === "listening" && commute.recorder && commute.recorder.state !== "inactive") {
        commute.recorder.stop();
        return;
      }
      if (commute.phase === "cue" && commute.lastFollowup) {
        const fq = commute.lastFollowup;
        commute.lastFollowup = "";
        $("#commute-cue-box")?.classList.add("hidden");
        $("#commute-followup-btn")?.classList.add("hidden");
        showCommutePrompt(fq);
      }
      const prompt = $("#commute-prompt-text")?.textContent || "";
      setCommuteState("speaking", "Speaking prompt aloud…", "Speaking…");
      await speakCommuteLine(prompt);
      if (commute.open) await startCommuteVoiceCapture();
    });
    $("#commute-followup-btn")?.addEventListener("click", () => {
      if (!commute.lastFollowup) return;
      stopCommuteAudioAndMic();
      const fq = commute.lastFollowup;
      commute.lastFollowup = "";
      $("#commute-cue-box")?.classList.add("hidden");
      $("#commute-followup-btn")?.classList.add("hidden");
      showCommutePrompt(fq);
    });
    $("#commute-next-btn")?.addEventListener("click", () => {
      stopCommuteAudioAndMic();
      commute.qIndex += 1;
      commute.lastFollowup = "";
      $("#commute-cue-box")?.classList.add("hidden");
      $("#commute-followup-btn")?.classList.add("hidden");
      showCommutePrompt();
    });
    $("#commute-fallback-send-btn")?.addEventListener("click", async () => {
      const input = $("#commute-fallback-input");
      const val = (input?.value || "").trim();
      if (!val) return;
      if (input) input.value = "";
      await processCommuteTranscript(val);
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && commute.open) closeCommuteOverlay();
    });
  });
})();
