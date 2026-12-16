"""Exercise review states using real native slides and synthetic sources."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ppt_engine as engine
try:
    from pptx import Presentation
except ImportError as exc:
    raise RuntimeError("Install python-pptx and Pillow to run native presentation checks.") from exc


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


class ReviewDelivery(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.inp, self.work, self.out = [self.root / s for s in ("in", "work", "out")]
        from fixture import create
        self.spec = create(self.inp, False)
        case = self.inp / "case.json"
        self.args = ["--case", str(case), "--input", str(self.inp),
                     "--work", str(self.work), "--output", str(self.out)]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(engine.main(["init", *self.args]), 0)

    def build(self, *extra):
        path = self.work / "plan.json"
        path.write_text(json.dumps(self.spec), encoding="utf8")
        opts = ["build", *self.args, "--spec", str(path),
                "--index", str(self.work / "material-index.json"), "--no-preview", *extra]
        with contextlib.redirect_stdout(io.StringIO()):
            return engine.main(opts)

    def check_review(self, reason):
        validation = read(self.out / "validation.json")
        self.assertTrue(validation["review_required"])
        self.assertTrue(validation["pptx_verified"])
        self.assertIn(reason, str(validation["warnings"]))
        self.assertEqual(read(self.out / "result.json")["status"], "partial")
        path = next(f for f in self.out.glob("*.pptx") if "backup" not in f.name)
        deck = Presentation(str(path))
        self.assertEqual(len(deck.slides), 3)
        check = subprocess.run([sys.executable, "-B", self.out / "verify_pptx_deck.py",
                                self.out, self.inp], capture_output=True)
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assertIn(b"REVIEW", check.stdout)

        return deck

    def test_negative_quotation(self):
        answer = self.work / "answer.txt"
        answer.write_text("The statement “technical file checks prove quality” is false.", encoding="utf8")
        self.assertEqual(self.build("--answer-file", str(answer)), 0)
        self.check_review("overclaim_detected")

    def test_one_evidence_failure(self):
        name = "locate"
        self.spec["slides"][0]["source_anchors"] = [
            dict(source_rel="source.md", locator="Update", quote="Recovery 93.6% at baseline.")]
        original = getattr(engine.evidence, name)
        calls = []

        def first_only(*args, **kwargs):
            calls.append(True)
            if len(calls) == 1:
                raise ValueError("one unresolved page")
            return original(*args, **kwargs)

        with patch.object(engine.evidence, name, side_effect=first_only):
            self.assertEqual(self.build(), 0)
        self.assertTrue(calls)
        self.check_review("one unresolved page")

    def test_page_audit_unavailable(self):
        with patch.object(engine, "audit_deck", side_effect=RuntimeError("audit offline")):
            self.assertEqual(self.build(), 0)
        self.check_review("audit offline")

    def test_empty_plan_is_not_success(self):
        self.spec.update(mode="from_template", slides=[], starting_deck_rel="")
        self.assertNotEqual(self.build(), 0)
        self.assertFalse(list(self.out.glob("*.pptx")))

    def test_failed_readback_keeps_reviewable_file(self):
        with patch.object(engine.specialist, "review", side_effect=RuntimeError("readback offline")):
            self.assertEqual(self.build(), 0)
        self.check_review("readback offline")
        self.assertIn("readback_incomplete", read(self.out / "page-audit.json"))

    def test_stale_deck_is_not_the_new_result(self):
        self.assertEqual(self.build(), 0)
        self.spec.update(mode="from_template", slides=[], starting_deck_rel="")
        self.assertNotEqual(self.build(), 0)
        self.assertFalse((self.out / "final.pptx").exists())
        self.assertTrue(list(self.work.glob("previous-deck-*/final.pptx")))

    def test_strict_review_retains_native_draft(self):
        answer = self.work / "claim.txt"
        answer.write_text("Technical file checks prove quality.", encoding="utf8")
        self.assertEqual(self.build("--answer-file", str(answer), "--strict"), 1)
        self.assertEqual(read(self.out / "result.json")["status"], "partial")
        self.assertEqual(len(Presentation(str(self.out / "final.pptx")).slides), 3)

    def test_unknown_source_page_stays_fatal(self):
        self.spec["slides"][0]["source_slide"] = 999
        self.assertNotEqual(self.build(), 0)
        self.assertFalse((self.out / "final.pptx").exists())

    def test_empty_mapping_with_valid_source_uses_all_original_pages(self):
        self.spec.update(mode="migrate_from_starting", slides=[])
        self.assertEqual(self.build(), 0)
        self.assertEqual(len(Presentation(str(self.out / "final.pptx")).slides), 3)
