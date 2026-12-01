/* Prepped Atelier — Lightweight Web Audio Canvas Visualizer
   36 smooth bars driven by AnalyserNode, throttled to <=42 FPS, capped DPR <=2,
   single reusable Uint8Array (zero per-frame heap churn), automatic stepped
   horizontal dB meter under prefers-reduced-motion or in-app reduced-motion toggle. */
(() => {
  "use strict";

  const BAR_COUNT = 36;
  const TARGET_FRAME_MS = 24; // ~41.6 FPS max (strictly within 30-45 FPS budget)
  const REDUCED_FRAME_MS = 250; // calm 4 Hz dB meter under reduced motion
  const SILENCE_THRESHOLD = 0.012;
  const SILENCE_ALERT_MS = 6200;

  function isReducedMotion() {
    return (
      window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
      document.documentElement.dataset.reducedMotion === "true"
    );
  }

  function createVisualizer(canvas, options = {}) {
    if (!canvas || typeof canvas.getContext !== "function") return null;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;

    let rafId = null;
    let running = false;
    let paused = false;
    let analyser = null;
    let buffer = null;
    let lastFrameAt = 0;
    let silentSince = 0;
    let silenceNotified = false;
    let smoothed = new Float32Array(BAR_COUNT);
    let lastLevel = 0;

    function getColors() {
      const style = getComputedStyle(document.documentElement);
      const primary = style.getPropertyValue("--primary").trim() || "#0D6A62";
      const track = style.getPropertyValue("--border-default").trim() || "#D4CFC4";
      const warn = style.getPropertyValue("--warning").trim() || "#924D00";
      return { primary, track, warn };
    }

    function syncSize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = canvas.getBoundingClientRect();
      const w = Math.max(160, Math.round(rect.width || 280));
      const h = Math.max(36, Math.round(rect.height || 44));
      if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
        canvas.width = Math.round(w * dpr);
        canvas.height = Math.round(h * dpr);
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      return { w, h };
    }

    function fillRoundedBar(x, y, width, height) {
      const r = Math.min(width / 2, height / 2, 3);
      if (typeof ctx.roundRect === "function") {
        ctx.beginPath();
        ctx.roundRect(x, y, width, height, r);
        ctx.fill();
      } else {
        ctx.fillRect(x, y, width, height);
      }
    }

    function drawIdle() {
      const { w, h } = syncSize();
      const { primary, track } = getColors();
      ctx.clearRect(0, 0, w, h);
      const gap = 4;
      const barW = Math.max(2.5, (w - gap * (BAR_COUNT - 1)) / BAR_COUNT);
      const midY = h / 2;
      const maxIdleH = Math.max(14, h * 0.56);
      for (let i = 0; i < BAR_COUNT; i += 1) {
        const norm = i / (BAR_COUNT - 1);
        const envelope = Math.sin(norm * Math.PI);
        const ripple = 0.45 + 0.55 * Math.abs(Math.sin(i * 0.72 + 0.4));
        const barH = Math.max(5, Math.round(envelope * ripple * maxIdleH));
        const x = i * (barW + gap);
        ctx.globalAlpha = 0.28 + envelope * 0.24;
        ctx.fillStyle = envelope > 0.22 ? primary : track;
        fillRoundedBar(x, midY - barH / 2, barW, barH);
      }
      ctx.globalAlpha = 1;
    }

    function drawReducedMeter(level) {
      const { w, h } = syncSize();
      const { primary, track, warn } = getColors();
      ctx.clearRect(0, 0, w, h);
      const segments = 18;
      const gap = 4;
      const segW = (w - gap * (segments - 1)) / segments;
      const barH = 12;
      const y = (h - barH) / 2;
      const lit = Math.min(segments, Math.max(paused ? 0 : 1, Math.round(level * segments)));
      for (let i = 0; i < segments; i += 1) {
        ctx.fillStyle = i < lit ? (paused ? warn : primary) : track;
        ctx.fillRect(i * (segW + gap), y, segW, barH);
      }
    }

    function drawWaveformBars() {
      const { w, h } = syncSize();
      const { primary, track, warn } = getColors();
      ctx.clearRect(0, 0, w, h);
      const gap = 4;
      const barW = Math.max(2.5, (w - gap * (BAR_COUNT - 1)) / BAR_COUNT);
      const midY = h / 2;
      const maxH = h - 8;
      for (let i = 0; i < BAR_COUNT; i += 1) {
        const v = smoothed[i];
        const barH = Math.max(5, Math.round(v * maxH));
        const x = i * (barW + gap);
        ctx.globalAlpha = v > 0.08 ? 0.96 : 0.42;
        ctx.fillStyle = v > 0.08 ? (paused ? warn : primary) : track;
        fillRoundedBar(x, midY - barH / 2, barW, barH);
      }
      ctx.globalAlpha = 1;
    }

    function sampleAnalyser(now) {
      if (!analyser || !buffer) return 0.18;
      analyser.getByteTimeDomainData(buffer);
      let sumSq = 0;
      const step = Math.max(1, Math.floor(buffer.length / BAR_COUNT));
      for (let i = 0; i < BAR_COUNT; i += 1) {
        const sample = (buffer[Math.min(buffer.length - 1, i * step)] - 128) / 128;
        const abs = Math.min(1, Math.abs(sample) * 2.8);
        smoothed[i] = smoothed[i] * 0.62 + abs * 0.38;
        sumSq += sample * sample;
      }
      const rms = Math.sqrt(sumSq / BAR_COUNT);
      if (!paused) {
        if (rms < SILENCE_THRESHOLD) {
          if (!silentSince) silentSince = now;
          else if (!silenceNotified && now - silentSince >= SILENCE_ALERT_MS) {
            silenceNotified = true;
            options.onSilence?.(true);
          }
        } else {
          silentSince = 0;
          if (silenceNotified) {
            silenceNotified = false;
            options.onSilence?.(false);
          }
        }
      }
      return Math.min(1, rms * 4.2);
    }

    function tick(now) {
      if (!running) return;
      if (document.hidden) {
        rafId = window.requestAnimationFrame(tick);
        return;
      }
      const reduced = isReducedMotion();
      const budget = reduced ? REDUCED_FRAME_MS : TARGET_FRAME_MS;
      if (now - lastFrameAt >= budget) {
        lastFrameAt = now;
        if (!paused) {
          lastLevel = sampleAnalyser(now);
        }
        if (reduced) drawReducedMeter(lastLevel);
        else drawWaveformBars();
      }
      rafId = window.requestAnimationFrame(tick);
    }

    function start(analyserNode) {
      stop();
      analyser = analyserNode || null;
      buffer = analyser ? new Uint8Array(analyser.fftSize) : null;
      smoothed.fill(0.08);
      running = true;
      paused = false;
      lastFrameAt = 0;
      silentSince = 0;
      silenceNotified = false;
      canvas.classList.add("is-active");
      rafId = window.requestAnimationFrame(tick);
    }

    function setPaused(value) {
      paused = Boolean(value);
      if (paused) {
        silentSince = 0;
        if (isReducedMotion()) drawReducedMeter(lastLevel);
        else drawWaveformBars();
      }
    }

    function stop() {
      running = false;
      paused = false;
      if (rafId !== null) {
        window.cancelAnimationFrame(rafId);
        rafId = null;
      }
      analyser = null;
      buffer = null;
      silentSince = 0;
      silenceNotified = false;
      canvas.classList.remove("is-active");
      drawIdle();
    }

    const onMotionChange = () => {
      if (!running) return;
      if (isReducedMotion()) drawReducedMeter(lastLevel);
      else drawWaveformBars();
    };
    window.addEventListener("prepped:reduced-motion-change", onMotionChange);
    const themeObserver = new MutationObserver(() => {
      if (!running) drawIdle();
    });
    themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });

    drawIdle();
    return { start, setPaused, stop };
  }

  window.PreppedAudioVisualizer = { create: createVisualizer };
})();
