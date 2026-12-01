"""Offline regression tests for scripts/npe.py (stdlib unittest; synthetic inputs only).
Run from the skill root:  python3 -m unittest discover -s tests -v
"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import npe  # noqa: E402
import make_pdf  # noqa: E402

HAS_PDFTOTEXT = shutil.which("pdftotext") is not None
try:
    import pymupdf  # noqa: F401
    HAS_PYMUPDF = True
except ImportError:
    try:
        import fitz  # noqa: F401
        HAS_PYMUPDF = True
    except ImportError:
        HAS_PYMUPDF = False
HAS_PDF_BACKEND = HAS_PDFTOTEXT or HAS_PYMUPDF
TEXT = """Abstract

In adult mice, drug A increased plasma marker X by 15.5 mg relative to vehicle. Drug A reduced marker Y.
These results suggest that A may activate pathway P. No effect was observed in children.

2 Results

X was associated with higher risk of outcome Z (OR 1.8, 95% CI 1.2-2.6).
The rate rose from 10% to 15% after treatment.
"""


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = npe.main(argv)
    try:
        payload = json.loads(out.getvalue()) if out.getvalue().strip() else None
    except ValueError:
        payload = out.getvalue()
    return rc, payload, err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="npe-test-"))
        self.inp = self.tmp / "input"
        self.inp.mkdir()
        self.work = self.tmp / "work"
        self.out = self.tmp / "output" / "result.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_draft(self, claims, **extra):
        d = {"case_id": extra.pop("case_id", None), "claims": claims, "created": "2026-01-01T00:00:00Z"}
        d.update(extra)
        p = self.tmp / "draft.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        return p

    def index_text(self):
        (self.inp / "paper.txt").write_text(TEXT, encoding="utf-8")
        rc, summ, _ = run(["index", "--input", str(self.inp), "--work", str(self.work), "--output", str(self.out)])
        self.assertEqual(rc, 0)
        return summ

    def build(self, draft, case=None):
        argv = ["build", "--draft", str(draft), "--work", str(self.work), "--out", str(self.out)]
        if case:
            argv += ["--case", str(case)]
        rc, rep, err = run(argv)
        full = json.loads((self.work / "result.full.json").read_text(encoding="utf-8"))
        return rc, rep, full


class TestNormalisation(unittest.TestCase):
    def test_numbers_grouping_and_words(self):
        n = npe.numbers_in("10 803 231 items, fifteen servers, 1.5%")
        for v in ("10803231", "15", "1.5"):
            self.assertIn(v, n)

    def test_caption_and_heading_detection(self):
        self.assertTrue(npe.CAPTION_RE.match("Table 2: BLEU scores"))
        self.assertTrue(npe.CAPTION_RE.match("TABLE I C REATORS"))
        self.assertIsNone(npe.CAPTION_RE.match("Table 3 lists the values"))
        self.assertTrue(npe.is_heading("3.1 Encoder and Decoder Stacks"))
        self.assertFalse(npe.is_heading("4.0. This effect is mainly driven by a few large datasets"))
        self.assertFalse(npe.is_heading("28.4 EN-FR"))

    def test_contract_shapes(self):
        self.assertEqual(npe.contract_schema(["a", "b"])["required"], ["a", "b"])
        self.assertIn("claims", npe.contract_schema({"fields": [{"name": "claims", "type": "array"}]})["properties"])
        self.assertIn("status", npe.contract_schema({"status": "string", "claims": "array"})["properties"])


class TestTextPipeline(Base):
    def test_index_creates_locators_and_checkpoint(self):
        summ = self.index_text()
        self.assertTrue(self.out.exists())
        idx = json.loads((self.work / "index" / "src-1.json").read_text(encoding="utf-8"))
        kinds = [p["kind"] for p in idx["pages"][0]["paragraphs"]]
        self.assertIn("heading", kinds)
        self.assertEqual(idx["line_numbering"], "file lines")
        self.assertTrue((self.work / "draft.json").exists())
        self.assertEqual(summ["sources"][0]["source_id"], "src-1")

    def test_build_success_with_exact_locators(self):
        self.index_text()
        d = self.write_draft([{"claim_id": "C1", "statement": "In adult mice, drug A increased plasma marker X by 15.5 mg relative to vehicle.",
                               "subject": "drug A", "predicate": "increases", "object": {"label": "plasma marker X", "value": 15.5, "unit": "mg"},
                               "qualifiers": {"population": "adult mice", "comparator": "vehicle"},
                               "evidence": [{"quote": "In adult mice, drug A increased plasma marker X by 15.5 mg relative to vehicle."}]}])
        rc, rep, full = self.build(d)
        self.assertEqual(rc, 0, rep)
        e = full["claims"][0]["evidence"][0]
        self.assertEqual((e["match"], e["page"], e["line_start"]), ("exact", 1, 3))
        self.assertEqual(full["status"], "success")
        self.assertEqual(full["claims"][0]["confidence"], "high")
        self.assertTrue(full["claims"][0]["np_uri"].startswith(npe.NP_BASE))

    def test_numeric_boundary_rejected(self):
        self.index_text()
        d = self.write_draft([{"statement": "A increased X by 5.5 mg", "subject": "A", "predicate": "increases", "object": "X",
                               "evidence": [{"quote": "5.5 mg relative to vehicle"}]}])
        rc, rep, full = self.build(d)
        self.assertEqual(rc, 4)
        self.assertEqual(full["claims"][0]["evidence"][0]["match"], "not_found")
        self.assertEqual(full["status"], "partial")

    def test_number_not_in_evidence_is_error(self):
        self.index_text()
        d = self.write_draft([{"statement": "Drug A reduced marker Y by 30%.", "subject": "drug A", "predicate": "decreases", "object": "marker Y",
                               "evidence": [{"quote": "Drug A reduced marker Y."}]}])
        rc, rep, full = self.build(d)
        self.assertIn("Q07_number_not_in_evidence", [i["rule"] for i in full["claims"][0]["qc"]])

    def test_ellipsis_and_paraphrase_rejected(self):
        self.index_text()
        d = self.write_draft([{"statement": "A changed X and Y", "subject": "A", "predicate": "regulates", "object": "X",
                               "evidence": [{"quote": "drug A increased ... marker Y"}, {"quote": "Drug A lowered marker Y."}]}])
        rc, rep, full = self.build(d)
        rules = [i["rule"] for i in full["claims"][0]["qc"]]
        self.assertIn("Q05_ellipsis_quote", rules)
        self.assertIn("Q05_quote_not_found", rules)
        self.assertTrue(rep.get("fix_hints_nearest_sentences"))

    def test_semantic_warnings(self):
        self.index_text()
        d = self.write_draft([
            {"claim_id": "H", "statement": "A activates pathway P.", "subject": "A", "predicate": "activates", "object": "pathway P",
             "evidence": [{"quote": "These results suggest that A may activate pathway P."}]},
            {"claim_id": "K", "statement": "X causes outcome Z.", "subject": "X", "predicate": "causes", "object": "outcome Z",
             "evidence": [{"quote": "X was associated with higher risk of outcome Z"}]},
            {"claim_id": "M", "statement": "Drug A increased plasma marker X and reduced marker Y and activated P.", "subject": "drug A",
             "predicate": "increases", "object": "plasma marker X", "evidence": [{"quote": "drug A increased plasma marker X"}]},
            {"claim_id": "U", "statement": "Drug A affects Y.", "subject": "drug A", "predicate": "unknown_rel", "object": "Y",
             "evidence": [{"quote": "Drug A reduced marker Y."}]}])
        rc, rep, full = self.build(d)
        by = {c["claim_id"]: [i["rule"] for i in c["qc"]] for c in full["claims"]}
        self.assertIn("Q09_modality_mismatch", by["H"])
        self.assertEqual(full["claims"][0]["confidence"], "medium")
        self.assertIn("Q10_relation_type_mismatch", by["K"])
        self.assertIn("Q08_compound_claim", by["M"])
        self.assertIn("Q02_unknown_predicate", by["U"])

    def test_indirect_calc_checked(self):
        self.index_text()
        good = {"claim_id": "D1", "statement": "The rate increased by 50% in relative terms.", "evidence_type": "indirect",
                "subject": "rate", "predicate": "increases", "object": {"label": "relative change", "value": 50, "unit": "%"},
                "derivation": "(15-10)/10 = 0.5 -> 50%", "calc": {"expression": "(15-10)/10*100", "result": 50},
                "evidence": [{"quote": "The rate rose from 10% to 15% after treatment."}]}
        bad = dict(good, claim_id="D2", calc={"expression": "(15-10)/10*100", "result": 5})
        rc, rep, full = self.build(self.write_draft([good, bad]))
        by = {c["claim_id"]: [i["rule"] for i in c["qc"]] for c in full["claims"]}
        self.assertNotIn("Q14_calc_mismatch", by["D1"])
        self.assertIn("Q14_calc_mismatch", by["D2"])
        self.assertEqual(full["claims"][0]["confidence"], "medium")

    def test_duplicate_and_value_conflict(self):
        self.index_text()
        c = {"statement": "The rate after treatment was 15%.", "subject": "rate", "predicate": "has_value",
             "object": {"label": "rate after treatment", "value": 15, "unit": "%"}, "evidence": [{"quote": "The rate rose from 10% to 15% after treatment."}]}
        c2 = dict(c, claim_id="C2")
        c3 = dict(c, claim_id="C3", object={"label": "rate after treatment", "value": 10, "unit": "%"}, statement="The rate after treatment was 10%.")
        rc, rep, full = self.build(self.write_draft([dict(c, claim_id="C1"), c2, c3]))
        rules = [i["rule"] for i in full["qc_summary"]["issues"]]
        self.assertIn("Q13_duplicate_claim", rules)
        self.assertIn("R04_value_conflict", rules)

    def test_exports_parse_as_json_and_have_four_graphs(self):
        self.index_text()
        d = self.write_draft([{"statement": "Drug A reduced marker Y.", "subject": "drug A", "predicate": "decreases", "object": "marker Y",
                               "evidence": [{"quote": "Drug A reduced marker Y."}]}], case_id="t-1")
        rc, rep, full = self.build(d)
        trig = (self.out.parent / "nanopubs.trig").read_text(encoding="utf-8")
        for g in ("#Head>", "#assertion>", "#provenance>", "#pubinfo>"):
            self.assertIn(g, trig)
        jl = json.loads((self.out.parent / "nanopubs.jsonld").read_text(encoding="utf-8"))
        self.assertEqual(len(jl), 4)
        lines = (self.out.parent / "claims.jsonl").read_text(encoding="utf-8").strip().splitlines()
        self.assertEqual(json.loads(lines[0])["case_id"], "t-1")
        try:
            import rdflib  # optional: full RDF parse when available
        except ImportError:
            return
        ds = rdflib.Dataset()
        ds.parse(data=trig, format="trig")
        self.assertGreater(len(list(ds.quads())), 20)

    def test_contract_mapping_and_check(self):
        self.index_text()
        case = self.tmp / "case.json"
        case.write_text(json.dumps({"case_id": "c-9", "output_contract": {
            "type": "object", "required": ["case_id", "status", "assertions"], "additionalProperties": False,
            "properties": {"case_id": {"type": "string"}, "status": {"type": "string", "enum": ["completed", "partial", "failed"]},
                           "assertions": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                          "required": ["id", "text", "relation", "evidence_text", "page", "confidence"],
                                          "properties": {"id": {"type": "string"}, "text": {"type": "string"}, "relation": {"type": "string"},
                                                         "evidence_text": {"type": "string"}, "page": {"type": "integer"},
                                                         "confidence": {"type": "number"}}}}}}}), encoding="utf-8")
        d = self.write_draft([{"statement": "Drug A reduced marker Y.", "subject": "drug A", "predicate": "decreases", "object": "marker Y",
                               "evidence": [{"quote": "Drug A reduced marker Y."}]}])
        rc, rep, full = self.build(d, case)
        self.assertEqual(rc, 0, rep)
        res = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual(set(res), {"case_id", "status", "assertions"})
        self.assertEqual(res["status"], "completed")
        self.assertEqual(res["assertions"][0]["evidence_text"], "Drug A reduced marker Y.")
        self.assertEqual(res["assertions"][0]["page"], 1)
        rc, rep, _ = run(["check", "--result", str(self.out), "--case", str(case), "--work", str(self.work)])
        self.assertEqual(rc, 0, rep)

    def test_case_id_mismatch_is_input_error(self):
        self.index_text()
        case = self.tmp / "case.json"
        case.write_text(json.dumps({"case_id": "real"}), encoding="utf-8")
        rc, rep, err = run(["build", "--draft", str(self.write_draft([], case_id="other")), "--case", str(case),
                            "--work", str(self.work), "--out", str(self.out)])
        self.assertEqual(rc, 2)

    def test_embedded_case_text_becomes_source(self):
        case = self.tmp / "case.json"
        case.write_text(json.dumps({"case_id": "emb", "paragraph": TEXT * 2}), encoding="utf-8")
        rc, summ, _ = run(["index", "--case", str(case), "--work", str(self.work), "--output", str(self.out)])
        self.assertEqual(rc, 0)
        self.assertTrue(any("case." in s["file_name"] for s in summ["sources"]))


class TestFailureModes(Base):
    def test_no_input_found(self):
        rc, summ, _ = run(["index", "--input", str(self.inp), "--work", str(self.work), "--output", str(self.out)])
        self.assertEqual(rc, 3)
        self.assertIn("ATTENTION", summ)

    def test_build_without_index(self):
        rc, _, err = run(["build", "--draft", str(self.write_draft([])), "--work", str(self.work), "--out", str(self.out)])
        self.assertEqual(rc, 2)
        self.assertIn("index", err)

    def test_invalid_draft_json(self):
        self.index_text()
        p = self.tmp / "bad.json"
        p.write_text("{not json", encoding="utf-8")
        rc, _, err = run(["build", "--draft", str(p), "--work", str(self.work), "--out", str(self.out)])
        self.assertEqual(rc, 2)

    def test_not_reported_needs_scope_and_refused(self):
        self.index_text()
        d = self.write_draft([{"statement": "Dose 2 effect", "subject": "A", "predicate": "increases", "object": "X",
                               "evidence_type": "none", "verdict": "not_reported"}], refused=None)
        rc, rep, full = self.build(d)
        self.assertIn("Q04_scope_missing", [i["rule"] for i in full["claims"][0]["qc"]])
        rc, rep, full = self.build(self.write_draft([], refused="task asks for medical advice beyond the material"))
        self.assertEqual(full["status"], "refused")


@unittest.skipUnless(HAS_PDF_BACKEND, "neither pdftotext nor PyMuPDF is installed")
class TestPdf(Base):
    def test_text_pdf_page_locators_and_caption(self):
        (self.inp / "p.pdf").write_bytes(make_pdf.text_pdf([["Results", "Drug A increased marker X by 15.5 mg in mice.", "", "Table 1: Values of X in mice"],
                                                            ["Second page states that Y was not changed."]]))
        rc, summ, _ = run(["index", "--input", str(self.inp), "--work", str(self.work), "--output", str(self.out)])
        self.assertEqual(rc, 0)
        # Auto-layout creates src-1L when Table 1 is detected (works on both pdftotext and PyMuPDF!)
        self.assertTrue(any(s["source_id"] == "src-1L" for s in summ["sources"]))
        d = self.write_draft([{"statement": "Y was not changed.", "subject": "Y", "predicate": "has_property", "object": "changed",
                               "polarity": "negative", "evidence": [{"quote": "Y was not changed."}]},
                              {"statement": "Table 1 reports values of X in mice.", "subject": "Table 1", "predicate": "has_property", "object": "values of X",
                               "claim_kind": "metadata", "evidence": [{"quote": "Table 1: Values of X in mice"}]}])
        rc, rep, full = self.build(d)
        e0, e1 = full["claims"][0]["evidence"][0], full["claims"][1]["evidence"][0]
        self.assertEqual(e0["page"], 2)
        self.assertEqual(e1.get("table"), "Table 1")
        # Anti-forgery check with --reextract passes on clean index, fails if index is tampered!
        rc_ok, rep_ok, _ = run(["check", "--result", str(self.out), "--work", str(self.work), "--reextract"])
        self.assertEqual(rc_ok, 0, rep_ok)
        self.assertGreaterEqual(rep_ok["original_sources_verified"], 1)
        idx_p = self.work / "index" / "src-1.json"
        idx_data = json.loads(idx_p.read_text(encoding="utf-8"))
        idx_data["pages"][0]["text"] += "\nFabricated sentence."
        idx_p.write_text(json.dumps(idx_data), encoding="utf-8")
        rc_tamper, rep_tamper, _ = run(["check", "--result", str(self.out), "--work", str(self.work), "--reextract"])
        self.assertEqual(rc_tamper, 4)
        self.assertTrue(rep_tamper["origin_verification_failures"])

    def test_scanned_pdf_is_flagged_and_rendered_when_requested(self):
        (self.inp / "scan.pdf").write_bytes(make_pdf.image_pdf(2))
        rc, summ, _ = run(["index", "--input", str(self.inp), "--work", str(self.work), "--output", str(self.out), "--render-suspect"])
        self.assertEqual(rc, 3)
        self.assertIn("ATTENTION", summ)
        if HAS_PYMUPDF:
            self.assertEqual(len(summ["sources"][0].get("rendered_pages") or []), 2)
            self.assertTrue(Path(summ["sources"][0]["rendered_pages"][0]["png"]).is_file())
        rc, rep, full = self.build(self.write_draft([]))
        self.assertIn(full["status"], ("partial", "undeterminable"))
        self.assertIn("R01_source_unreadable", [i["rule"] for i in full["qc_summary"]["issues"]])

    def test_quote_across_page_break(self):
        (self.inp / "x.pdf").write_bytes(make_pdf.text_pdf([["The effect of drug A on marker X was"], ["strongly positive in all cohorts."]]))
        run(["index", "--input", str(self.inp), "--work", str(self.work), "--output", str(self.out)])
        rc, rep, full = self.build(self.write_draft([{"statement": "Drug A had a strongly positive effect on marker X.", "subject": "drug A",
                                                       "predicate": "increases", "object": "marker X",
                                                       "evidence": [{"quote": "marker X was strongly positive"}]}]))
        e = full["claims"][0]["evidence"][0]
        self.assertEqual((e["page"], e.get("page_end")), (1, 2))


class TestV6Enhancements(Base):
    def test_safe_ast_calc_rejects_exponent_dos(self):
        self.index_text()
        bad = {"claim_id": "DOS", "statement": "Rate changed.", "evidence_type": "indirect",
               "subject": "rate", "predicate": "increases", "object": "rate",
               "derivation": "bad pow", "calc": {"expression": "9**9**9", "result": 1},
               "evidence": [{"quote": "The rate rose from 10% to 15% after treatment."}]}
        rc, rep, full = self.build(self.write_draft([bad]))
        self.assertEqual(rc, 4)
        self.assertIn("Q14_calc_invalid", [i["rule"] for i in full["claims"][0]["qc"]])

    def test_new_qc_rules_anaphora_negated_pred_nonsig_and_directional_conflict(self):
        (self.inp / "paper.txt").write_text(
            "Results\n\n"
            "Groups C and D did not differ significantly in outcome W (p = 0.42).\n"
            "Under condition C1, Agent K increased Signal S. In replicate 2 under condition C1, Agent K decreased Signal S.\n"
            "In mice, Drug A increased marker X by 20%.\n",
            encoding="utf-8",
        )
        run(["index", "--input", str(self.inp), "--work", str(self.work), "--output", str(self.out)])
        d = self.write_draft([
            {"claim_id": "A1", "statement": "It increased marker X by 20% in mice.", "subject": "It", "predicate": "increases",
             "object": {"label": "marker X", "value": 20, "unit": "%"}, "evidence": [{"quote": "In mice, Drug A increased marker X by 20%."}]},
            {"claim_id": "N1", "statement": "Groups C and D are equal in outcome W (p = 0.42).", "subject": "Group C", "predicate": "equal_to",
             "object": "Group D", "qualifiers": {"comparator": "Group D"},
             "evidence": [{"quote": "Groups C and D did not differ significantly in outcome W (p = 0.42)."}]},
            {"claim_id": "P1", "statement": "Group C did not differ from Group D.", "subject": "Group C", "predicate": "does_not_differ",
             "object": "Group D", "polarity": "negative",
             "evidence": [{"quote": "Groups C and D did not differ significantly in outcome W (p = 0.42)."}]},
            {"claim_id": "K1", "statement": "Under condition C1, Agent K increased Signal S.", "subject": "Agent K", "predicate": "increases",
             "object": "Signal S", "qualifiers": {"condition": "C1"},
             "evidence": [{"quote": "Under condition C1, Agent K increased Signal S."}]},
            {"claim_id": "K2", "statement": "Under condition C1, Agent K decreased Signal S.", "subject": "Agent K", "predicate": "decreases",
             "object": "Signal S", "qualifiers": {"condition": "C1"},
             "evidence": [{"quote": "In replicate 2 under condition C1, Agent K decreased Signal S."}]},
        ])
        rc, rep, full = self.build(d)
        by = {c["claim_id"]: [i["rule"] for i in c["qc"]] for c in full["claims"]}
        self.assertIn("Q03_unresolved_anaphora", by["A1"])
        self.assertIn("Q10_nonsignificance_as_equivalence", by["N1"])
        self.assertIn("Q02_negated_predicate", by["P1"])
        all_rules = [i["rule"] for i in full["qc_summary"]["issues"]]
        self.assertIn("R05_directional_conflict", all_rules)

    def test_chinese_embedded_case_text_and_bilingual_qc(self):
        zh_text = (
            "摘要\n\n"
            "本研究在成年小鼠模型中评估了化合物甲对血浆标志物乙的影响，实验显示化合物甲使血浆标志物乙较对照组升高了20%。"
            "同时结果提示蛋白丙可能激活信号通路丁，但受限于体外实验条件尚未证实因果机制。"
            "在儿童队列中未观察到药物戊的显著效应，且两组差异无统计学显著性，后续仍需扩大样本量验证上述初步发现。"
        )
        case = self.tmp / "case_zh.json"
        case.write_text(json.dumps({"case_id": "zh-1", "passage": zh_text}, ensure_ascii=False), encoding="utf-8")
        rc, summ, _ = run(["index", "--case", str(case), "--work", str(self.work), "--output", str(self.out)])
        self.assertEqual(rc, 0, summ)
        self.assertTrue(any("case." in s["file_name"] for s in summ["sources"]))
        d = self.write_draft([
            {"claim_id": "Z1", "statement": "蛋白丙激活信号通路丁。", "subject": "蛋白丙", "predicate": "activates",
             "object": "信号通路丁", "modality": "asserted",
             "evidence": [{"quote": "结果提示蛋白丙可能激活信号通路丁"}]},
        ], case_id="zh-1")
        rc, rep, full = self.build(d, case)
        self.assertIn("Q09_modality_mismatch", [i["rule"] for i in full["claims"][0]["qc"]])

    def test_table_cell_digit_merge_rejected(self):
        (self.inp / "tbl.txt").write_text("Table 1\nColA   ColB\n1   5.5 mg\n", encoding="utf-8")
        run(["index", "--input", str(self.inp), "--work", str(self.work), "--output", str(self.out)])
        d = self.write_draft([{"statement": "Value was 15.5 mg.", "subject": "ColA", "predicate": "has_value",
                               "object": {"label": "mass", "value": 15.5, "unit": "mg"},
                               "evidence": [{"quote": "15.5 mg"}]}])
        rc, rep, full = self.build(d)
        self.assertEqual(rc, 4)
        self.assertEqual(full["claims"][0]["evidence"][0]["match"], "not_found")

    def test_harness_contract_verification_targets_4graph_mapping_and_checkpoint_rejection(self):
        self.index_text()
        case = self.tmp / "case_4g.json"
        case.write_text(json.dumps({
            "case_id": "np-4g",
            "output_contract": {
                "type": "object",
                "additionalProperties": False,
                "required": ["case_id", "status", "nanopublications"],
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string"},
                    "optional_note": {"type": ["string", "null"]},
                    "nanopublications": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "required": ["assertion", "provenance", "pubinfo"],
                            "properties": {
                                "assertion": {"type": "object", "required": ["statement", "predicate"]},
                                "provenance": {"type": "object", "required": ["evidence"]},
                                "pubinfo": {"type": "object", "required": ["np_uri"]},
                            },
                        },
                    },
                },
            },
        }), encoding="utf-8")
        # Uncleaned checkpoint must be rejected by check!
        run(["index", "--case", str(case), "--input", str(self.inp), "--work", str(self.work), "--output", str(self.tmp / "chk.json")])
        rc_chk, rep_chk, _ = run(["check", "--harness-contract", "--case", str(case), "--result", str(self.tmp / "chk.json"), "--work", str(self.work)])
        self.assertEqual(rc_chk, 5)
        self.assertTrue(any("checkpoint" in x for x in rep_chk["contract_issues"]))

        # Build with --harness-contract and --verification-targets
        targets = self.tmp / "targets.json"
        targets.write_text(json.dumps([{"target_id": "T1", "statement": "Drug A reduced marker Y."}]), encoding="utf-8")
        d = self.write_draft([{
            "claim_id": "C1", "target_id": "T1", "statement": "Drug A reduced marker Y.",
            "subject": "drug A", "predicate": "decreases", "object": "marker Y",
            "verdict": "supported", "evidence": [{"quote": "Drug A reduced marker Y."}],
        }], case_id="np-4g")
        rc, rep, _ = run([
            "build", "--harness-contract", "--verification-targets", str(targets),
            "--case", str(case), "--draft", str(d), "--work", str(self.work), "--out", str(self.out),
        ])
        self.assertEqual(rc, 0, rep)
        res = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertIn("optional_note", res)  # harness-contract retained optional top-level property
        np0 = res["nanopublications"][0]
        self.assertEqual(np0["assertion"]["predicate"], "decreases")
        self.assertTrue(np0["provenance"]["evidence"])
        self.assertTrue(np0["pubinfo"]["np_uri"].startswith(npe.NP_BASE))
        # Verify enriched exports exist (TriG with oa:TextQuoteSelector + eco:, JSON-LD, JSONL, CSV, Markdown)
        trig = (self.out.parent / "nanopubs.trig").read_text(encoding="utf-8")
        self.assertIn("oa:TextQuoteSelector", trig)
        self.assertIn("eco:0000302", trig)
        self.assertIn("cito:citesAsEvidence", trig)
        self.assertTrue((self.out.parent / "claims.csv").is_file())
        self.assertTrue((self.out.parent / "audit-report.md").is_file())
        # Check passes cleanly
        rc_c, rep_c, _ = run([
            "check", "--harness-contract", "--verification-targets", str(targets),
            "--case", str(case), "--result", str(self.out), "--work", str(self.work),
        ])
        self.assertEqual(rc_c, 0, rep_c)
        # Altered verification target statement must fail!
        d_bad = self.write_draft([{
            "claim_id": "C1", "target_id": "T1", "statement": "Drug A changed marker Y.",
            "subject": "drug A", "predicate": "decreases", "object": "marker Y",
            "verdict": "supported", "evidence": [{"quote": "Drug A reduced marker Y."}],
        }], case_id="np-4g")
        rc_b, rep_b, _ = run([
            "build", "--harness-contract", "--verification-targets", str(targets),
            "--case", str(case), "--draft", str(d_bad), "--work", str(self.work), "--out", str(self.out),
        ])
        self.assertEqual(rc_b, 4)
        self.assertTrue(any(e["rule"] == "Q15_target_altered" for e in rep_b["errors"]))


if __name__ == "__main__":
    unittest.main()
