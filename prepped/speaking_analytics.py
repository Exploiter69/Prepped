"""Deterministic, evidence-based speaking and transcript analytics (Pack A + Phase 1).

All metrics are derived strictly from the learner's submitted transcript and,
when recorded via voice, measured client-side capture timing. Nothing here
estimates CEFR levels, pronunciation accuracy, or placement probability.
"""
from __future__ import annotations

import difflib
import re
from collections import Counter
from typing import Any

FILLER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("um", re.compile(r"\bum+\b", re.I)),
    ("uh", re.compile(r"\buh+\b", re.I)),
    ("er", re.compile(r"\berm?\b", re.I)),
    ("ah", re.compile(r"\bah+\b", re.I)),
    ("you know", re.compile(r"\byou\s+know\b", re.I)),
    ("i mean", re.compile(r"\bi\s+mean\b", re.I)),
    ("basically", re.compile(r"\bbasically\b", re.I)),
    ("actually", re.compile(r"\bactually\b", re.I)),
    ("literally", re.compile(r"\bliterally\b", re.I)),
    ("kind of", re.compile(r"\bkind\s+of\b", re.I)),
    ("sort of", re.compile(r"\bsort\s+of\b", re.I)),
    ("like", re.compile(r"(?:,\s*|\b(?:is|was|are|were|it|just|so|and|but)\s+)\blike\b", re.I)),
)

# Framed respectfully as standard international workplace phrasing suggestions
# covering documented Indian-English L1-transfer patterns (Sailaja 2009; Sedlatschek 2009).
GRAMMAR_HEURISTICS: tuple[tuple[str, re.Pattern[str], str, str, str], ...] = (
    (
        "progressive_have",
        re.compile(r"\b(?:i\s+am|i'm|we\s+are|he\s+is|she\s+is)\s+having\b", re.I),
        "Used continuous form 'having' for possession or experience.",
        "In standard international workplace English, 'have' is normally used for skills, projects, or years of experience.",
        "Try replacing 'I am having...' with 'I have...'.",
    ),
    (
        "stative_progressive",
        re.compile(
            r"\b(?:i\s+am|i'm|we\s+are|they\s+are|he\s+is|she\s+is)\s+"
            r"(?:believing|knowing|understanding|wanting|needing|liking|preferring|owning|belonging)\b",
            re.I,
        ),
        "Used a continuous (-ing) form with a stative verb.",
        "Stative verbs such as believe, know, understand, want, and prefer usually take simple present in workplace English.",
        "Switch to simple present (for example, 'I believe...' or 'I understand...').",
    ),
    (
        "myself_intro",
        re.compile(r"\b[Mm]yself\s+[A-Z][a-z]+\b"),
        "Introduced yourself with 'Myself [Name]'.",
        "In formal interviews, 'Myself' is reflexive rather than a subject pronoun.",
        "Open directly with 'I am [Name]' or 'My name is [Name]'.",
    ),
    (
        "redundant_phrase",
        re.compile(r"\b(revert\s+back|return\s+back|repeat\s+again|more\s+better|discuss\s+about|cope\s+up\s+with|prepone|do\s+the\s+needful)\b", re.I),
        "Contains a common redundant or region-specific workplace phrasing.",
        "Trimming repeated words and using direct international verbs makes technical explanations sound crisper.",
        "Use the shorter form (for example, 'discuss', 'better', 'repeat', 'cope with', or 'move earlier').",
    ),
    (
        "did_past_tense",
        re.compile(r"\b(?:did|didn't|did\s+not)\s+(went|built|made|wrote|tested|created|implemented|used|had|did)\b", re.I),
        "Paired 'did/didn't' with a past-tense verb.",
        "After 'did' or 'didn't', English uses the base verb (e.g., 'didn't build', not 'didn't built').",
        "Check the verb right after 'did' or 'didn't' and switch it to its base form.",
    ),
    (
        "invariant_question_tag",
        re.compile(r",\s*(?:isn't\s+it|no)\s*\?", re.I),
        "Used an invariant question tag (', isn't it?' or ', no?').",
        "Standard international English matches the tag verb to the main clause (e.g., 'We tested this, didn't we?').",
        "Match the tag to the main auxiliary verb or turn the thought into a direct check question.",
    ),
    (
        "uninverted_question",
        re.compile(r"(?:^|[.!?]\s+)(?:you|we|they|he|she)\s+(?:are|were|have|can|will)\s+[a-z]+[^.!?]{0,60}\?", re.I),
        "Asked a yes/no question without inverting the subject and auxiliary verb.",
        "Placing the auxiliary before the subject ('Are you waiting?' instead of 'You are waiting?') sounds clearer to international panels.",
        "Move the auxiliary verb to the front of your question (e.g., 'Are you...?', 'Have you...?').",
    ),
    (
        "missing_article",
        re.compile(
            r"\b(?:i\s+am|i'm|he\s+is|she\s+is)\s+"
            r"(?:student|master's\s+student|b\.?tech\s+student|software\s+engineer|developer|intern|fresher|final[- ]year\s+student)\b",
            re.I,
        ),
        "Omitted an indefinite article ('a'/'an') before a singular role or title.",
        "Singular countable roles take 'a' or 'an' in standard interview English (e.g., 'I am a final-year B.Tech student').",
        "Insert 'a' or 'an' right before the role or student title.",
    ),
    (
        "subject_verb_tense",
        re.compile(
            r"\b(?:yesterday\s+i\s+(?:go|build|make|write|test|work)|"
            r"(?:he|she|it)\s+(?:go|work|build|make|have)\s+(?:to|on|the|a))\b",
            re.I,
        ),
        "Possible subject-verb agreement or past-tense slip.",
        "Keeping verb tense and third-person '-s' consistent helps interviewers follow your timeline cleanly.",
        "Match past time markers with past verbs ('Yesterday I built...') and third-person singular with '-s' ('She works...').",
    ),
    (
        "preposition_transfer",
        re.compile(
            r"\b(?:pay\s+attention\s+on|date\s+of\s+an\s+interview|passed\s+out\s+from|"
            r"comprises\s+of|order\s+for\s+(?:a|the|some)|stress\s+on\s+the\s+fact)\b",
            re.I,
        ),
        "Possible preposition or collocation transfer.",
        "Standard workplace collocations use 'pay attention to', 'graduated from', 'comprises' (without 'of'), and 'date for an interview'.",
        "Try replacing this phrasing with the standard international collocation.",
    ),
    (
        "passive_team_only",
        re.compile(r"\bwe\s+(?:did|made|built|worked\s+on)\b", re.I),
        "Described the work using 'we' without separating your own role.",
        "Interviewers listen for what you personally owned versus what the broader team did.",
        "Follow 'we' with one specific 'I...' sentence naming the part you built or tested.",
    ),
)


