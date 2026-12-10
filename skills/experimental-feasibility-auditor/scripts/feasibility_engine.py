#!/usr/bin/env python3
"""Experimental Plan Feasibility Auditor, Arithmetic & Parameter-Domain Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback for PDFs) for:
  1. `init`: Inventories 100pct of `/input/` files (scientific sources, organizer prospective
     resource/price/booking contracts, versioned candidate plans, SOPs, equipment lists),
     dumps 32 KB `corpus-digest.md` + `resource-inventory.csv` + `feasibility-spec.starter.json`,
     and writes an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic feasibility-review guardrails:
     (1) Mandatory 7-category constraint coverage per candidate plan (`hypotheses_and_variables`,
         `control_groups`, `equipment_and_materials`, `time_and_cost`, `parameter_domains`,
         `risk_and_exceptions`, `ethics_and_safety`),
     (2) Explicit "missing in plan != satisfied" verdict consistency (a plan with `fail` or
         `missing_in_plan_not_assumed_met` cannot be marked unconditionally `feasible`),
     (3) 4-state resource availability taxonomy (`available_in_house`, `outsourceable`,
         `procurement_required`, `unavailable`),
     (4) Real arithmetic verification of itemized costs (`qty * unit_cost`) and schedule hours
         against budget/deadline caps,
     (5) Finite parameter-domain bounds verification (`min_allowed <= value <= max_allowed`),
     (6) Actionable `conditions_to_proceed[]` required for every `conditionally_feasible`,
         `infeasible`, or `insufficient_information` verdict,
     (7) 5-level lossless quote grounding against `/input/` files,
     (8) Clause-level negation-aware overclaim guard (planning scenarios are not claimed actual
         labs, vendor quotes, signed safety/IRB approvals, or measured future responses),
     (9) Unreadable file quarantine honesty,
     (10) `contract_fields` merge, `feasibility-matrix.csv`, `resource-cost-schedule.json`,
          `operations-log.json`, standalone `verify_feasibility.py`, and `output_contract`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import datetime
import io
import json
import math
import pathlib
import re
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    clear_checkpoint_marker,
    extract_contract_schema,
    map_status_to_enum,
    parse_status_enum,
    read_json_strict,
    sha256_file,
    snap_quote_5level,
    try_import_pymupdf,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml", ".xml"}
REQUIRED_CONSTRAINTS = (
    "hypotheses_and_variables",
    "control_groups",
    "equipment_and_materials",
    "time_and_cost",
    "parameter_domains",
    "risk_and_exceptions",
    "ethics_and_safety",
)
VALID_CONSTRAINT_STATUS = {"pass", "conditional_pass", "fail", "missing_in_plan_not_assumed_met"}
VALID_VERDICTS = {"feasible", "conditionally_feasible", "infeasible", "insufficient_information"}
VALID_RESOURCE_STATES = {"available_in_house", "outsourceable", "procurement_required", "unavailable"}

PLAN_HINT_RE = re.compile(r"(?:plan|candidate|protocol|proposal|v[1-9]|version)", re.I)
CONTRACT_HINT_RE = re.compile(r"(?:resource|price|pricing|booking|equipment|inventory|budget|sop|contract|cost)", re.I)

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\bactual\s+(?:lab\s+execution|executed\s+experiment|commercial\s+vendor\s+quote|signed\s+(?:safety|ethics|irb)\s+approval)\b"
    r"|\bmeasured\s+future\s+(?:experimental\s+)?response\b"
    r"|\bverified\s+live\s+vendor\s+pricing\b"
    r"|\bformally\s+approved\s+by\s+(?:irb|iacuc|ehs)\b"
    r"|已获正式伦理安全批准|已取得真实供应商正式报价|已实际在实验室测得未来实验结果"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse)\b|不宣称|并未|未获|非真实|绝不|不做",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
        ctx = text[max(0, m.start() - 75): m.start()]
        clause = re.split(r"[.!?\n。！？;；]", ctx)[-1]
        if NEGATION_RE.search(clause):
            continue
        hits.append(m.group(0))
    return hits


def _safe_rel(path: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return path.name


def _read_pdf_text(path: pathlib.Path) -> tuple[str, str]:
    fitz = try_import_pymupdf()
    if fitz is not None:
        try:
            doc = fitz.open(str(path))
            parts = [f"[Page {i + 1}]\n{page.get_text('text')}" for i, page in enumerate(doc)]
            doc.close()
            txt = "\n".join(parts).strip()
            return (txt, "") if txt else ("", "pdf_no_extractable_text")
        except Exception as exc:
            return "", f"corrupt_pdf:{type(exc).__name__}"
    raw = path.read_bytes()
    if not raw.startswith(b"%PDF"):
        return "", "invalid_pdf_header"
    chunks = re.findall(rb"\(([^()]{4,400})\)", raw)
    decoded = " ".join(c.decode("latin-1", errors="ignore") for c in chunks[:500]).strip()
    return (decoded, "") if decoded else ("", "pdf_requires_pymupdf")


def _classify_input_role(rel: str) -> str:
    if CONTRACT_HINT_RE.search(rel):
        return "resource_or_contract"
    if PLAN_HINT_RE.search(rel):
        return "candidate_plan"
    return "scientific_source"


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    inventory, unreadable, text_blobs = [], [], []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        role = _classify_input_role(rel)
        if size == 0:
            rec = {"source_rel": rel, "role": role, "ext": ext, "bytes": 0, "sha256": sha, "readable": False, "issue": "empty_file"}
            inventory.append(rec)
            unreadable.append(rec)
            continue
        if ext == ".pdf":
            txt, err = _read_pdf_text(p)
            if err:
                rec = {"source_rel": rel, "role": role, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                inventory.append({"source_rel": rel, "role": role, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                text_blobs.append((rel, role, txt))
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                rec = {"source_rel": rel, "role": role, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": "binary_null_bytes"}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
                inventory.append({"source_rel": rel, "role": role, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                text_blobs.append((rel, role, txt))
        else:
            rec = {"source_rel": rel, "role": role, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": f"unsupported_ext:{ext}"}
            inventory.append(rec)
            unreadable.append(rec)

    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_count": len(inventory),
        "inventory": inventory,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["source_rel", "role", "ext", "bytes", "readable", "issue", "sha256"])
    w.writeheader()
    for it in inventory:
        w.writerow({k: it.get(k, "") for k in w.fieldnames})
    write_text_lf(work_dir / "resource-inventory.csv", buf.getvalue())

    # 32 KB sweet-spot corpus-digest.md
    digest = [
        f"# Experimental Plan Feasibility Audit Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Readable**: `{len(text_blobs)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Feasibility Task",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Source Documents, Resource Contracts & Versioned Candidate Plans\n")
    per_file = max(600, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, role, txt in text_blobs:
        blk = f"### `{rel}` (role=`{role}`)\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Prospective planning feasibility audit grounded strictly in provided scientific sources and organizer resource/price/booking contracts; not claimed as actual executed labs, live vendor quotes, formal safety approvals, or measured future responses.",
        "executive_summary": "",
        "recommended_plan_id": "plan_v1",
        "candidate_plans": [
            {
                "plan_id": "plan_v1",
                "version_label": "v1",
                "source_rel": "",
                "overall_verdict": "conditionally_feasible",
                "conditions_to_proceed": ["Specify exact prerequisite conditions before execution."],
                "constraints": {k: {"status": "missing_in_plan_not_assumed_met", "evidence_or_gap": "", "source_ref": ""} for k in REQUIRED_CONSTRAINTS},
                "cost_items": [],
                "reported_total_cost": 0.0,
                "budget_cap": None,
                "schedule_steps": [],
                "reported_total_hours": 0.0,
                "deadline_hours": None,
                "parameter_checks": [],
            }
        ],
        "resource_audit": [],
        "evidence_quotes": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Prospective planning evaluation only; real lab scheduling, vendor quotes, and institutional EHS/IRB sign-off require formal confirmation."],
        "change_log": ["Inventoried all source documents, resource contracts, and candidate plan files."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "feasibility-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} files ({len(text_blobs)} readable, {len(unreadable)} unreadable). Awaiting 7-constraint feasibility audit build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; feasibility audit not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | readable={len(text_blobs)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_feasibility_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for experimental feasibility audit deliverables.

Usage:
  python3 verify_feasibility.py [--output-dir .] [--input-dir /input]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, csv, hashlib, json, math, pathlib


def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify arithmetic totals, parameter bounds, 7-constraint coverage, and input immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    rcs = json.loads((od / "resource-cost-schedule.json").read_text(encoding="utf-8"))
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    errors = []

    for p in rcs.get("plans") or []:
        pid = p.get("plan_id")
        if not math.isclose(float(p.get("computed_total_cost", 0.0)), float(p.get("reported_total_cost", 0.0)), rel_tol=1e-4, abs_tol=1e-3):
            errors.append(f"[{pid}] cost arithmetic mismatch")
        if not math.isclose(float(p.get("computed_total_hours", 0.0)), float(p.get("reported_total_hours", 0.0)), rel_tol=1e-4, abs_tol=1e-3):
            errors.append(f"[{pid}] schedule hours arithmetic mismatch")
        for pc in p.get("parameter_checks") or []:
            val = float(pc["value"])
            lo = pc.get("min_allowed")
            hi = pc.get("max_allowed")
            actual_in = (lo is None or val >= float(lo)) and (hi is None or val <= float(hi))
            if bool(pc.get("within_bounds")) != actual_in:
                errors.append(f"[{pid}] parameter {pc.get('parameter')} bound flag mismatch")

    with (od / "feasibility-matrix.csv").open("r", encoding="utf-8", newline="") as fh:
        mrows = list(csv.DictReader(fh))
    if len(mrows) < 7 * len(rcs.get("plans") or []):
        errors.append("feasibility-matrix.csv has fewer than 7 constraint rows per plan")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            fp = in_dir / it["source_rel"]
            if not fp.exists() or sha256_file(fp) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_FEASIBILITY | plans={len(rcs.get('plans') or [])} | matrix_rows={len(mrows)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_feasibility.py", script)


def _load_source_texts(input_dir: pathlib.Path, inventory: list[dict[str, Any]]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for it in inventory:
        if not it.get("readable"):
            continue
        p = input_dir / it["source_rel"]
        if not p.is_file():
            continue
        if p.suffix.lower() == ".pdf":
            txt, err = _read_pdf_text(p)
            if not err:
                texts[it["source_rel"]] = txt
        else:
            texts[it["source_rel"]] = p.read_bytes().decode("utf-8-sig", errors="replace")
    return texts


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    m_index = read_json_strict(pathlib.Path(args.index)) if pathlib.Path(args.index).exists() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).exists()) else ""
    cid = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))

    warnings: list[str] = []
    checks: dict[str, str] = {}

    plans = list(spec.get("candidate_plans") or [])
    cov_issues = 0
    verdict_issues = 0
    arith_issues = 0
    param_issues = 0
    matrix_rows: list[dict[str, Any]] = []
    rcs_plans: list[dict[str, Any]] = []

    if not plans:
        cov_issues += 1
        warnings.append("[plans] candidate_plans[] is empty")

    for pl in plans:
        if not isinstance(pl, dict):
            continue
        pid = str(pl.get("plan_id") or "UNNAMED_PLAN").strip()
        verdict = str(pl.get("overall_verdict") or "").strip().lower()
        if verdict not in VALID_VERDICTS:
            verdict_issues += 1
            warnings.append(f"[{pid}] invalid overall_verdict {verdict!r}")
        conds = [str(c).strip() for c in (pl.get("conditions_to_proceed") or []) if str(c).strip()]
        if verdict in {"conditionally_feasible", "infeasible", "insufficient_information"} and not conds:
            verdict_issues += 1
            warnings.append(f"[{pid}] verdict={verdict!r} requires concrete non-empty conditions_to_proceed[]")

        # 1 & 2. Mandatory 7-constraint coverage & missing-not-assumed-met check
        cmap = pl.get("constraints") if isinstance(pl.get("constraints"), dict) else {}
        has_blocking = False
        for ck in REQUIRED_CONSTRAINTS:
            entry = cmap.get(ck)
            if not isinstance(entry, dict):
                cov_issues += 1
                warnings.append(f"[{pid}] missing required constraint category {ck!r}")
                matrix_rows.append({"plan_id": pid, "overall_verdict": verdict, "constraint_category": ck, "status": "MISSING_KEY", "source_ref": "", "evidence_or_gap": ""})
                continue
            st = str(entry.get("status") or "").strip().lower()
            ev_txt = str(entry.get("evidence_or_gap") or "").strip()
            sref = str(entry.get("source_ref") or "").strip()
            if st not in VALID_CONSTRAINT_STATUS:
                cov_issues += 1
                warnings.append(f"[{pid}:{ck}] invalid status {st!r}")
            if not ev_txt:
                cov_issues += 1
                warnings.append(f"[{pid}:{ck}] empty evidence_or_gap")
            if st in {"fail", "missing_in_plan_not_assumed_met"}:
                has_blocking = True
            matrix_rows.append({
                "plan_id": pid,
                "overall_verdict": verdict,
                "constraint_category": ck,
                "status": st,
                "source_ref": sref,
                "evidence_or_gap": ev_txt,
            })

        if has_blocking and verdict == "feasible":
            verdict_issues += 1
            warnings.append(f"[{pid}] marked unconditionally 'feasible' despite 'fail' or 'missing_in_plan_not_assumed_met' constraint")

        # 4. Real arithmetic reconciliation (cost & schedule hours)
        cost_items = list(pl.get("cost_items") or [])
        comp_cost = round(sum(float(ci.get("qty", 1)) * float(ci.get("unit_cost", 0.0)) for ci in cost_items if isinstance(ci, dict)), 4)
        rep_cost = float(pl.get("reported_total_cost", comp_cost))
        if cost_items and not math.isclose(comp_cost, rep_cost, rel_tol=1e-4, abs_tol=1e-3):
            arith_issues += 1
            warnings.append(f"[{pid}] cost arithmetic mismatch: sum(qty*unit_cost)={comp_cost} != reported_total_cost={rep_cost}")
        bcap = pl.get("budget_cap")
        over_budget = bcap is not None and comp_cost > float(bcap) + 1e-6
        if over_budget and verdict == "feasible":
            arith_issues += 1
            warnings.append(f"[{pid}] computed_total_cost={comp_cost} exceeds budget_cap={bcap} yet marked 'feasible'")

        steps = list(pl.get("schedule_steps") or [])
        comp_hrs = round(sum(float(st.get("duration_hours", 0.0)) for st in steps if isinstance(st, dict)), 4)
        rep_hrs = float(pl.get("reported_total_hours", comp_hrs))
        if steps and not math.isclose(comp_hrs, rep_hrs, rel_tol=1e-4, abs_tol=1e-3):
            arith_issues += 1
            warnings.append(f"[{pid}] schedule arithmetic mismatch: sum(duration_hours)={comp_hrs} != reported_total_hours={rep_hrs}")
        dcap = pl.get("deadline_hours")
        over_time = dcap is not None and comp_hrs > float(dcap) + 1e-6
        if over_time and verdict == "feasible":
            arith_issues += 1
            warnings.append(f"[{pid}] computed_total_hours={comp_hrs} exceeds deadline_hours={dcap} yet marked 'feasible'")

        # 5. Finite parameter-domain bounds verification
        pchecks = list(pl.get("parameter_checks") or [])
        for pc in pchecks:
            if not isinstance(pc, dict) or "value" not in pc:
                continue
            val = float(pc["value"])
            lo = pc.get("min_allowed")
            hi = pc.get("max_allowed")
            actual_in = (lo is None or val >= float(lo) - 1e-9) and (hi is None or val <= float(hi) + 1e-9)
            claimed_in = bool(pc.get("within_bounds", actual_in))
            if claimed_in != actual_in:
                param_issues += 1
                warnings.append(f"[{pid}] parameter {pc.get('parameter')!r} value={val} vs [{lo}, {hi}]: claimed within_bounds={claimed_in} != actual={actual_in}")
            if not actual_in and verdict == "feasible":
                param_issues += 1
                warnings.append(f"[{pid}] out-of-domain parameter {pc.get('parameter')!r}={val} outside [{lo}, {hi}] yet marked 'feasible'")

        rcs_plans.append({
            "plan_id": pid,
            "version_label": str(pl.get("version_label") or ""),
            "overall_verdict": verdict,
            "computed_total_cost": comp_cost,
            "reported_total_cost": rep_cost,
            "budget_cap": bcap,
            "over_budget": over_budget,
            "computed_total_hours": comp_hrs,
            "reported_total_hours": rep_hrs,
            "deadline_hours": dcap,
            "over_deadline": over_time,
            "parameter_checks": pchecks,
        })

    # 3. Four-state resource availability taxonomy
    res_audit = list(spec.get("resource_audit") or [])
    res_issues = 0
    for ra in res_audit:
        if not isinstance(ra, dict):
            continue
        av = str(ra.get("availability_state") or "").strip().lower()
        if av not in VALID_RESOURCE_STATES:
            res_issues += 1
            warnings.append(f"[resource:{ra.get('resource')}] invalid availability_state {av!r}; expected {sorted(VALID_RESOURCE_STATES)}")

    # 7. 5-level lossless quote grounding
    source_texts = _load_source_texts(input_dir, list(m_index.get("inventory") or []))
    ev_quotes = list(spec.get("evidence_quotes") or [])
    ground_issues = 0
    grounded_count = 0
    for ev in ev_quotes:
        if not isinstance(ev, dict):
            continue
        q = str(ev.get("verbatim_quote") or "").strip()
        srel = str(ev.get("source_rel") or "").strip()
        if not q:
            continue
        src_txt = source_texts.get(srel, "")
        if not src_txt:
            ground_issues += 1
            warnings.append(f"[grounding] source_rel {srel!r} not found in readable /input/ files")
            continue
        res = snap_quote_5level(q, src_txt)
        if res.get("matched"):
            ev["grounding_level"] = res.get("level")
            if res.get("snapped_quote"):
                ev["verbatim_quote"] = res["snapped_quote"]
            grounded_count += 1
        else:
            ground_issues += 1
            warnings.append(f"[grounding] verbatim_quote not found in {srel!r}: {q[:70]!r}")

    # 8. Overclaim guard
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated planning overclaim(s): {overclaims[:5]}")

    # 9. Unreadable quarantine honesty
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["seven_constraint_coverage"] = "PASS" if cov_issues == 0 else "WARN"
    checks["verdict_and_missing_not_assumed_met"] = "PASS" if verdict_issues == 0 else "WARN"
    checks["resource_four_state_taxonomy"] = "PASS" if res_issues == 0 else "WARN"
    checks["cost_and_schedule_arithmetic"] = "PASS" if arith_issues == 0 else "WARN"
    checks["parameter_domain_bounds"] = "PASS" if param_issues == 0 else "WARN"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_planning_overclaim_guard"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit pure-backend audit deliverables
    mbuf = io.StringIO()
    mw = csv.DictWriter(mbuf, fieldnames=["plan_id", "overall_verdict", "constraint_category", "status", "source_ref", "evidence_or_gap"])
    mw.writeheader()
    mw.writerows(matrix_rows)
    write_text_lf(output_dir / "feasibility-matrix.csv", mbuf.getvalue())

    write_json_lf(output_dir / "resource-cost-schedule.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "recommended_plan_id": spec.get("recommended_plan_id", ""),
        "plans": rcs_plans,
        "resource_audit": res_audit,
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "plans_audited": len(plans),
        "recommended_plan_id": spec.get("recommended_plan_id", ""),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_feasibility_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Audited {len(plans)} candidate experimental plan(s) across all 7 mandatory constraint categories with verified cost/schedule arithmetic "
        f"and finite parameter-domain checks; recommended plan: {spec.get('recommended_plan_id', 'none')}."
    )).strip()

    rep = [
        f"# Experimental Plan Feasibility Audit Report — `{cid}`",
        "",
        f"- **Plans Audited**: `{len(plans)}` | **Recommended Plan**: `{spec.get('recommended_plan_id', '')}` | **Quotes Grounded**: `{grounded_count}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Candidate Plan Verdicts, Arithmetic & Bounds",
        "",
    ]
    for rp in rcs_plans:
        rep.append(f"- **`{rp['plan_id']}`** (`{rp['overall_verdict']}`): cost=`{rp['computed_total_cost']}` (cap=`{rp['budget_cap']}`), hours=`{rp['computed_total_hours']}` (cap=`{rp['deadline_hours']}`), param_checks=`{len(rp['parameter_checks'])}`")
    if answer_md.strip():
        rep.extend(["", "## 3. Detailed Feasibility Audit Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "feasibility-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "feasibility-report.md",
        "feasibility-matrix.csv",
        "resource-cost-schedule.json",
        "operations-log.json",
        "verify_feasibility.py",
        "validation.json",
    ]

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid,
        "status": mapped_status,
        "scope_boundary": spec.get("scope_boundary", ""),
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or "\n".join(rep[:140]),
        "recommended_plan_id": spec.get("recommended_plan_id", ""),
        "candidate_plans": plans,
        "reconciled_plans": rcs_plans,
        "resource_audit": res_audit,
        "evidence_quotes": ev_quotes,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "plans_audited": len(plans),
            "quotes_grounded": grounded_count,
            "warnings_count": len(warnings),
        },
    }
    if isinstance(spec.get("contract_fields"), dict):
        for k, v in spec["contract_fields"].items():
            raw_result[k] = v

    final_result = adapt_result_to_contract(raw_result, case_obj)
    write_json_lf(output_dir / "result.json", final_result)
    clear_checkpoint_marker(work_dir)

    hc = validate_harness_contract(output_dir / "result.json", case_path if case_path.exists() else None, work_dir, harness_contract=True)
    for ce in hc["errors"]:
        warnings.append(f"[contract] {ce}")
    checks["harness_output_contract"] = "PASS" if hc["valid"] else "WARN"

    val = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "status": "PASS" if not warnings else "WARN",
        "checks": checks,
        "plans_audited": len(plans),
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | plans={len(plans)} | grounded={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Experimental Plan Feasibility Auditor & Arithmetic/Bounds Verification Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory sources, resource contracts, and candidate plans; dump 32 KB digest and starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Audit 7 constraint categories, 4-state resources, real arithmetic, parameter bounds, and quotes.")
    p_bld.add_argument("--spec", required=True)
    p_bld.add_argument("--answer-file", default="")
    p_bld.add_argument("--case", required=True)
    p_bld.add_argument("--input", required=True)
    p_bld.add_argument("--index", required=True)
    p_bld.add_argument("--work", required=True)
    p_bld.add_argument("--output", required=True)
    p_bld.add_argument("--strict", action="store_true")
    p_bld.set_defaults(func=cmd_build)
    return p


def main() -> int:
    args = build_parser().parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
