/* Local voice controls: push-to-talk recording, transcript insertion, and TTS. */
(() => {
  "use strict";

  const MAX_ANSWER_CHARS = 6000;
  const state = {
    status: null,
    questionText: "",
    busy: false,
    recording: false,
    paused: false,
    pausedAt: 0,
    pausedTotalMs: 0,
    transcribing: false,
    permissionPending: false,
    canvasViz: null,
    limitWarned: false,
    discardRecording: false,
    recorder: null,
    stream: null,
    chunks: [],
    timerId: null,
    startedAt: 0,
    audioUrl: null,
    promptAudioCache: new Map(),
    generation: 0,
    transcriptionController: null,
    ttsController: null,
    audioContext: null,
    analyser: null,
    visualizerSource: null,
    visualizerFrame: null,
    slowTimerId: null,
    voiceState: "ready",
    lastDurationSeconds: null,
    lastPauseCount: null,
    lastSilenceSeconds: null,
    inPause: false,
    pauseCount: 0,
    silenceSeconds: 0,
    autoStopOnSilence: false,
    hadSpeechInTake: false,
    ephemeralUrl: null,
    ephemeralBlob: null,
  };

  const ui = {};

  function cacheUi() {
    ui.record = document.getElementById("record-button");
    ui.pauseRecord = document.getElementById("pause-recording-button");
    ui.stopRecord = document.getElementById("stop-recording-button");
    ui.rerecord = document.getElementById("rerecord-button");
    ui.cancelTranscribe = document.getElementById("cancel-transcribe-button");
    ui.groqDisclosureCard = document.getElementById("groq-pre-permission-card");
    ui.waveformCanvas = document.getElementById("recording-waveform-canvas");
    ui.voiceSilenceHint = document.getElementById("voice-silence-hint");
    ui.recordStatus = document.getElementById("record-status");
    ui.voiceError = document.getElementById("voice-error");
    ui.ttsPlay = document.getElementById("tts-play-button");
    ui.ttsStop = document.getElementById("tts-stop-button");
    ui.ttsReplay = document.getElementById("tts-replay-button");
    ui.ttsStatus = document.getElementById("tts-status");
    ui.audio = document.getElementById("tts-audio");
    ui.answer = document.getElementById("answer-input");
    ui.privacyNote = document.getElementById("privacy-note");
    ui.privacySummary = document.getElementById("privacy-summary");
    ui.visualizer = document.getElementById("recording-visualizer");
    ui.recordingClock = document.getElementById("recording-clock");
    ui.draftState = document.getElementById("response-draft-state");
    ui.recorderPanel = document.getElementById("voice-recorder-panel");
    ui.statePill = document.getElementById("voice-state-pill");
    ui.privacyChip = document.getElementById("voice-privacy-chip");
    ui.slowHint = document.getElementById("voice-slow-hint");
    ui.typeInstead = document.getElementById("voice-type-instead");
    ui.replayBox = document.getElementById("ephemeral-replay-box");
    ui.replayAudio = document.getElementById("ephemeral-replay-audio");
    ui.replayClear = document.getElementById("ephemeral-replay-clear");
    if (ui.waveformCanvas && window.PreppedAudioVisualizer && !state.canvasViz) {
      state.canvasViz = window.PreppedAudioVisualizer.create(ui.waveformCanvas, {
        onSilence: (silent) => {
          ui.voiceSilenceHint?.classList.toggle("hidden", !silent || !state.recording || state.paused);
        },
      });
    }
  }

  function setRecordStatus(message, tone = "") {
    if (!ui.recordStatus) return;
    ui.recordStatus.textContent = message || "";
    ui.recordStatus.classList.toggle("error", tone === "error");
    ui.recordStatus.classList.toggle("recording", tone === "recording");
  }

  function setTtsStatus(message, tone = "") {
    if (!ui.ttsStatus) return;
    ui.ttsStatus.textContent = message || "";
    ui.ttsStatus.classList.toggle("error", tone === "error");
  }

  function setVoiceError(message) {
    if (ui.voiceError) ui.voiceError.textContent = message || "";
  }

  const VOICE_STATE_LABELS = {
    ready: "Ready",
    requesting: "Waiting for mic permission…",
    granted: "Microphone ready",
    denied: "Microphone blocked",
    unavailable: "No microphone detected",
    listening: "Recording",
    paused: "Paused",
    "limit-reached": "Audio cap reached",
    uploading: "Uploading audio",
    processing: "Transcribing your answer",
    responding: "Prepped is speaking",
    failed: "Transcription failed",
    "ai-unavailable": "Local rubric fallback",
    "local-fallback": "Local mode",
    interrupted: "Connection lost",
    "cloud-offline": "Cloud voice unavailable",
    edit: "Review your answer",
    complete: "Transcript ready",
  };

  function setVoiceUiState(nextState, labelOverride = "") {
    state.voiceState = nextState;
    if (ui.recorderPanel) ui.recorderPanel.dataset.state = nextState;
    if (ui.statePill) {
      const label = labelOverride || VOICE_STATE_LABELS[nextState] || "Ready";
      const textNode = ui.statePill.querySelector("span:last-child");
      if (textNode) textNode.textContent = label;
    }
    if (nextState !== "processing") clearSlowHint();
  }

  function startSlowHint() {
    clearSlowHint();
    state.slowTimerId = window.setTimeout(() => {
      if (state.transcribing && ui.slowHint) ui.slowHint.classList.remove("hidden");
    }, 6000);
  }

  function clearSlowHint() {
    if (state.slowTimerId) {
      window.clearTimeout(state.slowTimerId);
      state.slowTimerId = null;
    }
    if (ui.slowHint) ui.slowHint.classList.add("hidden");
  }

  function clearEphemeralReplay() {
    if (ui.replayAudio) {
      ui.replayAudio.pause();
      ui.replayAudio.removeAttribute("src");
      ui.replayAudio.load();
    }
    if (state.ephemeralUrl) {
      URL.revokeObjectURL(state.ephemeralUrl);
      state.ephemeralUrl = null;
    }
    state.ephemeralBlob = null;
    if (ui.replayBox) ui.replayBox.classList.add("hidden");
  }

  function setEphemeralReplay(blob) {
    clearEphemeralReplay();
    const allowed = window.PreppedPrefs ? window.PreppedPrefs.ephemeralAudioReplay !== false : true;
    if (!allowed || !blob || !blob.size || !ui.replayAudio || !ui.replayBox) return;
    state.ephemeralBlob = blob;
    state.ephemeralUrl = URL.createObjectURL(blob);
    ui.replayAudio.src = state.ephemeralUrl;
    ui.replayBox.classList.remove("hidden");
  }

  function consumeLastMetrics() {
    const metrics = {
      speaking_duration_seconds: state.lastDurationSeconds,
      pause_count: state.lastPauseCount,
      silence_seconds: state.lastSilenceSeconds,
    };
    state.lastDurationSeconds = null;
    state.lastPauseCount = null;
    state.lastSilenceSeconds = null;
    clearEphemeralReplay();
    return metrics;
  }

  function supportsRecording() {
    return Boolean(
      window.MediaRecorder &&
      navigator.mediaDevices &&
      typeof navigator.mediaDevices.getUserMedia === "function"
    );
  }

  function recordingLimitSeconds() {
    return state.status?.limits?.max_recording_seconds || 60;
  }

  function formatClock(seconds) {
    const safe = Math.max(0, Math.floor(seconds));
    return String(Math.floor(safe / 60)).padStart(2, "0") + ":" + String(safe % 60).padStart(2, "0");
  }

  function stopVisualizer() {
    if (state.visualizerFrame !== null) {
      window.cancelAnimationFrame(state.visualizerFrame);
      state.visualizerFrame = null;
    }
    try { state.visualizerSource?.disconnect(); } catch (error) {}
    state.visualizerSource = null;
    state.analyser = null;
    const context = state.audioContext;
    state.audioContext = null;
    if (context && context.state !== "closed") context.close().catch(() => {});
    if (ui.visualizer) {
      ui.visualizer.classList.remove("is-active", "is-fallback");
      for (const bar of ui.visualizer.querySelectorAll("span")) bar.style.height = "7px";
    }
    state.canvasViz?.stop();
    ui.voiceSilenceHint?.classList.add("hidden");
  }

  function startVisualizer(stream) {
    if (!ui.visualizer) return;
    stopVisualizer();
    ui.visualizer.classList.add("is-active");
    const bars = Array.from(ui.visualizer.querySelectorAll("span"));
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    if (!AudioContextClass) {
      ui.visualizer.classList.add("is-fallback");
      return;
    }
    try {
      const context = new AudioContextClass();
      state.audioContext = context;
      const analyser = context.createAnalyser();
      analyser.fftSize = 128;
      const source = context.createMediaStreamSource(stream);
      source.connect(analyser);
      state.analyser = analyser;
      state.visualizerSource = source;
      state.canvasViz?.start(analyser);
      const samples = new Uint8Array(analyser.fftSize);
      const smoothed = new Float32Array(bars.length).fill(7);
      state.pauseCount = 0;
      state.silenceSeconds = 0;
      state.inPause = false;
      state.hadSpeechInTake = false;
      let silentStart = 0;
      let lastFrameTime = performance.now();
      const center = (bars.length - 1) / 2;
      context.resume().catch(() => {});
      const draw = () => {
        if (!state.recording || state.analyser !== analyser) return;
        if (context.state !== "running") {
          ui.visualizer.classList.add("is-fallback");
        } else {
          ui.visualizer.classList.remove("is-fallback");
          analyser.getByteTimeDomainData(samples);
          const windowSize = Math.max(1, Math.floor(samples.length / Math.max(1, bars.length)));
          bars.forEach((bar, index) => {
            let energy = 0;
            const first = index * windowSize;
            for (let sample = first; sample < Math.min(samples.length, first + windowSize); sample += 1) {
              const amplitude = (samples[sample] - 128) / 128;
              energy += amplitude * amplitude;
            }
            const rms = Math.sqrt(energy / windowSize);
            const envelope = 0.55 + 0.45 * Math.cos(((index - center) / Math.max(1, center)) * (Math.PI / 2));
            const targetHeight = 7 + Math.min(33, rms * 84 * envelope);
            smoothed[index] = smoothed[index] * 0.68 + targetHeight * 0.32;
            bar.style.height = smoothed[index].toFixed(1) + "px";
          });
          let frameEnergy = 0;
          for (let s = 0; s < samples.length; s += 1) {
            const amp = (samples[s] - 128) / 128;
            frameEnergy += amp * amp;
          }
          const frameRms = Math.sqrt(frameEnergy / samples.length);
          const nowMs = performance.now();
          const dtSec = Math.min(0.25, Math.max(0, (nowMs - lastFrameTime) / 1000));
          lastFrameTime = nowMs;
          if (frameRms < 0.018) {
            state.silenceSeconds += dtSec;
            if (!silentStart) silentStart = nowMs;
            if (!state.inPause && nowMs - silentStart >= 900) {
              state.inPause = true;
              state.pauseCount += 1;
            }
            const paceEl = document.getElementById("voice-pace-guardrail");
            if (paceEl && state.hadSpeechInTake && !state.paused && nowMs - silentStart >= 3000) {
              paceEl.textContent = "3s+ stall detected — breathe calmly and bridge with 'Specifically,' or 'Next,'";
              paceEl.classList.remove("hidden", "is-steady");
              paceEl.classList.add("is-warn");
            }
            if (state.autoStopOnSilence && state.hadSpeechInTake && !state.paused && nowMs - silentStart >= 3200) {
              stopRecording(false, "Auto-stopped after 3.2s pause — transcribing…");
              return;
            }
          } else {
            if (frameRms >= 0.024) {
              state.hadSpeechInTake = true;
              const paceEl = document.getElementById("voice-pace-guardrail");
              if (paceEl && paceEl.classList.contains("is-warn")) paceEl.classList.add("hidden");
            }
            silentStart = 0;
            state.inPause = false;
          }
        }
        state.visualizerFrame = window.requestAnimationFrame(draw);
      };
      state.visualizerFrame = window.requestAnimationFrame(draw);
    } catch (error) {
      stopVisualizer();
      ui.visualizer.classList.add("is-active", "is-fallback");
    }
  }

  function updateControls() {
    if (!ui.record) return;
    const sttReady = supportsRecording() && Boolean(state.status?.stt?.available);
    const ttsReady = Boolean(state.status?.tts?.available && state.questionText);
    const recordingOrTranscribing = state.recording || state.transcribing || state.permissionPending;

    ui.record.disabled = state.busy || !sttReady || recordingOrTranscribing;
    ui.record.textContent = state.recording ? "Recording…" : "Start recording";
    ui.record.classList.toggle("recording", state.recording);
    ui.visualizer?.classList.toggle("is-active", state.recording);
    if (ui.pauseRecord) {
      const canPause = state.recording && typeof state.recorder?.pause === "function";
      ui.pauseRecord.classList.toggle("hidden", !canPause);
      ui.pauseRecord.disabled = state.busy || !canPause;
      ui.pauseRecord.textContent = state.paused ? "Resume" : "Pause";
    }
    ui.stopRecord.disabled = state.busy || !state.recording;
    ui.stopRecord.textContent = state.transcribing ? "Transcribing…" : state.paused ? "Finish & transcribe" : "Stop recording";
    if (ui.rerecord) {
      const hasDraft = Boolean(ui.answer?.value?.trim()) || Boolean(state.ephemeralUrl);
      const showRerecord = sttReady && hasDraft && !recordingOrTranscribing;
      ui.rerecord.classList.toggle("hidden", !showRerecord);
      ui.rerecord.disabled = state.busy || !showRerecord;
    }
    if (ui.cancelTranscribe) {
      const canCancel = state.transcribing || state.permissionPending;
      ui.cancelTranscribe.classList.toggle("hidden", !canCancel);
      ui.cancelTranscribe.disabled = !canCancel;
    }

    ui.ttsPlay.disabled = state.busy || !ttsReady || recordingOrTranscribing;
    ui.ttsReplay.disabled = state.busy || !ttsReady || recordingOrTranscribing;
    ui.ttsStop.disabled = state.busy || !state.audioUrl;
  }

  function refreshRecordHint() {
    if (state.recording || state.transcribing) return;
    if (!supportsRecording()) {
      setVoiceUiState("unavailable");
      setRecordStatus(
        "This browser cannot record audio here. Type your answer instead.",
        "error"
      );
      return;
    }
    if (!state.status) return;
    if (state.status.stt?.available) {
      setVoiceUiState(ui.answer?.value.trim() ? "edit" : "ready");
      if (state.status.stt?.engine === "groq-whisper") {
        setRecordStatus("Ready to record. Your audio will be sent to Groq for transcription.");
      } else {
        setRecordStatus("Ready to record locally. Audio is not sent to a provider or saved.");
      }
    } else {
      setVoiceUiState(state.status.stt?.engine === "groq-whisper" ? "cloud-offline" : "unavailable");
      setRecordStatus(
        state.status.stt?.detail ||
          "Speech-to-text is not available. Type your answer instead.",
        "error"
      );
    }
  }

  function refreshTtsHint() {
    if (!state.status) return;
    if (!state.questionText) {
      setTtsStatus("");
    const fluencyEl = document.querySelector("#voice-fluency-readout");
    if (fluencyEl) { fluencyEl.textContent = ""; fluencyEl.classList.add("hidden"); }
    } else if (state.status.tts?.available) {
      setTtsStatus("Press Play question aloud to hear this prompt.");
    } else {
      setTtsStatus(
        state.status.tts?.detail ||
          "Local spoken prompts are unavailable. Read the question on screen.",
        "error"
      );
    }
  }

  async function refreshStatus() {
    try {
      const response = await fetch("/api/voice/status", {
        headers: { Accept: "application/json" },
      });
      if (!response.ok) throw new Error("Local voice status could not be loaded.");
      state.status = await response.json();
    } catch (error) {
      state.status = null;
      setRecordStatus(
        "Speech-provider status is unavailable. Text input still works.",
        "error"
      );
      setTtsStatus(
        "Local spoken prompts are unavailable. Read the question on screen.",
        "error"
      );
    }
    refreshPrivacyCopy();
    refreshRecordHint();
    refreshTtsHint();
    updateControls();
  }

  function refreshPrivacyCopy() {
    const remoteStt = state.status?.stt?.engine === "groq-whisper";
    const remoteTts = state.status?.tts?.engine === "groq-orpheus";
    const remote = remoteStt || remoteTts;
    const localText = "Answers are saved in the local SQLite database. Raw microphone audio is processed for transcription and is not stored by Prepped.";
    const remoteText = "Answers are saved in the local SQLite database. " + (remoteStt ? "Your microphone audio is sent to Groq Whisper for transcription. " : "") + (remoteTts ? "Groq Orpheus sends prompt text for speech generation. " : "") + "Prepped does not store raw audio. Use only content you are comfortable sending to the provider.";
    const unavailableText = "Answers are saved locally. Speech-provider details could not be loaded; check voice status before recording. Prepped does not store raw audio.";
    const detail = state.status ? (remote ? remoteText : localText) : unavailableText;
    if (ui.privacyNote) ui.privacyNote.textContent = detail;
    const privacyDetails = document.getElementById("practice-privacy");
    if (privacyDetails && remote) privacyDetails.open = true;
    if (ui.privacyChip) {
      if (!state.status) {
        ui.privacyChip.className = "chip a";
        ui.privacyChip.textContent = "Voice status unavailable";
      } else if (remoteStt) {
        ui.privacyChip.className = "chip a";
        ui.privacyChip.textContent = "Cloud voice (Groq): audio is sent for transcription";
      } else {
        ui.privacyChip.className = "chip t";
        ui.privacyChip.textContent = "Offline Voice · Local Vosk";
      }
    }
    if (ui.groqDisclosureCard) {
      ui.groqDisclosureCard.classList.toggle("hidden", !remoteStt);
    }
    if (ui.privacySummary) {
      ui.privacySummary.textContent = !state.status
        ? "Answers stay in the local app. Speech-provider details are unavailable until status can be checked."
        : remote
          ? "Answers stay in the local app. " + (remoteStt ? "Your microphone audio is sent to Groq Whisper for STT. " : "") + (remoteTts ? "Groq receives prompt text for TTS. " : "") + "Prepped does not store raw audio."
          : "Answers stay in the local app. Vosk and local spoken prompts run locally; Prepped does not store raw audio.";
    }
  }

  function stopSpeech(updateStatus = false) {
    state.ttsController?.abort();
    state.ttsController = null;
    document.querySelector(".spoken-prompt")?.classList.remove("is-speaking");
    if (ui.audio) {
      ui.audio.pause();
      ui.audio.onended = null;
      ui.audio.onerror = null;
      ui.audio.currentTime = 0;
      ui.audio.removeAttribute("src");
      ui.audio.load();
    }
    if (state.audioUrl) {
      URL.revokeObjectURL(state.audioUrl);
      state.audioUrl = null;
    }
    if (updateStatus) setTtsStatus("Question audio stopped.");
    updateControls();
  }

  function stopQuestion() {
    stopSpeech(true);
  }

  async function playQuestion() {
    if (!state.questionText || state.busy || state.recording || state.transcribing) return;
    stopSpeech();
    const requestGeneration = state.generation;
    const controller = new AbortController();
    state.ttsController = controller;
    const ttsSpeed = Number(window.PreppedPrefs?.ttsSpeed || 1.0);
    const cacheKey = `${ttsSpeed.toFixed(2)}:${state.questionText}`;
    const cachedBlob = state.promptAudioCache.get(cacheKey);
    setTtsStatus(cachedBlob ? "Loading saved question audio…" : "Preparing question audio…");
    try {
      let blob = cachedBlob;
      if (!blob) {
      const response = await fetch("/api/voice/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: state.questionText, speed: ttsSpeed }),
        signal: controller.signal,
      });
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(
          typeof payload.detail === "string"
            ? payload.detail
            : "Local spoken prompts are unavailable."
        );
      }
      blob = await response.blob();
      if (requestGeneration !== state.generation || controller.signal.aborted) return;
      if (blob.size <= 2 * 1024 * 1024) state.promptAudioCache.set(cacheKey, blob);
      while (state.promptAudioCache.size > 4) {
        state.promptAudioCache.delete(state.promptAudioCache.keys().next().value);
      }
      }
      if (requestGeneration !== state.generation || controller.signal.aborted) return;
      state.audioUrl = URL.createObjectURL(blob);
      ui.audio.src = state.audioUrl;
      const spokenBox = document.querySelector(".spoken-prompt");
      ui.audio.onended = () => {
        spokenBox?.classList.remove("is-speaking");
        if (!state.recording && !state.transcribing) setVoiceUiState(ui.answer?.value.trim() ? "edit" : "ready");
        setTtsStatus("Question finished. Use Replay to hear it again.");
        updateControls();
      };
      ui.audio.onerror = () => {
        spokenBox?.classList.remove("is-speaking");
        setTtsStatus("The local audio could not be played. Read the question on screen.", "error");
      };
      await ui.audio.play();
      if (requestGeneration !== state.generation || controller.signal.aborted) return;
      spokenBox?.classList.add("is-speaking");
      if (!state.recording && !state.transcribing) setVoiceUiState("responding");
      setTtsStatus("Playing question audio. Use Stop to interrupt.");
    } catch (error) {
      if (error.name !== "AbortError" && requestGeneration === state.generation) {
        setTtsStatus(
          (error.message || "Local spoken prompts are unavailable.") +
            " Read the question on screen.",
          "error"
        );
      }
    } finally {
      if (state.ttsController === controller) state.ttsController = null;
      updateControls();
    }
  }

  async function replayQuestion() {
    if (!state.questionText || state.busy) return;
    if (state.audioUrl && ui.audio.src) {
      const generation = state.generation;
      const audio = ui.audio;
      try {
        audio.currentTime = 0;
        await audio.play();
        if (generation === state.generation && audio === ui.audio && audio.src) {
          setTtsStatus("Replaying question audio. Use Stop to interrupt.");
        }
      } catch (error) {
        if (generation === state.generation) {
          setTtsStatus("The local audio could not be replayed. Press Play question aloud.", "error");
        }
      }
    } else {
      await playQuestion();
    }
    updateControls();
  }

  function chosenMimeType() {
    const candidates = [
      "audio/webm;codecs=opus",
      "audio/ogg;codecs=opus",
      "audio/webm",
      "audio/mp4",
    ];
    if (typeof MediaRecorder.isTypeSupported !== "function") return "";
    return candidates.find((type) => MediaRecorder.isTypeSupported(type)) || "";
  }

  function microphoneError(error) {
    switch (error?.name) {
      case "NotAllowedError":
      case "PermissionDeniedError":
        return "Microphone permission was denied. Allow access in the browser or type your answer instead.";
      case "NotFoundError":
      case "DevicesNotFoundError":
        return "No microphone was found. Connect one or type your answer instead.";
      case "NotReadableError":
      case "TrackStartError":
        return "The microphone is busy or could not start. Close other apps using it or type your answer instead.";
      case "OverconstrainedError":
        return "The microphone does not support the requested settings. Try another microphone or type your answer instead.";
      case "SecurityError":
        return "Microphone access is blocked. Open Prepped at http://127.0.0.1:8000 or type your answer instead.";
      default:
        return "The microphone could not start. Type your answer instead.";
    }
  }

  function releaseStream() {
    if (state.stream) {
      for (const track of state.stream.getTracks()) track.stop();
      state.stream = null;
    }
  }

  function clearTimer() {
    if (state.timerId) {
      window.clearInterval(state.timerId);
      state.timerId = null;
    }
  }

  function activeRecordingElapsedSeconds() {
    if (!state.startedAt) return 0;
    const now = state.paused && state.pausedAt ? state.pausedAt : Date.now();
    return Math.max(0, (now - state.startedAt - state.pausedTotalMs) / 1000);
  }

  function updateRecordingTimer() {
    if (!state.recording || state.paused) return;
    const limit = recordingLimitSeconds();
    const elapsed = Math.min(Math.floor(activeRecordingElapsedSeconds()), limit);
    const warnAt = Math.floor(limit * 0.85);
    if (elapsed >= warnAt && !state.limitWarned && elapsed < limit) {
      state.limitWarned = true;
      window.PreppedToast?.("Approaching the " + limit + "s audio limit — wrap up your point.");
    }
    setRecordStatus(
      elapsed >= warnAt
        ? `Approaching ${limit}s limit (${elapsed}s / ${limit}s). Wrap up or press Stop recording.`
        : `Recording… ${elapsed}s / ${limit}s. Press Stop recording when finished.`,
      "recording"
    );
    if (ui.recordingClock) ui.recordingClock.textContent = formatClock(elapsed) + " / " + formatClock(limit);
    if (elapsed >= limit) {
      setVoiceUiState("limit-reached");
      window.PreppedToast?.("Audio cap reached — transcribing your response now.");
      stopRecording(false, `Recording reached the ${limit}-second limit; transcribing now.`);
    }
  }

  function togglePauseRecording() {
    if (!state.recording || !state.recorder) return;
    if (state.paused) {
      try {
        if (state.recorder.state === "paused") state.recorder.resume();
      } catch {}
      state.pausedTotalMs += Date.now() - state.pausedAt;
      state.pausedAt = 0;
      state.paused = false;
      state.canvasViz?.setPaused(false);
      setVoiceUiState("listening");
      setRecordStatus("Recording resumed. Press Stop recording when finished.", "recording");
    } else {
      try {
        if (state.recorder.state === "recording") state.recorder.pause();
      } catch {}
      state.pausedAt = Date.now();
      state.paused = true;
      state.canvasViz?.setPaused(true);
      ui.voiceSilenceHint?.classList.add("hidden");
      setVoiceUiState("paused");
      setRecordStatus("Recording paused. Click Resume or Finish & transcribe.");
    }
    updateControls();
  }

  function cancelActiveVoiceRequest() {
    state.generation += 1;
    if (state.permissionPending) {
      state.permissionPending = false;
      setVoiceUiState("ready");
      setRecordStatus("Microphone request cancelled. Type your answer or try again.");
    }
    if (state.transcriptionController) {
      state.transcriptionController.abort();
      state.transcriptionController = null;
    }
    state.transcribing = false;
    clearSlowHint();
    updateControls();
  }

  async function startRecording() {
    if (state.busy || state.recording || state.transcribing) return;
    setVoiceError("");
    if (!state.status?.stt?.available) {
      setRecordStatus(
        state.status?.stt?.detail ||
          "Speech-to-text is not available. Type your answer instead.",
        "error"
      );
      return;
    }
    if (!supportsRecording()) {
      setRecordStatus("This browser cannot record audio here. Type your answer instead.", "error");
      return;
    }

    stopSpeech();
    const requestGeneration = state.generation;
    state.permissionPending = true;
    setRecordStatus("Requesting microphone permission…");
    updateControls();
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      // Question/session may have changed while the browser permission prompt
      // was open. Never let that stale request start a recording.
      if (requestGeneration !== state.generation) {
        for (const track of stream.getTracks()) track.stop();
        return;
      }
      state.stream = stream;
    } catch (error) {
      if (requestGeneration === state.generation) {
        setRecordStatus(microphoneError(error), "error");
      }
      return;
    } finally {
      if (requestGeneration === state.generation) {
        state.permissionPending = false;
        updateControls();
      }
    }

    if (requestGeneration !== state.generation) {
      releaseStream();
      return;
    }

    try {
      const mimeType = chosenMimeType();
      state.recorder = mimeType
        ? new MediaRecorder(state.stream, { mimeType })
        : new MediaRecorder(state.stream);
    } catch (error) {
      releaseStream();
      setRecordStatus("This browser could not start recording. Type your answer instead.", "error");
      return;
    }

    state.chunks = [];
    state.discardRecording = false;
    state.recorder.addEventListener("dataavailable", (event) => {
      if (event.data && event.data.size > 0) state.chunks.push(event.data);
    });
    state.recorder.addEventListener("stop", () => {
      finishRecording();
    });
    state.recorder.addEventListener("error", () => {
      setRecordStatus("Recording failed. Try again or type your answer instead.", "error");
      stopRecording(true);
    });

    state.recording = true;
    state.paused = false;
    state.pausedAt = 0;
    state.pausedTotalMs = 0;
    state.limitWarned = false;
    state.startedAt = Date.now();
    setVoiceUiState("granted");
    try {
      state.recorder.start();
    } catch (error) {
      state.recording = false;
    state.paused = false;
    state.pausedAt = 0;
    state.pausedTotalMs = 0;
      state.recorder = null;
      state.chunks = [];
      releaseStream();
      setRecordStatus("This browser could not begin recording. Try again or type your answer instead.", "error");
      updateControls();
      return;
    }
    startVisualizer(state.stream);
    if (ui.recordingClock) ui.recordingClock.textContent = "00:00 / " + formatClock(recordingLimitSeconds());
    state.timerId = window.setInterval(updateRecordingTimer, 250);
    setRecordStatus(`Recording… 0s / ${recordingLimitSeconds()}s. Press Stop recording when finished.`, "recording");
    updateControls();
  }

  function stopRecording(discard = false, message = "") {
    if (!state.recording && !state.recorder) return;
    state.discardRecording = discard;
    clearTimer();
    stopVisualizer();
    releaseStream();
    const recorder = state.recorder;
    state.recording = false;
    state.paused = false;
    state.pausedAt = 0;
    state.pausedTotalMs = 0;
    if (recorder && recorder.state !== "inactive") {
      try {
        recorder.stop();
      } catch (error) {
        // The stop event may already be queued; nothing else to do here.
      }
    }
    if (discard) {
      setRecordStatus(message || "Recording discarded.");
    } else if (message) {
      setRecordStatus(message);
    }
    updateControls();
  }

  async function finishRecording() {
    clearTimer();
    stopVisualizer();
    releaseStream();
    const recorder = state.recorder;
    state.recorder = null;
    state.recording = false;

    if (state.discardRecording) {
      state.discardRecording = false;
      state.chunks = [];
      updateControls();
      return;
    }

    const capturedSeconds = activeRecordingElapsedSeconds();
    const mimeType = recorder?.mimeType || "audio/webm";
    const blob = new Blob(state.chunks, { type: mimeType });
    state.chunks = [];
    if (!blob.size) {
      setRecordStatus("No audio was captured. Try again or type your answer instead.", "error");
      updateControls();
      return;
    }
    state.lastDurationSeconds = capturedSeconds >= 1 ? Number(capturedSeconds.toFixed(1)) : null;
    state.lastPauseCount = state.pauseCount;
    state.lastSilenceSeconds = Number(state.silenceSeconds.toFixed(1));
    setEphemeralReplay(blob);

    const generation = state.generation;
    const controller = new AbortController();
    state.transcriptionController = controller;
    state.transcribing = true;
    setRecordStatus(
      state.status?.stt?.engine === "groq-whisper"
        ? "Sending recording to Groq for transcription… Prepped does not store the raw audio."
        : "Transcribing locally… Prepped does not store the raw audio."
    );
    updateControls();
    try {
      const response = await fetch("/api/voice/transcribe", {
        method: "POST",
        headers: { "Content-Type": blob.type || "application/octet-stream" },
        body: blob,
        signal: controller.signal,
      });
      const payload = await response.json().catch(() => ({}));
      if (generation !== state.generation) return;
      if (!response.ok) {
        throw new Error(
          typeof payload.detail === "string"
            ? payload.detail
            : "Speech-to-text failed."
        );
      }
      const text = String(payload.text || "").trim();
      if (!text) {
        setRecordStatus("No speech was recognised. Try again or type your answer.", "error");
        return;
      }
      const af = payload.acoustic_fluency;
      if (af && typeof af === "object") {
        if (typeof af.pause_count === "number") state.lastPauseCount = af.pause_count;
        if (typeof af.silence_seconds === "number") state.lastSilenceSeconds = af.silence_seconds;
        if (typeof af.total_duration_seconds === "number" && af.total_duration_seconds >= 1) {
          state.lastDurationSeconds = af.total_duration_seconds;
        }
        const fluencyEl = document.querySelector("#voice-fluency-readout");
        if (fluencyEl && (af.note || af.pause_count != null)) {
          const bits = [];
          if (af.pause_count != null) bits.push(af.pause_count + (af.pause_count === 1 ? " pause" : " pauses"));
          if (af.articulation_syllables_per_sec != null) bits.push(Number(af.articulation_syllables_per_sec).toFixed(1) + " syl/s");
          if (af.mean_length_of_run_seconds != null) bits.push(Number(af.mean_length_of_run_seconds).toFixed(1) + "s run");
          if (af.phonation_ratio != null) bits.push(Math.round(Number(af.phonation_ratio) * 100) + "% spoken");
          if (af.prosody && af.prosody.pitch_range_semitones != null) {
            const pLbl = af.prosody.status === "flat_monotone" ? "flat pitch" : af.prosody.status === "expressive" ? "lively pitch" : "steady pitch";
            bits.push(Number(af.prosody.pitch_range_semitones).toFixed(1) + " st (" + pLbl + ")");
          }
          fluencyEl.textContent = bits.length ? bits.join(" · ") + " · in-memory VAD" : af.note;
          fluencyEl.title = af.note || "";
          fluencyEl.classList.remove("hidden");
        }
      }
      const paceEl = document.getElementById("voice-pace-guardrail");
      if (paceEl && state.lastDurationSeconds && state.lastDurationSeconds >= 4) {
        const words = text.split(/\s+/).filter(Boolean).length;
        const wpm = Math.round((words / state.lastDurationSeconds) * 60);
        if (wpm > 165) {
          paceEl.textContent = `Pace guardrail: ${wpm} WPM (>165) — slow down slightly and pause at clause boundaries.`;
          paceEl.classList.remove("hidden", "is-steady");
          paceEl.classList.add("is-warn");
        } else if (wpm < 95 && words >= 8) {
          paceEl.textContent = `Pace guardrail: ${wpm} WPM — connect thoughts smoothly without trailing off.`;
          paceEl.classList.remove("hidden", "is-steady");
          paceEl.classList.add("is-warn");
        } else if (words >= 6) {
          paceEl.textContent = `Steady pace: ${wpm} WPM — clear intelligibility window (110–155 WPM target).`;
          paceEl.classList.remove("hidden", "is-warn");
          paceEl.classList.add("is-steady");
        }
      }
      insertTranscript(text);
    } catch (error) {
      if (error.name !== "AbortError" && generation === state.generation) {
        setRecordStatus(
          (error.message || "Speech-to-text failed.") + " You can type your answer instead.",
          "error"
        );
      }
    } finally {
      if (state.transcriptionController === controller) state.transcriptionController = null;
      if (generation === state.generation) {
        state.transcribing = false;
        updateControls();
      }
    }
  }

  function insertTranscript(text) {
    if (!ui.answer) return;
    const existing = ui.answer.value.trim();
    let next = existing ? `${existing}\n${text}` : text;
    let truncated = false;
    if (next.length > MAX_ANSWER_CHARS) {
      next = next.slice(0, MAX_ANSWER_CHARS);
      truncated = true;
    }
    ui.answer.value = next;
    ui.answer.dispatchEvent(new Event("input", { bubbles: true }));
    ui.answer.focus();
    ui.answer.setSelectionRange(ui.answer.value.length, ui.answer.value.length);
    if (ui.draftState) ui.draftState.textContent = "Transcript added · review before saving";
    window.dispatchEvent(new CustomEvent("prepped:transcript-inserted"));
    setRecordStatus(
      truncated
        ? "Transcript added, but it was cut at the 6,000-character limit. Edit before saving."
        : "Transcript added. Edit any recognition errors before saving.",
      truncated ? "error" : ""
    );
  }

  function stopAll() {
    state.generation += 1;
    clearEphemeralReplay();
    state.permissionPending = false;
    state.transcriptionController?.abort();
    state.transcriptionController = null;
    state.transcribing = false;
    stopSpeech();
    if (state.recording || state.recorder) {
      stopRecording(true);
    }
    clearTimer();
    stopVisualizer();
    releaseStream();
    setVoiceError("");
    updateControls();
  }

  function setQuestion(text) {
    stopAll();
    state.questionText = typeof text === "string" ? text.trim() : "";
    if (ui.recordingClock) ui.recordingClock.textContent = "00:00 / " + formatClock(recordingLimitSeconds());
    setVoiceError("");
    setRecordStatus("");
    setTtsStatus("");
    refreshRecordHint();
    refreshTtsHint();
    updateControls();
  }

  function setBusy(value) {
    state.busy = Boolean(value);
    updateControls();
  }

  function init() {
    cacheUi();
    if (!ui.record) return;

    ui.record.addEventListener("click", startRecording);
    if (ui.replayClear) ui.replayClear.addEventListener("click", clearEphemeralReplay);
    if (ui.typeInstead) {
      ui.typeInstead.addEventListener("click", () => {
        if (ui.answer) {
          ui.answer.focus();
          ui.answer.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" });
        }
      });
    }
    ui.pauseRecord?.addEventListener("click", togglePauseRecording);
    ui.stopRecord.addEventListener("click", () => stopRecording(false));
    ui.rerecord?.addEventListener("click", () => {
      clearEphemeralReplay();
      if (ui.answer) {
        ui.answer.value = "";
        ui.answer.dispatchEvent(new Event("input", { bubbles: true }));
      }
      startRecording();
    });
    ui.answer?.addEventListener("input", updateControls);
    document.addEventListener("keydown", (event) => {
      const practice = document.getElementById("practice-view");
      if (!practice || practice.classList.contains("hidden")) return;
      if (document.querySelector(".modal-backdrop:not(.hidden)")) return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const el = document.activeElement;
      const tag = (el?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el?.isContentEditable) return;
      if (tag === "BUTTON" && event.key === " ") return;
      if (event.key === " " || event.key.toLowerCase() === "r") {
        if (!state.recording && ui.record && !ui.record.disabled) {
          event.preventDefault();
          startRecording();
        } else if (state.recording) {
          event.preventDefault();
          stopRecording(false);
        }
      }
    });
    ui.cancelTranscribe?.addEventListener("click", cancelActiveVoiceRequest);
    const speedBar = document.getElementById("practice-tts-speed-bar");
    if (speedBar) {
      speedBar.addEventListener("click", (event) => {
        const pill = event.target.closest("[data-tts-rate]");
        if (!pill) return;
        const rate = Number(pill.dataset.ttsRate || 1.0);
        if (window.PreppedPrefs) window.PreppedPrefs.ttsSpeed = rate;
        if (ui.audio) ui.audio.playbackRate = rate;
        for (const btn of speedBar.querySelectorAll("[data-tts-rate]")) {
          const on = btn === pill;
          btn.classList.toggle("is-active", on);
          btn.setAttribute("aria-pressed", String(on));
        }
        window.PreppedToast?.("Prompt speed: " + rate + "×");
      });
    }
    ui.ttsPlay.addEventListener("click", playQuestion);
    ui.ttsStop.addEventListener("click", stopQuestion);
    ui.ttsReplay.addEventListener("click", replayQuestion);
    window.addEventListener("beforeunload", () => stopAll());

    setRecordStatus("Checking microphone and speech provider…");
    setTtsStatus("Checking speech providers…");
    updateControls();
    refreshStatus();
  }

  function setAutoStopOnSilence(enabled) {
    state.autoStopOnSilence = Boolean(enabled);
  }

  function getEphemeralSnapshot() {
    return {
      blob: state.ephemeralBlob,
      durationSeconds: state.lastDurationSeconds,
      pauseCount: state.lastPauseCount,
    };
  }

  window.PreppedVoice = { init, setQuestion, stopAll, setBusy, consumeLastMetrics, clearEphemeralReplay, playQuestion, setAutoStopOnSilence, getEphemeralSnapshot };
})();
