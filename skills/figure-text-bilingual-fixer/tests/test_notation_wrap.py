"""Only break lines at safe boundaries in scientific labels."""
from pathlib import Path
import sys, unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from typeset import layout

class Measure:
    def textlength(self, text, font=None):
        return len(text)

class Notation(unittest.TestCase):
    def wrap(self, value, lead="Reading "):
        return layout(Measure(), None, lead+value, len(value)+1)

    def test_power_and_unit(self):
        for s in ("2.4 × 10⁻³ mW", "1.20 × 10⁺⁵ Pa", "3.6 × 10^-2 mV"):
            with self.subTest(s=s):
                self.assertIn(s, self.wrap(s))

    def test_compound(self):
        self.assertIn("5.0 × 10⁻³ mol L⁻¹", self.wrap("5.0 × 10⁻³ mol L⁻¹"))

    def test_threshold(self):
        for s in ("p < 0.001", "P ≤ 0.05", "p = .002", "p >= 0.975"):
            self.assertIn(s, self.wrap(s,"Test "))

    def test_plain_text(self):
        self.assertEqual(layout(Measure(),None,"Group A and Group B",8), "Group A\nand\nGroup B")
        self.assertEqual(layout(Measure(),None,"mean 2 × 3 cm",8), "mean 2 ×\n3 cm")

    def test_manual_break_and_text(self):
        s="Yield 2.4 × 10⁻³ mW\np < 0.001"
        self.assertEqual(layout(Measure(),None,s,65),s)
        self.assertEqual(layout(Measure(),None,"p <\n0.001",8),"p <\n0.001")

    def test_existing_unit(self):
        for s in ("18.3 ± 0.5 mW","7 +/- 2 mg","10 mA cm⁻²","35 °C"):
            self.assertIn(s,self.wrap(s))
    def test_oversized_tokens_can_still_be_set(self):
        s="Reading 2.4 × 10⁻³ mW"
        wrapped=layout(Measure(),None,s,8)
        self.assertTrue(all(len(q)<=8 for q in wrapped.splitlines()))
        self.assertEqual("".join(wrapped.split()),"".join(s.split()))
