#!/usr/bin/env python3
"""End-to-end verification tests for patent-tech-retriever (v1.0.0)."""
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
ENGINE = SKILL_ROOT / "scripts" / "patent_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


class TestPatentTechRetriever(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_init_build_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)
            (in_dir / "corrupt_scan.txt").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            m_idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(m_idx["unreadable_files"]), 1)

            ans_p = work / "answer.md"
            ans_p.write_text("Current official legal status is unknown offline; neither exhaustive patent family nor equal claim scope nor freedom-to-operate clearance is claimed.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_PATENT_RETRIEVER_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Finite local patent corpus only; current official legal status unknown offline.",
                "executive_summary": "Audited US11900001B2 grant, WO2022101234A1 merged-OCR publication, and comparison_paper.md; quarantined corrupt_scan.txt.",
                "search_queries": [
                    {"query_id": "Q1", "query_type": "number_lookup", "query_expression": "US11900001B2 OR WO2022101234A1", "ipc_cpc_codes": ["H01M 10/0562"]},
                    {"query_id": "Q2", "query_type": "scientific_literature", "query_expression": "Li2ZrCl6 halide coating", "ipc_cpc_codes": []},
                ],
                "corpus_documents": [
                    {"source_rel": "uspto_patent_us11900001b2.md", "document_type": "uspto_facsimile", "authorization_tier": "green_public", "publication_number": "", "application_number": "US17801234", "grant_number": "US11900001B2", "priority_number": "US63199001", "relevance_note": "Granted US claim 1."},
                    {"source_rel": "wo2022101234a1_merged_ocr.txt", "document_type": "wo_ocr_record", "authorization_tier": "green_public", "publication_number": "WO2022101234A1", "application_number": "PCTUS2022028400", "grant_number": "", "priority_number": "US63199001", "relevance_note": "WO merged OCR application."},
                    {"source_rel": "comparison_paper.md", "document_type": "scientific_paper", "authorization_tier": "green_public", "publication_number": "", "application_number": "", "grant_number": "", "priority_number": "", "relevance_note": "Academic comparison."},
                    {"source_rel": "corrupt_scan.txt", "document_type": "unreadable_quarantined", "authorization_tier": "green_public", "publication_number": "", "application_number": "", "grant_number": "", "priority_number": "", "relevance_note": "Empty file quarantined."},
                ],
                "patent_families": [
                    {"family_id": "FAM_OBS_01", "family_basis": "simple_priority_observed", "members": ["US11900001B2", "WO2022101234A1"], "exhaustive_family_claimed": False, "equal_claim_scope_assumed": False}
                ],
                "claim_versions": [
                    {"patent_id": "US11900001B2", "claim_type": "independent", "version_stage": "granted_patent", "source_rel": "uspto_patent_us11900001b2.md", "ocr_boundary_note": "Clean text."},
                    {"patent_id": "WO2022101234A1", "claim_type": "independent", "version_stage": "wo_ocr_merged", "source_rel": "wo2022101234a1_merged_ocr.txt", "ocr_boundary_note": "WO merged OCR boundary retained explicitly."},
                ],
                "legal_status_checks": [
                    {"patent_id": "US11900001B2", "legal_status_source": "uspto_patent_us11900001b2.md", "snapshot_date": "2024-03-12", "current_official_legal_status": "unknown_offline"},
                    {"patent_id": "WO2022101234A1", "legal_status_source": "wo2022101234a1_merged_ocr.txt", "snapshot_date": "2022-11-17", "current_official_legal_status": "unknown_offline"},
                ],
                "evidence_quotes": [
                    {"source_rel": "uspto_patent_us11900001b2.md", "verbatim_quote": "coated with 1.5 to 4.0 wt% lithium-zirconium-chloride halide layer"}
                ],
                "exceptions": [{"source_rel": "corrupt_scan.txt", "issue": "empty_file", "impact": "Quarantined."}],
                "uncertainties": ["Current official legal status unknown offline."],
                "change_log": ["Ran full E2E patent test."],
                "contract_fields": {},
            }
            sp = work / "patent-spec.json"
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

            r_ver = subprocess.run(
                [sys.executable, str(out / "verify_patent_audit.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
