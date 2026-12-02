"""Optional, provider-neutral cloud AI adapter with explicit consent, local PII redaction,
native structured JSON output, local caching, and free-tier awareness (Pack D + Phase 1).

Security and privacy guarantees:
- Prepped works 100% locally without any cloud AI provider configured.
- API keys are never returned to frontend JS, never exported in backups, and never logged.
- Every cloud request requires explicit `consent_confirmed=True` from the learner.
- Local PII redaction scrubs emails, Indian mobile numbers, roll IDs, URLs, and declared name before preview.
- Raw audio recordings are never sent by this module.
- Never silently switches to another provider or promises permanent free-tier availability.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import stat
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError

from prepped.database import connect_database

logger = logging.getLogger(__name__)

ProviderName = Literal["none", "gemini", "groq", "ollama", "openai_compatible"]
AssistTask = Literal["transcript_feedback", "project_feedback", "interview_feedback", "generate_questions"]

DEFAULT_MODELS: dict[str, str] = {
    "gemini": os.environ.get("PREPPED_GEMINI_MODEL", "gemini-2.5-flash"),
    "groq": os.environ.get("PREPPED_GROQ_MODEL", "llama-3.3-70b-versatile"),
    "ollama": os.environ.get("PREPPED_OLLAMA_MODEL", "qwen2.5:1.5b"),
    "openai_compatible": os.environ.get("PREPPED_OPENAI_COMPAT_MODEL", "deepseek/deepseek-chat"),
}

DEFAULT_BASE_URLS: dict[str, str] = {
    "ollama": os.environ.get("PREPPED_OLLAMA_URL", "http://127.0.0.1:11434"),
    "openai_compatible": os.environ.get("PREPPED_OPENAI_COMPAT_URL", "https://openrouter.ai/api/v1"),
}

ACTIVE_PROVIDERS = {"gemini", "groq", "ollama", "openai_compatible"}

MAX_INPUT_CHARS = 6_000
REQUEST_TIMEOUT_SECONDS = 25.0
RESPONSE_CACHE_MAX_ENTRIES = 64

AI_SETTINGS_TABLE = """
CREATE TABLE IF NOT EXISTS ai_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
    provider TEXT NOT NULL DEFAULT 'none' CHECK (provider IN ('none', 'gemini', 'groq', 'ollama', 'openai_compatible')),
    model TEXT NOT NULL DEFAULT '',
    base_url TEXT NOT NULL DEFAULT '',
    consent_acknowledged INTEGER NOT NULL DEFAULT 0 CHECK (consent_acknowledged IN (0, 1)),
    daily_request_limit INTEGER NOT NULL DEFAULT 25 CHECK (daily_request_limit BETWEEN 1 AND 200),
    requests_today INTEGER NOT NULL DEFAULT 0 CHECK (requests_today >= 0),
    requests_date TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
