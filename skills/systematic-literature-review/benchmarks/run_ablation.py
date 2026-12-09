#!/usr/bin/env python3
"""Offline synthetic ablation benchmark for systematic-literature-review (6 probes)."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import review_engine as re_mod  # noqa: E402


def run_probes() -> list[tuple[str, bool, str]]:
    results: list[tuple[str, bool, str]] = []

    # 1. Exact DOI + near-title duplicate detection
    recs = [
        {"record_id": "R1", "title": "Photocatalytic degradation of tetracycline using TiO2 composites", "year": 2023, "doi": "10.1000/abc.1"},
        {"record_id": "R2", "title": "Duplicate entry from Scopus", "year": 2023, "doi": "https://doi.org/10.1000/ABC.1"},
        {"record_id": "R3", "title": "Photocatalytic degradation of tetracycline using TiO2 composite", "year": 2023, "doi": ""},
    ]
    dups = re_mod._detect_duplicates(recs)
    ok1 = len(dups) == 2 and dups[0]["canonical_id"] == "R1"
    results.append(("duplicate_detection_exact_and_near", ok1, f"dups={len(dups)}"))

    # 2. Boolean syntax & local dry-run recall
    bad = re_mod.evaluate_boolean_query('(tio2 AND "tetracycline"', recs)
    good = re_mod.evaluate_boolean_query('(TiO2 OR catalyst*) AND "tetracycline" AND yr:2022-2024', recs)
    ok2 = (not bad["valid_syntax"]) and good["valid_syntax"] and ("R1" in good["local_hit_ids"])
    results.append(("boolean_syntax_and_local_dry_run", ok2, f"bad_ok={bad['valid_syntax']} hits={good['local_hit_count']}"))

    # 3. PRISMA conservation recomputation
    prisma = re_mod._recompute_prisma({
        "records": [
            {"record_id": "R1", "ta_decision": "include", "ft_available": True, "ft_decision": "include", "ta_r1_decision": "include", "ta_r2_decision": "include"},
            {"record_id": "R2", "ta_decision": "duplicate"},
            {"record_id": "R3", "ta_decision": "exclude", "ta_clause_ids": ["EC1"], "ta_r1_decision": "exclude", "ta_r2_decision": "include", "arbitration_note": "Arbitrated exclude"},
            {"record_id": "R4", "ta_decision": "include", "ft_available": False, "ft_decision": "not_retrieved", "ta_r1_decision": "include", "ta_r2_decision": "include"},
            {"record_id": "R5", "ta_decision": "include", "ft_available": True, "ft_decision": "exclude", "ft_clause_ids": ["EC2"], "ta_r1_decision": "include", "ta_r2_decision": "include"},
        ]
    })
    ok3 = (
        prisma["conservation_ok"]
        and prisma["records_identified"] == 5
        and prisma["duplicate_records_removed"] == 1
        and prisma["records_screened"] == 4
        and prisma["records_excluded_ta"] == 1
        and prisma["reports_not_retrieved"] == 1
        and prisma["reports_assessed_eligibility"] == 2
        and prisma["studies_included"] == 1
    )
    results.append(("prisma_2020_conservation", ok3, f"inc={prisma['studies_included']} conserved={prisma['conservation_ok']}"))

    # 4. Dual-pass kappa accuracy
    kap = re_mod.compute_cohens_kappa([("include", "include"), ("include", "include"), ("exclude", "exclude"), ("exclude", "include")])
    ok4 = kap["percent_agreement"] == 75.0 and abs(kap["kappa"] - 0.5) < 0.01
    results.append(("dual_pass_cohens_kappa", ok4, f"agree={kap['percent_agreement']}% kappa={kap['kappa']}"))

    # 5. Unit drift guard (same number, swapped unit)
    drift = re_mod._check_unit_and_subject_drift("Removal dropped at 15 ug/L initial load.", "Initial load was 15 mg/L in reactor A.")
    ok5 = len(drift) == 1
    results.append(("unit_swap_drift_detection", ok5, f"flags={len(drift)}"))

    # 6. End-to-end build warning interception (EC contradiction + PRISMA mismatch + overclaim)
    with tempfile.TemporaryDirectory() as td:
        tp = pathlib.Path(td)
        (tp / "case.json").write_text(json.dumps({"case_id": "SYN-01", "output_contract": {"case_id": "id", "status": "answered|partial"}}), encoding="utf-8")
        (tp / "index.json").write_text(json.dumps({"inventory": [], "records": [{"record_id": "S1", "title": "TiO2 study", "year": 2023}], "paragraphs": [{"source_id": "S1", "file": "a.md", "paragraph_id": "S1:P1", "text": "Dose was 15 mg/L."}]}), encoding="utf-8")
        spec = {
            "case_id": "SYN-01", "status": "answered",
            "prisma_reported": {"studies_included": 99},
            "search_strategy": {"queries": [{"database": "Local", "query": "unrelated_term"}]},
            "eligibility_criteria": {"version": "1.0", "inclusion": [{"id": "IC1", "rule": "ok"}], "exclusion": [{"id": "EC1", "rule": "bad"}]},
            "screening": {"records": [{"record_id": "S1", "ta_decision": "include", "ft_available": True, "ft_decision": "include", "ta_clause_ids": ["EC1"]}]},
            "quality_appraisal": {"studies": []},
            "evidence_matrix": [],
            "claims": [{"claim_id": "C1", "source_id": "S1", "location": "S1:P1", "statement": "Covers all published studies worldwide with 15 ug/L.", "evidence": "Dose was 15 mg/L."}],
        }
        (tp / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
        rc = re_mod.main(["build", "--spec", str(tp / "spec.json"), "--case", str(tp / "case.json"), "--index", str(tp / "index.json"), "--work", str(tp / "w"), "--output", str(tp / "o")])
        val = json.loads((tp / "o" / "validation.json").read_text(encoding="utf-8"))
        joined = " | ".join(val["warnings"])
        ok6 = (
            rc == 0
            and "PRISMA reported count mismatch" in joined
            and "exclusion clause" in joined
            and "missing quality appraisal" in joined
            and "Bounded-scope overclaim" in joined
            and "Unit drift" in joined
        )
        results.append(("e2e_adversarial_interception", ok6, f"warnings={len(val['warnings'])}"))

    return results


def main() -> int:
    rows = run_probes()
    passed = sum(1 for _, ok, _ in rows if ok)
    print(f"=== Synthetic Ablation: {passed}/{len(rows)} PASS ===")
    for name, ok, detail in rows:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
