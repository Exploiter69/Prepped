/* Phase 10C — Live DSA Code Pad & Silent-Coding Watchdog,
   Interactive System Design Canvas, and Resume Bullet Diff Exporter. */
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

  /* ========================================================================
     1. DSA Live Code Pad + 20-Second Silent-Coding Watchdog + Complexity Probe
     ======================================================================== */
  const DSA_TEMPLATES = {
    python: "def solve(nums: list[int], target: int) -> list[int]:\n    if not nums:\n        return []\n    seen: dict[int, int] = {}\n    for idx, val in enumerate(nums):\n        need = target - val\n        if need in seen:\n            return [seen[need], idx]\n        seen[val] = idx\n    return []\n",
    cpp: "#include <vector>\n#include <unordered_map>\nusing namespace std;\n\nvector<int> solve(const vector<int>& nums, int target) {\n    if (nums.empty()) return {};\n    unordered_map<int, int> seen;\n    for (int i = 0; i < (int)nums.size(); ++i) {\n        int need = target - nums[i];\n        if (seen.count(need)) return {seen[need], i};\n        seen[nums[i]] = i;\n    }\n    return {};\n}\n",
    javascript: "function solve(nums, target) {\n  if (!nums || nums.length === 0) return [];\n  const seen = new Map();\n  for (let i = 0; i < nums.length; i += 1) {\n    const need = target - nums[i];\n    if (seen.has(need)) return [seen.get(need), i];\n    seen.set(nums[i], i);\n  }\n  return [];\n}\n",
    java: "import java.util.*;\n\nclass Solution {\n    public int[] solve(int[] nums, int target) {\n        if (nums == null || nums.length == 0) return new int[0];\n        Map<Integer, Integer> seen = new HashMap<>();\n        for (int i = 0; i < nums.length; i++) {\n            int need = target - nums[i];\n            if (seen.containsKey(need)) return new int[]{seen.get(need), i};\n            seen.put(nums[i], i);\n        }\n        return new int[0];\n    }\n}\n",
  };

  let codingStartedWithoutSpeechAt = 0;
  let lastNarrationAt = 0;
  let watchdogTimerId = null;

  function showSilentCodingAlert(secondsSilent = 20) {
    const alertBox = $("#dsa-silent-alert");
    const pill = $("#dsa-watchdog-pill");
    if (alertBox) {
      alertBox.textContent = `Silent coding (${secondsSilent}s+) — pause typing for 5 seconds and narrate your loop invariant, edge cases, and Big-O aloud!`;
      alertBox.classList.remove("hidden");
    }
    if (pill) {
      pill.textContent = "Watchdog: Speak aloud!";
      pill.className = "chip a";
    }
  }

  function clearSilentCodingAlert() {
    codingStartedWithoutSpeechAt = 0;
    lastNarrationAt = Date.now();
    $("#dsa-silent-alert")?.classList.add("hidden");
    const pill = $("#dsa-watchdog-pill");
    if (pill) {
      pill.textContent = "Watchdog: Narration synced";
      pill.className = "chip g";
    }
  }

  function initDsaCodePad() {
    const pad = $("#dsa-scratchpad-input");
    if (!pad) return;

    // Tab indentation inside code pad
    pad.addEventListener("keydown", (e) => {
      if (e.key === "Tab") {
        e.preventDefault();
        const start = pad.selectionStart;
        const end = pad.selectionEnd;
        pad.value = pad.value.slice(0, start) + "    " + pad.value.slice(end);
        pad.selectionStart = pad.selectionEnd = start + 4;
      }
    });

    // Track silent typing
    pad.addEventListener("input", () => {
      const now = Date.now();
      if (!codingStartedWithoutSpeechAt || lastNarrationAt > codingStartedWithoutSpeechAt) {
        codingStartedWithoutSpeechAt = now;
      }
      if (!watchdogTimerId) {
        watchdogTimerId = window.setInterval(() => {
          if (!codingStartedWithoutSpeechAt) return;
          const pane = $("#mock-dsa-scratchpad");
          if (!pane || pane.classList.contains("hidden")) {
            codingStartedWithoutSpeechAt = 0;
            return;
          }
          const silentSec = Math.floor((Date.now() - codingStartedWithoutSpeechAt) / 1000);
          if (silentSec >= 20) {
            showSilentCodingAlert(silentSec);
          }
        }, 2000);
      }
    });

    // Spoken or typed narration in #mock-answer-input resets silent coding watchdog
    $("#mock-answer-input")?.addEventListener("input", clearSilentCodingAlert);
    $("#mock-record-btn")?.addEventListener("click", clearSilentCodingAlert);

    $("#dsa-insert-template-btn")?.addEventListener("click", () => {
      const lang = $("#dsa-lang-select")?.value || "python";
      pad.value = DSA_TEMPLATES[lang] || DSA_TEMPLATES.python;
      pad.dispatchEvent(new Event("input", { bubbles: true }));
      pad.focus();
    });

    $("#dsa-watchdog-test-btn")?.addEventListener("click", () => showSilentCodingAlert(22));

    $("#dsa-probe-code-btn")?.addEventListener("click", async () => {
      const code = (pad.value || "").trim();
      const lang = $("#dsa-lang-select")?.value || "python";
      if (code.length < 12) {
        window.PreppedToast?.("Write a few lines of code or click Insert Starter first.");
        return;
      }
      const btn = $("#dsa-probe-code-btn");
      if (btn) btn.disabled = true;
      try {
        const res = await api("/api/realworld/dsa-code-probe", {
          method: "POST",
          body: JSON.stringify({
            code,
            language: lang,
            problem_title: $("#mock-question-topic")?.textContent || "",
          }),
        });
        const out = $("#dsa-code-probe-out");
        if (out) {
          out.replaceChildren();
          const head = document.createElement("div");
          head.className = "rw-card-topline";
          const hint = document.createElement("span");
          hint.className = "chip t";
          hint.textContent = res.estimated_complexity_hint || "Code Probe";
          const pats = document.createElement("span");
          pats.className = "section-help";
          pats.textContent = (res.detected_patterns || []).join(" · ");
          head.append(hint, pats);
          out.append(head);

          for (const p of res.probes || []) {
            const card = document.createElement("div");
            card.className = "code-probe-item";
            const strong = document.createElement("strong");
            strong.textContent = `${p.title} (${p.angle})`;
            const q = document.createElement("p");
            q.textContent = p.question;
            card.append(strong, q);
            out.append(card);
          }
          out.classList.remove("hidden");
        }
      } catch (err) {
        window.PreppedToast?.(err.message || "Could not probe code.");
      } finally {
        if (btn) btn.disabled = false;
      }
    });
  }

  /* ========================================================================
     2. Interactive System Design Architecture Canvas
     ======================================================================== */
  const SD_LABELS = {
    client: "Client",
    cdn: "CDN",
    load_balancer: "Load Balancer",
    api_gateway: "API Gateway",
    auth_service: "Auth Service",
    app_server: "App Server",
    redis_cache: "Redis Cache",
    message_queue: "Message Queue",
    primary_db: "Primary DB",
    read_replica: "Read Replica",
    object_storage: "Object Storage",
  };
  let canvasNodes = [];

  function renderSdCanvas() {
    const stage = $("#sd-canvas-stage");
    if (!stage) return;
    stage.replaceChildren();
    if (!canvasNodes.length) {
      const empty = document.createElement("span");
      empty.className = "section-help";
      empty.textContent = "Click components above to sketch your architecture flow (e.g., Client → Load Balancer → App Server → Redis Cache → Primary DB).";
      stage.append(empty);
      return;
    }
    canvasNodes.forEach((nodeId, idx) => {
      if (idx > 0) {
        const arrow = document.createElement("span");
        arrow.className = "sd-canvas-arrow";
        arrow.setAttribute("aria-hidden", "true");
        arrow.textContent = "→";
        stage.append(arrow);
      }
      const chip = document.createElement("div");
      chip.className = "sd-canvas-node";
      chip.dataset.canvasNode = nodeId;
      const lbl = document.createElement("span");
      lbl.textContent = SD_LABELS[nodeId] || nodeId;
      const rm = document.createElement("button");
      rm.type = "button";
      rm.className = "sd-node-rm";
      rm.setAttribute("aria-label", `Remove ${lbl.textContent}`);
      rm.textContent = "×";
      rm.addEventListener("click", () => {
        canvasNodes.splice(idx, 1);
        renderSdCanvas();
      });
      chip.append(lbl, rm);
      stage.append(chip);
    });
    const flowField = $("#sd-note-flow");
    if (flowField && (!flowField.value.trim() || flowField.dataset.autoSynced === "1")) {
      flowField.value = canvasNodes.map((n) => SD_LABELS[n] || n).join(" → ");
      flowField.dataset.autoSynced = "1";
    }
  }

  function initSdCanvas() {
    const palette = $("#sd-node-palette");
    if (!palette) return;
    renderSdCanvas();
    palette.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-sd-add]");
      if (!btn) return;
      if (canvasNodes.length >= 12) {
        window.PreppedToast?.("Canvas holds up to 12 components — keep your architecture focused.");
        return;
      }
      canvasNodes.push(btn.dataset.sdAdd);
      renderSdCanvas();
    });

    $("#sd-clear-canvas-btn")?.addEventListener("click", () => {
      canvasNodes = [];
      renderSdCanvas();
      $("#sd-canvas-probe-out")?.classList.add("hidden");
    });

    $("#sd-probe-canvas-btn")?.addEventListener("click", async () => {
      if (!canvasNodes.length) {
        window.PreppedToast?.("Drop at least 2 architecture components onto the canvas first.");
        return;
      }
      const btn = $("#sd-probe-canvas-btn");
      if (btn) btn.disabled = true;
      try {
        const res = await api("/api/realworld/sd-canvas-probe", {
          method: "POST",
          body: JSON.stringify({
            nodes: canvasNodes,
            notes: ($("#sd-note-flow")?.value || "").trim(),
          }),
        });
        const out = $("#sd-canvas-probe-out");
        if (out) {
          out.replaceChildren();
          if ((res.detected_gaps || []).length) {
            const gapsRow = document.createElement("div");
            gapsRow.className = "rw-habit-meta";
            for (const g of res.detected_gaps) {
              const c = document.createElement("span");
              c.className = "chip a";
              c.textContent = "Gap: " + g;
              gapsRow.append(c);
            }
            out.append(gapsRow);
          }
          for (const p of res.probes || []) {
            const card = document.createElement("div");
            card.className = "code-probe-item";
            const strong = document.createElement("strong");
            strong.textContent = p.component;
            const q = document.createElement("p");
            q.textContent = p.question;
            const tip = document.createElement("small");
            tip.className = "section-help";
            tip.textContent = p.tip || "";
            card.append(strong, q, tip);
            out.append(card);
          }
          out.classList.remove("hidden");
        }
      } catch (err) {
        window.PreppedToast?.(err.message || "Could not probe architecture canvas.");
      } finally {
        if (btn) btn.disabled = false;
      }
    });
  }

  /* ========================================================================
     3. Resume Bullet Diff Exporter (Markdown · LaTeX · Print/PDF)
     ======================================================================== */
  const upgradedBullets = [];

  function renderResumeDiffBox() {
    const box = $("#resume-diff-export-box");
    const countEl = $("#resume-diff-count");
    const listEl = $("#resume-diff-preview-list");
    if (!box) return;
    if (!upgradedBullets.length) {
      box.classList.add("hidden");
      return;
    }
    box.classList.remove("hidden");
    if (countEl) countEl.textContent = `${upgradedBullets.length} upgraded bullet(s)`;
    if (listEl) {
      listEl.replaceChildren();
      for (const it of upgradedBullets) {
        const row = document.createElement("div");
        row.className = "resume-diff-row";
        const before = document.createElement("small");
        before.className = "resume-diff-before";
        before.textContent = "− " + it.original;
        const after = document.createElement("strong");
        after.className = "resume-diff-after";
        after.textContent = "+ " + it.improved;
        row.append(before, after);
        listEl.append(row);
      }
    }
  }

  async function fetchBulletExport() {
    return api("/api/realworld/resume-bullets/export", {
      method: "POST",
      body: JSON.stringify({
        title: "Upgraded Resume Bullets (Prepped)",
        items: upgradedBullets,
      }),
    });
  }

  function initResumeDiffExporter() {
    window.addEventListener("prepped:bullet-upgraded", (e) => {
      const detail = e.detail || {};
      const orig = String(detail.original || "").trim();
      const imp = String(detail.improved || "").trim();
      if (!imp) return;
      const existingIdx = upgradedBullets.findIndex((x) => x.original === orig);
      if (existingIdx >= 0) upgradedBullets[existingIdx] = { original: orig, improved: imp };
      else upgradedBullets.push({ original: orig, improved: imp });
      renderResumeDiffBox();
    });

    $("#resume-export-md-btn")?.addEventListener("click", async () => {
      if (!upgradedBullets.length) return;
      try {
        const res = await fetchBulletExport();
        const blob = new Blob([res.markdown], { type: "text/markdown;charset=utf-8" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "prepped-upgraded-resume-bullets.md";
        a.click();
        URL.revokeObjectURL(url);
        window.PreppedToast?.("Downloaded upgraded bullets as Markdown (.md).");
      } catch (err) {
        window.PreppedToast?.(err.message);
      }
    });

    $("#resume-copy-latex-btn")?.addEventListener("click", async () => {
      if (!upgradedBullets.length) return;
      try {
        const res = await fetchBulletExport();
        const out = $("#resume-export-output");
        if (out) {
          out.textContent = res.latex;
          out.classList.remove("hidden");
        }
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(res.latex).catch(() => {});
        }
        window.PreppedToast?.("LaTeX \\item snippet ready & copied.");
      } catch (err) {
        window.PreppedToast?.(err.message);
      }
    });

    $("#resume-print-diff-btn")?.addEventListener("click", async () => {
      if (!upgradedBullets.length) return;
      const w = window.open("", "_blank", "noopener,noreferrer");
      if (!w || !w.document?.body) {
        window.PreppedToast?.("Popup blocked — use Download Markdown or Copy LaTeX.");
        return;
      }
      const doc = w.document;
      doc.title = "Prepped — Upgraded Resume Bullets";
      const body = doc.body;
      body.replaceChildren();
      body.style.fontFamily = "system-ui, sans-serif";
      body.style.maxWidth = "760px";
      body.style.margin = "24px auto";
      body.style.padding = "0 16px";
      const h1 = doc.createElement("h1");
      h1.textContent = "Upgraded Resume Bullets";
      const sub = doc.createElement("p");
      sub.textContent = "Generated locally from your verified 60-second bullet defenses (zero invented metrics).";
      body.append(h1, sub);
      upgradedBullets.forEach((it, i) => {
        const card = doc.createElement("div");
        card.style.margin = "14px 0";
        card.style.padding = "12px";
        card.style.border = "1px solid #ccc";
        card.style.borderRadius = "8px";
        const label = doc.createElement("strong");
        label.textContent = "Bullet " + (i + 1);
        const before = doc.createElement("p");
        before.style.color = "#777";
        before.style.textDecoration = "line-through";
        before.style.margin = "6px 0";
        before.textContent = it.original || "";
        const after = doc.createElement("p");
        after.style.color = "#0b4f3a";
        after.style.fontWeight = "600";
        after.style.margin = "6px 0";
        after.textContent = "• " + (it.improved || "");
        card.append(label, before, after);
        body.append(card);
      });
      w.print();
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initDsaCodePad();
    initSdCanvas();
    initResumeDiffExporter();
  });
})();
