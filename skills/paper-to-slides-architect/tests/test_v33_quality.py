from pathlib import Path
import tempfile, unittest, sys, io, zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import native_deck as nd
import evidence as ev


class Workbook(unittest.TestCase):
    def test_formula_like_label_and_large_integer(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            for line in ("=1+1,12", "East,9007199254740993"):
                (p / "x.csv").write_text("Site,Count\n" + line + "\n", encoding="utf8")
                with self.assertRaises(ValueError):
                    ev.chart_rows(p, dict(source_rel="x.csv", category="Site", series=["Count"]))

    def test_chart_cache_and_embedded_book(self):
        try:
            from pptx import Presentation
        except ImportError:
            self.skipTest("python-pptx")
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            (p / "x.csv").write_text("Site,Count,Mass\nEast,12,1.25\nWest,9,3.70\n", encoding="utf8")
            cfg = dict(source_rel="x.csv", category="Site", series=["Count", "Mass"])
            doc = Presentation()
            sl = doc.slides.add_slide(doc.slide_layouts[6])
            shape = nd.add_chart(sl, nd.box(doc, [0.05, 0.2, 0.9, 0.6]), p, cfg)
            rows = ev.chart_rows(p, cfg)
            info = {}
            nd._verify_chart_cells(shape, rows, info)
            self.assertEqual(info["verified_chart_cells"], 8)
            part = shape.chart.part.chart_workbook.xlsx_part
            buf = io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(part.blob)) as old, zipfile.ZipFile(buf, "w") as changed:
                for name in old.namelist():
                    content = old.read(name)
                    if name == "xl/worksheets/sheet1.xml":
                        content = content.replace(b"<v>1.25</v>", b"<v>3.70</v>")
                    changed.writestr(name, content)
            part.blob = buf.getvalue()
            self.assertEqual(nd.read_chart(shape)["series"][1]["values"][0], 1.25)
            with self.assertRaisesRegex(ValueError, "C2"):
                nd._verify_chart_cells(shape, rows, {})

    def test_source_ranges(self):
        ancs = [dict(source_rel="paper.md", locator=f"L{i}") for i in (9, 3, 10, 5, 4, 3)]
        self.assertEqual(
            nd._footer_source(ancs, ["x.csv"], 3, "en"), "Source: paper.md (L3–L5, L9–L10)  ·  x.csv"
        )

    def test_chart_title_claims(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            (p / "x.csv").write_text("Site,Count\nA,5\nB,8\n", encoding="utf8")
            q = "Two sites had 5 and 8 observations."
            task = dict(
                chart=dict(source_rel="x.csv", category="Site", series=["Count"], title="98% response"),
                source_anchors=[dict(source_rel="m", quote=q, locator="L1")],
            )
            with self.assertRaisesRegex(ValueError, "98%"):
                ev.check_slide(task, {"m": q}, p)


if __name__ == "__main__":
    unittest.main()
