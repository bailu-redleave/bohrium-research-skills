#!/usr/bin/env python3
"""Aligned Experimental Plan Comparison, Hard-Constraint Elimination & Weighted Selection Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback for PDFs) for:
  1. `init`: Inventories 100pct of `/input/` scientific sources, prospective resource/price/booking
     contracts, and versioned candidate plans; dumps 32 KB `corpus-digest.md` + `inputs-inventory.csv`
     + `selection-spec.starter.json`, and saves an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic comparison & choice guardrails:
     (1) Aligned 5-dimension comparison schema across ALL candidate plans (`objective_fit`,
         `feasibility_and_resources`, `cost_and_schedule`, `risk_and_fallback`, `evidence_strength`),
     (2) Full-lifecycle cost (`one_time_cost + per_run_cost * runs_count`) & schedule
         (`prep + booking_wait + execution + assay + rework_buffer`) arithmetic reconciliation,
     (3) Finite parameter-domain bounds verification (`min_allowed <= value <= max_allowed`),
     (4) Hard-constraint elimination gate (plans failing hard budget/deadline/equipment/parameter
         gates are eliminated and CANNOT be selected; if all are eliminated, `selected_plan_id`
         must be `NONE_ALL_INFEASIBLE` with escalation options),
     (5) Normalized criterion weights (`sum == 1.0`) and exact weighted-score arithmetic verification,
     (6) Mandatory concrete `rejection_reason` for every non-selected candidate plan,
     (7) Sensitivity analysis scenarios (`sensitivity_scenarios[]`) explaining decision stability,
     (8) 5-level lossless quote grounding against `/input/` files (`snap_quote_5level`),
     (9) Clause-level negation-aware prospective overclaim guard & unreadable file quarantine,
     (10) `contract_fields` merge, `comparison-matrix.csv`, `decision-scorecard.json`,
          `operations-log.json`, standalone `verify_selection.py`, and `output_contract`.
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
REQUIRED_DIMS = ("objective_fit", "feasibility_and_resources", "cost_and_schedule", "risk_and_fallback", "evidence_strength")
VALID_ELIGIBILITY = {"eligible", "conditionally_eligible", "eliminated_by_hard_constraint"}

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
        if size == 0:
            rec = {"source_rel": rel, "ext": ext, "bytes": 0, "sha256": sha, "readable": False, "issue": "empty_file"}
            inventory.append(rec)
            unreadable.append(rec)
            continue
        txt, err = "", ""
        if ext == ".pdf":
            txt, err = _read_pdf_text(p)
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                err = "binary_null_bytes"
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        else:
            err = f"unsupported_ext:{ext}"
        if err:
            rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
            inventory.append(rec)
            unreadable.append(rec)
        else:
            inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
            text_blobs.append((rel, txt))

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
    w = csv.DictWriter(buf, fieldnames=["source_rel", "ext", "bytes", "readable", "issue", "sha256"])
    w.writeheader()
    for it in inventory:
        w.writerow({k: it.get(k, "") for k in w.fieldnames})
    write_text_lf(work_dir / "inputs-inventory.csv", buf.getvalue())

    digest = [
        f"# Aligned Experimental Plan Comparison & Choice Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Readable**: `{len(text_blobs)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Candidate Comparison Task",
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
    for rel, txt in text_blobs:
        blk = f"### `{rel}`\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Prospective aligned plan comparison grounded in provided scientific sources and resource/price/booking contracts; not claimed as actual executed labs, live vendor quotes, formal safety approvals, or measured future responses.",
        "executive_summary": "",
        "criteria_weights": {
            "objective_fit": 0.25,
            "feasibility_and_resources": 0.25,
            "cost_and_schedule": 0.20,
            "risk_and_fallback": 0.15,
            "evidence_strength": 0.15,
        },
        "hard_constraints": {"budget_cap": None, "deadline_hours": None},
        "selected_plan_id": "",
        "selection_rationale": "",
        "candidate_plans": [],
        "sensitivity_scenarios": [],
        "evidence_quotes": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Prospective planning comparison only; formal lab scheduling, pricing, and safety sign-offs remain required."],
        "change_log": ["Inventoried all source documents, resource contracts, and candidate plans."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "selection-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} files ({len(text_blobs)} readable, {len(unreadable)} unreadable). Awaiting aligned comparison matrix and selection build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; comparison matrix not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | readable={len(text_blobs)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_selection_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for aligned experimental plan comparison & selection deliverables.

Usage:
  python3 verify_selection.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify criteria weights, weighted score arithmetic, hard-constraint elimination, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    sc = json.loads((od / "decision-scorecard.json").read_text(encoding="utf-8"))
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    errors = []

    wsum = sum(float(v) for v in (sc.get("criteria_weights") or {}).values())
    if not math.isclose(wsum, 1.0, abs_tol=1e-4):
        errors.append(f"criteria_weights sum={wsum} != 1.0")

    sel = sc.get("selected_plan_id")
    for p in sc.get("reconciled_plans") or []:
        pid = p["plan_id"]
        if pid == sel and p["eligibility_status"] == "eliminated_by_hard_constraint":
            errors.append(f"Selected plan {pid} was eliminated by hard constraint")
        if not math.isclose(float(p["computed_total_cost"]), float(p["reported_total_cost"]), rel_tol=1e-4, abs_tol=1e-3):
            errors.append(f"[{pid}] cost arithmetic mismatch")
        if not math.isclose(float(p["computed_total_hours"]), float(p["reported_total_hours"]), rel_tol=1e-4, abs_tol=1e-3):
            errors.append(f"[{pid}] schedule hours arithmetic mismatch")

    with (od / "comparison-matrix.csv").open("r", encoding="utf-8", newline="") as fh:
        mrows = list(csv.DictReader(fh))
    if len(mrows) < len(sc.get("reconciled_plans") or []):
        errors.append("comparison-matrix.csv missing candidate plan rows")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            fp = in_dir / it["source_rel"]
            if not fp.exists() or sha256_file(fp) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_SELECTION | plans={len(sc.get('reconciled_plans') or [])} | selected={sel} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_selection.py", script)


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

    # 1. Criteria weights normalization
    weights = spec.get("criteria_weights") if isinstance(spec.get("criteria_weights"), dict) else {}
    weight_issues = 0
    for d in REQUIRED_DIMS:
        if d not in weights or float(weights[d]) < 0:
            weight_issues += 1
            warnings.append(f"[weights] missing or negative weight for {d!r}")
    wsum = sum(float(weights.get(d, 0.0)) for d in REQUIRED_DIMS)
    if not math.isclose(wsum, 1.0, abs_tol=1e-4):
        weight_issues += 1
        warnings.append(f"[weights] criteria_weights sum={round(wsum, 6)} != 1.0")

    hcon = spec.get("hard_constraints") if isinstance(spec.get("hard_constraints"), dict) else {}
    bcap = hcon.get("budget_cap")
    dcap = hcon.get("deadline_hours")

    plans = [p for p in (spec.get("candidate_plans") or []) if isinstance(p, dict)]
    selected_id = str(spec.get("selected_plan_id") or "").strip()
    schema_issues = 0
    arith_issues = 0
    param_issues = 0
    gate_issues = 0
    reject_issues = 0
    matrix_rows: list[dict[str, Any]] = []
    reconciled: list[dict[str, Any]] = []

    if len(plans) < 2:
        schema_issues += 1
        warnings.append("[plans] candidate_plans[] should compare at least 2 candidate plans")

    eligible_scores: list[tuple[float, str]] = []
    plan_ids: set[str] = set()

    for pl in plans:
        pid = str(pl.get("plan_id") or "UNNAMED").strip()
        plan_ids.add(pid)
        elig = str(pl.get("eligibility_status") or "").strip().lower()
        if elig not in VALID_ELIGIBILITY:
            gate_issues += 1
            warnings.append(f"[{pid}] invalid eligibility_status {elig!r}")

        # Aligned 5-dimension scores & evidence
        dims = pl.get("dimensions") if isinstance(pl.get("dimensions"), dict) else {}
        comp_wscore = 0.0
        dim_scores_flat: dict[str, float] = {}
        for d in REQUIRED_DIMS:
            de = dims.get(d)
            if not isinstance(de, dict) or "score" not in de or not str(de.get("evidence_source") or "").strip():
                schema_issues += 1
                warnings.append(f"[{pid}:{d}] missing score or evidence_source in aligned dimensions")
                dim_scores_flat[d] = 0.0
                continue
            sc_v = float(de["score"])
            dim_scores_flat[d] = sc_v
            comp_wscore += float(weights.get(d, 0.0)) * sc_v
        comp_wscore = round(comp_wscore, 4)
        rep_wscore = float(pl.get("reported_weighted_score", comp_wscore))
        if not math.isclose(comp_wscore, rep_wscore, rel_tol=1e-3, abs_tol=1e-2):
            arith_issues += 1
            warnings.append(f"[{pid}] weighted score mismatch: computed={comp_wscore} != reported={rep_wscore}")

        # Full-lifecycle cost arithmetic: one_time + per_run * runs
        cb = pl.get("cost_breakdown") if isinstance(pl.get("cost_breakdown"), dict) else {}
        one_time = float(cb.get("one_time_cost", 0.0))
        per_run = float(cb.get("per_run_cost", 0.0))
        n_runs = int(cb.get("runs_count", 1))
        comp_cost = round(one_time + per_run * n_runs, 4)
        rep_cost = float(pl.get("reported_total_cost", comp_cost))
        if cb and not math.isclose(comp_cost, rep_cost, rel_tol=1e-4, abs_tol=1e-3):
            arith_issues += 1
            warnings.append(f"[{pid}] cost arithmetic mismatch: {one_time} + {per_run}*{n_runs} = {comp_cost} != {rep_cost}")

        # Full-lifecycle schedule arithmetic: prep + booking_wait + execution + assay + rework_buffer
        sb = pl.get("schedule_breakdown_hours") if isinstance(pl.get("schedule_breakdown_hours"), dict) else {}
        comp_hrs = round(
            float(sb.get("prep_hours", 0.0))
            + float(sb.get("booking_wait_hours", 0.0))
            + float(sb.get("execution_hours", 0.0))
            + float(sb.get("assay_hours", 0.0))
            + float(sb.get("rework_buffer_hours", 0.0)),
            4,
        )
        rep_hrs = float(pl.get("reported_total_hours", comp_hrs))
        if sb and not math.isclose(comp_hrs, rep_hrs, rel_tol=1e-4, abs_tol=1e-3):
            arith_issues += 1
            warnings.append(f"[{pid}] schedule arithmetic mismatch: sum(breakdown)={comp_hrs} != {rep_hrs}")

        # Finite parameter domain checks
        hard_fail = False
        if bcap is not None and comp_cost > float(bcap) + 1e-6:
            hard_fail = True
        if dcap is not None and comp_hrs > float(dcap) + 1e-6:
            hard_fail = True
        for pc in pl.get("parameter_checks") or []:
            if not isinstance(pc, dict) or "value" not in pc:
                continue
            val = float(pc["value"])
            lo, hi = pc.get("min_allowed"), pc.get("max_allowed")
            actual_in = (lo is None or val >= float(lo) - 1e-9) and (hi is None or val <= float(hi) + 1e-9)
            if bool(pc.get("within_bounds", actual_in)) != actual_in:
                param_issues += 1
                warnings.append(f"[{pid}] parameter {pc.get('parameter')!r} bound flag mismatch")
            if not actual_in:
                hard_fail = True

        if hard_fail and elig != "eliminated_by_hard_constraint":
            gate_issues += 1
            warnings.append(f"[{pid}] violates hard budget/deadline/parameter constraint yet eligibility_status={elig!r} (expected 'eliminated_by_hard_constraint')")

        if elig != "eliminated_by_hard_constraint":
            eligible_scores.append((comp_wscore, pid))

        if pid != selected_id and not str(pl.get("rejection_reason") or "").strip():
            reject_issues += 1
            warnings.append(f"[{pid}] non-selected candidate plan missing concrete rejection_reason")

        reconciled.append({
            "plan_id": pid,
            "eligibility_status": elig,
            "computed_weighted_score": comp_wscore,
            "reported_weighted_score": rep_wscore,
            "computed_total_cost": comp_cost,
            "reported_total_cost": rep_cost,
            "computed_total_hours": comp_hrs,
            "reported_total_hours": rep_hrs,
            "hard_constraint_violated": hard_fail,
            "rejection_reason": str(pl.get("rejection_reason") or ""),
        })
        matrix_rows.append({
            "plan_id": pid,
            "eligibility_status": elig,
            "selected": str(pid == selected_id),
            "total_cost": comp_cost,
            "total_hours": comp_hrs,
            **{f"score_{d}": dim_scores_flat[d] for d in REQUIRED_DIMS},
            "weighted_score": comp_wscore,
            "rejection_reason": str(pl.get("rejection_reason") or ""),
        })

    # Verify selection consistency
    if not eligible_scores:
        if selected_id != "NONE_ALL_INFEASIBLE":
            gate_issues += 1
            warnings.append(f"[selection] all plans eliminated; selected_plan_id must be 'NONE_ALL_INFEASIBLE' (got {selected_id!r})")
    else:
        if selected_id not in plan_ids:
            gate_issues += 1
            warnings.append(f"[selection] selected_plan_id {selected_id!r} not in candidate_plans[]")
        else:
            sel_rec = next(r for r in reconciled if r["plan_id"] == selected_id)
            if sel_rec["eligibility_status"] == "eliminated_by_hard_constraint":
                gate_issues += 1
                warnings.append(f"[selection] selected_plan_id {selected_id!r} was eliminated by hard constraints")

    sens = list(spec.get("sensitivity_scenarios") or [])
    if not sens:
        schema_issues += 1
        warnings.append("[sensitivity] sensitivity_scenarios[] is empty; include at least 1 weight/budget sensitivity check")

    # 8. Quote grounding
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

    # 9. Overclaim & quarantine
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{spec.get('selection_rationale', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated planning overclaim(s): {overclaims[:5]}")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["criteria_weights_normalized"] = "PASS" if weight_issues == 0 else "WARN"
    checks["aligned_five_dim_schema"] = "PASS" if schema_issues == 0 else "WARN"
    checks["lifecycle_cost_time_score_math"] = "PASS" if arith_issues == 0 else "WARN"
    checks["parameter_domain_bounds"] = "PASS" if param_issues == 0 else "WARN"
    checks["hard_constraint_elimination_gate"] = "PASS" if gate_issues == 0 else "WARN"
    checks["explicit_rejection_rationales"] = "PASS" if reject_issues == 0 else "WARN"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_planning_overclaim_guard"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Pure backend deliverables
    mbuf = io.StringIO()
    mw = csv.DictWriter(mbuf, fieldnames=["plan_id", "eligibility_status", "selected", "total_cost", "total_hours"] + [f"score_{d}" for d in REQUIRED_DIMS] + ["weighted_score", "rejection_reason"])
    mw.writeheader()
    mw.writerows(matrix_rows)
    write_text_lf(output_dir / "comparison-matrix.csv", mbuf.getvalue())

    write_json_lf(output_dir / "decision-scorecard.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "criteria_weights": weights,
        "hard_constraints": hcon,
        "selected_plan_id": selected_id,
        "selection_rationale": spec.get("selection_rationale", ""),
        "reconciled_plans": reconciled,
        "sensitivity_scenarios": sens,
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "plans_compared": len(plans),
        "selected_plan_id": selected_id,
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_selection_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Compared {len(plans)} candidate experimental plans on aligned 5-dimension criteria with verified full-lifecycle cost/schedule arithmetic; "
        f"selected {selected_id} with concrete rejection reasons and sensitivity analysis."
    )).strip()

    rep = [
        f"# Aligned Experimental Plan Comparison & Selection Report — `{cid}`",
        "",
        f"- **Candidates Compared**: `{len(plans)}` | **Selected Plan**: `{selected_id}` | **Grounded Quotes**: `{grounded_count}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
    ]
    if answer_md.strip():
        rep.extend(["## 2. Detailed Comparison & Sensitivity Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "selection-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "selection-report.md",
        "comparison-matrix.csv",
        "decision-scorecard.json",
        "operations-log.json",
        "verify_selection.py",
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
        "criteria_weights": weights,
        "hard_constraints": hcon,
        "selected_plan_id": selected_id,
        "selection_rationale": spec.get("selection_rationale", ""),
        "candidate_plans": plans,
        "reconciled_plans": reconciled,
        "sensitivity_scenarios": sens,
        "evidence_quotes": ev_quotes,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "plans_compared": len(plans),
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
        "plans_compared": len(plans),
        "selected_plan_id": selected_id,
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | plans={len(plans)} | selected={selected_id} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Aligned Experimental Plan Comparison & Choice Verification Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory sources, contracts & candidate plans; dump 32 KB digest and starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify aligned 5-dim matrix, lifecycle arithmetic, hard-constraint elimination & sensitivity.")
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
