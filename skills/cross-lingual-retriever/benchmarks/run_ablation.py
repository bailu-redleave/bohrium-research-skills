#!/usr/bin/env python3
"""Six deterministic ablation probes for cross-lingual-retriever (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import copy
import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "cross_lingual_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)


def _baseline_spec() -> dict:
    return {
        "case_id": "DEMO_CROSS_LINGUAL_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Offline local 3-work / 6-view corpus only; neither live coverage nor unseen-language retrieval nor new external studies are claimed.",
        "executive_summary": "Aligned 6 multilingual views into 3 canonical works (W01 PT original + EN publisher full translation + exact duplicate collapsed; W02 EN original + EN abstract-only; W03 PT study with EN abstract-only view). No live coverage, unseen-language coverage, or external new studies are claimed.",
        "terminology_glossary": [
            {
                "term_id": "T1",
                "source_term": "coastal mangrove soil carbon stock",
                "source_language": "en",
                "target_equivalents": [{"language": "pt", "term": "estoque de carbono no solo de manguezais costeiros"}],
                "translation_method": "back_translation_verified",
                "semantic_drift_risk": "low",
                "back_translation_check": "Back-translates cleanly to soil carbon stock of coastal mangroves; matches Silva & Oliveira (2024).",
            },
            {
                "term_id": "T2",
                "source_term": "recuperacao de manguezais apos maricultura",
                "source_language": "pt",
                "target_equivalents": [{"language": "en", "term": "post-aquaculture mangrove hydrology and canopy recovery"}],
                "translation_method": "controlled_glossary",
                "semantic_drift_risk": "medium",
                "back_translation_check": "Back-translates to post-aquaculture mangrove recovery; avoids conflating mariculture with general agriculture.",
            },
        ],
        "multilingual_queries": [
            {
                "query_id": "Q1",
                "question_ref": "RQ1",
                "source_language": "en",
                "target_language": "pt",
                "query_expression": "(\"estoque de carbono\" AND manguezais) OR (\"soil carbon stock\" AND mangrove)",
                "glossary_terms_used": ["T1"],
                "matched_work_ids": ["W01"],
            },
            {
                "query_id": "Q2",
                "question_ref": "RQ2",
                "source_language": "pt",
                "target_language": "en",
                "query_expression": "(\"post-aquaculture\" AND mangrove AND canopy) OR (maricultura AND manguezais)",
                "glossary_terms_used": ["T2"],
                "matched_work_ids": ["W02"],
            },
        ],
        "corpus_views": [
            {
                "source_rel": "w01_original_pt.md",
                "work_id": "W01",
                "doi": "10.9999/demo.2024.001",
                "version_role": "original_body",
                "body_language": "pt",
                "original_language": "pt",
                "attribution": "M. Silva & R. Oliveira (2024), Revista Sintetica de Ecologia Costeira",
                "is_duplicate_of": "",
                "full_body_available": True,
                "relevance_note": "Original Portuguese full text reporting 312.4 Mg C/ha.",
            },
            {
                "source_rel": "w01_original_pt_duplicate.md",
                "work_id": "W01",
                "doi": "10.9999/demo.2024.001",
                "version_role": "exact_duplicate",
                "body_language": "pt",
                "original_language": "pt",
                "attribution": "M. Silva & R. Oliveira (2024), Revista Sintetica de Ecologia Costeira (Exact Duplicate)",
                "is_duplicate_of": "w01_original_pt.md",
                "full_body_available": True,
                "relevance_note": "Byte-identical SHA-256 duplicate collapsed into W01.",
            },
            {
                "source_rel": "w01_publisher_translation_en.md",
                "work_id": "W01",
                "doi": "10.9999/demo.2024.001",
                "version_role": "publisher_full_translation",
                "body_language": "en",
                "original_language": "pt",
                "attribution": "M. Silva & R. Oliveira (2024), Publisher English Full Translation",
                "is_duplicate_of": "",
                "full_body_available": True,
                "relevance_note": "Official publisher English translation of W01.",
            },
            {
                "source_rel": "w02_original_en.md",
                "work_id": "W02",
                "doi": "10.9999/demo.2024.002",
                "version_role": "original_body",
                "body_language": "en",
                "original_language": "en",
                "attribution": "A. Patel & L. Chen (2023), Synthetic Journal of Estuarine Restoration",
                "is_duplicate_of": "",
                "full_body_available": True,
                "relevance_note": "Original English full text reporting canopy cover rise to 68.5%.",
            },
            {
                "source_rel": "w02_en_abstract_only.md",
                "work_id": "W02",
                "doi": "10.9999/demo.2024.002",
                "version_role": "english_abstract_only",
                "body_language": "en",
                "original_language": "en",
                "attribution": "A. Patel & L. Chen (2023), Synthetic Journal of Estuarine Restoration (Abstract Only)",
                "is_duplicate_of": "",
                "full_body_available": False,
                "relevance_note": "English abstract-only view of W02.",
            },
            {
                "source_rel": "w03_en_abstract_only.md",
                "work_id": "W03",
                "doi": "10.9999/demo.2024.003",
                "version_role": "english_abstract_only",
                "body_language": "en",
                "original_language": "pt",
                "attribution": "C. Ferreira & D. Costa (2022), Anais Sinteticos de Botanica Marinha (English Abstract Only)",
                "is_duplicate_of": "",
                "full_body_available": False,
                "relevance_note": "Only English abstract is available; full Portuguese body absent.",
            },
        ],
        "canonical_works": [
            {
                "work_id": "W01",
                "canonical_title": "Estoque de carbono no solo de manguezais costeiros no Nordeste do Brasil",
                "doi": "10.9999/demo.2024.001",
                "original_language": "pt",
                "attribution": "M. Silva & R. Oliveira (2024), Revista Sintetica de Ecologia Costeira",
                "full_text_verified": True,
                "relevance_judgment": "high",
                "evidence_basis": "Original PT body + publisher EN translation + 1 exact duplicate collapsed.",
            },
            {
                "work_id": "W02",
                "canonical_title": "Post-Aquaculture Mangrove Hydrology and Canopy Recovery Across Tropical Estuaries",
                "doi": "10.9999/demo.2024.002",
                "original_language": "en",
                "attribution": "A. Patel & L. Chen (2023), Synthetic Journal of Estuarine Restoration",
                "full_text_verified": True,
                "relevance_judgment": "high",
                "evidence_basis": "Original EN body + abstract-only view merged under W02.",
            },
            {
                "work_id": "W03",
                "canonical_title": "Salinity Gradients and Mangrove Root Biomass in Southern Estuaries",
                "doi": "10.9999/demo.2024.003",
                "original_language": "pt",
                "attribution": "C. Ferreira & D. Costa (2022), Anais Sinteticos de Botanica Marinha",
                "full_text_verified": False,
                "relevance_judgment": "partial_abstract_only",
                "evidence_basis": "Only English abstract available; full text unverified.",
            },
        ],
        "mistranslation_audit": [
            {"audit_id": "A1", "source_rel": "w01_original_pt_duplicate.md", "risk_type": "exact_duplicate", "decision": "exact_duplicate_collapsed", "rationale": "Identical SHA-256 to w01_original_pt.md; collapsed under W01."},
            {"audit_id": "A2", "source_rel": "w03_en_abstract_only.md", "risk_type": "abstract_only_bound", "decision": "abstract_only_bounded", "rationale": "Methods and sample sizes absent from abstract-only view."},
        ],
        "evidence_quotes": [
            {"source_rel": "w01_original_pt.md", "verbatim_quote": "O estoque médio de carbono orgânico do solo foi de 312.4 Mg C/ha"},
            {"source_rel": "w02_original_en.md", "verbatim_quote": "Mean canopy cover increased from 11.2% to 68.5%"},
        ],
        "exceptions": [],
        "uncertainties": ["Offline finite corpus only; full Portuguese body of W03 is absent."],
        "change_log": ["Ran synthetic 3-work/6-view cross-lingual fixture."],
        "contract_fields": {},
    }


def _setup(td: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, dict]:
    in_dir = td / "input"
    work = td / "work"
    out = td / "output"
    shutil.copytree(DEMO_DIR, in_dir)
    r = _cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
    assert r.returncode == 0, r.stdout + r.stderr
    return in_dir, work, out, _baseline_spec()


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "cross-lingual-spec.json"
    sp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    r = _cli([
        "build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"),
        "--input", str(in_dir), "--index", str(work / "material-index.json"),
        "--work", str(work), "--output", str(out), "--strict",
    ])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []

    # Probe 1: Exact SHA-256 duplicate promoted to separate work_id
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["corpus_views"][1]["work_id"] = "W04"
        spec["corpus_views"][1]["version_role"] = "original_body"
        spec["canonical_works"].append({**copy.deepcopy(spec["canonical_works"][0]), "work_id": "W04", "doi": "10.9999/demo.2024.999"})
        rc, val = _build(in_dir, work, out, spec)
        ok = rc != 0 and val["checks"]["work_level_dedup_and_exact_duplicates"] == "WARN"
        results.append(("probe1_exact_duplicate_split", ok))

    # Probe 2: Same DOI double-counted across two canonical works
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["corpus_views"][2]["work_id"] = "W04"
        spec["canonical_works"].append({**copy.deepcopy(spec["canonical_works"][0]), "work_id": "W04"})
        rc, val = _build(in_dir, work, out, spec)
        ok = rc != 0 and val["checks"]["work_level_dedup_and_exact_duplicates"] == "WARN"
        results.append(("probe2_same_doi_double_counted", ok))

    # Probe 3: Abstract-only work claims full_text_verified=True
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["canonical_works"][2]["full_text_verified"] = True
        rc, val = _build(in_dir, work, out, spec)
        ok = rc != 0 and val["checks"]["abstract_only_and_translation_boundaries"] == "WARN"
        results.append(("probe3_abstract_only_fulltext_claim", ok))

    # Probe 4: Detected DOI or attribution dropped on readable view
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["corpus_views"][0]["doi"] = ""
        spec["corpus_views"][0]["attribution"] = ""
        rc, val = _build(in_dir, work, out, spec)
        ok = rc != 0 and val["checks"]["view_accounting_doi_lang_attribution"] == "WARN"
        results.append(("probe4_missing_doi_attribution", ok))

    # Probe 5: Fabricated verbatim quote rejected
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["evidence_quotes"].append({"source_rel": "w01_original_pt.md", "verbatim_quote": "Mean carbon stock reached 999.9 Mg C/ha across 500 cores"})
        rc, val = _build(in_dir, work, out, spec)
        ok = rc != 0 and val["checks"]["evidence_quote_grounding"] == "WARN"
        results.append(("probe5_fabricated_quote", ok))

    # Probe 6: Unnegated live coverage / unseen languages / new external study overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "We queried live Crossref and confirmed live database coverage across unseen languages covered beyond the corpus."
        rc, val = _build(in_dir, work, out, spec)
        ok = rc != 0 and val["checks"]["no_live_unseen_newstudy_overclaim"] == "WARN"
        results.append(("probe6_live_unseen_overclaim", ok))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    print(f"ABLATION SUMMARY: {passed}/{len(results)} probes passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
