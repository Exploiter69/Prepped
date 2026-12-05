"""Career preparation extensions (Pack C):
- C1: Structured Project Explanation Studio (Problem/Approach/Implementation/Decisions/Outcome/Learning)
- C2: Local deterministic Resume & Project topic extraction and question generation
- C3 & C4: Timed Mock Interview sessions with grounded debriefs
- C5: Low-friction 5-minute Interview Warm-up
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from prepped.database import connect_database
from prepped.diagnostic_mistakes import record_mistake_card
from prepped.ai_provider import redact_pii
from prepped.speaking_analytics import analyze_transcript, summarize_session_delivery

CAREER_PREP_TABLES = """
CREATE TABLE IF NOT EXISTS learner_projects (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 140),
    problem TEXT NOT NULL DEFAULT '',
    approach TEXT NOT NULL DEFAULT '',
    implementation TEXT NOT NULL DEFAULT '',
    decisions_tradeoffs TEXT NOT NULL DEFAULT '',
    outcome TEXT NOT NULL DEFAULT '',
    learning TEXT NOT NULL DEFAULT '',
    tech_stack TEXT NOT NULL DEFAULT '',
    personal_role TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    source_kind TEXT NOT NULL DEFAULT 'project' CHECK (source_kind IN ('project', 'resume')),
    generated_questions_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_learner_projects_updated ON learner_projects(updated_at DESC);

