#!/usr/bin/env python3
"""Six deterministic ablation probes for latest-literature-tracker (v1.0.0)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import shutil
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENGINE = SKILL_ROOT / "scripts" / "tracker_engine.py"
DEMO_DIR = SKILL_ROOT / "examples" / "minimal-demo"


def _cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(ENGINE)] + args, capture_output=True, text=True, check=False)


def _setup(td: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, dict]:
    in_dir = td / "input"
    work = td / "work"
    out = td / "output"
    shutil.copytree(DEMO_DIR, in_dir)
    r = _cli(["init", "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--work", str(work), "--output", str(out)])
    assert r.returncode == 0, r.stdout + r.stderr
    spec = {
        "case_id": "DEMO_LATEST_TRACKER_SYNTHETIC_01",
        "status": "answered",
        "scope_boundary": "Organizer-local incremental states only; no live remote coverage, global novelty/latest-publication, or fabricated full-text/citation status is claimed.",
        "executive_summary": "Diffed t0 -> t1 over [2025-02-01..2025-02-28 UTC]: 1 new discovery, 1 delayed catch-up, 1 preprint-to-published update, 1 retraction escalated, 3 suppressed.",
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
            {"record_id": "P01", "source_rel": "prior_snapshot_t0.csv", "event_class": "already_seen_suppressed", "alert_action": "suppress", "rationale": "Preprint seen in prior watermark t0; superseded by C01."},
            {"record_id": "P02", "source_rel": "prior_snapshot_t0.csv", "event_class": "already_seen_suppressed", "alert_action": "suppress", "rationale": "Seen in prior watermark t0."},
            {"record_id": "C01", "source_rel": "current_import_t1_crossref.json", "event_class": "version_update", "alert_action": "digest", "rationale": "Journal publication promoting preprint P01 in same version chain."},
            {"record_id": "C02", "source_rel": "current_import_t1_crossref.json", "event_class": "duplicate_suppressed", "alert_action": "suppress", "rationale": "Exact DOI duplicate of already-seen P02."},
            {"record_id": "C03", "source_rel": "current_import_t1_crossref.json", "event_class": "new_discovery", "alert_action": "digest", "rationale": "Published and indexed inside February 2025 UTC window."},
            {"record_id": "C04", "source_rel": "current_import_t1_crossref.json", "event_class": "delayed_index_catchup", "alert_action": "digest", "rationale": "Published 2024-11-18 but newly indexed 2025-02-10."},
            {"record_id": "retraction_notice", "source_rel": "retraction_notice.md", "event_class": "erratum_or_retraction", "alert_action": "immediate_escalate", "rationale": "Formal publisher retraction issued 2025-02-22."},
        ],
        "alerts_dispatched": [
            {"record_id": "C01", "event_class": "version_update", "priority": "normal", "headline": "Preprint 2501.01111v1 published as 10.1000/trk.001"},
            {"record_id": "C03", "event_class": "new_discovery", "priority": "normal", "headline": "New: Chloride-Rich Argyrodite Fast Ion Conduction"},
            {"record_id": "C04", "event_class": "delayed_index_catchup", "priority": "normal", "headline": "Delayed-index catch-up: Sulfide Grain Boundary Impedance"},
            {"record_id": "retraction_notice", "event_class": "erratum_or_retraction", "priority": "high", "headline": "RETRACTION: 10.1000/trk.099"},
        ],
        "evidence_quotes": [
            {"source_rel": "retraction_notice.md", "verbatim_quote": "has been formally retracted due to irreproducible impedance spectra"}
        ],
        "exceptions": [],
        "uncertainties": ["Finite local snapshots only."],
        "change_log": ["Ran ablation fixture."],
        "contract_fields": {},
    }
    return in_dir, work, out, spec


def _build(in_dir: pathlib.Path, work: pathlib.Path, out: pathlib.Path, spec: dict) -> tuple[int, dict]:
    sp = work / "tracker-spec.json"
    sp.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    r = _cli(["build", "--spec", str(sp), "--case", str(in_dir / "sample-case.json"), "--input", str(in_dir), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out), "--strict"])
    val = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    return r.returncode, val


def run_probes() -> int:
    results = []
    # 1. Inverted UTC window
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["subscription_config"]["window_start_utc"] = "2025-03-01T00:00:00Z"
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe1_inverted_utc_window_blocked", rc == 1 and val["checks"]["utc_window_valid"] == "WARN"))

    # 2. Unclassified record omission
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["incremental_records"] = [x for x in spec["incremental_records"] if x["record_id"] != "C04"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe2_unclassified_record_caught", rc == 1 and val["checks"]["all_record_diff_100pct"] == "WARN"))

    # 3. Duplicate alert in same version chain (P01 + C01)
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        for x in spec["incremental_records"]:
            if x["record_id"] == "P01":
                x["event_class"] = "new_discovery"
        spec["alerts_dispatched"].append({"record_id": "P01", "event_class": "new_discovery", "priority": "normal", "headline": "Dup preprint alert"})
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe3_version_chain_dup_alert_caught", rc == 1 and val["checks"]["version_chain_dedup_integrity"] == "WARN"))

    # 4. Suppressed record leaked into alerts
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["alerts_dispatched"].append({"record_id": "C02", "event_class": "duplicate_suppressed", "priority": "normal", "headline": "Leaked dup"})
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe4_suppressed_alert_leak_caught", rc == 1 and val["checks"]["alert_suppression_and_retraction_hygiene"] == "WARN"))

    # 5. Unalerted retraction
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["alerts_dispatched"] = [a for a in spec["alerts_dispatched"] if a["record_id"] != "retraction_notice"]
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe5_missed_retraction_alert_caught", rc == 1 and val["checks"]["alert_suppression_and_retraction_hygiene"] == "WARN"))

    # 6. Unnegated live remote / global novelty overclaim
    with tempfile.TemporaryDirectory() as d:
        in_dir, work, out, spec = _setup(pathlib.Path(d))
        spec["executive_summary"] = "Our tracker ran live remote coverage with global latest-publication guaranteed."
        rc, val = _build(in_dir, work, out, spec)
        results.append(("probe6_live_remote_overclaim_caught", rc == 1 and val["checks"]["no_scope_overclaim_guard"] == "WARN"))

    passed = sum(1 for _, ok in results if ok)
    for name, ok in results:
        print(f"ABLATION | {name}: {'PASS' if ok else 'FAIL'}")
    print(f"ABLATION SUMMARY | {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(run_probes())
