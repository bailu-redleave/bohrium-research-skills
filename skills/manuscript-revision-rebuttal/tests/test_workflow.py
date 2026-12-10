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

    def test_v3_multifile_blocks_dsl_colon_safety_chained_tracked_and_commitments(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            inp, work, out = tp / "in", tp / "work", tp / "out"
            (inp / "materials").mkdir(parents=True)
            case = {
                "case_id": "REV-V3-BLOCKS",
                "output_contract": {
                    "case_id": "原样保留",
                    "deliverable": "可编辑修订稿与回复信",
                    "preserved_facts": "数字与来源保真",
                    "evidence_map": "定位映射",
                    "change_log": "修改台账",
                    "custom_summary": "动态补充字段",
                },
            }
            (inp / "case.json").write_text(json.dumps(case), encoding="utf-8")
            (inp / "materials" / "manuscript-baseline.md").write_text(
                "# Study\n\n## Methods\nSamples (n = 48) were measured.\nDOI: 10.1000/base.1\n\n"
                "## Discussion\nOur model proves universal accuracy across all labs.\n",
                encoding="utf-8",
            )
            (inp / "materials" / "reviewer-comments.md").write_text(
                "## Reviewer 1\n1. Soften the universal accuracy claim in Discussion. Furthermore, add external lab validation.\n\n"
                "## Reviewer 2\n1. Confirm Round 1 commitment to preserve n = 48 and DOI 10.1000/base.1 in Discussion/Methods.\n",
                encoding="utf-8",
            )
            self.assertEqual(rev.main(["init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)]), 0)
            self.assertTrue((work / "revision-signals.md").is_file())
            self.assertTrue((work / "plan-blocks.starter.txt").is_file())
            sig_txt = (work / "revision-signals.md").read_text(encoding="utf-8")
            self.assertIn("proves", sig_txt)
            self.assertIn("Round 1", sig_txt)

            # Part 1: meta + R1 split + chained same-paragraph edits E01 -> E02 (with DOI: colon safety in E03!)
            (work / "plan_01.txt").write_text(
                "=== meta\n"
                "status: answered\n"
                "cover_note:\n"
                "Dear Editor, we addressed all comments cleanly.\n\n"
                "=== comment R1-C1a\n"
                "parent_id: R1-C1\n"
                "reviewer: Reviewer 1\n"
                "source_lines: L2\n"
                "type: scope\n"
                "severity: major\n"
                "decision: accept\n"
                "tone: accept\n"
                "original_excerpt:\n"
                "Soften the universal accuracy claim.\n"
                "response:\n"
                "We tempered the Discussion claim (E01).\n\n"
                "=== comment R1-C1b\n"
                "parent_id: R1-C1\n"
                "reviewer: Reviewer 1\n"
                "source_lines: L2\n"
                "type: data\n"
                "severity: major\n"
                "decision: partial\n"
                "tone: clarify\n"
                "author_confirmation_needed: true\n"
                "original_excerpt:\n"
                "Add external lab validation.\n"
                "response:\n"
                "External validation is outside supplied materials; limitation added (E02) and EV01 logged.\n\n"
                "=== edit E01\n"
                "op: replace_exact\n"
                "comment_ids: R1-C1a\n"
                "rationale: Bound claim to tested cohort\n"
                "old_text:\n"
                "Our model proves universal accuracy across all labs.\n"
                "new_text:\n"
                "Our model shows consistent accuracy on the evaluated cohort (n = 48).\n\n"
                "=== edit E02\n"
                "op: insert_after\n"
                "comment_ids: R1-C1b\n"
                "rationale: Chained same-paragraph limitation insert\n"
                "old_text:\n"
                "evaluated cohort (n = 48).\n"
                "new_text:\n"
                "<<< External multi-lab validation remains future work.>>>\n",
                encoding="utf-8",
            )
            # Part 2: R2 + evidence + commitment + edit containing "DOI: 10.1000/base.1" (colon line inside old_text!)
            (work / "plan_02.txt").write_text(
                "=== comment R2-C1\n"
                "reviewer: Reviewer 2\n"
                "source_lines: L5\n"
                "type: writing\n"
                "severity: minor\n"
                "decision: accept\n"
                "tone: accept\n"
                "original_excerpt:\n"
                "Confirm Round 1 commitment.\n"
                "response:\n"
                "WRONG_DRAFT_WILL_BE_OVERRIDDEN\n\n"
                "=== edit E03\n"
                "op: replace_exact\n"
                "comment_ids: R2-C1\n"
                "rationale: Clarify provenance tag without altering DOI\n"
                "old_text:\n"
                "Samples (n = 48) were measured.\n"
                "DOI: 10.1000/base.1\n"
                "new_text:\n"
                "Samples (n = 48, Round 1 cohort preserved) were measured.\n"
                "DOI: 10.1000/base.1\n\n"
                "=== evidence EV01\n"
                "comment_ids: R1-C1b\n"
                "status: cannot_complete_in_exercise\n"
                "source: not supplied\n"
                "description: External multi-lab validation dataset\n"
                "mitigation: Added explicit limitation sentence (E02).\n\n"
                "=== commitment PR01\n"
                "round: Round 1\n"
                "comment_id: R2-C1\n"
                "status: verified_preserved\n"
                "location: Methods\n"
                "verify_phrase: n = 48\n"
                "promise: Preserve cohort size n = 48 and DOI 10.1000/base.1.\n",
                encoding="utf-8",
            )
            # Part 3: Idempotent override for R2-C1 only + dynamic --answers
            (work / "plan_fix.txt").write_text(
                "=== comment R2-C1\n"
                "response:\n"
                "We verified that n = 48 and DOI 10.1000/base.1 remain intact and clarified Round 1 preservation in Methods (E03).\n",
                encoding="utf-8",
            )
            (work / "answers.txt").write_text("custom_summary: Filled via --answers cleanly.\n", encoding="utf-8")

            rc = rev.main([
                "build",
                "--blocks", str(work / "plan_01.txt"), str(work / "plan_02.txt"), str(work / "plan_fix.txt"),
                "--answers", str(work / "answers.txt"),
                "--case", str(inp / "case.json"), "--input", str(inp),
                "--index", str(work / "material-index.json"),
                "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(rc, 0)
            tracked = (out / "tracked-changes-manuscript.md").read_text(encoding="utf-8")
            # Chained same-paragraph edits E01 + E02 AND colon-containing E03 MUST ALL appear in tracked-changes!
            self.assertIn("[E01", tracked)
            self.assertIn("[E02", tracked)
            self.assertIn("[E03", tracked)
            letter = (out / "response-to-reviewers.md").read_text(encoding="utf-8")
            self.assertIn("Prior-Round Commitment Verification Ledger", letter)
            self.assertIn("PR01", letter)
            self.assertNotIn("WRONG_DRAFT_WILL_BE_OVERRIDDEN", letter)
            self.assertIn("clarified Round 1 preservation", letter)
            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["custom_summary"], "Filled via --answers cleanly.")
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["metrics"]["tracked_edits_present"], 3)
            self.assertEqual(val["metrics"]["broken_prior_commitments"], 0)

    def test_passthrough_inline_markers_stripped_and_mapped(self) -> None:
        base = "# Paper\n\n## Methods\nMethod A.\n\n## Discussion\nClaim B.\n"
        rev_raw = "# Paper\n\n## Methods\nMethod A clarified. <!-- [R1-C1] -->\n\n## Discussion\nClaim B tempered. <!-- [R2-C1] -->\n"
        comments = [
            {"comment_id": "R1-C1", "decision": "accept", "response_text": "Clarified Method A."},
            {"comment_id": "R2-C1", "decision": "accept", "response_text": "Tempered Claim B."},
        ]
        clean, tracked, recs = rev._link_passthrough_hunks(base, rev_raw, comments)
        self.assertNotIn("<!--", clean)
        self.assertEqual(comments[0]["edit_ids"], ["E01"])
        self.assertEqual(comments[1]["edit_ids"], ["E02"])
        self.assertIn("[E01/R1-C1]", tracked)
        self.assertIn("[E02/R2-C1]", tracked)


if __name__ == "__main__":
    unittest.main()
