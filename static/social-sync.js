/* Phase 10F — Remote WebRTC Peer Rooms, 7-Day Placement Squads,
   In-App Model Manager, Passphrase E2E Sync & Managed Credit Adapter UI. */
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

  /* ========================================================================
     1. Remote 2-Person WebRTC Peer Rooms (LAN / Signaling Code Exchange)
     ======================================================================== */
  const rtcState = {
    roomCode: "",
    role: "",
    pc: null,
    localStream: null,
    pollTimerId: null,
    muted: false,
  };

  function setRtcStatus(msg, isErr = false) {
    const el = $("#webrtc-room-status");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("error", Boolean(isErr));
  }

  function stopRtcCall() {
    if (rtcState.pollTimerId) { window.clearInterval(rtcState.pollTimerId); rtcState.pollTimerId = null; }
    if (rtcState.pc) { try { rtcState.pc.close(); } catch {} rtcState.pc = null; }
    if (rtcState.localStream) {
      rtcState.localStream.getTracks().forEach((t) => t.stop());
      rtcState.localStream = null;
    }
    const remoteAudio = $("#webrtc-remote-audio");
    if (remoteAudio) { remoteAudio.pause(); remoteAudio.srcObject = null; }
    rtcState.roomCode = "";
    rtcState.role = "";
    $("#webrtc-active-bar")?.classList.add("hidden");
    setRtcStatus("Peer-to-peer room closed. Audio never passes through the server.");
  }

  async function createWebRtcRoom() {
    stopRtcCall();
    const hostName = ($("#peer-interviewer-name")?.value || "Interviewer").trim();
    const deckTitle = $("#peer-deck-select")?.selectedOptions?.[0]?.textContent || "Core Placement Round";
    let offerSdp = "";

    // Attempt live browser WebRTC audio offer when RTCPeerConnection + mic are available
    if (typeof window.RTCPeerConnection === "function") {
      try {
        const pc = new RTCPeerConnection({ iceServers: [{ urls: "stun:stun.l.google.com:19302" }] });
        rtcState.pc = pc;
        pc.ontrack = (ev) => {
          const audio = $("#webrtc-remote-audio");
          if (audio && ev.streams?.[0]) {
            audio.srcObject = ev.streams[0];
            audio.play().catch(() => {});
          }
        };
        if (navigator.mediaDevices?.getUserMedia) {
          try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
            rtcState.localStream = stream;
            stream.getTracks().forEach((t) => pc.addTrack(t, stream));
          } catch {}
        }
        const offer = await pc.createOffer({ offerToReceiveAudio: true });
        await pc.setLocalDescription(offer);
        offerSdp = JSON.stringify(pc.localDescription);
      } catch {
        offerSdp = "";
      }
    }

    try {
      const res = await api("/api/realworld/webrtc/rooms", {
        method: "POST",
        body: JSON.stringify({ host_name: hostName, deck_title: deckTitle, offer_sdp: offerSdp }),
      });
      const code = res.room.room_code;
      rtcState.roomCode = code;
      rtcState.role = "host";
      if ($("#webrtc-active-code")) $("#webrtc-active-code").textContent = code;
      $("#webrtc-active-bar")?.classList.remove("hidden");
      setRtcStatus(res.note);

      // Poll for guest answer SDP cleanly
      rtcState.pollTimerId = window.setInterval(async () => {
        if (!rtcState.roomCode) return;
        try {
          const st = await api(`/api/realworld/webrtc/rooms/${encodeURIComponent(rtcState.roomCode)}`);
          const ans = st.room?.answer_sdp;
          if (ans && rtcState.pc && !rtcState.pc.currentRemoteDescription) {
            await rtcState.pc.setRemoteDescription(JSON.parse(ans));
            setRtcStatus(`Connected P2P in Room ${rtcState.roomCode} ✓`);
            window.clearInterval(rtcState.pollTimerId);
            rtcState.pollTimerId = null;
          }
        } catch {}
      }, 2500);
    } catch (err) {
      setRtcStatus(err.message || "Could not create room.", true);
    }
  }

  async function joinWebRtcRoom() {
    const code = ($("#webrtc-join-code-input")?.value || "").trim().toUpperCase();
    if (code.length < 4) {
      setRtcStatus("Enter a 4-character room code (e.g., A7K2) to join.", true);
      return;
    }
    stopRtcCall();
    try {
      const res = await api(`/api/realworld/webrtc/rooms/${encodeURIComponent(code)}`);
      const room = res.room;
      rtcState.roomCode = code;
      rtcState.role = "guest";
      if ($("#webrtc-active-code")) $("#webrtc-active-code").textContent = code;
      $("#webrtc-active-bar")?.classList.remove("hidden");

      if (room.offer_sdp && typeof window.RTCPeerConnection === "function") {
        try {
          const pc = new RTCPeerConnection({ iceServers: [{ urls: "stun:stun.l.google.com:19302" }] });
          rtcState.pc = pc;
          pc.ontrack = (ev) => {
            const audio = $("#webrtc-remote-audio");
            if (audio && ev.streams?.[0]) {
              audio.srcObject = ev.streams[0];
              audio.play().catch(() => {});
            }
          };
          if (navigator.mediaDevices?.getUserMedia) {
            try {
              const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
              rtcState.localStream = stream;
              stream.getTracks().forEach((t) => pc.addTrack(t, stream));
            } catch {}
          }
          await pc.setRemoteDescription(JSON.parse(room.offer_sdp));
          const answer = await pc.createAnswer();
          await pc.setLocalDescription(answer);
          await api(`/api/realworld/webrtc/rooms/${encodeURIComponent(code)}/signal`, {
            method: "POST",
            body: JSON.stringify({ role: "guest", kind: "answer", payload: JSON.stringify(pc.localDescription) }),
          });
          setRtcStatus(`Joined Room ${code} hosted by ${room.host_name} — P2P handshake sent ✓`);
          return;
        } catch {}
      }
      setRtcStatus(`Joined Room ${code} hosted by ${room.host_name} (${room.deck_title}).`);
    } catch (err) {
      setRtcStatus(err.message || "Room not found.", true);
    }
  }

  /* ========================================================================
     2. 7-Day Placement Squads (4-Student Accountability Pods)
     ======================================================================== */
  async function loadSquads() {
    const list = $("#squads-list");
    if (!list) return;
    try {
      const data = await api("/api/realworld/squads");
      const squads = data.squads || [];
      list.replaceChildren();
      if (!squads.length) {
        const p = document.createElement("p");
        p.className = "section-help";
        p.textContent = "No placement squads yet. Create a 2–4 friend accountability squad to track daily 5-min speaking reps together.";
        list.append(p);
        return;
      }
      for (const sq of squads) {
        const card = document.createElement("article");
        card.className = "career-project-item squad-card";
        const head = document.createElement("div");
        head.className = "rw-card-topline";
        const title = document.createElement("strong");
        title.textContent = `${sq.name} (${sq.squad_code})`;
        const badge = document.createElement("span");
        badge.className = "chip " + (sq.checked_in_today > 0 ? "g" : "t");
        badge.textContent = `${sq.checked_in_today}/${sq.member_count} checked in today`;
        head.append(title, badge);

        const summary = document.createElement("p");
        summary.className = "section-help";
        summary.textContent = `${sq.target_goal} · ${sq.summary_line}`;

        const memRow = document.createElement("div");
        memRow.className = "squad-members-grid";
        for (const m of sq.members || []) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "peer-tag-btn kind-strength" + (m.checked_in_today ? " is-selected" : "");
          btn.dataset.squadCheckin = m.member_name;
          btn.textContent = `${m.member_name} · ${m.streak_days}d` + (m.checked_in_today ? " ✓" : " (Check in)");
          btn.addEventListener("click", async () => {
            try {
              const res = await api(`/api/realworld/squads/${encodeURIComponent(sq.id)}/checkin`, {
                method: "POST",
                body: JSON.stringify({ member_name: m.member_name }),
              });
              window.PreppedToast?.(res.note);
              await loadSquads();
            } catch (err) {
              window.PreppedToast?.(err.message);
            }
          });
          memRow.append(btn);
        }

        const actions = document.createElement("div");
        actions.className = "career-project-actions";
        const snapLink = document.createElement("a");
        snapLink.className = "button button-quiet";
        snapLink.href = `/api/realworld/squads/${encodeURIComponent(sq.id)}/snapshot`;
        snapLink.download = `${sq.squad_code.toLowerCase()}.json`;
        snapLink.textContent = "Share Squad Snapshot (.json)";
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "button button-quiet button-danger-text";
        delBtn.textContent = "Delete";
        delBtn.addEventListener("click", async () => {
          if (!window.confirm(`Delete squad '${sq.name}'?`)) return;
          await api(`/api/realworld/squads/${encodeURIComponent(sq.id)}`, { method: "DELETE" });
          await loadSquads();
        });
        actions.append(snapLink, delBtn);

        card.append(head, summary, memRow, actions);
        list.append(card);
      }
    } catch {}
  }

  /* ========================================================================
     3. In-App Voice & AI Model Manager UI (Settings -> Voice & Local Engines)
     ======================================================================== */
  async function loadModelInventory() {
    const grid = $("#settings-model-manager-grid");
    const summaryEl = $("#settings-model-manager-summary");
    if (!grid) return;
    try {
      const data = await api("/api/realworld/models/inventory");
      if (summaryEl) {
        summaryEl.textContent = `${data.installed_count} local model(s) detected (${data.total_disk_mb} MB on disk) · ${data.note}`;
      }
      grid.replaceChildren();
      for (const item of data.entries || []) {
        const card = document.createElement("article");
        card.className = "model-inv-card";
        const head = document.createElement("div");
        head.className = "rw-card-topline";
        const strong = document.createElement("strong");
        strong.textContent = item.name;
        const chip = document.createElement("span");
        chip.className = "chip " + (item.installed ? "g" : "t");
        chip.textContent = item.installed ? `Ready (${item.size_mb} MB)` : "Optional · Not installed";
        head.append(strong, chip);

        const meta = document.createElement("small");
        meta.className = "section-help";
        meta.textContent = `${item.category} · ${item.ram_hint}`;

        const cmdRow = document.createElement("div");
        cmdRow.className = "model-cmd-row";
        const code = document.createElement("code");
        code.textContent = item.install_cmd;
        const copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "button button-quiet";
        copyBtn.textContent = "Copy";
        copyBtn.addEventListener("click", () => {
          navigator.clipboard?.writeText?.(item.install_cmd).catch(() => {});
          window.PreppedToast?.("Copied setup command.");
        });
        cmdRow.append(code, copyBtn);

        card.append(head, meta, cmdRow);
        grid.append(card);
      }
    } catch {}
  }

  /* ========================================================================
     4. E2E Passphrase-Encrypted Sync & Managed UPI Credit Adapter (Settings)
     ======================================================================== */
  async function loadCreditsStatus() {
    const box = $("#credits-status-note");
    if (!box) return;
    try {
      const data = await api("/api/realworld/credits/status");
      box.textContent = `Balance: ${data.credit_balance} managed AI credit(s) · Offline Core & BYOK remain ₹0 forever.`;
    } catch {}
  }

  document.addEventListener("DOMContentLoaded", () => {
    window.addEventListener("prepped:career-stage", (e) => {
      if (e.detail?.stage === "peer") loadSquads();
    });

    $("#webrtc-create-room-btn")?.addEventListener("click", createWebRtcRoom);
    $("#webrtc-join-room-btn")?.addEventListener("click", joinWebRtcRoom);
    $("#webrtc-end-call-btn")?.addEventListener("click", () => {
      if (rtcState.roomCode) {
        api(`/api/realworld/webrtc/rooms/${encodeURIComponent(rtcState.roomCode)}`, { method: "DELETE" }).catch(() => {});
      }
      stopRtcCall();
    });
    $("#webrtc-mute-btn")?.addEventListener("click", () => {
      rtcState.muted = !rtcState.muted;
      rtcState.localStream?.getAudioTracks().forEach((t) => { t.enabled = !rtcState.muted; });
      const btn = $("#webrtc-mute-btn");
      if (btn) btn.textContent = rtcState.muted ? "Unmute mic" : "Mute mic";
    });

    $("#squad-create-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const rawMembers = ($("#squad-members-input")?.value || "")
        .split(/[,\n]+/)
        .map((s) => s.trim())
        .filter(Boolean)
        .slice(0, 4);
      if (!rawMembers.length) {
        window.PreppedToast?.("Enter 1 to 4 friend names separated by commas.");
        return;
      }
      try {
        const res = await api("/api/realworld/squads", {
          method: "POST",
          body: JSON.stringify({
            name: $("#squad-name-input").value,
            target_goal: ($("#squad-goal-input")?.value || "7-Day 5-min Daily Rep").trim(),
            members: rawMembers,
          }),
        });
        $("#squad-create-form").reset();
        window.PreppedToast?.(res.note);
        await loadSquads();
      } catch (err) {
        window.PreppedToast?.(err.message);
      }
    });

    $("#profile-nav-toggle")?.addEventListener("click", () => {
      loadModelInventory();
      loadCreditsStatus();
    });
    $("#settings-refresh-models-btn")?.addEventListener("click", loadModelInventory);

    $("#sync-encrypt-download-btn")?.addEventListener("click", async () => {
      const pw = ($("#sync-passphrase-input")?.value || "").trim();
      const status = $("#sync-crypto-status");
      if (pw.length < 8) {
        if (status) { status.textContent = "Use an 8+ character passphrase to encrypt your portable sync bundle."; status.classList.add("error"); }
        return;
      }
      try {
        const res = await api("/api/realworld/sync/encrypt", {
          method: "POST",
          body: JSON.stringify({ passphrase: pw, include_dossier: true }),
        });
        const blob = new Blob([JSON.stringify(res.envelope, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "prepped-e2e-sync.enc.json";
        a.click();
        URL.revokeObjectURL(url);
        if (status) { status.textContent = res.note; status.classList.remove("error"); }
        window.PreppedToast?.("Downloaded E2E encrypted sync bundle (.enc.json).");
      } catch (err) {
        if (status) { status.textContent = err.message; status.classList.add("error"); }
      }
    });

    $("#sync-decrypt-file-input")?.addEventListener("change", async (e) => {
      const file = e.target.files?.[0];
      const pw = ($("#sync-passphrase-input")?.value || "").trim();
      const status = $("#sync-crypto-status");
      if (!file) return;
      try {
        const envelope = JSON.parse(await file.text());
        const res = await api("/api/realworld/sync/decrypt", {
          method: "POST",
          body: JSON.stringify({ passphrase: pw, envelope }),
        });
        const s = res.summary || {};
        if (status) {
          status.textContent = `Verified & decrypted sync bundle for ${s.learner_name} (${s.memory_card_count} memory cards, ${s.sprint_count} sprints).`;
          status.classList.remove("error");
        }
        window.PreppedToast?.("E2E encrypted sync bundle verified!");
      } catch (err) {
        if (status) { status.textContent = err.message; status.classList.add("error"); }
      } finally {
        e.target.value = "";
      }
    });

    $("#credits-redeem-btn")?.addEventListener("click", async () => {
      const code = ($("#credits-voucher-input")?.value || "").trim();
      const status = $("#credits-status-note");
      if (!code) return;
      try {
        const res = await api("/api/realworld/credits/redeem", {
          method: "POST",
          body: JSON.stringify({ voucher_code: code }),
        });
        if ($("#credits-voucher-input")) $("#credits-voucher-input").value = "";
        if (status) status.textContent = res.note + ` (Balance: ${res.credit_balance})`;
        window.PreppedToast?.(res.note);
      } catch (err) {
        if (status) status.textContent = err.message;
      }
    });

    loadModelInventory();
    loadCreditsStatus();
  });
})();
