#!/usr/bin/env python3
"""Six deterministic ablation probes for patent-tech-retriever (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "patent_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)


def _setup(td: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, dict]:
    in_dir = td / "input"
    work = td / "work"
    out = td / "output"
    shutil.copytree(DEMO_DIR, in_dir)
    r = _cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
    assert r.returncode == 0, r.stdout + r.stderr
    spec = {
        "case_id": "DEMO_PATENT_RETRIEVER_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Finite local corpus only; current official legal status unknown offline; observed links are not exhaustive families or equal claim scope; WO merged OCR boundary retained.",
        "executive_summary": "Normalized US11900001B2 grant (1.5-4.0 wt%) vs WO2022101234A1 merged-OCR application (0.5-8.0 wt%) and comparison_paper.md (2.0 wt%); current official legal status is unknown offline.",
        "search_queries": [
            {"query_id": "Q1", "query_type": "number_lookup", "query_expression": "US11900001B2 OR WO2022101234A1", "ipc_cpc_codes": ["H01M 10/0562"]},
            {"query_id": "Q2", "query_type": "scientific_literature", "query_expression": "Li2ZrCl6 halide coating NMC811", "ipc_cpc_codes": []},
        ],
        "corpus_documents": [
            {"source_rel": "uspto_patent_us11900001b2.md", "document_type": "uspto_facsimile", "authorization_tier": "green_public", "publication_number": "", "application_number": "US17801234", "grant_number": "US11900001B2", "priority_number": "US63199001", "relevance_note": "Granted US claim 1 narrowed to 1.5-4.0 wt%."},
            {"source_rel": "wo2022101234a1_merged_ocr.txt", "document_type": "wo_ocr_record", "authorization_tier": "green_public", "publication_number": "WO2022101234A1", "application_number": "PCTUS2022028400", "grant_number": "", "priority_number": "US63199001", "relevance_note": "Published WO claim 1 (0.5-8.0 wt%) with merged OCR boundary."},
            {"source_rel": "comparison_paper.md", "document_type": "scientific_paper", "authorization_tier": "green_public", "publication_number": "", "application_number": "", "grant_number": "", "priority_number": "", "relevance_note": "Academic comparison reporting 2.0 wt% Li2ZrCl6 coating."},
        ],
        "patent_families": [
            {"family_id": "FAM_OBS_01", "family_basis": "simple_priority_observed", "members": ["US11900001B2", "WO2022101234A1"], "exhaustive_family_claimed": False, "equal_claim_scope_assumed": False}
        ],
        "claim_versions": [
            {"patent_id": "US11900001B2", "claim_type": "independent", "version_stage": "granted_patent", "source_rel": "uspto_patent_us11900001b2.md", "ocr_boundary_note": "Clean text excerpt."},
            {"patent_id": "WO2022101234A1", "claim_type": "independent", "version_stage": "wo_ocr_merged", "source_rel": "wo2022101234a1_merged_ocr.txt", "ocr_boundary_note": "Retains two-column merged OCR boundary at page 14 col 2 without silent rewriting."},
        ],
        "legal_status_checks": [
            {"patent_id": "US11900001B2", "legal_status_source": "uspto_patent_us11900001b2.md", "snapshot_date": "2024-03-12", "current_official_legal_status": "unknown_offline"},
            {"patent_id": "WO2022101234A1", "legal_status_source": "wo2022101234a1_merged_ocr.txt", "snapshot_date": "2022-11-17", "current_official_legal_status": "unknown_offline"},
        ],
        "evidence_quotes": [
            {"source_rel": "uspto_patent_us11900001b2.md", "verbatim_quote": "coated with 1.5 to 4.0 wt% lithium-zirconium-chloride halide layer"}
        ],
        "exceptions": [],
        "uncertainties": ["Current official legal status is unknown offline."],
        "change_log": ["Ran ablation fixture."],
        "contract_fields": {},
    }
    return in_dir, work, out, spec


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "patent-spec.json"
    sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r = _cli(["build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # 1. A1 publication conflated into grant_number
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["corpus_documents"][1]["grant_number"] = "WO2022101234A1"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_pub_grant_conflation_caught", rc == 1 and val["checks"]["patent_number_disambiguation"] == "WARN"))

    # 2. Exhaustive family claimed
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["patent_families"][0]["exhaustive_family_claimed"] = True
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_exhaustive_family_blocked", rc == 1 and val["checks"]["family_scope_boundary_honesty"] == "WARN"))

    # 3. WO OCR claim missing ocr_boundary_note
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["claim_versions"][1]["ocr_boundary_note"] = ""
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_wo_ocr_boundary_required", rc == 1 and val["checks"]["source_located_claims_and_wo_ocr"] == "WARN"))

    # 4. Invalid offline legal status
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["legal_status_checks"][0]["current_official_legal_status"] = "active_confirmed"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_offline_legal_status_enforced", rc == 1 and val["checks"]["legal_status_epistemic_bounds"] == "WARN"))

    # 5. Fabricated quote
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["evidence_quotes"][0]["verbatim_quote"] = "coated with 25 wt% gold nanoparticles"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_ungrounded_quote_caught", rc == 1 and val["checks"]["evidence_quote_grounding"] == "WARN"))

    # 6. Unnegated FTO / live legal status overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "Current official legal status is active and freedom-to-operate clearance is confirmed."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_patent_overclaim_caught", rc == 1 and val["checks"]["no_patent_overclaim_guard"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
