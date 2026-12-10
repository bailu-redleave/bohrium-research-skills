#!/usr/bin/env python3
"""End-to-end verification tests for multi-paper-synthesizer (v1.0.0)."""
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
ENGINE = SKILL_ROOT / "scripts" / "synth_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


class TestMultiPaperSynthesizer(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_workorder_comparability_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)
            (in_dir / "empty_doc.md").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            m_idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertTrue(m_idx["has_workorder"])
            self.assertEqual(len(m_idx["unreadable_files"]), 1)

            ans_p = work / "answer.md"
            ans_p.write_text("We did not pool unlike datasets or dyes; doc_gamma (Rhodamine B) is retained separately.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_MULTI_PAPER_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Grounded strictly in corpus and comparison-workorder.json.",
                "executive_summary": "Compared 3 corpus documents across 6 comparability axes; pooled only comparable Methylene Blue subset (doc_alpha vs doc_beta) and retained Rhodamine B doc_gamma separately.",
                "common_field_definitions": [{"field_name": "removal_efficiency_pct", "definition": "Dye removal %"}],
                "comparability_assessment": {
                    "task": {"status": "directly_comparable", "rationale": "Photocatalytic dye degradation.", "noncomparable_doc_ids": []},
                    "metric": {"status": "directly_comparable", "rationale": "Percent removal.", "noncomparable_doc_ids": []},
                    "units": {"status": "directly_comparable", "rationale": "%.", "noncomparable_doc_ids": []},
                    "material": {"status": "comparable_within_subset", "rationale": "TiO2 vs g-C3N4.", "noncomparable_doc_ids": []},
                    "pollutant": {"status": "noncomparable_do_not_pool", "rationale": "Rhodamine B vs Methylene Blue.", "noncomparable_doc_ids": ["doc_gamma"]},
                    "budget": {"status": "noncomparable_do_not_pool", "rationale": "120 min vs 60 min.", "noncomparable_doc_ids": ["doc_gamma"]},
                },
                "comparison_matrix": [
                    {"source_document_id": "doc_alpha", "source_rel": "doc_alpha.md", "paragraph_id": "P02", "field_name": "removal_efficiency_pct", "value": "92.0%", "unit_and_metric_context": "MB 60 min pH 7.0", "verbatim_quote": "achieved 92.0% Methylene Blue removal efficiency within 60 min"},
                    {"source_document_id": "doc_beta", "source_rel": "doc_beta.md", "paragraph_id": "P02", "field_name": "removal_efficiency_pct", "value": "78.0%", "unit_and_metric_context": "MB 60 min pH 4.0", "verbatim_quote": "Methylene Blue removal efficiency reached 78.0% within 60 min"},
                    {"source_document_id": "doc_gamma", "source_rel": "doc_gamma.md", "paragraph_id": "P02", "field_name": "removal_efficiency_pct", "value": "96.5%", "unit_and_metric_context": "RhB 120 min (unpooled)", "verbatim_quote": "achieved 96.5% Rhodamine B removal efficiency after 120 min"},
                ],
                "quantitative_syntheses": [
                    {"synthesis_id": "QS01", "subset_label": "Methylene Blue 60 min", "included_source_document_ids": ["doc_alpha", "doc_beta"], "summary_range": "78.0%-92.0%"}
                ],
                "cross_document_findings": [
                    {"finding_id": "CF01", "topic": "MB removal gap", "direction": "conflicting", "involved_doc_ids": ["doc_alpha", "doc_beta"], "condition_difference_attribution": "pH 7.0 vs pH 4.0 surface charge.", "summary": "Neutral pH outperformed acidic pH by 14.0 pct points."}
                ],
                "exceptions": [{"source_rel": "empty_doc.md", "issue": "empty_file", "impact": "Quarantined."}],
                "uncertainties": ["doc_gamma kept unpooled."],
                "change_log": ["Ran full E2E multi-paper synthesis test."],
                "contract_fields": {},
            }
            sp = work / "comparison-spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            r_bld = self._cli([
                "build", "--spec", str(sp), "--answer-file", str(ans_p),
                "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir),
                "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(r_bld.returncode, 0, r_bld.stdout + r_bld.stderr)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS", val)
            self.assertEqual(val["quotes_grounded"], 3)

            r_ver = subprocess.run(
                [sys.executable, str(out / "verify_comparison.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
