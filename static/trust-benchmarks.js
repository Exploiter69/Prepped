/* Phase 10A — DPDP Act Consent Ledger, Verifiable Compliance Receipts &
   Privacy-Safe Opt-In Local Funnel Metrics UI. */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      cache: "no-store",
      headers: { Accept: "application/json", ...(opts.body ? { "Content-Type": "application/json" } : {}), ...(opts.headers || {}) },
      ...opts,
    });
    if (res.status === 204) return null;
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Request failed.");
    return body;
  }

  async function renderDpdpLedger() {
    const list = $("#dpdp-consents-list");
    const status = $("#dpdp-status-note");
    if (!list) return;
    try {
      const data = await api("/api/realworld/dpdp/status");
      list.replaceChildren();
      for (const item of data.consents || []) {
        const row = document.createElement("label");
        row.className = "dpdp-consent-row";
        const copy = document.createElement("div");
        copy.className = "dpdp-consent-copy";
        const strong = document.createElement("strong");
        strong.textContent = item.title;
        const desc = document.createElement("span");
        desc.className = "section-help";
        desc.textContent = item.description + (item.recorded_at ? ` · Updated ${new Date(item.recorded_at).toLocaleDateString()}` : "");
        copy.append(strong, desc);

        const chk = document.createElement("input");
        chk.type = "checkbox";
        chk.checked = Boolean(item.granted);
        chk.dataset.dpdpScope = item.scope;
        chk.addEventListener("change", async () => {
          chk.disabled = true;
          try {
            const res = await api("/api/realworld/dpdp/consent", {
              method: "POST",
              body: JSON.stringify({
                scope: item.scope,
                granted: Boolean(chk.checked),
                note: "Updated by learner in Settings",
              }),
            });
            if (status) status.textContent = res.note;
            window.PreppedToast?.(res.note);
            await renderFunnelSummary();
          } catch (err) {
            chk.checked = !chk.checked;
            window.PreppedToast?.(err.message || "Could not update DPDP consent.");
          } finally {
            chk.disabled = false;
          }
        });
        row.append(copy, chk);
        list.append(row);
      }
      if (status) status.textContent = `Policy ${data.policy_version} · ${(data.ledger_history || []).length} ledger entry(s) stored locally.`;
    } catch {}
  }

  async function renderFunnelSummary() {
    const box = $("#dpdp-telemetry-summary");
    const clearBtn = $("#dpdp-telemetry-clear-btn");
    if (!box) return;
    try {
      const data = await api("/api/realworld/telemetry/summary");
      box.replaceChildren();
      const head = document.createElement("p");
      head.className = "section-help";
      head.textContent = data.enabled
        ? `Opt-in local pilot counters active (${data.total_events} event(s) logged, zero transcripts or PII).`
        : "Opt-in local pilot counters are currently OFF. Enable 'Opt-In Local Pilot Funnel Metrics' above to measure activation locally.";
      box.append(head);

      const entries = Object.entries(data.counts || {});
      if (entries.length) {
        const chips = document.createElement("div");
        chips.className = "rw-habit-meta";
        for (const [ev, cnt] of entries) {
          const sp = document.createElement("span");
          sp.className = "chip t";
          sp.textContent = `${ev}: ${cnt}`;
          chips.append(sp);
        }
        box.append(chips);
      }
      clearBtn?.classList.toggle("hidden", data.total_events === 0);
    } catch {}
  }

  async function recordLocalFunnelEvent(eventName, surface = "app") {
    try {
      await api("/api/realworld/telemetry/event", {
        method: "POST",
        body: JSON.stringify({ event_name: eventName, surface }),
      });
    } catch {}
  }

  window.PreppedRecordFunnel = recordLocalFunnelEvent;

  document.addEventListener("DOMContentLoaded", () => {
    $("#profile-nav-toggle")?.addEventListener("click", () => {
      renderDpdpLedger();
      renderFunnelSummary();
    });
    $("#dpdp-refresh-btn")?.addEventListener("click", () => {
      renderDpdpLedger();
      renderFunnelSummary();
    });
    $("#dpdp-telemetry-clear-btn")?.addEventListener("click", async () => {
      await api("/api/realworld/telemetry", { method: "DELETE" });
      await renderFunnelSummary();
      window.PreppedToast?.("Cleared local pilot funnel counters.");
    });
    renderDpdpLedger();
    renderFunnelSummary();
  });
})();