L1_HINDI_HINTS: dict[str, str] = {
    "progressive_have": "हिंदी में 'मेरे पास है' के कारण हम 'I am having' बोल देते हैं, लेकिन मानक अंग्रेज़ी में अनुभव या कौशल के लिए सीधा 'I have...' प्रयोग होता है।",
    "stative_progressive": "स्थिति या विचार बताने वाली क्रियाएँ (believe, know, understand, want) मानक अंग्रेज़ी में '-ing' के बिना Simple Present में बोली जाती हैं।",
    "myself_intro": "औपचारिक इंटरव्यू में 'Myself [Name]' के बजाय हमेशा 'I am [Name]' या 'My name is [Name]' से शुरुआत करें।",
    "redundant_phrase": "दोहराए गए शब्दों (जैसे 'revert back', 'discuss about') को हटाकर छोटा और स्पष्ट रूप ('revert', 'discuss') बोलने से वाक्य ज़्यादा प्रभावी लगता है।",
    "did_past_tense": "'did' या 'didn't' पहले से भूतकाल बता देते हैं, इसलिए उनके बाद हमेशा क्रिया का पहला रूप (base verb, जैसे 'didn't build') आता है।",
    "invariant_question_tag": "हिंदी के 'है ना?' की तरह हर वाक्य के अंत में ', isn't it?' के बजाय मुख्य क्रिया के अनुसार टैग बदलें (जैसे 'We tested it, didn't we?')।",
    "uninverted_question": "हाँ/ना वाले प्रश्न में सहायक क्रिया (Are/Have/Can) को कर्ता से पहले रखें—जैसे 'You are waiting?' की जगह 'Are you waiting?'।",
    "missing_article": "हिंदी में 'a/an' अलग से नहीं होते, लेकिन अंग्रेज़ी में एकल पद या भूमिका से पहले 'a' या 'an' लगाना ज़रूरी है (जैसे 'I am a B.Tech student')।",
    "subject_verb_tense": "बीते समय (Yesterday) के साथ क्रिया का भूतकाल रूप और एकवचन (he/she/it) के साथ '-s/-es' का ध्यान रखें।",
    "preposition_transfer": "अंग्रेज़ी में कुछ शब्दों के साथ निश्चित preposition जुड़ते हैं—जैसे 'pay attention to', 'graduated from', और 'comprises' (बिना 'of')।",
    "passive_team_only": "टीम ('we') का ज़िक्र करने के बाद तुरंत 'I built / I tested...' जोड़ें ताकि इंटरव्यूअर को आपका व्यक्तिगत योगदान स्पष्ट दिखे।",
}

