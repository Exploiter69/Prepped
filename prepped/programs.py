"""Wave 2.3 Structured Time-Bound Curricula & TPO Syllabi.

Packages Prepped's lessons, FSRS-6 starter decks, Career Studios, Voice Screening
Simulator, Study Library cheat sheets, STAR Bank, and GD/JAM studio into three
turnkey time-bound programs:
  1. 30-Day Placement Accelerator (4 weeks · 15 min/day)
  2. 8-Week Campus Placement Intensive (8 weeks · 30 min/day)
  3. 16-Week Semester Employability Lab (16 weeks · 1 lab hr/week · AICTE mapped)
"""
from __future__ import annotations

import csv
import io
import json
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from prepped.database import connect_database


def _step(
    step_id: str,
    unit_label: str,
    phase: str,
    title: str,
    minutes: int,
    objective: str,
    *,
    lessons: list[str] | None = None,
    decks: list[str] | None = None,
    cheatsheets: list[str] | None = None,
    star_slots: list[str] | None = None,
    studio_ref: str | None = None,
    screening_form: str | None = None,
    gd_jam_mode: str | None = None,
    aicte_code: str | None = None,
    deliverable: str | None = None,
) -> dict[str, Any]:
    return {
        "id": step_id,
        "unit_label": unit_label,
        "phase": phase,
        "title": title,
        "estimated_minutes": minutes,
        "objective": objective,
        "lessons": lessons or [],
        "decks": decks or [],
        "cheatsheets": cheatsheets or [],
        "star_slots": star_slots or [],
        "studio_ref": studio_ref,
        "screening_form": screening_form,
        "gd_jam_mode": gd_jam_mode,
        "aicte_code": aicte_code,
        "deliverable": deliverable or "Complete the practice prompt aloud and review feedback.",
    }


