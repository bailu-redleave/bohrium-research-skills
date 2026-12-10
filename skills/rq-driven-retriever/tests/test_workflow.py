#!/usr/bin/env python3
"""End-to-end verification tests for rq-driven-retriever (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "rq_search_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


class TestRqDrivenRetriever(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_init_build_fixture_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)
            # Add a synthetic search09 fixture & an unreadable empty file in temp input
            (in_dir / "search09_conflict_fixture.json").write_text(
                json.dumps([{"record_id": "FIX01", "title": "Search09 Conflicting Opinion Fixture", "opinion": "Disagrees on leaching mechanism."}]),
                encoding="utf-8",
            )
            (in_dir / "corrupt_empty.txt").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            m_idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(m_idx["duplicate_clusters_count"], 1)
            self.assertEqual(len(m_idx["unreadable_files"]), 1)
            fix_rec = [r for r in m_idx["records"] if r["record_id"] == "FIX01"][0]
            self.assertTrue(fix_rec["is_synthetic_fixture"])

            ans_p = work / "answer.md"
            ans_p.write_text("Finite snapshot only: neither live database search nor fabricated human expert review is claimed.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_RQ_RETRIEVER_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Finite snapshot only; no live database search, global recall, or fabricated human review is claimed.",
                "executive_summary": "Decomposed RQ across 2 Kahn DAG stages, screened all 7 records, merged duplicate R03, flagged conflict R05 and fixture FIX01.",
                "sub_questions": [
                    {
                        "subq_id": "SQ1",
                        "question": "Establish Ag CO2RR baseline.",
                        "depends_on": [],
                        "facets": {"object": "Ag", "mechanism": "CO2RR", "method": "flow cell", "time_range": "2020-2025", "comparator": "none", "evidence_req": "FE_CO"},
                        "term_expansion": {"canonical_terms": ["CO2RR", "Ag"], "synonyms_or_abbreviations": ["FE_CO"], "bilingual_or_variants": ["电还原"], "divergence_guard": "Exclude thermal catalysis."},
                    },
                    {
                        "subq_id": "SQ2",
                        "question": "Compare Ni-N-C durability against SQ1 baseline.",
                        "depends_on": ["SQ1"],
                        "facets": {"object": "Ni-N-C", "mechanism": "leaching", "method": "chronopotentiometry", "time_range": "2020-2025", "comparator": "Ag baseline", "evidence_req": "hours"},
                        "term_expansion": {"canonical_terms": ["Ni-N-C", "durability"], "synonyms_or_abbreviations": ["SAC"], "bilingual_or_variants": ["单原子"], "divergence_guard": "Require durability test."},
                    },
                ],
                "search_rounds": [
                    {"round_id": 1, "subq_ids": ["SQ1"], "query_terms": ["CO2RR", "Ag"], "hits_found": 1, "new_unique_hits": 1, "gap_or_adjustment": "Move to SQ2."},
                    {"round_id": 2, "subq_ids": ["SQ2"], "query_terms": ["Ni-N-C", "durability"], "hits_found": 5, "new_unique_hits": 4, "gap_or_adjustment": "All records screened."},
                ],
                "screening_decisions": [
                    {"record_id": "R01", "source_rel": "candidate_records.csv", "decision": "included", "matched_subq_ids": ["SQ1"], "rationale": "Ag baseline."},
                    {"record_id": "R02", "source_rel": "candidate_records.csv", "decision": "included", "matched_subq_ids": ["SQ2"], "rationale": "Primary Ni-N-C stability."},
                    {"record_id": "R03", "source_rel": "candidate_records.csv", "decision": "duplicate_merged", "matched_subq_ids": ["SQ2"], "rationale": "DOI duplicate of R02."},
                    {"record_id": "R04", "source_rel": "candidate_records.csv", "decision": "excluded", "matched_subq_ids": [], "rationale": "Thermal catalysis out of scope."},
                    {"record_id": "R05", "source_rel": "candidate_records.csv", "decision": "conflict_flagged", "matched_subq_ids": ["SQ2"], "rationale": "Conflicting alkaline degradation."},
                    {"record_id": "paper_alpha", "source_rel": "paper_alpha.md", "decision": "included", "matched_subq_ids": ["SQ2"], "rationale": "Full excerpt for R02."},
                    {"record_id": "FIX01", "source_rel": "search09_conflict_fixture.json", "decision": "conflict_flagged", "matched_subq_ids": ["SQ2"], "rationale": "Explicitly labelled search09 input fixture."},
                ],
                "subquestion_evidence": [
                    {
                        "subq_id": "SQ2",
                        "record_id": "paper_alpha",
                        "source_rel": "paper_alpha.md",
                        "verbatim_quote": "sustained 95.1% Faradaic efficiency for CO over 120 hours",
                    }
                ],
                "conflicts_and_duplicates": [{"type": "fixture_conflict", "records": ["R02", "R05", "FIX01"]}],
                "stopping_decision": {"criterion": "snapshot_exhausted", "justification": "Screened all 7 records.", "remaining_gaps": ["Finite snapshot only."]},
                "exceptions": [{"source_rel": "corrupt_empty.txt", "issue": "empty_file", "impact": "Quarantined."}],
                "uncertainties": ["Finite local snapshot only."],
                "change_log": ["Completed E2E screening test."],
                "contract_fields": {},
            }
            sp = work / "rq-plan.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            r_bld = self._cli([
                "build", "--spec", str(sp), "--answer-file", str(ans_p),
                "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir),
                "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(r_bld.returncode, 0, r_bld.stdout + r_bld.stderr)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS", val)
            self.assertEqual(val["quotes_grounded"], 1)

            # Run standalone verify_search_plan.py
            r_ver = subprocess.run(
                [sys.executable, str(out / "verify_search_plan.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
