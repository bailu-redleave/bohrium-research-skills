#!/usr/bin/env python3
"""Unit and end-to-end tests for claim-evidence-verifier."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "verify_engine.py"
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import verify_engine as ve


class TestClaimEvidenceVerifier(unittest.TestCase):
    def test_cli_help_smoke(self) -> None:
        p = subprocess.run([sys.executable, str(ENGINE), "--help"], capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0)
        self.assertIn("init", p.stdout)
        self.assertIn("build", p.stdout)

    def test_end_to_end_clean_demo_and_strict_contract(self) -> None:
        demo_dir = SKILL_ROOT / "examples" / "minimal-demo"
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            work, out = root / "work", root / "out"
            rc_i = ve.main([
                "init",
                "--case", str(demo_dir / "sample-case.json"),
                "--input", str(demo_dir),
                "--work", str(work),
                "--output", str(out),
            ])
            self.assertEqual(rc_i, 0)
            self.assertTrue((work / "material-index.json").is_file())
            self.assertTrue((work / "case-brief.md").is_file())
            self.assertTrue((work / "verify-spec.starter.json").is_file())
            self.assertTrue((work / ".checkpoint_sha").is_file())
            ckpt = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(ckpt["status"], "partial")
            self.assertEqual(ckpt["case_id"], "SYNTHETIC_CLAIM_DEMO_001")

            spec = {
                "case_id": "SYNTHETIC_CLAIM_DEMO_001",
                "status": "answered",
                "executive_summary": "Audited 2 claims: C01 partially supported (45 mV verified, 100 h untested), C02 contradicted by null salt-tolerance result.",
                "claims": [
                    {
                        "claim_id": "C01",
                        "claim_text": "Catalyst X reduced reaction overpotential by 45 mV compared with unmodified carbon (p < 0.01) and prevented degradation over 100 hours in alkaline media.",
                        "verdict": "partially_supported",
                        "rationale": "45 mV reduction (p = 0.004 < 0.01) is supported, whereas 100 h durability was not evaluated (unsupported extrapolation -> insufficient_evidence).",
                        "sub_claims": [
                            {
                                "sub_claim_id": "C01.1",
                                "dimension": "comparison",
                                "text": "Catalyst X lowered overpotential by 45 mV vs unmodified carbon (p < 0.01).",
                                "verdict": "supported",
                                "evidence": [{
                                    "source_id": "sample-paper.md",
                                    "location": "Results",
                                    "quote": "Catalyst X lowered the overpotential by 45 mV relative to unmodified carbon (p = 0.004, n = 6).",
                                    "stance": "supports",
                                }],
                                "rationale": "Exact numeric and statistical match.",
                            },
                            {
                                "sub_claim_id": "C01.2",
                                "dimension": "scope",
                                "text": "Prevented degradation over 100 hours in alkaline media.",
                                "verdict": "insufficient_evidence",
                                "evidence": [{
                                    "source_id": "sample-paper.md",
                                    "location": "Discussion & Limitations",
                                    "quote": "Chronopotentiometry was limited to 24 h in 1 M KOH; longer-term 100 h durability was not evaluated.",
                                    "stance": "limits",
                                }],
                                "rationale": "100 h stability untested; extrapolation is insufficient_evidence, not contradicted.",
                            },
                        ],
                        "evidence": [{
                            "source_id": "sample-paper.md",
                            "location": "Results",
                            "quote": "Catalyst X lowered the overpotential by 45 mV relative to unmodified carbon (p = 0.004, n = 6).",
                            "stance": "supports",
                        }],
                        "scope_and_limitations": ["Tested only to 24 h in 1 M KOH."],
                    },
                    {
                        "claim_id": "C02",
                        "claim_text": "Adding 10 mM NaCl significantly increased catalyst turnover frequency.",
                        "verdict": "contradicted",
                        "rationale": "Explicitly contradicted by Results showing no significant difference (p = 0.42).",
                        "evidence": [{
                            "source_id": "sample-paper.md",
                            "location": "Results",
                            "quote": "adding 10 mM NaCl produced no significant difference in turnover frequency compared with salt-free electrolyte (p = 0.42, n = 6).",
                            "stance": "contradicts",
                        }],
                    },
                ],
                "uncertainties": {"source_gap": ["No 100 h test data"], "conflicting_evidence": [], "human_confirmation_needed": [], "runtime_blocked": []},
                "change_log": [{"step": "build", "detail": "Verified 2 claims."}],
            }
            spec_p = work / "verify-spec.json"
            spec_p.write_text(json.dumps(spec), encoding="utf-8")

            rc_b = ve.main([
                "build",
                "--spec", str(spec_p),
                "--case", str(demo_dir / "sample-case.json"),
                "--input", str(demo_dir),
                "--index", str(work / "material-index.json"),
                "--work", str(work),
                "--output", str(out),
                "--strict",
            ])
            self.assertEqual(rc_b, 0)
            self.assertFalse((work / ".checkpoint_sha").exists())
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertTrue(val["valid"])
            self.assertEqual(val["warnings"], [])
            for k, st in val["checks"].items():
                self.assertEqual(st, "PASS", f"Check failed: {k}")

            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["case_id"], "SYNTHETIC_CLAIM_DEMO_001")
            self.assertEqual(res["status"], "answered")
            # additionalProperties=false enforced
            self.assertEqual(set(res.keys()), {"case_id", "status", "summary", "claims", "sources", "uncertainties", "artifacts"})
            for fname in ("verification-report.md", "evidence-audit-checklist.md", "evidence-cards.csv", "subclaims-audit.csv", "conflicts-and-limits.md", "validation.json"):
                self.assertTrue((out / fname).is_file(), f"Missing output {fname}")
            self.assertTrue((work / "corpus-digest.md").is_file())

    def test_missing_claim_and_ungrounded_quote_warning(self) -> None:
        demo_dir = SKILL_ROOT / "examples" / "minimal-demo"
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            work, out = root / "work", root / "out"
            ve.main(["init", "--case", str(demo_dir / "sample-case.json"), "--input", str(demo_dir), "--work", str(work), "--output", str(out)])
            bad_spec = {
                "case_id": "SYNTHETIC_CLAIM_DEMO_001",
                "status": "answered",
                "claims": [{
                    "claim_id": "C01",
                    "claim_text": "Catalyst X reduced reaction overpotential by 45 mV.",
                    "verdict": "supported",
                    "rationale": "Fabricated quote test.",
                    "evidence": [{"source_id": "sample-paper.md", "location": "Results", "quote": "Catalyst X lowered overpotential by 999 mV.", "stance": "supports"}],
                }],
            }
            sp = work / "bad.json"
            sp.write_text(json.dumps(bad_spec), encoding="utf-8")
            rc = ve.main([
                "build", "--spec", str(sp), "--case", str(demo_dir / "sample-case.json"),
                "--input", str(demo_dir), "--index", str(work / "material-index.json"),
                "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(rc, 1)
            val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["checks"]["claim_coverage_100pct"], "WARN")
            self.assertEqual(val["checks"]["quote_grounding_5level"], "WARN")


if __name__ == "__main__":
    unittest.main()
