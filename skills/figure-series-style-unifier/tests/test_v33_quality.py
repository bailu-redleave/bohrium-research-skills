import unittest, tempfile, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import series_style_engine as e


class SeriesReports(unittest.TestCase):
    def test_canonical_namespaces(self):
        a = '<svg xmlns="http://www.w3.org/2000/svg"><rect x="3" y="4" width="8" id="slot1"/><g fill="#244"/></svg>'
        b = '<x:svg xmlns:x="http://www.w3.org/2000/svg"><x:g id="slot1"><x:path d="M1 3"/></x:g><x:g fill="#244"/></x:svg>'
        self.assertEqual(e._mask_artwork(a, ["slot1"]), e._mask_artwork(b, ["slot1"]))
        self.assertNotEqual(
            e._mask_artwork(a, ["slot1"]), e._mask_artwork(b.replace("#244", "#122"), ["slot1"])
        )

    def test_external_paint_requires_inline_artwork(self):
        with self.assertRaises(ValueError):
            e.safe_svg("<svg><style>rect{fill:url(paint.svg#g)}</style></svg>")
        e.safe_svg('<svg><defs><linearGradient id="g"/></defs><style>rect{fill:url(#g)}</style></svg>')

    def test_preview_source_and_counts(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            x = e._series_tables(
                p,
                {"pieces/A.svg": {}, "A.png": {"size": [60, 30]}},
                ["A.png", "A.svg"],
                {},
                {},
                {},
                {},
                {},
                {"A.png": "resvg-py"},
                ["pieces/A.svg"],
            )
            self.assertEqual([r["source"] for r in x], ["pieces/A.svg"] * 2)
            self.assertEqual([r["role"] for r in x], ["preview", "editable"])
            self.assertEqual(x[0]["size"], "60 × 30")

    def test_large_contact_sheet(self):
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            self.skipTest("Pillow unavailable")
        with tempfile.TemporaryDirectory() as folder:
            d = Path(folder)
            im = Image.new("RGB", (245, 110), "white")
            ImageDraw.Draw(im).rectangle((34, 34, 50, 80), fill="#045889")
            paths = [d / f"t{i}.png" for i in range(13)]
            for p in paths:
                im.save(p)
            report = e.render_contact_sheet(paths, d / "sheet.png")
            self.assertEqual(report["panels"], 13)
            self.assertEqual(report["foreground"][0]["swatches"], ["#045889"])


if __name__ == "__main__":
    unittest.main()
