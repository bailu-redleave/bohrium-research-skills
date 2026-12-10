#!/usr/bin/env python3
"""End-to-end verification tests for latest-literature-tracker (v1.0.0)."""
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
ENGINE = SKILL_ROOT / "scripts" / "tracker_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


class TestLatestLiteratureTracker(unittest.TestCase):
    def _cli(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)

    def test_e2e_crossref_europepmc_idempotency_and_verify_cli(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            td = pathlib.Path(d)
            in_dir = td / "input"
            work = td / "work"
            out = td / "output"
            shutil.copytree(DEMO_DIR, in_dir)

            # Add synthetic EuropePMC JSON response + empty unreadable file inside temp input
            (in_dir / "europepmc_t1.json").write_text(json.dumps({
                "resultList": {
                    "result": [
                        {
                            "id": "EPMC01",
                            "pmid": "39123456",
                            "doi": "10.1000/trk.003",
                            "title": "Chloride-Rich Argyrodite Fast Ion Conduction at 298 K",
                            "firstPublicationDate": "2025-02-19",
                            "firstIndexDate": "2025-02-21",
                            "pubType": "journal article",
                        }
                    ]
                }
            }), encoding="utf-8")
            (in_dir / "broken_empty.json").write_text("", encoding="utf-8")

            r_init = self._cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
            self.assertEqual(r_init.returncode, 0, r_init.stdout + r_init.stderr)
            m_idx = json.loads((work / "material-index.json").read_text(encoding="utf-8"))
            # 3 version/dup chains: (P01,C01), (P02,C02), (C03,EPMC01)
            self.assertEqual(m_idx["version_chains_count"], 3)
            self.assertEqual(len(m_idx["unreadable_files"]), 1)

            ans_p = work / "answer.md"
            ans_p.write_text("No live remote coverage, global novelty/latest-publication, or fabricated full-text/citation status is claimed.\n", encoding="utf-8")
            spec = {
                "case_id": "DEMO_LATEST_TRACKER_SYNTHETIC_01",
                "status": "answered",
                "scope_boundary": "Organizer-local incremental import states only; no live remote coverage or global latest-publication completeness is claimed.",
                "executive_summary": "Verified watermark diff t0 -> t1 with 3 version/duplicate chains, 4 deduplicated alerts, and 1 quarantined empty file.",
                "subscription_config": {
                    "subscription_id": "sub_sse_2025",
                    "topic_query": "solid electrolyte Li-ion",
                    "timezone": "UTC",
                    "window_start_utc": "2025-02-01T00:00:00Z",
                    "window_end_utc": "2025-02-28T23:59:59Z",
                    "prior_watermark_id": "snapshot_t0",
                    "current_watermark_id": "snapshot_t1",
                    "delayed_indexing_catchup_enabled": True,
                },
                "alert_policy": {"max_digest_items": 20, "suppress_already_seen": True, "suppress_duplicates": True, "escalate_retractions_immediately": True},
                "incremental_records": [
                    {"record_id": "P01", "source_rel": "prior_snapshot_t0.csv", "event_class": "already_seen_suppressed", "alert_action": "suppress", "rationale": "Seen in t0; superseded by C01."},
                    {"record_id": "P02", "source_rel": "prior_snapshot_t0.csv", "event_class": "already_seen_suppressed", "alert_action": "suppress", "rationale": "Seen in t0."},
                    {"record_id": "C01", "source_rel": "current_import_t1_crossref.json", "event_class": "version_update", "alert_action": "digest", "rationale": "Published version of preprint P01."},
                    {"record_id": "C02", "source_rel": "current_import_t1_crossref.json", "event_class": "duplicate_suppressed", "alert_action": "suppress", "rationale": "Duplicate of P02."},
                    {"record_id": "C03", "source_rel": "current_import_t1_crossref.json", "event_class": "new_discovery", "alert_action": "digest", "rationale": "New discovery in Feb 2025 window."},
                    {"record_id": "EPMC01", "source_rel": "europepmc_t1.json", "event_class": "duplicate_suppressed", "alert_action": "suppress", "rationale": "EuropePMC duplicate of Crossref C03 (DOI 10.1000/trk.003)."},
                    {"record_id": "C04", "source_rel": "current_import_t1_crossref.json", "event_class": "delayed_index_catchup", "alert_action": "digest", "rationale": "Published 2024-11-18, newly indexed 2025-02-10."},
                    {"record_id": "retraction_notice", "source_rel": "retraction_notice.md", "event_class": "erratum_or_retraction", "alert_action": "immediate_escalate", "rationale": "Formal retraction issued 2025-02-22."},
                ],
                "alerts_dispatched": [
                    {"record_id": "C01", "event_class": "version_update", "priority": "normal", "headline": "Preprint P01 published as C01"},
                    {"record_id": "C03", "event_class": "new_discovery", "priority": "normal", "headline": "New: Argyrodite Fast Ion Conduction"},
                    {"record_id": "C04", "event_class": "delayed_index_catchup", "priority": "normal", "headline": "Delayed-index catch-up: Sulfide Impedance"},
                    {"record_id": "retraction_notice", "event_class": "erratum_or_retraction", "priority": "high", "headline": "RETRACTION: 10.1000/trk.099"},
                ],
                "evidence_quotes": [
                    {"source_rel": "retraction_notice.md", "verbatim_quote": "has been formally retracted due to irreproducible impedance spectra"}
                ],
                "exceptions": [{"source_rel": "broken_empty.json", "issue": "empty_file", "impact": "Quarantined."}],
                "uncertainties": ["Finite local snapshot only."],
                "change_log": ["Executed E2E tracker test."],
                "contract_fields": {},
            }
            sp = work / "tracker-spec.json"
            sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")

            r_bld1 = self._cli([
                "build", "--spec", str(sp), "--answer-file", str(ans_p),
                "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir),
                "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(r_bld1.returncode, 0, r_bld1.stdout + r_bld1.stderr)
            val1 = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val1["status"], "PASS", val1)

            # Verify idempotency: second build produces identical idempotency_key
            r_bld2 = self._cli([
                "build", "--spec", str(sp), "--answer-file", str(ans_p),
                "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir),
                "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict",
            ])
            self.assertEqual(r_bld2.returncode, 0)
            val2 = json.loads((out / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val1["idempotency_key"], val2["idempotency_key"])

            # Verify standalone verify_increment.py
            r_ver = subprocess.run(
                [sys.executable, str(out / "verify_increment.py"), "--output-dir", str(out), "--input-dir", str(in_dir)],
                capture_output=True, text=True, check=False,
            )
            self.assertEqual(r_ver.returncode, 0, r_ver.stdout + r_ver.stderr)


if __name__ == "__main__":
    unittest.main()
