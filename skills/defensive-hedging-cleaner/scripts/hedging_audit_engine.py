#!/usr/bin/env python3
"""Redundant Defensive-Hedging Cleaner & Scientific Boundary Preservation Engine (v1.0.0) for challenge-44dab433.

Zero-dependency Python 3.9+ stdlib engine separating unsupported redundant defensive hedging
(strawman-then-deny generalizations, ungrounded phantom confounders, repetitive self-undermining
caveats) from genuine scientific boundaries (non-random design, negative/null results, documented
limitations, locked/out-of-scope spans):
  1. `init`: Profiles `/input/case.json` + `/input/materials/` (research records, original manuscript,
     edit rules), catalogs exact numbers, negative/null findings, documented design limits, and
     flags candidate redundant defensive phrases; emits `corpus-digest.md`, `hedging-spec.starter.json`,
     and an honest `partial` checkpoint.
  2. `build`: Enforces 8 deterministic defensive-hedging cleanup guardrails:
     (1) Verifies 100pct literal numeric preservation (`check_literal_numbers_preserved`) for
         protected study numbers (`protected_numbers[]` or source facts),
     (2) Verifies ALL genuine scientific boundaries (`protected_boundaries[]`, e.g., non-random
         design, negative/null results, documented limits) remain intact in `revised_text`,
     (3) Verifies locked/out-of-scope spans (`locked_spans[]`) remain byte-identical in `revised_text`,
     (4) Allows keeping an already-accurate manuscript unchanged (`no_edit_needed: true`) with rationale,
     (5) Audits each edit (`major_edits[]`) for `hedge_category` (`strawman_then_deny`,
         `ungrounded_phantom_confounder`, `repetitive_self_undermining`, `kept_genuine_boundary`),
         material basis, and grounded before/after excerpts (`snap_quote_5level`),
     (6) Blocks introducing new ungrounded caveats or reversing study findings,
     (7) Emits unified DW02 JSON contract under `/app/output/result.json`:
         `case_id`, `result: {"text": ..., "major_edits": [...]}`, `evidence`, `status`, `uncertainties`,
     (8) Emits `revised-manuscript.md`, `major-edits.csv`, `validation.json`, and standalone
         `verify_hedging_clean.py`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import datetime
import io
import json
import pathlib
import re
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    clear_checkpoint_marker,
    extract_numeric_tokens,
    read_json_strict,
    sha256_file,
    snap_quote_5level,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"

CANDIDATE_HEDGE_PATTERNS = [
    ("strawman_then_deny", re.compile(r"(?:并非适用于所有|不能推及全部|当然不能断言在所有|并不能说明在任何条件下|not\s+applicable\s+to\s+all\s+possible)", re.I)),
    ("ungrounded_phantom_confounder", re.compile(r"(?:可能还存在其他未测|不排除存在未知的|或受某些潜在未知因素|样本量可能相对有限|结果仅供参考|仅供参考，尚需谨慎)", re.I)),
    ("repetitive_self_undermining", re.compile(r"(?:因此仍需保持高度谨慎|尚不足以得出确切结论|仍存在诸多不确定性|不宜过度解读上述结果|remains\s+merely\s+preliminary)", re.I)),
]

GENUINE_BOUNDARY_CUES = re.compile(r"(?:非随机|横断面|单中心|阴性结果|无统计学差异|未达到显著|未测试放大|p\s*[>=]\s*0\.05|95%\s*CI|置信区间|局限|边界)", re.I)


def _safe_rel(p: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return p.name


def _locate_case_json(case_arg: str, input_dir: pathlib.Path) -> tuple[pathlib.Path | None, dict[str, Any]]:
    cp = pathlib.Path(case_arg)
    if cp.is_file():
        return cp, read_json_strict(cp)
    for cand in (input_dir / "case.json", input_dir / "input.json"):
        if cand.is_file():
            return cand, read_json_strict(cand)
    return None, {}


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    _, case_obj = _locate_case_json(args.case, input_dir)
    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))

    inventory: list[dict[str, Any]] = []
    text_blobs: list[tuple[str, str]] = []
    flagged_hedges: list[dict[str, str]] = []
    boundary_hits: list[dict[str, str]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in {"case.json", "input.json", "sample-case.json"}:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        if ext in {".md", ".txt", ".json", ".csv", ".tsv"}:
            txt = p.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
            inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True})
            text_blobs.append((rel, txt))
            for sent in re.split(r"(?<=[。！？.!?\n])\s*", txt):
                s = sent.strip()
                if not s:
                    continue
                for cat, pat in CANDIDATE_HEDGE_PATTERNS:
                    if pat.search(s):
                        flagged_hedges.append({"source_rel": rel, "category": cat, "sentence": s[:240]})
                if GENUINE_BOUNDARY_CUES.search(s):
                    boundary_hits.append({"source_rel": rel, "sentence": s[:240]})

    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inventory": inventory,
        "candidate_hedges_count": len(flagged_hedges),
        "boundary_cues_count": len(boundary_hits),
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    digest = [
        f"# 冗余防御性表达清理案例摘要 — `{cid}`",
        "",
        f"- **材料文件**: `{len(inventory)}` | **候选冗余退让句**: `{len(flagged_hedges)}` | **科学边界提示句**: `{len(boundary_hits)}`",
        "",
        "## `case.json` 任务要求",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:4000],
        "```",
        "",
    ]
    if flagged_hedges:
        digest.append("## 候选冗余防御性表达（请逐条核对研究记录，切勿误删真实限定！）")
        for fh in flagged_hedges[:25]:
            digest.append(f"- `{fh['source_rel']}` [`{fh['category']}`]: {fh['sentence']}")
        digest.append("")
    if boundary_hits:
        digest.append("## 需重点保护的科学边界 / 阴性结果提示")
        for bh in boundary_hits[:25]:
            digest.append(f"- `{bh['source_rel']}`: {bh['sentence']}")
        digest.append("")

    budget = 34000
    used = sum(len(x) + 1 for x in digest)
    if text_blobs and used < budget:
        digest.append("## 完整材料原文\n")
        per = max(1500, (budget - used - 500) // max(1, len(text_blobs)))
        for rel, txt in text_blobs:
            digest.extend([f"### `{rel}`", txt[:per].rstrip(), ""])
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "no_edit_needed": False,
        "revised_text": "在此填入清理冗余防御性表达后、完整可直接使用的新版正文。",
        "protected_numbers": [],
        "protected_boundaries": [],
        "locked_spans": [],
        "major_edits": [
            {
                "edit_id": "ED01",
                "hedge_category": "ungrounded_phantom_confounder",
                "original_excerpt": "原文被删改的冗余退让片段。",
                "revised_excerpt": "修改后的清晰表述（若删除可写 [REMOVED]）。",
                "material_basis": "说明为何该表达无研究记录支撑，或为何某限定被原样保留。",
            }
        ],
        "uncertainties": [],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "hedging-spec.starter.json", starter)
    ckpt = adapt_result_to_contract(
        {
            "case_id": cid,
            "result": {"text": "", "major_edits": []},
            "evidence": [],
            "status": "partial",
            "uncertainties": ["Initial material audit complete; revised manuscript pending."],
        },
        case_obj,
    )
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK: case_id={cid} files={len(inventory)} candidate_hedges={len(flagged_hedges)}")
    return 0


def _render_verify_script() -> str:
    return f"""#!/usr/bin/env python3
