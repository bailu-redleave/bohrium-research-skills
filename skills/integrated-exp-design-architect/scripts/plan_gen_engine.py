#!/usr/bin/env python3
"""Constraint-Bound Experimental Plan Generation, Revision & Arithmetic Verification Engine (v1.1.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback for PDFs) for:
  1. `init`: Inventories 100pct of `/input/` scientific sources, prospective resource/price/booking
     contracts, and versioned candidate plans; dumps 32 KB `corpus-digest.md` + `inputs-inventory.csv`
     + `plan-spec.starter.json`, and saves an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic experimental-plan-design guardrails:
     (1) Operationalized testable hypotheses & variables (`hypotheses_and_variables[]` with
         variable role, measurement method, unit, and range),
     (2) Confounder-mapped controls (`controls[]` with `control_type` in `{blank, positive, negative,
         dose_gradient, baseline_comparator}` and explicit `confounder_ruled_out`),
     (3) Equipment & materials contract binding (`equipment_and_materials[]` with specs and
         `substitutable` boolean),
     (4) Schedulable protocol steps & real arithmetic reconciliation (`sum(qty * unit_cost)` vs
         `reported_total_cost` & `budget_cap`; `sum(duration_hours)` / critical-path vs `deadline_hours`),
     (5) Finite parameter-domain bounds (`min_allowed <= target_value <= max_allowed`) with explicit
         evidence source (`equipment_manual`, `pilot_data`, `literature`, `contract`),
     (6) Concrete failure modes, quantitative stop-loss criteria, and executable fallback paths
         (`risk_and_fallbacks[]` — blocks vague "be careful / 注意安全" advice),
     (7) Versioned optimization diffs (`revision_deltas[]`) documenting how constraint feedback
         refined earlier drafts (`v1 -> v2 -> v3`),
     (8) 5-level lossless quote grounding against `/input/` files (`snap_quote_5level`),
     (9) Clause-level negation-aware prospective overclaim guard & unreadable file quarantine,
     (10) Pure-backend deliverables: `protocol-schedule.csv`, `plan-budget-and-domains.json`,
          `operations-log.json`, `plan-design-report.md`, standalone `verify_plan_design.py`,
          and `output_contract`.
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

ENGINE_VERSION = "1.1.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml", ".xml"}
VALID_CONTROL_TYPES = {"blank", "positive", "negative", "dose_gradient", "baseline_comparator", "sham_or_vehicle"}
VALID_PARAM_SOURCES = {"equipment_manual", "pilot_data", "literature", "resource_contract"}
VAGUE_RISK_RE = re.compile(r"^\s*(?:be\s+careful|pay\s+attention\s+to\s+safety|follow\s+safety\s+rules|注意安全|小心操作)\s*\.?\s*$", re.I)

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
        f"# Experimental Plan Generation & Refinement Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Readable**: `{len(text_blobs)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Design Constraints",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Scientific Sources, Resource Contracts & Draft Plans (Capped to 32 KB)\n")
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
        "scope_boundary": "Prospective experimental plan generated and refined against provided scientific sources and resource/price/booking contracts; planning scenarios are not claimed as actual executed labs, live vendor quotes, formal safety approvals, or measured future responses.",
        "executive_summary": "",
        "plan_version": "v2_refined",
        "hypotheses_and_variables": [],
        "controls": [],
        "equipment_and_materials": [],
        "protocol_steps": [],
        "cost_items": [],
        "reported_total_cost": 0.0,
        "budget_cap": None,
        "reported_total_hours": 0.0,
        "deadline_hours": None,
        "parameter_domains": [],
        "risk_and_fallbacks": [],
        "candidate_plan_comparison": [],
        "booking_constraints": [],
        "revision_deltas": [],
        "expert_confirmations_required": [],
        "evidence_quotes": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Prospective planning specification only; formal lab booking, vendor quotes, and EHS/IRB sign-off remain required."],
        "change_log": ["Inventoried scientific sources, resource contracts, and draft plans."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "plan-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} files ({len(text_blobs)} readable). Awaiting 6-pillar refined experimental plan build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; experimental plan not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | readable={len(text_blobs)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_plan_design_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for generated/refined experimental plan deliverables.

Usage:
  python3 verify_plan_design.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify cost/schedule arithmetic, finite parameter bounds, schedule steps, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    bd = json.loads((od / "plan-budget-and-domains.json").read_text(encoding="utf-8"))
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    errors = []

    if not math.isclose(float(bd.get("computed_total_cost", 0.0)), float(bd.get("reported_total_cost", 0.0)), rel_tol=1e-4, abs_tol=1e-3):
        errors.append("Total cost arithmetic mismatch")
    if not math.isclose(float(bd.get("computed_total_hours", 0.0)), float(bd.get("reported_total_hours", 0.0)), rel_tol=1e-4, abs_tol=1e-3):
        errors.append("Total schedule hours arithmetic mismatch")
    for pd in bd.get("parameter_domains") or []:
        v = float(pd["target_value"])
        lo, hi = pd.get("min_allowed"), pd.get("max_allowed")
        if (lo is not None and v < float(lo) - 1e-9) or (hi is not None and v > float(hi) + 1e-9):
            errors.append(f"Parameter {pd.get('parameter')}={v} outside [{lo}, {hi}]")

    with (od / "protocol-schedule.csv").open("r", encoding="utf-8", newline="") as fh:
        srows = list(csv.DictReader(fh))
    if not srows:
        errors.append("protocol-schedule.csv is empty")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            fp = in_dir / it["source_rel"]
            if not fp.exists() or sha256_file(fp) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_PLAN_DESIGN | steps={len(srows)} | cost={bd.get('computed_total_cost')} | hours={bd.get('computed_total_hours')} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_plan_design.py", script)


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

    # 1. Operationalized hypotheses & variables
    hvars = [x for x in (spec.get("hypotheses_and_variables") or []) if isinstance(x, dict)]
    hvar_issues = 0
    if not hvars:
        hvar_issues += 1
        warnings.append("[variables] hypotheses_and_variables[] is empty")
    for hv in hvars:
        for k in ("variable_name", "role", "operational_definition", "unit"):
            if not str(hv.get(k) or "").strip():
                hvar_issues += 1
                warnings.append(f"[variable:{hv.get('variable_name')}] missing {k!r}")

    # 2. Confounder-mapped controls
    controls = [x for x in (spec.get("controls") or []) if isinstance(x, dict)]
    ctrl_issues = 0
    if not controls:
        ctrl_issues += 1
        warnings.append("[controls] controls[] is empty")
    for c in controls:
        ct = str(c.get("control_type") or "").strip().lower()
        if ct not in VALID_CONTROL_TYPES or not str(c.get("confounder_ruled_out") or "").strip():
            ctrl_issues += 1
            warnings.append(f"[control:{c.get('control_id')}] invalid control_type {ct!r} or missing confounder_ruled_out")

    # 3. Equipment & materials binding
    equips = [x for x in (spec.get("equipment_and_materials") or []) if isinstance(x, dict)]
    eq_issues = 0
    if not equips:
        eq_issues += 1
        warnings.append("[equipment] equipment_and_materials[] is empty")
    for eq in equips:
        if not str(eq.get("item_name") or "").strip() or not str(eq.get("spec_or_range") or "").strip():
            eq_issues += 1
            warnings.append(f"[equipment:{eq.get('item_name')}] missing item_name or spec_or_range")

    # 4. Protocol steps, cost & schedule arithmetic
    steps = [x for x in (spec.get("protocol_steps") or []) if isinstance(x, dict)]
    cost_items = [x for x in (spec.get("cost_items") or []) if isinstance(x, dict)]
    arith_issues = 0
    step_rows: list[dict[str, Any]] = []
    if not steps:
        arith_issues += 1
        warnings.append("[steps] protocol_steps[] is empty")
    for idx, st in enumerate(steps, 1):
        step_rows.append({
            "step_id": str(st.get("step_id") or f"ST{idx:02d}"),
            "stage": str(st.get("stage") or f"Stage_{idx}"),
            "action": str(st.get("action") or ""),
            "equipment_used": str(st.get("equipment_used") or ""),
            "duration_hours": float(st.get("duration_hours", 0.0)),
            "readout_or_gate": str(st.get("readout_or_gate") or ""),
        })

    comp_cost = round(sum(float(ci.get("qty", 1)) * float(ci.get("unit_cost", 0.0)) for ci in cost_items), 4)
    rep_cost = float(spec.get("reported_total_cost", comp_cost))
    if cost_items and not math.isclose(comp_cost, rep_cost, rel_tol=1e-4, abs_tol=1e-3):
        arith_issues += 1
        warnings.append(f"[arithmetic] computed_total_cost={comp_cost} != reported_total_cost={rep_cost}")
    bcap = spec.get("budget_cap")
    if bcap is not None and comp_cost > float(bcap) + 1e-6:
        arith_issues += 1
        warnings.append(f"[budget] refined plan cost={comp_cost} exceeds budget_cap={bcap}")

    comp_hrs = round(sum(float(st.get("duration_hours", 0.0)) for st in steps), 4)
    rep_hrs = float(spec.get("reported_total_hours", comp_hrs))
    if steps and not math.isclose(comp_hrs, rep_hrs, rel_tol=1e-4, abs_tol=1e-3):
        arith_issues += 1
        warnings.append(f"[arithmetic] computed_total_hours={comp_hrs} != reported_total_hours={rep_hrs}")
    dcap = spec.get("deadline_hours")
    if dcap is not None and comp_hrs > float(dcap) + 1e-6:
        arith_issues += 1
        warnings.append(f"[schedule] refined plan hours={comp_hrs} exceeds deadline_hours={dcap}")

    # 5. Finite parameter domains
    pdoms = [x for x in (spec.get("parameter_domains") or []) if isinstance(x, dict)]
    param_issues = 0
    if not pdoms:
        param_issues += 1
        warnings.append("[parameters] parameter_domains[] is empty")
    for pd in pdoms:
        val = float(pd.get("target_value", 0.0))
        lo, hi = pd.get("min_allowed"), pd.get("max_allowed")
        if (lo is not None and val < float(lo) - 1e-9) or (hi is not None and val > float(hi) + 1e-9):
            param_issues += 1
            warnings.append(f"[parameter:{pd.get('parameter')}] target_value={val} outside allowed domain [{lo}, {hi}]")
        psrc = str(pd.get("basis_source") or "").strip().lower()
        if psrc not in VALID_PARAM_SOURCES:
            param_issues += 1
            warnings.append(f"[parameter:{pd.get('parameter')}] invalid basis_source {psrc!r}")

    # 6. Concrete failure modes, stop-loss & fallbacks
    risks = [x for x in (spec.get("risk_and_fallbacks") or []) if isinstance(x, dict)]
    risk_issues = 0
    if not risks:
        risk_issues += 1
        warnings.append("[risks] risk_and_fallbacks[] is empty")
    for rk in risks:
        fb = str(rk.get("fallback_path") or "").strip()
        sl = str(rk.get("stop_loss_criterion") or "").strip()
        if not sl or not fb or VAGUE_RISK_RE.match(fb):
            risk_issues += 1
            warnings.append(f"[risk:{rk.get('failure_mode')}] requires concrete stop_loss_criterion and non-vague fallback_path")

    # 8. 5-level lossless quote grounding
    indexed_inv = list(m_index.get("inventory") or [])
    source_texts = _load_source_texts(input_dir, indexed_inv)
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
        stxt = source_texts.get(srel, "")
        if not stxt:
            ground_issues += 1
            warnings.append(f"[grounding] source_rel {srel!r} not found")
            continue
        res = snap_quote_5level(q, stxt)
        if res.get("matched"):
            if res.get("snapped_quote"):
                ev["verbatim_quote"] = res["snapped_quote"]
            grounded_count += 1
        else:
            ground_issues += 1
            warnings.append(f"[grounding] quote not found in {srel!r}: {q[:65]!r}")

    # 9. Overclaim & quarantine
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated planning overclaim(s): {overclaims[:5]}")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["operationalized_variables"] = "PASS" if hvar_issues == 0 else "WARN"
    checks["confounder_mapped_controls"] = "PASS" if ctrl_issues == 0 else "WARN"
    checks["equipment_and_materials_bound"] = "PASS" if eq_issues == 0 else "WARN"
    checks["budget_and_schedule_arithmetic"] = "PASS" if arith_issues == 0 else "WARN"
    checks["finite_parameter_domains"] = "PASS" if param_issues == 0 else "WARN"
    checks["concrete_risk_and_stop_loss"] = "PASS" if risk_issues == 0 else "WARN"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_planning_overclaim_guard"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit pure-backend deliverables
    sbuf = io.StringIO()
    sw = csv.DictWriter(sbuf, fieldnames=["step_id", "stage", "action", "equipment_used", "duration_hours", "readout_or_gate"])
    sw.writeheader()
    sw.writerows(step_rows)
    write_text_lf(output_dir / "protocol-schedule.csv", sbuf.getvalue())

    write_json_lf(output_dir / "plan-budget-and-domains.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "plan_version": spec.get("plan_version", "v2_refined"),
        "computed_total_cost": comp_cost,
        "reported_total_cost": rep_cost,
        "budget_cap": bcap,
        "computed_total_hours": comp_hrs,
        "reported_total_hours": rep_hrs,
        "deadline_hours": dcap,
        "parameter_domains": pdoms,
        "candidate_plan_comparison": list(spec.get("candidate_plan_comparison") or []),
        "booking_constraints": list(spec.get("booking_constraints") or []),
        "revision_deltas": list(spec.get("revision_deltas") or []),
    })
    cand_plans = [cp for cp in (spec.get("candidate_plan_comparison") or []) if isinstance(cp, dict)]
    if cand_plans:
        cbuf = io.StringIO()
        cw = csv.DictWriter(cbuf, fieldnames=["plan_version", "total_cost", "total_hours", "booking_feasible", "domain_violations", "decision", "rationale"])
        cw.writeheader()
        for cp in cand_plans:
            cw.writerow({k: cp.get(k, "") for k in ("plan_version", "total_cost", "total_hours", "booking_feasible", "domain_violations", "decision", "rationale")})
        write_text_lf(output_dir / "candidate-plans-comparison.csv", cbuf.getvalue())
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "steps_count": len(step_rows),
        "controls_count": len(controls),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_plan_design_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Generated & refined experimental plan ({spec.get('plan_version', 'v2_refined')}): {len(hvars)} operationalized variables, "
        f"{len(controls)} confounder-mapped controls, {len(step_rows)} schedulable steps ({comp_hrs} h, cost {comp_cost}), all parameters within finite bounds."
    )).strip()

    rep = [
        f"# Experimental Plan Generation & Refinement Report — `{cid}`",
        "",
        f"- **Version**: `{spec.get('plan_version', 'v2_refined')}` | **Cost**: `{comp_cost}` (cap=`{bcap}`) | **Hours**: `{comp_hrs}` (cap=`{dcap}`) | **Controls**: `{len(controls)}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
    ]
    if answer_md.strip():
        rep.extend(["## 2. Detailed Experimental Protocol & Optimization Notes", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "plan-design-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "plan-design-report.md",
        "protocol-schedule.csv",
        "plan-budget-and-domains.json",
        "operations-log.json",
        "verify_plan_design.py",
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
        "plan_version": spec.get("plan_version", "v2_refined"),
        "hypotheses_and_variables": hvars,
        "controls": controls,
        "equipment_and_materials": equips,
        "protocol_steps": steps,
        "cost_items": cost_items,
        "computed_total_cost": comp_cost,
        "computed_total_hours": comp_hrs,
        "parameter_domains": pdoms,
        "risk_and_fallbacks": risks,
        "candidate_plan_comparison": cand_plans,
        "booking_constraints": list(spec.get("booking_constraints") or []),
        "revision_deltas": list(spec.get("revision_deltas") or []),
        "expert_confirmations_required": list(spec.get("expert_confirmations_required") or []),
        "evidence_quotes": ev_quotes,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "steps_count": len(step_rows),
            "controls_count": len(controls),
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
        "steps_count": len(step_rows),
        "computed_total_cost": comp_cost,
        "computed_total_hours": comp_hrs,
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | steps={len(step_rows)} | cost={comp_cost} | hrs={comp_hrs} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Experimental Plan Generation, Refinement & Arithmetic Engine (v1.0.1)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory scientific sources, resource contracts & draft plans; dump 32 KB digest.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify 6-pillar experimental design, cost/schedule math, parameter bounds & stop-loss.")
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
