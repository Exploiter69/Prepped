"""Automated Voice Screening Simulator (Versant / SHL / HirePro / AMCAT format).

Implements a local-first, 5-part timed spoken screening simulator:
  Part A: Read Aloud (pacing, clarity, word fidelity)
  Part B: Repeat Sentence (working memory, chunking, verb accuracy)
  Part C: Short Answer (rapid 1-3 word comprehension without filler padding)
  Part D: Story Retell (30s Who -> Problem -> Action -> Outcome recall + tense)
  Part E: 40-Second Opinion (stance, reason + example, contrast, crisp close)

Honest pedagogy boundary: reports observable speech/text diagnostics only—never
claims to be an official Pearson Versant, SHL, AMCAT, or HirePro score.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from prepped.database import connect_database
from prepped.diagnostic_mistakes import record_mistake_card

PART_META: dict[str, dict[str, Any]] = {
    "read_aloud": {
        "code": "A",
        "label": "Part A · Read Aloud",
        "short_label": "Read Aloud",
        "goal": "Read steadily at 125–160 WPM with clean pauses at punctuation and full word endings.",
    },
    "repeat_sentence": {
        "code": "B",
        "label": "Part B · Repeat Sentence",
        "short_label": "Repeat Sentence",
        "goal": "Listen once, hold the sentence in 3 meaning chunks, and repeat smoothly without restarting.",
    },
    "short_answer": {
        "code": "C",
        "label": "Part C · Short Answer",
        "short_label": "Short Answer",
        "goal": "Respond in 1–4 direct words immediately—avoid long filler lead-ins.",
    },
    "story_retell": {
        "code": "D",
        "label": "Part D · Story Retell",
        "short_label": "Story Retell",
        "goal": "Retell Who -> Problem -> Action -> Outcome in 30s using consistent past tense.",
    },
    "open_opinion": {
        "code": "E",
        "label": "Part E · 40s Open Opinion",
        "short_label": "40s Opinion",
        "goal": "Deliver Stance -> Reason + Example -> Contrast/Second point -> Crisp 1-line close inside 40s.",
    },
}

FILLER_RE = re.compile(
    r"\b(um+|uh+|erm+|basically|actually|literally|like|you know|sort of|kind of)\b",
    re.I,
)
STANCE_RE = re.compile(
    r"\b(i think|i believe|in my view|i agree|i disagree|i prefer|overall|definitely|strongly|better|important)\b",
    re.I,
)
REASON_RE = re.compile(
    r"\b(first|because|since|for example|for instance|such as|reason|helps|allows|improves|speeds)\b",
    re.I,
)
CONTRAST_RE = re.compile(
    r"\b(second|however|on the other hand|while|although|also|additionally|trade[- ]?off|balance|whereas)\b",
    re.I,
)
CLOSE_RE = re.compile(
    r"\b(overall|therefore|in summary|to sum up|so|that is why|that's why|ultimately|in conclusion)\b",
    re.I,
)
PAST_VERB_RE = re.compile(
    r"\b(was|were|had|did|went|took|made|found|fixed|called|missed|sent|decided|realized|realised|finished|worked|checked|asked|helped|solved|ran|built|noticed|returned|agreed|saved|updated|forgot|left|arrived|told|gave|tried|kept)\b|\b[a-z]{3,}ed\b",
    re.I,
)

SCREENING_FORMS: tuple[dict[str, Any], ...] = (
    {
        "id": "versant-classic",
        "title": "Versant / Pearson Full 15-Min Simulation",
        "provider_style": "Versant / Pearson",
        "estimated_minutes": 15,
        "total_time_limit_sec": 900,
        "description": "Full 5-part automated Round-1 campus voice screen: 4 Read Aloud, 4 Repeat Sentence, 5 Short Answer, 2 Story Retell, and 2 40s Opinion prompts.",
        "items": [
            # Part A: Read Aloud (4)
            {
                "id": "vc-ra-1",
                "part": "read_aloud",
                "time_limit_sec": 20,
                "audio_first": False,
                "prompt": "Before deploying the release patch, the backend team ran every regression test and archived the latency logs.",
                "display_hint": "Pause briefly after 'patch,' and articulate final -ed endings ('ran', 'archived').",
                "expected_text": "Before deploying the release patch, the backend team ran every regression test and archived the latency logs.",
            },
            {
                "id": "vc-ra-2",
                "part": "read_aloud",
                "time_limit_sec": 20,
                "audio_first": False,
                "prompt": "Although the evening express train was delayed by twenty minutes, every candidate reached the placement hall before the briefing started.",
                "display_hint": "Keep steady 135–150 WPM cadence across both clauses without rushing the ending.",
                "expected_text": "Although the evening express train was delayed by twenty minutes, every candidate reached the placement hall before the briefing started.",
            },
            {
                "id": "vc-ra-3",
                "part": "read_aloud",
                "time_limit_sec": 20,
                "audio_first": False,
                "prompt": "Clear documentation saves new engineers hours of guesswork whenever an urgent production incident occurs at midnight.",
                "display_hint": "Stress 'Clear documentation' and 'hours of guesswork'; keep /v/ vs /w/ crisp in 'saves' and 'whenever'.",
                "expected_text": "Clear documentation saves new engineers hours of guesswork whenever an urgent production incident occurs at midnight.",
            },
            {
                "id": "vc-ra-4",
                "part": "read_aloud",
                "time_limit_sec": 20,
                "audio_first": False,
                "prompt": "We didn't just fix the visible error message; we isolated the database lock and prevented the failure from returning.",
                "display_hint": "Use slight vocal contrast on 'fix' vs 'isolated' and 'prevented'.",
                "expected_text": "We didn't just fix the visible error message; we isolated the database lock and prevented the failure from returning.",
            },
            # Part B: Repeat Sentence (4)
            {
                "id": "vc-rs-1",
                "part": "repeat_sentence",
                "time_limit_sec": 15,
                "audio_first": True,
                "prompt": "The weekly architecture review has been moved to Thursday afternoon.",
                "display_hint": "Listen once and repeat verbatim in 3 chunks.",
                "expected_text": "The weekly architecture review has been moved to Thursday afternoon.",
            },
            {
                "id": "vc-rs-2",
                "part": "repeat_sentence",
                "time_limit_sec": 15,
                "audio_first": True,
                "prompt": "Please upload your updated resume before five o'clock this evening.",
                "display_hint": "Anchor the verb ('upload') and deadline ('five o'clock this evening').",
                "expected_text": "Please upload your updated resume before five o'clock this evening.",
            },
            {
                "id": "vc-rs-3",
                "part": "repeat_sentence",
                "time_limit_sec": 15,
                "audio_first": True,
                "prompt": "If the staging server slows down, check the memory usage first.",
                "display_hint": "Hold the cause-and-action pair cleanly without hesitating mid-sentence.",
                "expected_text": "If the staging server slows down, check the memory usage first.",
            },
            {
                "id": "vc-rs-4",
                "part": "repeat_sentence",
                "time_limit_sec": 15,
                "audio_first": True,
                "prompt": "Both mentors agreed that automated tests cut our debugging time in half.",
                "display_hint": "Focus on verb tense ('agreed', 'cut') and crisp ending ('in half').",
                "expected_text": "Both mentors agreed that automated tests cut our debugging time in half.",
            },
            # Part C: Short Answer (5)
            {
                "id": "vc-sa-1",
                "part": "short_answer",
                "time_limit_sec": 10,
                "audio_first": True,
                "prompt": "Would you normally buy fresh bread at a bakery or at a pharmacy?",
                "display_hint": "Answer directly in 1–3 words.",
                "expected_answers": ["bakery", "a bakery", "at a bakery"],
            },
            {
                "id": "vc-sa-2",
                "part": "short_answer",
                "time_limit_sec": 10,
                "audio_first": True,
                "prompt": "What is the opposite of temporary?",
                "display_hint": "Answer in a single crisp word.",
                "expected_answers": ["permanent", "lasting", "forever"],
            },
            {
                "id": "vc-sa-3",
                "part": "short_answer",
                "time_limit_sec": 10,
                "audio_first": True,
                "prompt": "If a standup meeting starts at ten fifteen and lasts fifteen minutes, what time does it end?",
                "display_hint": "State the time directly.",
                "expected_answers": ["10:30", "ten thirty", "10 30", "half past ten"],
            },
            {
                "id": "vc-sa-4",
                "part": "short_answer",
                "time_limit_sec": 10,
                "audio_first": True,
                "prompt": "Which device do you use to measure temperature: a compass or a thermometer?",
                "display_hint": "Name the exact device directly.",
                "expected_answers": ["thermometer", "a thermometer"],
            },
            {
                "id": "vc-sa-5",
                "part": "short_answer",
                "time_limit_sec": 10,
                "audio_first": True,
                "prompt": "When a computer file is removed by mistake, do you restore it or encrypt it?",
                "display_hint": "Answer directly in 1–2 words.",
                "expected_answers": ["restore", "restore it"],
            },
            # Part D: Story Retell (2)
            {
                "id": "vc-sr-1",
                "part": "story_retell",
                "time_limit_sec": 30,
                "audio_first": True,
                "prompt": (
                    "Riya had a campus interview at nine in the morning, but heavy rain blocked the main road outside her hostel. "
                    "Instead of panicking, she called the placement coordinator to inform them of a ten-minute delay and walked through the shorter library lane with an umbrella. "
                    "She reached the waiting room calm and prepared, and the panel appreciated her proactive communication."
                ),
                "display_hint": "Retell in 30s: Who (Riya) -> Problem (rain blocked road) -> Action (called coordinator + took shortcut) -> Outcome (arrived calm, panel appreciated).",
                "story_beats": [
                    {"label": "Character & event", "keywords": ["riya", "interview", "campus", "morning"]},
                    {"label": "Problem", "keywords": ["rain", "blocked", "road", "hostel", "delay"]},
                    {"label": "Action", "keywords": ["called", "coordinator", "inform", "walked", "library", "lane", "shortcut", "umbrella"]},
                    {"label": "Outcome", "keywords": ["reached", "arrived", "calm", "prepared", "panel", "appreciated", "communication"]},
                ],
            },
            {
                "id": "vc-sr-2",
                "part": "story_retell",
                "time_limit_sec": 30,
                "audio_first": True,
                "prompt": (
                    "Ankit noticed that his team's demo website crashed whenever ten students opened the dashboard at the same time. "
                    "He checked the server logs, discovered an unindexed database query running inside a loop, and replaced it with a single indexed lookup. "
                    "Before the final presentation, he tested the fix with twenty simulated users and the page loaded in under one second."
                ),
                "display_hint": "Retell in 30s: Who (Ankit) -> Problem (demo crashed with 10 users) -> Action (checked logs + fixed unindexed query) -> Outcome (tested with 20 users, under 1s).",
                "story_beats": [
                    {"label": "Character & context", "keywords": ["ankit", "team", "demo", "website", "dashboard"]},
                    {"label": "Problem", "keywords": ["crashed", "crash", "ten", "10", "students", "same time", "slow"]},
                    {"label": "Action", "keywords": ["logs", "unindexed", "query", "loop", "indexed", "index", "replaced", "single"]},
                    {"label": "Outcome", "keywords": ["tested", "twenty", "20", "users", "second", "fast", "presentation"]},
                ],
            },
            # Part E: 40s Open Opinion (2)
            {
                "id": "vc-op-1",
                "part": "open_opinion",
                "time_limit_sec": 40,
                "audio_first": False,
                "prompt": "Should remote work be the default for entry-level software engineers, or is hybrid/in-office better during the first year? Give clear reasons.",
                "display_hint": "40s frame: Stance (5s) -> Reason 1 + example (15s) -> Contrast/Reason 2 (12s) -> Crisp close (8s).",
                "min_words": 45,
            },
            {
                "id": "vc-op-2",
                "part": "open_opinion",
                "time_limit_sec": 40,
                "audio_first": False,
                "prompt": "Do you think university computer science exams should focus more on practical open-book projects than closed-book theory tests? Explain why.",
                "display_hint": "Take a clear side, support it with one concrete learning benefit, acknowledge one trade-off, and land a clean closing sentence.",
                "min_words": 45,
            },
        ],
    },
    {
        "id": "shl-amcat-sprint",
        "title": "SHL / AMCAT Campus Voice Screen (15-Min)",
        "provider_style": "SHL / AMCAT",
        "estimated_minutes": 15,
        "total_time_limit_sec": 900,
        "description": "Alternate 17-prompt set modeled on Indian campus automated English rounds (Accenture, Capgemini, Cognizant, Deloitte) with zero prompt overlap.",
        "items": [
            # Part A: Read Aloud (4)
            {
                "id": "shl-ra-1",
                "part": "read_aloud",
                "time_limit_sec": 20,
                "audio_first": False,
                "prompt": "During the quarterly audit, every service team verified its backup recovery script and documented the exact restore duration.",
                "display_hint": "Keep steady breath after 'audit,' and pronounce 'verified', 'documented', and 'duration' cleanly.",
                "expected_text": "During the quarterly audit, every service team verified its backup recovery script and documented the exact restore duration.",
            },
            {
                "id": "shl-ra-2",
                "part": "read_aloud",
                "time_limit_sec": 20,
                "audio_first": False,
                "prompt": "Students who rehearse technical explanations aloud usually notice unclear transitions much faster than those who only read silently.",
                "display_hint": "Stress 'aloud' vs 'silently' to keep natural vocal contour.",
                "expected_text": "Students who rehearse technical explanations aloud usually notice unclear transitions much faster than those who only read silently.",
            },
            {
                "id": "shl-ra-3",
                "part": "read_aloud",
                "time_limit_sec": 20,
                "audio_first": False,
                "prompt": "Whenever a shared lab computer loses internet access, the local application continues running smoothly and saves progress on disk.",
                "display_hint": "Watch crisp /w/ vs /v/ in 'Whenever' and 'saves'.",
                "expected_text": "Whenever a shared lab computer loses internet access, the local application continues running smoothly and saves progress on disk.",
            },
            {
                "id": "shl-ra-4",
                "part": "read_aloud",
                "time_limit_sec": 20,
                "audio_first": False,
                "prompt": "Instead of promising an impossible deadline, the engineer proposed shipping the core module first and scheduling optional charts for Tuesday.",
                "display_hint": "Pause cleanly at 'deadline,' and keep steady tempo to the final word.",
                "expected_text": "Instead of promising an impossible deadline, the engineer proposed shipping the core module first and scheduling optional charts for Tuesday.",
            },
            # Part B: Repeat Sentence (4)
            {
                "id": "shl-rs-1",
                "part": "repeat_sentence",
                "time_limit_sec": 15,
                "audio_first": True,
                "prompt": "The customer support briefing starts promptly at nine thirty tomorrow morning.",
                "display_hint": "Chunk into 3 units and repeat in one steady breath.",
                "expected_text": "The customer support briefing starts promptly at nine thirty tomorrow morning.",
            },
            {
                "id": "shl-rs-2",
                "part": "repeat_sentence",
                "time_limit_sec": 15,
                "audio_first": True,
                "prompt": "Remember to close unused background tabs before joining the voice assessment.",
                "display_hint": "Keep both verbs ('close', 'joining') crisp.",
                "expected_text": "Remember to close unused background tabs before joining the voice assessment.",
            },
            {
                "id": "shl-rs-3",
                "part": "repeat_sentence",
                "time_limit_sec": 15,
                "audio_first": True,
                "prompt": "Our manager asked for a two-sentence summary of yesterday's outage.",
                "display_hint": "Watch 'two-sentence summary' and possessive 'yesterday's'.",
                "expected_text": "Our manager asked for a two-sentence summary of yesterday's outage.",
            },
            {
                "id": "shl-rs-4",
                "part": "repeat_sentence",
                "time_limit_sec": 15,
                "audio_first": True,
                "prompt": "Neither database lost records because the write-ahead log synced properly.",
                "display_hint": "Hold the contrast opener ('Neither') and cause ('because').",
                "expected_text": "Neither database lost records because the write-ahead log synced properly.",
            },
            # Part C: Short Answer (5)
            {
                "id": "shl-sa-1",
                "part": "short_answer",
                "time_limit_sec": 10,
                "audio_first": True,
                "prompt": "Which season usually comes right after winter: spring or autumn?",
                "display_hint": "Answer in 1 word.",
                "expected_answers": ["spring"],
            },
            {
                "id": "shl-sa-2",
                "part": "short_answer",
                "time_limit_sec": 10,
                "audio_first": True,
                "prompt": "What do you call a person who writes and maintains computer software?",
                "display_hint": "Answer directly in 1–2 words.",
                "expected_answers": ["software engineer", "developer", "programmer", "coder", "engineer", "software developer"],
            },
            {
                "id": "shl-sa-3",
                "part": "short_answer",
                "time_limit_sec": 10,
                "audio_first": True,
                "prompt": "Is a monthly salary paid twelve times a year or fifty-two times a year?",
                "display_hint": "Answer cleanly and directly.",
                "expected_answers": ["twelve", "12", "twelve times", "12 times", "twelve times a year", "12 times a year"],
            },
            {
                "id": "shl-sa-4",
                "part": "short_answer",
                "time_limit_sec": 10,
                "audio_first": True,
                "prompt": "Where would you borrow a reference book: a stadium or a library?",
                "display_hint": "Name the exact place in 1–2 words.",
                "expected_answers": ["library", "a library"],
            },
            {
                "id": "shl-sa-5",
                "part": "short_answer",
                "time_limit_sec": 10,
                "audio_first": True,
                "prompt": "If a train leaves at six o'clock and the journey takes two hours, when does it arrive?",
                "display_hint": "State the arrival time cleanly.",
                "expected_answers": ["eight", "8", "eight o'clock", "8 o'clock", "8:00", "eight pm", "eight am"],
            },
            # Part D: Story Retell (2)
            {
                "id": "shl-sr-1",
                "part": "story_retell",
                "time_limit_sec": 30,
                "audio_first": True,
                "prompt": (
                    "Meera forgot to back up her presentation slides before her laptop battery died during a hostel power cut. "
                    "She quickly borrowed her roommate's charger, switched to the college lab's UPS power, and exported a copy to both a USB drive and cloud storage. "
                    "When her turn came ten minutes later, her slides opened smoothly without a single delay."
                ),
                "display_hint": "Retell Who (Meera) -> Problem (battery died + no backup) -> Action (borrowed charger + lab UPS + USB/cloud backup) -> Outcome (presented smoothly).",
                "story_beats": [
                    {"label": "Character & context", "keywords": ["meera", "slides", "presentation", "laptop"]},
                    {"label": "Problem", "keywords": ["forgot", "back up", "backup", "battery", "died", "power", "cut"]},
                    {"label": "Action", "keywords": ["borrowed", "roommate", "charger", "lab", "ups", "usb", "cloud", "exported", "copy"]},
                    {"label": "Outcome", "keywords": ["ten", "10", "opened", "smoothly", "delay", "without", "turn"]},
                ],
            },
            {
                "id": "shl-sr-2",
                "part": "story_retell",
                "time_limit_sec": 30,
                "audio_first": True,
                "prompt": (
                    "Dev was assigned to onboard two new interns who kept getting stuck on broken environment setup instructions. "
                    "He sat with them for thirty minutes, noted every missing command, and rewrote the README into a single setup script. "
                    "The next week, three more interns set up the repository in under five minutes without needing help."
                ),
                "display_hint": "Retell Who (Dev + 2 interns) -> Problem (broken setup docs) -> Action (paired 30 min + single setup script) -> Outcome (next 3 interns set up in <5 min).",
                "story_beats": [
                    {"label": "Character & role", "keywords": ["dev", "interns", "onboard", "two"]},
                    {"label": "Problem", "keywords": ["stuck", "broken", "environment", "setup", "instructions"]},
                    {"label": "Action", "keywords": ["sat", "thirty", "30", "missing", "rewrote", "readme", "script"]},
                    {"label": "Outcome", "keywords": ["next", "three", "3", "five", "5", "minutes", "without", "help"]},
                ],
            },
            # Part E: 40s Open Opinion (2)
            {
                "id": "shl-op-1",
                "part": "open_opinion",
                "time_limit_sec": 40,
                "audio_first": False,
                "prompt": "Should every engineering student learn basic public speaking and technical writing alongside coding, or should communication remain optional? Explain your view.",
                "display_hint": "State your stance clearly, give two concrete workplace examples, and close cleanly before 40s runs out.",
                "min_words": 45,
            },
            {
                "id": "shl-op-2",
                "part": "open_opinion",
                "time_limit_sec": 40,
                "audio_first": False,
                "prompt": "When joining your first company, would you prefer a fast-moving early startup or a large structured enterprise? Compare the trade-offs.",
                "display_hint": "Pick one side honestly, contrast ownership speed vs mentorship/scale, and finish with a crisp wrap-up.",
                "min_words": 45,
            },
        ],
    },
    {
        "id": "hirepro-quick",
        "title": "HirePro 6-Min Rapid Voice Screen",
        "provider_style": "HirePro Quick Check",
        "estimated_minutes": 6,
        "total_time_limit_sec": 360,
        "description": "Compact 7-prompt daily warm-up covering all 5 automated voice screening sections (2 Read Aloud, 2 Repeat, 1 Short Answer, 1 Story Retell, 1 40s Opinion).",
        "items": [
            {
                "id": "hp-ra-1",
                "part": "read_aloud",
                "time_limit_sec": 20,
                "audio_first": False,
                "prompt": "Every automated voice screen rewards steady pacing, clear consonant endings, and calm recovery if you stumble on a word.",
                "display_hint": "Pause lightly at commas and keep volume steady.",
                "expected_text": "Every automated voice screen rewards steady pacing, clear consonant endings, and calm recovery if you stumble on a word.",
            },
            {
                "id": "hp-ra-2",
                "part": "read_aloud",
                "time_limit_sec": 20,
                "audio_first": False,
                "prompt": "Our project passed forty automated checks locally before we tagged the first public release.",
                "display_hint": "Keep crisp endings on 'passed', 'automated', and 'tagged'.",
                "expected_text": "Our project passed forty automated checks locally before we tagged the first public release.",
            },
            {
                "id": "hp-rs-1",
                "part": "repeat_sentence",
                "time_limit_sec": 15,
                "audio_first": True,
                "prompt": "The technical interview link will open ten minutes before your slot.",
                "display_hint": "Repeat verbatim in one smooth breath.",
                "expected_text": "The technical interview link will open ten minutes before your slot.",
            },
            {
                "id": "hp-rs-2",
                "part": "repeat_sentence",
                "time_limit_sec": 15,
                "audio_first": True,
                "prompt": "Please verify your microphone level before clicking the start button.",
                "display_hint": "Keep both verbs ('verify', 'clicking') sharp.",
                "expected_text": "Please verify your microphone level before clicking the start button.",
            },
            {
                "id": "hp-sa-1",
                "part": "short_answer",
                "time_limit_sec": 10,
                "audio_first": True,
                "prompt": "What is the opposite of public?",
                "display_hint": "Answer in 1 crisp word.",
                "expected_answers": ["private"],
            },
            {
                "id": "hp-sr-1",
                "part": "story_retell",
                "time_limit_sec": 30,
                "audio_first": True,
                "prompt": (
                    "Karan noticed his microphone sounded muffled during a mock interview rehearsal. "
                    "He moved the headset slightly off-axis, closed his noisy ceiling fan, and recorded a five-second test clip. "
                    "The transcript immediately became clear and accurate."
                ),
                "display_hint": "Retell Who (Karan) -> Problem (muffled mic) -> Action (adjusted headset, turned off fan, tested clip) -> Outcome (clear transcript).",
                "story_beats": [
                    {"label": "Character & context", "keywords": ["karan", "microphone", "mic", "mock", "rehearsal"]},
                    {"label": "Problem", "keywords": ["muffled", "noisy", "unclear", "sounded"]},
                    {"label": "Action", "keywords": ["moved", "headset", "off-axis", "fan", "closed", "turned", "recorded", "test", "clip"]},
                    {"label": "Outcome", "keywords": ["transcript", "clear", "accurate", "immediately"]},
                ],
            },
            {
                "id": "hp-op-1",
                "part": "open_opinion",
                "time_limit_sec": 40,
                "audio_first": False,
                "prompt": "Should students focus on building two deep end-to-end projects or ten small tutorial clones before campus placements? Explain your reasoning.",
                "display_hint": "Give a clear stance, 2 supporting reasons/examples, and a clean 1-line wrap-up.",
                "min_words": 45,
            },
        ],
    },
)

FORM_INDEX: dict[str, dict[str, Any]] = {form["id"]: form for form in SCREENING_FORMS}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", text.lower())


def _lcs_length(a: list[str], b: list[str]) -> int:
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    for tok_a in a:
        curr = [0] * (len(b) + 1)
        for j, tok_b in enumerate(b, 1):
            if tok_a == tok_b:
                curr[j] = prev[j - 1] + 1
            else:
                curr[j] = prev[j] if prev[j] >= curr[j - 1] else curr[j - 1]
        prev = curr
    return prev[-1]


def evaluate_screening_item(
    item: dict[str, Any],
    answer_text: str,
    elapsed_seconds: float,
    replays_used: int = 0,
) -> dict[str, Any]:
    part = item["part"]
    meta = PART_META[part]
    tokens = _tokenize(answer_text)
    word_count = len(tokens)
    effective_sec = max(1.0, float(elapsed_seconds or 0.0))
    wpm = round((word_count / effective_sec) * 60.0, 1) if word_count > 0 else 0.0
    fillers = [m.group(0).lower() for m in FILLER_RE.finditer(answer_text)]
    filler_count = len(fillers)

    strengths: list[str] = []
    fixes: list[str] = []
    metrics: dict[str, Any] = {
        "word_count": word_count,
        "elapsed_seconds": round(effective_sec, 1),
        "wpm": wpm,
        "filler_count": filler_count,
        "replays_used": int(replays_used),
    }

    if part in ("read_aloud", "repeat_sentence"):
        expected_tokens = _tokenize(item.get("expected_text", item["prompt"]))
        lcs = _lcs_length(expected_tokens, tokens)
        fidelity = round(lcs / max(1, len(expected_tokens)), 3)
        missing = [w for w in expected_tokens if w not in tokens][:6]
        metrics["word_fidelity"] = fidelity
        metrics["missing_words"] = missing

        if fidelity >= 0.85:
            strengths.append(f"High word-sequence fidelity ({round(fidelity * 100)}%).")
        elif fidelity >= 0.65:
            fixes.append(f"Word-sequence fidelity was {round(fidelity * 100)}%; chunk into 3 breath groups before speaking.")
        else:
            fixes.append(f"Low match ({round(fidelity * 100)}%); slow down slightly and anchor the key verbs first.")

        if part == "read_aloud":
            if 115 <= wpm <= 165:
                strengths.append(f"Steady automated-test reading pace ({wpm} WPM).")
            elif wpm < 115 and word_count > 0:
                fixes.append(f"Pace was slow ({wpm} WPM); aim for 125–155 WPM with shorter comma pauses.")
            elif wpm > 165:
                fixes.append(f"Pace was rushed ({wpm} WPM); slow down so consonant endings stay clear.")
        if missing:
            fixes.append("Dropped/altered words observed: " + ", ".join(missing) + ".")
        if filler_count == 0 and word_count > 0:
            strengths.append("Zero hesitation fillers detected.")
        elif filler_count > 0:
            fixes.append(f"Trim hesitation fillers ({filler_count} detected: {', '.join(fillers[:3])}).")

        band = "consistent" if fidelity >= 0.85 and filler_count == 0 else ("developing" if fidelity >= 0.60 else "needs_drill")
        saveable = {
            "item_type": "phrase",
            "front": f"[{meta['short_label']}] {item['prompt']}"[:240],
            "back": f"Target phrasing: {item.get('expected_text', item['prompt'])} · Tip: {item.get('display_hint', meta['goal'])}",
        }

    elif part == "short_answer":
        norm_ans = " ".join(tokens)
        expected = [e.lower() for e in item.get("expected_answers", [])]
        matched = any(
            norm_ans == " ".join(_tokenize(exp))
            or (" ".join(_tokenize(exp)) in norm_ans and word_count <= 8)
            for exp in expected
        )
        concise = 1 <= word_count <= 5
        metrics["matched_expected"] = matched
        metrics["concise_response"] = concise
        metrics["expected_answers"] = item.get("expected_answers", [])

        if matched:
            strengths.append("Matched expected direct answer.")
        else:
            fixes.append(f"Expected direct answer such as: {', '.join(item.get('expected_answers', [])[:2])}.")
        if concise and filler_count == 0:
            strengths.append(f"Crisp rapid delivery ({word_count} word(s)).")
        elif word_count > 5:
            fixes.append(f"Too wordy ({word_count} words); Versant/SHL short-answer prompts reward 1–3 direct words.")
        if filler_count > 0:
            fixes.append("Skip filler lead-ins like 'basically' or 'um' on rapid short answers.")

        band = "consistent" if matched and concise and filler_count == 0 else ("developing" if matched else "needs_drill")
        saveable = {
            "item_type": "phrase",
            "front": f"[Short Answer] {item['prompt']}"[:240],
            "back": f"Direct answer: {item.get('expected_answers', [''])[0]} (keep to 1–3 words with zero filler).",
        }

    elif part == "story_retell":
        beats = item.get("story_beats", [])
        hit_labels: list[str] = []
        missed_labels: list[str] = []
        lower_ans = answer_text.lower()
        for beat in beats:
            if any(kw.lower() in lower_ans for kw in beat.get("keywords", [])):
                hit_labels.append(beat["label"])
            else:
                missed_labels.append(beat["label"])
        coverage = round(len(hit_labels) / max(1, len(beats)), 3)
        past_tense_hits = len(PAST_VERB_RE.findall(answer_text))
        metrics["beats_hit"] = hit_labels
        metrics["beats_missed"] = missed_labels
        metrics["beat_coverage"] = coverage
        metrics["past_tense_markers"] = past_tense_hits

        if coverage >= 0.75:
            strengths.append(f"Captured {len(hit_labels)}/{len(beats)} core story beats ({', '.join(hit_labels)}).")
        else:
            fixes.append(f"Missed key story beat(s): {', '.join(missed_labels)}.")
        if past_tense_hits >= 2:
            strengths.append("Consistent past-tense narrative verbs observed.")
        else:
            fixes.append("Keep story retells in simple past tense (e.g., noticed, called, solved, reached).")
        if word_count < 22:
            fixes.append("Retell was very brief; aim for 35–65 words covering Who -> Problem -> Action -> Outcome.")
        if filler_count > 1:
            fixes.append(f"Reduce hesitation fillers ({filler_count} detected) between story beats.")

        band = "consistent" if coverage >= 0.75 and past_tense_hits >= 2 and word_count >= 25 else ("developing" if coverage >= 0.5 else "needs_drill")
        saveable = {
            "item_type": "example",
            "front": f"[Story Retell Blueprint] {item['display_hint']}"[:240],
            "back": item["prompt"],
        }

    else:  # open_opinion
        has_stance = bool(STANCE_RE.search(answer_text))
        has_reason = bool(REASON_RE.search(answer_text))
        has_contrast = bool(CONTRAST_RE.search(answer_text))
        has_close = bool(CLOSE_RE.search(answer_text))
        beats_present = [
            name for name, ok in (
                ("Clear stance", has_stance),
                ("Reason / example", has_reason),
                ("Second angle / contrast", has_contrast),
                ("Closing wrap-up", has_close),
            ) if ok
        ]
        beats_missing = [
            name for name, ok in (
                ("Clear stance", has_stance),
                ("Reason / example", has_reason),
                ("Second angle / contrast", has_contrast),
                ("Closing wrap-up", has_close),
            ) if not ok
        ]
        min_words = int(item.get("min_words", 45))
        metrics["opinion_beats_hit"] = beats_present
        metrics["opinion_beats_missing"] = beats_missing
        metrics["meets_length_target"] = word_count >= min_words

        if len(beats_present) >= 3:
            strengths.append(f"Strong 40s structure ({', '.join(beats_present)}).")
        else:
            fixes.append(f"Add missing opinion beat(s): {', '.join(beats_missing)}.")
        if word_count >= min_words:
            strengths.append(f"Substantial 40s spoken length ({word_count} words at {wpm} WPM).")
        else:
            fixes.append(f"Short 40s response ({word_count} words); aim for 55–85 words so you fill the slot smoothly without trailing off.")
        if filler_count == 0 and word_count >= 20:
            strengths.append("Clean delivery with zero detected fillers.")
        elif filler_count > 2:
            fixes.append(f"High filler count ({filler_count}); swap 'actually/basically/um' for 'First…' and 'Overall…'.")

        band = (
            "consistent"
            if len(beats_present) >= 3 and word_count >= min_words and filler_count <= 2
            else ("developing" if len(beats_present) >= 2 and word_count >= 25 else "needs_drill")
        )
        saveable = {
            "item_type": "phrase",
            "front": f"[40s Opinion] {item['prompt']}"[:240],
            "back": "Use 4 beats: 1) Clear stance (5s) -> 2) First reason + concrete example (15s) -> 3) Second point or trade-off (12s) -> 4) Crisp 1-line summary (8s).",
        }

    return {
        "item_id": item["id"],
        "part": part,
        "part_code": meta["code"],
        "part_label": meta["label"],
        "prompt": item["prompt"],
        "answer_text": answer_text,
        "band": band,
        "metrics": metrics,
        "strengths": strengths,
        "fixes": fixes,
        "saveable_drill": saveable,
        "submitted_at": _now(),
    }


def build_screening_report(form: dict[str, Any], responses: list[dict[str, Any]]) -> dict[str, Any]:
    by_part: dict[str, list[dict[str, Any]]] = {part: [] for part in PART_META}
    for entry in responses:
        if entry["part"] in by_part:
            by_part[entry["part"]].append(entry)

    part_summaries: list[dict[str, Any]] = []
    all_wpm: list[float] = []
    total_fillers = 0
    total_words = 0
    consistent_count = 0

    for part_key, meta in PART_META.items():
        entries = by_part[part_key]
        total_in_form = sum(1 for it in form["items"] if it["part"] == part_key)
        answered = len(entries)
        part_wpms = [e["metrics"]["wpm"] for e in entries if e["metrics"].get("wpm", 0) > 0]
        avg_wpm = round(sum(part_wpms) / len(part_wpms), 1) if part_wpms else 0.0
        fillers = sum(int(e["metrics"].get("filler_count", 0)) for e in entries)
        words = sum(int(e["metrics"].get("word_count", 0)) for e in entries)
        total_fillers += fillers
        total_words += words
        if part_key != "short_answer":
            all_wpm.extend(part_wpms)

        bands = [e["band"] for e in entries]
        consistent_here = bands.count("consistent")
        consistent_count += consistent_here
        if answered == 0:
            part_band = "skipped"
        elif consistent_here == answered:
            part_band = "consistent"
        elif bands.count("needs_drill") > answered / 2:
            part_band = "needs_drill"
        else:
            part_band = "developing"

        top_fix = next((fx for e in entries for fx in e.get("fixes", [])), None)
        top_strength = next((st for e in entries for st in e.get("strengths", [])), None)
        part_summaries.append({
            "part": part_key,
            "code": meta["code"],
            "label": meta["label"],
            "short_label": meta["short_label"],
            "answered": answered,
            "total": total_in_form,
            "band": part_band,
            "avg_wpm": avg_wpm,
            "filler_count": fillers,
            "top_strength": top_strength,
            "top_fix": top_fix or ("Keep practicing timed turns to maintain consistency." if answered else "Complete this section in your next run."),
        })

    answered_total = len(responses)
    total_items = len(form["items"])
    overall_wpm = round(sum(all_wpm) / len(all_wpm), 1) if all_wpm else 0.0
    consistent_ratio = round(consistent_count / max(1, answered_total), 3) if answered_total else 0.0

    if answered_total == 0:
        readiness_band = "incomplete"
    elif answered_total == total_items and consistent_ratio >= 0.75:
        readiness_band = "consistent"
    elif consistent_ratio >= 0.45:
        readiness_band = "developing"
    else:
        readiness_band = "needs_drill"

    next_drills: list[str] = []
    for ps in part_summaries:
        if ps["band"] in ("needs_drill", "developing") and ps["top_fix"]:
            next_drills.append(f"{ps['short_label']}: {ps['top_fix']}")
    if not next_drills:
        next_drills.append("Try the alternate 15-minute test form (SHL / AMCAT or Versant) to test fluency on unseen prompts.")

    return {
        "form_id": form["id"],
        "title": form["title"],
        "provider_style": form["provider_style"],
        "answered_count": answered_total,
        "total_items": total_items,
        "readiness_band": readiness_band,
        "consistent_ratio": consistent_ratio,
        "avg_speaking_wpm": overall_wpm,
        "total_words": total_words,
        "total_fillers": total_fillers,
        "part_summaries": part_summaries,
        "next_drills": next_drills[:4],
        "disclaimer": (
            "Local automated screening diagnostic based on transcript fidelity, pacing, structure cues, and filler counts. "
            "It simulates Versant / SHL / HirePro workflows for practice and is not an official test score or hiring certification."
        ),
    }


def initialize_voice_screening_database(db_path: Path) -> None:
    with connect_database(Path(db_path)) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS voice_screening_sessions (
            id TEXT PRIMARY KEY,
            form_id TEXT NOT NULL,
            title TEXT NOT NULL,
            provider_style TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('in_progress', 'completed')),
            total_time_limit_sec INTEGER NOT NULL,
            current_index INTEGER NOT NULL DEFAULT 0,
            items_json TEXT NOT NULL,
            responses_json TEXT NOT NULL DEFAULT '[]',
            report_json TEXT,
            created_at TEXT NOT NULL,
            completed_at TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_voice_screening_created
            ON voice_screening_sessions(created_at DESC);
        """)