"""

_PII_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PII_URL_RE = re.compile(r'(?:https?://|www\.)[^\s<>"\'\)\]]+', re.I)
_PII_PHONE_RE = re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
_PII_ROLL_CODE_RE = re.compile(r"\b\d{2}[A-Z]{2,5}\d[A-Z]{1,3}\d{2,4}\b")
_PII_LABELED_ID_RE = re.compile(
    r"\b((?:roll|enrol+ment|erp|reg(?:istration)?|student)\s*(?:no\.?|number|id)?\s*[:#-]?\s*)([A-Za-z0-9-]{4,20})\b",
    re.I,
)

COACHING_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "strengths": {
            "type": "array",
            "items": {"type": "string"},
        },
        "clarifications": {
            "type": "array",
            "items": {"type": "string"},
        },
        "rewrites": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "original": {"type": "string"},
                    "clearer": {"type": "string"},
                    "why": {"type": "string"},
                },
                "required": ["original", "clearer", "why"],
                "additionalProperties": False,
            },
        },
        "followup_question": {"type": "string"},
    },
    "required": ["strengths", "clarifications", "rewrites", "followup_question"],
    "additionalProperties": False,
}

QUESTIONS_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string"},
                    "prompt": {"type": "string"},
                    "tip": {"type": "string"},
                },
                "required": ["topic", "prompt", "tip"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["questions"],
    "additionalProperties": False,
}


def redact_pii(text: str, *, learner_name: str | None = None) -> dict[str, Any]:
    """Deterministically scrub common PII locally before previewing or sending to Cloud AI."""
    scrubbed = str(text or "")
    counts: dict[str, int] = {}

    def _apply(kind: str, pattern: re.Pattern[str], replacement: str) -> None:
        nonlocal scrubbed
        scrubbed, n = pattern.subn(replacement, scrubbed)
        if n > 0:
            counts[kind] = counts.get(kind, 0) + n

    _apply("email", _PII_EMAIL_RE, "[EMAIL]")
    _apply("url", _PII_URL_RE, "[URL]")
    _apply("phone", _PII_PHONE_RE, "[PHONE]")
    _apply("roll_no", _PII_ROLL_CODE_RE, "[ROLL_NO]")

    scrubbed, labeled_n = _PII_LABELED_ID_RE.subn(r"\1[ROLL_NO]", scrubbed)
    if labeled_n > 0:
        counts["roll_no"] = counts.get("roll_no", 0) + labeled_n

    clean_name = (learner_name or "").strip()
    if len(clean_name) >= 3:
        name_parts = [clean_name] + [part for part in clean_name.split() if len(part) >= 3]
        seen_parts: set[str] = set()
        for part in name_parts:
            key = part.casefold()
            if key in seen_parts:
                continue
            seen_parts.add(key)
            _apply("name", re.compile(r"\b" + re.escape(part) + r"\b", re.I), "[NAME]")

    redactions = [{"kind": k, "count": v} for k, v in counts.items()]
    return {
        "redacted_text": scrubbed,
        "redactions": redactions,
        "total_redacted": sum(counts.values()),
    }


def _schema_for_task(task: AssistTask) -> dict[str, Any]:
    return QUESTIONS_JSON_SCHEMA if task == "generate_questions" else COACHING_JSON_SCHEMA


def _gemini_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Strip additionalProperties for Gemini generationConfig.responseSchema compatibility."""
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    for key, val in schema.items():
        if key == "additionalProperties":
            continue
        if isinstance(val, dict):
            out[key] = _gemini_schema(val)
        elif isinstance(val, list):
            out[key] = [_gemini_schema(item) if isinstance(item, dict) else item for item in val]
        else:
            out[key] = val
    return out


class AIRewriteItem(BaseModel):
    original: str = Field(default="", max_length=600)
    clearer: str = Field(min_length=1, max_length=600)
    why: str = Field(default="", max_length=400)


class AIGeneratedQuestion(BaseModel):
    topic: str = Field(default="Interview prompt", max_length=80)
    prompt: str = Field(min_length=5, max_length=500)
    tip: str = Field(default="Answer with one concrete example from your work.", max_length=240)


class StructuredCoachingPayload(BaseModel):
    strengths: list[str] = Field(default_factory=list)
    clarifications: list[str] = Field(default_factory=list)
    rewrites: list[AIRewriteItem] = Field(default_factory=list)
    followup_question: str = Field(default="", max_length=500)


class StructuredQuestionsPayload(BaseModel):
    questions: list[AIGeneratedQuestion] = Field(default_factory=list)


def _format_structured_response(task: AssistTask, structured: dict[str, Any]) -> str:
    if task == "generate_questions":
        lines = []
        for idx, q in enumerate(structured.get("questions", []), start=1):
            lines.append(f"{idx}. {q['prompt']}")
        return "\n".join(lines).strip()
    parts: list[str] = []
    strengths = structured.get("strengths") or []
    if strengths:
        parts.append("Strengths:\n" + "\n".join(f"- {s}" for s in strengths))
    clarifications = structured.get("clarifications") or []
    if clarifications:
        parts.append("What to clarify:\n" + "\n".join(f"- {c}" for c in clarifications))
    rewrites = structured.get("rewrites") or []
    if rewrites:
        rw_lines = []
        for rw in rewrites:
            rw_lines.append(f"- Clearer: {rw['clearer']}" + (f" ({rw['why']})" if rw.get("why") else ""))
        parts.append("Clearer rewrites:\n" + "\n".join(rw_lines))
    followup = (structured.get("followup_question") or "").strip()
    if followup:
        parts.append(f"Follow-up question:\n- {followup}")
    return "\n\n".join(parts).strip()