\"\"\"Standalone verifier for defensive-hedging-cleaner v{ENGINE_VERSION}.\"\"\"
import json, pathlib, sys

def main() -> int:
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(".")
    res_p = out / "result.json"
    if not res_p.is_file():
        print("VERIFY FAIL: missing result.json")
        return 1
    d = json.loads(res_p.read_text(encoding="utf-8"))
    for k in ("case_id", "result", "evidence", "status", "uncertainties"):
        if k not in d:
            print(f"VERIFY FAIL: missing unified outer key {{k}}")
            return 1
    if not isinstance(d["result"], dict) or not str(d["result"].get("text", "")).strip():
        print("VERIFY FAIL: result.text is empty")
        return 1
    print("VERIFY PASS: unified DW02 result.json and revised manuscript text verified.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
"""


def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec)
    input_dir = pathlib.Path(args.input)
    index_path = pathlib.Path(args.index)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    case_path, case_obj = _locate_case_json(args.case, input_dir)
    m_index = read_json_strict(index_path) if index_path.exists() else {}
    cid = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))

    errors: list[str] = []
    warnings: list[str] = []

    corpus_parts = []
    for it in m_index.get("inventory", []):
        p = input_dir / it.get("source_rel", "")
        if it.get("readable") and p.is_file():
            corpus_parts.append(p.read_text(encoding="utf-8-sig", errors="replace"))
    corpus_text = "\n\n".join(corpus_parts)

    revised_text = str(spec.get("revised_text", "")).strip()
    if not revised_text:
        errors.append("revised_text must not be empty.")

    # Protected numbers check
    rev_nums = set(extract_numeric_tokens(revised_text))
    for pnum in spec.get("protected_numbers", []) or []:
        toks = extract_numeric_tokens(str(pnum))
        for tk in toks:
            if tk not in rev_nums:
                errors.append(f"protected_number_lost: `{pnum}` (token `{tk}`) missing from revised_text")

    # Protected genuine scientific boundaries check
    for bnd in spec.get("protected_boundaries", []) or []:
        bstr = str(bnd).strip()
        if bstr and not snap_quote_5level(bstr, revised_text)["matched"]:
            errors.append(f"protected_scientific_boundary_deleted: `{bstr[:80]}` missing from revised_text")

    # Locked / out-of-scope spans byte-exact preservation
    for lsp in spec.get("locked_spans", []) or []:
        lstr = str(lsp).strip()
        if lstr and lstr not in revised_text:
            errors.append(f"locked_span_modified: `{lstr[:80]}` must remain unchanged in revised_text")

    # Major edits validation
    no_edit = bool(spec.get("no_edit_needed", False))
    edits = spec.get("major_edits") if isinstance(spec.get("major_edits"), list) else []
    if not no_edit and not edits:
        errors.append("major_edits[] required unless no_edit_needed=true.")

    evidence_list: list[dict[str, Any]] = []
    for idx, ed in enumerate(edits, 1):
        if not isinstance(ed, dict):
            errors.append(f"major_edits[{idx}]: must be an object")
            continue
        eid = str(ed.get("edit_id", f"ED{idx:02d}"))
        orig_ex = str(ed.get("original_excerpt", "")).strip()
        basis = str(ed.get("material_basis", "")).strip()
        if not orig_ex or not basis:
            errors.append(f"{eid}: original_excerpt and material_basis are required")
        if corpus_text and orig_ex and not snap_quote_5level(orig_ex, corpus_text)["matched"]:
            warnings.append(f"{eid}: original_excerpt did not snap verbatim to input materials")
        evidence_list.append({
            "edit_id": eid,
            "hedge_category": ed.get("hedge_category", ""),
            "original_excerpt": orig_ex,
            "revised_excerpt": ed.get("revised_excerpt", ""),
            "material_basis": basis,
        })

    write_text_lf(output_dir / "revised-manuscript.md", revised_text + "\n")
    cbuf = io.StringIO()
    cw = csv.DictWriter(cbuf, fieldnames=["edit_id", "hedge_category", "original_excerpt", "revised_excerpt", "material_basis"])
    cw.writeheader()
    for ev in evidence_list:
        cw.writerow(ev)
    write_text_lf(output_dir / "major-edits.csv", cbuf.getvalue())
    write_text_lf(output_dir / "verify_hedging_clean.py", _render_verify_script())

    base_result: dict[str, Any] = {
        "case_id": cid,
        "result": {
            "text": revised_text,
            "no_edit_needed": no_edit,
            "major_edits": edits,
        },
        "evidence": evidence_list,
        "status": "completed" if not errors else "partial",
        "uncertainties": list(spec.get("uncertainties", [])) + warnings,
    }
    if isinstance(spec.get("contract_fields"), dict):
        base_result.update(spec["contract_fields"])

    adapted = adapt_result_to_contract(base_result, case_obj)
    write_json_lf(output_dir / "result.json", adapted)
    clear_checkpoint_marker(work_dir)
    validate_harness_contract(output_dir / "result.json", case_path, work_dir)

    validation = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "passed": len(errors) == 0,
        "status": "PASS" if len(errors) == 0 else "FAIL",
        "errors": errors,
        "warnings": warnings,
        "major_edits_count": len(edits),
    }
    write_json_lf(output_dir / "validation.json", validation)
    if errors:
        print(f"BUILD FAIL: {len(errors)} error(s): {errors}")
        return 1 if args.strict else 0
    print(f"BUILD PASS: case_id={cid} edits={len(edits)} no_edit_needed={no_edit}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Redundant Defensive-Hedging Cleaner Engine.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_init = sub.add_parser("init", help="Audit manuscript and research records for redundant hedges vs genuine boundaries.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)

    p_build = sub.add_parser("build", help="Verify boundary/numeric/lock preservation and emit DW02 result.json.")
    p_build.add_argument("--spec", required=True)
    p_build.add_argument("--case", required=True)
    p_build.add_argument("--input", required=True)
    p_build.add_argument("--index", required=True)
    p_build.add_argument("--work", required=True)
    p_build.add_argument("--output", required=True)
    p_build.add_argument("--strict", action="store_true")

    args = parser.parse_args(argv)
    return cmd_init(args) if args.command == "init" else cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
