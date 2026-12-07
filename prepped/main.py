"""FastAPI entry point for the Prepped local practice application."""
from __future__ import annotations

import ipaddress
import json
import os
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from prepped.database import connect_database, initialize_database
from prepped.career import create_career_router, initialize_career_database
from prepped.feedback import build_feedback
from prepped.profile import create_profile_router
from prepped.learning import DEFAULT_CURRICULUM_PATH, create_learning_router
from prepped.content_lint import validate_content_bundle
from prepped.memory import create_memory_router
from prepped.progress import create_progress_router, initialize_progress_database
from prepped.intelligence import create_intelligence_router, initialize_intelligence_database
from prepped.portability import create_portability_router
from prepped.preferences import create_preferences_router, initialize_preferences_database
from prepped.career_prep import create_career_prep_router, initialize_career_prep_database
from prepped.ai_provider import create_ai_router, initialize_ai_database
from prepped.realworld import create_realworld_router, initialize_realworld_database
from prepped.voice_screening import create_voice_screening_router, initialize_voice_screening_database
from prepped.study_library import create_study_library_router, initialize_study_library_database
from prepped.programs import create_programs_router, initialize_programs_database
from prepped.diagnostic_mistakes import create_diagnostic_mistakes_router, initialize_diagnostic_database
from prepped.sme_governance import create_sme_governance_router, initialize_sme_governance_database
from prepped.speaking_analytics import compare_attempts
from prepped.scenarios import DEFAULT_SCENARIO_PATH, ScenarioValidationError, list_scenarios, load_scenario, load_scenario_by_id
from prepped.security import RequestSizeLimitMiddleware
from prepped.voice import VoiceService, build_voice_service
from prepped.runtime import bundle_root, default_db_path
from prepped.voice.routes import create_voice_router


ROOT = bundle_root()
DEFAULT_DB_PATH = default_db_path()
INDEX_PATH = ROOT / "static" / "index.html"
SCENARIO_ID = "project-explanation"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SessionStartRequest(BaseModel):
    scenario_id: str | None = Field(default=None, max_length=120)


class AnswerSubmission(BaseModel):
    question_id: str = Field(min_length=1, max_length=120)
    answer_text: str = Field(max_length=6000)
    speaking_duration_seconds: float | None = Field(default=None, ge=0, le=3600)
    pause_count: int | None = Field(default=None, ge=0, le=500)
    silence_seconds: float | None = Field(default=None, ge=0, le=3600)


def _session_from_row(row: sqlite3.Row) -> dict[str, Any]:
    session = dict(row)
    try:
        session["scenario"] = json.loads(session.pop("scenario_json"))
        session["rubric"] = json.loads(session.pop("rubric_json"))
    except (TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail="Saved session configuration is unreadable.") from exc
    return session


def _get_session(connection: sqlite3.Connection, session_id: str) -> dict[str, Any]:
    row = connection.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Practice session not found.")
    return _session_from_row(row)


