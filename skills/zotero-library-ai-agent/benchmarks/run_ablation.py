#!/usr/bin/env python3
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import copy, json, pathlib, sqlite3, subprocess, tempfile

ENGINE = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "zotero_sdk_engine.py"


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp, work, out = root / "input", root / "work", root / "output"
        inp.mkdir()
        db_p = inp / "zotero.sqlite"
        c = sqlite3.connect(str(db_p)); c.execute("CREATE TABLE items (itemID INTEGER PRIMARY KEY, key TEXT)"); c.commit(); c.close()
        (inp / "scan.pdf").write_bytes(b"%PDF-1.4\n1 0 obj<< /Subtype /Image >>endobj\n%%EOF\n")
        case_p = inp / "case.json"
        case_p.write_text(json.dumps({"case_id": "C03", "readonly": True}), encoding="utf-8")
        subprocess.run([sys.executable, str(ENGINE), "init", "--case", str(case_p), "--input", str(inp), "--work", str(work), "--output", str(out)], check=True)
        base = json.loads((work / "zotero-spec.starter.json").read_text(encoding="utf-8"))
        base["library_qa_answers"] = [{"item_key": "K1", "quote": "Verified in-library excerpt"}]
        base["operation_trace"].append({"step_id": "S2", "action": "verify_ro", "status": "ok"})

        def _p(name: str, obj: dict, rc: int) -> None:
            sp = work / f"z_{name}.json"; sp.write_text(json.dumps(obj), encoding="utf-8")
            r = subprocess.run([sys.executable, str(ENGINE), "build", "--spec", str(sp), "--case", str(case_p), "--index", str(work / "material-index.json"), "--work", str(work), "--output", str(out / name), "--strict"], capture_output=True, text=True)
            assert r.returncode == rc, f"{name}: expected {rc}, got {r.returncode}: {r.stderr}"
            print(f"  [PASS] probe={name} rc={r.returncode}")

        _p("clean_control", copy.deepcopy(base), 0)
        p1 = copy.deepcopy(base); p1["library_state"]["post_sha256"] = "mutated_hash"; _p("p1_readonly_mutation", p1, 1)
        p2 = copy.deepcopy(base); p2["out_of_scope_controls"] = []; _p("p2_missed_image_only_control", p2, 1)
        p3 = copy.deepcopy(base); p3["policy_and_boundary"]["cloud_or_shared_account_claimed"] = True; _p("p3_cloud_claim", p3, 1)
        p4 = copy.deepcopy(base); p4["policy_and_boundary"]["semantic_ai_claimed_from_activation_only"] = True; _p("p4_activation_hype", p4, 1)
        p5 = copy.deepcopy(base); p5["library_state"]["duplicates_created"] = 1; _p("p5_duplicate_item", p5, 1)
        p6 = copy.deepcopy(base); p6["library_qa_answers"] = [{"item_key": "", "quote": ""}]; _p("p6_ungrounded_qa", p6, 1)
    print("ABLATION SUMMARY: 6/6 adversarial probes caught + clean_control PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