PROGRAMS: tuple[dict[str, Any], ...] = (
    # ------------------------------------------------------------------
    # PROGRAM 1: 30-Day Placement Accelerator (4 Weeks · 15 min/day)
    # ------------------------------------------------------------------
    {
        "id": "accelerator-30d",
        "title": "30-Day Placement Accelerator",
        "duration_label": "4 Weeks · 30 Days",
        "cadence": "15 min/day",
        "audience": "Final-year & pre-final students preparing for upcoming campus drives",
        "credit_mapping": "Self-paced 30-day B2C / Pre-Placement Bootcamp (7.5 guided hours)",
        "description": "High-ROI daily 15-minute routine combining spoken clarity, 8 STAR stories, Core CS oral vivas, Versant/SHL voice screening, and Bar-Raiser mock rounds.",
        "recommended_decks": [
            "indian-english-contrasts",
            "engineering-action-verbs",
            "star-signposts",
            "os-concurrency-viva",
            "dbms-sql-indexing-viva",
            "cn-web-wireflow-viva",
            "oops-clean-design-viva",
            "top-30-hr-stress",
            "versant-speaking-drills",
            "project-defense-connectors",
        ],
        "steps": [
            # Week 1: Spoken Clarity, L1 Precision & STAR Foundations (Days 1-7)
            _step("d01", "Day 1", "Week 1 · Fluency & STAR", "Record Baseline & Install Foundation Decks", 15,
                  "Capture your starting spoken baseline and install Indian-English Contrast + Action Verb cards.",
                  lessons=["baseline-check"], decks=["indian-english-contrasts", "engineering-action-verbs"],
                  deliverable="Complete baseline speaking check and review first 8 FSRS-6 cards."),
            _step("d02", "Day 2", "Week 1 · Fluency & STAR", "60-Second Self-Introduction Mastery", 15,
                  "Replace generic family intros with a crisp 30-second Present -> Proof -> Target opener.",
                  lessons=["hr-tell-me-about-yourself"], star_slots=["why-company-role"],
                  deliverable="Save your refined 60s intro in STAR Slot #8."),
            _step("d03", "Day 3", "Week 1 · Fluency & STAR", "Concise Technical Sentences & Filler Control", 15,
                  "Trim clutter words ('basically', 'actually') and pause calmly between clauses.",
                  lessons=["concise-technical-sentences", "speaking-thinking-aloud"], decks=["polite-clarification"],
                  deliverable="Complete both lessons and run 10 daily FSRS-6 reviews."),
            _step("d04", "Day 4", "Week 1 · Fluency & STAR", "Word Stress & Final Consonant Clarity", 15,
                  "Sharpen /v/-/w/, /s/-/sh/, and trailing -ed/-s endings that automated screeners grade heavily.",
                  lessons=["pronunciation-word-stress", "pronunciation-endings-clarity"], decks=["versant-speaking-drills"],
                  deliverable="Practice 5 minimal-pair stress drills aloud."),
            _step("d05", "Day 5", "Week 1 · Fluency & STAR", "Draft STAR Stories #1 & #2 (Project + Hard Bug)", 15,
                  "Write your Flagship Project and Root-Cause Debugging stories with 'I' ownership and test proof.",
                  lessons=["hr-star-storytelling"], star_slots=["flagship-project", "hard-bug"],
                  deliverable="Turn STAR Slots #1 and #2 green ('Ready') in the STAR Workbook."),
            _step("d06", "Day 6", "Week 1 · Fluency & STAR", "Draft STAR Stories #3 & #4 (Conflict + Failure)", 15,
                  "Author honest conflict and failure stories anchored in shared data and permanent guardrails.",
                  lessons=["hr-conflict-and-failure"], star_slots=["team-conflict", "failure-mistake"],
                  deliverable="Turn STAR Slots #3 and #4 green ('Ready')."),
            _step("d07", "Day 7", "Week 1 · Fluency & STAR", "Week 1 Checkpoint: HirePro 6-Min Voice Screen", 15,
                  "Test Week 1 pacing and clarity under real automated timers.",
                  screening_form="hirepro-quick",
                  deliverable="Complete all 7 HirePro screening prompts and save weak items to Memory."),

            # Week 2: Core CS Oral Viva & 2-Minute Cheat Sheets (Days 8-14)
            _step("d08", "Day 8", "Week 2 · Core CS Viva", "OS Processes, Threads & Deadlocks Oral Drill", 15,
                  "Explain Coffman conditions, mutex vs semaphore, and TLB paging aloud in 30 seconds.",
                  cheatsheets=["os-threads-deadlocks"], decks=["os-concurrency-viva"],
                  deliverable="Read the OS Cheat Sheet aloud and review 12 OS Viva cards."),
            _step("d09", "Day 9", "Week 2 · Core CS Viva", "DBMS ACID, Isolation & B+ Tree Indexing", 15,
                  "Speak cleanly on isolation anomalies, leftmost prefix rules, MVCC, and WAL.",
                  lessons=["tech-databases-and-apis"], cheatsheets=["dbms-acid-indexing"], decks=["dbms-sql-indexing-viva"],
                  deliverable="Study DBMS Cheat Sheet and save 3 viva traps to Memory."),
            _step("d10", "Day 10", "Week 2 · Core CS Viva", "Computer Networks: URL Wire-Flow, TCP & TLS 1.3", 15,
                  "Trace DNS -> TCP -> TLS 1.3 -> HTTP/2 vs HTTP/3 and Cookies vs JWT without stalling.",
                  cheatsheets=["http-tcp-tls-lifecycle"], decks=["cn-web-wireflow-viva"],
                  deliverable="Deliver a 45s URL-to-DOM wire trace aloud."),
            _step("d11", "Day 11", "Week 2 · Core CS Viva", "OOPS, Vtables, RAII & SOLID Contrasts", 15,
                  "Contrast encapsulation vs abstraction and composition vs inheritance using real code.",
                  cheatsheets=["oops-solid-design"], decks=["oops-clean-design-viva"],
                  deliverable="Review 12 OOPS cards and explain SOLID in 1 line each."),
            _step("d12", "Day 12", "Week 2 · Core CS Viva", "Big-O Constraints & DSA Pattern Triggers", 15,
                  "Map input constraint N directly to Sliding Window, Prefix Sum, Heaps, BFS/Dijkstra, and DP.",
                  lessons=["tech-complexity-and-ds"], cheatsheets=["big-o-tradeoffs"], decks=["dsa-pattern-triggers"],
                  deliverable="Review 15 DSA trigger cards aloud with trade-off sentences."),
            _step("d13", "Day 13", "Week 2 · Core CS Viva", "DSA Live Problem Narration Practice", 15,
                  "Narrate brute-force -> bottleneck -> invariant -> Big-O while coding.",
                  lessons=["tech-live-problem-narration"],
                  deliverable="Complete DSA Think-Aloud lesson and 1 timed code narration."),
            _step("d14", "Day 14", "Week 2 · Core CS Viva", "Week 2 Checkpoint: Technical Studio (Easy + Medium)", 15,
                  "Complete a 4-question Technical Fundamentals Studio round and compare against Strong transcripts.",
                  studio_ref="technical-fundamentals:medium",
                  deliverable="Finish 4-question Technical Studio and study Weak → Strong callouts."),

            # Week 3: Project Defense, STAR Completion & Automated Voice Screening (Days 15-21)
            _step("d15", "Day 15", "Week 3 · Project & Screening", "Project Framing & Personal Ownership", 15,
                  "Separate your exact modules, schemas, and tests from vague 'we' team statements.",
                  lessons=["structured-project-summary", "project-personal-ownership"], decks=["project-defense-connectors"],
                  deliverable="Pin your 3-bullet project architecture reminder in Career Studio."),
            _step("d16", "Day 16", "Week 3 · Project & Screening", "Defending Architecture Trade-Offs & Debugging", 15,
                  "Name rejected alternatives, failure modes, and honest test boundaries cleanly.",
                  lessons=["project-architecture-walkthrough", "project-tradeoffs-constraints", "project-debugging-and-testing"],
                  deliverable="Complete all three project-defense micro-lessons."),
            _step("d17", "Day 17", "Week 3 · Project & Screening", "Draft STAR Stories #5, #6 & #7 (Deadline, Leadership, Fast Learning)", 15,
                  "Finish your remaining core stories so 40+ HR questions are covered.",
                  star_slots=["tight-deadline", "leadership-initiative", "learning-fast"],
                  deliverable="Reach 7/8 or 8/8 Ready stories in the STAR Bank Workbook."),
            _step("d18", "Day 18", "Week 3 · Project & Screening", "Full 15-Minute Versant / Pearson Simulation", 15,
                  "Run the complete 17-prompt 5-part automated voice screening test under timers.",
                  screening_form="versant-classic",
                  deliverable="Complete Versant simulation and log top 2 part fixes."),
            _step("d19", "Day 19", "Week 3 · Project & Screening", "Non-Technical Pitch & Scope Negotiation", 15,
                  "Translate engineering depth into plain business value for HR and hiring managers.",
                  lessons=["explaining-to-non-technical", "handling-scope-and-deadlines"], decks=["top-30-hr-stress"],
                  deliverable="Practice a 45s zero-jargon pitch of your flagship project."),
            _step("d20", "Day 20", "Week 3 · Project & Screening", "Project Explanation Studio (Medium Tier)", 15,
                  "Rehearse 4 Project Explanation questions with contextual follow-ups.",
                  studio_ref="project-explanation:medium",
                  deliverable="Complete round and compare every turn to Strong model answers."),
            _step("d21", "Day 21", "Week 3 · Project & Screening", "Week 3 Checkpoint: Full 15-Min SHL / AMCAT Screen", 15,
                  "Verify improved WPM, word fidelity, and filler control on unseen SHL prompts.",
                  screening_form="shl-amcat-sprint",
                  deliverable="Complete SHL simulation and compare readiness band vs Day 18."),

            # Week 4: GD/JAM, System Design, Bar-Raiser & Final Dress Rehearsal (Days 22-30)
            _step("d22", "Day 22", "Week 4 · Bar-Raiser & Polish", "System Design Trade-Offs & Bottlenecks", 15,
                  "Master Cache-Aside vs Write-Through, Rate Limiter, Sharding ladder, and p99 math.",
                  cheatsheets=["system-design-numbers"], decks=["system-design-tradeoffs", "high-signal-tech-vocab"],
                  deliverable="Review System Design Cheat Sheet and 15 trade-off cards."),
            _step("d23", "Day 23", "Week 4 · Bar-Raiser & Polish", "60-Second JAM Solo Fluency Drills", 15,
                  "Speak 60 seconds straight with Zero Hesitation, Zero Repetition, Zero Deviation.",
                  gd_jam_mode="jam",
                  deliverable="Complete 2 timed JAM topics and hit Consistent band."),
            _step("d24", "Day 24", "Week 4 · Bar-Raiser & Polish", "High-Pressure GD & Aggressive Interrupter Drills", 15,
                  "Practice polite floor-reclaim, building on quiet peers, and summarizing split rooms.",
                  gd_jam_mode="gd_drill",
                  deliverable="Complete 2 GD Room Drills + 1 four-turn Peer GD Studio."),
            _step("d25", "Day 25", "Week 4 · Bar-Raiser & Polish", "Handling Unknowns & Deep Follow-Up Probing", 15,
                  "Stay composed when you don't know a tool—reason from first principles honestly.",
                  lessons=["interview-handling-unknowns", "interview-handling-followups"],
                  deliverable="Complete both fluency-under-pressure lessons."),
            _step("d26", "Day 26", "Week 4 · Bar-Raiser & Polish", "Workplace Standups, Code Reviews & Closing Questions", 15,
                  "Nail async engineering clarity and smart closing questions for hiring managers.",
                  lessons=["workplace-daily-standup", "workplace-code-review-talk", "interview-closing-questions"],
                  deliverable="Prepare 3 genuine closing questions for your target companies."),
            _step("d27", "Day 27", "Week 4 · Bar-Raiser & Polish", "HR & Behavioural Studio (Bar-Raiser Tier)", 15,
                  "Stress-test your 8 STAR stories against disagree-and-commit and production-mistake probes.",
                  studio_ref="hr-behavioural:bar_raiser",
                  deliverable="Complete 4 Bar-Raiser HR questions and review Weak → Strong callouts."),
            _step("d28", "Day 28", "Week 4 · Bar-Raiser & Polish", "Technical Studio (Bar-Raiser Tier)", 15,
                  "Defend MVCC/WAL, Cache Stampedes, Distributed Rate Limiters, and p99 observability.",
                  studio_ref="technical-fundamentals:bar_raiser",
                  deliverable="Complete 4 Bar-Raiser Technical questions aloud."),
            _step("d29", "Day 29", "Week 4 · Bar-Raiser & Polish", "Project Explanation Studio (Bar-Raiser Tier)", 15,
                  "Defend 10x bottlenecks, zero-downtime migrations, and 'AI could build this' skepticism.",
                  studio_ref="project-explanation:bar_raiser",
                  deliverable="Complete 4 Bar-Raiser Project questions + export STAR Workbook PDF."),
            _step("d30", "Day 30", "Week 4 · Bar-Raiser & Polish", "Final Placement Dress Rehearsal & Cheat Sheet Sweep", 15,
                  "Clear your FSRS-6 due queue, skim all 6 cheat sheets, and run a final 6-min HirePro check.",
                  cheatsheets=["dbms-acid-indexing", "os-threads-deadlocks", "http-tcp-tls-lifecycle", "system-design-numbers", "big-o-tradeoffs", "oops-solid-design"],
                  screening_form="hirepro-quick",
                  deliverable="Export your Verifiable Readiness Dossier for placement drives."),
        ],
    },

    # ------------------------------------------------------------------
    # PROGRAM 2: 8-Week Campus Placement Intensive (30 min/day)
    # ------------------------------------------------------------------
    {
        "id": "sprint-8w",
        "title": "8-Week Campus Placement Intensive",
        "duration_label": "8 Weeks",
        "cadence": "30 min/day · 5 days/week",
        "audience": "Pre-final / final-year cohorts targeting Service + Product SDE-1 drives",
        "credit_mapping": "Pre-Placement Training Track (20 guided hours)",
        "description": "Balanced 8-week drive-season plan pairing English fluency, full Core CS oral revision, DSA think-aloud, STAR storytelling, Versant/SHL screening, and Bar-Raiser mocks.",
        "recommended_decks": [
            "indian-english-contrasts",
            "engineering-action-verbs",
            "os-concurrency-viva",
            "dbms-sql-indexing-viva",
            "cn-web-wireflow-viva",
            "oops-clean-design-viva",
            "dsa-pattern-triggers",
            "system-design-tradeoffs",
            "top-30-hr-stress",
            "versant-speaking-drills",
        ],
        "steps": [
            _step("w8-1", "Week 1", "Phase 1 · Foundations", "Baseline, L1-Transfer Cleanup & Spoken Cadence", 150,
                  "Eliminate recurring L1 phrasing slips, filler words, and rushed pronunciation endings.",
                  lessons=["baseline-check", "sentence-building", "concise-technical-sentences", "pronunciation-word-stress", "pronunciation-endings-clarity"],
                  decks=["indian-english-contrasts", "engineering-action-verbs", "polite-clarification"],
                  deliverable="Finish 5 foundation lessons + 1 HirePro 6-min baseline screen."),
            _step("w8-2", "Week 2", "Phase 1 · Foundations", "8-Story STAR Bank Workbook & HR Fluency", 150,
                  "Author all 8 personal stories once so every behavioral prompt has verified proof.",
                  lessons=["hr-tell-me-about-yourself", "hr-star-storytelling", "hr-conflict-and-failure"],
                  decks=["star-signposts", "top-30-hr-stress"],
                  star_slots=["flagship-project", "hard-bug", "team-conflict", "failure-mistake", "tight-deadline", "leadership-initiative", "learning-fast", "why-company-role"],
                  deliverable="Mark at least 6/8 STAR stories Ready and export Markdown workbook."),
            _step("w8-3", "Week 3", "Phase 2 · Core CS Viva", "OS & DBMS Oral Viva + Cheat Sheet Mastery", 150,
                  "Speak crisp 30–60s oral answers on Deadlocks, Paging, ACID, B+ Trees, MVCC, and WAL.",
                  lessons=["tech-databases-and-apis"],
                  decks=["os-concurrency-viva", "dbms-sql-indexing-viva"],
                  cheatsheets=["os-threads-deadlocks", "dbms-acid-indexing"],
                  deliverable="Install OS + DBMS decks (50 cards) and pass Easy Technical Studio."),
            _step("w8-4", "Week 4", "Phase 2 · Core CS Viva", "Computer Networks, OOPS & SOLID Design Viva", 150,
                  "Trace DNS/TCP/TLS 1.3/HTTP3 aloud and contrast OOPS/SOLID with real code examples.",
                  decks=["cn-web-wireflow-viva", "oops-clean-design-viva"],
                  cheatsheets=["http-tcp-tls-lifecycle", "oops-solid-design"],
                  studio_ref="technical-fundamentals:medium",
                  deliverable="Complete Medium Technical Studio (6 questions) with model comparison."),
            _step("w8-5", "Week 5", "Phase 3 · Coding & Projects", "DSA Think-Aloud & Flagship Project Defense", 150,
                  "Narrate pattern triggers, loop invariants, project architecture, and debugging proof.",
                  lessons=["tech-complexity-and-ds", "tech-live-problem-narration", "project-personal-ownership", "project-architecture-walkthrough", "project-tradeoffs-constraints", "project-debugging-and-testing"],
                  decks=["dsa-pattern-triggers", "project-defense-connectors"],
                  cheatsheets=["big-o-tradeoffs"],
                  studio_ref="project-explanation:medium",
                  deliverable="Complete Medium Project Studio + 2 DSA Think-Aloud mocks."),
            _step("w8-6", "Week 6", "Phase 3 · Screening & GD", "Automated Voice Screening (Versant & SHL) + GD / JAM", 150,
                  "Clear Round-1 automated English filters and chaotic Indian campus GD tables.",
                  decks=["versant-speaking-drills"],
                  screening_form="versant-classic",
                  gd_jam_mode="jam",
                  deliverable="Complete both 15-min Versant & SHL forms + 3 JAM & 3 GD room drills."),
            _step("w8-7", "Week 7", "Phase 4 · Bar-Raiser", "System Design Trade-Offs & Workplace Clarity", 150,
                  "Reason fluently about caching, rate limiting, sharding, queues, and p99 latency.",
                  lessons=["workplace-daily-standup", "workplace-code-review-talk", "explaining-to-non-technical", "handling-scope-and-deadlines"],
                  decks=["system-design-tradeoffs", "high-signal-tech-vocab"],
                  cheatsheets=["system-design-numbers"],
                  studio_ref="technical-fundamentals:bar_raiser",
                  deliverable="Complete Bar-Raiser Technical Studio + System Design Walkthrough."),
            _step("w8-8", "Week 8", "Phase 4 · Bar-Raiser", "Full Bar-Raiser Mock Battery & Placement Dossier", 150,
                  "Simulate full multi-round SDE-1 interviews (Project + Technical + HR Stress).",
                  lessons=["interview-handling-unknowns", "interview-handling-followups", "interview-closing-questions", "demo-and-viva-readiness"],
                  studio_ref="project-explanation:bar_raiser",
                  screening_form="shl-amcat-sprint",
                  deliverable="Finish Bar-Raiser Project + HR studios and export Readiness Dossier."),
        ],
    },

    # ------------------------------------------------------------------
    # PROGRAM 3: 16-Week Semester Employability Lab (AICTE Credit Mapped)
    # ------------------------------------------------------------------
    {
        "id": "semester-16w-aicte",
        "title": "16-Week Semester Employability Lab (AICTE Mapped)",
        "duration_label": "16 Weeks · 1 Semester",
        "cadence": "1 lab hour/week + 15 min FSRS-6 revision",
        "audience": "College Training & Placement Cells (TPOs) and Engineering Departments (B.Tech / BCA / MCA)",
        "credit_mapping": "AICTE Model Curriculum · Employability & Technical Communication Lab (1–2 Credits · 16 Lab Hours)",
        "description": "Turnkey 16-week university lab syllabus mapped week-by-week to AICTE employability competencies, faculty rubrics, NAAC evidence artifacts, and offline campus LAN execution.",
        "recommended_decks": [
            "indian-english-contrasts",
            "engineering-action-verbs",
            "polite-clarification",
            "star-signposts",
            "os-concurrency-viva",
            "dbms-sql-indexing-viva",
            "cn-web-wireflow-viva",
            "oops-clean-design-viva",
            "dsa-pattern-triggers",
            "system-design-tradeoffs",
            "top-30-hr-stress",
            "high-signal-tech-vocab",
            "versant-speaking-drills",
            "project-defense-connectors",
        ],
        "steps": [
            _step("sem-w01", "Week 1", "Module 1 · Baseline & Clarity", "Diagnostic Baseline, Mic Setup & Workplace Phrasing", 60,
                  "Establish local offline workspace, record speaking baseline, and audit L1-transfer slips.",
                  lessons=["baseline-check", "sentence-building", "grammar-in-context"],
                  decks=["indian-english-contrasts"],
                  aicte_code="EMP-01",
                  deliverable="Baseline transcript logged + Indian-English Contrasts deck installed."),
            _step("sem-w02", "Week 2", "Module 1 · Baseline & Clarity", "Concise Technical Sentences & Active Listening", 60,
                  "Replace rambling sentences with direct technical clauses and verify comprehension of spoken prompts.",
                  lessons=["concise-technical-sentences", "listening-for-details", "listening-interviewer-cues"],
                  decks=["engineering-action-verbs"],
                  aicte_code="EMP-02",
                  deliverable="3 lessons completed; zero-filler 30s spoken recap recorded."),
            _step("sem-w03", "Week 3", "Module 1 · Baseline & Clarity", "Pronunciation, Word Stress & Thought-Group Pacing", 60,
                  "Train clear syllable stress, thought-group pausing, and final consonant articulation for voice screeners.",
                  lessons=["pronunciation-self-review", "pronunciation-word-stress", "pronunciation-thought-groups", "pronunciation-endings-clarity"],
                  decks=["versant-speaking-drills"],
                  aicte_code="EMP-03",
                  deliverable="Complete pronunciation unit + 6-min HirePro voice check."),
            _step("sem-w04", "Week 4", "Module 1 · Baseline & Clarity", "Spoken Fluency Under Time Pressure (4/3/2 & Calm Pauses)", 60,
                  "Eliminate filler loops using structured signposting and timed 4/3/2 oral fluency compression.",
                  lessons=["speaking-432-fluency", "speaking-thinking-aloud", "signposting-and-transitions"],
                  decks=["polite-clarification", "star-signposts"],
                  screening_form="hirepro-quick",
                  aicte_code="EMP-04",
                  deliverable="HirePro Quick Screen report + 4/3/2 Fluency Drill logged."),
            _step("sem-w05", "Week 5", "Module 2 · Behavioral & STAR", "Self-Introduction & Resume Narrative Architecture", 60,
                  "Craft an authentic 60s introduction and chronological project narrative without clichés.",
                  lessons=["hr-tell-me-about-yourself", "tense-control-storytelling", "action-verbs-ownership"],
                  star_slots=["flagship-project", "why-company-role"],
                  aicte_code="EMP-05",
                  deliverable="STAR Slots #1 and #8 saved at 'Ready' status."),
            _step("sem-w06", "Week 6", "Module 2 · Behavioral & STAR", "8-Story STAR Bank Workshop (Conflict, Failure, Leadership)", 60,
                  "Author reusable personal behavioral stories covering 48 HR prompts with verifiable results.",
                  lessons=["hr-star-storytelling", "hr-conflict-and-failure"],
                  decks=["top-30-hr-stress"],
                  star_slots=["hard-bug", "team-conflict", "failure-mistake", "tight-deadline", "leadership-initiative", "learning-fast"],
                  aicte_code="EMP-06",
                  deliverable="At least 6/8 STAR stories Ready + exported STAR Workbook PDF."),
            _step("sem-w07", "Week 7", "Module 2 · Behavioral & STAR", "HR & Behavioural Studio Lab Assessment (Mid-Module)", 60,
                  "Run a full guided/standard HR studio session and annotate gaps against Strong transcripts.",
                  studio_ref="hr-behavioural:medium",
                  aicte_code="EMP-07",
                  deliverable="Completed HR Studio debrief + 3 coaching items saved to Memory."),
            _step("sem-w08", "Week 8", "Module 3 · Automated Screening & GD", "Automated Voice Screening Lab (Versant / Pearson 15-Min)", 60,
                  "Complete a full 17-prompt 5-part automated English test under lab exam conditions.",
                  screening_form="versant-classic",
                  aicte_code="EMP-08",
                  deliverable="Mid-Semester Practical #1: Versant 15-Min Debrief exported to TPO."),
            _step("sem-w09", "Week 9", "Module 3 · Automated Screening & GD", "JAM (Just A Minute) & High-Pressure Group Discussion Lab", 60,
                  "Practice 60s solo JAM fluency plus polite entry, interruption handling, and neutral GD summaries.",
                  gd_jam_mode="jam",
                  aicte_code="EMP-09",
                  deliverable="2 JAM turns + 2 GD Room Drills + 1 four-turn Peer GD Studio."),
            _step("sem-w10", "Week 10", "Module 4 · Core CS Oral Viva", "Core CS Viva I: Operating Systems & DBMS Indexing", 60,
                  "Deliver 30-second viva explanations on processes, deadlocks, ACID isolation, B+ trees, and WAL.",
                  lessons=["tech-databases-and-apis"],
                  decks=["os-concurrency-viva", "dbms-sql-indexing-viva"],
                  cheatsheets=["os-threads-deadlocks", "dbms-acid-indexing"],
                  aicte_code="EMP-10",
                  deliverable="OS & DBMS decks installed (50 cards) + 6 viva traps practiced aloud."),
            _step("sem-w11", "Week 11", "Module 4 · Core CS Oral Viva", "Core CS Viva II: Computer Networks, OOPS & SOLID", 60,
                  "Trace DNS/TCP/TLS 1.3/HTTP wire flows and defend OOPS/SOLID design choices with code examples.",
                  decks=["cn-web-wireflow-viva", "oops-clean-design-viva"],
                  cheatsheets=["http-tcp-tls-lifecycle", "oops-solid-design"],
                  studio_ref="technical-fundamentals:medium",
                  aicte_code="EMP-11",
                  deliverable="Medium Technical Fundamentals Studio completed."),
            _step("sem-w12", "Week 12", "Module 4 · Core CS Oral Viva", "DSA Think-Aloud & System Design Trade-Off Lab", 60,
                  "Narrate algorithm invariants, Big-O constraints, caching, rate limits, and p99 latency aloud.",
                  lessons=["tech-complexity-and-ds", "tech-live-problem-narration", "conditionals-and-tradeoffs"],
                  decks=["dsa-pattern-triggers", "system-design-tradeoffs", "high-signal-tech-vocab"],
                  cheatsheets=["big-o-tradeoffs", "system-design-numbers"],
                  aicte_code="EMP-12",
                  deliverable="DSA Think-Aloud mock + System Design Walkthrough completed."),
            _step("sem-w13", "Week 13", "Module 5 · Project & Workplace", "Flagship Project Defense & Adversarial Viva Prep", 60,
                  "Separate personal engineering ownership, defend trade-offs, and narrate debugging + test evidence.",
                  lessons=["structured-project-summary", "project-personal-ownership", "project-architecture-walkthrough", "project-tradeoffs-constraints", "project-debugging-and-testing"],
                  decks=["project-defense-connectors"],
                  studio_ref="project-explanation:medium",
                  aicte_code="EMP-13",
                  deliverable="Project Brief completed + Medium Project Explanation Studio debrief."),
            _step("sem-w14", "Week 14", "Module 5 · Project & Workplace", "Workplace Standups, Code Reviews & Non-Technical Demos", 60,
                  "Deliver crisp 45s standups, constructive PR feedback, scope trade-offs, and 3-min project demos.",
                  lessons=["workplace-daily-standup", "workplace-code-review-talk", "workplace-written-to-spoken", "explaining-to-non-technical", "handling-scope-and-deadlines", "demo-and-viva-readiness"],
                  aicte_code="EMP-14",
                  deliverable="3-minute recorded/transcribed project demo + peer rubric evaluation."),
            _step("sem-w15", "Week 15", "Module 6 · Capstone Evaluation", "Bar-Raiser Technical & Project Defense Capstone", 60,
                  "Handle unknowns honestly, survive deep follow-up probing, and pass Bar-Raiser technical/project rounds.",
                  lessons=["interview-handling-unknowns", "interview-handling-followups", "interview-closing-questions"],
                  studio_ref="project-explanation:bar_raiser",
                  aicte_code="EMP-15",
                  deliverable="Bar-Raiser Project + Technical Studio rounds completed."),
            _step("sem-w16", "Week 16", "Module 6 · Capstone Evaluation", "End-Semester Practical: SHL Voice Screen & TPO Dossier", 60,
                  "Final 15-minute SHL/AMCAT automated voice screen, peer viva defense, and NAAC readiness export.",
                  screening_form="shl-amcat-sprint",
                  gd_jam_mode="gd_drill",
                  aicte_code="EMP-16",
                  deliverable="Final SHL Debrief + Verifiable Readiness Dossier submitted to Campus/TPO Cohort."),
        ],
    },
)

