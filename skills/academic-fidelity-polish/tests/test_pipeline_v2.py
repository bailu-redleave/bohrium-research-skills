"""Comprehensive offline test suite for academic-fidelity-polish v2.0 pipeline."""

from __future__ import annotations

import json
import subprocess
import sys
sys.dont_write_bytecode = True
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREPARE = ROOT / "scripts" / "prepare_manuscript.py"
APPLY = ROOT / "scripts" / "apply_edits.py"
AUDIT = ROOT / "scripts" / "fidelity_audit.py"
EXTRACT = ROOT / "scripts" / "text_extract.py"
EVAL = ROOT / "scripts" / "eval_metrics.py"


def run_cli(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(script), *map(str, args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def make_synthetic_docx(path: Path) -> None:
    """Create a minimal valid .docx archive using stdlib zipfile only."""
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Results</w:t></w:r></w:p>'
        "<w:p><w:r><w:t>The samples suggests a latency ≤ 8 ms.</w:t></w:r></w:p>"
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Group</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Mean</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>5.2 mg/kg</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
        "</w:body></w:document>"
    )
    fn_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:footnote w:id="1"><w:p><w:r><w:t>Synthetic footnote note.</w:t></w:r></w:p></w:footnote>'
        "</w:footnotes>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)
        zf.writestr("word/footnotes.xml", fn_xml)


class TextExtractAndPrepareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_docx_pure_stdlib_extraction_and_prepare(self):
        docx = self.root / "manuscript.docx"
        make_synthetic_docx(docx)
        out_dir = self.root / "work"
        res = run_cli(PREPARE, "--input", str(docx), "--out-dir", str(out_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        src = (out_dir / "source.txt").read_text(encoding="utf-8")
        self.assertIn("# Results", src)
        self.assertIn("5.2 mg/kg", src)
        self.assertIn("Synthetic footnote note.", src)

    def test_corrupted_docx_fails_cleanly(self):
        bad = self.root / "broken.docx"
        bad.write_bytes(b"not a zip file")
        res = run_cli(EXTRACT, "--input", str(bad), "--out", str(self.root / "out.txt"))
        self.assertEqual(res.returncode, 2)

    def test_invalid_utf8_fails_strictly(self):
        bad = self.root / "bad_utf8.md"
        bad.write_bytes(b"Valid prefix \xff\xfe bad bytes\n")
        res = run_cli(PREPARE, "--input", str(bad), "--out-dir", str(self.root / "work"))
        self.assertEqual(res.returncode, 2)
        self.assertIn("UTF-8", res.stderr)

    def test_mojibake_and_replacement_char_flagged(self):
        f = self.root / "mojibake.md"
        f.write_text("Normal sentence. Broken \ufffd char here.\n", encoding="utf-8")
        out_dir = self.root / "work"
        res = run_cli(PREPARE, "--input", str(f), "--out-dir", str(out_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        diag = json.loads((out_dir / "diagnostics.json").read_text(encoding="utf-8"))
        self.assertFalse(diag["inputs"]["healthy"])

    def test_lossless_markdown_and_abbreviation_splitter(self):
        md = self.root / "paper.md"
        md.write_text(
            "---\ntitle: Demo\n---\n\n## Introduction\n\n"
            "As shown in Fig. 1, Dr. J. K. Smith et al. (2020) reported p < 0.05 (e.g., 3.14 mg/kg). "
            "Second sentence follows cleanly.\n\n"
            "```python\nx = 1.5\n```\n\n$$\ny = mx + b\n$$\n\n"
            "| Metric | Value |\n| --- | --- |\n| AUC | 0.92 |\n",
            encoding="utf-8",
        )
        out_dir = self.root / "work"
        res = run_cli(PREPARE, "--input", str(md), "--out-dir", str(out_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        units = [json.loads(ln) for ln in (out_dir / "units.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
        # Verify sentence with Fig. 1 / Dr. J. K. / et al. / e.g. / 3.14 was NOT split prematurely
        sent_texts = [u["source"] for u in units if u["unit_type"] == "sentence"]
        self.assertEqual(len(sent_texts), 2, sent_texts)
        self.assertIn("Dr. J. K. Smith et al. (2020)", sent_texts[0])
        self.assertEqual(sent_texts[1], "Second sentence follows cleanly.")
        # Verify protected blocks
        types_protected = {(u["unit_type"], u["protected"]) for u in units}
        self.assertIn(("metadata", True), types_protected)
        self.assertIn(("code_block", True), types_protected)
        self.assertIn(("math_block", True), types_protected)
        self.assertIn(("table_separator", True), types_protected)

    def test_latex_segmentation_protects_equations_and_preamble(self):
        tex = self.root / "paper.tex"
        tex.write_text(
            "\\documentclass{article}\n"
            "% comment line\n"
            "\\section{Methods}\n"
            "We evaluated the model \\citep[Sec. 2]{smith2020}. Latency was 5 ms.\n"
            "\\begin{equation}\nE = mc^2\n\\end{equation}\n",
            encoding="utf-8",
        )
        out_dir = self.root / "work"
        res = run_cli(PREPARE, "--input", str(tex), "--out-dir", str(out_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        units = [json.loads(ln) for ln in (out_dir / "units.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
        self.assertTrue(any(u["unit_type"] == "math_block" and u["protected"] for u in units))
        self.assertTrue(any(u["unit_type"] == "heading" and u["section"] == "Methods" for u in units))

    def test_preedit_diagnostic_radar_detects_cross_chapter_drift_and_gaps(self):
        md = self.root / "drift.md"
        md.write_text(
            "## Introduction\n\n"
            "We analyse machine-learning models using ABC before defining it. See Fig. 1 and 5mg dose (n = 30) [1, 9].\n\n"
            "## Methods\n\n"
            "We analyze machine learning models with Alpha Beta Core (ABC). See Figure 2 and 5 mg dose (n = 42). "
            "Exact threshold is TBD.\n\n"
            "## References\n\n"
            "[1] Smith et al. 2020.\n",
            encoding="utf-8",
        )
        out_dir = self.root / "work"
        res = run_cli(PREPARE, "--input", str(md), "--out-dir", str(out_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        diag = json.loads((out_dir / "diagnostics.json").read_text(encoding="utf-8"))
        cr = diag["consistency_radar"]
        self.assertTrue(cr["uk_us_spelling_mix"]["detected"])
        self.assertTrue(any(d["hyphenated"] == "machine-learning" for d in cr["hyphenation_drift"]))
        self.assertTrue(bool(cr["crossref_style_mix"]))
        self.assertTrue(cr["unit_spacing_mix"]["detected"])
        self.assertEqual(cr["abbreviations"]["abbreviations"]["ABC"]["status"], "used_before_defined")
        self.assertEqual(diag["source_gap_radar"]["dangling_numeric_citations"], [9])
        self.assertEqual(len(diag["source_gap_radar"]["placeholders"]), 1)
        self.assertIn("30", diag["source_gap_radar"]["multiple_sample_sizes_notice"])

    def test_mixed_cjk_en_ja_detection(self):
        out_dir = self.root / "work"
        res = run_cli(PREPARE, "--input", str(ROOT / "examples/demo_adversarial_edge_cases.md"), "--out-dir", str(out_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        diag = json.loads((out_dir / "diagnostics.json").read_text(encoding="utf-8"))
        self.assertTrue(diag["unit_summary"]["mixed_cjk_ja_detected"])
        self.assertEqual(len(diag["source_gap_radar"]["placeholders"]), 1)

    def test_sections_scope_filter(self):
        md = self.root / "multi.md"
        md.write_text("## Abstract\n\nAbstract sentence.\n\n## Methods\n\nMethod sentence.\n", encoding="utf-8")
        out_dir = self.root / "work"
        res = run_cli(PREPARE, "--input", str(md), "--sections", "Methods", "--out-dir", str(out_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        units = [json.loads(ln) for ln in (out_dir / "units.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
        by_text = {u["source"]: u for u in units}
        self.assertFalse(by_text["Abstract sentence."]["in_scope"])
        self.assertTrue(by_text["Method sentence."]["in_scope"])


class ApplyEditsAndMergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_compact_patch_and_protected_guard(self):
        md = self.root / "doc.md"
        md.write_text("## Title\n\nThe results suggests a gain of 5%.\n\n```python\nx = 1\n```\n", encoding="utf-8")
        w = self.root / "work"
        self.assertEqual(run_cli(PREPARE, "--input", str(md), "--out-dir", str(w)).returncode, 0)

        # Attempt to modify protected code block S003 must fail
        bad_patch = self.root / "bad.jsonl"
        bad_patch.write_text(
            json.dumps({"id": "S003", "polished": "```python\nx = 2\n```", "categories": ["formatting"], "reason": "bad edit", "uncertainty": ""}) + "\n",
            encoding="utf-8",
        )
        r_bad = run_cli(APPLY, "--source", str(w / "source.txt"), "--units", str(w / "units.jsonl"),
                        "--patches", str(bad_patch), "--edits-out", str(w / "e.jsonl"), "--target-out", str(w / "p.md"))
        self.assertEqual(r_bad.returncode, 2)

        # Valid compact patch modifying only S002
        good_patch = self.root / "good.jsonl"
        good_patch.write_text(
            json.dumps({"id": "S002", "polished": "The results suggest a gain of 5%.", "categories": ["grammar"], "reason": "Fix subject-verb agreement.", "uncertainty": ""}) + "\n",
            encoding="utf-8",
        )
        r_ok = run_cli(APPLY, "--source", str(w / "source.txt"), "--units", str(w / "units.jsonl"),
                       "--patches", str(good_patch), "--edits-out", str(w / "change-log.jsonl"),
                       "--target-out", str(w / "polished.md"), "--overwrite")
        self.assertEqual(r_ok.returncode, 0, r_ok.stderr)

        r_aud = run_cli(AUDIT, "--source", str(w / "source.txt"), "--target", str(w / "polished.md"),
                        "--edits", str(w / "change-log.jsonl"), "--report", str(w / "audit.json"),
                        "--render-report", str(w / "change-report.md"), "--require-full-coverage", "--strict-warnings")
        self.assertEqual(r_aud.returncode, 0, r_aud.stdout + r_aud.stderr)
        self.assertIn("逐句修改对照表", (w / "change-report.md").read_text(encoding="utf-8"))

    def test_contiguous_sentence_merge_passes_full_audit(self):
        md = self.root / "merge.md"
        md.write_text("First clause has 5 mg. Second clause has 10 mL.\n", encoding="utf-8")
        w = self.root / "work"
        self.assertEqual(run_cli(PREPARE, "--input", str(md), "--out-dir", str(w)).returncode, 0)
        patch = self.root / "merge_patch.jsonl"
        patch.write_text(
            json.dumps({
                "id": "S001",
                "merge_with": ["S002"],
                "polished": "First clause has 5 mg, and second clause has 10 mL.",
                "categories": ["cohesion"],
                "reason": "Merge choppy adjacent clauses S001 and S002 while keeping 5 mg and 10 mL.",
                "uncertainty": "",
            }) + "\n",
            encoding="utf-8",
        )
        r_apply = run_cli(APPLY, "--source", str(w / "source.txt"), "--units", str(w / "units.jsonl"),
                          "--patches", str(patch), "--edits-out", str(w / "edits.jsonl"),
                          "--target-out", str(w / "polished.md"), "--overwrite")
        self.assertEqual(r_apply.returncode, 0, r_apply.stderr)
        r_aud = run_cli(AUDIT, "--source", str(w / "source.txt"), "--target", str(w / "polished.md"),
                        "--edits", str(w / "edits.jsonl"), "--report", str(w / "audit.json"),
                        "--require-full-coverage", "--strict-warnings")
        self.assertEqual(r_aud.returncode, 0, r_aud.stdout + r_aud.stderr)


class UpgradedFidelityAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _audit_pair(self, src_lines, dst_lines, extra=(), expected=0, strict=True):
        s_p = self.root / "s.md"
        t_p = self.root / "t.md"
        e_p = self.root / "e.jsonl"
        r_p = self.root / "r.json"
        s_p.write_text("\n".join(src_lines) + "\n", encoding="utf-8")
        t_p.write_text("\n".join(dst_lines) + "\n", encoding="utf-8")
        recs = [
            {
                "id": f"S{i}", "source_ref": f"s.md / S{i}", "source": s, "polished": d,
                "action": "keep" if s == d else "edit",
                "categories": ["none"] if s == d else ["grammar"],
                "reason": "" if s == d else "Test edit.",
                "uncertainty": "",
            }
            for i, (s, d) in enumerate(zip(src_lines, dst_lines), 1)
        ]
        e_p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
        args = ["--source", str(s_p), "--target", str(t_p), "--edits", str(e_p), "--report", str(r_p), "--require-full-coverage"]
        if strict:
            args.append("--strict-warnings")
        args.extend(extra)
        res = run_cli(AUDIT, *args)
        self.assertEqual(res.returncode, expected, res.stdout + res.stderr)
        return json.loads(r_p.read_text(encoding="utf-8"))

    def test_html_sup_tag_does_not_false_trigger_numeric_bounds(self):
        rep = self._audit_pair(
            ["Temperature was 25 °C<sup>1</sup> with p < 0.05."],
            ["The temperature was 25 °C<sup>1</sup> with p < 0.05."],
            expected=0,
        )
        self.assertTrue(rep["checks"]["numeric_bounds"]["pass"])

    def test_sig_fig_loss_is_rejected_while_comma_norm_passes(self):
        self._audit_pair(["Value was 1.50 mg."], ["Value was 1.5 mg."], expected=1)
        rep = self._audit_pair(["Sample count was 10000."], ["Sample count was 10,000."], expected=0)
        self.assertTrue(bool(rep["checks"]["numbers"]["formatting_only_comma_changes"]))

    def test_chemical_subscript_normalization_allowed_but_change_rejected(self):
        self._audit_pair(["Ambient CO2 rose."], ["Ambient CO₂ rose."], expected=0)
        rep = self._audit_pair(["Ambient CO2 rose."], ["Ambient CO3 rose."], expected=1)
        self.assertFalse(rep["checks"]["sci_tokens"]["pass"])

    def test_crossref_surface_normalization_vs_panel_error(self):
        rep_ok = self._audit_pair(["See Figure 2a for trends."], ["See Fig. 2a for trends."], expected=0)
        self.assertTrue(rep_ok["checks"]["crossrefs"]["pass"])
        self._audit_pair(["See Figure 2a for trends."], ["See Fig. 2a for trends."], extra=("--strict-crossref-surface",), expected=1)
        self._audit_pair(["See Figure 2a for trends."], ["See Fig. 2b for trends."], expected=1)

    def test_chinese_idioms_no_false_positive_warnings(self):
        # 近年来 (should not match bound_approx 近), 不仅 (should not match negation/scope), 组成部分 (not scope_limiter)
        self._audit_pair(
            ["近年来，该方法不仅是核心组成部分，而且保持 2 mg 精度。"],
            ["近期，该方法不仅是核心组成部分，且保持 2 mg 精度。"],
            expected=0,
        )

    def test_termbase_declared_abbr_in_aliases_no_false_positive(self):
        tb = self.root / "tb.json"
        tb.write_text(json.dumps({
            "terms": [{
                "canonical": "machine learning",
                "aliases": ["ML", "machine-learning"],
                "full_form": "machine learning",
                "abbreviation": "ML",
            }]
        }), encoding="utf-8")
        rep = self._audit_pair(
            ["We used machine learning (ML). ML performed well."],
            ["We applied machine learning (ML). ML performed well."],
            extra=("--termbase", str(tb)),
            expected=0,
        )
        self.assertEqual(rep["termbase"]["terms"][0]["abbreviation_first_use"], "pass")

    def test_chinese_english_abbreviation_first_use_and_bilingual_translate_mode(self):
        tb = ROOT / "examples/demo_zh_grant_termbase.json"
        # Chinese-English definition format passes
        self._audit_pair(
            ["本项目拟采用机器学模型（machine learning, ML）分析图 2a。"],
            ["本项目拟采用机器学习模型（machine learning, ML）分析图 2a。"],
            extra=("--termbase", str(tb)),
            expected=0,
        )
        # Bilingual ZH->EN translation mode passes with unified units, crossrefs, epistemic tiers, and bilingual terms
        self._audit_pair(
            ["前期在 2 小时观测窗口内的数据初步表明，图 2a 中机器学习模型（machine learning, ML）与响应延迟降低（≤ 8 ms）相关。"],
            ["Preliminary data over a 2 h observation window suggest that the machine learning (ML) model in Fig. 2a is associated with reduced response latency (≤ 8 ms)."],
            extra=("--termbase", str(tb), "--mode", "translate"),
            expected=0,
        )
        # Bilingual epistemic upgrade (初步表明 -> demonstrated) MUST still be flagged!
        self._audit_pair(
            ["前期数据初步表明该策略与响应延迟降低相关。"],
            ["Preliminary data demonstrated that this strategy is associated with reduced response latency."],
            extra=("--mode", "translate"),
            expected=1,
        )

    def test_section_abbreviation_check_enforces_body_redefinition(self):
        tb = self.root / "tb.json"
        tb.write_text(json.dumps({
            "terms": [{"canonical": "finite element method", "full_form": "finite element method", "abbreviation": "FEM"}]
        }), encoding="utf-8")
        self._audit_pair(
            ["## Abstract", "We used finite element method (FEM).", "## Introduction", "FEM was validated."],
            ["## Abstract", "We used finite element method (FEM).", "## Introduction", "FEM was validated."],
            extra=("--termbase", str(tb), "--section-abbreviation-check"),
            expected=1,
        )
        self._audit_pair(
            ["## Abstract", "We used finite element method (FEM).", "## Introduction", "The finite element method (FEM) was validated."],
            ["## Abstract", "We used finite element method (FEM).", "## Introduction", "The finite element method (FEM) was validated."],
            extra=("--termbase", str(tb), "--section-abbreviation-check"),
            expected=0,
        )

    def test_termbase_conflict_detected(self):
        tb = self.root / "conflict.json"
        tb.write_text(json.dumps({
            "terms": [
                {"canonical": "term A", "aliases": ["shared"], "full_form": "Alpha Beta", "abbreviation": "AB"},
                {"canonical": "term B", "aliases": ["shared"], "full_form": "Audio Bus", "abbreviation": "AB"},
            ]
        }), encoding="utf-8")
        rep = self._audit_pair(["Keep term A."], ["Keep term A."], extra=("--termbase", str(tb)), expected=1, strict=False)
        self.assertEqual(rep["termbase"]["conflict_count"], 2)

    def test_style_profile_flags_contractions_and_hype(self):
        rep = self._audit_pair(
            ["We don't observe a revolutionary gain."],
            ["We don't observe a revolutionary gain."],
            extra=("--style", "journal_en"),
            expected=1,
            strict=True,
        )
        self.assertFalse(rep["style_audit"]["pass"])

    def test_harness_contract_checks_types_enums_nested_and_paths(self):
        case = self.root / "case.json"
        result = self.root / "result.json"
        case.write_text(json.dumps({
            "case_id": "case-01",
            "output_contract": {
                "type": "object",
                "required": ["case_id", "status", "summary", "polished_path"],
                "additionalProperties": False,
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["success", "partial", "failed"]},
                    "summary": {"type": "object", "required": ["edited_count"]},
                    "polished_path": {"type": "string"},
                },
            },
        }), encoding="utf-8")
        # Invalid enum & missing nested required key -> fail
        result.write_text(json.dumps({
            "case_id": "case-01",
            "status": "done",
            "summary": {},
            "polished_path": str(self.root / "t.md"),
        }), encoding="utf-8")
        rep = self._audit_pair(["Keep."], ["Keep."], extra=("--case", str(case), "--result", str(result)), expected=1)
        self.assertTrue(len(rep["result_contract"]["schema_violations"]) >= 2)

        # Valid result with existing polished_path -> pass
        result.write_text(json.dumps({
            "case_id": "case-01",
            "status": "success",
            "summary": {"edited_count": 0},
            "polished_path": str(self.root / "t.md"),
        }), encoding="utf-8")
        self._audit_pair(["Keep."], ["Keep."], extra=("--case", str(case), "--result", str(result)), expected=0)

    def test_protected_url_and_bohr_media_guarded(self):
        self._audit_pair(
            ["Data at https://example.org/data and [[img:fig1|caption]]."],
            ["Data at https://example.org/other and [[img:fig1|caption]]."],
            expected=1,
        )

    def test_bundled_en_abstract_demo_end_to_end(self):
        w = self.root / "demo"
        self.assertEqual(run_cli(
            PREPARE, "--input", str(ROOT / "examples/demo_en_abstract_source.md"),
            "--termbase", str(ROOT / "examples/demo_en_abstract_termbase.json"),
            "--style", "abstract_en", "--out-dir", str(w)
        ).returncode, 0)
        self.assertEqual(run_cli(
            APPLY, "--source", str(w / "source.txt"), "--units", str(w / "units.jsonl"),
            "--patches", str(ROOT / "examples/demo_en_abstract_patch.json"),
            "--edits-out", str(w / "change-log.jsonl"), "--target-out", str(w / "polished.md"), "--overwrite"
        ).returncode, 0)
        r = run_cli(
            AUDIT, "--source", str(w / "source.txt"), "--target", str(w / "polished.md"),
            "--edits", str(w / "change-log.jsonl"), "--termbase", str(ROOT / "examples/demo_en_abstract_termbase.json"),
            "--style", "abstract_en", "--report", str(w / "audit.json"),
            "--render-report", str(w / "change-report.md"), "--require-full-coverage", "--strict-warnings"
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        expected = (ROOT / "examples/demo_en_abstract_expected_polished.md").read_text(encoding="utf-8").replace("\r\n", "\n")
        self.assertEqual((w / "polished.md").read_text(encoding="utf-8"), expected)


class EvalMetricsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_verify_traps_all_12_pass(self):
        res = run_cli(EVAL, "--verify-traps")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["trap_verification"]["passed_traps"], 12)
        self.assertTrue(data["trap_verification"]["all_verified"])

    def test_scorecard_paired_comparison_and_zero_denominator(self):
        base = self.root / "base.json"
        cand = self.root / "cand.json"
        base.write_text(json.dumps({
            "run_metadata": {"condition": "baseline_agent"},
            "task_summary": {"confirmed_hard_errors_total": 4, "confirmed_hard_errors_fixed": 2, "term_items_total": 0, "term_items_compliant": 0, "required_deliverables_total": 2, "required_deliverables_completed": 1},
            "unit_scores": [{"id": "S1", "hard_error_fix": 1, "semantic_fact_fidelity": 1, "terminology_consistency": 1, "register_fit": 1, "minimal_edit": 1, "reason_verifiability": 1, "completeness": 1}],
        }), encoding="utf-8")
        cand.write_text(json.dumps({
            "run_metadata": {"condition": "skill_agent"},
            "task_summary": {"confirmed_hard_errors_total": 4, "confirmed_hard_errors_fixed": 4, "term_items_total": 0, "term_items_compliant": 0, "required_deliverables_total": 2, "required_deliverables_completed": 2},
            "unit_scores": [{"id": "S1", "hard_error_fix": 2, "semantic_fact_fidelity": 2, "terminology_consistency": 2, "register_fit": 2, "minimal_edit": 2, "reason_verifiability": 2, "completeness": 2}],
        }), encoding="utf-8")
        res = run_cli(EVAL, "--baseline", str(base), "--scorecard", str(cand))
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)["scorecard_comparison"]
        self.assertEqual(data["delta_candidate_minus_baseline"]["hard_error_fix_rate_pct"], 50.0)
        self.assertIsNone(data["candidate"]["terminology_compliance_rate_pct"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