class StartScreeningPayload(BaseModel):
    form_id: Literal["versant-classic", "shl-amcat-sprint", "hirepro-quick"] = "versant-classic"


class SubmitScreeningResponsePayload(BaseModel):
    item_id: str = Field(min_length=1, max_length=80)
    answer_text: str = Field(min_length=1, max_length=4000)
    elapsed_seconds: float = Field(default=15.0, ge=0.5, le=300.0)
    replays_used: int = Field(default=0, ge=0, le=20)

    @field_validator("answer_text")
    @classmethod
    def non_blank_answer(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Speak or type your response before submitting.")
        return cleaned


def _public_item(item: dict[str, Any], index: int, total: int) -> dict[str, Any]:
    meta = PART_META[item["part"]]
    return {
        "index": index,
        "total": total,
        "id": item["id"],
        "part": item["part"],
        "part_code": meta["code"],
        "part_label": meta["label"],
        "part_goal": meta["goal"],
        "time_limit_sec": item["time_limit_sec"],
        "audio_first": bool(item.get("audio_first", False)),
        "prompt": item["prompt"],
        "display_hint": item.get("display_hint", meta["goal"]),
    }


def _session_view(row: sqlite3.Row) -> dict[str, Any]:
    items = json.loads(row["items_json"])
    responses = json.loads(row["responses_json"])
    report = json.loads(row["report_json"]) if row["report_json"] else None
    idx = int(row["current_index"])
    current_item = (
        _public_item(items[idx], idx, len(items))
        if row["status"] == "in_progress" and 0 <= idx < len(items)
        else None
    )
    return {
        "id": row["id"],
        "form_id": row["form_id"],
        "title": row["title"],
        "provider_style": row["provider_style"],
        "status": row["status"],
        "total_time_limit_sec": row["total_time_limit_sec"],
        "current_index": idx,
        "total_items": len(items),
        "answered_count": len(responses),
        "current_item": current_item,
        "responses": responses,
        "report": report,
        "created_at": row["created_at"],
        "completed_at": row["completed_at"],
    }


def create_voice_screening_router(db_path: Path) -> APIRouter:
    router = APIRouter(prefix="/api/screening", tags=["voice screening"])

    @router.get("/forms")
    def list_screening_forms() -> dict[str, Any]:
        forms_out = []
        for form in SCREENING_FORMS:
            section_counts = {
                part_key: sum(1 for item in form["items"] if item["part"] == part_key)
                for part_key in PART_META
            }
            forms_out.append({
                "id": form["id"],
                "title": form["title"],
                "provider_style": form["provider_style"],
                "estimated_minutes": form["estimated_minutes"],
                "total_time_limit_sec": form["total_time_limit_sec"],
                "description": form["description"],
                "item_count": len(form["items"]),
                "section_counts": section_counts,
            })
        return {"forms": forms_out, "parts": PART_META}

    @router.get("/sessions")
    def list_screening_sessions() -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            rows = conn.execute(
                "SELECT * FROM voice_screening_sessions ORDER BY created_at DESC, rowid DESC LIMIT 30"
            ).fetchall()
        sessions = [_session_view(r) for r in rows]
        return {"sessions": sessions, "count": len(sessions)}

    @router.post("/sessions", status_code=201)
    def start_screening(payload: StartScreeningPayload) -> dict[str, Any]:
        form = FORM_INDEX.get(payload.form_id)
        if form is None:
            raise HTTPException(status_code=404, detail="Voice screening form not found.")
        session_id = str(uuid4())
        now = _now()
        with connect_database(Path(db_path)) as conn:
            conn.execute(
                """INSERT INTO voice_screening_sessions
                   (id, form_id, title, provider_style, status, total_time_limit_sec,
                    current_index, items_json, responses_json, report_json, created_at, completed_at)
                   VALUES (?, ?, ?, ?, 'in_progress', ?, 0, ?, '[]', NULL, ?, NULL)""",
                (
                    session_id,
                    form["id"],
                    form["title"],
                    form["provider_style"],
                    form["total_time_limit_sec"],
                    json.dumps(form["items"], ensure_ascii=False),
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM voice_screening_sessions WHERE id = ?", (session_id,)).fetchone()
        return {"session": _session_view(row)}

    @router.get("/sessions/{session_id}")
    def get_screening(session_id: str) -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            row = conn.execute("SELECT * FROM voice_screening_sessions WHERE id = ?", (session_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Voice screening session not found.")
        return {"session": _session_view(row)}

    @router.post("/sessions/{session_id}/respond")
    def respond_screening(session_id: str, payload: SubmitScreeningResponsePayload) -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            row = conn.execute("SELECT * FROM voice_screening_sessions WHERE id = ?", (session_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Voice screening session not found.")
            if row["status"] != "in_progress":
                raise HTTPException(status_code=409, detail="This voice screening session is already completed.")
            items = json.loads(row["items_json"])
            idx = int(row["current_index"])
            if idx >= len(items):
                raise HTTPException(status_code=409, detail="No remaining prompts in this session.")
            current = items[idx]
            if current["id"] != payload.item_id:
                raise HTTPException(
                    status_code=409,
                    detail=f"Expected item '{current['id']}', received '{payload.item_id}'.",
                )
            evaluation = evaluate_screening_item(
                current,
                payload.answer_text,
                payload.elapsed_seconds,
                payload.replays_used,
            )
            responses = json.loads(row["responses_json"])
            responses.append(evaluation)
            next_idx = idx + 1
            status = "completed" if next_idx >= len(items) else "in_progress"
            completed_at = _now() if status == "completed" else None
            form = FORM_INDEX.get(row["form_id"], {"id": row["form_id"], "title": row["title"], "provider_style": row["provider_style"], "items": items})
            report = build_screening_report(form, responses) if status == "completed" else None
            conn.execute(
                """UPDATE voice_screening_sessions
                   SET current_index = ?, responses_json = ?, status = ?, report_json = ?, completed_at = ?
                   WHERE id = ?""",
                (
                    next_idx,
                    json.dumps(responses, ensure_ascii=False),
                    status,
                    json.dumps(report, ensure_ascii=False) if report else None,
                    completed_at,
                    session_id,
                ),
            )
            if evaluation.get("band") == "needs_drill":
                drill = evaluation.get("saveable_drill") or {}
                record_mistake_card(
                    conn,
                    item_type="phrase",
                    front=str(drill.get("front") or f"[Voice Screen] {current['prompt']}"),
                    back=str(drill.get("back") or "; ".join(evaluation.get("fixes") or ["Practice steady pacing."])),
                    source_subtype="screening",
                    source_id=f"{session_id}:{current['id']}",
                    source_title=str(row["title"]),
                    source_excerpt=payload.answer_text,
                )
            updated = conn.execute("SELECT * FROM voice_screening_sessions WHERE id = ?", (session_id,)).fetchone()
        return {"evaluation": evaluation, "session": _session_view(updated)}

    @router.post("/sessions/{session_id}/finish")
    def finish_screening(session_id: str) -> dict[str, Any]:
        with connect_database(Path(db_path)) as conn:
            row = conn.execute("SELECT * FROM voice_screening_sessions WHERE id = ?", (session_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Voice screening session not found.")
            items = json.loads(row["items_json"])
            responses = json.loads(row["responses_json"])
            form = FORM_INDEX.get(row["form_id"], {"id": row["form_id"], "title": row["title"], "provider_style": row["provider_style"], "items": items})
            report = build_screening_report(form, responses)
            completed_at = row["completed_at"] or _now()
            conn.execute(
                """UPDATE voice_screening_sessions
                   SET status = 'completed', report_json = ?, completed_at = ?
                   WHERE id = ?""",
                (json.dumps(report, ensure_ascii=False), completed_at, session_id),
            )
            updated = conn.execute("SELECT * FROM voice_screening_sessions WHERE id = ?", (session_id,)).fetchone()
        return {"session": _session_view(updated), "report": report}

    @router.delete("/sessions/{session_id}", status_code=204)
    def delete_screening(session_id: str) -> None:
        with connect_database(Path(db_path)) as conn:
            cursor = conn.execute("DELETE FROM voice_screening_sessions WHERE id = ?", (session_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Voice screening session not found.")
        return None

    return router
