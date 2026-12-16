import sys, tempfile, unittest, xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import series_style_engine as e


class SVGScience(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.p = Path(d.name)

    def test_scoped_css_reused_icon_and_quoted_refs(self):
        src = """<svg xmlns="http://www.w3.org/2000/svg"><path id="asset1_figure" d="M1 1L2 2"/><rect id="mark1" width="30" height="30"/><rect id="mark2" width="30" height="30"/></svg>"""
        icon = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 10" id="icon"><style>path, .ink, #figure {fill:url( '#paint' );stroke:#abc;opacity:.7}</style><defs><linearGradient id="paint"><stop stop-color="#852"/></linearGradient></defs><title id="title">film</title><path aria-labelledby="title" id="figure" class="ink" d="M0 0L1 1"/><use href="#figure"/></svg>"""
        (self.p / "a.svg").write_text(icon, encoding="utf8")
        out, records = e.bind(
            src, [dict(target_id=x, asset="a.svg") for x in ("mark1", "mark2")], self.p
        )
        self.assertEqual(len(records), 2)
        self.assertNotIn("#asset1_figure {", out)
        self.assertIn("#asset1__scope path", out)
        self.assertIn("#asset2_scope #asset2_figure", out)
        self.assertIn('aria-labelledby="asset2_title"', out)
        self.assertIn("url(#asset1__paint)", out)
        self.assertIn("opacity:.7", out)
        self.assertEqual(e._references(ET.fromstring(out))["references"], 6)
        self.assertEqual(records[0]["placed_bounds"], [0, 7.5, 30, 15])

    def test_dangling_reference_and_duplicate_binding(self):
        src = '<svg><rect width="20" height="20" id="here"/></svg>'
        p = self.p / "a.svg"
        p.write_text('<svg viewBox="0 0 8 8"><use href="#missing"/></svg>', encoding="utf8")
        b = dict(target_id="here", asset=p.name)
        with self.assertRaisesRegex(ValueError, "reference"):
            e.bind(src, [b], self.p)
        with self.assertRaisesRegex(ValueError, "one binding"):
            e.bind(src, [b, b], self.p)

    def test_superscript_arrow_or_visibility_changes(self):
        src = '<svg><marker id="arr" orient="auto"/><path d="M1 1L30 9" style="marker-end:url(#arr)"/><text>8 mg/cm<tspan baseline-shift="super">2</tspan></text></svg>'
        for a, b in [
            ("super", "sub"),
            ("marker-end", "marker-start"),
            ('orient="auto"', 'orient="180"'),
            ("<text>", '<text opacity="0">'),
        ]:
            with self.assertRaises(ValueError):
                e.panel_check(src, src.replace(a, b), [])

    def test_styled_runs_and_exact_boundaries(self):
        src = "<svg><text>CAT<tspan>ALYST</tspan> and O<tspan>ld</tspan> 5 mW</text></svg>"
        out = e.harmonize(src, dict(font_family="Arial"), {}, dict(CAT="Kitten", Old="New"))
        audit = e.panel_check(src, out, ["5 mW"])
        self.assertEqual(audit["labels"], ["CATALYST and New 5 mW"])
        self.assertEqual(audit["label_edits"][0]["text_index"], 1)

    def test_important_and_invisible_stroke(self):
        src = '<svg><style>.f {fill:red !important;stroke-width:0px}</style><path class="f" stroke-width="0.0"/><text>Axis</text></svg>'
        t = e.harmonize(src, dict(font_family="Arial", stroke_width=2), dict(red="#003366"), {})
        self.assertIn("fill:#003366 !important", t)
        self.assertIn('stroke-width="0.0"', t)
        self.assertIn("stroke-width:0px", t)
        f = self.p / "f.svg"
        f.write_text(t, encoding="utf8")
        self.assertIn("#003366", e._profile_svg(f)["colors"])

    def test_typed_position_changes(self):
        s = '<svg><path id="a" d="M0 0 L1 1"/><path id="b" d="M1 1 L0 0"/><use href="#a"/></svg>'
        with self.assertRaises(ValueError):
            e.panel_check(s, s.replace('href="#a"', 'href="#b"'), [])


if __name__ == "__main__":
    unittest.main()
