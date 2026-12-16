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
        import shutil
        shutil.copytree(ROOT / "examples/minimal-demo", self.inp)
        case = self.inp / "sample-case.json"
        self.spec = read(ROOT / "assets/deck-spec-template.json")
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
        verify = [sys.executable, "-B", self.out / "verify_delivery.py",
                  "--input-dir", self.inp, "--with-domain"]
        self.assertNotEqual(subprocess.run(verify, capture_output=True).returncode, 0)
        self.assertEqual(subprocess.run(verify + ["--allow-review"], capture_output=True).returncode, 0)
        path.write_bytes(path.read_bytes() + b"altered")
        self.assertNotEqual(subprocess.run(verify + ["--allow-review"], capture_output=True).returncode, 0)
        return deck

    def test_negative_quotation(self):
        answer = self.work / "answer.txt"
        answer.write_text("The statement “technical file checks prove quality” is false.", encoding="utf8")
        self.assertEqual(self.build("--answer-file", str(answer)), 0)
        self.check_review("overclaim_detected")

    def test_one_evidence_failure(self):
        name = "check_slide"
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
        self.spec["slides"] = []
        self.assertNotEqual(self.build(), 0)
        self.assertFalse(list(self.out.glob("*.pptx")))