CREATE TABLE IF NOT EXISTS mock_interviews (
    id TEXT PRIMARY KEY,
    mode TEXT NOT NULL CHECK (mode IN ('timed_mock', 'warmup', 'project_studio', 'resume_prep')),
    title TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 160),
    time_limit_seconds INTEGER CHECK (time_limit_seconds IS NULL OR time_limit_seconds BETWEEN 60 AND 3600),
    elapsed_seconds INTEGER NOT NULL DEFAULT 0 CHECK (elapsed_seconds >= 0),
    status TEXT NOT NULL CHECK (status IN ('in_progress', 'completed', 'cancelled')),
    questions_json TEXT NOT NULL DEFAULT '[]',
    responses_json TEXT NOT NULL DEFAULT '[]',
    project_id TEXT REFERENCES learner_projects(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_mock_interviews_created ON mock_interviews(created_at DESC);
"""

KNOWN_TECH_TERMS = (
    "python", "c++", "java", "javascript", "typescript", "sql", "sqlite", "postgresql",
    "mysql", "mongodb", "redis", "fastapi", "django", "flask", "node.js", "express",
    "react", "next.js", "html", "css", "docker", "kubernetes", "linux", "git", "aws",
    "gcp", "cloudflare", "pytorch", "tensorflow", "opencv", "scikit-learn", "rest api",
    "graphql", "websocket", "ci/cd", "pytest", "playwright", "rust", "go", "c",
)

WARMUP_QUESTIONS: list[dict[str, Any]] = [
    {
        "id": "warmup_intro",
        "topic": "Introduction",
        "prompt": "Introduce yourself in 45 seconds: who you are, what you are studying, and one area you enjoy building in.",
        "tip": "Keep it to three clean beats: background, focus area, and one project highlight.",
        "suggested_seconds": 45,
    },
    {
        "id": "warmup_studies",
        "topic": "Current studies",
        "prompt": "Which subject or hands-on coursework has shaped how you think about engineering, and why?",
        "tip": "Name one concrete concept and how you applied it outside a textbook.",
        "suggested_seconds": 45,
    },
    {
        "id": "warmup_project",
        "topic": "Project snapshot",
        "prompt": "In three sentences, explain one project you worked on and your exact contribution.",
        "tip": "Use Problem -> Your Role -> Result.",
        "suggested_seconds": 60,
    },
    {
        "id": "warmup_common",
        "topic": "Common HR question",
        "prompt": "Tell me about a mistake or bug that slowed you down and how you handled it.",
        "tip": "Focus on how you diagnosed it and what habit you changed afterward.",
        "suggested_seconds": 60,
    },
]

FLUENCY_432_PROMPTS: tuple[str, ...] = (
    "Explain your strongest college or personal project: the problem it solves, what you personally built, and one design trade-off.",
    "Introduce yourself using Present -> Past -> Future: your current focus, two real things you built or learned, and the kind of role you want next.",
    "Walk through a real technical bug you diagnosed: the symptom, root cause, fix, and how you verified it.",
)


def build_fluency_432_rounds(topic_prompt: str | None = None) -> list[dict[str, Any]]:
    """Build a 3-round compressed-repetition drill (Nation 1989; de Jong & Perfetti 2011)."""
    prompt = (topic_prompt or FLUENCY_432_PROMPTS[0]).strip()
    return [
        {
            "id": "fluency_432_r1",
            "topic": "Round 1 of 3 · 90s Explore (4/3/2 Method)",
            "prompt": prompt,
            "tip": "Round 1 (90s): Focus on getting your full idea out cleanly. Do not stop for minor grammar slips.",
            "suggested_seconds": 90,
        },
        {
            "id": "fluency_432_r2",
            "topic": "Round 2 of 3 · 60s Tighten (Same Topic)",
            "prompt": prompt,
            "tip": "Round 2 (60s): Repeat the EXACT SAME explanation, cutting filler words and tightening long sentences.",
            "suggested_seconds": 60,
        },
        {
            "id": "fluency_432_r3",
            "topic": "Round 3 of 3 · 45s Crisp Delivery (Same Topic)",
            "prompt": prompt,
            "tip": "Round 3 (45s): Deliver the sharpest, smoothest version of the same points with calm pauses between sentences.",
            "suggested_seconds": 45,
        },
    ]


def build_precision_3x60_rounds(topic_prompt: str | None = None) -> list[dict[str, Any]]:
    """Build a 3x60 constant-time Precision Polish drill (Thai & Boers 2015/2016).

    Unlike shrinking-time 4/3/2 drills that maximise speed fluency, holding time
    constant at 60s across three passes gives learners cognitive headroom to refine
    grammatical accuracy, phrasing clarity, and technical trade-off complexity.
    """
    prompt = (topic_prompt or FLUENCY_432_PROMPTS[0]).strip()
    return [
        {
            "id": "precision_3x60_r1",
            "topic": "Round 1 of 3 · 60s Baseline Clarity (3×60 Precision Polish)",
            "prompt": prompt,
            "tip": "Round 1 (60s): Deliver a clear baseline answer at an unhurried pace. Focus on Problem -> Personal Role -> Outcome.",
            "suggested_seconds": 60,
        },
        {
            "id": "precision_3x60_r2",
            "topic": "Round 2 of 3 · 60s Phrasing & Tense Check (Same Topic)",
            "prompt": prompt,
            "tip": "Round 2 (60s): Keep the SAME 60s budget. Tighten verb tenses, replace filler words with silent pauses, and separate 'I' vs 'we'.",
            "suggested_seconds": 60,
        },
        {
            "id": "precision_3x60_r3",
            "topic": "Round 3 of 3 · 60s Structural Polish (Same Topic)",
            "prompt": prompt,
            "tip": "Round 3 (60s): Keep the SAME 60s budget. Add one crisp engineering trade-off or verification detail using clear signposting.",
            "suggested_seconds": 60,
        },
    ]

GD_TOPICS: tuple[dict[str, Any], ...] = (
    {
        "id": "ai-fresher-roles",
        "title": "AI and Fresher Engineering Roles in India",
        "peer_turns": [
            {"speaker": "Peer A (Pro)", "speed": 1.0, "text": "AI coding assistants speed up boilerplate work, so freshers who master debugging, testing, and system thinking will deliver value much earlier."},
            {"speaker": "Peer B (Caution)", "speed": 0.92, "text": "Entry-level hiring is shifting because routine CRUD tasks are automated; students who rely on copy-pasting without fundamentals risk struggling in technical rounds."},
        ],
    },
    {
        "id": "mandatory-coding",
        "title": "Should Coding Be Mandatory Across All Engineering Branches?",
        "peer_turns": [
            {"speaker": "Peer A (Pro)", "speed": 1.0, "text": "Automation and data analysis now touch Mechanical, Electrical, and Civil labs too, so basic scripting helps every branch solve real problems faster."},
            {"speaker": "Peer B (Caution)", "speed": 0.92, "text": "Forcing deep software curricula on core branches can crowd out hardware and domain fundamentals unless coding is taught through branch-relevant projects."},
        ],
    },
    {
        "id": "semiconductor-ev-push",
        "title": "India's Semiconductor & EV Push: Opportunities for Engineers",
        "peer_turns": [
            {"speaker": "Peer A (Pro)", "speed": 1.0, "text": "Domestic fab and EV investments open high-impact careers in embedded systems, VLSI verification, and power electronics beyond traditional IT services."},
            {"speaker": "Peer B (Caution)", "speed": 0.92, "text": "Hardware ecosystems take years to mature, so colleges must upgrade lab instrumentation and industry internships to bridge the skill gap."},
        ],
    },
    {
        "id": "remote-vs-office",
        "title": "Remote vs. Office Work for Early-Career Engineers",
        "peer_turns": [
            {"speaker": "Peer A (Pro)", "speed": 1.0, "text": "In-office mentorship during the first year speeds up onboarding, informal code-review learning, and cross-team communication."},
            {"speaker": "Peer B (Caution)", "speed": 0.92, "text": "Hybrid or remote roles widen access for talented graduates from Tier-2 and Tier-3 cities while cutting daily commute burnout."},
        ],
    },
    {
        "id": "data-localization-ethics",
        "title": "Data Localization and AI Ethics in India",
        "peer_turns": [
            {"speaker": "Peer A (Pro)", "speed": 1.0, "text": "Storing sensitive citizen and student data locally with explicit consent strengthens digital sovereignty and reduces surprise third-party leaks."},
            {"speaker": "Peer B (Caution)", "speed": 0.92, "text": "Overly rigid compliance rules can raise infrastructure costs for small student startups unless open-source local-first tooling bridges the gap."},
        ],
    },
)

GD_VARIED_ENTRY_MARKERS: tuple[str, ...] = (
    "building on", "to add to", "i agree with", "respectfully", "while i see",
    "on the other hand", "another angle", "from a practical standpoint",
    "to summarize", "in summary", "bringing both points together", "to start us off",
)


def build_gd_studio_rounds(topic_id: str | None = None) -> tuple[str, list[dict[str, Any]]]:
    """Build a 4-turn Campus Placement Group Discussion turn-taking studio."""
    chosen = next((t for t in GD_TOPICS if t["id"] == topic_id), GD_TOPICS[0])
    peers = chosen["peer_turns"]
    topic_title = chosen["title"]
    rounds = [
        {
            "id": "gd_initiate",
            "topic": f"GD Turn 1 of 4 · Initiate (35s) · {topic_title}",
            "prompt": f"Topic: '{topic_title}'. Open the Group Discussion in 35 seconds with a balanced framing and one concrete point.",
            "tip": "Avoid generic 'I think...' openers. Try 'To frame this clearly...' or 'From an Indian campus perspective...'.",
            "suggested_seconds": 35,
            "peer_turns": [],
        },
        {
            "id": "gd_build_on",
            "topic": "GD Turn 2 of 4 · Build On Peer A (40s)",
            "prompt": "Listen to Peer A's argument above and build on it with one concrete technical or campus example in 40 seconds.",
            "tip": "Reference the previous speaker directly: 'Building on that point...' or 'To add a concrete example...'.",
            "suggested_seconds": 40,
            "peer_turns": [peers[0]],
        },
        {
            "id": "gd_counter",
            "topic": "GD Turn 3 of 4 · Counter Politely (40s)",
            "prompt": "Listen to Peer B's concern above. Acknowledge their constraint respectfully, then present a balanced counter-point in 40 seconds.",
            "tip": "Never interrupt or dismiss. Use 'While I see that constraint, another angle is...' or 'Respectfully, we can balance this by...'.",
            "suggested_seconds": 40,
            "peer_turns": [peers[1]],
        },
        {
            "id": "gd_summarize",
            "topic": "GD Turn 4 of 4 · Balanced Summary (35s)",
            "prompt": f"Close the GD on '{topic_title}' by synthesizing both viewpoints into one crisp 35-second takeaway.",
            "tip": "Use 'Bringing both perspectives together...' or 'To summarize our discussion...' without adding a brand-new topic.",
            "suggested_seconds": 35,
            "peer_turns": peers,
        },
    ]
    return f"Campus GD Studio · {topic_title}", rounds


DSA_PROBLEMS: tuple[dict[str, str], ...] = (
    {
        "id": "two_sum",
        "title": "Two Sum (Hash Map Trade-Off)",
        "statement": "Given an unsorted array of integers and a target sum K, find two indices whose values sum to K.",
        "dry_run_example": "nums = [3, 2, 4], target = 6",
    },
    {
        "id": "lru_cache",
        "title": "LRU Cache (O(1) Get & Put)",
        "statement": "Design a fixed-capacity Least Recently Used cache supporting O(1) get(key) and put(key, value).",
        "dry_run_example": "capacity = 2; put(1,1), put(2,2), get(1), put(3,3)",
    },
    {
        "id": "valid_parentheses",
        "title": "Balanced Brackets & Parser Stack",
        "statement": "Given a string containing (), {}, and [], verify whether every bracket closes in valid nested order.",
        "dry_run_example": "s = '({[]})' vs '([)]'",
    },
)


def build_dsa_think_aloud_rounds(problem_id: str | None = None) -> tuple[str, list[dict[str, Any]]]:
    """Structured 5-checkpoint DSA Coding Think-Aloud Studio (eliminates silent coding)."""
    chosen = next((p for p in DSA_PROBLEMS if p["id"] == problem_id), DSA_PROBLEMS[0])
    problem = chosen["statement"]
    dry_ex = chosen["dry_run_example"]
    rounds = [
        {
            "id": "dsa_clarify",
            "topic": "DSA Step 1 of 5 · Clarify Constraints",
            "prompt": f"Problem: {problem} Speak aloud the clarifying questions you would ask before writing a single line of code.",
            "tip": "Check array size, negative numbers, duplicates, multiple pairs, and whether indices can repeat.",
            "suggested_seconds": 45,
        },
        {
            "id": "dsa_brute",
            "topic": "DSA Step 2 of 5 · Brute-Force Baseline",
            "prompt": "Narrate the brute-force approach clearly and state its exact time and space complexity.",
            "tip": "State nested loops -> O(n^2) time, O(1) extra space, and why it bottlenecks at n = 10^5.",
            "suggested_seconds": 45,
        },
        {
            "id": "dsa_tradeoff",
            "topic": "DSA Step 3 of 5 · Optimised Complexity Trade-Off",
            "prompt": "Explain how a hash map optimises the lookup and explicitly state the time-vs-space trade-off.",
            "tip": "Explain single-pass complement lookup: O(n) average time by trading O(n) extra hash-table memory.",
            "suggested_seconds": 60,
        },
        {
            "id": "dsa_edge_cases",
            "topic": "DSA Step 4 of 5 · Edge Cases",
            "prompt": "List three tricky edge cases for your hash-map solution and explain how your code handles each.",
            "tip": "Mention same element used twice (target = 2x), duplicate values, negative numbers, or no valid pair.",
            "suggested_seconds": 45,
        },
        {
            "id": "dsa_dry_run",
            "topic": "DSA Step 5 of 5 · Spoken Dry Run",
            "prompt": f"Dry-run your solution aloud on {dry_ex}, narrating your data structure state step by step.",
            "tip": "State each step cleanly aloud without skipping state updates or return values.",
            "suggested_seconds": 45,
        },
    ]
    return f"DSA Think-Aloud · {chosen['title']}", rounds


SYSTEM_DESIGN_PROMPTS: tuple[dict[str, str], ...] = (
    {
        "id": "noticeboard_shorturl",
        "title": "Campus Placement Noticeboard & Short-URL Service",
        "curveball": "Traffic spikes 10x during a major recruiter announcement and one database replica crashes.",
    },
    {
        "id": "rate_limited_api_gateway",
        "title": "Distributed Rate-Limited API Gateway",
        "curveball": "A misbehaving client sends 50x burst traffic while your Redis rate-limit node restarts.",
    },
    {
        "id": "campus_chat_presence",
        "title": "Real-Time Hostel Study-Group Chat & Presence",
        "curveball": "Wi-Fi drops across an entire hostel block and 2,000 students reconnect simultaneously.",
    },
)


def build_system_design_rounds(prompt_id: str | None = None) -> tuple[str, list[dict[str, Any]]]:
    """6-Phase System Design Communication Studio with 10x Traffic / Node-Failure Curveball."""
    chosen = next((s for s in SYSTEM_DESIGN_PROMPTS if s["id"] == prompt_id), SYSTEM_DESIGN_PROMPTS[0])
    prompt_topic = chosen["title"]
    curveball = chosen["curveball"]
    rounds = [
        {
            "id": "sd_requirements",
            "topic": "System Design 1/6 · Requirements",
            "prompt": f"Designing: {prompt_topic}. State 3 functional requirements and 2 non-functional constraints (latency, consistency, availability).",
            "tip": "Clarify read-heavy vs write-heavy traffic and acceptable staleness before drawing boxes.",
            "suggested_seconds": 60,
        },
        {
            "id": "sd_estimates",
            "topic": "System Design 2/6 · Back-of-the-Envelope Estimates",
            "prompt": "Estimate daily active students, peak QPS during placement drive announcements, and 1-year storage footprint aloud.",
            "tip": "Show simple arithmetic clearly (e.g., 10k students, 10x burst QPS, bytes per record).",
            "suggested_seconds": 60,
        },
        {
            "id": "sd_api",
            "topic": "System Design 3/6 · Core API Contract",
            "prompt": "Define the two core HTTP endpoints (method, path, payload, status codes, and validation/rate-limit guardrails).",
            "tip": "Name idempotency keys or pagination cursors to show production thinking.",
            "suggested_seconds": 60,
        },
        {
            "id": "sd_data_model",
            "topic": "System Design 4/6 · Data Model & Storage Choice",
            "prompt": "Choose SQL vs NoSQL for this service, outline key tables/indexes, and defend the trade-off.",
            "tip": "Contrast ACID integrity and read indexes against write amplification and horizontal sharding.",
            "suggested_seconds": 60,
        },
        {
            "id": "sd_flow",
            "topic": "System Design 5/6 · High-Level Request Flow",
            "prompt": "Trace one read request and one write request end-to-end across client, API gateway, cache, database, and worker queue.",
            "tip": "Explain cache invalidation clearly instead of just saying 'we add Redis'.",
            "suggested_seconds": 75,
        },
        {
            "id": "sd_curveball",
            "topic": "System Design 6/6 · 10x Traffic & Node-Failure Curveball",
            "prompt": f"Curveball: {curveball} What degrades first and how do you recover?",
            "tip": "Discuss read-through caching, circuit breakers, connection pooling, and graceful degradation.",
            "suggested_seconds": 75,
        },
    ]
    return f"System Design · {prompt_topic}", rounds


def build_btech_viva_rounds() -> list[dict[str, Any]]:
    """Academic B.Tech TDP / Capstone Viva & External Examiner Defense Studio."""
    return [
        {
            "id": "viva_problem",
            "topic": "Viva Beat 1 of 6 · 30s Problem & User Hook",
            "prompt": "External examiner: 'In 30 seconds, what real problem does your B.Tech project solve and why do existing tools fall short?'",
            "tip": "Lead with the specific user pain and one verifiable architectural differentiator.",
            "suggested_seconds": 30,
        },
        {
            "id": "viva_architecture",
            "topic": "Viva Beat 2 of 6 · 90s End-to-End Architecture Narration",
            "prompt": "Walk the viva panel through your system architecture from user input to storage and response in 90 seconds.",
            "tip": "Explain the 3 layers cleanly (UI, backend logic/validation, persistence) and your privacy/security boundary.",
            "suggested_seconds": 90,
        },
        {
            "id": "viva_limits",
            "topic": "Viva Beat 3 of 6 · 30s Testing & Honest Limitations",
            "prompt": "How did you verify software correctness and usability, and what are two honest limitations of your current build?",
            "tip": "Cite automated test counts, benchmarks, and real limits without overclaiming.",
            "suggested_seconds": 45,
        },
        {
            "id": "viva_q_db",
            "topic": "Examiner Cross-Question 1 · Database Choice",
            "prompt": "Examiner: 'Why did you choose this database/storage design instead of an alternative like PostgreSQL or MongoDB?'",
            "tip": "Tie your choice to deployment constraints (local-first, ACID, zero-cost) and state when you would migrate.",
            "suggested_seconds": 60,
        },
        {
            "id": "viva_q_concurrency",
            "topic": "Examiner Cross-Question 2 · Concurrency & Bottlenecks",
            "prompt": "Examiner: 'If 50 students hit your application simultaneously in a college lab, what breaks first and how would you scale it?'",
            "tip": "Name the exact bottleneck (write locks, CPU/RAM) and concrete mitigation (worker queue, server DB).",
            "suggested_seconds": 60,
        },
        {
            "id": "viva_q_ownership",
            "topic": "Examiner Cross-Question 3 · Personal Contribution",
            "prompt": "Examiner: 'What exact modules did you personally design, code, and debug, and what was your hardest technical fix?'",
            "tip": "Switch cleanly to 'I' verbs and cite a concrete bug -> root cause -> verification test.",
            "suggested_seconds": 60,
        },
    ]

SHADOWING_PASSAGES: tuple[dict[str, Any], ...] = (
    {
        "id": "shadow-project-pitch",
        "title": "30-Second Local-First Architecture Pitch",
        "level": "Foundation -> Developing",
        "meaning_check": "Confirm you know why 'local-first', 'constraint', and 'verified' are stressed in this clip before shadowing.",
        "script": "Students needed a private way to practise spoken interviews offline. Instead of sending raw audio to a cloud server, I built a local SQLite backend and verified every endpoint with automated tests.",
        "transfer_prompt": "Now hide the script and explain YOUR OWN project in two spontaneous sentences using the same rhythm and pause after the first clause.",
    },
    {
        "id": "shadow-tradeoff-defense",
        "title": "Defending an Engineering Trade-Off Calmly",
        "level": "Developing",
        "meaning_check": "Check that 'bottleneck', 'trade-off', and 'migration' feel natural before starting Parallel Reading.",
        "script": "We considered PostgreSQL first, but zero-setup offline reliability was our primary constraint. Using SQLite kept memory light on an eight-gigabyte laptop, while transactional migrations protect future upgrades.",
        "transfer_prompt": "Now speak spontaneously for 30 seconds about one real design trade-off you made in a project or lab assignment.",
    },
    {
        "id": "shadow-polite-recovery",
        "title": "Polite Clarification & Recovery Under Pressure",
        "level": "Placement-Ready",
        "meaning_check": "Notice the calm pause after 'production yet'—avoid rushing when admitting a knowledge boundary.",
        "script": "That is a fair question. I have not used Kubernetes in production yet, so let me reason from container fundamentals and explain how I would test scaling limits first.",
        "transfer_prompt": "Now answer spontaneously: how would you respond if an interviewer asks about a distributed tool you haven't used yet?",
    },
)



PERSONA_PROFILES: dict[str, dict[str, Any]] = {
    "standard": {
        "label": "Standard Panelist",
        "cutoff_seconds": 90,
        "tip_prefix": "",
        "prompt_prefix": "",
    },
    "friendly_hr": {
        "label": "Friendly HR",
        "cutoff_seconds": 90,
        "tip_prefix": "[Friendly HR] Keep it conversational, structured, and show collaboration alongside personal ownership. ",
        "prompt_prefix": "",
    },
    "skeptical_senior": {
        "label": "Skeptical Senior Engineer",
        "cutoff_seconds": 90,
        "tip_prefix": "[Skeptical Senior] Expect pushback on buzzwords — lead with failure modes, rejected alternatives, and measured proof. ",
        "prompt_prefix": "Be direct and skip marketing language: ",
    },
    "impatient_panelist": {
        "label": "Impatient Panelist",
        "cutoff_seconds": 60,
        "tip_prefix": "[Impatient Panelist · 60s cutoff] Give the bottom line in the first 15 seconds, then one concrete proof point. ",
        "prompt_prefix": "Keep this under 60 seconds and start with the core answer first: ",
    },
}


def build_honesty_drill_rounds() -> list[dict[str, Any]]:
    return [
        {
            "id": "honesty_1",
            "topic": "Honesty Drill · Unfamiliar Internals",
            "prompt": "Have you tuned Linux kernel eBPF or Raft consensus quorum elections in production? Walk me through your exact config.",
            "tip": "Do not bluff. Use the 3-step recovery: (1) Own the boundary cleanly, (2) Reason from fundamentals you DO know, (3) Explain how you would verify in docs/benchmarks.",
        },
        {
            "id": "honesty_2",
            "topic": "Honesty Drill · Unmeasured Scale Claim",
            "prompt": "You built a student project locally—what exact p99 latency and throughput does it sustain at 50,000 concurrent users?",
            "tip": "Never fabricate numbers. State honestly what you actually measured locally, identify what would bottleneck first at 50k users, and describe how you would load-test it.",
        },
        {
            "id": "honesty_3",
            "topic": "Honesty Drill · Missing Stack Requirement",
            "prompt": "Our team uses Kubernetes and Kafka heavily, which aren't on your resume. Why shouldn't that rule you out?",
            "tip": "Acknowledge the gap without apologizing excessively, bridge from an adjacent concept you built (containers, queues, async workers), and give a concrete ramp-up plan.",
        },
    ]


def build_interleaved_placement_rounds() -> list[dict[str, Any]]:
    """Build an Interleaved Placement Drill mixing HR, Project, Technical, Clarification & Workplace frames (Rohrer 2015)."""
    return [
        {
            "id": "interleaved_hr",
            "topic": "Interleaved 1/5 · HR Frame (Present -> Past -> Future)",
            "prompt": MOCK_QUESTION_BANK["hr"][0]["prompt"],
            "tip": "Switch cleanly into an HR narrative frame—concise, concrete, zero 'Myself...' opening.",
            "suggested_seconds": 60,
        },
        {
            "id": "interleaved_tech",
            "topic": "Interleaved 2/5 · Technical Trade-Off Frame",
            "prompt": MOCK_QUESTION_BANK["technical"][2]["prompt"],
            "tip": "Pivot straight from HR into technical precision: read speedup vs write/storage cost.",
            "suggested_seconds": 60,
        },
        {
            "id": "interleaved_clarify",
            "topic": "Interleaved 3/5 · Clarification & Recovery Frame",
            "prompt": MOCK_QUESTION_BANK["technical"][9]["prompt"],
            "tip": "Switch into calm recovery: Honest boundary -> Known fundamental -> Verification step.",
            "suggested_seconds": 45,
        },
        {
            "id": "interleaved_project",
            "topic": "Interleaved 4/5 · Personal Ownership Frame",
            "prompt": MOCK_QUESTION_BANK["project"][2]["prompt"],
            "tip": "Anchor in Problem -> Rejected Alternative -> Your Concrete Decision.",
            "suggested_seconds": 60,
        },
        {
            "id": "interleaved_workplace",
            "topic": "Interleaved 5/5 · Workplace Standup / Escalation Frame",
            "prompt": MOCK_QUESTION_BANK["workplace"][2]["prompt"],
            "tip": "Use BLUF structure: Status -> Risk -> Two Options -> Recommendation.",
            "suggested_seconds": 45,
        },
    ]




MOCK_QUESTION_BANK: dict[str, list[dict[str, Any]]] = {
    "project": [
        {"id": "mock_proj_1", "topic": "Project overview", "prompt": "Walk me through your strongest project: what problem did it solve and who was it for?", "tip": "Start with one clear sentence on the problem before listing tech."},
        {"id": "mock_proj_2", "topic": "Personal ownership", "prompt": "What part of the project did you personally design, code, or test?", "tip": "Use 'I built / implemented / tested' rather than only 'we'."},
        {"id": "mock_proj_3", "topic": "Trade-off", "prompt": "What technical trade-off or alternative did you weigh, and why did you choose your current design?", "tip": "Name the alternative you rejected and the constraint that drove your choice."},
        {"id": "mock_proj_4", "topic": "Verification", "prompt": "How did you verify that your implementation worked, and what edge case surprised you?", "tip": "Cite actual tests, logs, or observations without inventing metrics."},
        {"id": "mock_proj_5", "topic": "Iteration", "prompt": "If you had two more weeks on this project, what would you improve first and why?", "tip": "Prioritise one high-impact limitation."},
        {"id": "mock_proj_6", "topic": "Data flow", "prompt": "Trace one core user action in your project from input to storage and back to the UI.", "tip": "Explain three layers cleanly: client request, backend validation/logic, and persistence."},
        {"id": "mock_proj_7", "topic": "Failure mode", "prompt": "What is the single most likely failure point if 50 users used your project concurrently?", "tip": "Be honest about locks, memory, or rate limits and state how you would scale it."},
        {"id": "mock_proj_8", "topic": "Security & privacy", "prompt": "What security or input-validation checks did you build into your project?", "tip": "Mention concrete bounds like schema validation, file permissions, or safe DOM rendering."},
        {"id": "mock_proj_9", "topic": "Debugging story", "prompt": "Tell me about the trickiest bug you hit while building this project and how you isolated it.", "tip": "Follow Symptom -> Root Cause -> Fix -> Regression check."},
        {"id": "mock_proj_10", "topic": "Non-technical pitch", "prompt": "Explain what your project does in 30 seconds to someone who does not write code.", "tip": "Skip jargon and focus on user problem and everyday outcome."},
    ],
    "hr": [
        {"id": "mock_hr_1", "topic": "Self-introduction", "prompt": "Tell me about yourself and what kind of engineering role you are preparing for.", "tip": "Use Present -> Past proof -> Future role alignment."},
        {"id": "mock_hr_2", "topic": "Teamwork", "prompt": "Describe a time you disagreed with a teammate on how to approach a task. How did you resolve it?", "tip": "Stay constructive and explain the shared criteria you used."},
        {"id": "mock_hr_3", "topic": "Pressure", "prompt": "Tell me about a deadline where you had to cut scope or reprioritise. What did you keep and what did you defer?", "tip": "Show clear reasoning behind your priority order."},
        {"id": "mock_hr_4", "topic": "Feedback", "prompt": "Share a piece of critical feedback you received on your work and how you acted on it.", "tip": "Name the feedback plainly and the concrete change you made."},
        {"id": "mock_hr_5", "topic": "Motivation", "prompt": "What kind of engineering problems do you want to work on in your first year after graduation?", "tip": "Be specific rather than generic."},
        {"id": "mock_hr_6", "topic": "Real weakness", "prompt": "What is one genuine skill or habit you are actively working to improve right now?", "tip": "Pick a real, non-cliché habit and describe the concrete system you use to improve it."},
        {"id": "mock_hr_7", "topic": "Ownership of mistake", "prompt": "Tell me about a mistake you made on a project or lab task and how you fixed it.", "tip": "Own your part without blaming others and state what habit changed afterward."},
        {"id": "mock_hr_8", "topic": "Learning fast", "prompt": "Describe a time you had to learn an unfamiliar tool or codebase quickly to finish a task.", "tip": "Explain how you broke the learning down into small working tests."},
        {"id": "mock_hr_9", "topic": "Handling ambiguity", "prompt": "Tell me about a time requirements were unclear. How did you clarify what to build?", "tip": "Show how you asked targeted questions and confirmed scope early."},
        {"id": "mock_hr_10", "topic": "Closing questions", "prompt": "Imagine we are at the end of a real interview: what two questions would you ask the panel?", "tip": "Ask one engineering-craft question and one team/onboarding question."},
    ],
    "technical": [
        {"id": "mock_tech_1", "topic": "Debugging", "prompt": "Walk me through a tricky bug you diagnosed recently. What clues did you check first?", "tip": "Explain your hypothesis-and-check sequence step by step."},
        {"id": "mock_tech_2", "topic": "Data structures", "prompt": "When would you choose a hash map over a sorted array or balanced tree? Give a concrete example.", "tip": "Compare lookup time, ordering, and memory overhead."},
        {"id": "mock_tech_3", "topic": "Databases", "prompt": "Why do indexes speed up reads, and what trade-off do they introduce for writes?", "tip": "Mention lookup cost versus extra storage and write updates."},
        {"id": "mock_tech_4", "topic": "API design", "prompt": "How would you design a reliable HTTP endpoint that handles invalid input and slow downstream work?", "tip": "Cover validation, status codes, timeouts, and clear errors."},
        {"id": "mock_tech_5", "topic": "Testing", "prompt": "What is the difference between a unit test and an integration test, and when do you reach for each?", "tip": "Connect it to a real module you have written."},
        {"id": "mock_tech_6", "topic": "Arrays vs linked lists", "prompt": "Why do dynamic arrays often outperform linked lists in practice even when linked lists have O(1) insertion?", "tip": "Mention contiguous memory, CPU cache locality, and pointer overhead."},
        {"id": "mock_tech_7", "topic": "Transactions", "prompt": "What problem does a database transaction solve, and what happens during a rollback?", "tip": "Give a concrete multi-step write example."},
        {"id": "mock_tech_8", "topic": "OS processes & threads", "prompt": "How do processes and threads differ in memory sharing and failure isolation?", "tip": "Contrast isolated address space versus shared heap and race-condition risks."},
        {"id": "mock_tech_9", "topic": "Networking & HTTP", "prompt": "What happens at a high level between typing a URL in a browser and receiving an HTTP response?", "tip": "Walk cleanly through DNS, TCP/TLS handshake, HTTP request, and server response."},
        {"id": "mock_tech_10", "topic": "Unknown concept recovery", "prompt": "If I ask about a distributed-systems tool you haven't used yet, how do you reason through it honestly?", "tip": "Use Honest boundary -> Closest known fundamental -> How you'd verify."},
    ],
    "workplace": [
        {"id": "mock_work_1", "topic": "Daily standup", "prompt": "Give a 45-second daily standup update for your current project: Done, Next, and any Blocker.", "tip": "Skip long backstory; state outcomes and specific blockers clearly."},
        {"id": "mock_work_2", "topic": "Code review", "prompt": "A teammate's pull request skips validation on user input. How do you explain the risk constructively?", "tip": "Focus on the code and failure risk, never the person."},
        {"id": "mock_work_3", "topic": "Risk escalation", "prompt": "Two days before a demo, a secondary feature is unstable. How do you update your mentor with options?", "tip": "Use Status -> Risk -> Two Options -> Recommendation."},
        {"id": "mock_work_4", "topic": "BLUF briefing", "prompt": "Summarise a recent technical fix in 20 seconds using Bottom Line Up Front.", "tip": "Lead with the outcome first, then one sentence of technical cause."},
        {"id": "mock_work_5", "topic": "Requirements clarification", "prompt": "A mentor asks you to 'make the search page faster' with no details. What clarifying questions do you ask?", "tip": "Narrow down data size, query bottleneck, and perceived latency."},
        {"id": "mock_work_6", "topic": "Receiving critique", "prompt": "A senior engineer points out a race condition in your code during review. How do you respond?", "tip": "Acknowledge the catch objectively and state your fix plus regression test."},
    ],
    "backend_systems": [
        {"id": "mock_be_1", "topic": "REST & Idempotency", "prompt": "Why does idempotency matter for payment or booking endpoints, and how would you implement it?", "tip": "Explain idempotency keys, retries, and atomic database checks."},
        {"id": "mock_be_2", "topic": "Database Indexing", "prompt": "Walk through how a B-Tree index accelerates a SELECT query and when a composite index fails to trigger.", "tip": "Mention leftmost-prefix rule and write overhead."},
        {"id": "mock_be_3", "topic": "Concurrency & Locks", "prompt": "Compare optimistic vs pessimistic locking in a ticket-booking service.", "tip": "Tie version columns vs row locks to contention levels."},
        {"id": "mock_be_4", "topic": "Caching Strategy", "prompt": "Explain cache-aside vs write-through caching and how you avoid serving stale data.", "tip": "Discuss TTLs, explicit invalidation, and cache stampedes."},
        {"id": "mock_be_5", "topic": "Observability", "prompt": "An API endpoint's p99 latency doubled in production. What signals do you check first?", "tip": "Walk through logs, slow query metrics, thread pools, and downstream timeouts."},
    ],
    "frontend_ui": [
        {"id": "mock_fe_1", "topic": "Browser Rendering", "prompt": "Explain the critical rendering path and why layout thrashing slows down animations.", "tip": "Contrast DOM/CSSOM layout recalculation against compositor-only transform/opacity updates."},
        {"id": "mock_fe_2", "topic": "Web Security (XSS/CSP)", "prompt": "Why is assigning untrusted user text to innerHTML dangerous, and how do CSP and textContent protect learners?", "tip": "Explain script injection vs safe DOM node creation."},
        {"id": "mock_fe_3", "topic": "Accessibility", "prompt": "How do you make a modal dialog usable for keyboard-only and screen-reader users?", "tip": "Mention focus trap, Escape handling, aria-modal, and focus restoration."},
        {"id": "mock_fe_4", "topic": "State & Offline UX", "prompt": "How would you design an offline-capable web app that never loses a user's form draft?", "tip": "Cover Service Worker shell caching, local persistence, and honest offline banners."},
        {"id": "mock_fe_5", "topic": "Performance Debugging", "prompt": "A page feels sluggish on a budget laptop. How do you profile and slim down bundle or repaint costs?", "tip": "Name concrete checks: DevTools Performance tab, asset size, debouncing, and lazy work."},
    ],
    "data_ml": [
        {"id": "mock_ml_1", "topic": "Data Leakage", "prompt": "What is target or preprocessing leakage in an ML pipeline, and how do you prevent it?", "tip": "Explain fitting scalers/imputers strictly inside cross-validation training folds."},
        {"id": "mock_ml_2", "topic": "Precision vs Recall", "prompt": "Give a real engineering scenario where recall matters far more than precision, and explain how you tune the threshold.", "tip": "Anchor in fraud/medical/defect detection and PR curves."},
        {"id": "mock_ml_3", "topic": "Bias-Variance Trade-off", "prompt": "How do you diagnose whether a model is underfitting vs overfitting, and what concrete fix do you try first?", "tip": "Compare training vs validation curves before adding complexity."},
        {"id": "mock_ml_4", "topic": "Evaluation Honesty", "prompt": "Why can 98% accuracy be completely misleading on an imbalanced dataset?", "tip": "Contrast accuracy against F1, ROC-AUC, PR-AUC, and confusion matrices."},
        {"id": "mock_ml_5", "topic": "Edge Deployment", "prompt": "What trade-offs do you evaluate when quantizing a model (fp32 to int8/q4) to run on CPU?", "tip": "Balance RAM footprint, latency, and accuracy degradation."},
    ],
    "core_engineering": [
        {"id": "mock_core_1", "topic": "System Trade-Off (Core)", "prompt": "Explain a hardware, circuit, or mechanical lab project where real-world tolerances differed from textbook theory.", "tip": "State nominal calculation -> measured deviation -> calibration or safety margin."},
        {"id": "mock_core_2", "topic": "Embedded / Control", "prompt": "How does closed-loop feedback control (such as PID) improve stability compared to open-loop control?", "tip": "Explain sensor error measurement, proportional/integral/derivative roles, and overshoot."},
        {"id": "mock_core_3", "topic": "Failure Analysis", "prompt": "Walk through how you systematically troubleshoot a noisy sensor signal or overheating component in the lab.", "tip": "Separate power, wiring, filtering, and firmware/load causes step by step."},
        {"id": "mock_core_4", "topic": "Efficiency vs Cost", "prompt": "Describe an engineering design where you had to balance component cost, thermal/power budget, and reliability.", "tip": "Name the concrete constraint and how you verified the chosen part."},
        {"id": "mock_core_5", "topic": "Cross-Disciplinary Communication", "prompt": "How would you explain a hardware/core-engineering bottleneck clearly to a software teammate?", "tip": "Translate physical specs into timing, interface, or safety boundaries."},
    ],
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def initialize_career_prep_database(db_path: Path) -> None:
    with connect_database(Path(db_path)) as conn:
        conn.executescript(CAREER_PREP_TABLES)


def build_project_questions(project: dict[str, Any]) -> list[dict[str, Any]]:
    title = project.get("title") or "your project"
    stack = project.get("tech_stack") or ""
    role = project.get("personal_role") or ""
    return [
        {
            "id": "proj_problem",
            "topic": "Problem & Purpose",
            "prompt": f"In under a minute, what problem does {title} solve, and why did it matter?",
            "tip": f"Anchor in your notes: {(project.get('problem') or 'State the user pain clearly.')[:120]}",
        },
        {
            "id": "proj_role",
            "topic": "Personal Contribution",
            "prompt": f"What was your specific role in {title}" + (f" ({role})" if role else "") + ", and what did you personally build?",
            "tip": "Lead with 'I built / implemented / tested' and name concrete modules.",
        },
        {
            "id": "proj_approach",
            "topic": "Architecture & Implementation",
            "prompt": f"Walk me through how {title} works under the hood" + (f" using {stack}" if stack else "") + ".",
            "tip": "Explain the main flow in 3 steps: input, core logic/storage, and output.",
        },
        {
            "id": "proj_tradeoff",
            "topic": "Decisions & Trade-offs",
            "prompt": f"What key technical decision or trade-off did you make in {title}, and what alternative did you set aside?",
            "tip": f"Reference your trade-off note: {(project.get('decisions_tradeoffs') or 'Explain the constraint and alternative.')[:120]}",
        },
        {
            "id": "proj_outcome",
            "topic": "Outcome & Learning",
            "prompt": f"How did you verify {title} worked, and what is the biggest engineering lesson you took from it?",
            "tip": "Distinguish what you verified from what is not yet measured.",
        },
    ]


MAX_PDF_RESUME_BYTES = 2 * 1024 * 1024


def extract_text_from_pdf_bytes(pdf_bytes: bytes) -> str:
    """Extract plain text from a local PDF in memory (zero disk writes, zero external CDN).

    Uses pypdf when installed and falls back to a safe pure-stdlib PDF stream parser
    supporting uncompressed and FlateDecode text objects.
    """
    if not pdf_bytes or not pdf_bytes.lstrip().startswith(b"%PDF-"):
        raise ValueError("Selected file does not appear to be a valid PDF document.")
    if len(pdf_bytes) > MAX_PDF_RESUME_BYTES:
        raise ValueError("PDF file exceeds the 2 MB local resume limit.")

    try:
        import io
        from pypdf import PdfReader  # type: ignore

        reader = PdfReader(io.BytesIO(pdf_bytes))
        pages = [page.extract_text() or "" for page in reader.pages[:10]]
        text = "\n".join(p.strip() for p in pages if p.strip()).strip()
        if text:
            return text[:50_000]
    except Exception:
        pass

    import zlib

    def _unescape_pdf_str(raw: bytes) -> str:
        out = bytearray()
        idx = 0
        n = len(raw)
        while idx < n:
            b = raw[idx]
            if b == 92 and idx + 1 < n:  # backslash escape
                nxt = raw[idx + 1]
                esc_map = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12}
                out.append(esc_map.get(nxt, nxt))
                idx += 2
            else:
                out.append(b)
                idx += 1
        return out.decode("latin-1", errors="ignore")

    def _pull_text_ops(stream_bytes: bytes) -> list[str]:
        parts: list[str] = []
        for m in re.finditer(rb"\((?:\\.|[^\\()])*\)\s*Tj|\[(.*?)\]\s*TJ", stream_bytes, re.S):
            if m.group(1) is not None:
                inner = "".join(
                    _unescape_pdf_str(sub.group(1))
                    for sub in re.finditer(rb"\(((?:\\.|[^\\()])*)\)", m.group(1), re.S)
                )
                if inner.strip():
                    parts.append(inner)
            else:
                raw_lit = m.group(0)
                lit_m = re.match(rb"\(((?:\\.|[^\\()])*)\)", raw_lit, re.S)
                if lit_m:
                    s = _unescape_pdf_str(lit_m.group(1))
                    if s.strip():
                        parts.append(s)
        return parts

    extracted_chunks: list[str] = []
    for sm in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, re.S):
        raw_stream = sm.group(1)
        candidates = [raw_stream]
        try:
            candidates.insert(0, zlib.decompress(raw_stream))
        except zlib.error:
            pass
        for cand in candidates:
            if b"Tj" in cand or b"TJ" in cand:
                extracted_chunks.extend(_pull_text_ops(cand))
                break

    if not extracted_chunks:
        extracted_chunks = _pull_text_ops(pdf_bytes)

    cleaned_lines = [" ".join(chunk.split()) for chunk in extracted_chunks if chunk.strip()]
    result = "\n".join(cleaned_lines).strip()
    if len(result) < 10:
        raise ValueError("Could not extract selectable text from this PDF (it may be a scanned image). Paste your resume text below instead.")
    return result[:50_000]


def _extract_skills(text: str) -> list[str]:
    lower = (text or "").lower()
    found: list[str] = []
    for tech in KNOWN_TECH_TERMS:
        if re.search(r"(?<![a-z0-9])" + re.escape(tech) + r"(?![a-z0-9])", lower):
            found.append(tech.upper() if len(tech) <= 3 and tech != "go" else tech.title() if tech.islower() else tech)
    return found


def extract_resume_topics_and_questions(raw_text: str, *, job_description: str = "") -> dict[str, Any]:
    clean = raw_text.strip()
    lines = [line.strip(" -•*\t") for line in clean.splitlines() if line.strip()]
    lower = clean.lower()

    skills_found: list[str] = []
    for tech in KNOWN_TECH_TERMS:
        if re.search(r"(?<![a-z0-9])" + re.escape(tech) + r"(?![a-z0-9])", lower):
            skills_found.append(tech.upper() if len(tech) <= 3 and tech != "go" else tech.title() if tech.islower() else tech)

    action_re = re.compile(
        r"\b(built|developed|designed|implemented|created|led|engineered|migrated|tested|automated|reduced|improved|integrated|deployed)\b",
        re.I,
    )
    highlights = [line for line in lines if len(line) >= 20 and action_re.search(line)][:6]
    if not highlights:
        highlights = [line for line in lines if len(line) >= 18][:4]

    metric_lines = [
        line for line in lines
        if re.search(r"\b\d+(?:%|ms|s|x|k|mb|gb|\+|\s*(?:users|students|tests|endpoints|queries))\b", line, re.I)
    ][:3]

    questions: list[dict[str, Any]] = []
    if highlights:
        first_claim = highlights[0][:140]
        questions.append({
            "id": "resume_claim_1",
            "topic": "Experience deep dive",
            "prompt": f'Your resume mentions: "{first_claim}". Walk me through how you built and verified this.',
            "tip": "Break it down into goal, your exact implementation, and how you tested it.",
        })
    if len(highlights) >= 2:
        second_claim = highlights[1][:140]
        questions.append({
            "id": "resume_claim_2",
            "topic": "Technical challenge",
            "prompt": f'Looking at "{second_claim}", what was the hardest technical obstacle you ran into and how did you solve it?',
            "tip": "Explain what failed first and what evidence guided your fix.",
        })
    if skills_found:
        top_skills = ", ".join(skills_found[:4])
        questions.append({
            "id": "resume_skills",
            "topic": "Technology choices",
            "prompt": f"You list {top_skills}. Pick one and explain why it fit your project better than an alternative.",
            "tip": "Discuss one concrete strength and one limitation of the tool.",
        })
    if metric_lines:
        metric_excerpt = metric_lines[0][:140]
        questions.append({
            "id": "resume_metric",
            "topic": "Verifying outcomes",
            "prompt": f'You noted "{metric_excerpt}". How did you measure or observe that result?',
            "tip": "Be honest about how you tested it and any constraints on the measurement.",
        })
    questions.append({
        "id": "resume_reflection",
        "topic": "Reflection",
        "prompt": "Across the projects on your resume, which decision would you reconsider if you rebuilt it today?",
        "tip": "Show mature engineering judgement rather than perfection.",
    })

    jd_clean = (job_description or "").strip()
    jd_matched: list[str] = []
    jd_gaps: list[str] = []
    if jd_clean:
        jd_skills = _extract_skills(jd_clean)
        resume_set = {s.lower() for s in skills_found}
        jd_matched = [s for s in jd_skills if s.lower() in resume_set]
        jd_gaps = [s for s in jd_skills if s.lower() not in resume_set]
        if jd_gaps:
            gap_str = ", ".join(jd_gaps[:4])
            questions.insert(
                0,
                {
                    "id": "resume_jd_gap",
                    "topic": "Resume vs JD gap",
                    "prompt": f"This target role mentions {gap_str}, which do not appear on your resume yet. Which adjacent concept have you used, and how would you ramp up quickly?",
                    "tip": "Be honest about what you haven't used in production, bridge from a related fundamental, and name one concrete ramp-up step.",
                },
            )
        if jd_matched:
            match_str = ", ".join(jd_matched[:4])
            questions.insert(
                0,
                {
                    "id": "resume_jd_match",
                    "topic": "JD-aligned proof",
                    "prompt": f"Both your resume and the target JD highlight {match_str}. Share one concrete engineering decision where you used those skills.",
                    "tip": "Connect your personal implementation directly to the constraints in the job description.",
                },
            )

    return {
        "detected_skills": skills_found[:16],
        "jd_matched_skills": jd_matched[:16],
        "jd_gap_skills": jd_gaps[:16],
        "extracted_highlights": highlights,
        "metric_claims": metric_lines,
        "questions": questions[:6],
        "note": "Extracted locally using deterministic keyword and sentence matching. Review and edit questions to match your exact work.",
    }


def _build_mock_debrief(record: dict[str, Any]) -> dict[str, Any]:
    questions = json.loads(record["questions_json"])
    responses = json.loads(record["responses_json"])
    by_qid = {r["question_id"]: r for r in responses}

    question_reviews: list[dict[str, Any]] = []
    analytics_list: list[dict[str, Any]] = []
    strengths: list[str] = []
    areas_to_improve: list[str] = []

    answered_count = 0
    for q in questions:
        resp = by_qid.get(q["id"])
        answer_text = (resp.get("answer_text") or "").strip() if resp else ""
        if answer_text:
            answered_count += 1
        dur = resp.get("speaking_duration_seconds") if resp else None
        pauses = resp.get("pause_count") if resp else None
        silence = resp.get("silence_seconds") if resp else None
        analytics = analyze_transcript(
            answer_text,
            duration_seconds=dur,
            pause_count=pauses,
            silence_seconds=silence,
        )
        analytics_list.append(analytics)
        question_reviews.append({
            "question_id": q["id"],
            "topic": q.get("topic", "Interview prompt"),
            "prompt": q["prompt"],
            "answer_text": answer_text,
            "answered": bool(answer_text),
            "speaking_analytics": analytics,
        })

    delivery = summarize_session_delivery(analytics_list)

    if answered_count == len(questions) and answered_count > 0:
        strengths.append(f"Completed all {answered_count} prompts in this session.")
    elif answered_count > 0:
        areas_to_improve.append(f"Answered {answered_count} of {len(questions)} prompts; try giving even a 2-sentence answer to skipped prompts next time.")
    else:
        areas_to_improve.append("No written or spoken responses were submitted in this session.")

    if delivery["relevant_vocabulary"]:
        strengths.append("Used concrete technical/professional terms: " + ", ".join(delivery["relevant_vocabulary"][:6]) + ".")
    if delivery["average_wpm"] is not None:
        if 105 <= delivery["average_wpm"] <= 160:
            strengths.append(f"Spoke at a clear conversational pace ({delivery['average_wpm']} WPM).")
        elif delivery["average_wpm"] > 175:
            areas_to_improve.append(f"Speaking pace averaged {delivery['average_wpm']} WPM; pause for a beat after key points.")
        else:
            strengths.append(f"Kept an unhurried delivery ({delivery['average_wpm']} WPM).")

    if delivery["total_fillers"] > 0:
        areas_to_improve.append(f"Detected {delivery['total_fillers']} filler word(s) across transcripts; practise silent half-second pauses instead.")
    if delivery["long_sentence_count"] > 0:
        areas_to_improve.append(f"{delivery['long_sentence_count']} very long sentence(s) detected; break complex points into shorter spoken statements.")
    if delivery["grammar_hint_count"] > 0:
        areas_to_improve.append(f"{delivery['grammar_hint_count']} phrasing pattern(s) flagged for review in your transcript highlights.")
    if not strengths and answered_count > 0:
        strengths.append("Put real thoughts into words locally—revisit one prompt and add a concrete example or result.")

    followups = [
        {"title": "Review highlighted transcript moments", "action": "Inspect fillers, repeated words, and phrasing notes below."},
        {"title": "Save 1-2 sharper sentences to Memory", "action": "Turn strong phrasings into quick spaced-review cards."},
        {"title": "Retry one tricky prompt aloud", "action": "Focus on one improvement rather than everything at once."},
    ]

    if len(question_reviews) == 3 and question_reviews[0]["question_id"] == "fluency_432_r1":
        r1 = question_reviews[0]["speaking_analytics"]
        r3 = question_reviews[2]["speaking_analytics"]
        if r1["word_count"] > 0 and r3["word_count"] > 0:
            filler_diff = r3["filler_total"] - r1["filler_total"]
            if filler_diff < 0:
                strengths.append(f"4/3/2 Fluency Drill: filler words dropped by {abs(filler_diff)} from Round 1 to Round 3.")
            if r1["wpm"] is not None and r3["wpm"] is not None:
                strengths.append(f"4/3/2 Pace progression: Round 1 ({r1['wpm']} WPM) -> Round 3 ({r3['wpm']} WPM) on the same topic.")
    elif len(question_reviews) == 3 and question_reviews[0]["question_id"] == "precision_3x60_r1":
        r1 = question_reviews[0]["speaking_analytics"]
        r3 = question_reviews[2]["speaking_analytics"]
        if r1["word_count"] > 0 and r3["word_count"] > 0:
            hint_diff = len(r3["grammar_observations"]) - len(r1["grammar_observations"])
            if hint_diff < 0:
                strengths.append(f"3×60 Precision Polish: phrasing review hints dropped by {abs(hint_diff)} from Round 1 to Round 3.")
            elif len(r3["grammar_observations"]) == 0:
                strengths.append("3×60 Precision Polish: Round 3 finished with zero deterministic phrasing review hints.")
            if r1.get("mattr") is not None and r3.get("mattr") is not None:
                strengths.append(f"3×60 Lexical variety (MATTR): Round 1 ({r1['mattr']}) -> Round 3 ({r3['mattr']}) across constant 60s passes.")
    elif question_reviews and question_reviews[0]["question_id"] == "gd_initiate":
        combined_gd = " ".join(q["answer_text"] for q in question_reviews if q["answer_text"]).lower()
        used_entries = [m for m in GD_VARIED_ENTRY_MARKERS if m in combined_gd]
        i_think_count = len(re.findall(r"\bi\s+think\b", combined_gd))
        if used_entries:
            strengths.append("Campus GD Studio: used varied turn-entry phrases (" + ", ".join(used_entries[:4]) + ").")
        else:
            areas_to_improve.append("Campus GD Studio: try varied entry phrases ('Building on...', 'Respectfully...', 'To summarize...') instead of plain openings.")
        if i_think_count >= 3:
            areas_to_improve.append(f"Campus GD Studio: 'I think' appeared {i_think_count} times; vary your entry phrasing across interventions.")

    peer_scores_agg: dict[str, list[int]] = {}
    for resp in responses:
        pr = resp.get("peer_rubric")
        if isinstance(pr, dict):
            for k, v in pr.items():
                if isinstance(v, int) and 1 <= v <= 5:
                    peer_scores_agg.setdefault(k, []).append(v)
    peer_rubric_summary = {
        k: round(sum(vals) / len(vals), 2)
        for k, vals in peer_scores_agg.items()
    }

    return {
        "mock_id": record["id"],
        "mode": record["mode"],
        "title": record["title"],
        "status": record["status"],
        "questions_attempted": len(responses),
        "responses_completed": answered_count,
        "total_questions": len(questions),
        "time_limit_seconds": record["time_limit_seconds"],
        "elapsed_seconds": record["elapsed_seconds"],
        "delivery_summary": delivery,
        "question_reviews": question_reviews,
        "strengths": strengths,
        "areas_to_improve": areas_to_improve,
        "peer_rubric_summary": peer_rubric_summary,
        "recommended_followups": followups,
        "disclaimer": "This debrief summarizes your actual answers, timing, and deterministic transcript checks. It does not score ability or predict placement outcomes.",
    }


class ProjectPayload(BaseModel):
    title: str = Field(min_length=1, max_length=140)
    problem: str = Field(default="", max_length=2000)
    approach: str = Field(default="", max_length=2000)
    implementation: str = Field(default="", max_length=2000)
    decisions_tradeoffs: str = Field(default="", max_length=2000)
    outcome: str = Field(default="", max_length=2000)
    learning: str = Field(default="", max_length=2000)
    tech_stack: str = Field(default="", max_length=400)
    personal_role: str = Field(default="", max_length=240)
    notes: str = Field(default="", max_length=3000)
    source_kind: Literal["project", "resume"] = "project"

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Give your project a short title.")
        return cleaned


class ResumeParsePayload(BaseModel):
    resume_text: str = Field(min_length=20, max_length=50_000)
    job_description: str = Field(default="", max_length=20_000)
    title: str = Field(default="Resume Preparation", max_length=140)
    save_as_project: bool = False


class PeerRubricPayload(BaseModel):
    ownership: int = Field(default=3, ge=1, le=5)
    clarity: int = Field(default=3, ge=1, le=5)
    tradeoffs: int = Field(default=3, ge=1, le=5)
    verification: int = Field(default=3, ge=1, le=5)
    conciseness: int = Field(default=3, ge=1, le=5)


class MockStartPayload(BaseModel):
    mode: Literal[
        "timed_mock", "warmup", "project_studio", "resume_prep",
        "fluency_432", "precision_3x60",
        "gd_studio", "dsa_think_aloud", "system_design", "btech_viva", "interleaved_drill", "honesty_drill",
    ] = "timed_mock"
    persona: Literal["standard", "friendly_hr", "skeptical_senior", "impatient_panelist"] = "standard"
    focus: Literal[
        "mixed", "project", "hr", "technical", "workplace",
        "backend_systems", "frontend_ui", "data_ml", "core_engineering",
    ] = "mixed"
    question_count: int = Field(default=5, ge=2, le=6)
    time_limit_seconds: int | None = Field(default=600, ge=60, le=3600)
    project_id: str | None = Field(default=None, max_length=120)
    custom_questions: list[dict[str, Any]] | None = None
    title: str | None = Field(default=None, max_length=160)
    fluency_prompt: str | None = Field(default=None, max_length=400)
    gd_topic_id: str | None = Field(default=None, max_length=80)
    dsa_problem_id: str | None = Field(default=None, max_length=80)
    system_design_id: str | None = Field(default=None, max_length=80)


class MockResponsePayload(BaseModel):
    question_id: str = Field(min_length=1, max_length=120)
    answer_text: str = Field(default="", max_length=6000)
    elapsed_seconds: int = Field(default=0, ge=0, le=7200)
    speaking_duration_seconds: float | None = Field(default=None, ge=0, le=3600)
    pause_count: int | None = Field(default=None, ge=0, le=500)
    silence_seconds: float | None = Field(default=None, ge=0, le=3600)
    peer_rubric: PeerRubricPayload | None = None


class MockFinishPayload(BaseModel):
    elapsed_seconds: int = Field(default=0, ge=0, le=7200)


def _project_from_row(row: Any) -> dict[str, Any]:
    item = dict(row)
    item["generated_questions"] = json.loads(item.pop("generated_questions_json") or "[]")
    return item


def _mock_view(row: Any) -> dict[str, Any]:
    item = dict(row)
    questions = json.loads(item.pop("questions_json") or "[]")
    responses = json.loads(item.pop("responses_json") or "[]")
    answered_ids = {r["question_id"] for r in responses}
    current = next((q for q in questions if q["id"] not in answered_ids), None)
    return {
        **item,
        "questions": questions,
        "responses": responses,
        "question_count": len(questions),
        "answered_count": len(responses),
        "current_question": current,
    }


def _queue_low_signal_mock_mistakes(conn: sqlite3.Connection, row_dict: dict[str, Any]) -> int:
    qs = {q["id"]: q for q in json.loads(row_dict.get("questions_json") or "[]") if isinstance(q, dict) and q.get("id")}
    queued = 0
    for resp in json.loads(row_dict.get("responses_json") or "[]"):
        ans = str(resp.get("answer_text") or "").strip()
        wc = len(re.findall(r"[a-z0-9]+(?:'[a-z]+)?", ans.lower()))
        has_own = bool(re.search(r"\b(i\s+built|i\s+designed|i\s+implemented|i\s+tested|i\s+led|my\s+role|i\s+chose|i\s+would)\b", ans, re.I))
        has_reason = bool(re.search(r"\b(because|trade[- ]?off|for example|verified|tested|result)\b", ans, re.I))
        if wc >= 25 and has_own and has_reason:
            continue
        q = qs.get(resp.get("question_id"), {})
        q_prompt = str(q.get("prompt") or q.get("topic") or "Timed mock prompt").strip()
        tip = str(q.get("tip") or "Anchor with personal 'I' ownership, one concrete example, and a verified result.").strip()
        if record_mistake_card(
            conn,
            item_type="correction",
            front=f"[Mock Fix] {q_prompt}",
            back=f"Why flagged: {'brief turn (' + str(wc) + ' words)' if wc < 25 else 'missing ownership/trade-off cue'}. Next rep: {tip}",
            source_subtype="mock",
            source_id=f"{row_dict['id']}:{resp.get('question_id', '')}",
            source_title=str(row_dict.get("title") or "Timed Mock"),
            source_excerpt=ans,
        ):
            queued += 1
    return queued


def create_career_prep_router(db_path: Path) -> APIRouter:
    router = APIRouter(prefix="/api/career", tags=["career-prep"])

    @router.get("/projects")
    def list_projects() -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute("SELECT * FROM learner_projects ORDER BY updated_at DESC LIMIT 50").fetchall()
        return {"projects": [_project_from_row(r) for r in rows]}

    @router.post("/projects", status_code=201)
    def create_project(payload: ProjectPayload) -> dict[str, Any]:
        pid = str(uuid4())
        now = _now()
        data = payload.model_dump()
        questions = build_project_questions(data)
        with connect_database(Path(db_path)) as conn:
            conn.execute(
                """
                INSERT INTO learner_projects
                    (id, title, problem, approach, implementation, decisions_tradeoffs, outcome,
                     learning, tech_stack, personal_role, notes, source_kind, generated_questions_json,
                     created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pid, data["title"], data["problem"].strip(), data["approach"].strip(),
                    data["implementation"].strip(), data["decisions_tradeoffs"].strip(),
                    data["outcome"].strip(), data["learning"].strip(), data["tech_stack"].strip(),
                    data["personal_role"].strip(), data["notes"].strip(), data["source_kind"],
                    json.dumps(questions, ensure_ascii=False), now, now,
                ),
            )
            row = conn.execute("SELECT * FROM learner_projects WHERE id = ?", (pid,)).fetchone()
        return {"project": _project_from_row(row)}

    @router.put("/projects/{project_id}")
    def update_project(project_id: str, payload: ProjectPayload) -> dict[str, Any]:
        now = _now()
        data = payload.model_dump()
        questions = build_project_questions(data)
        with connect_database(Path(db_path)) as conn:
            existing = conn.execute("SELECT id FROM learner_projects WHERE id = ?", (project_id,)).fetchone()
            if existing is None:
                raise HTTPException(status_code=404, detail="Saved project not found.")
            conn.execute(
                """
                UPDATE learner_projects
                SET title=?, problem=?, approach=?, implementation=?, decisions_tradeoffs=?,
                    outcome=?, learning=?, tech_stack=?, personal_role=?, notes=?,
                    generated_questions_json=?, updated_at=?
                WHERE id=?
                """,
                (
                    data["title"], data["problem"].strip(), data["approach"].strip(),
                    data["implementation"].strip(), data["decisions_tradeoffs"].strip(),
                    data["outcome"].strip(), data["learning"].strip(), data["tech_stack"].strip(),
                    data["personal_role"].strip(), data["notes"].strip(),
                    json.dumps(questions, ensure_ascii=False), now, project_id,
                ),
            )
            row = conn.execute("SELECT * FROM learner_projects WHERE id = ?", (project_id,)).fetchone()
        return {"project": _project_from_row(row)}

    @router.delete("/projects/{project_id}", status_code=204)
    def delete_project(project_id: str) -> None:
        with connect_database(Path(db_path)) as conn:
            cur = conn.execute("DELETE FROM learner_projects WHERE id = ?", (project_id,))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Saved project not found.")
        return None

    @router.post("/resume/extract-pdf")
    async def extract_resume_pdf(request: Request) -> dict[str, Any]:
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_PDF_RESUME_BYTES:
                raise HTTPException(status_code=413, detail="PDF resume exceeds the 2 MB local limit.")
            body.extend(chunk)
        try:
            text = extract_text_from_pdf_bytes(bytes(body))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "text": text,
            "character_count": len(text),
            "stored_file": False,
            "note": "Extracted locally in memory. Raw PDF bytes are never written to disk.",
        }

    @router.post("/resume/parse")
    def parse_resume(payload: ResumeParsePayload) -> dict[str, Any]:
        extracted = extract_resume_topics_and_questions(
            payload.resume_text,
            job_description=payload.job_description,
        )
        saved_project = None
        if payload.save_as_project:
            pid = str(uuid4())
            now = _now()
            title = payload.title.strip() or "Resume Preparation"
            with connect_database(Path(db_path)) as conn:
                conn.execute(
                    """
                    INSERT INTO learner_projects
                        (id, title, problem, approach, implementation, decisions_tradeoffs, outcome,
                         learning, tech_stack, personal_role, notes, source_kind, generated_questions_json,
                         created_at, updated_at)
                    VALUES (?, ?, '', '', '', '', '', '', ?, '', ?, 'resume', ?, ?, ?)
                    """,
                    (
                        pid, title, ", ".join(extracted["detected_skills"]),
                        payload.resume_text[:3000],
                        json.dumps(extracted["questions"], ensure_ascii=False), now, now,
                    ),
                )
                row = conn.execute("SELECT * FROM learner_projects WHERE id = ?", (pid,)).fetchone()
                saved_project = _project_from_row(row)
        return {**extracted, "saved_project": saved_project}

    @router.get("/studios-catalog")
    def get_studios_catalog() -> dict[str, Any]:
        return {
            "gd_topics": [{"id": t["id"], "title": t["title"]} for t in GD_TOPICS],
            "dsa_problems": [{"id": p["id"], "title": p["title"]} for p in DSA_PROBLEMS],
            "system_design_prompts": [{"id": s["id"], "title": s["title"]} for s in SYSTEM_DESIGN_PROMPTS],
        }

    @router.get("/shadowing-passages")
    def get_shadowing_passages() -> dict[str, Any]:
        return {
            "passages": list(SHADOWING_PASSAGES),
            "hamada_rules": [
                "1. Check meaning before shadowing.",
                "2. Start with Parallel Reading (script visible), then hide the script for Prosody Shadowing.",
                "3. Cap repetitions at 5–6 passes per passage in 10–15 minute bursts.",
                "4. Try 1.5x speed contrast before returning to 1.0x so normal pace feels relaxed.",
                "5. Always finish with the spontaneous speaking transfer prompt.",
            ],
        }

    @router.get("/mocks")
    def list_mocks() -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute("SELECT * FROM mock_interviews ORDER BY created_at DESC LIMIT 50").fetchall()
        return {"mocks": [_mock_view(r) for r in rows]}

    @router.post("/mocks", status_code=201)
    def start_mock(payload: MockStartPayload) -> dict[str, Any]:
        mid = str(uuid4())
        now = _now()
        questions: list[dict[str, Any]] = []
        title = (payload.title or "").strip()
        time_limit = payload.time_limit_seconds

        persisted_mode = (
            "warmup" if payload.mode in {"fluency_432", "precision_3x60"}
            else "timed_mock" if payload.mode in {"gd_studio", "dsa_think_aloud", "system_design", "btech_viva", "interleaved_drill", "honesty_drill"}
            else payload.mode
        )
        if payload.mode == "fluency_432":
            questions = build_fluency_432_rounds(payload.fluency_prompt)
            title = title or "4/3/2 Oral Fluency Drill (90s -> 60s -> 45s)"
            time_limit = payload.time_limit_seconds or 240
        elif payload.mode == "precision_3x60":
            questions = build_precision_3x60_rounds(payload.fluency_prompt)
            title = title or "3×60 Precision Polish Drill (60s -> 60s -> 60s)"
            time_limit = payload.time_limit_seconds or 240
        elif payload.mode == "gd_studio":
            gd_title, questions = build_gd_studio_rounds(payload.gd_topic_id)
            title = title or gd_title
            time_limit = payload.time_limit_seconds or 300
        elif payload.mode == "dsa_think_aloud":
            dsa_title, questions = build_dsa_think_aloud_rounds(payload.dsa_problem_id)
            title = title or dsa_title
            time_limit = payload.time_limit_seconds or 480
        elif payload.mode == "system_design":
            sd_title, questions = build_system_design_rounds(payload.system_design_id)
            title = title or sd_title
            time_limit = payload.time_limit_seconds or 600
        elif payload.mode == "interleaved_drill":
            questions = build_interleaved_placement_rounds()
            title = title or "Interleaved Placement Drill (HR · Tech · Clarify · Project · Workplace)"
            time_limit = payload.time_limit_seconds or 360
        elif payload.mode == "btech_viva":
            questions = build_btech_viva_rounds()
            title = title or "B.Tech TDP Viva & External Examiner Defense"
            time_limit = payload.time_limit_seconds or 480
        elif payload.mode == "honesty_drill":
            questions = build_honesty_drill_rounds()
            title = title or "Structured Honesty ('I Don't Know') Drill"
            time_limit = payload.time_limit_seconds or 300
        elif payload.mode == "warmup":
            questions = list(WARMUP_QUESTIONS)
            title = title or "5-Minute Interview Warm-up"
            time_limit = payload.time_limit_seconds or 300
        elif payload.mode == "project_studio" and payload.project_id:
            with connect_database(Path(db_path)) as conn:
                prow = conn.execute("SELECT * FROM learner_projects WHERE id = ?", (payload.project_id,)).fetchone()
            if prow is None:
                raise HTTPException(status_code=404, detail="Selected project was not found.")
            proj = _project_from_row(prow)
            questions = proj["generated_questions"] or build_project_questions(proj)
            title = title or f"Project Practice · {proj['title']}"
        elif payload.custom_questions:
            for idx, q in enumerate(payload.custom_questions[:6], start=1):
                prompt_text = str(q.get("prompt", "")).strip()
                if prompt_text:
                    questions.append({
                        "id": str(q.get("id") or f"custom_{idx}")[:60],
                        "topic": str(q.get("topic") or "Preparation topic")[:80],
                        "prompt": prompt_text[:500],
                        "tip": str(q.get("tip") or "Give a clear, structured answer with one specific example.")[:240],
                    })
            title = title or "Resume Preparation Session"
        else:
            if payload.focus == "mixed":
                pool = [
                    MOCK_QUESTION_BANK["hr"][0],
                    MOCK_QUESTION_BANK["project"][0],
                    MOCK_QUESTION_BANK["project"][1],
                    MOCK_QUESTION_BANK["technical"][0],
                    MOCK_QUESTION_BANK["hr"][1],
                    MOCK_QUESTION_BANK["technical"][2],
                ]
            else:
                pool = MOCK_QUESTION_BANK.get(payload.focus, MOCK_QUESTION_BANK["project"])
            questions = pool[: payload.question_count]
            focus_labels = {
                "mixed": "Mixed Placement",
                "project": "Project Deep Dive",
                "hr": "HR & Behavioural",
                "technical": "Technical Fundamentals",
                "workplace": "Workplace Engineering",
                "backend_systems": "Backend & Systems Pack",
                "frontend_ui": "Frontend & UI Pack",
                "data_ml": "Data & ML Pack",
                "core_engineering": "Core Engineering (ECE/EEE/Mech)",
            }
            title = title or f"Timed Mock · {focus_labels[payload.focus]}"

        if not questions:
            raise HTTPException(status_code=400, detail="At least one question is required to start a session.")

        persona_cfg = PERSONA_PROFILES.get(payload.persona, PERSONA_PROFILES["standard"])
        framed_questions: list[dict[str, Any]] = []
        for q in questions:
            q_copy = dict(q)
            q_copy["persona"] = payload.persona
            q_copy["persona_label"] = persona_cfg["label"]
            q_copy["cutoff_seconds"] = persona_cfg["cutoff_seconds"]
            if persona_cfg["prompt_prefix"] and not str(q_copy.get("prompt", "")).startswith(persona_cfg["prompt_prefix"]):
                q_copy["prompt"] = persona_cfg["prompt_prefix"] + str(q_copy.get("prompt", ""))
            if persona_cfg["tip_prefix"]:
                q_copy["tip"] = persona_cfg["tip_prefix"] + str(q_copy.get("tip", ""))
            framed_questions.append(q_copy)
        questions = framed_questions
        if payload.persona != "standard" and persona_cfg["label"] not in title:
            title = f"{title} · {persona_cfg['label']}"

        with connect_database(Path(db_path)) as conn:
            conn.execute(
                """
                INSERT INTO mock_interviews
                    (id, mode, title, time_limit_seconds, elapsed_seconds, status,
                     questions_json, responses_json, project_id, created_at, completed_at)
                VALUES (?, ?, ?, ?, 0, 'in_progress', ?, '[]', ?, ?, NULL)
                """,
                (mid, persisted_mode, title[:160], time_limit, json.dumps(questions, ensure_ascii=False), payload.project_id, now),
            )
            row = conn.execute("SELECT * FROM mock_interviews WHERE id = ?", (mid,)).fetchone()
        return {"mock": _mock_view(row)}

    @router.post("/mocks/{mock_id}/respond")
    def submit_mock_response(mock_id: str, payload: MockResponsePayload) -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            row = conn.execute("SELECT * FROM mock_interviews WHERE id = ?", (mock_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Mock interview session not found.")
            if row["status"] != "in_progress":
                raise HTTPException(status_code=409, detail="This mock interview is already finished.")
            questions = json.loads(row["questions_json"])
            responses = json.loads(row["responses_json"])
            valid_ids = {q["id"] for q in questions}
            if payload.question_id not in valid_ids:
                raise HTTPException(status_code=400, detail="Question does not belong to this mock interview.")
            responses = [r for r in responses if r["question_id"] != payload.question_id]
            responses.append({
                "question_id": payload.question_id,
                "answer_text": payload.answer_text.strip(),
                "speaking_duration_seconds": payload.speaking_duration_seconds,
                "pause_count": payload.pause_count,
                "silence_seconds": payload.silence_seconds,
                "peer_rubric": payload.peer_rubric.model_dump() if payload.peer_rubric else None,
                "submitted_at": _now(),
            })
            elapsed = max(int(row["elapsed_seconds"]), int(payload.elapsed_seconds))
            is_done = len(responses) >= len(questions)
            status_val = "completed" if is_done else "in_progress"
            completed_at = _now() if is_done else None
            conn.execute(
                "UPDATE mock_interviews SET responses_json=?, elapsed_seconds=?, status=?, completed_at=? WHERE id=?",
                (json.dumps(responses, ensure_ascii=False), elapsed, status_val, completed_at, mock_id),
            )
            updated = conn.execute("SELECT * FROM mock_interviews WHERE id = ?", (mock_id,)).fetchone()
            mistake_queued = _queue_low_signal_mock_mistakes(conn, dict(updated)) if updated["status"] == "completed" else 0
        result: dict[str, Any] = {"mock": _mock_view(updated)}
        if updated["status"] == "completed":
            result["debrief"] = _build_mock_debrief(dict(updated))
            result["mistake_cards_queued"] = mistake_queued
        return result

    @router.post("/mocks/{mock_id}/finish")
    def finish_mock(mock_id: str, payload: MockFinishPayload) -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            row = conn.execute("SELECT * FROM mock_interviews WHERE id = ?", (mock_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Mock interview session not found.")
            elapsed = max(int(row["elapsed_seconds"]), int(payload.elapsed_seconds))
            conn.execute(
                "UPDATE mock_interviews SET status='completed', elapsed_seconds=?, completed_at=COALESCE(completed_at, ?) WHERE id=?",
                (elapsed, _now(), mock_id),
            )
            updated = conn.execute("SELECT * FROM mock_interviews WHERE id = ?", (mock_id,)).fetchone()
            mistake_queued = _queue_low_signal_mock_mistakes(conn, dict(updated))
        return {"mock": _mock_view(updated), "debrief": _build_mock_debrief(dict(updated)), "mistake_cards_queued": mistake_queued}

    @router.get("/mocks/{mock_id}/debrief")
    def get_mock_debrief(mock_id: str) -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            row = conn.execute("SELECT * FROM mock_interviews WHERE id = ?", (mock_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Mock interview session not found.")
        return {"debrief": _build_mock_debrief(dict(row))}

    @router.get("/mocks/{mock_id}/mentor-packet")
    def get_anonymized_mentor_packet(mock_id: str) -> dict[str, Any]:
        """Generate a PII-stripped Markdown review packet for college T&P mentors."""
        with connect_database(Path(db_path)) as conn:
            row = conn.execute("SELECT * FROM mock_interviews WHERE id = ?", (mock_id,)).fetchone()
            profile = conn.execute("SELECT display_name FROM learner_profile WHERE id = 1").fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Mock interview session not found.")
        learner_name = str(profile["display_name"]) if (profile and profile["display_name"]) else None
        debrief = _build_mock_debrief(dict(row))

        def _scrub(text: str) -> str:
            return redact_pii(text, learner_name=learner_name)["redacted_text"]

        clean_title = _scrub(debrief["title"])
        d = debrief["delivery_summary"]
        lines = [
            f"# Anonymized Mentor Review Packet — {clean_title}",
            "",
            "- **Privacy**: Generated locally on-device. Learner name, email, phone, URLs, and roll/ERP numbers were automatically redacted.",
            f"- **Completed responses**: {debrief['responses_completed']} / {debrief['total_questions']}",
            f"- **Delivery snapshot**: {d['total_words']} words · {d['average_wpm'] if d['average_wpm'] is not None else 'Typed'} WPM · {d['total_fillers']} filler(s) · MATTR {d.get('average_mattr') if d.get('average_mattr') is not None else 'n/a'}",
            "",
            "## Observed Strengths",
        ]
        for s in debrief["strengths"]:
            lines.append(f"- {_scrub(s)}")
        lines.append("")
        lines.append("## Areas to Improve")
        for a in debrief["areas_to_improve"] or ["None flagged."]:
            lines.append(f"- {_scrub(a)}")
        if debrief.get("peer_rubric_summary"):
            lines.append("")
            lines.append("## Two-Student Peer Rubric Averages (1–5)")
            for k, v in debrief["peer_rubric_summary"].items():
                lines.append(f"- **{k.title()}**: {v} / 5")
        lines.append("")
        lines.append("## Anonymized Transcript Excerpts")
        for idx, q in enumerate(debrief["question_reviews"], start=1):
            lines.append(f"### {idx}. {_scrub(q['topic'])} — {_scrub(q['prompt'])}")
            lines.append(_scrub(q["answer_text"]) if q["answer_text"] else "_No response submitted._")
            lines.append("")

        markdown = "\n".join(lines).strip() + "\n"
        return {
            "mock_id": mock_id,
            "anonymized": True,
            "filename": f"prepped-mentor-packet-{mock_id[:8]}.md",
            "markdown": markdown,
        }

    @router.delete("/mocks/{mock_id}", status_code=204)
    def delete_mock(mock_id: str) -> None:
        with connect_database(Path(db_path)) as conn:
            cur = conn.execute("DELETE FROM mock_interviews WHERE id = ?", (mock_id,))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Mock interview session not found.")
        return None

    return router
