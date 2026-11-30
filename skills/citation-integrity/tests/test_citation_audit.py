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
    def test_full_author_and_pages_prevent_false_merge(self):
        self.library.write_text(
            "@article{a,title={Annual report},author={Wang, Alice},year={2020},pages={1-4}}\n"
            "@article{b,title={Annual report},author={Wang, Bob},year={2020},pages={80-85}}",
            encoding="utf-8")
        report = citation_audit.duplicate_analysis(citation_audit.load_libraries([self.library]))
        self.assertEqual([], report["automatic_clusters"])
        self.assertIn("first_author_name", report["review_candidates"][0]["conflicts"])
        self.assertIn("pages", report["review_candidates"][0]["conflicts"])

    def test_source_identity_survives_library_reordering(self):
        extra = self.root / "extra.bib"
        extra.write_text("@misc{other,title={Other},year={2025}}", encoding="utf-8")
        first = citation_audit.load_libraries([self.library, extra])
        second = citation_audit.load_libraries([extra, self.library])
        self.assertEqual({r["key"]: r["source_id"] for r in first},
                         {r["key"]: r["source_id"] for r in second})

    def test_unresolved_macro_retains_other_records(self):
        self.library.write_text(
            "@article{a,title=unknown,year={2020}}\n@article{b,title={Known},year={2021}}",
            encoding="utf-8")
        records = citation_audit.load_libraries([self.library])
        self.assertEqual(2, len(records))
        self.assertEqual("", records[0]["title"])
        self.assertEqual({"title": "unknown"}, records[0]["unresolved_fields"])
        self.assertEqual("Known", records[1]["title"])

    def test_tex_comment_does_not_open_environment(self):
        lines = [r"% \begin{verbatim}", r"\cite{real}", r"\setcitestyle{numbers}"]
        rows = citation_audit.citation_keys(lines, ["a", "b", "c"], tex_mode=True)
        self.assertEqual([["real"]], [row["keys"] for row in rows])

    def test_code_html_opener_does_not_hide_prose(self):
        lines = ["Code \x60<!--\x60 and [2].", "Next [1]."]
        rows = citation_audit.numeric_citations(lines, ["a", "b"])
        self.assertEqual([["2"], ["1"]], [row["labels"] for row in rows])

    def test_unrelated_numeric_entry_is_reported(self):
        self.manuscript.write_text("A claim [1].\n\n## References\n\n[1] Chen. Unrelated work. 2025.\n",
                                   encoding="utf-8")
        records = citation_audit.load_libraries([self.library])
        report = citation_audit.audit_manuscript(self.manuscript, records)
        self.assertEqual("unmatched", report["reference_library_matches"][0]["status"])
        self.assertIn("reference_library_identity_unresolved", {r["code"] for r in report["issues"]})
        self.assertEqual(1, len(report["evidence_coverage"]["missing"]))
        row = dict(manuscript_locator=report["numeric_citations"][0]["locator"], new_label="1",
                   source_id=records[0]["source_id"], claim_text="A claim", source_locator="source.pdf page 2",
                   rationale="Only metadata was available", evidence_level="metadata_only", claim_support="supported")
        report = citation_audit.audit_manuscript(self.manuscript, records, [row])
        self.assertEqual(1, len(report["evidence_coverage"]["invalid"]))
        row.update(claim_support="indeterminate")
        report = citation_audit.audit_manuscript(self.manuscript, records, [row])
        self.assertEqual([], report["evidence_coverage"]["invalid"])
        self.assertEqual([], report["evidence_coverage"]["missing"])

    def test_missing_scalar_array_and_empty_artifacts(self):
        for field, value, expected in (
            ("main_artifact", "missing.docx", "artifact_missing"),
            ("artifacts", ["missing.docx"], "artifact_missing"),
            ("artifacts", [], "completed_artifact_fields_null"),
        ):
            report = self.contract_fixture({"fields": [field, "status"]}, {field: value, "status": "completed"})
            self.assertIn(expected, {item["code"] for item in report["errors"]})

    def test_scalar_artifact_report_collision(self):
        import contextlib
        import io
        case, result, manuscript = self.root / "case.json", self.root / "result.json", self.root / "main.md"
        manuscript.write_text("Original", encoding="utf-8")
        case.write_text(json.dumps({"case_id": "demo", "output_contract": ["main_artifact", "status"]}), encoding="utf-8")
        result.write_text(json.dumps({"case_id": "demo", "status": "completed", "main_artifact": "main.md"}), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            code = citation_audit.main(["contract-check", "--case", str(case), "--result", str(result),
                "--output-root", str(self.root), "--report", str(manuscript), "--force"])
        self.assertEqual(2, code)
        self.assertEqual("Original", manuscript.read_text(encoding="utf-8"))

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
        output = self.root / "output"
        output.mkdir()
        result = output / "result.json"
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

    def test_parenthesized_bibtex_entry_ignores_parentheses_in_braces(self):
        library = self.root / "parenthesized.bib"
        library.write_text(
            "@article(parenthetical,\n"
            " author={Carol Wang}, title={Study (Part I)}, year={2024},\n"
            " journal={Synthetic Journal}\n)\n",
            encoding="utf-8",
        )
        record = citation_audit.load_library(library)[0]
        self.assertEqual("Study (Part I)", record["title"])
        self.assertEqual("2024", record["year"])

    def test_duplicate_bibtex_field_is_rejected(self):
        library = self.root / "duplicate-field.bib"
        library.write_text("@article{x, title={First}, title={Second}}\n", encoding="utf-8")
        with self.assertRaises(citation_audit.CitationToolError):
            citation_audit.load_library(library)

    def test_unresolved_bibtex_identity_macro_is_not_guessed(self):
        macro = self.root / "macro.bib"
        macro.write_text("@string{worktitle={A Real Title}}\n@article{x, title=worktitle, year={2024}}\n", encoding="utf-8")
        self.assertEqual("A Real Title", citation_audit.load_library(macro)[0]["title"])
        concatenated = self.root / "concatenated.bib"
        concatenated.write_text('@article{x, title="A " # "Title", year={2024}}\n', encoding="utf-8")
        self.assertEqual("A Title", citation_audit.load_library(concatenated)[0]["title"])

    def test_csl_json_uses_strict_duplicate_key_parsing(self):
        library = self.root / "duplicate.json"
        library.write_text('[{"id":"x","title":"First","title":"Second"}]', encoding="utf-8")
        with self.assertRaises(citation_audit.CitationToolError):
            citation_audit.load_library(library)

    def test_connected_cluster_requires_every_pair_to_be_verified(self):
        library = self.root / "unverified-bridge.bib"
        title_a = "a" * 100
        title_b = "a" * 91 + "b" * 9
        library.write_text(
            f"@article{{r1, title={{{title_a}}}, author={{Wang, Carol}}, year={{2024}}, journal={{J}}, doi={{10.1000/bridge}}}}\n"
            f"@article{{r2, title={{{title_b}}}, author={{Wang, Carol}}, year={{2024}}, journal={{J}}, doi={{10.1000/bridge}}}}\n"
            f"@article{{r3, title={{{title_b}}}, author={{Wang, Carol}}, year={{2024}}, journal={{J}}}}\n",
            encoding="utf-8",
        )
        report = citation_audit.duplicate_analysis(citation_audit.load_libraries([library]))
        self.assertEqual([], report["automatic_clusters"])
        self.assertEqual(1, len(report["review_clusters"]))
        reasons = {
            pair["reason"]
            for pair in report["review_clusters"][0]["internal_review_pairs"]
        }
        self.assertIn("cluster_pair_not_independently_verified", reasons)

    def test_renumber_preserves_literal_code_comments_and_link_definitions(self):
        source = self.root / "literals.md"
        source.write_text(
            "Second [2], then first [1].\n"
            "Multi-backtick code ``[2]`` and <!-- comment [2] --> stay.\n"
            "[2]: https://example.com\n\n"
            "## References\n\n[1] One.\n[2] Two.\n",
            encoding="utf-8",
        )
        output = self.root / "literals-out.md"
        citation_audit.renumber_manuscript(source, output, "error")
        text = output.read_text(encoding="utf-8")
        self.assertIn("Second [1], then first [2].", text)
        self.assertIn("``[2]``", text)
        self.assertIn("<!-- comment [2] -->", text)
        self.assertIn("[2]: https://example.com", text)

    def test_tex_masks_and_biblatex_commands(self):
        lines = [
            r"\parencite{alpha} and \Textcite{beta}; \cite{gamma}.",
            r"% \cite{comment_only}",
            r"\begin{verbatim}",
            r"\cite{verbatim_only} and [9]",
            r"\end{verbatim}",
        ]
        keyed = citation_audit.citation_keys(lines, [f"line {i}" for i in range(1, 6)], tex_mode=True)
        self.assertEqual(
            [["alpha"], ["beta"], ["gamma"]],
            [item["keys"] for item in keyed],
        )
        numeric = citation_audit.numeric_citations(lines, [f"line {i}" for i in range(1, 6)], tex_mode=True)
        self.assertEqual([], numeric)

    def test_multiple_reference_sections_block_automatic_renumbering(self):
        source = self.root / "multiple-lists.md"
        source.write_text(
            "Claim [1].\n\n## References\n[1] Main.\n\n## References\n[1] Appendix.\n",
            encoding="utf-8",
        )
        output = self.root / "multiple-lists-out.md"
        with self.assertRaises(citation_audit.CitationToolError):
            citation_audit.renumber_manuscript(source, output, "error")
        self.assertFalse(output.exists())

    def test_bare_numeric_reference_marker_style_is_preserved(self):
        source = self.root / "numeric-markers.md"
        source.write_text(
            "Second [2], then first [1].\n\nReferences\n1. One.\n2) Two.\n",
            encoding="utf-8",
        )
        output = self.root / "numeric-markers-out.md"
        citation_audit.renumber_manuscript(source, output, "error")
        text = output.read_text(encoding="utf-8")
        self.assertIn("1) Two.", text)
        self.assertIn("2. One.", text)
        self.assertNotIn("[1] Two.", text)

    def test_tuple_items_and_invalid_schema_require_manual_review(self):
        tuple_report = self.contract_fixture(
            {"properties": {"answer": {"type": "array", "items": [{"type": "string"}]}}},
            {"answer": ["ok"]},
        )
        self.assertEqual("manual_review_required", tuple_report["status"])
        self.assertIn("unsupported_items_schema", {item["code"] for item in tuple_report["manual_checks"]})
        invalid_report = self.contract_fixture({"properties": {"answer": 42}}, {"answer": "ok"})
        self.assertEqual("manual_review_required", invalid_report["status"])
        invalid_top = self.contract_fixture(42, {})
        self.assertEqual("manual_review_required", invalid_top["status"])
        self.assertIn(
            "unsupported_or_invalid_output_contract",
            {item["code"] for item in invalid_top["manual_checks"]},
        )

    def test_empty_and_zero_byte_artifacts_are_rejected(self):
        empty_path = self.contract_fixture(
            {"properties": {"manuscript_path": {"type": "string"}}, "required": ["manuscript_path"]},
            {"manuscript_path": ""},
        )
        self.assertIn("artifact_path_empty", {item["code"] for item in empty_path["errors"]})
        (self.root / "empty.md").write_text("", encoding="utf-8")
        empty_file = self.contract_fixture(
            {"properties": {"manuscript_path": {"type": "string"}}, "required": ["manuscript_path"]},
            {"manuscript_path": "empty.md"},
        )
        self.assertIn("artifact_empty", {item["code"] for item in empty_file["errors"]})

    def test_result_must_be_inside_output_and_complete_artifact_cannot_be_null(self):
        case = self.root / "case.json"
        result = self.root / "result.json"
        output = self.root / "output"
        output.mkdir()
        case.write_text(json.dumps({"case_id": "demo", "output_contract": {"fields": ["status"]}}), encoding="utf-8")
        result.write_text(json.dumps({"case_id": "demo", "status": "partial"}), encoding="utf-8")
        outside = citation_audit.check_contract(case, result, output)
        self.assertIn("result_outside_output", {item["code"] for item in outside["errors"]})
        null_artifact = self.contract_fixture(
            {"properties": {"compiled_pdf": {"type": ["string", "null"]}, "status": {"type": "string"}},
             "required": ["compiled_pdf", "status"]},
            {"compiled_pdf": None, "status": "complete"},
        )
        self.assertIn("completed_artifact_fields_null", {item["code"] for item in null_artifact["errors"]})

    def test_shorthand_business_fields_named_title_and_type_survive(self):
        report = self.contract_fixture(
            {"title": "string", "type": "string"},
            {"title": "Synthetic paper", "type": "publication"},
        )
        self.assertEqual([], report["errors"])
        required_report = self.contract_fixture(
            {"title": "string", "type": "string", "required": ["title", "type"]},
            {"title": "Synthetic paper", "type": "publication"},
        )
        self.assertEqual([], required_report["errors"])

    def test_json_schema_integer_accepts_zero_fraction_float(self):
        report = self.contract_fixture(
            {"properties": {"answer": {"type": "integer"}}, "required": ["answer"]},
            {"answer": 1.0},
        )
        self.assertEqual([], report["errors"])

    def test_nocite_wildcard_is_not_a_missing_library_key(self):
        manuscript = self.root / "nocite.tex"
        manuscript.write_text(r"\nocite{*}" + "\n", encoding="utf-8")
        records = citation_audit.load_libraries([self.library])
        report = citation_audit.audit_manuscript(manuscript, records)
        self.assertNotIn("missing_bibliography_keys", {item["code"] for item in report["issues"]})
        self.assertEqual(1, report["summary"]["nocite_all_instances"])

    def test_reference_heading_inside_fence_is_ignored(self):
        source = self.root / "fake-heading.md"
        source.write_text(
            "```markdown\n## References\n[9] Fake.\n```\n"
            "Real citation [1].\n\n## References\n\n[1] Real.\n",
            encoding="utf-8",
        )
        report = citation_audit.audit_manuscript(source, [])
        self.assertEqual(1, report["summary"]["reference_entries"])
        self.assertNotIn("dangling_numeric_citations", {item["code"] for item in report["issues"]})
        output = self.root / "fake-heading-out.md"
        citation_audit.renumber_manuscript(source, output, "error")
        self.assertIn("[9] Fake.", output.read_text(encoding="utf-8"))

    def test_contract_report_cannot_overwrite_declared_artifact(self):
        import contextlib
        import io
        output = self.root / "output"
        output.mkdir()
        manuscript = output / "manuscript.md"
        manuscript.write_text("original manuscript\n", encoding="utf-8")
        case = output / "case.json"
        result = output / "result.json"
        case.write_text(json.dumps({
            "case_id": "demo", "output_contract": {"fields": ["manuscript_path", "status"]},
        }), encoding="utf-8")
        result.write_text(json.dumps({
            "case_id": "demo", "manuscript_path": "manuscript.md", "status": "partial",
        }), encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            code = citation_audit.main([
                "contract-check", "--case", str(case), "--result", str(result),
                "--output-root", str(output), "--report", str(manuscript), "--force",
            ])
        self.assertEqual(2, code)
        self.assertEqual("original manuscript\n", manuscript.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
