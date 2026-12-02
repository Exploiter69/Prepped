# Prepped Phase 9 — Real-World Utility & Adoption Roadmap

## Goal
Transform Prepped from a clean structured practice app into an indispensable, daily-use communication and placement defense tool for engineering students and early-career developers—preserving 100% local-first privacy, zero fake proficiency scores, and deterministic offline reliability.

## 6-Patch Execution Plan

### Patch 9A — Spoken Loop, Adversarial Claim Probing & Closed-Loop Memory
- **Audio-Only "Phone Screen" Mode (Speak):** Hides prompt text behind an acoustic call mask, auto-plays the interviewer prompt via TTS, and supports post-speech VAD silence auto-stop so learners train live listening and speaking without reading crutches.
- **Claim-Triggered Dynamic Follow-Ups:** Parses technical and ownership claims in the learner's transcript (`SQLite`, `Redis`, `caching`, `indexing`, `async`, `APIs under load`, `ML/LLM`, `Docker/rollbacks`, `auth`, `testing`, passive `"we"` claims) and surfaces targeted cross-questions quoting the exact claim.
- **Forced / Guided "Say It Sharper" Retake:** Synthesizes a 1–2 sentence target phrasing directly from the learner's own words (trimming fillers, fixing L1-transfer patterns, prompting personal `"I"` ownership) and verifies spoken/typed retakes.
- **Auto-Captured Spoken Habits → FSRS-6 Memory:** Extracts recurring fillers, L1-transfer slips (with Hindi concept hints), and passive-team phrasing into one-click Memory card proposals after every session.
- **Voice-Verified Recall in Memory:** Evaluates spoken (STT) or typed recall attempts against the target phrasing, highlighting matched/missed terms and suggesting an honest FSRS rating (`1 Again` – `4 Easy`).

### Patch 9B — Real-Artifact Career Defense
- **Local Project Folder / Repo Ingestion:** Scans `README.md`, `package.json`, `requirements.txt`, `pyproject.toml`, `Dockerfile`, and SQL schemas locally to populate the 6-field Project Studio and generate stack-specific adversarial defense questions.
- **Resume "Defend Every Bullet" Stress-Tester:** Splits resume bullets, flags unquantified/vague claims, runs a 60-second defense turn per bullet, and synthesizes an honest, evidence-backed improved bullet.
- **Timed Mock Interviewer Personas & Pressure Controls:** *Friendly HR*, *Skeptical Senior Engineer*, and *Impatient Panelist* personas, 90-second wrap-up cutoff cue, and an *"I don't know"* structured honesty drill.

### Patch 9C — Deadlines & Post-Interview Recovery
- **"Interview in N Days" Countdown Sprint Mode:** Locks a day-by-day sprint schedule (`Company / Role + Interview Date + Resume/JD`) synced with Today's plan and Memory's FSRS target date cap.
- **Post-Interview Autopsy Journal:** Fast 2-minute log of real interview rounds and stumped questions that generates a custom Recovery Studio and schedules follow-up Memory cards.

### Patch 9D — Workplace Reality, Clarity & Benchmark Proof
- **Just-in-Time Micro-Prescriptions:** Links failed rubric signals in Speak/Career directly to 3-minute targeted drills.
- **5 Workplace Engineering Scenarios:** 45s Daily Standup, PR Code-Review Pushback, Production Bug Postmortem, Cold Recruiter Call, and CTC / Offer Negotiation.
- **Tech-Term Clarity & Pace Guardrail:** Curated Indian-engineering pronunciation deck + live `>165 WPM` / `3s+` stall indicator during capture.
- **Opt-In Local "Day 1 vs. Today" Audio Benchmark Vault:** Explicit user opt-in to pin a 60s baseline clip locally for side-by-side listening comparison (never uploaded, deletable/purgeable anytime).

### Patch 9E — Presence & Hands-Free Mobile
- **Local-Only Webcam Presence Mirror:** Optional camera preview + in-memory 60-second video replay beside transcript/metrics (zero disk or server storage).
- **Hands-Free Walk / Commute Voice Mode:** Minimal single-tap / auto-VAD mobile loop (TTS prompt → listen → 10s spoken cue → follow-up).

### Patch 9F — Community Packs & Peer-Mock Facilitator
- **Shareable `.prepped-pack.json` Import/Export:** Strictly schema-validated JSON pack format (zero executable code) for campus drives, GATE/PSU interviews, and domain studios.
- **Peer-Mock Facilitator Mode:** 2-person local screen workflow with live prompt + follow-up cue cards + 1-click evidence checklist that saves structured debriefs into History and Memory.
