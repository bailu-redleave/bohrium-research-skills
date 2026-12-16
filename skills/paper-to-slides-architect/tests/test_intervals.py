"""Cited intervals are ordered pairs; the confidence level belongs to the pair."""
from pathlib import Path
import sys, unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from evidence import check_slide

A = "Group A: 2.1 (95% CI [1.5, 2.7])"
B = "Group B: 3.2 (90% CI [2.8, 3.6])"

def check(claim, lines=(A,B), **kw):
    slide = dict(bullets=[claim],source_anchors=[
        dict(source_rel="data.md",quote=s,locator=f"L{i}") for i,s in enumerate(lines,1)
    ],**kw)
    return check_slide(slide, {"data.md":"\n".join(lines)}, Path("."))

class Intervals(unittest.TestCase):
    def test_original_or_unspecified_level(self):
        for claim in ("95% CI [1.5, 2.7]", "CI [1.5, 2.7]", "90% CI (2.8, 3.6)"):
            self.assertTrue(check(claim)["metrics"])

    def test_interleaved_limits(self):
        with self.assertRaisesRegex(ValueError, "interval"):
            check("95% CI [1.5, 3.6]")

    def test_different_level(self):
        with self.assertRaisesRegex(ValueError, "interval"):
            check("90% CI [1.5, 2.7]")

    def test_reversed(self):
        with self.assertRaisesRegex(ValueError, "interval"):
            check("CI [2.7, 1.5]")

    def test_zh_negative(self):
        line="95% 置信区间（−2.5，−1.1）"
        self.assertTrue(check("95% CI [-2.5, -1.1]", (line,))["metrics"])
        with self.assertRaisesRegex(ValueError, "interval"):
            check("95% 置信区间（−2.5，2.7）", (A,line))

    def test_notes(self):
        with self.assertRaisesRegex(ValueError, "interval"):
            check("Observed",speaker_notes=dict(backup="95% CI [1.5, 3.6]"))

    def test_link_scope(self):
        q="95% CI [1.5, 2.7]"
        with self.assertRaisesRegex(ValueError,"interval"):
            check(q,(A,"95% CI [1.5, 1.8] and 2.7"),claim_links=[dict(text=q,anchor=2)])

    def test_ordinary_values(self):
        self.assertTrue(check("Ranges [1.5, 3.6]")["metrics"])
        self.assertTrue(check("Total: 1,234",("Total: 1,234",))["metrics"])
    def test_source_without_explicit_pair_uses_numeric_checks(self):
        self.assertTrue(check("95% CI [1.5, 2.7]",("95% confidence interval from 1.5 to 2.7",))["metrics"])
        with self.assertRaises(ValueError):
            check("95% CI [1.5, 2.8]",("95% confidence interval from 1.5 to 2.7",))
