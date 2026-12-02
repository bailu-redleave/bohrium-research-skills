import sys
sys.dont_write_bytecode = True

import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("prepare_source", ROOT / "scripts/prepare_source.py")
prepare = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(prepare)


class TranslationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = {
            "unit_id": "P0001-S01",
            "paragraph_id": "P0001",
            "pages": [1],
            "source_type": "text",
            "section": "Methods",
            "kind": "body",
            "source": "Use 2 mg and 5 mL.",
            "status": "pending",
        }
        self.translation = {
            **self.source,
            "target": "使用2 mg和5 mL。",
            "status": "translated",
            "term_ids": [],
            "translation_note": "保留数值和剂量单位。",
            "relation_checked": True,
        }
        self.glossary = self.base / "glossary.csv"
        self.glossary.write_text("term_id,source,target,source_variants,forbidden_targets,basis\n", encoding="utf-8")

    def write(self):
        for name, row in [("units", self.source), ("translation", self.translation)]:
            (self.base / (name + ".jsonl")).write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")

    def audit(self, expected=0, code=None, rewrite=True, extra=()):
        if rewrite:
            self.write()
        proc = subprocess.run(
            [
                sys.executable, "-B", str(ROOT / "scripts/audit_translation.py"),
                "--units", str(self.base / "units.jsonl"),
                "--translations", str(self.base / "translation.jsonl"),
                "--glossary", str(self.glossary),
                "--out", str(self.base / "audit.json"),
            ] + list(extra),
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        report = json.loads((self.base / "audit.json").read_text(encoding="utf-8"))
        if code:
            self.assertIn(code, [x["code"] for x in report["errors"]])
        return report

    def render(self, expected=0, extra=()):
        proc = subprocess.run(
            [
                sys.executable, "-B", str(ROOT / "scripts/render_bilingual.py"),
                "--units", str(self.base / "units.jsonl"),
                "--translations", str(self.base / "translation.jsonl"),
                "--glossary", str(self.glossary),
                "--audit", str(self.base / "audit.json"),
                "--case-id", "demo",
                "--source-name", "demo.txt",
                "--out", str(self.base / "bilingual.md"),
            ] + list(extra),
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        return proc

    def test_positive_audit_render(self):
        self.audit()
        self.render()
        self.assertIn("使用2 mg", (self.base / "bilingual.md").read_text(encoding="utf-8"))

    def test_quantity_unit_swap(self):
        self.translation["target"] = "使用5 mg和2 mL。"
        self.audit(1, "unit_mismatch")

    def test_missing_traceability(self):
        del self.translation["pages"]
        self.audit(1, "source_field_missing")

    def test_source_changed(self):
        self.translation["source"] = "Different source."
        self.audit(1, "source_field_changed")

    def test_stale_audit(self):
        self.audit()
        self.translation["target"] = "错误译文。"
        self.write()
        self.render(1)

    def test_glossary_changed_after_audit(self):
        self.audit()
        self.glossary.write_text(self.glossary.read_text(encoding="utf-8") + "t1,Use,使用,,,synthetic\n", encoding="utf-8")
        self.render(1)

    def test_missing_number(self):
        self.translation["target"] = "使用mg和mL。"
        self.audit(1, "number_mismatch")

    def test_grouped_decimal_change_is_detected(self):
        self.source["source"] = "The calculated score was 1,200.75."
        self.translation.update(source=self.source["source"], target="计算得分为 1,200.25。")
        self.audit(1, "number_mismatch")

    def test_grouping_can_change_without_altering_the_value_or_unit(self):
        self.source["source"] = "The measured delay was 1,200.75 ms."
        self.translation.update(source=self.source["source"], target="测得延迟为 1200.75 ms。")
        self.audit()

    def test_fullwidth_citations_and_equivalent_separators_are_accepted(self):
        self.source["source"] = "See [2, 4–6]."
        self.translation.update(source=self.source["source"], target="见［2，4—6］。")
        self.audit()
        self.render()

    def test_target_cannot_drop_a_repeated_figure_reference(self):
        self.source["source"] = "Figure 2(a) is shown. Figure 2(a) is compared with Table 2."
        self.translation.update(source=self.source["source"], target="图 2（a）有展示。它与 2 对应的表 2 比较。")
        self.audit(1, "label_mismatch")

    def test_supplement_panel_and_equation_have_equivalent_chinese_labels(self):
        self.source["source"] = "Use Fig. S2a and Equation (3)."
        self.translation.update(source=self.source["source"], target="使用图 S2a 和式（3）。")
        self.audit()

    def test_locked_glossary(self):
        self.glossary.write_text(self.glossary.read_text(encoding="utf-8") + "t1,Use,使用,,,synthetic\n", encoding="utf-8")
        self.audit(1, "term_id_missing")

    def test_pending_not_complete(self):
        self.translation.update(status="pending", target="")
        report = self.audit(2, extra=["--require-complete"])
        self.assertFalse(report["complete"])
        self.assertEqual(report["summary"]["metrics"]["number_preservation_rate"], 0)

    def test_preserved_bibliography_not_required_to_translate_terms(self):
        self.glossary.write_text(self.glossary.read_text(encoding="utf-8") + "t1,Use,使用,,,synthetic\n", encoding="utf-8")
        self.translation.update(status="preserved", target=self.source["source"])
        report = self.audit()
        self.assertIsNone(report["summary"]["metrics"]["locked_term_compliance_rate"])
        self.assertEqual(report["summary"]["metrics"]["number_preservation_rate"], 1)

    def test_duplicate_json_key(self):
        self.write()
        (self.base / "translation.jsonl").write_text('{"unit_id":"x","unit_id":"y"}\n', encoding="utf-8")
        self.audit(1, "input_error", rewrite=False)

    def test_extraction_fresh_directory(self):
        source = self.base / "source.txt"
        source.write_text("Synthetic heading\n\nThis text has enough content for extraction.", encoding="utf-8")
        command = [sys.executable, "-B", str(ROOT / "scripts/prepare_source.py"), "--source", str(source), "--out", str(self.base / "source")]
        proc = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        before = (self.base / "source/units.jsonl").read_bytes()
        proc = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 3)
        self.assertEqual(before, (self.base / "source/units.jsonl").read_bytes())

    def test_empty_source_manifest(self):
        source = self.base / "empty.txt"
        source.write_text("", encoding="utf-8")
        proc = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/prepare_source.py"), "--source", str(source), "--out", str(self.base / "source")], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(json.loads((self.base / "source/manifest.json").read_text(encoding="utf-8"))["status"], "failed")

    def blocks(self, texts, pages=None):
        return [{"pages": [page], "kind": "body", "source": text, "normalization": []} for page, text in zip(pages or range(1, len(texts) + 1), texts)]

    def test_continuation_across_three_pages(self):
        blocks, _ = prepare.merge_cross_page(self.blocks(["We observe", "a continued", "response."]))
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["pages"], [1, 2, 3])
        self.assertEqual(blocks[0]["source"], "We observe a continued response.")

    def test_missing_intervening_page_not_merged(self):
        blocks, warnings = prepare.merge_cross_page(self.blocks(["We observe", "a response."], [1, 3]))
        self.assertEqual(len(blocks), 2)
        self.assertTrue(warnings)

    def test_cross_page_hyphen_requires_review(self):
        blocks, warnings = prepare.merge_cross_page(self.blocks(["The inter-", "vention worked."]))
        self.assertIn("inter-", blocks[0]["source"])
        self.assertIn("cross_page_hyphen_requires_review", [w["type"] for w in warnings])

    def test_pymupdf_fallback_preserves_requested_page(self):
        import pymupdf
        pdf = self.base / "two-pages.pdf"
        with pymupdf.open() as document:
            for text in ("First source page", "Second source page"):
                document.new_page().insert_text((50, 50), text)
            document.save(pdf)
        with patch.object(prepare.shutil, "which", return_value=None):
            raw, _, backend = prepare.extract_pdf(pdf, self.base / "raw.txt", SimpleNamespace(layout=False, first_page=2, last_page=2))
        self.assertEqual(backend, "pymupdf_structured")
        self.assertIn("Second source page", raw)
        self.assertNotIn("First source page", raw)
        self.assertTrue(raw.endswith("\f"))

    def test_pymupdf_two_column_reading_order_and_table(self):
        import pymupdf
        pdf = self.base / "two-col.pdf"
        with pymupdf.open() as doc:
            page = doc.new_page(width=595, height=842)
            page.insert_textbox((50, 20, 300, 38), "arXiv:2501.00001v1", fontsize=8)
            page.insert_textbox((50, 42, 545, 78), "Traceable Translation for Two-Column Papers", fontsize=15)
            page.insert_textbox((50, 88, 545, 138), "Abstract: We introduce Graph Neural Network (GNN) alignment for scientific papers.", fontsize=10)
            page.insert_textbox((50, 155, 280, 240), "1. Introduction\nLeft column paragraph one explains the motivation.", fontsize=10)
            page.insert_textbox((50, 255, 280, 340), "Left column paragraph two continues with details.", fontsize=10)
            page.insert_textbox((315, 155, 545, 240), "2. Methods\nRight column paragraph begins after left column.", fontsize=10)
            # Draw a 2x2 table in right column
            page.draw_rect((315, 260, 545, 320))
            page.draw_line((315, 290), (545, 290))
            page.draw_line((430, 260), (430, 320))
            page.insert_text((325, 280), "Metric")
            page.insert_text((440, 280), "Score")
            page.insert_text((325, 310), "F1")
            page.insert_text((440, 310), "98.5%")
            doc.save(pdf)

        out_dir = self.base / "parsed"
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/prepare_source.py"), "--source", str(pdf), "--out", str(out_dir)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        units = [json.loads(line) for line in (out_dir / "units.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        titles = [u for u in units if u["kind"] == "title"]
        self.assertEqual(len(titles), 1)
        self.assertIn("Traceable Translation", titles[0]["source"])
        sources = [u["source"] for u in units]
        idx_left1 = next(i for i, s in enumerate(sources) if "Left column paragraph one" in s)
        idx_left2 = next(i for i, s in enumerate(sources) if "Left column paragraph two" in s)
        idx_right = next(i for i, s in enumerate(sources) if "Right column paragraph" in s)
        self.assertLess(idx_left1, idx_left2)
        self.assertLess(idx_left2, idx_right)
        self.assertGreater(len({u["paragraph_id"] for u in units}), 4)
        tables = [u for u in units if u["kind"] == "table"]
        self.assertEqual(len(tables), 1)
        self.assertIn("98.5%", tables[0]["source"])

    def test_pymupdf_page_range_truncation_and_image_table_warning(self):
        import pymupdf
        pdf = self.base / "img-table.pdf"
        # Create minimal 2x2 PNG bytes via pymupdf Pixmap
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 20, 20), 0)
        pix.set_rect(pix.irect, (200, 200, 200))
        png_bytes = pix.tobytes("png")
        with pymupdf.open() as doc:
            doc.new_page().insert_text((50, 50), "Page 1 body text.")
            p2 = doc.new_page()
            p2.insert_text((50, 50), "Table 1. Performance summary as embedded image.")
            p2.insert_image((50, 80, 250, 200), stream=png_bytes)
            doc.save(pdf)

        out_dir = self.base / "parsed_trunc"
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/prepare_source.py"), "--source", str(pdf), "--out", str(out_dir), "--first-page", "2", "--last-page", "5"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        warning_types = [w["type"] for w in manifest["warnings"]]
        self.assertIn("requested_page_range_truncated", warning_types)
        self.assertIn("possible_image_table", warning_types)
        self.assertIn(2, manifest["visual_inspection_pages"])

    def test_markdown_headings_and_math_safe_sentence_split(self):
        src = self.base / "paper.md"
        src.write_text("# Main Paper Title\n\n## 1. Methods\n\nSolve $x = 1.5. y = 2.0$ carefully. Next sentence follows.", encoding="utf-8")
        out_dir = self.base / "md_out"
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/prepare_source.py"), "--source", str(src), "--out", str(out_dir)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        units = [json.loads(line) for line in (out_dir / "units.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(units[0]["kind"], "title")
        self.assertEqual(units[1]["kind"], "heading")
        body_units = [u for u in units if u["kind"] == "body"]
        self.assertEqual(len(body_units), 2)
        self.assertIn("$x = 1.5. y = 2.0$", body_units[0]["source"])

    def test_candidate_terms_extraction(self):
        src = self.base / "terms.txt"
        src.write_text(
            "Surface tension dynamics in Graph Neural Network (GNN)\n\n"
            "Abstract\n\nSurface tension governs droplet breakup in GNN models.\n\n"
            "Figure 1. Surface tension profile.\n",
            encoding="utf-8",
        )
        out_dir = self.base / "terms_out"
        proc = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts/prepare_source.py"), "--source", str(src), "--out", str(out_dir)],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        cand = json.loads((out_dir / "candidate_terms.json").read_text(encoding="utf-8"))
        self.assertTrue(any(a["acronym"] == "GNN" for a in cand["acronyms"]))
        self.assertTrue(any("surface tension" in t["term"].lower() for t in cand["cross_section_terms"]))

    def test_comparator_direction_and_verbal_equivalence(self):
        self.source["source"] = "Accept when latency <= 8 ms."
        self.translation.update(source=self.source["source"], target="延迟 > 8 ms 时接受。")
        self.audit(1, "comparator_mismatch")
        self.translation["target"] = "延迟高于 8 ms 时接受。"
        self.audit(1, "comparator_mismatch")
        self.translation["target"] = "延迟不超过 8 ms 时接受。"
        self.audit(0)

    def test_chinese_unit_synonym_and_mismatch(self):
        self.source["source"] = "Incubate for 30 min at 37 °C."
        self.translation.update(source=self.source["source"], target="在 37 ℃ 下孵育 30 分钟。")
        self.audit(0)
        self.translation["target"] = "在 37 ℃ 下孵育 30 小时。"
        self.audit(1, "unit_mismatch")

    def test_label_range_and_subpanel_list_expansion(self):
        self.source["source"] = "See Figures 2–4 and Fig. 1a,b."
        self.translation.update(source=self.source["source"], target="见图 2–3 和图 1a、b。")
        self.audit(1, "label_mismatch")
        self.translation["target"] = "见图 2、图 3、图 4 以及图 1a、b。"
        self.audit(0)
        self.translation["target"] = "见图 2–4 和图 1(a, b)。"
        self.audit(0)

    def test_citation_range_expansion_and_author_year_warning(self):
        self.source["source"] = "Prior work [2, 4–6] and (Smith et al., 2021)."
        self.translation.update(source=self.source["source"], target="已有研究 [2, 4, 6] 和 Smith 等人（2021）。")
        self.audit(1, "citation_mismatch")
        self.translation["target"] = "已有研究 [2, 4, 5, 6] 和 Smith 等人（2020）。"
        rep = self.audit(1, "number_mismatch")
        self.assertIn("author_year_citation_mismatch", [w["code"] for w in rep["warnings"]])
        self.translation["target"] = "已有研究［2，4—6］和 Smith 等人（2021）。"
        rep2 = self.audit(0)
        self.assertEqual(rep2["summary"]["warning_count"], 0)

    def test_negation_and_condition_cue_warnings(self):
        self.source["source"] = "This reaction does not proceed unless pH is controlled."
        self.translation.update(source=self.source["source"], target="在控制 pH 时该反应顺利进行。")
        rep = self.audit(0)
        codes = [w["code"] for w in rep["warnings"]]
        self.assertIn("negation_cue_missing", codes)
        self.assertIn("condition_cue_missing", codes)
        self.assertTrue(rep["human_review_checklist"])

    def test_section_term_consistency_matrix(self):
        self.glossary.write_text("term_id,source,target,source_variants,forbidden_targets,basis\nT001,yield,产率,,,synthetic\n", encoding="utf-8")
        u1 = {**self.source, "unit_id": "P0001-S01", "paragraph_id": "P0001", "section": "Title", "kind": "title", "source": "High yield synthesis"}
        u2 = {**self.source, "unit_id": "P0002-S01", "paragraph_id": "P0002", "section": "Abstract", "kind": "body", "source": "The yield reached 90%."}
        t1 = {**u1, "status": "translated", "target": "高产率合成", "term_ids": ["T001"], "translation_note": "采用 T001。", "relation_checked": True}
        t2 = {**u2, "status": "translated", "target": "收益率为 90%。", "term_ids": [], "translation_note": "漏用术语。", "relation_checked": True}
        (self.base / "units.jsonl").write_text(json.dumps(u1) + "\n" + json.dumps(u2) + "\n", encoding="utf-8")
        (self.base / "translation.jsonl").write_text(json.dumps(t1) + "\n" + json.dumps(t2) + "\n", encoding="utf-8")
        rep = self.audit(1, "term_id_missing", rewrite=False)
        stc = rep["summary"]["section_term_consistency"]
        self.assertEqual(stc["title"]["rate"], 1.0)
        self.assertEqual(stc["abstract"]["rate"], 0.0)

    def test_workflow_init_make_apply_sync_and_contract(self):
        in_dir = self.base / "input"
        work_dir = self.base / "work"
        out_dir = self.base / "output"
        in_dir.mkdir()
        (in_dir / "paper.txt").write_text(
            "Title of Demo Paper\n\nAbstract\n\nThe catalytic efficiency reached 92% when T <= 50 °C [1]. "
            "Second sentence in abstract shows catalytic efficiency remains stable.\n",
            encoding="utf-8",
        )
        (in_dir / "user_glossary.csv").write_text(
            "term_id,source,target,source_variants,forbidden_targets,basis\n"
            "T001,catalytic efficiency,催化效率,,催化效能,user_supplied\n",
            encoding="utf-8",
        )
        case_obj = {
            "case_id": "demo-case-01",
            "output_contract": {
                "type": "object",
                "required": ["case_id", "status", "bilingual_path"],
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["partial", "success"]},
                    "bilingual_path": {"type": "string"},
                    "uncertainty": {"type": "array"},
                },
            },
        }
        (in_dir / "case.json").write_text(json.dumps(case_obj), encoding="utf-8")

        wf = str(ROOT / "scripts/translation_workflow.py")
        # 1. init
        p_init = subprocess.run([sys.executable, "-B", wf, "init", "--case", str(in_dir / "case.json"), "--input-root", str(in_dir), "--work-dir", str(work_dir), "--output-dir", str(out_dir)], capture_output=True, text=True)
        self.assertEqual(p_init.returncode, 0, p_init.stderr)
        init_result = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(init_result["case_id"], "demo-case-01")
        self.assertEqual(init_result["status"], "partial")
        self.assertIn("T001", (work_dir / "glossary.csv").read_text(encoding="utf-8"))

        # 2. prepare_source
        p_prep = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/prepare_source.py"), "--source", str(in_dir / "paper.txt"), "--out", str(work_dir / "source")], capture_output=True, text=True)
        self.assertEqual(p_prep.returncode, 0, p_prep.stderr)
        (work_dir / "translation.jsonl").write_text((work_dir / "source/units.jsonl").read_text(encoding="utf-8"), encoding="utf-8")

        # 3. make-batches
        p_batch = subprocess.run([sys.executable, "-B", wf, "make-batches", "--units", str(work_dir / "source/units.jsonl"), "--glossary", str(work_dir / "glossary.csv"), "--out-dir", str(work_dir / "batches")], capture_output=True, text=True)
        self.assertEqual(p_batch.returncode, 0, p_batch.stderr)
        batch1 = json.loads((work_dir / "batches/batch_001.json").read_text(encoding="utf-8"))
        self.assertTrue(batch1["active_glossary"])

        # 4. apply-batch (deliberately use forbidden target '催化效能' on one unit to test sync-glossary --backfill)
        units = [json.loads(l) for l in (work_dir / "source/units.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        patch_rows = []
        for u in units:
            if u["kind"] == "title":
                patch_rows.append({"unit_id": u["unit_id"], "status": "translated", "target": "演示论文标题", "translation_note": "直译标题。", "relation_checked": True})
            elif u["kind"] == "heading":
                patch_rows.append({"unit_id": u["unit_id"], "status": "translated", "target": "摘要", "translation_note": "常规章节标题。", "relation_checked": True})
            elif "92%" in u["source"]:
                patch_rows.append({"unit_id": u["unit_id"], "status": "translated", "target": "当温度不超过 50 °C 时，催化效能达到 92% [1]。", "translation_note": "保留 <= 50 °C（不超过）与 [1]。", "relation_checked": True})
            else:
                patch_rows.append({"unit_id": u["unit_id"], "status": "translated", "target": "摘要第二句表明催化效率保持稳定。", "translation_note": "采用锁定术语。", "relation_checked": True})
        (work_dir / "patch.json").write_text(json.dumps(patch_rows, ensure_ascii=False), encoding="utf-8")
        p_apply = subprocess.run([sys.executable, "-B", wf, "apply-batch", "--translations", str(work_dir / "translation.jsonl"), "--glossary", str(work_dir / "glossary.csv"), "--patch", str(work_dir / "patch.json"), "--changes", str(work_dir / "change_records.jsonl")], capture_output=True, text=True)
        self.assertEqual(p_apply.returncode, 0, p_apply.stderr)

        # 5. sync-glossary --backfill
        p_sync = subprocess.run([sys.executable, "-B", wf, "sync-glossary", "--translations", str(work_dir / "translation.jsonl"), "--glossary", str(work_dir / "glossary.csv"), "--changes", str(work_dir / "change_records.jsonl"), "--backfill"], capture_output=True, text=True)
        self.assertEqual(p_sync.returncode, 0, p_sync.stderr)
        sync_info = json.loads(p_sync.stdout)
        self.assertEqual(sync_info["backfilled_targets"], 1)
        self.assertIn("glossary_backfill", (work_dir / "change_records.jsonl").read_text(encoding="utf-8"))

        # 6. audit --require-complete + render + qa-json + check-contract
        p_aud = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/audit_translation.py"), "--units", str(work_dir / "source/units.jsonl"), "--translations", str(work_dir / "translation.jsonl"), "--glossary", str(work_dir / "glossary.csv"), "--out", str(work_dir / "audit.json"), "--require-complete"], capture_output=True, text=True)
        self.assertEqual(p_aud.returncode, 0, p_aud.stdout + p_aud.stderr)

        target_unit = next(u for u in units if "92%" in u["source"])
        qa_path = work_dir / "qa.json"
        qa_path.write_text(json.dumps({"questions": [{"question": "催化效率达到多少？", "status": "answered", "answer": "在温度不超过 50 °C 时达到 92%。", "evidence": [{"unit_id": target_unit["unit_id"], "quote": "reached 92% when T <= 50 °C"}]}]}, ensure_ascii=False), encoding="utf-8")

        p_ren = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/render_bilingual.py"), "--units", str(work_dir / "source/units.jsonl"), "--translations", str(work_dir / "translation.jsonl"), "--glossary", str(work_dir / "glossary.csv"), "--audit", str(work_dir / "audit.json"), "--case-id", "demo-case-01", "--source-name", "paper.txt", "--qa-json", str(qa_path), "--out", str(out_dir / "bilingual.md")], capture_output=True, text=True)
        self.assertEqual(p_ren.returncode, 0, p_ren.stderr)
        bilingual_md = (out_dir / "bilingual.md").read_text(encoding="utf-8")
        self.assertIn("## 问题回答与原文证据", bilingual_md)
        self.assertIn("> **原文段落**", bilingual_md)

        # check-contract fails on nonexistent artifact or dishonest success
        (out_dir / "result.json").write_text(json.dumps({"case_id": "demo-case-01", "status": "success", "bilingual_path": "bilingual.md", "uncertainty": []}), encoding="utf-8")
        p_chk_ok = subprocess.run([sys.executable, "-B", wf, "check-contract", "--case", str(in_dir / "case.json"), "--result", str(out_dir / "result.json"), "--output-dir", str(out_dir), "--audit", str(work_dir / "audit.json"), "--harness-contract"], capture_output=True, text=True)
        self.assertEqual(p_chk_ok.returncode, 0, p_chk_ok.stdout + p_chk_ok.stderr)

        # Fabricated QA locator must fail render
        qa_bad = work_dir / "qa_bad.json"
        qa_bad.write_text(json.dumps({"questions": [{"question": "Q", "answer": "A", "evidence": [{"unit_id": "P9999-S01", "quote": "fake"}]}]}), encoding="utf-8")
        p_ren_bad = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/render_bilingual.py"), "--units", str(work_dir / "source/units.jsonl"), "--translations", str(work_dir / "translation.jsonl"), "--glossary", str(work_dir / "glossary.csv"), "--audit", str(work_dir / "audit.json"), "--case-id", "demo-case-01", "--source-name", "paper.txt", "--qa-json", str(qa_bad), "--out", str(out_dir / "bilingual_bad.md")], capture_output=True, text=True)
        self.assertEqual(p_ren_bad.returncode, 1)

    def test_check_contract_rejects_missing_declared_field_and_dishonest_status(self):
        out_dir = self.base / "out_chk"
        out_dir.mkdir()
        (out_dir / "bilingual.md").write_text("# Demo\n", encoding="utf-8")
        case_path = self.base / "case.json"
        case_path.write_text(json.dumps({
            "case_id": "c-01",
            "output_contract": {
                "type": "object",
                "required": ["case_id", "status"],
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["partial", "success"]},
                    "optional_note": {"type": "string"},
                },
            },
        }), encoding="utf-8")
        result_path = out_dir / "result.json"
        result_path.write_text(json.dumps({"case_id": "c-01", "status": "success"}), encoding="utf-8")
        audit_path = self.base / "audit_fail.json"
        audit_path.write_text(json.dumps({"passed": False, "complete": False}), encoding="utf-8")
        wf = str(ROOT / "scripts/translation_workflow.py")
        # Fails under --harness-contract (missing optional_note + dishonest success)
        p_fail = subprocess.run([sys.executable, "-B", wf, "check-contract", "--case", str(case_path), "--result", str(result_path), "--output-dir", str(out_dir), "--audit", str(audit_path), "--harness-contract"], capture_output=True, text=True)
        self.assertEqual(p_fail.returncode, 1)
        payload = json.loads(p_fail.stdout)
        self.assertTrue(any("optional_note" in e for e in payload["errors"]))
        self.assertTrue(any("audit" in e for e in payload["errors"]))

    def test_make_batches_resumes_and_carries_previous_context(self):
        u1 = {**self.source, "unit_id": "P0001-S01", "paragraph_id": "P0001", "source": "First paragraph sentence."}
        u2 = {**self.source, "unit_id": "P0002-S01", "paragraph_id": "P0002", "source": "Second paragraph sentence."}
        t1 = {**u1, "status": "translated", "target": "第一段句子。", "translation_note": "ok", "relation_checked": True}
        t2 = {**u2, "status": "pending", "target": ""}
        (self.base / "units.jsonl").write_text(json.dumps(u1) + "\n" + json.dumps(u2) + "\n", encoding="utf-8")
        (self.base / "translation.jsonl").write_text(json.dumps(t1) + "\n" + json.dumps(t2) + "\n", encoding="utf-8")
        wf = str(ROOT / "scripts/translation_workflow.py")
        p = subprocess.run([sys.executable, "-B", wf, "make-batches", "--units", str(self.base / "units.jsonl"), "--glossary", str(self.glossary), "--translations", str(self.base / "translation.jsonl"), "--out-dir", str(self.base / "batches")], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        b1 = json.loads((self.base / "batches/batch_001.json").read_text(encoding="utf-8"))
        self.assertEqual(b1["unit_count"], 1)
        self.assertEqual(b1["units"][0]["unit_id"], "P0002-S01")
        self.assertEqual(b1["previous_context"][0]["target"], "第一段句子。")


if __name__ == "__main__":
    unittest.main(verbosity=2)
