"""Wave 3.1 modular content-src/ authoring, build, and drift-check pipeline tests."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import build_content as bc


def test_committed_content_src_compiles_with_zero_drift() -> None:
    summary = bc.check_drift()
    assert summary["tracks"] >= 4
    assert summary["units"] >= 14
    assert summary["lessons"] >= 46
    assert summary["studios"] == 3
    assert summary["studio_questions"] >= 78

    stats = bc.collect_stats()
    assert stats["lessons"] == summary["lessons"]
    assert stats["exercises"] == summary["exercises"]
    assert stats["studio_questions"] == summary["studio_questions"]
    assert 0.0 <= stats["spoken_pct"] <= 100.0


def test_build_pipeline_round_trip_and_drift_detection(tmp_path: Path) -> None:
    src_copy = tmp_path / "content-src"
    shutil.copytree(bc.DEFAULT_SRC_DIR, src_copy)
    curr_out = tmp_path / "curriculum.v1.json"
    studios_out = tmp_path / "career-studios.v1.json"

    built = bc.build_all(src_copy, curr_out, studios_out, validate=True)
    assert built["lessons"] >= 46
    assert bc.check_drift(src_copy, curr_out, studios_out) == built

    # Simulate an out-of-band edit directly to compiled JSON -> must fail drift check
    tampered = json.loads(curr_out.read_text(encoding="utf-8"))
    tampered["lessons"][0]["title"] = "Tampered title without editing content-src"
    curr_out.write_text(json.dumps(tampered, indent=2), encoding="utf-8")

    with pytest.raises(bc.ContentBuildError, match="drift detected"):
        bc.check_drift(src_copy, curr_out, studios_out)


def test_build_pipeline_rejects_mismatched_unit_id_and_orphan_files(tmp_path: Path) -> None:
    src_copy = tmp_path / "content-src"
    shutil.copytree(bc.DEFAULT_SRC_DIR, src_copy)

    # Orphan file in units/
    (src_copy / "curriculum" / "units" / "undeclared-unit.json").write_text("[]", encoding="utf-8")
    with pytest.raises(bc.ContentBuildError, match="Orphan unit files"):
        bc.compile_curriculum(src_copy)
    (src_copy / "curriculum" / "units" / "undeclared-unit.json").unlink()

    # Lesson with wrong unit_id inside sentence-foundations.json
    unit_file = src_copy / "curriculum" / "units" / "sentence-foundations.json"
    lessons = json.loads(unit_file.read_text(encoding="utf-8"))
    lessons[0]["unit_id"] = "grammar-practice"
    unit_file.write_text(json.dumps(lessons, indent=2), encoding="utf-8")
    with pytest.raises(bc.ContentBuildError, match="declares unit_id="):
        bc.compile_curriculum(src_copy)
