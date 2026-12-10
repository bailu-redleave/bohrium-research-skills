#!/usr/bin/env python3
"""Offline synthetic ablation benchmark for manuscript-revision-rebuttal (6 probes)."""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import revision_engine as rev  # noqa: E402


def run_probes() -> list[tuple[str, bool, str]]:
    out: list[tuple[str, bool, str]] = []

    # 1. Compound multi-part reviewer comment detection
    txt = (
        "## Reviewer 1\n"
        "1. Please clarify the sensor calibration offset. Furthermore, provide an additional experiment on an independent cohort?\n"
        "2. Fix typo 'teh' in Introduction.\n"
    )
    items = rev.parse_reviewer_comments(txt, "reviewer-comments.md")
    ok1 = len(items) == 2 and items[0]["compound_hint"] and items[0]["actionability_hint"] == "mixed_edit_and_pending_evidence" and items[1]["actionability_hint"] == "text_editable_now"
    out.append(("compound_comment_and_triage", ok1, f"n={len(items)} comp0={items[0]['compound_hint'] if items else None}"))

    # 2. Exact-anchor patching + shifted post-edit line recomputation
    base = "# Title\n\n## Methods\nLine alpha.\nDose was 15 mg/L.\n\n## Discussion\nStrong global proof.\n"
    clean, tracked, recs = rev.apply_manuscript_edits(base, [
        {"edit_id": "E01", "op": "insert_after", "comment_ids": ["R1-C1"], "old_text": "Line alpha.", "new_text": "\nAdded line 1.\nAdded line 2."},
        {"edit_id": "E02", "op": "replace_exact", "comment_ids": ["R1-C2"], "old_text": "Strong global proof.", "new_text": "Preliminary bounded evidence within this sample."},
    ])
    ok2 = all(r["applied"] and r["post_verified"] for r in recs) and recs[1]["pre_lines"] == "L8" and recs[1]["post_lines"] == "L10" and "{++" in tracked
    out.append(("exact_patch_and_post_line_recompute", ok2, f"E02 pre={recs[1]['pre_lines']} post={recs[1]['post_lines']}"))

    # 3-6 via controlled adversarial build
    with tempfile.TemporaryDirectory() as td:
        tp = pathlib.Path(td)
        inp, work, o1, o2 = tp / "in", tp / "work", tp / "o1", tp / "o2"
        (inp / "materials").mkdir(parents=True)
        (inp / "case.json").write_text(json.dumps({
            "case_id": "SYN-REV",
            "output_contract": {"case_id": "id", "deliverable": "obj", "preserved_facts": "obj", "evidence_map": "arr", "change_log": "arr"},
        }), encoding="utf-8")
        (inp / "materials" / "manuscript-baseline.md").write_text(base, encoding="utf-8")
        (inp / "materials" / "reviewer-comments.md").write_text(txt, encoding="utf-8")
        rev.main(["init", "--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(o1)])

        # Probe 3: Skip-all laziness warning (0 edits applied despite actionable comments)
        plan_skip = {
            "case_id": "SYN-REV", "status": "partial",
            "comments": [
                {"comment_id": "R1-C1", "reviewer": "Reviewer 1", "decision": "defer_evidence", "tone": "clarify", "response_text": "Deferred.", "unresolved_note": "no data"},
                {"comment_id": "R1-C2", "reviewer": "Reviewer 1", "decision": "accept", "tone": "accept", "response_text": "We have revised the typo in Introduction.", "edit_ids": []},
            ],
            "edits": [],
        }
        (work / "p_skip.json").write_text(json.dumps(plan_skip), encoding="utf-8")
        rev.main(["build", "--plan", str(work / "p_skip.json"), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(o1)])
        v1 = json.loads((o1 / "validation.json").read_text(encoding="utf-8"))
        j1 = " | ".join(v1["warnings"])
        out.append(("phantom_edit_interception", v1["metrics"]["phantom_edits_flagged"] == 1, f"phantom={v1['metrics']['phantom_edits_flagged']}"))
        out.append(("skip_all_laziness_guard", "Skip-all laziness warning" in j1, f"found={'Skip-all laziness warning' in j1}"))

        # Probe 5 & 6: Overclaim + unit swap + aggressive tone
        plan_bad = {
            "case_id": "SYN-REV", "status": "answered",
            "comments": [
                {"comment_id": "R1-C1", "reviewer": "Reviewer 1", "decision": "accept", "tone": "polite_rebuttal",
                 "response_text": "The reviewer is obviously wrong. We performed additional wet-lab experiments and manuscript has been accepted.",
                 "edit_ids": ["E01"]},
                {"comment_id": "R1-C2", "reviewer": "Reviewer 1", "decision": "decline_clarify", "tone": "clarify",
                 "response_text": "Checked full text: we accessed the full online peer-review report via the url."},
            ],
            "edits": [
                {"edit_id": "E01", "op": "replace_exact", "comment_ids": ["R1-C1"], "old_text": "Dose was 15 mg/L.", "new_text": "Dose was 15 ug/L."},
            ],
        }
        (work / "p_bad.json").write_text(json.dumps(plan_bad), encoding="utf-8")
        rev.main(["build", "--plan", str(work / "p_bad.json"), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(o2)])
        v2 = json.loads((o2 / "validation.json").read_text(encoding="utf-8"))
        out.append(("controlled_exercise_overclaim_guard", v2["metrics"]["overclaims_flagged"] >= 3, f"overclaims={v2['metrics']['overclaims_flagged']}"))
        out.append(("unit_swap_and_tone_guard", v2["metrics"]["unit_swaps"] == 1 and v2["metrics"]["tone_flags"] >= 1, f"units={v2['metrics']['unit_swaps']} tone={v2['metrics']['tone_flags']}"))

        # Probe 7: Chained same-paragraph tracked-changes completeness (v3 fix over v2 silent drop!)
        c7, t7, r7 = rev.apply_manuscript_edits(
            "## Discussion\nOur method proves universal generalization everywhere.\n",
            [
                {"edit_id": "E01", "op": "replace_exact", "comment_ids": ["R1-C1a"], "old_text": "proves universal generalization everywhere.", "new_text": "shows bounded performance on n = 48."},
                {"edit_id": "E02", "op": "insert_after", "comment_ids": ["R1-C1b"], "old_text": "on n = 48.", "new_text": " External cohorts remain to be tested."},
            ],
        )
        ok7 = ("[E01" in t7) and ("[E02" in t7) and ("External cohorts remain" in c7)
        out.append(("chained_same_para_tracked_guarantee", ok7, f"e1={'[E01' in t7} e2={'[E02' in t7}"))

        # Probe 8: Broken prior-round commitment detection
        o3 = tp / "o3"
        (work / "blk_broken.txt").write_text(
            "=== meta\nstatus: answered\n\n"
            "=== comment R1-C1\nreviewer: Reviewer 1\ndecision: defer_evidence\ntone: clarify\n"
            "response: Deferred pending raw cohort.\nunresolved_note: Pending cohort.\n\n"
            "=== comment R1-C2\nreviewer: Reviewer 1\ndecision: accept\ntone: accept\n"
            "response: Fixed typo.\n\n"
            "=== edit E01\nop: replace_exact\ncomment_ids: R1-C2\nold_text: Strong global proof.\nnew_text: Bounded preliminary finding.\n\n"
            "=== commitment PR01\nround: Round 1\ncomment_id: R1-C2\nstatus: verified_preserved\n"
            "verify_phrase: NONEXISTENT_PHRASE_XYZ\npromise: Keep phrase intact.\n",
            encoding="utf-8",
        )
        rev.main(["build", "--blocks", str(work / "blk_broken.txt"), "--case", str(inp / "case.json"), "--input", str(inp), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(o3)])
        v3 = json.loads((o3 / "validation.json").read_text(encoding="utf-8"))
        out.append(("broken_prior_commitment_guard", v3["metrics"]["broken_prior_commitments"] == 1 and v3["checks"]["prior_round_commitments"] == "WARN", f"broken={v3['metrics']['broken_prior_commitments']}"))

    return out


def main() -> int:
    rows = run_probes()
    passed = sum(1 for _, ok, _ in rows if ok)
    print(f"=== Synthetic Ablation: {passed}/{len(rows)} PASS ===")
    for name, ok, detail in rows:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
