#!/usr/bin/env python3
"""End-to-end verification tests for thesis-chapter-architect (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "thesis_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"
sys.path.insert(0, str(SKILL_ROOT / "benchmarks"))
from run_ablation import _baseline_spec  # noqa: E402


class TestThesisChapterArchitect(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_init_build_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)
            (in_dir / "corrupt_appendix.txt").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            m_idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(m_idx["workorder_targets"]), 2)
            self.assertEqual(len(m_idx["unreadable_files"]), 1)

            spec = _baseline_spec()
            spec["input_chapters"].append({
                "source_rel": "corrupt_appendix.txt",
                "role": "unreadable_quarantined",
                "edit_status": "quarantined",
                "summary": "Empty file quarantined.",
            })
            spec["exceptions"].append({"source_rel": "corrupt_appendix.txt", "issue": "empty_file", "impact": "Quarantined."})

            ans_p = work / "answer.md"
            ans_p.write_text(
                "Executed organizer-edit-workorder.json over sectioned editable working chapters (not a finalized complete thesis). "
                "We did not query online Crossref and still require author confirmation for [Unknown2021].\n",
                encoding="utf-8",
            )
            sp = work / "thesis-spec.json"
            sp.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

            r_bld = self._cli([
                "build", "--spec", str(sp), "--answer-file", str(ans_p),
                "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir),
                "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(r_bld.returncode, 0, r_bld.stdout + r_bld.stderr)

            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["status"], "PASS")
            self.assertEqual(val["chapters_emitted"], 2)
            self.assertEqual(val["quotes_grounded"], 1)

            r_ver = subprocess.run(
                [sys.executable, str(out / "verify_thesis_revision.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)
            self.assertIn("chapters=2", r_ver.stdout)


if __name__ == "__main__":
    unittest.main()