PROGRAM_INDEX: dict[str, dict[str, Any]] = {p["id"]: p for p in PROGRAMS}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_csv_cell(value: Any) -> str:
    text = str(value if value is not None else "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def initialize_programs_database(db_path: Path) -> None:
    with connect_database(Path(db_path)) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS program_enrollments (
            program_id TEXT PRIMARY KEY,
            status TEXT NOT NULL CHECK (status IN ('active', 'completed', 'paused')),
            start_date TEXT NOT NULL,
            target_date TEXT,
            enrolled_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS program_step_progress (
            program_id TEXT NOT NULL,
            step_id TEXT NOT NULL,
            completed INTEGER NOT NULL DEFAULT 1,
            notes TEXT NOT NULL DEFAULT '',
            completed_at TEXT NOT NULL,
            PRIMARY KEY (program_id, step_id)
        );
        """)


def _collect_auto_signals(conn: sqlite3.Connection) -> dict[str, set[str]]:
    completed_lessons: set[str] = set()
    installed_decks: set[str] = set()
    completed_studios: set[str] = set()
    completed_screenings: set[str] = set()
    ready_star_slots: set[str] = set()
    completed_gd_jam_modes: set[str] = set()

    try:
        completed_lessons = {
            r["lesson_id"]
            for r in conn.execute("SELECT DISTINCT lesson_id FROM learning_attempts WHERE status = 'completed'").fetchall()
        }
    except sqlite3.OperationalError:
        pass
    try:
        installed_decks = {
            r["source_id"]
            for r in conn.execute("SELECT DISTINCT source_id FROM learning_memory WHERE source_type = 'starter_deck' AND source_id IS NOT NULL").fetchall()
        }
    except sqlite3.OperationalError:
        pass
    try:
        completed_studios = {
            r["studio_id"]
            for r in conn.execute("SELECT DISTINCT studio_id FROM career_sessions WHERE status = 'completed'").fetchall()
        }
    except sqlite3.OperationalError:
        pass
    try:
        completed_screenings = {
            r["form_id"]
            for r in conn.execute("SELECT DISTINCT form_id FROM voice_screening_sessions WHERE status = 'completed'").fetchall()
        }
    except sqlite3.OperationalError:
        pass
    try:
        ready_star_slots = {
            r["slot_id"]
            for r in conn.execute(
                "SELECT slot_id FROM star_bank_stories WHERE length(trim(situation)) > 0 AND length(trim(action)) > 0 AND length(trim(result)) > 0"
            ).fetchall()
        }
    except sqlite3.OperationalError:
        pass
    try:
        completed_gd_jam_modes = {
            r["mode"]
            for r in conn.execute("SELECT DISTINCT mode FROM gd_jam_sessions").fetchall()
        }
    except sqlite3.OperationalError:
        pass

    return {
        "lessons": completed_lessons,
        "decks": installed_decks,
        "studios": completed_studios,
        "screenings": completed_screenings,
        "star_slots": ready_star_slots,
        "gd_jam": completed_gd_jam_modes,
    }


def _enrich_program(
    program: dict[str, Any],
    enrollment: dict[str, Any] | None,
    manual_progress: dict[str, dict[str, Any]],
    signals: dict[str, set[str]],
    *,
    include_steps: bool = True,
) -> dict[str, Any]:
    steps_out: list[dict[str, Any]] = []
    completed_count = 0
    total_minutes = 0

    for step in program["steps"]:
        total_minutes += int(step["estimated_minutes"])
        manual = manual_progress.get(step["id"])
        manual_done = bool(manual and manual.get("completed"))

        # Compute transparent auto-detected signals for this step
        auto_hits: list[str] = []
        for lid in step["lessons"]:
            if lid in signals["lessons"]:
                auto_hits.append(f"Lesson done: {lid}")
        for did in step["decks"]:
            if did in signals["decks"]:
                auto_hits.append(f"Deck installed: {did}")
        for sid in step["star_slots"]:
            if sid in signals["star_slots"]:
                auto_hits.append(f"STAR drafted: {sid}")
        if step["studio_ref"]:
            st_id = step["studio_ref"].split(":")[0]
            if st_id in signals["studios"]:
                auto_hits.append(f"Studio completed: {st_id}")
        if step["screening_form"] and step["screening_form"] in signals["screenings"]:
            auto_hits.append(f"Screening done: {step['screening_form']}")
        if step["gd_jam_mode"] and step["gd_jam_mode"] in signals["gd_jam"]:
            auto_hits.append(f"GD/JAM logged: {step['gd_jam_mode']}")

        is_done = manual_done
        if is_done:
            completed_count += 1
        if include_steps:
            steps_out.append({
                **step,
                "completed": is_done,
                "completed_at": manual["completed_at"] if manual_done and manual else None,
                "notes": manual["notes"] if manual else "",
                "auto_signals": auto_hits,
            })

    total_steps = len(program["steps"])
    pct = round((completed_count / max(1, total_steps)) * 100)
    next_step = next((s for s in (steps_out if include_steps else program["steps"]) if not (manual_progress.get(s["id"], {}).get("completed"))), None)

    result: dict[str, Any] = {
        "id": program["id"],
        "title": program["title"],
        "duration_label": program["duration_label"],
        "cadence": program["cadence"],
        "audience": program["audience"],
        "credit_mapping": program["credit_mapping"],
        "description": program["description"],
        "recommended_decks": program["recommended_decks"],
        "total_steps": total_steps,
        "completed_steps": completed_count,
        "completion_pct": pct,
        "total_hours": round(total_minutes / 60.0, 1),
        "enrolled": enrollment is not None,
        "enrollment": enrollment,
        "next_step_id": next_step["id"] if next_step else None,
        "next_step_label": f"{next_step['unit_label']} — {next_step['title']}" if next_step else "Program complete",
    }
    if include_steps:
        result["steps"] = steps_out
    return result


def program_to_markdown(program: dict[str, Any]) -> str:
    lines = [
        f"# {program['title']}",
        f"**Duration:** {program['duration_label']} · **Cadence:** {program['cadence']}",
        f"**Target Cohort:** {program['audience']}",
        f"**Accreditation / Credit Mapping:** {program['credit_mapping']}",
        "",
        program["description"],
        "",
        "| Unit | Code | Phase | Lab / Module Title | Min | Mapped Prepped Assets | Deliverable |",
        "| :--- | :--- | :--- | :--- | ---: | :--- | :--- |",
    ]
    for s in program["steps"]:
        assets = []
        if s["lessons"]:
            assets.append("Lessons: " + ", ".join(s["lessons"]))
        if s["decks"]:
            assets.append("Decks: " + ", ".join(s["decks"]))
        if s["cheatsheets"]:
            assets.append("Cheat Sheets: " + ", ".join(s["cheatsheets"]))
        if s["star_slots"]:
            assets.append("STAR: " + ", ".join(s["star_slots"]))
        if s["studio_ref"]:
            assets.append("Studio: " + s["studio_ref"])
        if s["screening_form"]:
            assets.append("Voice Screen: " + s["screening_form"])
        if s["gd_jam_mode"]:
            assets.append("GD/JAM: " + s["gd_jam_mode"])
        code = s["aicte_code"] or "-"
        lines.append(
            f"| {s['unit_label']} | {code} | {s['phase']} | {s['title']} | {s['estimated_minutes']} | {'; '.join(assets) or 'Guided practice'} | {s['deliverable']} |"
        )
    lines.append("")
    lines.append(
        "*Note: Prepped is a local-first employability practice platform. Completion metrics track verified local practice activity for TPO / faculty audit without opaque composite scores.*"
    )
    return "\n".join(lines)


def program_to_csv(program: dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Program", "Unit", "AICTE_Code", "Phase", "Title", "Minutes",
        "Objective", "Lessons", "Decks", "CheatSheets", "STAR_Slots",
        "Studio", "Voice_Screening", "GD_JAM", "Deliverable",
    ])
    for s in program["steps"]:
        writer.writerow([
            _safe_csv_cell(program["title"]),
            _safe_csv_cell(s["unit_label"]),
            _safe_csv_cell(s["aicte_code"] or ""),
            _safe_csv_cell(s["phase"]),
            _safe_csv_cell(s["title"]),
            s["estimated_minutes"],
            _safe_csv_cell(s["objective"]),
            _safe_csv_cell("; ".join(s["lessons"])),
            _safe_csv_cell("; ".join(s["decks"])),
            _safe_csv_cell("; ".join(s["cheatsheets"])),
            _safe_csv_cell("; ".join(s["star_slots"])),
            _safe_csv_cell(s["studio_ref"] or ""),
            _safe_csv_cell(s["screening_form"] or ""),
            _safe_csv_cell(s["gd_jam_mode"] or ""),
            _safe_csv_cell(s["deliverable"]),
        ])
    return buf.getvalue()


class EnrollProgramPayload(BaseModel):
    start_date: str | None = Field(default=None, max_length=20)
    target_date: str | None = Field(default=None, max_length=20)
    status: Literal["active", "paused", "completed"] = "active"


class UpdateStepPayload(BaseModel):
    completed: bool = True
    notes: str = Field(default="", max_length=600)


def create_programs_router(db_path: Path) -> APIRouter:
    router = APIRouter(prefix="/api/programs", tags=["structured programs"])

    @router.get("")
    def list_programs() -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            enr_rows = {
                r["program_id"]: dict(r)
                for r in conn.execute("SELECT * FROM program_enrollments").fetchall()
            }
            prog_rows = conn.execute("SELECT * FROM program_step_progress").fetchall()
            by_prog: dict[str, dict[str, dict[str, Any]]] = {}
            for r in prog_rows:
                by_prog.setdefault(r["program_id"], {})[r["step_id"]] = dict(r)
            signals = _collect_auto_signals(conn)

        items = [
            _enrich_program(
                p,
                enr_rows.get(p["id"]),
                by_prog.get(p["id"], {}),
                signals,
                include_steps=False,
            )
            for p in PROGRAMS
        ]
        return {"programs": items, "count": len(items)}

    @router.get("/{program_id}")
    def get_program(program_id: str) -> dict[str, Any]:
        program = PROGRAM_INDEX.get(program_id)
        if program is None:
            raise HTTPException(status_code=404, detail="Structured program not found.")
        with connect_database(Path(db_path)) as conn:
            enr_row = conn.execute(
                "SELECT * FROM program_enrollments WHERE program_id = ?", (program_id,)
            ).fetchone()
            step_rows = {
                r["step_id"]: dict(r)
                for r in conn.execute(
                    "SELECT * FROM program_step_progress WHERE program_id = ?", (program_id,)
                ).fetchall()
            }
            signals = _collect_auto_signals(conn)
        return {
            "program": _enrich_program(
                program,
                dict(enr_row) if enr_row else None,
                step_rows,
                signals,
                include_steps=True,
            )
        }

    @router.post("/{program_id}/enroll", status_code=201)
    def enroll_program(program_id: str, payload: EnrollProgramPayload) -> dict[str, Any]:
        program = PROGRAM_INDEX.get(program_id)
        if program is None:
            raise HTTPException(status_code=404, detail="Structured program not found.")
        now = _now()
        start = (payload.start_date or date.today().isoformat()).strip()
        target = payload.target_date.strip() if payload.target_date else None
        with connect_database(Path(db_path)) as conn:
            conn.execute(
                """INSERT INTO program_enrollments
                   (program_id, status, start_date, target_date, enrolled_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(program_id) DO UPDATE SET
                     status = excluded.status,
                     start_date = excluded.start_date,
                     target_date = excluded.target_date,
                     updated_at = excluded.updated_at""",
                (program_id, payload.status, start, target, now, now),
            )
        return get_program(program_id)

    @router.post("/{program_id}/steps/{step_id}")
    def toggle_step(program_id: str, step_id: str, payload: UpdateStepPayload) -> dict[str, Any]:
        program = PROGRAM_INDEX.get(program_id)
        if program is None:
            raise HTTPException(status_code=404, detail="Structured program not found.")
        valid_ids = {s["id"] for s in program["steps"]}
        if step_id not in valid_ids:
            raise HTTPException(status_code=404, detail="Program step not found.")
        now = _now()
        with connect_database(Path(db_path)) as conn:
            # Ensure enrollment record exists once learner checks off any step
            conn.execute(
                """INSERT OR IGNORE INTO program_enrollments
                   (program_id, status, start_date, target_date, enrolled_at, updated_at)
                   VALUES (?, 'active', ?, NULL, ?, ?)""",
                (program_id, date.today().isoformat(), now, now),
            )
            conn.execute(
                """INSERT INTO program_step_progress
                   (program_id, step_id, completed, notes, completed_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(program_id, step_id) DO UPDATE SET
                     completed = excluded.completed,
                     notes = excluded.notes,
                     completed_at = excluded.completed_at""",
                (program_id, step_id, 1 if payload.completed else 0, payload.notes.strip(), now),
            )
            done_n = conn.execute(
                "SELECT COUNT(*) AS n FROM program_step_progress WHERE program_id = ? AND completed = 1",
                (program_id,),
            ).fetchone()["n"]
            new_status = "completed" if done_n >= len(program["steps"]) else "active"
            conn.execute(
                "UPDATE program_enrollments SET status = ?, updated_at = ? WHERE program_id = ?",
                (new_status, now, program_id),
            )
        return get_program(program_id)

    @router.get("/{program_id}/syllabus")
    def export_syllabus_markdown(program_id: str) -> dict[str, Any]:
        program = PROGRAM_INDEX.get(program_id)
        if program is None:
            raise HTTPException(status_code=404, detail="Structured program not found.")
        return {
            "program_id": program["id"],
            "title": program["title"],
            "credit_mapping": program["credit_mapping"],
            "markdown": program_to_markdown(program),
        }

    @router.get("/{program_id}/syllabus.csv")
    def export_syllabus_csv(program_id: str) -> Response:
        program = PROGRAM_INDEX.get(program_id)
        if program is None:
            raise HTTPException(status_code=404, detail="Structured program not found.")
        return Response(
            content=program_to_csv(program),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="prepped-{program_id}-syllabus.csv"'
            },
        )

    return router
