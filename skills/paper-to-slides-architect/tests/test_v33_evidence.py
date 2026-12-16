"""Scientific claim checks and native object readback on generated inputs."""

from pathlib import Path
import sys, tempfile, unittest, zipfile, io

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import evidence as ev
import native_deck as native
import ppt_engine as engine


def anchors(records):
    return [
        {"source_rel": "source.md", "locator": f"L{i}", "quote": q} for i, q in enumerate(records, 1)
    ]


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.dir = Path(self.t.name)
        self.csv = self.dir / "groups.csv"
        self.csv.write_text("Group,Load (mg/cm²)\nAlpha,12\nBeta,14\n", encoding="utf8")
        self.lines = ["Alpha 12 ± 2 mg/cm².", "Beta 14 ± 3 mg/cm²."]

    def check(self, **kwargs):
        return ev.check_slide(
            dict(source_anchors=anchors(self.lines), **kwargs),
            {"source.md": "\n".join(self.lines)},
            self.dir,
        )

    def test_estimate_uncertainty_and_units(self):
        self.check(title="Alpha 12 ± 2 mg/cm²")
        with self.assertRaises(ValueError):
            self.check(title="12 ± 3 mg/cm²")
        with self.assertRaises(ValueError):
            self.check(title="12 ± 2 mg/m²")
        self.assertEqual(ev.quantities("9 cycles and 9 ± 2 mW"), [("9", ""), ("9", "mW"), ("2", "mW")])
        self.assertEqual(ev.quantities("−.5 mW +1e-4 MW"), [("-0.5", "mW"), ("1e-4", "MW")])

    def test_headers_and_label_swaps(self):
        good = [["Group", "Load (mg/cm²)"], ["Alpha", 12], ["Beta", 14]]
        self.assertEqual(len(self.check(table=good)["table_checks"]), 2)
        with self.assertRaises(ValueError):
            self.check(table=[good[0], ["Alpha", 14], ["Beta", 12]])
        with self.assertRaises(ValueError):
            self.check(table=[["Group", "Load (mg/m²)"], *good[1:]])

    def test_reversed_categories_even_with_identical_value(self):
        self.lines = ["Alpha 12 mg/cm².", "Beta 14 mg/cm² and 12 mg/cm²."]
        cfg = dict(
            source_rel=self.csv.name,
            category="Group",
            series=["Load (mg/cm²)"],
            evidence=[{"series": "Load (mg/cm²)", "anchor": 2, "unit": "mg/cm²", "label": "Alpha"}],
        )
        with self.assertRaises(ValueError):
            self.check(chart=cfg)
        cfg["evidence"][0]["anchor"] = 1
        self.check(chart=cfg)

    def test_table_selection(self):
        self.csv.write_text(
            "Group,Count\n" + "".join(f"G{i},{i}\n" for i in range(1, 12)), encoding="utf8"
        )
        cfg = dict(source_rel=self.csv.name)
        self.assertEqual(len(ev.table_data(self.dir, cfg)["rows"]), 11)
        cfg.update(start_row=3, max_rows=4)
        self.assertEqual(ev.table_data(self.dir, cfg)["rows"], [[f"G{i}", str(i)] for i in range(3, 7)])
        self.assertIn("3–6 of 11", native.table_caption(self.dir, cfg, "Records"))
        with self.assertRaises(ValueError):
            ev.table_data(self.dir, dict(cfg, start_row=0))

    def test_table_shape_and_precision(self):
        for content in ("Group,Group\nA,3\n", "Group,Count\nA,3,4\n", "Group,Count\nA\n"):
            self.csv.write_text(content, encoding="utf8")
            with self.assertRaises(ValueError):
                ev.table_data(self.dir, dict(source_rel=self.csv.name))
        for val in ("1,75", "1e-5000", "NaN"):
            self.csv.write_text(f'Group,Count\nA,"{val}"\n', encoding="utf8")
            with self.assertRaises(ValueError):
                ev.chart_rows(
                    self.dir, dict(source_rel=self.csv.name, category="Group", series=["Count"])
                )

    def test_percent_and_threshold(self):
        self.csv.write_text("Group,Rate (%)\nA,60\n", encoding="utf8")
        with self.assertRaises(ValueError):
            ev.chart_rows(
                self.dir,
                dict(source_rel=self.csv.name, category="Group", series=["Rate (%)"], format="0.0%"),
            )
        self.lines = ["p < 0.05"]
        with self.assertRaises(ValueError):
            self.check(title="p > .05")
        self.check(title="p < .05")

    def test_zero_page_and_bad_locator(self):
        for a in ({"page": 0, "locator": "p1"}, {"locator": "p2"}, {"locator": "p0"}):
            with self.assertRaises(ValueError):
                ev.locate("[Page 1]\nA 3 mg", dict(a, quote="A 3 mg", source_rel="a.pdf"))

    def test_native_cells_and_zero_card(self):
        try:
            from pptx import Presentation
        except ImportError:
            self.skipTest("python-pptx")
        doc = Presentation()
        slide = doc.slides.add_slide(doc.slide_layouts[6])
        entry = dict(table=dict(source_rel=self.csv.name), kpi_cards=[dict(value=0, label="Count")])
        native.add_kpi_strip(doc, slide, entry["kpi_cards"])
        obj = native.add_table(slide, native.box(doc, [0.1, 0.4, 0.8, 0.5]), self.dir, entry["table"])
        page = {"figures": []}
        issues = []
        native.inspect_page(slide, entry, page, issues, 1, self.dir)
        self.assertEqual(issues, [])
        self.assertEqual(page["verified_table_cells"], 6)
        obj.table.cell(2, 1).text = "12"
        native.inspect_page(slide, entry, page, issues, 1, self.dir)
        self.assertTrue(any("table" in msg for msg in issues))

    def test_pacing(self):
        rows, s = engine._plan_time(dict(time_budget_minutes=4, slides=[dict(seconds=20), {}, {}]), 3)
        self.assertEqual(s["usable_seconds"], 180)
        self.assertEqual([r["planned_seconds"] for r in rows], [20, 80, 80])
        rows, s = engine._plan_time(dict(time_budget_minutes=4, reserve_seconds=0, slides=[{}] * 7), 7)
        self.assertEqual(rows[-1]["end_seconds"], 240)
        with self.assertRaises(ValueError):
            engine._plan_time(dict(time_budget_minutes=1, reserve_seconds=90, slides=[{}]), 1)

    def test_internal_links(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(
                "ppt/slides/_rels/slide1.xml.rels",
                '<Relationships><Relationship Id="rId1" Target="../media/missing.png"/></Relationships>',
            )
            z.writestr("ppt/slides/slide1.xml", "<slide/>")
        with zipfile.ZipFile(buf) as z:
            self.assertTrue(engine._check_relationships(z, set(z.namelist())))


if __name__ == "__main__":
    unittest.main()
