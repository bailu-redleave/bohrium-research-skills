#!/usr/bin/env python3
"""Offline unit & adversarial regression tests for manuscript-revision-rebuttal."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENGINE = ROOT / "scripts" / "revision_engine.py"
sys.path.insert(0, str(ROOT / "scripts"))

import revision_engine as rev  # noqa: E402


class TestManuscriptRevisionWorkflow(unittest.TestCase):
    def test_e2e_controlled_revision_with_subitem_split_and_strict_contract(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            inp, work, out = tp / "in", tp / "work", tp / "out"
            (inp / "materials").mkdir(parents=True)
            case = {
                "case_id": "REV-CASE-01",
                "task_instruction": "Revise baseline manuscript per reviewer comments summary.",
                "output_contract": {
                    "case_id": "原样保留",
                    "deliverable": "可编辑修订稿与回复信",
                    "preserved_facts": "数字与来源保真",
                    "evidence_map": "定位映射",
                    "change_log": "修改台账",
                    "status": "answered|partial|insufficient_evidence",
                },
            }
            (inp / "case.json").write_text(json.dumps(case), encoding="utf-8")
            (inp / "materials" / "manuscript-baseline.md").write_text(
                "# Synthetic Study\n\n## Methods\nSamples (n = 48) were tested at room temperature with 15 mg/L buffer.\n\n"
                "## Results\nAccuracy rose by 18.5% (p = 0.012). DOI: 10.1000/base.1.\n\n"
                "## Discussion\nOur method proves universal generalization everywhere.\n",
                encoding="utf-8",
            )
            (inp / "materials" / "reviewer-comments.md").write_text(
                "## Reviewer 1\n"
                "1. Soften the universal generalization claim in Discussion. Furthermore, add an external independent cohort.\n\n"
                "## Reviewer 2\n"
                "1. Clarify the exact temperature range for 'room temperature' in Methods.\n",
                encoding="utf-8",
            )
            self.assertEqual(rev.main(["init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)]), 0)
            self.assertTrue((work / ".checkpoint_sha").is_file())
            self.assertTrue((work / "baseline-numbered.md").is_file())

            plan = {
                "case_id": "REV-CASE-01",
                "status": "answered",
                "baseline_file": "materials/manuscript-baseline.md",
                "baseline_version_id": "manuscript-baseline.md@test",
                "scope_note": "Controlled revision exercise on the supplied baseline and comment summary only.",
                "cover_note": "Dear Editor, thank you for coordinating this review.",
                "comments": [
                    {
                        "comment_id": "R1-C1a", "parent_id": "R1-C1", "reviewer": "Reviewer 1",
                        "source_lines": "L2", "original_excerpt": "Soften the universal generalization claim in Discussion.",
                        "type": "scope", "severity": "major", "decision": "accept", "tone": "accept",
                        "response_text": "We have revised the Discussion sentence to bound our conclusion to the tested dataset (n = 48).",
                        "edit_ids": ["E01"], "evidence_ids": [], "author_confirmation_needed": False, "unresolved_note": "",
                    },
                    {
                        "comment_id": "R1-C1b", "parent_id": "R1-C1", "reviewer": "Reviewer 1",
                        "source_lines": "L2", "original_excerpt": "Add an external independent cohort.",
                        "type": "data", "severity": "major", "decision": "partial", "tone": "clarify",
                        "response_text": "Collecting an external cohort is outside the supplied materials in this controlled exercise; we added an explicit limitation in Discussion and logged EV01.",
                        "edit_ids": ["E02"], "evidence_ids": ["EV01"], "author_confirmation_needed": True,
                        "unresolved_note": "Pending external cohort data from authors.",
                    },
                    {
                        "comment_id": "R2-C1", "parent_id": None, "reviewer": "Reviewer 2",
                        "source_lines": "L5", "original_excerpt": "Clarify the exact temperature range for room temperature.",
                        "type": "method", "severity": "minor", "decision": "partial", "tone": "clarify",
                        "response_text": "Exact numeric temperature is not reported in the baseline; we inserted an explicit author-confirmation placeholder in Methods and logged EV02.",
                        "edit_ids": ["E03"], "evidence_ids": ["EV02"], "author_confirmation_needed": True,
                        "unresolved_note": "Authors to insert measured lab temperature range.",
                    },
                ],
                "edits": [
                    {"edit_id": "E01", "op": "replace_exact", "comment_ids": ["R1-C1a"],
                     "old_text": "Our method proves universal generalization everywhere.",
                     "new_text": "Our method demonstrates promising performance within the evaluated dataset (n = 48).",
                     "rationale": "Temper overclaim to match scope"},
                    {"edit_id": "E02", "op": "insert_after", "comment_ids": ["R1-C1b"],
                     "old_text": "within the evaluated dataset (n = 48).",
                     "new_text": " Generalizability to external independent cohorts remains to be established.",
                     "rationale": "State pending external validation transparently"},
                    {"edit_id": "E03", "op": "replace_exact", "comment_ids": ["R2-C1"],
                     "old_text": "at room temperature",
                     "new_text": "at room temperature [AUTHOR CONFIRMATION: exact °C range not specified in baseline]",
                     "rationale": "Flag missing parameter without fabricating value", "requires_author_confirmation": True},
                ],
                "evidence_items": [
                    {"evidence_id": "EV01", "comment_ids": ["R1-C1b"], "status": "cannot_complete_in_exercise",
                     "description": "External independent validation cohort.", "source": "not supplied",
                     "mitigation": "Tempered conclusion and added explicit limitation (E01, E02)."},
                    {"evidence_id": "EV02", "comment_ids": ["R2-C1"], "status": "pending_author_data",
                     "description": "Measured numeric ambient temperature range.", "source": "lab notebook (author-held)",
                     "mitigation": "Marked explicit placeholder in Methods without fabricating degrees (E03)."},
                ],
            }
            pp = work / "plan.json"
            pp.write_text(json.dumps(plan), encoding="utf-8")
            rc = rev.main(["build", "--plan", str(pp), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
            self.assertEqual(rc, 0)
            self.assertFalse((work / ".checkpoint_sha").exists())
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            for k in ("case_id", "deliverable", "preserved_facts", "evidence_map", "change_log", "status"):
                self.assertIn(k, res)
            self.assertEqual(res["status"], "answered")
            letter = (out / "response-to-reviewers.md").read_text(encoding="utf-8")
            self.assertIn("R1-C1a", letter)
            self.assertIn("R1-C1b", letter)
            self.assertIn("R2-C1", letter)
            self.assertIn("E01", letter)
            rev_md = (out / "revised-manuscript.md").read_text(encoding="utf-8")
            self.assertIn("10.1000/base.1", rev_md)
            self.assertIn("15 mg/L", rev_md)
            diff_txt = (out / "manuscript.diff").read_text(encoding="utf-8")
            self.assertIn("--- a/materials/manuscript-baseline.md", diff_txt)

    def test_missing_baseline_graceful_and_help_smoke_no_pycache(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            inp, work, out = tp / "in", tp / "work", tp / "out"
            inp.mkdir()
            (inp / "case.json").write_text(json.dumps({"case_id": "EMPTY-REV"}), encoding="utf-8")
            self.assertEqual(rev.main(["init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)]), 0)
        p = subprocess.run([sys.executable, str(ENGINE), "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0)
        self.assertIn("revision_engine.py", p.stdout)
        self.assertEqual(list((ROOT / "scripts").glob("__pycache__")), [])

    def test_normalized_anchor_append_section_and_passthrough(self) -> None:
        base = "# Title\n\n## Methods\nSamples were tested  at “room temperature” with 15 mg/L.\n\n## Discussion\nInitial findings.\n"
        # Whitespace + smart-quote normalized match + append_to_section
        clean, tracked, recs = rev.apply_manuscript_edits(base, [
            {"edit_id": "E01", "op": "replace_exact", "comment_ids": ["R1-C1"], "old_text": 'tested at "room temperature"', "new_text": "tested at ambient temperature"},
            {"edit_id": "E02", "op": "append_to_section", "section": "Discussion", "comment_ids": ["R1-C2"], "new_text": "Limitations: external cohort pending."},
        ])
        self.assertTrue(all(r["applied"] and r["post_verified"] for r in recs))
        self.assertIn("ambient temperature", clean)
        self.assertIn("Limitations: external cohort pending.", clean)

        # Passthrough revised_manuscript_file mode
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            inp, work, out = tp / "in", tp / "work", tp / "out"
            (inp / "materials").mkdir(parents=True)
            (inp / "case.json").write_text(json.dumps({"case_id": "PT-01", "output_contract": {"case_id": "id", "deliverable": "obj", "preserved_facts": "obj", "evidence_map": "arr", "change_log": "arr"}}), encoding="utf-8")
            (inp / "materials" / "manuscript-baseline.md").write_text(base, encoding="utf-8")
            (inp / "materials" / "reviewer-comments.md").write_text("## Reviewer 1\n1. Add limitations in Discussion.\n", encoding="utf-8")
            rev.main(["init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)])
            (work / "my_revised.md").write_text(clean, encoding="utf-8")
            plan = {
                "case_id": "PT-01", "status": "answered", "revised_manuscript_file": "my_revised.md",
                "comments": [{"comment_id": "R1-C1", "reviewer": "Reviewer 1", "decision": "accept", "tone": "accept", "response_text": "We added explicit limitations in Discussion."}],
            }
            (work / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
            rc = rev.main(["build", "--plan", str(work / "plan.json"), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
            self.assertEqual(rc, 0)
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertIn("revised_manuscript_markdown", res["deliverable"])
            self.assertIn("Limitations: external cohort pending.", res["deliverable"]["revised_manuscript_markdown"])
            self.assertNotIn("WARNING: edit failed", res["deliverable"]["response_letter_markdown"])


if __name__ == "__main__":
    unittest.main()
