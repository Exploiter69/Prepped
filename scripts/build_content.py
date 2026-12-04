#!/usr/bin/env python3
"""Deterministic modular content compiler & drift checker for Prepped (Wave 3.1).

Source of truth:
  content-src/curriculum/meta.json
  content-src/curriculum/skills.json
  content-src/curriculum/tracks.json
  content-src/curriculum/units.json
  content-src/curriculum/units/<unit_id>.json
  content-src/career-studios/meta.json
  content-src/career-studios/studios/<studio_id>.json

Compiled runtime artifacts:
  curriculum/curriculum.v1.json
  content/career-studios.v1.json

Usage:
  python scripts/build_content.py              # Compile + validate bundle
  python scripts/build_content.py --check      # Verify zero drift in CI / prepped.sh verify
  python scripts/build_content.py --stats      # Print curriculum & studio depth report
  python scripts/build_content.py --extract    # Split compiled JSONs back into content-src/
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prepped.content_lint import validate_content_bundle

DEFAULT_SRC_DIR = ROOT / "content-src"
DEFAULT_CURRICULUM_OUT = ROOT / "curriculum" / "curriculum.v1.json"
DEFAULT_STUDIOS_OUT = ROOT / "content" / "career-studios.v1.json"

SPOKEN_EXERCISE_TYPES = {
    "pronunciation",
    "listening",
    "shadowing",
    "spot_the_slip",
    "rapid_rephrase",
    "listening_comprehension",
    "speaking",
}


class ContentBuildError(ValueError):
    """Raised when modular content-src files are inconsistent or invalid."""


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ContentBuildError(f"Failed to read JSON {path}: {exc}") from exc


def _dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def compile_curriculum(src_dir: Path = DEFAULT_SRC_DIR) -> dict[str, Any]:
    curr_src = Path(src_dir) / "curriculum"
    meta = _read_json(curr_src / "meta.json")
    skills = _read_json(curr_src / "skills.json")
    tracks = _read_json(curr_src / "tracks.json")
    units = _read_json(curr_src / "units.json")

    if not isinstance(units, list) or not units:
        raise ContentBuildError("content-src/curriculum/units.json must be a non-empty list.")

    units_dir = curr_src / "units"
    if not units_dir.is_dir():
        raise ContentBuildError(f"Missing units directory: {units_dir}")

    declared_unit_ids = [u["id"] for u in units]
    declared_set = set(declared_unit_ids)
    actual_files = sorted(units_dir.glob("*.json"))
    actual_stems = {p.stem for p in actual_files}

    orphans = actual_stems - declared_set
    if orphans:
        raise ContentBuildError(f"Orphan unit files not declared in units.json: {sorted(orphans)}")
    missing = declared_set - actual_stems
    if missing:
        raise ContentBuildError(f"Declared units missing source files under units/: {sorted(missing)}")

    lessons_by_id: dict[str, dict[str, Any]] = {}
    ordered_by_unit: list[dict[str, Any]] = []

    for unit in units:
        uid = unit["id"]
        unit_file = units_dir / f"{uid}.json"
        unit_lessons = _read_json(unit_file)
        if not isinstance(unit_lessons, list) or not unit_lessons:
            raise ContentBuildError(f"Unit file {unit_file.name} must contain a non-empty list of lessons.")
        for lesson in unit_lessons:
            if not isinstance(lesson, dict) or not lesson.get("id"):
                raise ContentBuildError(f"Invalid lesson object in {unit_file.name}.")
            lid = lesson["id"]
            if lid in lessons_by_id:
                raise ContentBuildError(f"Duplicate lesson id '{lid}' found in {unit_file.name}.")
            if lesson.get("unit_id") != uid:
                raise ContentBuildError(
                    f"Lesson '{lid}' in {unit_file.name} declares unit_id='{lesson.get('unit_id')}', expected '{uid}'."
                )
            lessons_by_id[lid] = lesson
            ordered_by_unit.append(lesson)

    # Preserve canonical lesson_order when declared in meta.json, then append any newly authored lessons cleanly
    declared_order = meta.get("lesson_order") or []
    lessons_out: list[dict[str, Any]] = []
    emitted: set[str] = set()
    for lid in declared_order:
        if lid in lessons_by_id and lid not in emitted:
            lessons_out.append(lessons_by_id[lid])
            emitted.add(lid)
    for lesson in ordered_by_unit:
        if lesson["id"] not in emitted:
            lessons_out.append(lesson)
            emitted.add(lesson["id"])

    return {
        "schema_version": meta["schema_version"],
        "skills": skills,
        "tracks": tracks,
        "lessons": lessons_out,
        "levels": meta["levels"],
        "units": units,
        "review": meta["review"],
        "review_policy": meta["review_policy"],
        "sources": meta["sources"],
    }


def compile_studios(src_dir: Path = DEFAULT_SRC_DIR) -> dict[str, Any]:
    st_src = Path(src_dir) / "career-studios"
    meta = _read_json(st_src / "meta.json")
    studios_dir = st_src / "studios"
    if not studios_dir.is_dir():
        raise ContentBuildError(f"Missing studios directory: {studios_dir}")

    declared_order = meta.get("studio_order") or []
    actual_files = sorted(studios_dir.glob("*.json"))
    actual_map = {p.stem: p for p in actual_files}

    for sid in declared_order:
        if sid not in actual_map:
            raise ContentBuildError(f"Studio '{sid}' listed in studio_order is missing file {sid}.json.")

    ordered_ids = list(declared_order) + [stem for stem in actual_map if stem not in declared_order]
    studios_out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for stem in ordered_ids:
        studio = _read_json(actual_map[stem])
        if not isinstance(studio, dict) or studio.get("id") != stem:
            raise ContentBuildError(
                f"Studio file {stem}.json must define an object with id='{stem}'."
            )
        if stem in seen_ids:
            raise ContentBuildError(f"Duplicate studio id '{stem}'.")
        seen_ids.add(stem)
        studios_out.append(studio)

    return {
        "version": meta["version"],
        "studios": studios_out,
        "review": meta["review"],
        "sources": meta["sources"],
    }


def extract_to_source(
    curriculum_path: Path = DEFAULT_CURRICULUM_OUT,
    studios_path: Path = DEFAULT_STUDIOS_OUT,
    src_dir: Path = DEFAULT_SRC_DIR,
) -> dict[str, int]:
    curr = _read_json(Path(curriculum_path))
    studios = _read_json(Path(studios_path))

    curr_dir = Path(src_dir) / "curriculum"
    units_dir = curr_dir / "units"
    units_dir.mkdir(parents=True, exist_ok=True)

    meta = {
        "schema_version": curr["schema_version"],
        "levels": curr["levels"],
        "review": curr["review"],
        "review_policy": curr["review_policy"],
        "sources": curr["sources"],
        "lesson_order": [lesson["id"] for lesson in curr["lessons"]],
    }
    (curr_dir / "meta.json").write_text(_dump_json(meta), encoding="utf-8")
    (curr_dir / "skills.json").write_text(_dump_json(curr["skills"]), encoding="utf-8")
    (curr_dir / "tracks.json").write_text(_dump_json(curr["tracks"]), encoding="utf-8")
    (curr_dir / "units.json").write_text(_dump_json(curr["units"]), encoding="utf-8")

    by_unit: dict[str, list[dict[str, Any]]] = {u["id"]: [] for u in curr["units"]}
    for lesson in curr["lessons"]:
        by_unit.setdefault(lesson["unit_id"], []).append(lesson)
    for uid, u_lessons in by_unit.items():
        (units_dir / f"{uid}.json").write_text(_dump_json(u_lessons), encoding="utf-8")

    st_dir = Path(src_dir) / "career-studios"
    st_items_dir = st_dir / "studios"
    st_items_dir.mkdir(parents=True, exist_ok=True)

    st_meta = {
        "version": studios["version"],
        "studio_order": [s["id"] for s in studios["studios"]],
        "review": studios["review"],
        "sources": studios["sources"],
    }
    (st_dir / "meta.json").write_text(_dump_json(st_meta), encoding="utf-8")
    for studio in studios["studios"]:
        (st_items_dir / f"{studio['id']}.json").write_text(_dump_json(studio), encoding="utf-8")

    return {
        "unit_files": len(by_unit),
        "lessons": len(curr["lessons"]),
        "studio_files": len(studios["studios"]),
    }


def build_all(
    src_dir: Path = DEFAULT_SRC_DIR,
    curriculum_out: Path = DEFAULT_CURRICULUM_OUT,
    studios_out: Path = DEFAULT_STUDIOS_OUT,
    *,
    validate: bool = True,
) -> dict[str, Any]:
    curr = compile_curriculum(src_dir)
    studios = compile_studios(src_dir)

    Path(curriculum_out).parent.mkdir(parents=True, exist_ok=True)
    Path(studios_out).parent.mkdir(parents=True, exist_ok=True)
    Path(curriculum_out).write_text(_dump_json(curr), encoding="utf-8")
    Path(studios_out).write_text(_dump_json(studios), encoding="utf-8")

    if validate:
        return validate_content_bundle(Path(curriculum_out), Path(studios_out))
    return {
        "lessons": len(curr["lessons"]),
        "studios": len(studios["studios"]),
    }


def check_drift(
    src_dir: Path = DEFAULT_SRC_DIR,
    curriculum_out: Path = DEFAULT_CURRICULUM_OUT,
    studios_out: Path = DEFAULT_STUDIOS_OUT,
) -> dict[str, Any]:
    compiled_curr = compile_curriculum(src_dir)
    compiled_studios = compile_studios(src_dir)

    disk_curr = _read_json(Path(curriculum_out))
    disk_studios = _read_json(Path(studios_out))

    drifts: list[str] = []
    if compiled_curr != disk_curr:
        drifts.append(str(curriculum_out))
    if compiled_studios != disk_studios:
        drifts.append(str(studios_out))
    if drifts:
        raise ContentBuildError(
            "Compiled content drift detected in: "
            + ", ".join(drifts)
            + ". Run: .venv/bin/python scripts/build_content.py"
        )
    return validate_content_bundle(Path(curriculum_out), Path(studios_out))


def collect_stats(src_dir: Path = DEFAULT_SRC_DIR) -> dict[str, Any]:
    curr = compile_curriculum(src_dir)
    studios = compile_studios(src_dir)
    ex_types: Counter[str] = Counter()
    for lesson in curr["lessons"]:
        for ex in lesson.get("exercises", []):
            ex_types[str(ex.get("type", "unknown"))] += 1
    total_ex = sum(ex_types.values())
    spoken_ex = sum(cnt for t, cnt in ex_types.items() if t in SPOKEN_EXERCISE_TYPES)
    return {
        "tracks": len(curr["tracks"]),
        "units": len(curr["units"]),
        "lessons": len(curr["lessons"]),
        "exercises": total_ex,
        "spoken_exercises": spoken_ex,
        "spoken_pct": round((spoken_ex / max(1, total_ex)) * 100, 1),
        "exercise_types": dict(sorted(ex_types.items())),
        "studios": len(studios["studios"]),
        "studio_questions": sum(len(s["questions"]) for s in studios["studios"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepped modular content-src compiler & drift checker.")
    parser.add_argument("--src", type=Path, default=DEFAULT_SRC_DIR)
    parser.add_argument("--curriculum", type=Path, default=DEFAULT_CURRICULUM_OUT)
    parser.add_argument("--studios", type=Path, default=DEFAULT_STUDIOS_OUT)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Verify compiled JSON matches content-src/ with zero drift.")
    mode.add_argument("--extract", action="store_true", help="Extract compiled JSON files into modular content-src/.")
    mode.add_argument("--stats", action="store_true", help="Print curriculum & exercise-mix depth statistics.")
    args = parser.parse_args()

    try:
        if args.extract:
            res = extract_to_source(args.curriculum, args.studios, args.src)
            print("Extracted content-src/:", res)
        elif args.check:
            summary = check_drift(args.src, args.curriculum, args.studios)
            print("Prepped content-src drift check passed:", summary)
        elif args.stats:
            stats = collect_stats(args.src)
            print(json.dumps(stats, indent=2))
        else:
            summary = build_all(args.src, args.curriculum, args.studios)
            print("Built and validated content bundle:", summary)
    except (ContentBuildError, ValueError) as exc:
        print(f"Content pipeline error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
