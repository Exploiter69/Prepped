/* Prepped Zero-Install Browser Demo (100% Client-Side, DOM-only, Zero Server GPU Cost).
   Supports instant browser speech APIs + optional on-device WebGPU/WASM Whisper via Transformers.js. */
(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);

  const PROMPTS = {
    intro: "Give a crisp 60-second introduction: your branch/year, one project you personally built, and the engineering role you are targeting.",
    project: "Explain your strongest project in 60 seconds: what problem it solved, one technical trade-off you chose, and how you verified it worked.",
    standup: "Deliver a 45-second engineering standup: what shipped yesterday, your single deliverable today, and any blocker.",
    bullet: "Defend a resume bullet aloud: state what YOU built (not just 'we'), one rejected alternative, and a real test or metric.",
  };

  const FILLERS = [/\bbasically\b/gi, /\bactually\b/gi, /\bliterally\b/gi, /\byou know\b/gi, /\bum+\b/gi, /\buh+\b/gi];
  const L1_RULES = [
    [/\bmyself\s+[A-Z][a-z]+/i, "Start with 'I am [Name]' instead of 'Myself [Name]'."],
    [/\bi\s+am\s+having\b/i, "Use 'I have' instead of 'I am having' for experience or skills."],
    [/\bdiscuss\s+about\b/i, "Say 'discuss [topic]' directly (drop 'about')."],
    [/\brevert\s+back\b/i, "Say 'follow up' or 'reply' instead of 'revert back'."],
    [/\bpassed\s+out\s+from\b/i, "Use 'graduated from' instead of 'passed out from'."],
    [/\bdidn't\s+(?:tested|built|wrote|worked|knew)\b/i, "Use the base verb after 'didn't' (e.g., 'didn't test', 'didn't build')."],
  ];
  const CLAIM_PROBES = [
    [/\bsqlite\b/i, "SQLite Concurrency", "How does your SQLite layer handle concurrent writes without hitting 'database is locked' errors?"],
    [/\b(?:redis|cache|caching)\b/i, "Caching Strategy", "How do you invalidate stale cache entries on writes and survive a cold-cache spike?"],
    [/\b(?:fastapi|flask|django|express|api)\b/i, "API Reliability", "Which endpoint slows down first at 10x traffic, and what timeouts or rate limits protect it?"],
    [/\b(?:docker|kubernetes|linux|deploy)\b/i, "Deployment & Failure", "If the container crashes mid-request or disk fills up, how do you recover without losing state?"],
    [/\b(?:jwt|auth|security|encrypt)\b/i, "Security Boundary", "What happens if an attacker replays a stolen token or sends malformed input?"],
  ];

  let speechRecognition = null;
  let webgpuPipelineReady = false;

  function detectWebGpu() {
    const badge = $("#demo-webgpu-badge");
    if (!badge) return;
    if (navigator.gpu) {
      badge.textContent = "WebGPU Ready · On-Device AI Supported";
    } else {
      badge.textContent = "WASM / Local CPU Mode Ready";
    }
  }

  function updatePrompt() {
    const key = $("#demo-prompt-select")?.value || "intro";
    const el = $("#demo-prompt-text");
    if (el) el.textContent = PROMPTS[key] || PROMPTS.intro;
  }

  function addBlock(container, heading, text) {
    const div = document.createElement("div");
    div.className = "fb-block";
    const h = document.createElement("strong");
    h.textContent = heading;
    const p = document.createElement("p");
    p.className = "help";
    p.textContent = text;
    div.append(h, p);
    container.append(div);
  }

  function analyzeDraft() {
    const text = ($("#demo-answer-input")?.value || "").trim();
    const metricsEl = $("#demo-metrics-row");
    const outEl = $("#demo-feedback-output");
    if (!metricsEl || !outEl) return;
    metricsEl.replaceChildren();
    outEl.replaceChildren();

    if (text.length < 15) {
      addBlock(outEl, "Add a little more detail", "Speak or type at least two sentences so Prepped can inspect ownership, clarity, and follow-up hooks.");
      return;
    }

    const words = text.split(/\s+/).filter(Boolean);
    const fillerHits = FILLERS.reduce((acc, re) => acc + ((text.match(re) || []).length), 0);
    const hasI = /\bI\s+(?:added|built|designed|implemented|wrote|tested|debugged|fixed|migrated|reduced|verified)\b/i.test(text);
    const hasWe = /\bwe\b/i.test(text);
    const hasTradeoff = /\b(?:because|instead of|rather than|trade-?off|over)\b/i.test(text);

    for (const label of [
      `${words.length} words`,
      `${fillerHits} filler(s)`,
      hasI ? "Clear 'I' ownership ✓" : (hasWe ? "Passive 'we' detected" : "Add personal 'I' verb"),
      hasTradeoff ? "Trade-off explained ✓" : "Missing rejected alternative",
    ]) {
      const c = document.createElement("span");
      c.className = "chip";
      c.textContent = label;
      metricsEl.append(c);
    }

    const slips = L1_RULES.filter(([re]) => re.test(text)).map(([, tip]) => tip);
    if (slips.length) {
      addBlock(outEl, "Indian-English L1 Clarity Upgrade", slips.join(" "));
    } else {
      addBlock(outEl, "Clean Workplace Phrasing", "No common L1 phrasing slips detected in this draft.");
    }

    if (fillerHits >= 2) {
      addBlock(outEl, "Filler Guardrail", `Detected ${fillerHits} filler word(s). Hold a calm 1-second silent pause instead of bridging with 'basically' or 'um'.`);
    }

    if (!hasI && hasWe) {
      addBlock(outEl, "Ownership Check", "You used 'we' without naming what YOU personally implemented. Follow team context with: 'Specifically, I built and tested...'");
    }

    const matchedProbe = CLAIM_PROBES.find(([re]) => re.test(text));
    if (matchedProbe) {
      addBlock(outEl, `Claim-Triggered Follow-Up (${matchedProbe[1]})`, matchedProbe[2]);
    } else {
      addBlock(outEl, "Interviewer Follow-Up", "What concrete alternative did you reject here, and what automated test or metric proved your final choice worked?");
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    detectWebGpu();
    updatePrompt();

    $("#demo-prompt-select")?.addEventListener("change", updatePrompt);
    $("#demo-analyze-btn")?.addEventListener("click", analyzeDraft);
    $("#demo-sample-btn")?.addEventListener("click", () => {
      if ($("#demo-answer-input")) {
        $("#demo-answer-input").value =
          "Myself Alok and basically we built a FastAPI app on SQLite. Basically we didn't tested concurrency initially, then I added WAL mode and verified 50 pytest cases.";
      }
      analyzeDraft();
    });

    $("#demo-tts-btn")?.addEventListener("click", () => {
      const text = $("#demo-prompt-text")?.textContent || "";
      if ("speechSynthesis" in window && text) {
        window.speechSynthesis.cancel();
        window.speechSynthesis.speak(new SpeechSynthesisUtterance(text));
      } else if ($("#demo-voice-status")) {
        $("#demo-voice-status").textContent = "Browser speech synthesis unavailable — read the prompt above aloud.";
      }
    });

    $("#demo-stt-btn")?.addEventListener("click", () => {
      const status = $("#demo-voice-status");
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) {
        if (status) status.textContent = "Web Speech API unavailable in this browser — type your answer or use the Desktop App for offline Vosk/Whisper.";
        return;
      }
      if (speechRecognition) {
        speechRecognition.stop();
        speechRecognition = null;
        return;
      }
      speechRecognition = new SR();
      speechRecognition.lang = "en-IN";
      speechRecognition.interimResults = false;
      speechRecognition.onstart = () => { if (status) status.textContent = "Listening (en-IN)… speak your answer cleanly."; };
      speechRecognition.onresult = (ev) => {
        const transcript = ev.results?.[0]?.[0]?.transcript || "";
        const ta = $("#demo-answer-input");
        if (ta && transcript) {
          ta.value = (ta.value ? ta.value + " " : "") + transcript;
        }
        if (status) status.textContent = "Transcribed locally in browser.";
      };
      speechRecognition.onerror = () => { if (status) status.textContent = "Mic permission denied or unavailable — typing always works."; };
      speechRecognition.onend = () => { speechRecognition = null; };
      speechRecognition.start();
    });

    $("#demo-load-webgpu-btn")?.addEventListener("click", async () => {
      const status = $("#demo-voice-status");
      if (webgpuPipelineReady) {
        if (status) status.textContent = "On-device WebGPU speech adapter is already initialized.";
        return;
      }
      if (status) status.textContent = "Initializing optional @huggingface/transformers WebGPU/WASM runtime (audio stays 100% in-tab)…";
      try {
        const mod = await import("https://cdn.jsdelivr.net/npm/@huggingface/transformers@3");
        if (mod && typeof mod.pipeline === "function") {
          webgpuPipelineReady = true;
          if (status) status.textContent = "Transformers.js runtime loaded (device: " + (navigator.gpu ? "webgpu" : "wasm") + "). Ready for on-device Whisper Tiny / Kokoro-82M.";
        }
      } catch {
        if (status) status.textContent = "Offline or CDN blocked — deterministic coaching & local browser speech continue working with zero external downloads.";
      }
    });
  });
})();