SELF_REPAIR_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:wait\s+no|sorry\s+i\s+meant|or\s+rather|let\s+me\s+rephrase|no\s+wait)\b", re.I),
    re.compile(r"\b(i|we|it|they)\s+(?:was|were|is|are|did|have)\s+--?\s+\1\b", re.I),
)

SIGNPOSTING_MARKERS: tuple[str, ...] = (
    "first", "second", "third", "finally", "for example", "for instance",
    "as a trade-off", "as a tradeoff", "on the other hand", "instead of",
    "to verify this", "as a result", "because of this", "in summary", "specifically",
)

STAR_BEAT_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "constraint_problem",
        "Problem / Constraint",
        re.compile(r"\b(?:problem|challenge|bottleneck|constraint|struggled|slow|issue|bug|failed|needed|limit|latency)\b", re.I),
    ),
    (
        "personal_ownership",
        "Personal Ownership ('I' action)",
        re.compile(r"\bI\s+(?:built|designed|implemented|wrote|tested|created|engineered|debugged|fixed|migrated|refactored|configured|owned|led|verified)\b", re.I),
    ),
    (
        "tradeoff_alternative",
        "Trade-Off / Alternative",
        re.compile(r"\b(?:trade-?off|instead\s+of|rather\s+than|over\s+[a-z]+|alternative|chose|chosen|because|compared\s+(?:to|with)|weighed)\b", re.I),
    ),
    (
        "verified_outcome",
        "Verified Outcome / Result",
        re.compile(r"\b(?:verified|tested|measured|automated|result|reduced|improved|passed|confirmed|benchmark|tests?|latency|faster|zero)\b", re.I),
    ),
)

RELEVANT_VOCABULARY: tuple[str, ...] = (
    "architecture", "trade-off", "tradeoff", "constraint", "latency", "throughput",
    "validation", "migration", "endpoint", "automated", "integration", "regression",
    "scalability", "reliability", "bottleneck", "benchmark", "prototype", "modular",
    "responsible", "collaborated", "coordinated", "measured", "verified", "diagnosed",
    "prioritised", "prioritized", "refactored", "optimised", "optimized", "implemented",
)

STOPWORDS = {
    "the", "and", "that", "this", "with", "from", "have", "were", "been", "they",
    "them", "their", "there", "about", "which", "when", "what", "where", "will",
    "would", "could", "should", "into", "then", "than", "also", "very", "just",
    "more", "some", "only", "your", "ours", "ourselves", "myself", "because",
    "project", "system", "work", "used", "using", "make", "made",
}


def _word_tokens(text: str) -> list[re.Match[str]]:
    return list(re.finditer(r"\b[A-Za-z][A-Za-z'-]*\b", text))


def _count_syllables(word: str) -> int:
    cleaned = re.sub(r"[^a-z]", "", word.lower())
    if not cleaned or len(cleaned) <= 3:
        return 1
    cleaned = re.sub(r"(?:[^laeiouy]es|ed|[^laeiouy]e)$", "", cleaned)
    cleaned = re.sub(r"^y", "", cleaned)
    groups = re.findall(r"[aeiouy]{1,2}", cleaned)
    return max(1, len(groups))


