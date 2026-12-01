#!/usr/bin/env python3
"""Comprehensive offline regression suite for latex-academic-workbench.

Runs with Python 3.9+ stdlib only, zero network calls, zero external TeX needed
(compiler orchestration uses explicit mocked subprocesses; static auditing,
log analysis, BibTeX parsing, fidelity checks, diffing, and JSON Schema validation
run directly on real files).
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import tex_core  # noqa: E402
import tex_audit  # noqa: E402
import tex_build  # noqa: E402
import tex_verify  # noqa: E402


class TestCoreAndBibParser(unittest.TestCase):
    def test_mask_verbatim_and_comments_preserves_lines(self):
        raw = (
            "Line 1 % comment with $ and { }\n"
            "Line 2 \\% not a comment\n"
            "\\begin{verbatim}\n"
            "\\begin{fake} $ unmatched {\n"
            "\\end{verbatim}\n"
            "Line 6 \\verb|$ { \\end{x}| after\n"
        )
        masked = tex_core.mask_verbatim_and_comments(raw)
        self.assertEqual(len(raw.splitlines()), len(masked.splitlines()))
        self.assertNotIn("comment with", masked)
        self.assertIn(r"\% not a comment", masked)
        self.assertNotIn(r"\begin{fake}", masked)
        self.assertNotIn(r"\end{x}", masked)
        self.assertIn("after", masked)

    def test_engine_and_bib_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            # 1. Grouped packages: fontspec + biblatex[backend=bibtex]
            m1 = p / "m1.tex"
            m1.write_text(
                "\\documentclass{article}\n\\usepackage{amsmath,fontspec}\n"
                "\\usepackage[backend=bibtex]{csquotes,biblatex}\n\\begin{document}Hi\\end{document}\n",
                encoding="utf-8",
            )
            eng, _ = tex_core.select_engine(m1, {m1.resolve(): m1.read_text(encoding="utf-8")}, "auto")
            bib = tex_core.detect_bib_and_aux_tools({m1.resolve(): m1.read_text(encoding="utf-8")})
            self.assertEqual(eng, "xelatex")
            self.assertEqual(bib["backend"], "bibtex")

            # 2. ctexart class -> xelatex
            m2 = p / "m2.tex"
            m2.write_text("\\documentclass{ctexart}\n\\begin{document}中文测试\\end{document}\n", encoding="utf-8")
            eng2, _ = tex_core.select_engine(m2, {m2.resolve(): m2.read_text(encoding="utf-8")}, "auto")
            self.assertEqual(eng2, "xelatex")

            # 3. Direct CJK without CJKutf8 -> xelatex
            m3 = p / "m3.tex"
            m3.write_text("\\documentclass{article}\n\\begin{document}实验结果\\end{document}\n", encoding="utf-8")
            eng3, _ = tex_core.select_engine(m3, {m3.resolve(): m3.read_text(encoding="utf-8")}, "auto")
            self.assertEqual(eng3, "xelatex")

            # 4. % !TEX program=lualatex + \addbibresource + \makeindex
            m4 = p / "m4.tex"
            m4.write_text(
                "% !TEX program = lualatex\n\\documentclass{article}\n\\makeindex\n"
                "\\addbibresource{refs.bib}\n\\begin{document}Text\\end{document}\n",
                encoding="utf-8",
            )
            c4 = {m4.resolve(): m4.read_text(encoding="utf-8")}
            eng4, _ = tex_core.select_engine(m4, c4, "auto")
            bib4 = tex_core.detect_bib_and_aux_tools(c4)
            self.assertEqual(eng4, "lualatex")
            self.assertEqual(bib4["backend"], "biber")
            self.assertTrue(bib4["needs_index"])

    def test_bib_parser_diagnostics(self):
        bib_txt = (
            '@string{JCM = "Journal of Methods"}\n'
            '@article{Smith2024,\n'
            '  author = {Alice Smith},\n'
            '  title = {Fast {PDE} & Grid Solvers},\n'
            '  journal = JCM,\n'
            '  year = 2024,\n'
            '}\n'
            '@article{smith2024,\n'
            '  author = {Alice Smith},\n'
            '  title = {TODO duplicate},\n'
            '  year = 2024\n'
            '}\n'
            '@inproceedings{broken2023,\n'
            '  author = {Bob}\n'
            '  title = {Missing comma above}\n'
            '}\n'
        )
        res = tex_core.parse_bib_text(bib_txt, "refs.bib")
        self.assertEqual(len(res["entries"]), 3)
        self.assertEqual(res["entries"][0]["fields"]["journal"], "Journal of Methods")
        self.assertEqual(len(res["duplicates"]), 1)
        self.assertTrue(any(s["char"] == "&" for s in res["unescaped_specials"]))
        self.assertTrue(any(m["key"] == "smith2024" and "journal/journaltitle" in m["missing"] for m in res["missing_required_fields"]))
        self.assertTrue(any(p["key"] == "smith2024" for p in res["placeholders"]))
        self.assertTrue(any("Missing comma" in e["message"] for e in res["syntax_errors"]))


class TestStaticAuditor(unittest.TestCase):
    def test_table_col_spec_parser(self):
        self.assertEqual(tex_audit.parse_table_col_spec("lcr"), (3, False))
        self.assertEqual(tex_audit.parse_table_col_spec("@{}l *{3}{r} p{3.5cm}@{}"), (5, False))
        self.assertEqual(tex_audit.parse_table_col_spec(">{\\bfseries}l | S[table-format=2.2] | D{.}{.}{2}"), (3, True))

    def test_class_preload_option_clash_and_package_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "myconf.cls").write_text(
                "\\ProvidesClass{myconf}\n\\LoadClass{article}\n\\RequirePackage[dvipsnames]{xcolor}\n",
                encoding="utf-8",
            )
            (p / "main.tex").write_text(
                "\\documentclass{myconf}\n"
                "\\usepackage[table]{xcolor}\n"
                "\\usepackage{natbib}\n"
                "\\usepackage{biblatex}\n"
                "\\usepackage{cleveref}\n"
                "\\usepackage{hyperref}\n"
                "\\usepackage{geometry}\n"
                "\\begin{document}\n"
                "\\toprule\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            sources = tex_core.read_tex_sources(p)
            main_p, _ = tex_core.locate_root(p, sources)
            closure, _ = tex_core.dependency_closure(main_p, p, sources)
            tpl, issues = tex_audit.audit_template_and_packages(main_p, p, closure, "pdflatex")
            cats = {(i["severity"], i["category"]) for i in issues}
            self.assertIn(("error", "package_option_clash"), cats)
            self.assertIn(("error", "package_conflict"), cats)
            self.assertIn(("error", "package_load_order"), cats)   # cleveref before hyperref
            self.assertIn(("warning", "package_load_order"), cats)  # geometry after hyperref
            self.assertIn(("error", "missing_package"), cats)       # booktabs for \toprule
            self.assertIn("xcolor", tpl["class_preloaded_packages"])

    def test_math_table_and_nested_tabular_accuracy(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "fig1.png").write_bytes(b"PNG")
            (p / "main.tex").write_text(
                "\\documentclass{article}\n\\usepackage{amsmath,booktabs,graphicx,longtable}\n"
                "\\begin{document}\n"
                "Bad math $x + y\n\n"
                "\\begin{align*}\n"
                "a &= \\left( b + c \\label{eq:unnum}\n"
                "\\end{align*}\n"
                "\\begin{table}\n"
                "\\label{tab:a}\n\\caption{Table A}\n"
                "\\begin{tabular}{@{}l *{2}{r}@{}}\n"
                "\\toprule\n"
                "\\multicolumn{2}{c}{Group} & Val \\\\\n"
                "\\midrule\n"
                "Nested & \\begin{tabular}{cc}1 & 2\\end{tabular} & 3 \\\\\n"
                "Bad & 1 & 2 & 3 \\\\\n"
                "\\bottomrule\n"
                "\\end{tabular}\n"
                "\\end{table}\n"
                "\\begin{table}\\begin{longtable}{ll}a & b\\end{longtable}\\end{table}\n"
                "\\includegraphics{fig1}\n"
                "\\includegraphics{missing_fig}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            sources = tex_core.read_tex_sources(p)
            main_p, _ = tex_core.locate_root(p, sources)
            closure, _ = tex_core.dependency_closure(main_p, p, sources)
            math_issues = tex_audit.audit_structure_and_math(p, closure)
            tf_stats, tf_issues = tex_audit.audit_tables_and_floats(p, closure, "pdflatex")
            mcats = {i["category"] for i in math_issues}
            tcats = {i["category"] for i in tf_issues}
            self.assertIn("unmatched_math_delimiter", mcats)
            self.assertIn("math_delimiter_mismatch", mcats)
            self.assertIn("label_in_unnumbered_math", mcats)
            self.assertIn("label_before_caption", tcats)
            self.assertIn("longtable_in_table_float", tcats)
            self.assertIn("missing_figure", tcats)
            # Only the 4-cell "Bad" row should trigger extra alignment tab; nested tabular & multicolumn must pass!
            extra_tabs = [i for i in tf_issues if i["category"] == "table_extra_alignment_tab"]
            self.assertEqual(len(extra_tabs), 1)
            self.assertIn("Bad", (p / "main.tex").read_text(encoding="utf-8").splitlines()[extra_tabs[0]["line"] - 1])

    def test_minimal_case_example_catches_all_six_bug_classes(self):
        with tempfile.TemporaryDirectory() as tmp:
            rep = Path(tmp) / "audit.json"
            proc = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS / "tex_audit.py"),
                 "--project", str(ROOT / "examples/minimal_case/project"),
                 "--input", str(ROOT / "examples/minimal_case"),
                 "--report", str(rep)],
                capture_output=True, text=True, encoding="utf-8", check=True,
            )
            data = json.loads(rep.read_text(encoding="utf-8"))
            cats = {i["category"] for i in data["issues"]}
            for expected in (
                "package_load_order",
                "math_delimiter_mismatch",
                "trailing_newline_in_math",
                "label_before_caption",
                "table_extra_alignment_tab",
                "table_resizebox_masking",
                "booktabs_vertical_rules",
                "undefined_citation",
                "duplicate_bib_key",
                "bib_unescaped_special",
            ):
                self.assertIn(expected, cats, f"Missing expected audit category: {expected}\n{proc.stdout}")
            cite_err = next(i for i in data["issues"] if i["category"] == "undefined_citation")
            self.assertIn("chen2024fast", cite_err.get("suggestions", []))

    def test_init_checkpoint_honors_enum_and_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = base / "proj"
            out = base / "out"
            proj.mkdir()
            (proj / "main.tex").write_text("\\documentclass{article}\\begin{document}Ok\\end{document}", encoding="utf-8")
            case = base / "case.json"
            case.write_text(json.dumps({
                "case_id": "c-101",
                "output_contract": {
                    "type": "object",
                    "properties": {
                        "case_id": {"type": "string"},
                        "status": {"type": "string", "enum": ["completed"]},
                        "main_artifact": {"type": "string"},
                    },
                    "required": ["case_id", "status", "main_artifact"],
                },
            }), encoding="utf-8")
            subprocess.run(
                [sys.executable, "-B", str(SCRIPTS / "tex_audit.py"),
                 "--project", str(proj), "--case", str(case), "--output", str(out), "--init-checkpoint"],
                check=True, capture_output=True, text=True,
            )
            first = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(first["case_id"], "c-101")
            self.assertIsNone(first["status"])  # Does not falsely claim "completed"
            # Modify result.json and verify second run preserves it
            (out / "result.json").write_text(json.dumps({"case_id": "c-101", "status": "completed", "main_artifact": "a.tex"}), encoding="utf-8")
            proc2 = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS / "tex_audit.py"),
                 "--project", str(proj), "--case", str(case), "--output", str(out), "--init-checkpoint", "--json"],
                check=True, capture_output=True, text=True,
            )
            self.assertEqual(json.loads(proc2.stdout)["result_checkpoint"], "preserved_existing")
            self.assertEqual(json.loads((out / "result.json").read_text(encoding="utf-8"))["status"], "completed")


class TestBuildRunnerAndLogAnalyzer(unittest.TestCase):
    def test_wrapped_log_cascade_grouping_and_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "main.tex").write_text("line1\n\\badcmd\nline3\n", encoding="utf-8")
            log_file = p / "main.log"
            log_file.write_text(
                "This is XeTeX, Version 3.141592653-2.6-0.999996 (TeX Live 2024)\n"
                "(./main.tex\n"
                "Document Class: article 2023/05/17 v1.4n Standard LaTeX document class\n"
                "Package: amsmath 2023/05/13 v2.17o AMS math features\n"
                "Package: booktabs 2020/01/12 v1.61803398 Publication quality tables\n"
                "! LaTeX Error: File `missingpkg.sty' not found.\n"
                "l.1 \\usepackage{missingpkg}\n"
                "! Undefined control sequence.\n"
                "l.2 \\badcmd\n"
                "LaTeX Warning: Citation `very_long_citation_key_2024' on page 2\n"
                "undefined on input line 42.\n"
                "LaTeX Warning: Reference `tab:perf' on page 3 undefined on input line 55.\n"
                "LaTeX Warning: There were multiply-defined labels.\n"
                "Overfull \\hbox (14.25pt too wide) in paragraph at lines 60--65\n"
                "Overfull \\hbox (1.50pt too wide) in paragraph at lines 70--72\n"
                "Missing character: There is no 龙 (U+9F99) in font cmr10!\n"
                "[1] [2]\n",
                encoding="utf-8",
            )
            info = tex_build.analyze_tex_log(log_file, p)
            self.assertIn("TeX Live 2024", info["engine_version"])
            self.assertEqual(info["document_classes"][0]["name"], "article")
            self.assertEqual(len(info["packages"]), 2)
            # Cascade grouping: missingpkg.sty is independent; \badcmd is tagged cascade
            self.assertEqual(info["error_count"], 2)
            self.assertEqual(info["independent_error_count"], 1)
            self.assertEqual(info["independent_root_causes"][0]["category"], "missing_package")
            cascades = [d for d in info["diagnostics"] if d.get("is_cascade")]
            self.assertEqual(len(cascades), 1)
            self.assertIn("\\badcmd", cascades[0].get("source_excerpt", ""))
            # Multi-line wrapped citation warning parsed!
            cites = [d for d in info["diagnostics"] if d["category"] == "undefined_citation"]
            self.assertEqual(len(cites), 1)
            self.assertEqual(cites[0]["key"], "very_long_citation_key_2024")
            self.assertEqual(cites[0]["line"], 42)
            # Layout severity tiers & missing char
            self.assertEqual(info["layout_warnings"][0]["tier"], "severe")
            self.assertEqual(info["layout_warnings"][0]["overflow_pt"], 14.25)
            self.assertEqual(info["layout_warnings"][1]["tier"], "minor")
            self.assertEqual(len(info["font_warnings"]), 1)

    def test_clean_build_safety_and_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = base / "proj"
            bdir = base / "build"
            proj.mkdir()
            bdir.mkdir()
            (proj / "main.tex").write_text("\\documentclass{article}\\begin{document}Hi\\end{document}", encoding="utf-8")
            (bdir / "stale.log").write_text("old", encoding="utf-8")
            # Retrying --clean safely clears isolated build dir
            cleared = tex_build.safe_clear_build_dir(bdir, proj)
            self.assertEqual(cleared, ["stale.log"])
            self.assertEqual(list(bdir.iterdir()), [])
            # Refuses if build dir contains .tex source
            (bdir / "oops.tex").write_text("source", encoding="utf-8")
            with self.assertRaises(ValueError):
                tex_build.safe_clear_build_dir(bdir, proj)

    def test_simulated_multipass_bib_repro_and_blockers(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = base / "proj"
            (proj / "chapters").mkdir(parents=True)
            (proj / "main.tex").write_text(
                "\\documentclass{article}\n\\begin{document}\n\\include{chapters/ch1}\n\\bibliography{refs}\n\\end{document}\n",
                encoding="utf-8",
            )
            (proj / "chapters/ch1.tex").write_text("Section text \\cite{k1}\n", encoding="utf-8")
            (proj / "refs.bib").write_text("@misc{k1, title={Test}}\n", encoding="utf-8")

            bdir = base / "build"
            passes = [0]

            def fake_run(argv, cwd, log_dir, timeout, env, stage, seq):
                seq[0] += 1
                if "-pass-" in stage:
                    passes[0] += 1
                    (log_dir / "main.log").write_text(
                        "This is pdfTeX, Version 3.14 (TeX Live 2024)\n"
                        "Document Class: article 2023/05/17 v1.4n\n"
                        "Package: amsmath 2023/05/13 v2.17o\n",
                        encoding="utf-8",
                    )
                    (log_dir / "main.pdf").write_bytes(b"%PDF-1.4\nsynthetic fixture\n%%EOF\n")
                    (log_dir / "main.aux").write_text("\\bibdata{refs}\n", encoding="utf-8")
                    (log_dir / "chapters/ch1.aux").write_text("\\citation{k1}\n", encoding="utf-8")
                    (log_dir / "main.fls").write_text(
                        f"PWD {proj}\nINPUT main.tex\nOUTPUT {log_dir / 'main.aux'}\n", encoding="utf-8"
                    )
                elif stage.startswith("bibtex-"):
                    (log_dir / "main.bbl").write_text("\\begin{thebibliography}{1}\\end{thebibliography}\n", encoding="utf-8")
                    (log_dir / "main.blg").write_text("Database file #1: refs.bib\n", encoding="utf-8")
                return {"stage": stage, "argv": argv, "cwd": str(cwd), "output_log": str(log_dir / "cmd.log"), "exit_code": 0, "seconds": 0.01}

            with patch.object(tex_build.shutil, "which", side_effect=lambda name: sys.executable if name in {"pdflatex", "bibtex"} else None), \
                 patch.object(tex_build, "run_cmd", side_effect=fake_run):
                code, rep = tex_build.execute_build(
                    project=proj, main_requested="main.tex", build_dir=bdir, engine_requested="auto",
                    max_passes=5, timeout=10, total_timeout=30, clean=True, deterministic=True,
                    render_pages=False, max_render_pages=0,
                )
            self.assertEqual(code, 0, rep)
            self.assertEqual(rep["status"], "success")
            self.assertEqual(rep["bibliography_status"], "clean")
            self.assertEqual(rep["bibliography_jobs"], ["main"])
            self.assertEqual(rep["environment_manifest"]["package_count"], 1)
            self.assertIn("main.tex", rep["environment_manifest"]["local_inputs_used"])

            # Verify --verify-repro succeeds with identical bytes
            args = tex_build.parse_args([
                "--project", str(proj), "--main", "main.tex", "--build-dir", str(bdir),
                "--report", str(bdir / "build-report.json"), "--clean", "--deterministic", "--verify-repro",
            ])
            with patch.object(tex_build.shutil, "which", side_effect=lambda name: sys.executable if name in {"pdflatex", "bibtex"} else None), \
                 patch.object(tex_build, "run_cmd", side_effect=fake_run):
                repro = tex_build.verify_reproducibility(args, rep)
            self.assertTrue(repro["verified"])
            self.assertTrue(repro["byte_identical"])

            # Missing engine returns exit 2 and status=blocked
            with patch.object(tex_build.shutil, "which", return_value=None):
                code_blk, rep_blk = tex_build.execute_build(
                    project=proj, main_requested="main.tex", build_dir=bdir, engine_requested="pdflatex",
                    max_passes=3, timeout=5, total_timeout=15, clean=True, deterministic=False,
                    render_pages=False, max_render_pages=0,
                )
            self.assertEqual(code_blk, 2)
            self.assertEqual(rep_blk["status"], "blocked")


class TestFidelityDiffAndContractValidator(unittest.TestCase):
    def test_numeric_fidelity_normalization_and_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            orig = base / "orig"
            src = base / "src"
            orig.mkdir()
            src.mkdir()
            (orig / "notes.md").write_text(
                "Accuracy is 94.7%, latency is 12.3 ms, residual is 1.45e-4, sample size 2500.\n",
                encoding="utf-8",
            )
            (orig / "main.tex").write_text(
                "\\documentclass[11pt]{article}\n\\begin{document}\nOld text 80.0\\%.\n\\end{document}\n",
                encoding="utf-8",
            )
            (src / "main.tex").write_text(
                "\\documentclass[11pt]{article}\n\\geometry{margin=2.5cm}\n\\begin{document}\n"
                "We achieved 94.7\\% accuracy with 12.3\\,ms latency, residual $1.45 \\times 10^{-4}$, "
                "and unverified 77.7\\% extra metric (width=0.8\\textwidth).\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            fid = tex_verify.check_source_fidelity(src, orig, [orig / "notes.md"], None)
            matched_vals = {m["value"] for m in fid["trace_map"]}
            missing_vals = {m["value"] for m in fid["missing_from_tex"]}
            ungrounded_vals = {m["value"] for m in fid["ungrounded_in_tex"]}
            self.assertIn("94.7%", matched_vals)
            self.assertIn("12.3", matched_vals)
            self.assertIn("0.000145", matched_vals)
            self.assertIn("2500", missing_vals)
            self.assertIn("77.7%", ungrounded_vals)
            # Layout numbers (11pt, 2.5cm, 0.8\textwidth) must NOT appear as ungrounded scientific data
            self.assertNotIn("2.5", ungrounded_vals)
            self.assertNotIn("0.8", ungrounded_vals)

            diff = tex_verify.compute_source_diff(orig, src)
            self.assertEqual(len(diff["modified_files"]), 1)
            self.assertEqual(diff["modified_files"][0]["file"], "main.tex")

    def test_full_json_schema_and_build_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out = base / "output"
            src = out / "source"
            bdir = out / "build"
            src.mkdir(parents=True)
            bdir.mkdir(parents=True)

            (src / "main.tex").write_text("\\documentclass{article}\\begin{document}Done\\end{document}\n", encoding="utf-8")
            pdf = bdir / "main.pdf"
            pdf.write_bytes(b"%PDF-1.4\nvalid test pdf\n%%EOF\n")
            s_hash, s_cnt = tex_core.hash_tree(src, [bdir])
            brep = bdir / "build-report.json"
            brep.write_text(json.dumps({
                "status": "success",
                "pdf_state": "generated_by_successful_build",
                "clean_build_requested": True,
                "auxiliary_state_reused": False,
                "source_auxiliary_state_files": [],
                "project": str(src),
                "build_dir": str(bdir),
                "main": "main.tex",
                "pdf": str(pdf),
                "pdf_sha256": tex_core.hash_file(pdf),
                "source_tree_sha256": s_hash,
                "source_file_count": s_cnt,
                "bibliography_status": "clean",
                "cross_reference_status": "clean",
                "layout_review": {"status": "minor_only", "severe_count": 0, "moderate_count": 0, "minor_count": 2},
            }), encoding="utf-8")

            # Complex JSON Schema using minLength, pattern, oneOf, $defs/$ref, nullable (previously broke old validator!)
            case = base / "case.json"
            case.write_text(json.dumps({
                "case_id": "case-42",
                "output_contract": {
                    "type": "object",
                    "$defs": {
                        "artifact": {
                            "type": "object",
                            "properties": {"path": {"type": "string", "minLength": 1}},
                            "required": ["path"],
                        }
                    },
                    "properties": {
                        "case_id": {"type": "string", "pattern": "^case-\\d+$"},
                        "status": {"type": "string", "enum": ["completed", "partial", "blocked"]},
                        "main_artifact": {"$ref": "#/$defs/artifact"},
                        "compiled_pdf": {"oneOf": [{"$ref": "#/$defs/artifact"}, {"type": "null"}]},
                        "note": {"type": "string", "nullable": True},
                    },
                    "required": ["case_id", "status", "main_artifact"],
                    "additionalProperties": False,
                },
            }), encoding="utf-8")

            res = out / "result.json"
            res.write_text(json.dumps({
                "case_id": "case-42",
                "status": "completed",
                "main_artifact": {"path": "source/main.tex"},
                "compiled_pdf": {"path": "build/main.pdf"},
                "note": None,
            }), encoding="utf-8")

            vrep = out / "verify.json"
            proc = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS / "tex_verify.py"),
                 "--case", str(case), "--output", str(out), "--result", str(res),
                 "--build-report", str(brep), "--harness-contract", "--report", str(vrep)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(json.loads(vrep.read_text(encoding="utf-8"))["valid"])

            # Mutating source after build MUST fail hash verification
            (src / "main.tex").write_text("\\documentclass{article}\\begin{document}Tampered\\end{document}\n", encoding="utf-8")
            proc2 = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS / "tex_verify.py"),
                 "--case", str(case), "--output", str(out), "--result", str(res),
                 "--build-report", str(brep), "--harness-contract", "--report", str(vrep)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc2.returncode, 1)
            self.assertIn("source tree changed", vrep.read_text(encoding="utf-8"))

            # Bibliography error in build report MUST fail completed delivery
            (src / "main.tex").write_text("\\documentclass{article}\\begin{document}Done\\end{document}\n", encoding="utf-8")
            bobj = json.loads(brep.read_text(encoding="utf-8"))
            bobj["bibliography_status"] = "errors_present"
            brep.write_text(json.dumps(bobj), encoding="utf-8")
            proc3 = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS / "tex_verify.py"),
                 "--case", str(case), "--output", str(out), "--result", str(res),
                 "--build-report", str(brep), "--harness-contract", "--report", str(vrep)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc3.returncode, 1)
            self.assertIn("bibliography errors", vrep.read_text(encoding="utf-8"))

    def test_partial_unavailable_path_escape_and_duplicate_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            out = base / "output"
            out.mkdir()
            (out / "main.tex").write_text("\\documentclass{article}\\begin{document}Hi\\end{document}\n", encoding="utf-8")
            case = base / "case.json"
            case.write_text(json.dumps({
                "case_id": "p-1",
                "output_contract": {
                    "type": "object",
                    "properties": {
                        "case_id": {"type": "string"},
                        "status": {"type": "string", "enum": ["completed", "partial", "blocked"]},
                        "main_artifact": {"type": "string"},
                        "compiled_pdf": {"type": ["object", "null"]},
                        "uncertainties": {"type": "array"},
                    },
                    "required": ["case_id", "status", "main_artifact"],
                },
            }), encoding="utf-8")
            res = out / "result.json"
            vrep = out / "verify.json"

            # Honest partial with unavailable compiled_pdf + reason -> PASS
            res.write_text(json.dumps({
                "case_id": "p-1",
                "status": "partial",
                "main_artifact": "main.tex",
                "compiled_pdf": {"available": False, "reason": "xelatex not installed", "path": "build/main.pdf"},
                "uncertainties": ["xelatex unavailable"],
            }), encoding="utf-8")
            p1 = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS / "tex_verify.py"),
                 "--case", str(case), "--output", str(out), "--result", str(res),
                 "--harness-contract", "--report", str(vrep)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(p1.returncode, 0, p1.stdout + p1.stderr)

            # Completed with unavailable artifact -> FAIL
            res.write_text(json.dumps({
                "case_id": "p-1",
                "status": "completed",
                "main_artifact": "main.tex",
                "compiled_pdf": {"available": False, "reason": "xelatex not installed", "path": "build/main.pdf"},
                "uncertainties": [],
            }), encoding="utf-8")
            p2 = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS / "tex_verify.py"),
                 "--case", str(case), "--output", str(out), "--result", str(res),
                 "--harness-contract", "--report", str(vrep)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(p2.returncode, 1)

            # Path traversal outside output -> FAIL
            res.write_text(json.dumps({
                "case_id": "p-1",
                "status": "completed",
                "main_artifact": "../escape.tex",
                "compiled_pdf": None,
                "uncertainties": [],
            }), encoding="utf-8")
            p3 = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS / "tex_verify.py"),
                 "--case", str(case), "--output", str(out), "--result", str(res),
                 "--harness-contract", "--report", str(vrep)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(p3.returncode, 1)
            self.assertIn("escape", vrep.read_text(encoding="utf-8"))

            # Duplicate JSON key -> exit 2
            res.write_text('{"case_id":"p-1","case_id":"p-2"}', encoding="utf-8")
            p4 = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS / "tex_verify.py"),
                 "--case", str(case), "--output", str(out), "--result", str(res),
                 "--report", str(vrep)],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(p4.returncode, 2)


class TestPackageIntegrityAndCLI(unittest.TestCase):
    def test_all_cli_help_and_biber_tectonic_guards(self):
        for script in ("tex_audit.py", "tex_build.py", "tex_verify.py"):
            proc = subprocess.run(
                [sys.executable, "-B", str(SCRIPTS / script), "--help"],
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, f"{script} --help failed:\n{proc.stderr}")

    def test_biber_invocation_and_tectonic_rejects_biber(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = base / "proj"
            proj.mkdir()
            (proj / "main.tex").write_text(
                "\\documentclass{article}\n\\usepackage[backend=biber]{biblatex}\n"
                "\\addbibresource{refs.bib}\n\\makeindex\n\\begin{document}\\cite{a}\\end{document}\n",
                encoding="utf-8",
            )
            (proj / "refs.bib").write_text("@misc{a, title={Alpha}}\n", encoding="utf-8")
            bdir = base / "build"

            # Tectonic must refuse required biber
            with patch.object(tex_build.shutil, "which", return_value=sys.executable):
                code_t, rep_t = tex_build.execute_build(
                    project=proj, main_requested="main.tex", build_dir=bdir, engine_requested="tectonic",
                    max_passes=3, timeout=10, total_timeout=30, clean=True, deterministic=False,
                    render_pages=False, max_render_pages=0,
                )
            self.assertEqual(code_t, 2)
            self.assertIn("biber", rep_t["failure"])

            # Standard biber + makeindex pass receives --input-directory and runs makeindex
            captured_cmds: list[list[str]] = []

            def fake_biber_run(argv, cwd, log_dir, timeout, env, stage, seq):
                seq[0] += 1
                captured_cmds.append(list(argv))
                if "-pass-" in stage:
                    (log_dir / "main.log").write_text("This is pdfTeX\n", encoding="utf-8")
                    (log_dir / "main.pdf").write_bytes(b"%PDF-1.4\nbody\n%%EOF\n")
                    (log_dir / "main.bcf").write_text("<bcf/>", encoding="utf-8")
                    (log_dir / "main.idx").write_text("\\indexentry{alpha}{1}\n", encoding="utf-8")
                elif stage.startswith("biber-"):
                    (log_dir / "main.bbl").write_text("bbl", encoding="utf-8")
                    (log_dir / "main.blg").write_text("INFO - This is Biber\n", encoding="utf-8")
                elif stage == "makeindex":
                    (log_dir / "main.ind").write_text("ind", encoding="utf-8")
                return {"stage": stage, "argv": argv, "cwd": str(cwd), "output_log": str(log_dir / "c.log"), "exit_code": 0, "seconds": 0.01}

            with patch.object(tex_build.shutil, "which", return_value=sys.executable), \
                 patch.object(tex_build, "run_cmd", side_effect=fake_biber_run):
                code_b, rep_b = tex_build.execute_build(
                    project=proj, main_requested="main.tex", build_dir=bdir, engine_requested="pdflatex",
                    max_passes=5, timeout=10, total_timeout=30, clean=True, deterministic=False,
                    render_pages=False, max_render_pages=0,
                )
            self.assertEqual(code_b, 0, rep_b)
            self.assertTrue(any("--input-directory" in cmd for cmd in captured_cmds))
            self.assertTrue(any(any("main.idx" in tok for tok in cmd) for cmd in captured_cmds))

    def test_skill_frontmatter_and_no_pycache(self):
        skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill_text.startswith("---\n"))
        fm_end = skill_text.index("\n---\n", 4)
        fm_lines = [ln.strip() for ln in skill_text[4:fm_end].splitlines() if ln.strip()]
        keys = [ln.split(":", 1)[0].strip() for ln in fm_lines]
        self.assertEqual(keys, ["name", "description"])
        self.assertFalse(list(ROOT.rglob("*.pyc")))
        self.assertFalse(list(ROOT.rglob("__pycache__")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
