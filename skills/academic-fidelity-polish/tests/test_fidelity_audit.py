"""CLI regression cases for synthetic editing, provenance and delivery."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(os.environ.get("POLISH_TEST_AUDITOR", ROOT / "scripts/fidelity_audit.py"))


class PolishTests(unittest.TestCase):
    def test_threshold_direction_and_inclusivity(self):
        self.fixture(["Pass if p < 0.05 and x ≥ 2."], ["Pass if p > 0.05 and x > 2."])
        report = self.cli(1)
        self.assertFalse(report["checks"]["numeric_bounds"]["pass"])
        self.fixture(["Pass if x >= 2."], ["Pass if x ≥ 2."])
        self.assertEqual(self.cli()["status"], "pass")

    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        self.source = self.root / "source.md"
        self.target = self.root / "polished.md"
        self.edits = self.root / "edits.jsonl"
        self.report = self.root / "report.json"

    def fixture(self, before, after, separators=None, with_target=True):
        separators = separators or ["\n"] * (len(before) - 1)
        def join(parts):
            return parts[0] + "".join(sep + part for sep, part in zip(separators, parts[1:])) + "\n"
        self.source.write_bytes(join(before).encode("utf-8"))
        if with_target:
            self.target.write_bytes(join(after).encode("utf-8"))
        records = [
            {"id": f"S{n}", "source_ref": f"source.md / S{n}", "source": src, "polished": dst,
             "action": "keep" if src == dst else "edit", "categories": ["none"] if src == dst else ["grammar"],
             "reason": "" if src == dst else "Synthetic language edit for testing an audit boundary.",
             "uncertainty": ""}
            for n, (src, dst) in enumerate(zip(before, after), 1)
        ]
        self.write_log(records)
        return records

    def write_log(self, records):
        self.edits.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records), encoding="utf-8")

    def cli(self, expected=0, *extra, report_path=None, strict=True):
        command = [
            sys.executable, str(SCRIPT), "--source", str(self.source), "--target", str(self.target),
            "--edits", str(self.edits), "--report", str(report_path or self.report), "--require-full-coverage",
        ]
        if strict:
            command.append("--strict-warnings")
        result = subprocess.run(command + list(map(str, extra)), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return json.loads(self.report.read_text(encoding="utf-8")) if self.report.is_file() else None

    def test_positive_english_polish(self):
        self.fixture(["The results suggests a change of 2 mg [4]."],
                     ["The results suggest a change of 2 mg [4]."])
        self.assertEqual(self.cli()["status"], "pass")

    def test_positive_chinese_polish(self):
        self.fixture(["在本实验中，结果初步表明样本质量约为 2 mg。"],
                     ["结果初步表明，在本实验中样本质量约为 2 mg。"])
        self.assertEqual(self.cli()["status"], "pass")

    def test_assemble_keeps_heading_and_paragraph_spacing(self):
        self.fixture(["## Methods", "The samples was 2 mg.", "See Figure 2a."],
                     ["## Methods", "The samples were 2 mg.", "See Figure 2a."],
                     ["\n\n", "\n\n  "], with_target=False)
        report = self.cli(0, "--assemble")
        self.assertEqual(self.target.read_bytes(),
                         b"## Methods\n\nThe samples were 2 mg.\n\n  See Figure 2a.\n")
        self.assertTrue(report["assembly"]["target_written"])
        self.assertEqual(report["inputs"]["edits_sha256"], hashlib.sha256(self.edits.read_bytes()).hexdigest())

    def test_assemble_missing_source_never_writes(self):
        records = self.fixture(["First sentence.", "Second sentence."], ["First sentence.", "Second sentence."], with_target=False)
        self.write_log(records[:1])
        self.assertEqual(self.cli(2, "--assemble")["status"], "error")
        self.assertFalse(self.target.exists())

    def test_assemble_protected_value_failure_never_writes(self):
        self.fixture(["The gain is 50%."], ["The gain is 60%."], with_target=False)
        self.assertEqual(self.cli(1, "--assemble")["status"], "fail")
        self.assertFalse(self.target.exists())

    def test_assembly_refuses_existing_target(self):
        self.fixture(["Keep."], ["Keep."])
        before = self.target.read_bytes()
        self.cli(2, "--assemble")
        self.assertEqual(self.target.read_bytes(), before)

    def test_swapped_qualifier_blocks_strict_gate(self):
        self.fixture(["A may work.", "B works."], ["A works.", "B may work."])
        report = self.cli(1)
        self.assertTrue(report["checks"]["qualifiers"]["pass"])
        self.assertEqual(report["edit_log"]["local_claim_warning_count"], 2)
        self.assertIn("edit_claim_scope", [warning["check"] for warning in report["warnings"]])

    def test_shifted_negation_is_flagged_locally(self):
        self.fixture(["A was not measured.", "B was measured."], ["A was measured.", "B was not measured."])
        summary = self.cli(1)["edit_log"]
        self.assertEqual(summary["local_claim_warning_count"], 2)

    def test_causal_upgrade_is_flagged(self):
        self.fixture(["A was associated with B."], ["A caused B."])
        report = self.cli(1)
        self.assertFalse(report["checks"]["claim_relations"]["pass"])

    def test_figure_panel_change_is_rejected(self):
        self.fixture(["See Figure 2a."], ["See Figure 2b."])
        self.assertFalse(self.cli(1)["checks"]["crossrefs"]["pass"])

    def test_citation_locator_is_protected(self):
        self.fixture([r"See \citep[Results]{paper}."], [r"See \citep[Discussion]{paper}."])
        self.assertFalse(self.cli(1)["checks"]["citations"]["pass"])

    def test_equation_change_is_rejected(self):
        self.fixture(["Then $x=y$."], ["Then $y=x$."])
        self.assertFalse(self.cli(1)["checks"]["math"]["pass"])

    def test_source_coverage_gap_is_reported(self):
        records = self.fixture(["Text one.", "Text two."], ["Text one.", "Text two."])
        self.write_log(records[:1])
        self.assertIn("source_coverage", [error["check"] for error in self.cli(1)["errors"]])

    def test_repeated_sentence_keeps_order(self):
        self.fixture(["Repeated.", "Other text.", "Repeated."], ["Repeated.", "Other text.", "Repeated."], with_target=False)
        self.assertTrue(self.cli(0, "--assemble")["edit_log"]["target_coverage"]["complete"])

    def test_source_cannot_be_report_path(self):
        self.fixture(["Preserve this."], ["Preserve this."])
        before = self.source.read_bytes()
        self.cli(2, report_path=self.source)
        self.assertEqual(self.source.read_bytes(), before)

    def test_harness_checks_optional_field_presence(self):
        self.fixture(["Keep."], ["Keep."])
        case = self.root / "case.json"
        result = self.root / "result.json"
        case.write_text('{"case_id": "demo", "output_contract": {"properties":{"status":{}, "case_id":{}, "notes":{}}, "required":["status"]}}')
        result.write_text('{"case_id":"demo","status":"success"}')
        report = self.cli(1, "--case", case, "--result", result)
        self.assertEqual(report["result_contract"]["missing_fields"], ["notes"])
        result.write_text('{"case_id":"demo","status":"success","notes":null}')
        self.assertEqual(self.cli(0, "--case", case, "--result", result)["status"], "pass")

    def test_abbreviation_definition_allows_extra_spaces(self):
        self.fixture(["machine learning (ML   ) is used."], ["machine learning (ML   ) is used."])
        terms = self.root / "terms.json"
        terms.write_text('{"terms":[{"canonical":"machine learning","full_form":"machine learning","abbreviation":"ML"}]}')
        self.assertEqual(self.cli(0, "--termbase", terms)["termbase"]["terms"][0]["abbreviation_first_use"], "pass")

    def test_locked_term_cannot_disappear_from_one_sentence(self):
        self.fixture(
            ["The finite element model was used.", "The finite element model fits the data."],
            ["The model was used.", "The finite element model fits the data."],
        )
        terms = self.root / "terms.json"
        terms.write_text('{"terms":[{"canonical":"finite element model"}]}', encoding="utf-8")
        issues = self.cli(1, "--termbase", terms)["errors"]
        self.assertTrue(any(issue["check"] == "terminology_scope" and issue["details"] == ["S1"]
                            for issue in issues))

    def test_declared_abbreviation_can_also_be_source_alias(self):
        self.fixture(["Critical Signal (CS) is observable.", "CS is stable."],
                     ["Critical Signal (CS) is observable.", "CS is stable."])
        terms = self.root / "terms.json"
        terms.write_text(json.dumps({"terms": [{"canonical": "Critical Signal", "aliases": ["CS"],
                                                "abbreviation": "CS", "full_form": "Critical Signal"}]}),
                         encoding="utf-8")
        report = self.cli(0, "--termbase", terms)
        self.assertEqual(report["termbase"]["terms"][0]["abbreviation_first_use"], "pass")

    def test_duplicate_change_log_keys_are_rejected(self):
        self.fixture(["Keep."], ["Keep."])
        self.edits.write_text(self.edits.read_text().replace('"id": "S1"', '"id": "S1", "id": "S2"'))
        report = self.cli(2)
        self.assertIn("duplicate JSON key", report["errors"][0]["message"])

    def test_missing_input_returns_execution_error_report(self):
        self.fixture(["Keep."], ["Keep."])
        self.target.unlink()
        self.assertEqual(self.cli(2)["status"], "error")


if __name__ == "__main__":
    unittest.main(verbosity=2)