def parse_structured_ai_output(raw_text: str, task: AssistTask) -> tuple[str, dict[str, Any] | None]:
    """Validate structured JSON output into typed cards, gracefully falling back to plain text."""
    candidate = (raw_text or "").strip()
    if candidate.startswith("```"):
        candidate = re.sub(r"^```(?:json)?\s*", "", candidate)
        candidate = re.sub(r"\s*```$", "", candidate).strip()
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        return raw_text.strip(), None
    if not isinstance(parsed, dict):
        return raw_text.strip(), None
    try:
        if task == "generate_questions":
            validated = StructuredQuestionsPayload.model_validate(parsed).model_dump()
        else:
            validated = StructuredCoachingPayload.model_validate(parsed).model_dump()
        formatted = _format_structured_response(task, validated) or raw_text.strip()
        return formatted, validated
    except ValidationError:
        return raw_text.strip(), None


class AIProviderError(Exception):
    def __init__(self, status_code: int, public_message: str, code: str = "provider_error") -> None:
        super().__init__(public_message)
        self.status_code = status_code
        self.public_message = public_message
        self.code = code


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _today_iso() -> str:
    return date.today().isoformat()


def _credentials_path(db_path: Path) -> Path:
    return Path(db_path).parent / ".ai_keys.json"


def _read_local_keys(db_path: Path) -> dict[str, str]:
    path = _credentials_path(db_path)
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {k: str(v).strip() for k, v in raw.items() if k in {"gemini", "groq"} and isinstance(v, str) and v.strip()}
    except (OSError, json.JSONDecodeError):
        return {}
    return {}


def _write_local_key(db_path: Path, provider: str, api_key: str) -> None:
    if provider not in {"gemini", "groq"}:
        raise ValueError("Unsupported provider.")
    path = _credentials_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise OSError("Refusing to write credentials through a symlink.")
    keys = _read_local_keys(db_path)
    cleaned = api_key.strip()
    if cleaned:
        keys[provider] = cleaned
    else:
        keys.pop(provider, None)
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    try:
        os.write(fd, json.dumps(keys, indent=2).encode("utf-8"))
    finally:
        os.close(fd)
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)


def _sanitize_base_url(raw_url: str, *, provider: str = "") -> str:
    cleaned = str(raw_url or "").strip().rstrip("/")
    if not cleaned:
        return DEFAULT_BASE_URLS.get(provider, "")
    if not re.match(r'^https?://[A-Za-z0-9._:\[\]-]+(?:/[^\s<>\x22\x27]*)?$', cleaned, re.I):
        raise AIProviderError(400, "Endpoint URL must start with http:// or https:// and contain a valid host.", "invalid_url")
    return cleaned


def _is_loopback_url(url: str) -> bool:
    return bool(re.match(r"^https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?(?:/|$)", str(url or "").strip(), re.I))


def resolve_api_key(db_path: Path, provider: str) -> tuple[str | None, str]:
    env_map = {
        "gemini": "GEMINI_API_KEY",
        "groq": "GROQ_API_KEY",
        "openai_compatible": "OPENAI_COMPAT_API_KEY",
    }
    env_var = env_map.get(provider)
    if env_var:
        env_val = os.environ.get(env_var, "").strip()
        if env_val:
            return env_val, "environment"
    local_keys = _read_local_keys(db_path)
    if local_keys.get(provider):
        return local_keys[provider], "local_file"
    return None, "none"


