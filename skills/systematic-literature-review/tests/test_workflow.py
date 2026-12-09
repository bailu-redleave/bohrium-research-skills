#!/usr/bin/env python3
"""Offline unit & adversarial regression tests for systematic-literature-review."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "review_engine.py"
sys.path.insert(0, str(ROOT / "scripts"))

import review_engine as re_mod  # noqa: E402


class TestSystematicReviewWorkflow(unittest.TestCase):
    def test_ten_record_multiformat_prisma_and_quotes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            inp, work, out = tp / "in", tp / "work", tp / "out"
            inp.mkdir()
            case = {
                "case_id": "CASE-SR-10",
                "task_instruction": "Synthesize evidence on catalyst X durability.",
                "output_contract": {
                    "type": "object",
                    "required": ["case_id", "status", "result", "sources"],
                    "additionalProperties": False,
                    "properties": {
                        "case_id": {"type": "string"},
                        "status": {"type": "string", "enum": ["answered", "partial", "insufficient_evidence"]},
                        "result": {"type": "object"},
                        "sources": {"type": "array"},
                    },
                },
            }
            (inp / "case.json").write_text(json.dumps(case), encoding="utf-8")
            records = [
                {"record_id": f"S{i}", "title": f"Catalyst X stability study {i}", "year": 2020 + (i % 5),
                 "doi": f"10.1000/cat.{i}", "database": "PubMed" if i <= 5 else "WoS",
                 "abstract": f"Catalyst X retained {85 + i}.0% activity at 20 mg/L over 10 h.",
                 "full_text_available": i in (1, 2, 3, 4, 6)}
                for i in range(1, 9)
            ]
            # Add 1 exact DOI duplicate + 1 BibTeX entry -> 10 records total (9 unique sources)
            records.append({
                "record_id": "S9_DUP", "title": "Catalyst X stability study 1 (dup)",
                "year": 2021, "doi": "https://doi.org/10.1000/CAT.1", "database": "WoS",
                "abstract": "Duplicate of S1.", "full_text_available": False,
            })
            (inp / "records.json").write_text(json.dumps({"records": records}), encoding="utf-8")
            (inp / "extra.bib").write_text(
                '@article{S10_BIB, title={Editorial commentary on catalyst X}, author={Doe, J}, year={2024}, abstract={Short opinion piece without data.}}\n',
                encoding="utf-8",
            )
            rc_init = re_mod.main(["init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)])
            self.assertEqual(rc_init, 0)
            self.assertTrue((out / "result.json").is_file())
            self.assertTrue((work / ".checkpoint_sha").is_file())
            idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(idx["records"]), 10)
            self.assertEqual(len(idx["duplicate_candidates"]), 1)

            starter = json.loads((work / "review-spec.starter.json").read_text(encoding="utf-8"))
            starter["search_strategy"]["queries"] = [
                {"database": "PubMed", "intent": "Core terms", "query": '"catalyst x" AND (stability OR commentary) AND yr:2020-2025'}
            ]
            starter["eligibility_criteria"]["exclusion"] = [
                {"id": "EC1", "domain": "study_design", "priority": 1, "rule": "Editorial without primary data"},
                {"id": "EC2", "domain": "outcome", "priority": 2, "rule": "Short duration"},
            ]
            for r in starter["screening"]["records"]:
                if r["record_id"] == "S10_BIB":
                    r["ta_decision"] = "exclude"
                    r["ta_r1_decision"] = "exclude"
                    r["ta_r2_decision"] = "include"
                    r["ta_clause_ids"] = ["EC1"]
                    r["ta_reason_code"] = "OUT_DES"
                    r["ta_reason"] = "Editorial without primary data"
                    r["arbitration_note"] = "Excluded per EC1 after dual review"
                    r["ft_decision"] = "not_applicable"
                elif r["record_id"] == "S6":
                    r["ft_decision"] = "exclude"
                    r["ft_clause_ids"] = ["EC2"]
                    r["ft_reason_code"] = "OUT_OUT"
                    r["ft_reason"] = "Excluded at FT per EC2"
            # Appraise the 4 included studies: S1, S2, S3, S4
            starter["quality_appraisal"]["studies"] = [
                {
                    "record_id": f"S{i}", "overall_rating": "low",
                    "impact_on_synthesis": "High-confidence weight in primary synthesis.",
                    "domains": [{"domain": "study_design", "rating": "low", "location": f"S{i}:META", "evidence": f"retained {85+i}.0% activity at 20 mg/L"}],
                }
                for i in (1, 2, 3, 4)
            ]
            starter["evidence_matrix"] = [
                {"record_id": "S1", "source_id": "S1", "key_findings": "Retained 86.0% activity at 20 mg/L.", "location": "S1:META", "evidence_quote": "Catalyst X retained 86.0% activity at 20 mg/L over 10 h."}
            ]
            starter["claims"] = [
                {"claim_id": "CL-01", "source_id": "S1", "location": "S1:META", "statement": "S1 maintained 86.0% activity at 20 mg/L.", "evidence": "Catalyst X retained 86.0% activity at 20 mg/L over 10 h."}
            ]
            starter["conflict_matrix"] = [
                {"topic": "Durability range", "position_a": "86.0% retention", "sources_a": "S1", "position_b": "89.0% retention", "sources_b": "S4", "explanation": "Operating temperature difference"}
            ]
            spec_p = work / "review-spec.json"
            spec_p.write_text(json.dumps(starter), encoding="utf-8")
            ans_p = work / "answer.md"
            ans_p.write_text("Bounded synthesis of 4 included studies from 10 local records (9 unique sources).", encoding="utf-8")

            rc_b = re_mod.main(["build", "--spec", str(spec_p), "--answer-file", str(ans_p), "--case", str(inp / "case.json"), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
            self.assertEqual(rc_b, 0)
            self.assertFalse((work / ".checkpoint_sha").exists())
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(set(res.keys()), {"case_id", "status", "result", "sources"})
            self.assertEqual(res["status"], "answered")
            prisma = json.loads((out / "prisma-flow.json").read_text(encoding="utf-8"))
            self.assertTrue(prisma["conservation_ok"])
            self.assertEqual(prisma["records_identified"], 10)
            self.assertEqual(prisma["duplicate_records_removed"], 1)
            self.assertEqual(prisma["records_screened"], 9)
            self.assertEqual(prisma["records_excluded_ta"], 1)
            self.assertEqual(prisma["reports_not_retrieved"], 3)  # S5, S7, S8
            self.assertEqual(prisma["reports_assessed_eligibility"], 5)
            self.assertEqual(prisma["reports_excluded_ft"], 1)  # S6
            self.assertEqual(prisma["studies_included"], 4)  # S1..S4

    def test_prospective_protocol_zero_records_graceful(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            inp, work, out = tp / "in", tp / "work", tp / "out"
            inp.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "CASE-PROTO", "task_instruction": "Draft prospective systematic review protocol."}), encoding="utf-8")
            (inp / "task.md").write_text("# Prospective Protocol\nNo studies attached yet.\n", encoding="utf-8")
            self.assertEqual(re_mod.main(["init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)]), 0)
            starter = json.loads((work / "review-spec.starter.json").read_text(encoding="utf-8"))
            self.assertEqual(starter["review_mode"], "prospective_protocol")
            starter["search_strategy"]["queries"] = [{"database": "PubMed", "query": '"solid electrolyte" AND dendrite* AND yr:2020-2026'}]
            spec_p = work / "review-spec.json"
            spec_p.write_text(json.dumps(starter), encoding="utf-8")
            self.assertEqual(re_mod.main(["build", "--spec", str(spec_p), "--case", str(inp / "case.json"), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"]), 0)

    def test_ris_and_jats_xml_and_help_smoke_no_pycache(self) -> None:
        ris = "TY  - JOUR\nID  - RIS1\nTI  - Perovskite lifetime test\nAU  - Li, A\nPY  - 2024\nDO  - 10.1000/p.1\nAB  - Stable for 500 h.\nER  -\n"
        parsed = re_mod._parse_ris(ris, "demo.ris")
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["doi"], "10.1000/p.1")
        with tempfile.TemporaryDirectory() as td:
            xp = pathlib.Path(td) / "paper.xml"
            xp.write_text('<article xmlns="http://jats.nlm.nih.gov"><article-title>Sample JATS Title</article-title><article-id pub-id-type="doi">10.1000/j.2</article-id><p id="p1">Efficiency reached 24.5 percent under AM1.5G.</p></article>', encoding="utf-8")
            segs, meta = re_mod._read_jats_or_xml(xp)
            self.assertEqual(len(segs), 1)
            self.assertEqual(meta["doi"], "10.1000/j.2")
        p = subprocess.run([sys.executable, str(ENGINE), "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0)
        self.assertIn("review_engine.py", p.stdout)
        self.assertEqual(list((ROOT / "scripts").glob("__pycache__")), [])

    def test_markdown_table_corpus_digest_and_shorthand_spec(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            inp, work, out = tp / "in", tp / "work", tp / "out"
            inp.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "MD-CORPUS"}), encoding="utf-8")
            (inp / "records.md").write_text(
                "# Candidate Studies\n\n"
                "| record_id | title | year | doi | abstract | full_text_available |\n"
                "|---|---|---:|---|---|:---:|\n"
                "| M1 | Solid electrolyte dendrite suppression | 2024 | 10.1000/se.1 | Achieved 99.1% CE at 2 mA/cm2. | true |\n"
                "| M2 | Commentary on solid electrolytes | 2023 | 10.1000/se.2 | Opinion editorial without measurements. | false |\n",
                encoding="utf-8",
            )
            self.assertEqual(re_mod.main(["init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)]), 0)
            self.assertTrue((work / "corpus-digest.md").is_file())
            self.assertIn("Achieved 99.1% CE", (work / "corpus-digest.md").read_text(encoding="utf-8"))
            idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(idx["records"]), 2)
            # Test compact shorthand screening records + dict domains in quality appraisal
            spec = {
                "case_id": "MD-CORPUS", "status": "answered",
                "search_strategy": {"queries": [{"database": "Local", "query": '"solid electrolyte" AND dendrite*'}]},
                "eligibility_criteria": {"version": "1.0.0", "inclusion": [{"id": "IC1", "rule": "Primary data"}], "exclusion": [{"id": "EC1", "rule": "Editorial"}]},
                "screening": {"records": [
                    {"record_id": "M1", "decision": "include"},
                    {"record_id": "M2", "decision": "exclude", "stage": "ta", "clauses": ["EC1"], "reason": "Editorial"},
                ]},
                "quality_appraisal": {"studies": [
                    {"record_id": "M1", "overall_rating": "low", "impact_on_synthesis": "Primary weight.", "domains": {"study_design": {"rating": "low", "location": "M1:META", "evidence": "Achieved 99.1% CE"}}}
                ]},
                "evidence_matrix": [{"record_id": "M1", "source_id": "M1", "location": "M1:META", "key_findings": "99.1% CE", "evidence_quote": "Achieved 99.1% CE at 2 mA/cm2."}],
                "claims": [],
            }
            sp = work / "spec.json"
            sp.write_text(json.dumps(spec), encoding="utf-8")
            self.assertEqual(re_mod.main(["build", "--spec", str(sp), "--case", str(inp / "case.json"), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"]), 0)
            prisma = json.loads((out / "prisma-flow.json").read_text(encoding="utf-8"))
            self.assertEqual(prisma["studies_included"], 1)
            self.assertEqual(prisma["records_excluded_ta"], 1)


if __name__ == "__main__":
    unittest.main()
