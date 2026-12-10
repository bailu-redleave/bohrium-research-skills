#!/usr/bin/env python3
"""Comprehensive unit & integration tests for Citation Integrity v3.0."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

SKILL_DIR = Path(__file__).resolve().parent.parent
CLI = SKILL_DIR / "scripts" / "citation_manager.py"
EXAMPLES = SKILL_DIR / "examples"


def run_cli(*args: str, expected: int = 0) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        [sys.executable, "-B", str(CLI), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != expected:
        raise AssertionError(
            f"CLI exit {proc.returncode} != {expected}\nCMD: {args}\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
        )
    return proc


def build_test_docx(path: Path, include_zotero_field: bool = False) -> None:
    """Create a minimal valid DOCX with split runs, superscript, table, footnote, and styles."""
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    zotero_xml = (
        f'<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>'
        f'<w:r><w:instrText> ADDIN ZOTERO_ITEM CSL_CITATION </w:instrText></w:r>'
        f'<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>'
        if include_zotero_field else ""
    )
    doc_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{w}">
  <w:body>
    <w:p>
      <w:r><w:t xml:space="preserve">First claim uses split superscript </w:t></w:r>
      <w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>[</w:t></w:r>
      <w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>2</w:t></w:r>
      <w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>, 1]</w:t></w:r>
      <w:r><w:t>.</w:t></w:r>
    </w:p>
    <w:tbl>
      <w:tr><w:tc><w:p><w:r><w:t>Table benchmark [3]</w:t></w:r></w:p></w:tc></w:tr>
    </w:tbl>
    {zotero_xml}
    <w:p><w:r><w:t>References</w:t></w:r></w:p>
    <w:p><w:r><w:t>[1] Alpha Author. Alpha Title. </w:t></w:r><w:r><w:rPr><w:i/></w:rPr><w:t>Journal A</w:t></w:r><w:r><w:t>, 2021.</w:t></w:r></w:p>
    <w:p><w:r><w:t>[2] Beta Author. Beta Title. </w:t></w:r><w:r><w:rPr><w:i/></w:rPr><w:t>Journal B</w:t></w:r><w:r><w:t>, 2022.</w:t></w:r></w:p>
    <w:p><w:r><w:t>[3] Gamma Author. Gamma Title. </w:t></w:r><w:r><w:rPr><w:i/></w:rPr><w:t>Journal C</w:t></w:r><w:r><w:t>, 2023.</w:t></w:r></w:p>
  </w:body>
</w:document>'''
    foot_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:footnotes xmlns:w="{w}">
  <w:footnote w:id="1"><w:p><w:r><w:t>Footnote also cites [2].</w:t></w:r></w:p></w:footnote>
</w:footnotes>'''
    styles_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="{w}"/>'''
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml.encode("utf-8"))
        zf.writestr("word/footnotes.xml", foot_xml.encode("utf-8"))
        zf.writestr("word/styles.xml", styles_xml.encode("utf-8"))


class TestCitationManager(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # 1. Multi-format library parsers + source_id load-order invariance
    def test_multiformat_parsers_and_source_id_invariance(self) -> None:
        bib = self.tmp / "a.bib"
        bib.write_text(
            '@string{jn = "Nature"}\n'
            '@article{k1,\n'
            '  author = {M{\\"u}ller, Hans and Smith, Jane},\n'
            '  title = {Quantum {Catalysis} Review},\n'
            '  journal = jn # " Chemistry",\n'
            '  year = {2023},\n'
            '  volume = {15},\n'
            '  pages = {100--112},\n'
            '  doi = {10.1038/s41557-023-0001},\n'
            '  note = unknown_macro\n'
            '}\n',
            encoding="utf-8",
        )
        ris = self.tmp / "b.ris"
        ris.write_text(
            "TY  - JOUR\nID  - ris1\nAU  - Doe, Alice\nTI  - Polymer Folding\n"
            "JF  - Macromolecules\nPY  - 2022\nVL  - 55\nIS  - 2\nSP  - 410\nEP  - 420\n"
            "DO  - 10.1021/acs.macromol.2c0001\nER  - \n",
            encoding="utf-8",
        )
        cnki = self.tmp / "cnki.txt"
        cnki.write_text(
            "RT Journal Article\nA1 张伟;李明;\nT1 深度学习催化预测\nJF 化学学报\n"
            "YR 2024\nVO 82\nIS 4\nOP 300-310\nDO 10.6023/A24010001\nDS CNKI\n",
            encoding="utf-8",
        )
        nbib = self.tmp / "pub.nbib"
        nbib.write_text(
            "PMID- 38123456\nTI  - Single-cell atlas of lung regeneration.\n"
            "FAU - Chen, Bo\nJT  - Cell\nDP  - 2024\nVI  - 187\nIP  - 1\nPG  - 50-65\n"
            "LID - 10.1016/j.cell.2024.0001 [doi]\n",
            encoding="utf-8",
        )
        enxml = self.tmp / "endnote.xml"
        enxml.write_text(
            "<xml><records><record><rec-number>7</rec-number><ref-type name='Journal Article'>17</ref-type>"
            "<contributors><authors><author>Lee, Min</author></authors></contributors>"
            "<titles><title>Battery Electrolytes</title></titles>"
            "<periodical><full-title>Joule</full-title></periodical>"
            "<dates><year>2023</year></dates><volume>7</volume><pages>12-25</pages>"
            "</record></records></xml>",
            encoding="utf-8",
        )
        csv_lib = self.tmp / "table.csv"
        csv_lib.write_text(
            "key,title,author,year,journal,volume,pages,doi\n"
            'csv1,"Catalyst Kinetics","Wang, Qi",2021,"ACS Catalysis",11,200-210,10.1021/acscatal.1c0001\n',
            encoding="utf-8",
        )

        out1 = self.tmp / "audit1.json"
        out2 = self.tmp / "audit2.json"
        run_cli(
            "audit",
            "--library", str(bib), "--library", str(ris), "--library", str(cnki),
            "--library", str(nbib), "--library", str(enxml), "--library", str(csv_lib),
            "--output", str(out1),
        )
        # Reversed order -> source_ids must stay identical!
        run_cli(
            "audit",
            "--library", str(csv_lib), "--library", str(enxml), "--library", str(nbib),
            "--library", str(cnki), "--library", str(ris), "--library", str(bib),
            "--output", str(out2),
        )
        r1 = json.loads(out1.read_text(encoding="utf-8"))
        r2 = json.loads(out2.read_text(encoding="utf-8"))
        self.assertEqual(6, len(r1["records"]))
        sids1 = {r["key"]: r["source_id"] for r in r1["records"]}
        sids2 = {r["key"]: r["source_id"] for r in r2["records"]}
        self.assertEqual(sids1, sids2)
        k1 = next(r for r in r1["records"] if r["key"] == "k1")
        self.assertEqual("Nature Chemistry", k1["container"])
        self.assertIn("Müller", k1["first_author_full"])
        self.assertEqual(1, len(k1["unresolved_fields"]))

    # 2. Multi-signal dedup: bilingual, preprint vs published, homonym guard, clique check
    def test_dedup_bilingual_preprint_homonym_and_clique(self) -> None:
        lib = self.tmp / "mixed.bib"
        lib.write_text(
            "@article{pub1,\n"
            "  author={Zhang, Wei and Li, Ming},\n"
            "  title={Graph Neural Networks for Catalysis},\n"
            "  journal={Nature Catalysis}, year={2024}, volume={7}, number={2}, pages={100-115},\n"
            "  doi={10.1038/s41929-024-0001}\n}\n"
            "@misc{pre1,\n"
            "  author={Zhang, Wei and Li, Ming},\n"
            "  title={Graph Neural Networks for Catalysis},\n"
            "  journal={arXiv preprint arXiv:2308.09999}, year={2023},\n"
            "  doi={10.48550/arXiv.2308.09999}\n}\n"
            "@article{zh_same_vol_no_doi,\n"
            "  author={张伟 and 李明},\n"
            "  title={用于催化的图神经网络},\n"
            "  journal={催化进展}, year={2024}, volume={7}, number={2}, pages={100-115}\n}\n"
            "@article{homonym_diff_person,\n"
            "  author={Zhang, Wen and Zhao, Kai},\n"
            "  title={Graph Neural Networks for Catalysis},\n"
            "  journal={ChemRxiv Notes}, year={2024}\n}\n"
            "@article{exact_dup_a,\n"
            "  author={Smith, John}, title={Solar Fuel Conversion}, journal={Science}, year={2022},\n"
            "  doi={10.1126/science.abc1234}\n}\n"
            "@article{exact_dup_b,\n"
            "  author={Smith, J.}, title={Solar Fuel Conversion}, journal={Science}, year={2022},\n"
            "  volume={375}, pages={10-15}, doi={https://doi.org/10.1126/science.abc1234}\n}\n",
            encoding="utf-8",
        )
        audit_out = self.tmp / "dup_audit.json"
        run_cli("audit", "--library", str(lib), "--output", str(audit_out))
        dup = json.loads(audit_out.read_text(encoding="utf-8"))["duplicates"]
        self.assertEqual(1, dup["summary"]["automatic_cluster_count"])
        self.assertGreaterEqual(dup["summary"]["preprint_vs_published_candidates"], 1)
        self.assertGreaterEqual(dup["summary"]["bilingual_candidates"], 1)
        # Ensure homonym Zhang, Wen was NOT auto-merged with Zhang, Wei!
        auto_members = [set(c["member_record_ids"]) for c in dup["automatic_clusters"]]
        self.assertNotIn({"r0001", "r0004"}, auto_members)

        # Execute merge preserving preprint DOI + arXiv + bilingual alt_title
        merged_bib = self.tmp / "clean.bib"
        dedup_rep = self.tmp / "dedup_report.json"
        run_cli(
            "dedup", "--library", str(lib),
            "--merge", "pre1=pub1",
            "--merge", "zh_same_vol_no_doi=pub1",
            "--output-library", str(merged_bib),
            "--report", str(dedup_rep),
        )
        rep = json.loads(dedup_rep.read_text(encoding="utf-8"))
        self.assertEqual(2, rep["summary"]["merged_clusters"])
        self.assertEqual(3, rep["summary"]["canonical_records"])
        pub_cluster = next(c for c in rep["merged_clusters"] if c["primary_key"] == "pub1")
        self.assertIn("2308.09999", pub_cluster["preserved_identifiers"]["arxiv_ids"])
        self.assertIn("10.48550/arxiv.2308.09999", pub_cluster["preserved_identifiers"]["preprint_dois"])
        self.assertIn("用于催化的图神经网络", pub_cluster["alternate_titles"])

    # 3. Publication-grade formatting (GB/T 7714-2015, APA 7 with 2020a/b, IEEE, RIS, CSL-JSON)
    def test_format_refs_gbt7714_apa7_ieee(self) -> None:
        lib = self.tmp / "fmt.bib"
        lib.write_text(
            "@article{a1, author={Vaswani, Ashish and Shazeer, Noam and Parmar, Niki and Uszkoreit, Jakob},\n"
            "  title={Attention is all you need}, journal={NeurIPS}, year={2020}, volume={33}, number={1}, pages={1-12},\n"
            "  doi={10.1000/a1}}\n"
            "@article{a2, author={Vaswani, Ashish and Doe, Jane},\n"
            "  title={Scaling transformers efficiently}, journal={Nature}, year={2020}, volume={580}, pages={20-28},\n"
            "  doi={10.1000/a2}}\n"
            "@article{zh1, author={张三 and 李四 and 王五 and 赵六},\n"
            "  title={中文学术引用规范研究}, journal={中国科学}, year={2023}, volume={53}, number={4}, pages={512-520}}\n"
            "@inproceedings{conf1, author={Lin, Wei}, title={Fast Indexing}, booktitle={Proc. SIGMOD}, year={2021}, address={New York}, publisher={ACM}, pages={45-56}}\n",
            encoding="utf-8",
        )
        gbt_out = self.tmp / "gbt.md"
        gbt_rep = self.tmp / "gbt_rep.json"
        run_cli("format-refs", "--library", str(lib), "--style", "gbt7714", "--output", str(gbt_out), "--report", str(gbt_rep))
        gbt_txt = gbt_out.read_text(encoding="utf-8")
        self.assertIn("VASWANI A, SHAZEER N, PARMAR N, et al.", gbt_txt)
        self.assertIn("张三, 李四, 王五, 等.", gbt_txt)
        self.assertIn("[C]//Proc. SIGMOD.", gbt_txt)

        apa_out = self.tmp / "apa.md"
        apa_rep = self.tmp / "apa_rep.json"
        run_cli("format-refs", "--library", str(lib), "--style", "apa7", "--output", str(apa_out), "--report", str(apa_rep))
        apa_txt = apa_out.read_text(encoding="utf-8")
        self.assertIn("(2020a).", apa_txt)
        self.assertIn("(2020b).", apa_txt)
        self.assertIn("https://doi.org/10.1000/a1", apa_txt)
        self.assertNotIn("https://doi.org/10.1000/a1.", apa_txt)  # APA 7: no trailing period after DOI

    # 4. Protected regions, TeX page numbers, superscripts, placement diagnostics, atomic renumber & idempotency
    def test_manuscript_protected_regions_placement_and_renumber(self) -> None:
        ms = self.tmp / "paper.md"
        ms.write_text(
            "---\ntitle: Test [99]\n---\n\n"
            "## 1. Introduction\n\n"
            "Previous studies showed that catalyst lifetime improved by 45% under low pressure.\n\n"
            "Our results show a 12% gain in Table 1.\n\n"
            "First claim uses superscript$^{[3]}$ and code `[99]` and math $x[99] + 1$ and fullwidth［1］.\n"
            "Second line cites same ref twice [2] and again [2] plus duplicate [4].\n"
            "Sentence one explains background. Sentence two gives context. Sentence three wraps up[1,2,3].\n\n"
            "```python\nval = arr[88]\n```\n\n"
            "## 5. 参考文献\n\n"
            "[1] First ref.\n"
            "[2] Second ref.\n"
            "[3] Third ref.\n"
            "[4] Duplicate of second ref.\n\n"
            "## Appendix A\n\n"
            "Appendix also refers to <sup>[3,1]</sup>.\n",
            encoding="utf-8",
        )
        audit_out = self.tmp / "ms_audit.json"
        run_cli("audit", "--manuscript", str(ms), "--output", str(audit_out))
        rep = json.loads(audit_out.read_text(encoding="utf-8"))
        # Protected [99] and [88] must NOT appear as dangling!
        self.assertEqual(0, rep["summary"]["error_count"])
        pw_codes = {w["code"] for w in rep["placement_warnings"]}
        self.assertIn("paragraph_end_citation_dump", pw_codes)
        self.assertIn("uncited_claim_candidate", pw_codes)
        # Ensure author self-result ("Our results show...") was NOT flagged as uncited!
        uncited_sents = [w["sentence"] for w in rep["placement_warnings"] if w["code"] == "uncited_claim_candidate"]
        self.assertFalse(any("Our results" in s for s in uncited_sents))

        # Renumber with merge 4=2
        ren_out = self.tmp / "paper_ren.md"
        map_out = self.tmp / "num_map.json"
        run_cli("renumber", "--manuscript", str(ms), "--output", str(ren_out), "--mapping", str(map_out), "--merge-label", "4=2")
        txt = ren_out.read_text(encoding="utf-8")
        self.assertIn("$^{[1]}$", txt)
        self.assertIn("［2］", txt)
        self.assertIn("<sup>[1,2]</sup>", txt)  # Appendix synchronized!
        self.assertIn("`[99]`", txt)
        self.assertIn("val = arr[88]", txt)

        # Idempotency check on second run
        ren_out2 = self.tmp / "paper_ren2.md"
        map_out2 = self.tmp / "num_map2.json"
        run_cli("renumber", "--manuscript", str(ren_out), "--output", str(ren_out2), "--mapping", str(map_out2))
        self.assertEqual(ren_out.read_bytes(), ren_out2.read_bytes())

    # 5. TeX BibLaTeX page-arg masking + --key-merge + \bibitem reordering
    def test_tex_biblatex_and_key_merge(self) -> None:
        tex = self.tmp / "draft.tex"
        tex.write_text(
            "% Comment with \\cite{ghost} and [99]\n"
            "First \\parencites[18]{beta_dup}[27]{alpha}. Next \\cite{beta}.\n"
            "\\begin{thebibliography}{9}\n"
            "\\bibitem{alpha} Alpha work.\n"
            "\\bibitem{beta} Beta work.\n"
            "\\bibitem{beta_dup} Beta duplicate.\n"
            "\\end{thebibliography}\n",
            encoding="utf-8",
        )
        out_tex = self.tmp / "final.tex"
        out_map = self.tmp / "tex_map.json"
        run_cli("renumber", "--manuscript", str(tex), "--output", str(out_tex), "--mapping", str(out_map), "--key-merge", "beta_dup=beta")
        final_txt = out_tex.read_text(encoding="utf-8")
        self.assertIn(r"\parencites[18]{beta}[27]{alpha}", final_txt)
        self.assertNotIn(r"\bibitem{beta_dup}", final_txt)
        # beta appeared first -> \bibitem{beta} comes before \bibitem{alpha}
        self.assertLess(final_txt.find(r"\bibitem{beta}"), final_txt.find(r"\bibitem{alpha}"))

    # 6. Native XML-preserving DOCX renumbering (split runs + superscript + table + footnote + Zotero guard)
    def test_docx_native_xml_renumber_and_field_guard(self) -> None:
        docx_in = self.tmp / "in.docx"
        docx_out = self.tmp / "out.docx"
        docx_out2 = self.tmp / "out2.docx"
        map1 = self.tmp / "docx_map1.json"
        map2 = self.tmp / "docx_map2.json"
        build_test_docx(docx_in, include_zotero_field=False)

        run_cli("renumber", "--manuscript", str(docx_in), "--output", str(docx_out), "--mapping", str(map1))
        # Re-audit updated DOCX: zero errors, continuous 1..3 in first-appearance order (old 2->1, 1->2, 3->3)!
        audit_docx = self.tmp / "docx_audit.json"
        run_cli("audit", "--manuscript", str(docx_out), "--output", str(audit_docx))
        rep = json.loads(audit_docx.read_text(encoding="utf-8"))
        self.assertEqual(0, rep["summary"]["error_count"])
        self.assertEqual(["1", "2", "3"], rep["first_appearance_numeric_labels"])

        # Verify superscript, italic, footnote, table, and untouched styles.xml survived!
        with zipfile.ZipFile(docx_out) as zf:
            doc_str = zf.read("word/document.xml").decode("utf-8")
            foot_str = zf.read("word/footnotes.xml").decode("utf-8")
            self.assertIn('vertAlign', doc_str)
            self.assertIn('[1,2]', doc_str)
            self.assertIn('Footnote also cites [1].', foot_str)
            self.assertIn('[1] Beta Author.', doc_str)
            self.assertIn('word/styles.xml', zf.namelist())

        # Verify idempotency on DOCX
        run_cli("renumber", "--manuscript", str(docx_out), "--output", str(docx_out2), "--mapping", str(map2))
        self.assertEqual(0, json.loads(map2.read_text(encoding="utf-8"))["change_count"])

        # Verify dynamic Zotero field is safely refused instead of corrupted
        docx_zot = self.tmp / "zotero.docx"
        build_test_docx(docx_zot, include_zotero_field=True)
        run_cli("renumber", "--manuscript", str(docx_zot), "--output", str(self.tmp / "zot_out.docx"), "--mapping", str(self.tmp / "zot_map.json"), expected=2)

    # 7. Anti-source-swap, same-line repeat, metadata_only block, and local evidence numeric mismatch
    def test_citation_map_anti_swap_and_evidence_brief(self) -> None:
        ms = self.tmp / "m.md"
        ms.write_text(
            "Line with repeat [1] and [2] and again [1] reporting 32% gain.\n\n"
            "## References\n\n"
            "[1] Zhang W. Equivariant Graph Neural Networks for Heterogeneous Catalysis. 2024. DOI: 10.1021/acs.jctc.2024.0012.\n"
            "[2] Doe A. Active Learning in Density Functional Theory Screening. 2023. DOI: 10.1016/j.commatsci.2023.111940.\n",
            encoding="utf-8",
        )
        inv = self.tmp / "inv.json"
        run_cli("audit", "--manuscript", str(ms), "--library", str(EXAMPLES / "library_en.bib"), "--output", str(inv))
        inv_data = json.loads(inv.read_text(encoding="utf-8"))
        slots = inv_data["citation_slots"]
        self.assertEqual(3, len(slots))
        sid_1 = slots[0]["candidate_source_ids"][0]
        sid_2 = slots[1]["candidate_source_ids"][0]
        self.assertNotEqual(sid_1, sid_2)

        # Valid map passes
        good_map = self.tmp / "good_map.json"
        good_rows = [
            {
                "citation_id": s["citation_id"],
                "manuscript_locator": s["locator"],
                "new_label": s["label"],
                "source_id": s["candidate_source_ids"][0],
                "claim_text": "中文跨语言论断描述催化剂性能",
                "claim_support": "supported",
                "evidence_level": "fulltext",
                "source_locator": "paper.txt:line 5",
                "rationale": "Verified in full text.",
            }
            for s in slots
        ]
        good_map.write_text(json.dumps({"citations": good_rows}), encoding="utf-8")
        out_ok = self.tmp / "ok.json"
        run_cli("audit", "--manuscript", str(ms), "--library", str(EXAMPLES / "library_en.bib"), "--citation-map", str(good_map), "--strict", "--output", str(out_ok))
        self.assertEqual("passed", json.loads(out_ok.read_text(encoding="utf-8"))["evidence_coverage"]["status"])

        # SWAPPED valid source_ids MUST BE INTERCEPTED!
        swapped = [dict(r) for r in good_rows]
        swapped[0]["source_id"], swapped[1]["source_id"] = sid_2, sid_1
        bad_map = self.tmp / "swap_map.json"
        bad_map.write_text(json.dumps({"citations": swapped}), encoding="utf-8")
        out_bad = self.tmp / "bad.json"
        run_cli("audit", "--manuscript", str(ms), "--library", str(EXAMPLES / "library_en.bib"), "--citation-map", str(bad_map), "--strict", "--output", str(out_bad), expected=1)
        cov = json.loads(out_bad.read_text(encoding="utf-8"))["evidence_coverage"]
        self.assertEqual(2, cov["invalid_count"])
        self.assertIn("source_id_does_not_match", cov["invalid"][0]["reason"])

        # metadata_only claiming supported MUST BE INTERCEPTED!
        overclaim = [dict(r) for r in good_rows]
        overclaim[0]["evidence_level"] = "metadata_only"
        oc_map = self.tmp / "oc_map.json"
        oc_map.write_text(json.dumps({"citations": overclaim}), encoding="utf-8")
        run_cli("audit", "--manuscript", str(ms), "--library", str(EXAMPLES / "library_en.bib"), "--citation-map", str(oc_map), "--strict", "--output", str(self.tmp / "oc.json"), expected=1)

        # Evidence brief catches 32% vs 24% discrepancy
        ev_out = self.tmp / "ev.json"
        run_cli("evidence", "--manuscript", str(ms), "--library", str(EXAMPLES / "library_en.bib"), "--sources", str(EXAMPLES / "sources"), "--output", str(ev_out))
        ev = json.loads(ev_out.read_text(encoding="utf-8"))
        self.assertIn("32%", ev["local_evidence"]["claim_evidence_briefs"][0]["claim_numbers"])

    # 8. Bohrium --harness-contract validator
    def test_contract_check_harness_and_edge_cases(self) -> None:
        out_root = self.tmp / "out"
        out_root.mkdir()
        (out_root / "final.md").write_text("# Deliverable\n", encoding="utf-8")
        case = self.tmp / "case.json"
        case.write_text(json.dumps({
            "case_id": "case-04",
            "output_contract": {
                "type": "object",
                "required": ["status", "manuscript_path"],
                "properties": {
                    "status": {"type": "string", "enum": ["complete", "partial", "failed"]},
                    "manuscript_path": {"type": "string"},
                    "optional_note": {"type": ["string", "null"]},
                },
                "additionalProperties": False,
            },
        }), encoding="utf-8")

        # Missing optional_note passes standard schema, fails --harness-contract
        res = out_root / "result.json"
        res.write_text(json.dumps({
            "case_id": "case-04",
            "status": "complete",
            "manuscript_path": "final.md",
        }), encoding="utf-8")
        run_cli("contract-check", "--case", str(case), "--result", str(res), "--output-root", str(out_root), "--report", str(self.tmp / "cc1.json"), expected=0)
        run_cli("contract-check", "--harness-contract", "--case", str(case), "--result", str(res), "--output-root", str(out_root), "--report", str(self.tmp / "cc2.json"), expected=1)

        # With optional_note=null passes --harness-contract
        res.write_text(json.dumps({
            "case_id": "case-04",
            "status": "complete",
            "manuscript_path": "final.md",
            "optional_note": None,
        }), encoding="utf-8")
        run_cli("contract-check", "--harness-contract", "--case", str(case), "--result", str(res), "--output-root", str(out_root), "--report", str(self.tmp / "cc3.json"), expected=0)

        # Unsupported schema keyword returns manual_review_required (exit 1)
        case_unsup = self.tmp / "case_unsup.json"
        case_unsup.write_text(json.dumps({
            "case_id": "case-04",
            "output_contract": {"properties": {"status": {"type": "string", "pattern": "^comp"}}},
        }), encoding="utf-8")
        run_cli("contract-check", "--case", str(case_unsup), "--result", str(res), "--output-root", str(out_root), "--report", str(self.tmp / "cc4.json"), expected=1)
        self.assertEqual("manual_review_required", json.loads((self.tmp / "cc4.json").read_text(encoding="utf-8"))["status"])

    # 9. End-to-end synthetic example smoke test
    def test_examples_end_to_end(self) -> None:
        out_audit = self.tmp / "ex_audit.json"
        out_ev = self.tmp / "ex_ev.json"
        out_bib = self.tmp / "ex_clean.bib"
        out_dedup = self.tmp / "ex_dedup.json"
        out_gbt = self.tmp / "ex_gbt.md"
        out_ren = self.tmp / "ex_ren.md"
        out_map = self.tmp / "ex_map.json"

        run_cli(
            "audit",
            "--manuscript", str(EXAMPLES / "manuscript_draft.md"),
            "--library", str(EXAMPLES / "library_en.bib"),
            "--library", str(EXAMPLES / "library_cnki.txt"),
            "--output", str(out_audit),
        )
        run_cli(
            "evidence",
            "--manuscript", str(EXAMPLES / "manuscript_draft.md"),
            "--library", str(EXAMPLES / "library_en.bib"),
            "--library", str(EXAMPLES / "library_cnki.txt"),
            "--sources", str(EXAMPLES / "sources"),
            "--output", str(out_ev),
        )
        run_cli(
            "dedup",
            "--library", str(EXAMPLES / "library_en.bib"),
            "--library", str(EXAMPLES / "library_cnki.txt"),
            "--merge", "zhang2023preprint=zhang2024equivariant",
            "--merge", "cnki_1=zhang2024equivariant",
            "--output-library", str(out_bib),
            "--report", str(out_dedup),
        )
        run_cli("format-refs", "--library", str(out_bib), "--style", "gbt7714", "--output", str(out_gbt))
        run_cli(
            "renumber",
            "--manuscript", str(EXAMPLES / "manuscript_draft.md"),
            "--output", str(out_ren),
            "--mapping", str(out_map),
            "--merge-label", "4=1",
            "--merge-label", "2=1",
        )
        # Re-audit final renumbered manuscript: zero errors, continuous 1..2!
        final_audit = self.tmp / "ex_final.json"
        run_cli("audit", "--manuscript", str(out_ren), "--library", str(out_bib), "--output", str(final_audit))
        fa = json.loads(final_audit.read_text(encoding="utf-8"))
        self.assertEqual(0, fa["summary"]["error_count"])
        self.assertEqual(["1", "2"], fa["first_appearance_numeric_labels"])

    # 10. Clique verification (anti-transitive bridging) & DOI title conflict guard
    def test_clique_verification_and_doi_conflict_guard(self) -> None:
        lib = self.tmp / "clique.bib"
        lib.write_text(
            "@article{a, author={Doe, Jane}, title={Shared Work}, year={2022}, journal={Nature}, doi={10.1000/x1}}\n"
            "@article{b, author={Doe, Jane}, title={Shared Work}, year={2022}, doi={10.1000/x1}}\n"
            "@article{c, author={Doe, Jane}, title={Shared Work}, year={2022}, journal={Science}, doi={10.1000/x1}}\n"
            "@article{d1, author={Li, Bo}, title={Quantum Optics in Cavities}, year={2021}, doi={10.1000/hijack}}\n"
            "@article{d2, author={Wu, Min}, title={Deep Sea Thermal Vents Ecology}, year={2021}, doi={10.1000/hijack}}\n",
            encoding="utf-8",
        )
        out = self.tmp / "clique_audit.json"
        run_cli("audit", "--library", str(lib), "--output", str(out))
        dup = json.loads(out.read_text(encoding="utf-8"))["duplicates"]
        # a-b and b-c pass individually, but a-c conflicts on journal (Nature vs Science) -> whole cluster MUST be needs_review!
        self.assertEqual(0, dup["summary"]["automatic_cluster_count"])
        self.assertEqual(1, dup["summary"]["review_cluster_count"])
        # d1-d2 share DOI with unrelated titles -> exact_doi_but_title_conflict
        rules = {p["rule"] for p in dup["review_candidates"]}
        self.assertIn("exact_doi_but_title_conflict", rules)

    # 11. Author-Year EN + ZH detection, matching, disambiguation, and NoteExpress + round-trip export
    def test_author_year_and_structured_roundtrip(self) -> None:
        ne = self.tmp / "ne.txt"
        ne.write_text(
            "{Reference Type}: Journal Article\n"
            "{Author}: 张伟; 李明\n"
            "{Title}: 纳米催化剂表征\n"
            "{Journal}: 催化学报\n"
            "{Year}: 2024\n"
            "{Volume}: 45\n"
            "{Issue}: 2\n"
            "{Pages}: 88-96\n"
            "{DOI}: 10.1016/s1872-2067(24)00001\n\n"
            "{Reference Type}: Journal Article\n"
            "{Author}: Smith, John; Doe, Alice\n"
            "{Title}: Catalyst Surface Kinetics\n"
            "{Journal}: ACS Catalysis\n"
            "{Year}: 2020\n"
            "{Volume}: 10\n"
            "{Pages}: 100-110\n"
            "{DOI}: 10.1021/acscatal.0c001\n\n"
            "{Reference Type}: Journal Article\n"
            "{Author}: Smith, John; Lee, Kevin\n"
            "{Title}: Catalyst Desorption Dynamics\n"
            "{Journal}: Nature Chemistry\n"
            "{Year}: 2020\n"
            "{Volume}: 12\n"
            "{Pages}: 200-210\n"
            "{DOI}: 10.1038/s41557-020-001\n",
            encoding="utf-8",
        )
        ms = self.tmp / "ay.md"
        ms.write_text(
            "Prior work (Smith et al., 2020; 张伟等, 2024) established baseline kinetics.\n"
            "Furthermore, Smith and Doe (2020) confirmed surface pathways, while 张伟（2024）verified stability.\n",
            encoding="utf-8",
        )
        out_audit = self.tmp / "ay_audit.json"
        run_cli("audit", "--manuscript", str(ms), "--library", str(ne), "--output", str(out_audit))
        rep = json.loads(out_audit.read_text(encoding="utf-8"))
        self.assertGreaterEqual(rep["summary"]["author_year_citation_instances"], 3)
        self.assertEqual(1, len(rep["author_year_analysis"]["disambiguation_needed"]))

        # Round-trip NoteExpress -> RIS -> CSL-JSON -> EndNote -> re-parse
        ris_p = self.tmp / "rt.ris"
        csl_p = self.tmp / "rt.json"
        enw_p = self.tmp / "rt.enw"
        run_cli("format-refs", "--library", str(ne), "--style", "ris", "--output", str(ris_p))
        run_cli("format-refs", "--library", str(ris_p), "--style", "csl-json", "--output", str(csl_p))
        run_cli("format-refs", "--library", str(csl_p), "--style", "endnote", "--output", str(enw_p))
        rt_audit = self.tmp / "rt_audit.json"
        run_cli("audit", "--library", str(enw_p), "--output", str(rt_audit))
        rt_recs = json.loads(rt_audit.read_text(encoding="utf-8"))["records"]
        self.assertEqual(3, len(rt_recs))
        dois = {r["doi"] for r in rt_recs}
        self.assertIn("10.1021/acscatal.0c001", dois)
        self.assertIn("10.1038/s41557-020-001", dois)

    # 12. Multiple reference sections safety stop & strict JSON duplicate key / report collision
    def test_multiple_ref_sections_and_strict_json_guards(self) -> None:
        ms = self.tmp / "multi.md"
        ms.write_text(
            "Body [1].\n\n## References\n[1] Main ref.\n\n## Supplementary\nSupp [1].\n\n## References\n[1] Supp ref.\n",
            encoding="utf-8",
        )
        run_cli("renumber", "--manuscript", str(ms), "--output", str(self.tmp / "m_out.md"), "--mapping", str(self.tmp / "m_map.json"), expected=2)

        # Duplicate JSON key in result.json must be rejected
        out_root = self.tmp / "out2"
        out_root.mkdir()
        (out_root / "doc.md").write_text("ok\n", encoding="utf-8")
        case = self.tmp / "c.json"
        case.write_text('{"case_id":"c1","output_contract":{"properties":{"status":{"type":"string"},"path":{"type":"string"}}}}', encoding="utf-8")
        dup_res = out_root / "result.json"
        dup_res.write_text('{"case_id":"c1","status":"complete","status":"partial","path":"doc.md"}', encoding="utf-8")
        run_cli("contract-check", "--case", str(case), "--result", str(dup_res), "--output-root", str(out_root), "--report", str(self.tmp / "r.json"), expected=2)

        # Report path colliding with declared artifact must fail
        good_res = out_root / "result_ok.json"
        good_res.write_text('{"case_id":"c1","status":"complete","path":"doc.md"}', encoding="utf-8")
        run_cli("contract-check", "--case", str(case), "--result", str(good_res), "--output-root", str(out_root), "--report", str(out_root / "doc.md"), "--force", expected=2)

    # 13. Comma-delimited GB/T 7714 / Vancouver / APA author splitting
    def test_split_authors_gbt_apa_and_single(self) -> None:
        sys.path.insert(0, str(SKILL_DIR / "scripts"))
        from citlib.common import split_authors
        self.assertEqual(["ZHANG W", "LI M", "CHEN H"], split_authors("ZHANG W, LI M, CHEN H, et al."))
        self.assertEqual(["Smith, J. A.", "Doe, B. C.", "Lee, K."], split_authors("Smith, J. A., Doe, B. C., & Lee, K."))
        self.assertEqual(["Smith, John"], split_authors("Smith, John"))
        self.assertEqual(["World Health Organization"], split_authors("World Health Organization"))

    # 14. In-manuscript duplicate detection & Author-Year closed-loop audit with NO --library
    def test_no_library_manuscript_dedup_and_ay_closed_loop(self) -> None:
        ms = self.tmp / "nolib_ay.md"
        ms.write_text(
            "Prior work (Smith, 2021) and (Ghost, 2020) showed key trends.\n\n"
            "## References\n\n"
            "Zhang, W. (2024). Uncited Study. Nature, 600, 1-10. https://doi.org/10.1000/z24\n"
            "Smith, J. (2021). Alpha Work. Science, 370, 50-60. https://doi.org/10.1000/s21\n"
            "Smith, J. (2021). Alpha Work. Science, 370, 50-60. https://doi.org/10.1000/s21\n",
            encoding="utf-8",
        )
        out = self.tmp / "nolib_audit.json"
        run_cli("audit", "--manuscript", str(ms), "--output", str(out))
        rep = json.loads(out.read_text(encoding="utf-8"))
        codes = {i["code"] for i in rep["issues"]}
        self.assertIn("unmatched_author_year_citations", codes)   # (Ghost, 2020)
        self.assertIn("uncited_author_year_entries", codes)       # Zhang 2024
        self.assertIn("reference_list_not_alphabetical", codes)   # Zhang before Smith
        self.assertIsNotNone(rep["duplicates"])
        self.assertEqual(1, rep["duplicates"]["summary"]["automatic_cluster_count"])

    # 15. Bidirectional convert-style (Numeric -> APA 7th -> GB/T 7714, and Keyed -> IEEE)
    def test_convert_style_bidirectional(self) -> None:
        lib = self.tmp / "conv.bib"
        lib.write_text(
            "@article{a1, author={Smith, John and Doe, Alice}, title={Catalyst Alpha}, journal={Nature}, year={2020}, volume={580}, pages={10-18}, doi={10.1000/c1}}\n"
            "@article{a2, author={Smith, John and Lee, Kevin}, title={Catalyst Beta}, journal={Science}, year={2020}, volume={370}, pages={20-28}, doi={10.1000/c2}}\n"
            "@article{z1, author={Zhang, Wei and Li, Ming and Chen, Hao}, title={Equivariant Catalysis}, journal={JCTC}, year={2024}, volume={20}, pages={100-110}, doi={10.1000/c3}}\n",
            encoding="utf-8",
        )
        ms_num = self.tmp / "num.md"
        ms_num.write_text(
            "First claim [3,1] and second [2].\n\n"
            "## References\n\n"
            "[1] Smith J, Doe A. Catalyst Alpha. Nature, 2020. DOI: 10.1000/c1.\n"
            "[2] Smith J, Lee K. Catalyst Beta. Science, 2020. DOI: 10.1000/c2.\n"
            "[3] Zhang W, Li M, Chen H. Equivariant Catalysis. JCTC, 2024. DOI: 10.1000/c3.\n",
            encoding="utf-8",
        )
        # Numeric -> APA 7th (with 2020a / 2020b disambiguation!)
        ms_apa = self.tmp / "out_apa.md"
        rep_apa = self.tmp / "rep_apa.json"
        run_cli("convert-style", "--manuscript", str(ms_num), "--library", str(lib), "--to", "apa7", "--output", str(ms_apa), "--report", str(rep_apa))
        apa_txt = ms_apa.read_text(encoding="utf-8")
        self.assertIn("(Smith & Doe, 2020a; Zhang et al., 2024)", apa_txt)
        self.assertIn("(Smith & Lee, 2020b)", apa_txt)
        self.assertIn("(2020a).", apa_txt)
        self.assertIn("(2020b).", apa_txt)

        # APA 7th -> GB/T 7714 sequential numeric!
        ms_gbt = self.tmp / "out_gbt.md"
        rep_gbt = self.tmp / "rep_gbt.json"
        run_cli("convert-style", "--manuscript", str(ms_apa), "--library", str(lib), "--to", "gbt7714", "--output", str(ms_gbt), "--report", str(rep_gbt))
        gbt_txt = ms_gbt.read_text(encoding="utf-8")
        self.assertIn("[1,2]", gbt_txt)
        self.assertIn("[3]", gbt_txt)
        self.assertIn("SMITH J, DOE A.", gbt_txt)

        # Pandoc keyed -> IEEE
        ms_key = self.tmp / "keyed.md"
        ms_key.write_text("Keyed draft [@z1; @a1].\n", encoding="utf-8")
        ms_ieee = self.tmp / "out_ieee.txt"
        run_cli("convert-style", "--manuscript", str(ms_key), "--library", str(lib), "--to", "ieee", "--output", str(ms_ieee))
        ieee_txt = ms_ieee.read_text(encoding="utf-8")
        self.assertIn("[1,2]", ieee_txt)
        self.assertNotIn("*JCTC*", ieee_txt)  # .txt auto-infers --markup plain!
        self.assertIn("JCTC", ieee_txt)

    # 16. Lossless BibTeX export, GB/T [M]// & [EB/OL] access date, and renumber blank-line stability
    def test_lossless_bibtex_gbt_extra_types_and_blank_line_stability(self) -> None:
        lib = self.tmp / "rich.bib"
        lib.write_text(
            "@incollection{ch1, author={Li, Ming}, editor={Wang, Qi}, title={Surface Chemistry}, booktitle={Handbook of Catalysis}, publisher={Science Press}, address={Beijing}, year={2023}, pages={55-80}, month={May}, keywords={surface, catalysis}, note={Peer reviewed}}\n"
            "@online{web1, author={Doe, Jane}, title={Open Catalyst Dataset}, year={2024}, urldate={2024-06-15}, url={https://example.org/oc24}}\n",
            encoding="utf-8",
        )
        bib_out = self.tmp / "roundtrip.bib"
        run_cli("format-refs", "--library", str(lib), "--style", "bibtex", "--output", str(bib_out))
        rt_txt = bib_out.read_text(encoding="utf-8")
        for keep in ("month = {May}", "keywords = {surface, catalysis}", "note = {Peer reviewed}", "urldate = {2024-06-15}"):
            self.assertIn(keep, rt_txt)

        gbt_out = self.tmp / "rich_gbt.md"
        run_cli("format-refs", "--library", str(lib), "--style", "gbt7714", "--output", str(gbt_out))
        gbt_txt = gbt_out.read_text(encoding="utf-8")
        self.assertIn("[M]//Wang, Qi. Handbook of Catalysis.", gbt_txt)
        self.assertIn("[EB/OL]. (2024)[2024-06-15].", gbt_txt)

        # Blank-line stability when last entry moves to top before Appendix
        ms = self.tmp / "blanks.md"
        ms.write_text(
            "Second [2] then first [1].\n\n## References\n\n[1] First entry.\n[2] Second entry.\n\n## Appendix\nNote [1].\n",
            encoding="utf-8",
        )
        out_ms = self.tmp / "blanks_out.md"
        run_cli("renumber", "--manuscript", str(ms), "--output", str(out_ms), "--mapping", str(self.tmp / "bm.json"))
        self.assertIn("[1] Second entry.\n[2] First entry.\n\n## Appendix\n", out_ms.read_text(encoding="utf-8"))

    # 17. DOCX bare superscript (--bare-superscript) with unit/exponent/ion safety guard
    def test_docx_bare_superscript_with_unit_guard(self) -> None:
        w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        docx_path = self.tmp / "bare.docx"
        doc_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{w}"><w:body>
  <w:p>
    <w:r><w:t>At 10</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>2</w:t></w:r>
    <w:r><w:t xml:space="preserve"> m</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>2</w:t></w:r>
    <w:r><w:t xml:space="preserve"> area, catalysis improved.</w:t></w:r>
    <w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>2</w:t></w:r>
    <w:r><w:t xml:space="preserve"> Earlier baseline failed.</w:t></w:r>
    <w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>1</w:t></w:r>
  </w:p>
  <w:p><w:r><w:t>References</w:t></w:r></w:p>
  <w:p><w:r><w:t>1. Alpha ref.</w:t></w:r></w:p>
  <w:p><w:r><w:t>2. Beta ref.</w:t></w:r></w:p>
</w:body></w:document>'''
        with zipfile.ZipFile(docx_path, "w") as zf:
            zf.writestr("word/document.xml", doc_xml.encode("utf-8"))

        out_docx = self.tmp / "bare_out.docx"
        run_cli("renumber", "--manuscript", str(docx_path), "--output", str(out_docx), "--mapping", str(self.tmp / "bare_map.json"), "--bare-superscript")
        with zipfile.ZipFile(out_docx) as zf:
            xml_str = zf.read("word/document.xml").decode("utf-8")
        # 10^2 and m^2 MUST stay '2', while citation 2->1 and 1->2 and ref list reordered!
        compact_xml = "".join(line.strip() for line in xml_str.splitlines())
        self.assertIn('At 10</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="superscript" /></w:rPr><w:t>2</w:t>', compact_xml)
        self.assertIn('m</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="superscript" /></w:rPr><w:t>2</w:t>', compact_xml)
        self.assertIn('improved.</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="superscript" /></w:rPr><w:t>1</w:t>', compact_xml)
        self.assertIn('failed.</w:t></w:r><w:r><w:rPr><w:vertAlign w:val="superscript" /></w:rPr><w:t>2</w:t>', compact_xml)
        self.assertIn("1. Beta ref.", compact_xml)
        self.assertIn("2. Alpha ref.", compact_xml)

    # 18. Offline local metadata cross-check detects wrong year & wrong author without internet
    def test_offline_local_metadata_mismatch_detection(self) -> None:
        bad_bib = self.tmp / "wrong_meta.bib"
        bad_bib.write_text(
            "@article{z_bad, author={Peterson, WrongAuthor}, title={Equivariant Graph Neural Networks for Heterogeneous Catalysis},\n"
            "  journal={JCTC}, year={2021}, doi={10.1021/acs.jctc.2024.0012}}\n",
            encoding="utf-8",
        )
        ev_out = self.tmp / "local_meta.json"
        run_cli("evidence", "--library", str(bad_bib), "--sources", str(EXAMPLES / "sources"), "--output", str(ev_out))
        ev = json.loads(ev_out.read_text(encoding="utf-8"))
        checks = ev["local_evidence"]["local_metadata_checks"]
        self.assertEqual(1, len(checks))
        self.assertEqual("local_mismatch", checks[0]["status"])
        self.assertIn("year", checks[0]["mismatches"])
        self.assertIn("first_author", checks[0]["mismatches"])

    # 19. Lock down the exact README.md demo flow (r0002=r0001, r0004=r0001, 4=1, 2=1, convert-style apa7)
    def test_readme_demo_commands_exact(self) -> None:
        clean_bib = self.tmp / "readme_clean.bib"
        dedup_rep = self.tmp / "readme_dedup.json"
        run_cli(
            "dedup",
            "--library", str(EXAMPLES / "library_en.bib"),
            "--library", str(EXAMPLES / "library_cnki.txt"),
            "--merge", "r0002=r0001",
            "--merge", "r0004=r0001",
            "--prefer-lang", "zh",
            "--output-library", str(clean_bib),
            "--format", "bibtex",
            "--report", str(dedup_rep),
        )
        rep = json.loads(dedup_rep.read_text(encoding="utf-8"))
        self.assertEqual(2, rep["summary"]["canonical_records"])
        self.assertEqual(1, rep["summary"]["merged_clusters"])
        # Verify Doe (r0003) was kept distinct and all 3 Zhang records merged together!
        merged_mems = set(rep["merged_clusters"][0]["member_record_ids"])
        self.assertEqual({"r0001", "r0002", "r0004"}, merged_mems)

        ren_ms = self.tmp / "readme_ren.md"
        run_cli(
            "renumber",
            "--manuscript", str(EXAMPLES / "manuscript_draft.md"),
            "--output", str(ren_ms),
            "--mapping", str(self.tmp / "readme_map.json"),
            "--merge-label", "4=1",
            "--merge-label", "2=1",
            "--uncited", "error",
        )
        apa_ms = self.tmp / "readme_apa.md"
        run_cli(
            "convert-style",
            "--manuscript", str(ren_ms),
            "--library", str(clean_bib),
            "--to", "apa7",
            "--output", str(apa_ms),
            "--report", str(self.tmp / "readme_style.json"),
        )
        apa_txt = apa_ms.read_text(encoding="utf-8")
        self.assertIn("(Doe & Smith, 2023)", apa_txt)
        self.assertIn("(Zhang et al., 2024)", apa_txt)

    def test_v4_apply_decisions_assemble_and_apa7_article_sort(self) -> None:
        # 1. APA 7 leading-article ignore in 2020a/2020b sorting ("The Beta..." > "An Alpha..." -> Alpha=a, Beta=b, even though "an" < "the" and "a zebra" > "alpha")
        from citlib.formatter import compute_year_suffixes  # type: ignore

        recs = [
            {"source_id": "s_z", "first_author": "smith", "year": "2020", "title_normalized": "a zebra study", "key": "z"},
            {"source_id": "s_b", "first_author": "smith", "year": "2020", "title_normalized": "the beta study", "key": "b"},
        ]
        sufs = compute_year_suffixes(recs)
        self.assertEqual(sufs["s_b"], "a")
        self.assertEqual(sufs["s_z"], "b")

        # 2. Zero-escape === decision blocks: clause-level after: cite, uncite, replace, judge anti-overclaim + assemble --answers
        ms = self.tmp / "v4_ms.md"
        ms.write_text(
            "Thermal storage reduces cooling load while preserving comfort. Prior work claimed 50% savings [9]. Unsupported claim [4].\n\n"
            "## References\n[1] Smith J. 2020.\n",
            encoding="utf-8",
        )
        dec = self.tmp / "v4_dec.txt"
        dec.write_text(
            "=== cite\n"
            "after: reduces cooling load\n"
            "marker: [1]\n"
            "source_id: smith2020\n"
            "reason: Clause-level binding directly after cooling load claim\n\n"
            "=== replace\n"
            "context: Prior work claimed 50% savings [9]\n"
            "old_marker: [9]\n"
            "new_marker: [1]\n"
            "source_id: smith2020\n"
            "reason: Fixed misnumbered marker\n\n"
            "=== uncite\n"
            "context: Unsupported claim [4]\n"
            "marker: [4]\n"
            "reason: Source does not support claim\n\n"
            "=== judge c0001\n"
            "source_id: smith2020\n"
            "claim_text: reduces cooling load\n"
            "claim_support: supported\n"
            "evidence_level: metadata_only\n"
            "rationale: Only title checked\n",
            encoding="utf-8",
        )
        out_dir = self.tmp / "v4_out"
        out_dir.mkdir()
        ed_ms = out_dir / "manuscript.md"
        tr_md = out_dir / "tracked.md"
        ch_json = out_dir / "changes.json"
        cm_json = out_dir / "citation_map.json"
        res_dec = json.loads(run_cli(
            "apply-decisions",
            "--decisions", str(dec),
            "--manuscript", str(ms),
            "--output", str(ed_ms),
            "--tracked-diff", str(tr_md),
            "--changes", str(ch_json),
            "--citation-map", str(cm_json),
            "--force",
        ).stdout)
        self.assertEqual(res_dec["applied_changes"], 3)
        self.assertEqual(res_dec["judge_entries"], 1)
        self.assertTrue(any("downgraded" in w for w in res_dec["warnings"]))
        ed_txt = ed_ms.read_text(encoding="utf-8")
        self.assertIn("reduces cooling load[1] while", ed_txt)
        self.assertIn("50% savings [1].", ed_txt)
        self.assertNotIn("[4]", ed_txt)
        self.assertIn("{++[1]++}", tr_md.read_text(encoding="utf-8"))
        cmap = json.loads(cm_json.read_text(encoding="utf-8"))
        self.assertEqual(cmap["entries"][0]["claim_support"], "indeterminate")

        # 3. Assemble strict contract result.json with zero-escape --answers
        case_p = self.tmp / "v4_case.json"
        case_p.write_text(json.dumps({
            "case_id": "CIT-V4-01",
            "output_contract": {
                "type": "object",
                "additionalProperties": False,
                "required": ["case_id", "status", "manuscript_path", "claim_checks", "change_records", "summary"],
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["success", "partial", "failed"]},
                    "manuscript_path": {"type": "string"},
                    "claim_checks": {"type": "array"},
                    "change_records": {"type": "array"},
                    "summary": {"type": "string"},
                },
            },
        }), encoding="utf-8")
        ans_p = self.tmp / "v4_ans.txt"
        ans_p.write_text("=== summary\nApplied clause-level citation binding and audited metadata_only downgrade.\n", encoding="utf-8")
        asm = json.loads(run_cli(
            "assemble",
            "--case", str(case_p),
            "--output-root", str(out_dir),
            "--manuscript", str(ed_ms),
            "--citation-map", str(cm_json),
            "--changes", str(ch_json),
            "--answers", str(ans_p),
            "--report", str(out_dir / "contract_check.json"),
            "--force",
        ).stdout)
        self.assertEqual(asm["status"], "passed")
        self.assertEqual(asm["unfilled_fields"], [])
        final_res = json.loads((out_dir / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(final_res["status"], "success")
        self.assertEqual(final_res["manuscript_path"], "manuscript.md")
        self.assertEqual(len(final_res["change_records"]), 3)


if __name__ == "__main__":
    unittest.main()