def initialize_ai_database(db_path: Path) -> None:
    with connect_database(Path(db_path)) as conn:
        conn.executescript(AI_SETTINGS_TABLE)
        tbl_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'ai_settings'"
        ).fetchone()
        ddl = str(tbl_row["sql"] or "") if tbl_row else ""
        if "ollama" not in ddl or "base_url" not in ddl:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(ai_settings)")}
            has_base = "base_url" in cols
            existing = conn.execute("SELECT * FROM ai_settings WHERE id = 1").fetchone()
            conn.execute("DROP TABLE ai_settings")
            conn.executescript(AI_SETTINGS_TABLE)
            if existing is not None:
                conn.execute(
                    """
                    INSERT INTO ai_settings
                        (id, enabled, provider, model, base_url, consent_acknowledged,
                         daily_request_limit, requests_today, requests_date, updated_at)
                    VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        existing["enabled"],
                        existing["provider"],
                        existing["model"],
                        existing["base_url"] if has_base else "",
                        existing["consent_acknowledged"],
                        existing["daily_request_limit"],
                        existing["requests_today"],
                        existing["requests_date"],
                        existing["updated_at"],
                    ),
                )


def load_ai_settings(db_path: Path) -> dict[str, Any]:
    today = _today_iso()
    with connect_database(Path(db_path)) as conn:
        row = conn.execute("SELECT * FROM ai_settings WHERE id = 1").fetchone()
    if row is None:
        settings = {
            "enabled": False,
            "provider": "none",
            "model": "",
            "base_url": "",
            "consent_acknowledged": False,
            "daily_request_limit": 25,
            "requests_today": 0,
            "requests_date": today,
            "updated_at": None,
        }
    else:
        req_today = int(row["requests_today"]) if row["requests_date"] == today else 0
        raw_base = row["base_url"] if "base_url" in row.keys() else ""
        settings = {
            "enabled": bool(row["enabled"]),
            "provider": row["provider"],
            "model": row["model"] or DEFAULT_MODELS.get(row["provider"], ""),
            "base_url": raw_base or DEFAULT_BASE_URLS.get(row["provider"], ""),
            "consent_acknowledged": bool(row["consent_acknowledged"]),
            "daily_request_limit": int(row["daily_request_limit"]),
            "requests_today": req_today,
            "requests_date": today,
            "updated_at": row["updated_at"],
        }
    active_provider = settings["provider"]
    key_val, key_source = (
        resolve_api_key(db_path, active_provider)
        if active_provider in {"gemini", "groq", "openai_compatible"}
        else (None, "none")
    )
    gemini_key, gemini_src = resolve_api_key(db_path, "gemini")
    groq_key, groq_src = resolve_api_key(db_path, "groq")
    compat_key, compat_src = resolve_api_key(db_path, "openai_compatible")
    is_local_only = active_provider == "ollama" and _is_loopback_url(settings["base_url"] or DEFAULT_BASE_URLS["ollama"])
    return {
        **settings,
        "has_api_key": bool(key_val) or active_provider == "ollama",
        "key_source": "not_required" if active_provider == "ollama" else key_source,
        "is_local_only": is_local_only,
        "providers": {
            "gemini": {"default_model": DEFAULT_MODELS["gemini"], "has_key": bool(gemini_key), "key_source": gemini_src, "requires_key": True},
            "groq": {"default_model": DEFAULT_MODELS["groq"], "has_key": bool(groq_key), "key_source": groq_src, "requires_key": True},
            "ollama": {"default_model": DEFAULT_MODELS["ollama"], "default_base_url": DEFAULT_BASE_URLS["ollama"], "has_key": True, "key_source": "not_required", "requires_key": False},
            "openai_compatible": {"default_model": DEFAULT_MODELS["openai_compatible"], "default_base_url": DEFAULT_BASE_URLS["openai_compatible"], "has_key": bool(compat_key), "key_source": compat_src, "requires_key": False},
        },
        "privacy_notice": (
            "AI coaching is strictly optional. Local Ollama on 127.0.0.1 keeps 100% of text on this device; "
            "cloud or LAN endpoints redact common PII locally before preview and send only confirmed text. Raw audio is never sent."
        ),
    }


def _http_post_json(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float = REQUEST_TIMEOUT_SECONDS) -> tuple[int, dict[str, Any]]:
    try:
        import httpx  # type: ignore

        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, headers=headers, json=payload)
            try:
                data = resp.json()
            except Exception:
                data = {}
            return resp.status_code, data if isinstance(data, dict) else {}
    except ImportError:
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
            try:
                parsed = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                parsed = {}
            return exc.code, parsed if isinstance(parsed, dict) else {}


def _http_get_json(url: str, headers: dict[str, str] | None = None, timeout: float = 5.0) -> tuple[int, dict[str, Any]]:
    req_headers = {"Accept": "application/json", **(headers or {})}
    try:
        import httpx  # type: ignore

        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url, headers=req_headers)
            try:
                data = resp.json()
            except Exception:
                data = {}
            return resp.status_code, data if isinstance(data, dict) else {}
    except ImportError:
        req = urllib.request.Request(url, headers=req_headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            return exc.code, {}


def _map_provider_http_error(provider: str, status_code: int) -> AIProviderError:
    labels = {
        "gemini": "Google Gemini",
        "groq": "Groq",
        "ollama": "Local Ollama",
        "openai_compatible": "OpenAI-Compatible Endpoint",
    }
    label = labels.get(provider, provider)
    if status_code in (401, 403):
        return AIProviderError(
            401,
            f"{label} rejected the configured API key. Check your key in Profile -> Cloud AI or continue with offline feedback.",
            "invalid_key",
        )
    if status_code == 429:
        return AIProviderError(
            429,
            f"{label} rate limit or free-tier quota was reached. Local deterministic feedback remains available offline.",
            "quota_exceeded",
        )
    if status_code == 404:
        return AIProviderError(
            400,
            f"The configured {label} model was not found or is no longer supported. Update the model name in Cloud AI settings.",
            "unsupported_model",
        )
    if status_code >= 500:
        return AIProviderError(
            502,
            f"{label} is temporarily unavailable (HTTP {status_code}). Local offline features continue working normally.",
            "provider_outage",
        )
    return AIProviderError(
        502,
        f"{label} could not process this request (HTTP {status_code}). You can continue offline.",
        "provider_error",
    )


def call_cloud_provider(
    provider: str,
    model: str,
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    *,
    response_schema: dict[str, Any] | None = None,
    base_url: str = "",
    http_post=_http_post_json,
) -> str:
    chosen_model = (model or DEFAULT_MODELS.get(provider, "")).strip()
    if not chosen_model:
        raise AIProviderError(400, "Choose a model name before sending an AI request.", "missing_model")
    if provider in {"gemini", "groq"} and not api_key:
        raise AIProviderError(400, "No API key is configured for the selected provider.", "missing_key")

    if provider == "gemini":
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{chosen_model}:generateContent"
        headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
        gen_cfg: dict[str, Any] = {"temperature": 0.35, "maxOutputTokens": 900}
        if response_schema is not None:
            gen_cfg["responseMimeType"] = "application/json"
            gen_cfg["responseSchema"] = _gemini_schema(response_schema)
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_cfg,
        }
    elif provider == "groq":
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
        payload = {
            "model": chosen_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.35,
            "max_tokens": 900,
        }
        if response_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "prepped_structured_coaching",
                    "strict": True,
                    "schema": response_schema,
                },
            }
    elif provider == "ollama":
        root_url = _sanitize_base_url(base_url, provider="ollama")
        url = f"{root_url}/api/chat"
        headers = {"Content-Type": "application/json"}
        payload = {
            "model": chosen_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": {"temperature": 0.35, "num_predict": 700},
        }
        if response_schema is not None:
            payload["format"] = response_schema
    elif provider == "openai_compatible":
        root_url = _sanitize_base_url(base_url, provider="openai_compatible")
        url = root_url if root_url.endswith("/chat/completions") else f"{root_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload = {
            "model": chosen_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.35,
            "max_tokens": 900,
        }
        if response_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "prepped_structured_coaching",
                    "strict": True,
                    "schema": response_schema,
                },
            }
    else:
        raise AIProviderError(400, "AI provider is disabled.", "disabled")

    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            status_code, data = http_post(url, headers, payload, REQUEST_TIMEOUT_SECONDS)
        except TimeoutError as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(0.3)
                continue
            raise AIProviderError(504, "The cloud AI request timed out. Local offline feedback remains available.", "timeout") from exc
        except Exception as exc:
            last_exc = exc
            logger.warning("Cloud AI network error for provider=%s (%s)", provider, type(exc).__name__)
            raise AIProviderError(503, "Could not reach the cloud AI provider. Check your connection or continue offline.", "network_error") from exc

        if status_code in (502, 503) and attempt == 0:
            time.sleep(0.4)
            continue
        if status_code >= 400:
            raise _map_provider_http_error(provider, status_code)

        text = ""
        if provider == "gemini":
            candidates = data.get("candidates") or []
            if candidates and isinstance(candidates[0], dict):
                parts = (candidates[0].get("content") or {}).get("parts") or []
                text = "\n".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()
        elif provider == "ollama":
            msg = data.get("message")
            if isinstance(msg, dict):
                text = str(msg.get("content", "")).strip()
            if not text and isinstance(data.get("response"), str):
                text = data["response"].strip()
        else:
            choices = data.get("choices") or []
            if choices and isinstance(choices[0], dict):
                text = str((choices[0].get("message") or {}).get("content", "")).strip()
        if not text:
            raise AIProviderError(502, "The cloud AI provider returned an empty response. Try again or use local feedback.", "empty_response")
        return text

    raise AIProviderError(503, "Cloud AI is currently unavailable. Continue with offline practice.", "network_error") from last_exc


def _build_task_prompts(task: AssistTask, content: str, context: str) -> tuple[str, str]:
    if task == "generate_questions":
        system = (
            "You are a calm, respectful engineering placement coach for college students. "
            "Return strict JSON matching the provided schema with 5 tailored interview questions grounded strictly in the learner's notes. "
            "Never assign scores, CEFR levels, or hiring predictions."
        )
        user = f"Learner background / project material:\n{content}\n\nGenerate 5 practical interview questions with topic and one short tip each."
        return system, user

    system = (
        "You are a calm, encouraging English and engineering placement coach for college students. "
        "Be concrete, brief, and honest. Never assign CEFR levels, numeric scores, or placement predictions. "
        "Return strict JSON matching the provided schema: strengths (1-3 items), clarifications (max 3 items), "
        "rewrites (1-2 objects with original, clearer, why), and one realistic followup_question."
    )
    if task == "transcript_feedback":
        user = f"Prompt context: {context or 'Project explanation'}\n\nLearner transcript:\n{content}\n\nGive specific phrasing/clarity coaching and 1-2 clearer spoken rewrites."
    elif task == "project_feedback":
        user = f"Project notes ({context or 'Student project'}):\n{content}\n\nReview clarity of Problem, Role, Trade-offs, and Outcome, with 1-2 sharper phrasings and a realistic follow-up question."
    else:
        user = f"Interview question: {context or 'General placement question'}\n\nLearner answer:\n{content}\n\nGive concise coaching on clarity, 1-2 sharper spoken rewrites, and one realistic follow-up question."
    return system, user


class AIConfigUpdate(BaseModel):
    enabled: bool = False
    provider: ProviderName = "none"
    model: str = Field(default="", max_length=120)
    base_url: str = Field(default="", max_length=240)
    consent_acknowledged: bool = False
    daily_request_limit: int = Field(default=25, ge=1, le=200)


class AIKeyUpdate(BaseModel):
    provider: Literal["gemini", "groq", "openai_compatible"]
    api_key: str = Field(default="", max_length=300)


class AIRedactRequest(BaseModel):
    text: str = Field(default="", max_length=MAX_INPUT_CHARS)
    learner_name: str | None = Field(default=None, max_length=120)


class AIAssistRequest(BaseModel):
    task: AssistTask
    content: str = Field(min_length=5, max_length=MAX_INPUT_CHARS)
    context: str = Field(default="", max_length=600)
    consent_confirmed: bool = False


def _declared_learner_name(db_path: Path) -> str | None:
    try:
        with connect_database(Path(db_path)) as conn:
            row = conn.execute("SELECT display_name FROM learner_profile WHERE id = 1").fetchone()
            if row and row["display_name"]:
                return str(row["display_name"])
    except Exception:
        return None
    return None


def create_ai_router(db_path: Path, *, http_post=_http_post_json, http_get=_http_get_json) -> APIRouter:
    router = APIRouter(prefix="/api/ai", tags=["ai"])
    response_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
    cache_lock = threading.Lock()

    @router.get("/config")
    def get_ai_config() -> dict[str, Any]:
        return {"ai": load_ai_settings(Path(db_path))}

    @router.put("/config")
    def update_ai_config(payload: AIConfigUpdate) -> dict[str, Any]:
        now = _now()
        today = _today_iso()
        model = payload.model.strip() or DEFAULT_MODELS.get(payload.provider, "")
        try:
            clean_url = (
                _sanitize_base_url(payload.base_url, provider=payload.provider)
                if payload.provider in {"ollama", "openai_compatible"}
                else ""
            )
        except AIProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.public_message) from exc
        with connect_database(Path(db_path)) as conn:
            existing = conn.execute("SELECT requests_today, requests_date FROM ai_settings WHERE id = 1").fetchone()
            req_today = int(existing["requests_today"]) if (existing and existing["requests_date"] == today) else 0
            conn.execute(
                """
                INSERT INTO ai_settings
                    (id, enabled, provider, model, base_url, consent_acknowledged, daily_request_limit,
                     requests_today, requests_date, updated_at)
                VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    enabled = excluded.enabled,
                    provider = excluded.provider,
                    model = excluded.model,
                    base_url = excluded.base_url,
                    consent_acknowledged = excluded.consent_acknowledged,
                    daily_request_limit = excluded.daily_request_limit,
                    updated_at = excluded.updated_at
                """,
                (
                    int(payload.enabled), payload.provider, model, clean_url,
                    int(payload.consent_acknowledged), payload.daily_request_limit,
                    req_today, today, now,
                ),
            )
        return {"ai": load_ai_settings(Path(db_path))}

    @router.get("/ollama/models")
    def discover_ollama_models(base_url: str = "") -> dict[str, Any]:
        cfg = load_ai_settings(Path(db_path))
        target = base_url.strip() or (cfg["base_url"] if cfg["provider"] == "ollama" else "") or DEFAULT_BASE_URLS["ollama"]
        try:
            clean_root = _sanitize_base_url(target, provider="ollama")
        except AIProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.public_message) from exc
        try:
            status_code, data = http_get(f"{clean_root}/api/tags", timeout=3.5)
        except Exception:
            return {
                "reachable": False,
                "base_url": clean_root,
                "models": [],
                "recommended_for_8gb": ["qwen2.5:1.5b", "llama3.2:1b"],
                "note": "Local Ollama is not running on this endpoint. That's completely fine — Prepped's offline deterministic coaching or cloud providers (Gemini/Groq/OpenRouter) work without Ollama.",
            }
        if status_code >= 400:
            return {
                "reachable": False,
                "base_url": clean_root,
                "models": [],
                "recommended_for_8gb": ["qwen2.5:1.5b", "llama3.2:1b"],
                "note": f"Ollama endpoint returned HTTP {status_code}.",
            }
        raw_models = data.get("models") if isinstance(data, dict) else []
        models: list[dict[str, Any]] = []
        for item in raw_models if isinstance(raw_models, list) else []:
            if isinstance(item, dict) and item.get("name"):
                size_bytes = int(item.get("size") or 0)
                models.append({
                    "name": str(item["name"]),
                    "size_gb": round(size_bytes / (1024**3), 2) if size_bytes else None,
                })
        return {
            "reachable": True,
            "base_url": clean_root,
            "models": models,
            "recommended_for_8gb": ["qwen2.5:1.5b", "llama3.2:1b"],
            "note": f"Connected to Ollama ({len(models)} installed model(s)). Tip: on 8GB RAM laptops, prefer 1B–1.5B models like qwen2.5:1.5b.",
        }

    @router.post("/key")
    def save_ai_key(payload: AIKeyUpdate) -> dict[str, Any]:
        _write_local_key(Path(db_path), payload.provider, payload.api_key)
        return {
            "saved": bool(payload.api_key.strip()),
            "provider": payload.provider,
            "ai": load_ai_settings(Path(db_path)),
        }

    @router.post("/redact")
    def redact_preview(payload: AIRedactRequest) -> dict[str, Any]:
        name = payload.learner_name if payload.learner_name is not None else _declared_learner_name(Path(db_path))
        return redact_pii(payload.text, learner_name=name)

    @router.post("/test")
    def test_ai_connection() -> dict[str, Any]:
        cfg = load_ai_settings(Path(db_path))
        if cfg["provider"] not in ACTIVE_PROVIDERS:
            raise HTTPException(status_code=400, detail="Select a provider (Gemini, Groq, Ollama, or OpenAI-Compatible) before testing.")
        api_key, _ = resolve_api_key(Path(db_path), cfg["provider"])
        if cfg["provider"] in {"gemini", "groq"} and not api_key:
            raise HTTPException(status_code=400, detail="Configure an API key (via environment variable or local key field) first.")
        try:
            reply = call_cloud_provider(
                cfg["provider"],
                cfg["model"],
                api_key or "",
                "Reply with exactly: Connection verified.",
                "Ping.",
                base_url=cfg.get("base_url", ""),
                http_post=http_post,
            )
        except AIProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.public_message) from exc
        return {"ok": True, "provider": cfg["provider"], "model": cfg["model"], "preview": reply[:120]}

    @router.post("/assist")
    def request_ai_assist(payload: AIAssistRequest) -> dict[str, Any]:
        if payload.consent_confirmed is not True:
            raise HTTPException(
                status_code=400,
                detail="Explicit consent is required before sending learner text to an AI provider.",
            )
        cfg = load_ai_settings(Path(db_path))
        if not cfg["enabled"] or cfg["provider"] not in ACTIVE_PROVIDERS:
            raise HTTPException(
                status_code=400,
                detail="Optional AI coaching is currently off. Enable it in Settings -> AI Coaching or continue with offline feedback.",
            )
        api_key, _ = resolve_api_key(Path(db_path), cfg["provider"])
        if cfg["provider"] in {"gemini", "groq"} and not api_key:
            raise HTTPException(
                status_code=400,
                detail="No API key is configured for the selected cloud AI provider. Add a key or continue offline.",
            )

        clean_content = payload.content.strip()
        clean_context = payload.context.strip()
        norm_key_input = "|".join([
            cfg["provider"],
            cfg["model"],
            payload.task,
            " ".join(clean_content.split()),
            " ".join(clean_context.split()),
        ])
        cache_key = hashlib.sha256(norm_key_input.encode("utf-8")).hexdigest()
        with cache_lock:
            cached_entry = response_cache.get(cache_key)
            if cached_entry is not None:
                response_cache.move_to_end(cache_key)
                return {
                    **cached_entry,
                    "cached": True,
                    "requests_today": cfg["requests_today"],
                    "daily_request_limit": cfg["daily_request_limit"],
                }

        if cfg["requests_today"] >= cfg["daily_request_limit"]:
            raise HTTPException(
                status_code=429,
                detail=f"You reached your local daily cloud AI cap ({cfg['daily_request_limit']} requests). Local offline practice remains fully available.",
            )

        system_prompt, user_prompt = _build_task_prompts(payload.task, clean_content, clean_context)
        schema = _schema_for_task(payload.task)
        try:
            raw_text = call_cloud_provider(
                cfg["provider"],
                cfg["model"],
                api_key or "",
                system_prompt,
                user_prompt,
                response_schema=schema,
                base_url=cfg.get("base_url", ""),
                http_post=http_post,
            )
        except AIProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.public_message) from exc

        formatted_text, structured = parse_structured_ai_output(raw_text, payload.task)

        today = _today_iso()
        with connect_database(Path(db_path)) as conn:
            conn.execute(
                "UPDATE ai_settings SET requests_today = CASE WHEN requests_date = ? THEN requests_today + 1 ELSE 1 END, requests_date = ?, updated_at = ? WHERE id = 1",
                (today, today, _now()),
            )
        updated = load_ai_settings(Path(db_path))
        result = {
            "provider": cfg["provider"],
            "model": cfg["model"],
            "task": payload.task,
            "response": formatted_text,
            "structured": structured,
            "cached": False,
            "requests_today": updated["requests_today"],
            "daily_request_limit": updated["daily_request_limit"],
            "note": "Generated by your configured cloud AI provider after explicit consent. Review critically; this is not a graded assessment.",
        }
        with cache_lock:
            response_cache[cache_key] = result
            while len(response_cache) > RESPONSE_CACHE_MAX_ENTRIES:
                response_cache.popitem(last=False)
        return result

    return router
