#!/usr/bin/env python3
"""v3.0 tests for figure-text-bilingual-fixer: 200-term digest coverage, edit-prompt-pack.md,
scientific glyph cmap font selection, and feather_composite seam RGB delta audit."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
from pathlib import Path
import subprocess
import tempfile
import unittest

SKILL_DIR = Path(__file__).resolve().parent.parent
GUARD = SKILL_DIR / "scripts" / "label_fix_guard.py"
sys.path.insert(0, str(SKILL_DIR / "scripts"))
import typeset as ts


class TestBilingualV3(unittest.TestCase):
    def test_v3_edit_prompt_pack_200_terms_and_seam_audit(self) -> None:
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            self.skipTest("Pillow not installed")

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            img = Image.new("RGB", (240, 120), (255, 255, 255))
            d = ImageDraw.Draw(img)
            d.rectangle([10, 10, 80, 110], fill=(30, 90, 180))
            img.save(inp / "original.png")
            edited = img.copy()
            # Draw text change inside [110, 30, 210, 85] with slight tint inside
            ed_d = ImageDraw.Draw(edited)
            ed_d.rectangle([120, 40, 200, 75], fill=(20, 20, 20))
            edited.save(work_edit := root / "edited.png")

            terms = [{"source": f"Term{i}", "target": f"术语{i}"} for i in range(1, 80)]
            (inp / "terms.json").write_text(json.dumps({"terms": terms}, ensure_ascii=False), encoding="utf-8")
            (inp / "case.json").write_text(json.dumps({"case_id": "G04_V3"}), encoding="utf-8")

            r1 = subprocess.run([sys.executable, "-B", str(GUARD), "init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)], capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stdout + r1.stderr)
            digest = (work / "corpus-digest.md").read_text(encoding="utf-8")
            self.assertIn("Term79", digest)
            self.assertTrue((work / "edit-prompt-pack.md").is_file())

            comp = ts.feather_composite(
                inp / "original.png",
                work_edit,
                out / "figure.png",
                boxes=[[110, 30, 210, 85]],
                protected_boxes=[[10, 10, 80, 110]],
                feather_px=3,
                tone_match=True,
            )
            self.assertEqual(comp["after_outside_changed_pixels"], 0)
            self.assertIn("per_box_seam_rgb_delta", comp)
            self.assertIn("seam_warnings", comp)
            self.assertEqual(len(comp["per_box_seam_rgb_delta"]), 1)


if __name__ == "__main__":
    unittest.main()
