"""Wave 3.4 tests: SME Editorial Review & Attribution, Versioned Content Changelog, and Curated Indian Company Packs."""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from prepped.main import create_app


def test_five_new_indian_company_packs_install_verified_and_export(tmp_path: Path) -> None:
    expected_company_packs = (
        "tcs-nqt-digital-prime-pack",
        "infosys-sp-dse-pack",
        "accenture-ase-comms-pack",
        "capgemini-cognizant-genc-pack",
        "product-sde1-bar-raiser-pack",
    )
    with TestClient(create_app(db_path=tmp_path / "company_packs.sqlite3")) as client:
        listing = client.get("/api/realworld/packs")
        assert listing.status_code == 200
        builtin_ids = {p["id"] for p in listing.json()["builtins"]}
        for pid in expected_company_packs:
            assert pid in builtin_ids, f"Missing curated company pack: {pid}"

        for pid in expected_company_packs:
            inst = client.post(f"/api/realworld/packs/install-builtin/{pid}")
            assert inst.status_code == 201
            pack = inst.json()["pack"]
            assert pack["is_verified"] is True
            assert len(pack["studio"]["questions"]) >= 3
            assert inst.json()["memory_cards_queued"] >= 2


def test_sme_editorial_reviews_changelog_and_transparent_audit_report(tmp_path: Path) -> None:
    db = tmp_path / "sme_gov.sqlite3"
    with TestClient(create_app(db_path=db)) as client:
        # 1. Baseline governance summary honestly shows 0 human-verified lessons
        summary = client.get("/api/governance/summary")
        assert summary.status_code == 200
        s = summary.json()
        assert s["inventory"]["lessons"] == 150
        assert s["inventory"]["studio_questions"] == 78
        assert s["inventory"]["starter_decks"] == 14
        assert s["inventory"]["curated_community_packs"] >= 11
        assert s["human_review_coverage"]["lessons_human_verified"] == 0
        assert s["human_review_coverage"]["lessons_ai_assisted_pending_human"] == 150

        # 2. Versioned content changelog lists all roadmap waves
        ch = client.get("/api/governance/changelog")
        assert ch.status_code == 200
        versions = [v["version"] for v in ch.json()["versions"]]
        assert "2.0.0-wave3" in versions
        assert "1.0.0" in versions

        # 3. Log a real human placed-senior review + faculty verification
        r1 = client.post(
            "/api/governance/reviews",
            json={
                "target_type": "lesson",
                "target_id": "cs-os-deadlock-coffman",
                "reviewer_name": "Ananya Verma",
                "reviewer_role": "SDE-1 Backend",
                "reviewer_affiliation": "Razorpay",
                "verification_tier": "placed_senior_reviewed",
                "notes": "Verified Coffman conditions and global lock ordering phrasing against real SDE-1 interviews.",
            },
        )
        assert r1.status_code == 201
        rev_id = r1.json()["review"]["id"]
        assert r1.json()["review"]["badge_label"] == "Placed-Senior Verified"

        # 4. Summary updates human coverage accurately
        after = client.get("/api/governance/summary").json()
        assert after["human_review_coverage"]["lessons_human_verified"] == 1
        assert after["human_review_coverage"]["lessons_ai_assisted_pending_human"] == 149

        # 5. Filtered lookup + Markdown audit report export
        filtered = client.get("/api/governance/reviews?target_type=lesson&target_id=cs-os-deadlock-coffman")
        assert filtered.status_code == 200
        assert filtered.json()["latest"]["reviewer_name"] == "Ananya Verma"

        report = client.get("/api/governance/audit-report")
        assert report.status_code == 200
        assert "Ananya Verma" in report.text
        assert "cs-os-deadlock-coffman" in report.text
        assert "2.0.0-wave3" in report.text

    # 6. Persistence across restart + delete
    with TestClient(create_app(db_path=db)) as restarted:
        listed = restarted.get("/api/governance/reviews").json()
        assert listed["count"] == 1
        assert restarted.delete(f"/api/governance/reviews/{rev_id}").status_code == 204
        assert restarted.delete(f"/api/governance/reviews/{rev_id}").status_code == 404
