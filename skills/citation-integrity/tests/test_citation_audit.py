import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "citation_audit.py"
SPEC = importlib.util.spec_from_file_location("citation_audit", MODULE_PATH)
citation_audit = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(citation_audit)


class CitationAuditTests(unittest.TestCase):
    def test_biblatex_multicite_keeps_each_key_once_and_notes_out_of_numbering(self):
        manuscript = self.root / "draft.tex"
        manuscript.write_text(r"\parencites[2]{alpha2024}[see][8]{beta2024,beta_preprint}.", encoding="utf-8")
        result = citation_audit.audit_manuscript(manuscript, citation_audit.load_libraries([self.library]))
        self.assertEqual(result["keyed_citations"][0]["keys"], ["alpha2024", "beta2024", "beta_preprint"])
        self.assertEqual(result["numeric_citations"], [])

    def test_renumber_preserves_tex_postnotes_and_comments(self):
        draft = self.root / "numbers.ltx"
        draft.write_text("See [2] and " + r"\textcite[99]{alpha2024}. % [8]" +
                         "\nThen [1].\n\nReferences\n[1] First.\n[2] Second.\n", encoding="utf-8")
        target = self.root / "result.ltx"
        citation_audit.renumber_manuscript(draft, target, "error")
        self.assertIn(r"See [1] and \textcite[99]{alpha2024}. % [8]", target.read_text(encoding="utf-8"))
        self.assertIn("Then [2].", target.read_text(encoding="utf-8"))

    def test_biblatex_notes_comments_and_missing_keys(self):
        manuscript = self.root / "draft.tex"
        manuscript.write_text(
            r"\Textcite[see][4]{alpha2024} at 80\% and \parencite{missing2025}. % \cite{unused}[8]",
            encoding="utf-8",
        )
        report = citation_audit.audit_manuscript(manuscript, citation_audit.load_libraries([self.library]))
        self.assertEqual([item["keys"] for item in report["keyed_citations"]], [["alpha2024"], ["missing2025"]])
        self.assertEqual(report["numeric_citations"], [])
        self.assertEqual([issue["keys"] for issue in report["issues"] if issue["code"] == "missing_bibliography_keys"],
                         [["missing2025"]])

    def setUp(self):
        # CITATION_TEST_TMP may name a pre-created parent with one empty
        # subdirectory per test; this is useful in restricted sandboxes.
        external_root = os.environ.get("CITATION_TEST_TMP")
        if external_root:
            self.temp = None
            self.root = Path(external_root) / self._testMethodName
        else:
            self.temp = tempfile.TemporaryDirectory()
            self.root = Path(self.temp.name)
        self.library = self.root / "references.bib"
        self.library.write_text(
            """@article{alpha2024,
  author = {Alice Zhang and Bob Li},
  title = {Alpha Study},
  year = {2024},
  journal = {Synthetic Journal},
  doi = {10.1000/alpha}
}
@article{beta2024,
  author = {Carol Wang},
  title = {A {BibTeX} Study},
  year = {2024},
  journal = {Synthetic Journal},
  doi = {https://doi.org/10.1000/BETA}
}
@misc{beta_preprint,
  author = {Carol Wang},
  title = {A BibTeX Study},
  year = {2024},
  doi = {10.1000/beta}
}
""",
            encoding="utf-8",
        )
        self.manuscript = self.root / "manuscript.md"
        self.manuscript.write_text(
            """# Synthetic manuscript

Beta is discussed first [2,3]. Alpha follows [1].
Literal code is not a citation: `[9]`.

## References

[1] Zhang A, Li B. Alpha Study. 2024.
[2] Wang C. A BibTeX Study. 2024.
[3] Wang C. A BibTeX Study. Preprint.
""",
            encoding="utf-8",
        )

    def tearDown(self):
        if self.temp is not None:
            self.temp.cleanup()

    def test_bib_parse_and_conservative_duplicates(self):
        records = citation_audit.load_libraries([self.library])
        self.assertEqual(3, len(records))
        self.assertEqual("A BibTeX Study", records[1]["title"])
        self.assertEqual("10.1000/beta", records[1]["doi"])
        duplicates = citation_audit.duplicate_analysis(records)
        self.assertEqual(1, len(duplicates["automatic_clusters"]))
        self.assertEqual(
            ["r0002", "r0003"],
            duplicates["automatic_clusters"][0]["member_record_ids"],
        )

    def test_audit_ignores_inline_code_and_detects_order(self):
        records = citation_audit.load_libraries([self.library])
        report = citation_audit.audit_manuscript(self.manuscript, records)
        self.assertEqual(2, report["summary"]["numeric_citation_instances"])
        self.assertEqual(["2", "3", "1"], report["first_appearance_numeric_labels"])
        codes = {item["code"] for item in report["issues"]}
        self.assertIn("not_first_appearance_order", codes)
        self.assertNotIn("dangling_numeric_citations", codes)

    def test_renumber_synchronizes_body_and_list_and_is_idempotent(self):
        output = self.root / "out.md"
        mapping_path = self.root / "map.json"
        result = citation_audit.renumber_manuscript(self.manuscript, output, "error")
        mapping_path.write_text(json.dumps(result), encoding="utf-8")
        text = output.read_text(encoding="utf-8")
        self.assertIn("first [1,2]", text)
        self.assertIn("follows [3]", text)
        self.assertIn("`[9]`", text)
        self.assertLess(text.index("[1] Wang C"), text.index("[3] Zhang A"))
        self.assertEqual(
            {"2": "1", "3": "2", "1": "3"},
            {item["old_label"]: item["new_label"] for item in result["mapping"]},
        )
        second = self.root / "out-second.md"
        second_result = citation_audit.renumber_manuscript(output, second, "error")
        self.assertEqual(text, second.read_text(encoding="utf-8"))
        self.assertTrue(all(item["old_label"] == item["new_label"] for item in second_result["mapping"]))

    def test_dangling_citation_blocks_output(self):
        bad = self.root / "bad.md"
        bad.write_text(
            "Claim [9].\n\n## References\n\n[1] Existing entry.\n",
            encoding="utf-8",
        )
        output = self.root / "should-not-exist.md"
        with self.assertRaises(citation_audit.CitationToolError):
            citation_audit.renumber_manuscript(bad, output, "error")
        self.assertFalse(output.exists())

    def test_fullwidth_numeric_labels_and_brackets_are_preserved(self):
        source = self.root / "fullwidth.md"
        source.write_text("Second［2］ then first［1］. [2][label] is a link.\n\nReferences\n［1］ A.\n［2］ B.\n",
                          encoding="utf-8")
        output = self.root / "renumbered.md"
        citation_audit.renumber_manuscript(source, output, "error")
        result = output.read_text(encoding="utf-8")
        self.assertIn("Second［1］ then first［2］. [2][label] is a link.", result)
        self.assertIn("［1］ B.", result)
        self.assertLess(result.index("［1］ B."), result.index("［2］ A."))

    def test_pandoc_clusters_are_audited_without_treating_email_as_key(self):
        lines = ["Compare [see @smith2020, p. 6; -@doe:2022] and [mail a@b.org]."]
        observed = citation_audit.citation_keys(lines, ["line 1"])
        self.assertEqual([["smith2020", "doe:2022"]], [item["keys"] for item in observed])

    def test_approved_merge_updates_body_and_bibliography(self):
        output = self.root / "merged.md"
        report = citation_audit.renumber_manuscript(self.manuscript, output, "error", {"3": "2"})
        text = output.read_text(encoding="utf-8")
        self.assertIn("first [1]. Alpha follows [2].", text)
        self.assertIn("[1] Wang C. A BibTeX Study. 2024.", text)
        self.assertNotIn("Preprint.", text)
        self.assertEqual({"2": "1", "1": "2", "3": "1"},
                         {row["old_label"]: row["new_label"] for row in report["mapping"]})

    def test_merge_chain_rejected_before_writing(self):
        output = self.root / "unsafe.md"
        with self.assertRaises(citation_audit.CitationToolError):
            citation_audit.renumber_manuscript(self.manuscript, output, "error", {"3": "2", "2": "1"})
        self.assertFalse(output.exists())

    def test_uncited_entries_require_explicit_policy(self):
        uncited = self.root / "uncited.md"
        uncited.write_text(
            "Claim [1].\n\n## References\n\n[1] Cited.\n[2] Not cited.\n",
            encoding="utf-8",
        )
        with self.assertRaises(citation_audit.CitationToolError):
            citation_audit.renumber_manuscript(uncited, self.root / "no.md", "error")
        output = self.root / "drop.md"
        result = citation_audit.renumber_manuscript(uncited, output, "drop")
        self.assertEqual(["2"], result["dropped_uncited_labels"])
        self.assertNotIn("Not cited", output.read_text(encoding="utf-8"))

    def test_ris_and_csl_json(self):
        ris = self.root / "records.ris"
        ris.write_text(
            "TY  - JOUR\nTI  - Example title\n  with continuation\nAU  - Wang, Carol\nPY  - 2024\nDO  - 10.1000/example\nSP  - 10\nEP  - 20\nER  -\nTY  - JOUR\nTI  - Single page\nSP  - 42\nER  -\n",
            encoding="utf-8",
        )
        ris_records = citation_audit.load_library(ris)
        record = ris_records[0]
        self.assertEqual("Example title with continuation", record["title"])
        self.assertEqual("10-20", record["fields"]["pages"])
        self.assertEqual("42", ris_records[1]["fields"]["pages"])
        csl = self.root / "records.json"
        csl.write_text(
            json.dumps([{"id": "x", "title": "Other", "DOI": "10.1000/other", "issued": {"date-parts": [[2025]]}, "author": [{"family": "Li", "given": "Bo"}]}]),
            encoding="utf-8",
        )
        parsed = citation_audit.load_library(csl)[0]
        self.assertEqual("2025", parsed["year"])
        self.assertEqual("li", parsed["first_author"])

    def test_conflicting_duplicate_metadata_requires_review(self):
        conflict_library = self.root / "conflict.bib"
        conflict_library.write_text(
            """@article{journal,
 author={Carol Wang}, title={Same Work}, year={2024},
 journal={Journal Version}, doi={10.1000/same}
}
@misc{preprint,
 author={Carol Wang}, title={Same Work}, year={2023}, doi={10.1000/same}
}
@inproceedings{other,
 author={Carol Wang}, title={Same Title}, year={2024}, booktitle={Conference}
}
@article{other_journal,
 author={Carol Wang}, title={Same Title}, year={2024}, journal={Journal}
}
""",
            encoding="utf-8",
        )
        records = citation_audit.load_libraries([conflict_library])
        report = citation_audit.duplicate_analysis(records)
        self.assertEqual([], report["automatic_clusters"])
        reasons = {item["reason"] for item in report["review_candidates"]}
        self.assertIn("exact_doi_but_metadata_conflict", reasons)
        self.assertIn("exact_title_identity_but_metadata_conflict", reasons)

    def test_cluster_conflict_cannot_be_bridged_and_roots_stay_connected(self):
        bridged = self.root / "bridged.bib"
        bridged.write_text(
            """@article{r1, title={Same}, author={Wang, Carol}, year={2024}, doi={10.1000/bridge}}
@article{r2, title={Same}, author={Wang, Carol}, year={2023}, doi={10.1000/bridge}}
@article{r3, title={Same}, author={Wang, Carol}, doi={10.1000/bridge}}
""",
            encoding="utf-8",
        )
        records = citation_audit.load_libraries([bridged])
        report = citation_audit.duplicate_analysis(records)
        self.assertEqual([], report["automatic_clusters"])
        self.assertEqual(1, len(report["review_clusters"]))
        self.assertEqual(
            ["r0001", "r0002", "r0003"],
            report["review_clusters"][0]["member_record_ids"],
        )
        self.assertEqual(
            "cluster_contains_internal_conflict_or_unverified_pair",
            report["review_clusters"][0]["reason"],
        )

    def test_renumber_citation_before_parenthetical_prose(self):
        source = self.root / "parenthetical.md"
        source.write_text(
            "First [2]. Second [1]. Third [2] (explanation).\nA numeric link [2](https://example.com) stays untouched.\n\n## References\n\n[1] One.\n[2] Two.\n",
            encoding="utf-8",
        )
        output = self.root / "parenthetical-out.md"
        result = citation_audit.renumber_manuscript(source, output, "error")
        text = output.read_text(encoding="utf-8")
        self.assertIn("First [1]. Second [2]. Third [1] (explanation).", text)
        self.assertIn("[2](https://example.com)", text)
        records = citation_audit.load_libraries([self.library])
        report = citation_audit.audit_manuscript(output, records)
        self.assertEqual(3, report["summary"]["numeric_citation_instances"])

    def test_contract_checks_types_nested_fields_and_manual_constraints(self):
        case = self.root / "schema-case.json"
        result = self.root / "schema-result.json"
        contract = {
            "type": "object",
            "properties": {
                "status": {"type": "string", "enum": ["complete", "partial"]},
                "sources": {
                    "type": "array",
                    "items": {
                        "type": "object", "required": ["id"],
                        "properties": {"id": {"type": "string"}},
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["status", "sources"],
        }
        case.write_text(json.dumps({"case_id": "schema-case", "output_contract": contract}), encoding="utf-8")
        result.write_text(json.dumps({"case_id": "schema-case", "status": "partial", "sources": "not-an-array"}), encoding="utf-8")
        report = citation_audit.check_contract(case, result, self.root)
        self.assertIn("field_type_mismatch", {item["code"] for item in report["errors"]})
        result.write_text(json.dumps({"case_id": "schema-case", "status": "partial", "sources": [{}]}), encoding="utf-8")
        report = citation_audit.check_contract(case, result, self.root)
        self.assertIn("nested_required_fields_missing", {item["code"] for item in report["errors"]})
        result.write_text(json.dumps({"case_id": "schema-case", "status": "partial", "sources": [{"id": "x", "extra": 1}]}), encoding="utf-8")
        report = citation_audit.check_contract(case, result, self.root)
        self.assertIn("additional_fields_not_allowed", {item["code"] for item in report["errors"]})
        contract["properties"]["status"]["pattern"] = "^(complete|partial)$"
        case.write_text(json.dumps({"case_id": "schema-case", "output_contract": contract}), encoding="utf-8")
        result.write_text(json.dumps({"case_id": "schema-case", "status": "partial", "sources": [{"id": "x"}]}), encoding="utf-8")
        report = citation_audit.check_contract(case, result, self.root)
        self.assertEqual("manual_review_required", report["status"])
        self.assertEqual([], report["errors"])
        self.assertEqual("unsupported_schema_keyword", report["manual_checks"][0]["code"])

    def test_contract_check_fields_case_and_artifacts(self):
        case = self.root / "case.json"
        result = self.root / "result.json"
        output = self.root / "output"
        output.mkdir()
        (output / "manuscript.md").write_text("synthetic\n", encoding="utf-8")
        case.write_text(json.dumps({
            "case_id": "synthetic-case",
            "output_contract": {"fields": ["manuscript_path", "status", "sources", "uncertainties", "change_records"]},
        }), encoding="utf-8")
        result.write_text(json.dumps({
            "case_id": "synthetic-case", "manuscript_path": "manuscript.md", "status": "partial",
            "sources": [], "uncertainties": [{"item": "synthetic"}], "change_records": [],
        }), encoding="utf-8")
        report = citation_audit.check_contract(case, result, output)
        self.assertEqual("passed", report["status"])
        result.write_text(json.dumps({"case_id": "wrong", "status": "in_progress"}), encoding="utf-8")
        failed = citation_audit.check_contract(case, result, output)
        codes = {item["code"] for item in failed["errors"]}
        self.assertIn("case_id_mismatch", codes)
        self.assertIn("required_fields_missing", codes)
        self.assertIn("status_still_in_progress", codes)

    def test_malformed_bibtex_fails(self):
        malformed = self.root / "bad.bib"
        malformed.write_text("@article{x, title={ok}, bad-field}\n", encoding="utf-8")
        with self.assertRaises(citation_audit.CitationToolError):
            citation_audit.load_library(malformed)

    def contract_fixture(self, contract, result):
        case_path = self.root / "case.json"
        result_path = self.root / "result.json"
        case_path.write_text(json.dumps({"case_id": "demo", "output_contract": contract}), encoding="utf-8")
        result_path.write_text(json.dumps({"case_id": "demo", **result}), encoding="utf-8")
        return citation_audit.check_contract(case_path, result_path, self.root)

    def test_optional_schema_field(self):
        report = self.contract_fixture({"properties": {"note": {"type": "string"}}}, {})
        self.assertEqual([], report["errors"])

    def test_harness_retains_declared_optional_fields(self):
        self.contract_fixture({"properties": {"note": {"type": ["string", "null"]}}}, {})
        report = citation_audit.check_contract(self.root / "case.json", self.root / "result.json", self.root, True)
        self.assertIn("required_fields_missing", {item["code"] for item in report["errors"]})

    def test_descriptor_type_and_optional(self):
        contract = {"fields": [{"name": "answer", "type": "string"}, {"name": "note", "type": "string", "required": False}]}
        self.assertEqual([], self.contract_fixture(contract, {"answer": "ok"})["errors"])
        self.assertIn("field_type_mismatch", {x["code"] for x in self.contract_fixture(contract, {"answer": 4})["errors"]})

    def test_root_additional_properties(self):
        report = self.contract_fixture({"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"], "additionalProperties": False}, {"answer": "ok", "extra": 1})
        self.assertIn("additional_fields_not_allowed", {x["code"] for x in report["errors"]})

    def test_false_schema_field(self):
        report = self.contract_fixture({"properties": {"forbidden": False}}, {"forbidden": "bad"})
        self.assertIn("false_schema", {x["code"] for x in report["errors"]})

    def test_wrapped_contract(self):
        report = self.contract_fixture({"schema": {"properties": {"answer": {"type": "string"}}, "required": ["answer"]}}, {"answer": "ok"})
        self.assertEqual([], report["errors"])

    def test_enum_distinguishes_bool_from_number(self):
        report = self.contract_fixture({"properties": {"answer": {"enum": [1]}}}, {"answer": True})
        self.assertIn("enum_mismatch", {x["code"] for x in report["errors"]})

    def test_strict_json_rejects_duplicate_and_nonfinite(self):
        for text in ('{"x":1,"x":2}', '{"x":NaN}', '{"x":1e9999}'):
            with self.assertRaises(citation_audit.CitationToolError):
                citation_audit.strict_json(text)

    def test_cli_output_cannot_alias_manuscript(self):
        import contextlib
        import io
        before = self.manuscript.read_bytes()
        with contextlib.redirect_stderr(io.StringIO()):
            code = citation_audit.main(["renumber", "--manuscript", str(self.manuscript), "--output", str(self.root/"out.md"), "--mapping", str(self.manuscript), "--force"])
        self.assertEqual(2, code)
        self.assertEqual(before, self.manuscript.read_bytes())

    def test_init_creates_snapshot_and_early_result(self):
        import contextlib, io
        case_path = self.root / "case.json"
        case_path.write_text(json.dumps({
            "case_id": "cit-init-01",
            "output_contract": {
                "type": "object",
                "properties": {"status": {"type": "string"}, "manuscript": {"type": ["string", "null"]}},
                "required": ["status", "manuscript"],
            },
        }), encoding="utf-8")
        work_dir = self.root / "work"
        out_dir = self.root / "out"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = citation_audit.main(["init", "--case", str(case_path), "--input-root", str(self.root), "--work-dir", str(work_dir), "--output-dir", str(out_dir)])
        self.assertEqual(0, code)
        summary = json.loads(buf.getvalue())
        self.assertEqual(summary["case_id"], "cit-init-01")
        self.assertEqual(summary["result_checkpoint"], "created_partial")
        self.assertGreaterEqual(summary["manuscript_count"], 1)
        self.assertTrue((work_dir / "input_snapshot.json").is_file())
        early = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(early["case_id"], "cit-init-01")
        self.assertEqual(early["status"], "in_progress")


if __name__ == "__main__":
    unittest.main()