def _get_answers(connection: sqlite3.Connection, session_id: str) -> list[dict[str, Any]]:
    rows = connection.execute(
        "SELECT id, session_id, question_id, answer_text, position, created_at, "
        "speaking_duration_seconds, pause_count, silence_seconds "
        "FROM answers WHERE session_id = ? ORDER BY position",
        (session_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _session_view(session: dict[str, Any], answers: list[dict[str, Any]]) -> dict[str, Any]:
    questions = session["scenario"].get("questions", [])
    answered_ids = {answer["question_id"] for answer in answers}
    next_question = next((q for q in questions if q["id"] not in answered_ids), None)
    return {
        "id": session["id"],
        "scenario_id": session["scenario_id"],
        "scenario_version": session["scenario_version"],
        "scenario_title": session["scenario"].get("title", "Practice session"),
        "status": session["status"],
        "created_at": session["created_at"],
        "completed_at": session["completed_at"],
        "attempt_group_id": session["attempt_group_id"],
        "attempt_number": session["attempt_number"],
        "question_count": len(questions),
        "answered_count": len(answers),
        "current_question": next_question,
        "answers": answers,
    }


def create_app(
    db_path: Path = DEFAULT_DB_PATH,
    scenario_path: Path = DEFAULT_SCENARIO_PATH,
    voice_service: VoiceService | None = None,
    curriculum_path: Path = DEFAULT_CURRICULUM_PATH,
) -> FastAPI:
    """Build an app with injectable local paths and voice engines for tests."""

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        initialize_database(Path(db_path))
        initialize_career_database(Path(db_path))
        initialize_progress_database(Path(db_path))
        initialize_intelligence_database(Path(db_path))
        initialize_preferences_database(Path(db_path))
        initialize_career_prep_database(Path(db_path))
        initialize_ai_database(Path(db_path))
        initialize_realworld_database(Path(db_path))
        initialize_voice_screening_database(Path(db_path))
        initialize_study_library_database(Path(db_path))
        initialize_programs_database(Path(db_path))
        initialize_diagnostic_database(Path(db_path))
        initialize_sme_governance_database(Path(db_path))
        with connect_database(Path(db_path)) as ver_conn:
            ver_conn.execute("PRAGMA user_version = 7")
        validate_content_bundle(Path(curriculum_path))
        yield

    application = FastAPI(
        title="Prepped",
        description="A local-first, voice-enabled scenario practice prototype.",
        version="0.3.0",
        lifespan=lifespan,
    )
    @application.middleware("http")
    async def local_security_headers(request, call_next):
        host_header = request.headers.get("host", "")
        try:
            parsed_host = urlsplit("//" + host_header)
            hostname = parsed_host.hostname
            # Accessing .port validates malformed/out-of-range ports as well.
            parsed_host.port
            valid_host_authority = (
                bool(parsed_host.netloc)
                and parsed_host.netloc == host_header
                and parsed_host.username is None
                and parsed_host.password is None
                and not parsed_host.path
                and not parsed_host.query
                and not parsed_host.fragment
            )
        except ValueError:
            return PlainTextResponse("Invalid local Host header.", status_code=400)

        loopback_host = valid_host_authority and hostname in {"127.0.0.1", "localhost", "::1"}
        in_process_test = (
            valid_host_authority
            and hostname == "testserver"
            and request.client is not None
            and request.client.host == "testclient"
        )
        loopback_peer = False
        private_lan_peer = False
        if request.client is not None:
            try:
                peer_ip = ipaddress.ip_address(request.client.host)
                loopback_peer = peer_ip.is_loopback
                private_lan_peer = peer_ip.is_private and not peer_ip.is_global
            except ValueError:
                loopback_peer = False
                private_lan_peer = False

        allow_lan = os.environ.get("PREPPED_ALLOW_LAN", "").strip().lower() in {"1", "true", "yes"}
        lan_allowed = False
        if allow_lan and valid_host_authority and (loopback_peer or private_lan_peer) and hostname:
            extra_hosts = {
                h.strip().lower()
                for h in os.environ.get("PREPPED_ALLOWED_HOSTS", "").split(",")
                if h.strip()
            }
            host_is_private_ip = False
            try:
                hip = ipaddress.ip_address(hostname)
                host_is_private_ip = hip.is_loopback or (hip.is_private and not hip.is_global)
            except ValueError:
                host_is_private_ip = False
            lan_allowed = (
                loopback_host
                or host_is_private_ip
                or hostname.lower().endswith(".local")
                or hostname.lower() in extra_hosts
            )

        # A spoofed loopback Host is not enough if Uvicorn is accidentally
        # exposed on a wildcard/LAN interface: require a loopback TCP peer
        # unless PREPPED_ALLOW_LAN=1 is explicitly set for a college lab LAN.
        if not (loopback_host and loopback_peer) and not in_process_test and not lan_allowed:
            return PlainTextResponse("Prepped accepts local connections only.", status_code=400)

        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if origin:
                try:
                    parsed_origin = urlsplit(origin)
                    parsed_origin.port
                    valid_origin = (
                        parsed_origin.scheme in {"http", "https"}
                        and parsed_origin.scheme == request.url.scheme
                        and bool(parsed_origin.hostname)
                        and parsed_origin.username is None
                        and parsed_origin.password is None
                        and not parsed_origin.path
                        and not parsed_origin.query
                        and not parsed_origin.fragment
                        and parsed_origin.netloc.lower() == host_header.lower()
                    )
                except ValueError:
                    valid_origin = False
                if not valid_origin:
                    return PlainTextResponse("Cross-origin state changes are not allowed.", status_code=403)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(self), geolocation=()")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path == "/" or request.url.path.startswith("/static/"):
            # Revalidate checkout-served HTML/assets so browser caches cannot
            # pin an old JS/CSS file after a local git pull.
            response.headers["Cache-Control"] = "no-cache"
        return response

    application.add_middleware(RequestSizeLimitMiddleware)

    application.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    application.include_router(create_voice_router(voice_service or build_voice_service()))
    application.include_router(create_profile_router(Path(db_path)))
    application.include_router(create_learning_router(Path(db_path), Path(curriculum_path)))
    application.include_router(create_memory_router(Path(db_path)))
    application.include_router(create_progress_router(Path(db_path), Path(curriculum_path)))
    application.include_router(create_intelligence_router(Path(db_path), Path(curriculum_path)))
    application.include_router(create_portability_router(Path(db_path)))
    application.include_router(create_career_router(Path(db_path)))
    application.include_router(create_preferences_router(Path(db_path)))
    application.include_router(create_career_prep_router(Path(db_path)))
    application.include_router(create_ai_router(Path(db_path)))
    application.include_router(create_realworld_router(Path(db_path)))
    application.include_router(create_voice_screening_router(Path(db_path)))
    application.include_router(create_study_library_router(Path(db_path)))
    application.include_router(create_programs_router(Path(db_path)))
    application.include_router(create_diagnostic_mistakes_router(Path(db_path)))
    application.include_router(create_sme_governance_router(Path(db_path)))

    @application.get("/", include_in_schema=False)
    def home() -> FileResponse:
        return FileResponse(INDEX_PATH)

    @application.get("/manifest.webmanifest", include_in_schema=False)
    def web_manifest() -> FileResponse:
        return FileResponse(
            ROOT / "static" / "manifest.webmanifest",
            media_type="application/manifest+json",
            headers={"Cache-Control": "no-cache"},
        )

    @application.get("/sw.js", include_in_schema=False)
    def service_worker() -> FileResponse:
        return FileResponse(
            ROOT / "static" / "sw.js",
            media_type="application/javascript",
            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
        )

    @application.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "application": "Prepped"}

    @application.get("/api/ready")
    def readiness() -> dict[str, Any]:
        try:
            with connect_database(Path(db_path)) as connection:
                integrity = connection.execute("PRAGMA quick_check").fetchone()[0]
                required = {"sessions", "answers", "learner_profile", "learning_attempts",
                            "learning_events", "learning_memory", "learning_memory_reviews",
                            "career_sessions", "career_turns", "learner_goals", "recommendation_dismissals", "adaptive_plans", "adaptive_plan_items", "learner_preferences", "learner_projects", "mock_interviews", "ai_settings"}
                existing = {row["name"] for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )}
                if integrity != "ok" or not required.issubset(existing):
                    raise RuntimeError("Database check failed.")
            validate_content_bundle(Path(curriculum_path))
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Local data or curriculum is not ready. Check the local application files.") from exc
        return {"status": "ready", "application": "Prepped", "database": "ok", "curriculum": "ok"}

    @application.get("/api/scenarios")
    def all_scenarios() -> dict[str, Any]:
        items = list_scenarios(default_path=Path(scenario_path))
        return {
            "scenarios": [
                {
                    "id": item["id"],
                    "version": item["version"],
                    "title": item["title"],
                    "description": item["description"],
                    "role": item["role"],
                    "estimated_minutes": item.get("estimated_minutes", 6),
                    "question_count": len(item.get("questions", [])),
                }
                for item in items
            ],
            "count": len(items),
        }

    @application.get("/api/scenarios/project-explanation")
    def project_explanation_scenario() -> dict[str, Any]:
        try:
            return load_scenario(Path(scenario_path))
        except ScenarioValidationError as exc:
            raise HTTPException(status_code=500, detail=f"Scenario configuration error: {exc}") from exc

    @application.get("/api/scenarios/{scenario_id}")
    def get_scenario_by_id(scenario_id: str) -> dict[str, Any]:
        try:
            return load_scenario_by_id(scenario_id, default_path=Path(scenario_path))
        except ScenarioValidationError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @application.post("/api/sessions", status_code=201)
    def start_session(payload: SessionStartRequest | None = Body(default=None)) -> dict[str, Any]:
        requested_id = payload.scenario_id if payload else None
        try:
            if requested_id:
                scenario = load_scenario_by_id(requested_id, default_path=Path(scenario_path))
            else:
                scenario = load_scenario(Path(scenario_path))
        except ScenarioValidationError as exc:
            status_code = 404 if requested_id else 500
            raise HTTPException(status_code=status_code, detail=f"Scenario configuration error: {exc}") from exc

        session_id = str(uuid4())
        created_at = _now()
        with connect_database(Path(db_path)) as connection:
            connection.execute(
                """
                INSERT INTO sessions
                    (id, scenario_id, scenario_version, status, created_at, completed_at,
                     scenario_json, rubric_json, attempt_group_id, attempt_number)
                VALUES (?, ?, ?, 'in_progress', ?, NULL, ?, ?, ?, 1)
                """,
                (
                    session_id, scenario["id"], scenario["version"], created_at,
                    json.dumps(scenario, ensure_ascii=False),
                    json.dumps(scenario["rubric"], ensure_ascii=False),
                    session_id,
                ),
            )
            session = _get_session(connection, session_id)
            return _session_view(session, [])

    @application.get("/api/sessions")
    def list_sessions() -> dict[str, Any]:
        with connect_database(Path(db_path)) as connection:
            rows = connection.execute(
                """
                SELECT id, scenario_id, scenario_version, status, created_at, completed_at,
                       attempt_group_id, attempt_number
                FROM sessions ORDER BY created_at DESC LIMIT 100
                """
            ).fetchall()
        return {"sessions": [dict(row) for row in rows]}

    @application.get("/api/sessions/{session_id}")
    def get_session(session_id: str) -> dict[str, Any]:
        with connect_database(Path(db_path)) as connection:
            session = _get_session(connection, session_id)
            answers = _get_answers(connection, session_id)
            return _session_view(session, answers)

    @application.post("/api/sessions/{session_id}/answers")
    def submit_answer(session_id: str, submission: AnswerSubmission) -> dict[str, Any]:
        with connect_database(Path(db_path)) as connection:
            session = _get_session(connection, session_id)
            if session["status"] != "in_progress":
                raise HTTPException(status_code=409, detail="This session is not accepting answers.")

            answers = _get_answers(connection, session_id)
            questions = session["scenario"].get("questions", [])
            if len(answers) >= len(questions):
                raise HTTPException(status_code=409, detail="All questions have already been answered.")

            expected_question = questions[len(answers)]
            if submission.question_id != expected_question["id"]:
                raise HTTPException(
                    status_code=409,
                    detail="Answer the current question before moving to the next one.",
                )

            connection.execute(
                """
                INSERT INTO answers
                    (id, session_id, question_id, answer_text, position, created_at,
                     speaking_duration_seconds, pause_count, silence_seconds)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid4()), session_id, submission.question_id,
                    submission.answer_text.strip(), len(answers), _now(),
                    submission.speaking_duration_seconds, submission.pause_count, submission.silence_seconds,
                ),
            )
            updated_answers = _get_answers(connection, session_id)
            completed_at = None
            if len(updated_answers) == len(questions):
                completed_at = _now()
                connection.execute(
                    "UPDATE sessions SET status = 'completed', completed_at = ? WHERE id = ?",
                    (completed_at, session_id),
                )
                session = _get_session(connection, session_id)
            return _session_view(session, updated_answers)

    @application.post("/api/sessions/{session_id}/cancel")
    def cancel_session(session_id: str) -> dict[str, str]:
        with connect_database(Path(db_path)) as connection:
            session = _get_session(connection, session_id)
            if session["status"] != "in_progress":
                raise HTTPException(status_code=409, detail="Only an in-progress session can be cancelled.")
            connection.execute(
                "UPDATE sessions SET status = 'cancelled' WHERE id = ?",
                (session_id,),
            )
        return {"id": session_id, "status": "cancelled"}

    @application.get("/api/sessions/{session_id}/feedback")
    def session_feedback(session_id: str) -> dict[str, Any]:
        with connect_database(Path(db_path)) as connection:
            session = _get_session(connection, session_id)
            if session["status"] != "completed":
                raise HTTPException(status_code=409, detail="Finish all questions before viewing feedback.")
            answers = _get_answers(connection, session_id)
            return build_feedback(session, answers)

    @application.get("/api/sessions/{session_id}/comparison")
    def session_comparison(session_id: str) -> dict[str, Any]:
        with connect_database(Path(db_path)) as connection:
            current_session = _get_session(connection, session_id)
            if current_session["status"] != "completed":
                raise HTTPException(status_code=409, detail="Finish all questions before comparing attempts.")
            current_answers = _get_answers(connection, session_id)
            current_fb = build_feedback(current_session, current_answers)
            prev_row = connection.execute(
                """
                SELECT * FROM sessions
                WHERE attempt_group_id = ? AND status = 'completed' AND attempt_number < ?
                ORDER BY attempt_number DESC LIMIT 1
                """,
                (current_session["attempt_group_id"], current_session["attempt_number"]),
            ).fetchone()
            if prev_row is None:
                return {"has_previous": False, "comparison": None}
            prev_session = _session_from_row(prev_row)
            prev_answers = _get_answers(connection, prev_session["id"])
            prev_fb = build_feedback(prev_session, prev_answers)
            return {"has_previous": True, "comparison": compare_attempts(prev_fb, current_fb)}

    @application.post("/api/sessions/{session_id}/retry", status_code=201)
    def retry_session(session_id: str) -> dict[str, Any]:
        with connect_database(Path(db_path)) as connection:
            previous = _get_session(connection, session_id)
            if previous["status"] != "completed":
                raise HTTPException(status_code=409, detail="Complete this session before starting a retry.")
            next_attempt = connection.execute(
                "SELECT COALESCE(MAX(attempt_number), 0) + 1 AS next_attempt "
                "FROM sessions WHERE attempt_group_id = ?",
                (previous["attempt_group_id"],),
            ).fetchone()["next_attempt"]
            new_id = str(uuid4())
            created_at = _now()
            connection.execute(
                """
                INSERT INTO sessions
                    (id, scenario_id, scenario_version, status, created_at, completed_at,
                     scenario_json, rubric_json, attempt_group_id, attempt_number)
                VALUES (?, ?, ?, 'in_progress', ?, NULL, ?, ?, ?, ?)
                """,
                (
                    new_id, previous["scenario_id"], previous["scenario_version"], created_at,
                    json.dumps(previous["scenario"], ensure_ascii=False),
                    json.dumps(previous["rubric"], ensure_ascii=False),
                    previous["attempt_group_id"], next_attempt,
                ),
            )
            session = _get_session(connection, new_id)
            return _session_view(session, [])

    @application.delete("/api/sessions/{session_id}", status_code=204)
    def delete_session(session_id: str) -> None:
        with connect_database(Path(db_path)) as connection:
            cursor = connection.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Practice session not found.")
        return None

    return application


app = create_app()