def compute_mattr(words: list[str], window: int = 11) -> float | None:
    """Compute Moving-Average Type-Token Ratio (MATTR) — length-independent lexical diversity."""
    n = len(words)
    if n < window or window < 2:
        return None
    counts: Counter[str] = Counter(words[:window])
    ttr_sum = len(counts) / window
    for idx in range(window, n):
        leaving = words[idx - window]
        counts[leaving] -= 1
        if counts[leaving] == 0:
            del counts[leaving]
        counts[words[idx]] += 1
        ttr_sum += len(counts) / window
    return round(ttr_sum / (n - window + 1), 3)


def _mtld_one_direction(words: list[str], threshold: float) -> float:
    factors = 0.0
    token_count = 0
    seen: set[str] = set()
    for word in words:
        token_count += 1
        seen.add(word)
        ttr = len(seen) / token_count
        if ttr <= threshold:
            factors += 1.0
            token_count = 0
            seen.clear()
    if token_count > 0:
        ttr = len(seen) / token_count
        if threshold < 1.0:
            factors += max(0.0, (1.0 - ttr) / (1.0 - threshold))
    return len(words) / factors if factors > 0 else float(len(words))


def compute_mtld(words: list[str], threshold: float = 0.92) -> float | None:
    """Compute Measure of Textual Lexical Diversity (MTLD; McCarthy & Jarvis 2010)."""
    if len(words) < 12:
        return None
    forward = _mtld_one_direction(words, threshold)
    backward = _mtld_one_direction(list(reversed(words)), threshold)
    return round((forward + backward) / 2.0, 2)


def _sentences_with_spans(text: str) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    for match in re.finditer(r"[^.!?]+[.!?]?", text):
        raw = match.group(0)
        stripped = raw.strip()
        if not stripped:
            continue
        lead = len(raw) - len(raw.lstrip())
        start = match.start() + lead
        end = start + len(stripped)
        spans.append((start, end, stripped))
    return spans


def detect_star_beats(text: str) -> list[dict[str, Any]]:
    """Detect verifiable STAR / Engineering Trade-Off beats linked to transcript quotes."""
    sentences = _sentences_with_spans(text)
    results: list[dict[str, Any]] = []
    for beat_id, label, pattern in STAR_BEAT_RULES:
        quote: str | None = None
        for _, _, sent in sentences:
            if pattern.search(sent):
                quote = sent[:150] + ("…" if len(sent) > 150 else "")
                break
        results.append({
            "beat_id": beat_id,
            "label": label,
            "found": quote is not None,
            "quote": quote,
        })
    return results


def compute_word_diff(previous_text: str, current_text: str) -> list[dict[str, str]]:
    """Compute a word-level diff between two attempts using Python's difflib."""
    prev_words = (previous_text or "").split()
    curr_words = (current_text or "").split()
    matcher = difflib.SequenceMatcher(
        None,
        [w.lower() for w in prev_words],
        [w.lower() for w in curr_words],
    )
    segments: list[dict[str, str]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            text = " ".join(curr_words[j1:j2])
            if text:
                segments.append({"op": "equal", "text": text})
        elif tag == "delete":
            text = " ".join(prev_words[i1:i2])
            if text:
                segments.append({"op": "delete", "text": text})
        elif tag == "insert":
            text = " ".join(curr_words[j1:j2])
            if text:
                segments.append({"op": "insert", "text": text})
        elif tag == "replace":
            old_part = " ".join(prev_words[i1:i2])
            new_part = " ".join(curr_words[j1:j2])
            if old_part:
                segments.append({"op": "delete", "text": old_part})
            if new_part:
                segments.append({"op": "insert", "text": new_part})
    return segments


def _pace_label(wpm: float | None) -> str:
    if wpm is None:
        return "Not measured (typed answer)"
    if wpm < 105:
        return "Unrushed pace"
    if wpm <= 155:
        return "Conversational pace"
    if wpm <= 185:
        return "Brisk pace"
    return "Fast pace — try pausing between points"


def analyze_transcript(
    text: str,
    *,
    duration_seconds: float | None = None,
    pause_count: int | None = None,
    silence_seconds: float | None = None,
) -> dict[str, Any]:
    """Produce honest, evidence-linked speaking and transcript analytics."""
    clean = text or ""
    tokens = _word_tokens(clean)
    word_count = len(tokens)
    sentences = _sentences_with_spans(clean)
    sentence_count = len(sentences)
    avg_words_per_sentence = round(word_count / sentence_count, 1) if sentence_count else 0.0

    lower_words = [m.group(0).lower() for m in tokens]
    unique_word_ratio = round(len(set(lower_words)) / word_count, 2) if word_count else 0.0
    mattr = compute_mattr(lower_words, window=11)
    mtld = compute_mtld(lower_words, threshold=0.92)

    valid_duration = (
        round(float(duration_seconds), 1)
        if duration_seconds is not None and duration_seconds >= 2.0
        else None
    )
    wpm = round((word_count / valid_duration) * 60.0, 1) if (valid_duration and word_count > 0) else None

    readability_band = "Not enough text"
    if word_count >= 12 and sentence_count >= 1:
        total_syllables = sum(_count_syllables(w) for w in lower_words)
        fk_grade = 0.39 * (word_count / sentence_count) + 11.8 * (total_syllables / word_count) - 15.59
        if fk_grade <= 7.5:
            readability_band = "Direct, easy-to-follow phrasing"
        elif fk_grade <= 11.5:
            readability_band = "Clear conversational / workplace phrasing"
        else:
            readability_band = "Dense phrasing — shorter sentences may sound clearer aloud"

    highlights: list[dict[str, Any]] = []
    filler_counts: Counter[str] = Counter()
    for label, pattern in FILLER_PATTERNS:
        for match in pattern.finditer(clean):
            span_text = match.group(0)
            if label == "like":
                sub = re.search(r"\blike\b", span_text, re.I)
                if not sub:
                    continue
                start = match.start() + sub.start()
                end = match.start() + sub.end()
                matched_word = clean[start:end]
            else:
                start, end = match.start(), match.end()
                matched_word = span_text
            filler_counts[label] += 1
            highlights.append({
                "category": "filler",
                "certainty": "confirmed_transcript_evidence",
                "start": start,
                "end": end,
                "text": matched_word,
                "what": f"Filler word detected: '{matched_word}'.",
                "why": "Occasional fillers are natural, but frequent fillers can blur key points during interviews.",
                "practice": "Try replacing filler words with a calm half-second silent pause.",
            })

    self_repair_total = 0
    for repair_pat in SELF_REPAIR_PATTERNS:
        for match in repair_pat.finditer(clean):
            self_repair_total += 1
            highlights.append({
                "category": "repeated",
                "certainty": "possible_issue",
                "start": match.start(),
                "end": match.end(),
                "text": match.group(0),
                "what": f"Mid-sentence self-repair detected: '{match.group(0)}'.",
                "why": "Brief restarts happen when planning the next clause on the fly.",
                "practice": "Pause for half a second before starting the clause so the verb and structure are ready.",
            })

    repeated_words: Counter[str] = Counter()
    for match in re.finditer(r"\b([A-Za-z]+)\s+\1\b", clean, re.I):
        word = match.group(1).lower()
        repeated_words[word] += 1
        highlights.append({
            "category": "repeated",
            "certainty": "confirmed_transcript_evidence",
            "start": match.start(),
            "end": match.end(),
            "text": match.group(0),
            "what": f"Immediate repetition: '{match.group(0)}'.",
            "why": "Word repetitions often happen while searching for the next thought mid-sentence.",
            "practice": "Slow the opening of your sentence slightly so the next phrase is ready.",
        })

    content_counts = Counter(w for w in lower_words if len(w) >= 4 and w not in STOPWORDS)
    overused_words = {word: count for word, count in content_counts.items() if count >= 4}
    for word, count in overused_words.items():
        seen = 0
        for tok in tokens:
            if tok.group(0).lower() == word:
                seen += 1
                if seen >= 3:
                    highlights.append({
                        "category": "repeated",
                        "certainty": "possible_issue",
                        "start": tok.start(),
                        "end": tok.end(),
                        "text": tok.group(0),
                        "what": f"'{word}' appears {count} times in this answer.",
                        "why": "Varying wording or tightening repeated clauses helps listeners track new points.",
                        "practice": "Check whether any repeated mention can be combined into one sharper sentence.",
                    })

    grammar_notes: list[dict[str, str]] = []
    for rule_id, pattern, what, why, practice in GRAMMAR_HEURISTICS:
        for match in pattern.finditer(clean):
            highlights.append({
                "category": "grammar_hint",
                "certainty": "possible_issue",
                "start": match.start(),
                "end": match.end(),
                "text": match.group(0),
                "what": what,
                "why": why,
                "practice": practice,
                "hindi_hint": L1_HINDI_HINTS.get(rule_id),
            })
            grammar_notes.append({
                "rule_id": rule_id,
                "excerpt": match.group(0),
                "what": what,
                "why": why,
                "practice": practice,
                "hindi_hint": L1_HINDI_HINTS.get(rule_id, ""),
            })

    long_sentences: list[dict[str, Any]] = []
    for start, end, sent in sentences:
        sent_words = len(_word_tokens(sent))
        if sent_words > 35:
            long_sentences.append({
                "word_count": sent_words,
                "excerpt": sent[:160] + ("…" if len(sent) > 160 else ""),
            })
            highlights.append({
                "category": "grammar_hint",
                "certainty": "possible_issue",
                "start": start,
                "end": min(end, start + 140),
                "text": clean[start : min(end, start + 140)],
                "what": f"Long sentence ({sent_words} words) without a full stop.",
                "why": "In spoken interviews, sentences over ~30 words are harder for listeners to follow in one breath.",
                "practice": "Split this thought into two shorter sentences: state the point first, then give the reason or example.",
            })

    vocab_found: list[str] = []
    vocab_seen: set[str] = set()
    for term in RELEVANT_VOCABULARY:
        pattern = re.compile(r"\b" + re.escape(term) + r"\b", re.I)
        for match in pattern.finditer(clean):
            key = term.lower()
            if key not in vocab_seen:
                vocab_seen.add(key)
                vocab_found.append(match.group(0))
                highlights.append({
                    "category": "vocabulary",
                    "certainty": "confirmed_transcript_evidence",
                    "start": match.start(),
                    "end": match.end(),
                    "text": match.group(0),
                    "what": f"Specific technical/professional term used: '{match.group(0)}'.",
                    "why": "Concrete terms anchor your explanation in real engineering work.",
                    "practice": "Keep pairing specific terms with one plain-language example or result.",
                })

    signposting_found: list[str] = []
    for marker in SIGNPOSTING_MARKERS:
        if re.search(r"\b" + re.escape(marker) + r"\b", clean, re.I):
            signposting_found.append(marker)

    star_beats = detect_star_beats(clean)

    highlights.sort(key=lambda h: (h["start"], -(h["end"] - h["start"])))

    pause_analysis: dict[str, Any] = {
        "available": pause_count is not None or silence_seconds is not None,
        "pause_count": int(pause_count) if pause_count is not None else None,
        "silence_seconds": round(float(silence_seconds), 1) if silence_seconds is not None else None,
        "note": (
            f"{int(pause_count)} noticeable pause(s) recorded ({round(float(silence_seconds or 0.0), 1)}s quiet time)."
            if pause_count is not None
            else "Pause timing is measured only during microphone recording."
        ),
    }

    return {
        "word_count": word_count,
        "sentence_count": sentence_count,
        "avg_words_per_sentence": avg_words_per_sentence,
        "unique_word_ratio": unique_word_ratio,
        "mattr": mattr,
        "mtld": mtld,
        "duration_seconds": valid_duration,
        "wpm": wpm,
        "pace_label": _pace_label(wpm),
        "readability_observation": readability_band,
        "pause_analysis": pause_analysis,
        "filler_total": sum(filler_counts.values()),
        "filler_counts": dict(filler_counts),
        "self_repair_total": self_repair_total,
        "repeated_total": sum(repeated_words.values()) + len(overused_words),
        "repeated_words": dict(repeated_words),
        "overused_words": overused_words,
        "long_sentences": long_sentences,
        "grammar_observations": grammar_notes,
        "relevant_vocabulary": vocab_found,
        "signposting_markers": signposting_found,
        "star_beats": star_beats,
        "highlights": highlights,
        "certainty_legend": {
            "confirmed_transcript_evidence": "Directly observed in your submitted transcript or measured recording timer.",
            "possible_issue": "Deterministic text pattern worth reviewing yourself; not a validated grammar verdict.",
            "suggestion": "Concrete next practice step you can try on your next attempt.",
        },
    }


def summarize_session_delivery(question_analytics: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate honest session-level speaking analytics across answered questions."""
    total_words = sum(a["word_count"] for a in question_analytics)
    recorded = [a for a in question_analytics if a["duration_seconds"] is not None]
    total_duration = round(sum(a["duration_seconds"] for a in recorded), 1) if recorded else None
    recorded_words = sum(a["word_count"] for a in recorded)
    avg_wpm = (
        round((recorded_words / total_duration) * 60.0, 1)
        if (total_duration and total_duration >= 2.0 and recorded_words > 0)
        else None
    )
    total_fillers = sum(a["filler_total"] for a in question_analytics)
    total_self_repairs = sum(a.get("self_repair_total", 0) for a in question_analytics)
    total_repeated = sum(a["repeated_total"] for a in question_analytics)
    total_long = sum(len(a["long_sentences"]) for a in question_analytics)
    total_grammar_hints = sum(len(a["grammar_observations"]) for a in question_analytics)
    vocab = sorted({v.lower() for a in question_analytics for v in a["relevant_vocabulary"]})
    signposts = sorted({m.lower() for a in question_analytics for m in a.get("signposting_markers", [])})
    pauses = [a["pause_analysis"]["pause_count"] for a in question_analytics if a["pause_analysis"]["pause_count"] is not None]
    silences = [a["pause_analysis"]["silence_seconds"] for a in question_analytics if a["pause_analysis"]["silence_seconds"] is not None]

    mattrs = [a["mattr"] for a in question_analytics if a.get("mattr") is not None]
    mtlds = [a["mtld"] for a in question_analytics if a.get("mtld") is not None]
    average_mattr = round(sum(mattrs) / len(mattrs), 3) if mattrs else None
    average_mtld = round(sum(mtlds) / len(mtlds), 2) if mtlds else None

    seen_rules: set[tuple[str, str]] = set()
    grammar_summary: list[dict[str, str]] = []
    for a in question_analytics:
        for obs in a.get("grammar_observations", []):
            key = (obs["rule_id"], obs["excerpt"].lower())
            if key not in seen_rules:
                seen_rules.add(key)
                grammar_summary.append(obs)

    beat_coverage: dict[str, dict[str, Any]] = {}
    for a in question_analytics:
        for beat in a.get("star_beats", []):
            bid = beat["beat_id"]
            if bid not in beat_coverage:
                beat_coverage[bid] = {"beat_id": bid, "label": beat["label"], "found": False, "quote": None}
            if beat["found"] and not beat_coverage[bid]["found"]:
                beat_coverage[bid]["found"] = True
                beat_coverage[bid]["quote"] = beat["quote"]

    return {
        "recorded_answer_count": len(recorded),
        "total_duration_seconds": total_duration,
        "average_wpm": avg_wpm,
        "pace_label": _pace_label(avg_wpm),
        "total_words": total_words,
        "average_mattr": average_mattr,
        "average_mtld": average_mtld,
        "total_fillers": total_fillers,
        "total_self_repairs": total_self_repairs,
        "total_repeated": total_repeated,
        "long_sentence_count": total_long,
        "grammar_hint_count": total_grammar_hints,
        "grammar_observations": grammar_summary[:10],
        "relevant_vocabulary": vocab[:20],
        "signposting_markers": signposts[:12],
        "star_beats_summary": list(beat_coverage.values()),
        "total_pauses": sum(pauses) if pauses else None,
        "total_silence_seconds": round(sum(silences), 1) if silences else None,
        "audio_retained": False,
        "audio_note": "Raw voice recordings are not stored permanently on disk. Temporary in-memory replay is cleared when you submit or leave.",
    }


def compare_attempts(previous: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """Produce an evidence-grounded comparison with word-level diffs between two completed attempts."""
    prev_del = previous.get("delivery_summary") or {}
    curr_del = current.get("delivery_summary") or {}

    def _delta(a: float | int | None, b: float | int | None, digits: int = 1) -> float | int | None:
        if a is None or b is None:
            return None
        diff = b - a
        return round(diff, digits) if isinstance(diff, float) else diff

    prev_rubric = {r["criterion_id"]: r for r in previous.get("rubric_feedback", [])}
    improvements: list[str] = []
    recurring: list[str] = []
    rubric_changes: list[dict[str, Any]] = []

    for curr_r in current.get("rubric_feedback", []):
        old_r = prev_rubric.get(curr_r["criterion_id"])
        old_status = old_r["status"] if old_r else "not_enough_evidence"
        new_status = curr_r["status"]
        rubric_changes.append({
            "criterion_id": curr_r["criterion_id"],
            "label": curr_r["label"],
            "previous_status": old_status,
            "current_status": new_status,
        })
        if old_status != "evidence_found" and new_status == "evidence_found":
            improvements.append(f"{curr_r['label']}: evidence found in attempt {current['attempt_number']}.")
        elif old_status != "evidence_found" and new_status != "evidence_found":
            recurring.append(f"{curr_r['label']}: still worth strengthening.")

    filler_delta = _delta(prev_del.get("total_fillers", 0), curr_del.get("total_fillers", 0))
    if filler_delta is not None and filler_delta < 0:
        improvements.append(f"Detected filler words dropped by {abs(filler_delta)} compared with attempt {previous['attempt_number']}.")
    elif filler_delta is not None and filler_delta > 0:
        recurring.append(f"Detected filler words increased by {filler_delta}; pause briefly between sentences on your next pass.")

    grammar_delta = _delta(prev_del.get("grammar_hint_count", 0), curr_del.get("grammar_hint_count", 0))
    if grammar_delta is not None and grammar_delta < 0:
        improvements.append(f"Phrasing review hints dropped by {abs(grammar_delta)} compared with attempt {previous['attempt_number']}.")

    wpm_delta = _delta(prev_del.get("average_wpm"), curr_del.get("average_wpm"))
    duration_delta = _delta(prev_del.get("total_duration_seconds"), curr_del.get("total_duration_seconds"))
    word_delta = _delta(previous.get("total_words", 0), current.get("total_words", 0))
    mattr_delta = _delta(prev_del.get("average_mattr"), curr_del.get("average_mattr"), digits=3)

    prev_questions = {q["question_id"]: q for q in previous.get("question_feedback", []) if q.get("question_id")}
    word_diffs: list[dict[str, Any]] = []
    for curr_q in current.get("question_feedback", []):
        qid = curr_q.get("question_id")
        old_q = prev_questions.get(qid)
        old_text = (old_q.get("answer_text") or "").strip() if old_q else ""
        new_text = (curr_q.get("answer_text") or "").strip()
        if old_text or new_text:
            word_diffs.append({
                "question_id": qid,
                "prompt": curr_q.get("prompt", ""),
                "segments": compute_word_diff(old_text, new_text),
            })

    return {
        "previous_attempt": previous.get("attempt_number"),
        "current_attempt": current.get("attempt_number"),
        "metrics": {
            "previous_words": previous.get("total_words", 0),
            "current_words": current.get("total_words", 0),
            "word_delta": word_delta,
            "previous_duration_seconds": prev_del.get("total_duration_seconds"),
            "current_duration_seconds": curr_del.get("total_duration_seconds"),
            "duration_delta_seconds": duration_delta,
            "previous_wpm": prev_del.get("average_wpm"),
            "current_wpm": curr_del.get("average_wpm"),
            "wpm_delta": wpm_delta,
            "previous_fillers": prev_del.get("total_fillers", 0),
            "current_fillers": curr_del.get("total_fillers", 0),
            "filler_delta": filler_delta,
            "previous_long_sentences": prev_del.get("long_sentence_count", 0),
            "current_long_sentences": curr_del.get("long_sentence_count", 0),
            "previous_mattr": prev_del.get("average_mattr"),
            "current_mattr": curr_del.get("average_mattr"),
            "mattr_delta": mattr_delta,
            "previous_grammar_hints": prev_del.get("grammar_hint_count", 0),
            "current_grammar_hints": curr_del.get("grammar_hint_count", 0),
            "grammar_hint_delta": grammar_delta,
        },
        "rubric_changes": rubric_changes,
        "word_diffs": word_diffs,
        "improvements": improvements,
        "recurring_difficulties": recurring,
        "note": "Comparison reflects observable transcript and timing differences between attempts, not an objective fluency score.",
    }
