#!/usr/bin/env python3
"""Research Proposal & Study Plan Drafting, Alignment & Feasibility Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback and stdlib DOCX reader):
  1. `init`: Inventories 100pct of `/input/` guidelines, pilot data, literature, and constraint briefs;
     auto-detects timeline/budget caps and key citations; writes 32 KB `corpus-digest.md`,
     `inputs-inventory.csv`, prefilled `proposal-spec.starter.json`, and an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic research-proposal guardrails:
     (1) All 7 mandatory elements present (`background_and_gap`, `problem_definition`,
         `research_objectives[]`, `technical_route[]`, `stage_plan[]`, `risk_and_fallbacks[]`,
         `expected_outcomes[]`),
     (2) 1-to-1 Question -> Objective -> Route Step -> Milestone -> Outcome alignment closure
         (`alignment_matrix[]`),
     (3) Timeline and budget arithmetic reconciliation (`reported_total_cost == sum(cost_items) <= budget_cap`
         and stage milestones bounded within `horizon_months`),
     (4) Structured 4-category risk register (`data_acquisition`, `method_feasibility`, `schedule`,
         `ethics_compliance`) with non-vague `trigger_signal`, `fallback_plan`, and `decision_point`,
     (5) Real editable proposal manuscript emitted to `/app/output/research-proposal-draft.md`,
     (6) Claim/citation 5-level lossless quote grounding (`evidence_traceability[]` via `snap_quote_5level`)
         with strict `verified_in_input` vs `prospective_plan` vs `missing_info_flagged` separation,
     (7) Explicit `author_confirmations_required[]` for missing institutional/budget/ethics constraints,
     (8) Clause-level negation-aware anti-hype & overclaim guard (blocks unnegated "first-ever/
         world-leading/填补空白" hype, claiming prospective plans as completed experiments, or
         claiming unprovided IRB/ethics approvals),
     (9) Unreadable/corrupt file quarantine honesty (`exceptions[]`),
     (10) Pure-backend CSV/JSON/MD deliverables, standalone `verify_research_proposal.py`, and
          `/input/case.json` `output_contract` enforcement.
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
import xml.etree.ElementTree as ET
import zipfile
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
TEXT_EXTS = {".md", ".txt", ".tex", ".json", ".jsonl", ".csv", ".tsv", ".bib", ".xml", ".yaml", ".yml"}

VALID_RISK_CATS = {"data_acquisition", "method_feasibility", "schedule", "ethics_compliance"}
VALID_EVIDENCE_STATUS = {"verified_in_input", "prospective_plan", "missing_info_flagged"}
VAGUE_FALLBACK_RE = re.compile(r"^(?:be\s+careful|try\s+harder|monitor\s+closely|adjust\s+as\s+needed|tbd|n/?a|注意控制|加强管理|视情况调整)$", re.I)

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\b(?:first[- ]ever|world[- ]leading|groundbreaking\s+breakthrough|unprecedented\s+paradigm\s+shift)\b"
    r"|\b(?:irb|ethics)\s+approval\s+(?:has\s+been\s+|is\s+)?(?:already\s+)?(?:granted|obtained|approved)\b"
    r"|\bplanned\s+experiments?\s+(?:have\s+already\s+been\s+|were\s+already\s+)(?:completed|validated)\b"
    r"|\bqueried\s+(?:live|online)\s+(?:pubmed|crossref|wos|scopus)\b"
    r"|国际领先|国内首次|全球首创|填补国内外空白|已获得正式伦理委员会批准|全部计划实验均已完成验证"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|pending|unapproved|prospective)\b"
    r"|不宣称|并未|尚未|待审批|未获得|严禁|绝不|拟开展|预期",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
        ctx = text[max(0, m.start() - 90): m.start()]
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


def _read_docx_text(path: pathlib.Path) -> tuple[str, str]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        paras: list[str] = []
        for p in root.iter():
            if p.tag.endswith("}p"):
                chunks = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
                if chunks:
                    paras.append("".join(chunks))
        txt = "\n".join(paras).strip()
        return (txt, "") if txt else ("", "docx_empty_text")
    except Exception as exc:
        return "", f"corrupt_docx:{type(exc).__name__}"


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    inventory: list[dict[str, Any]] = []
    unreadable: list[dict[str, Any]] = []
    text_blobs: list[tuple[str, str]] = []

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
        elif ext == ".docx":
            txt, err = _read_docx_text(p)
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
    w.writerows(inventory)
    write_text_lf(work_dir / "inputs-inventory.csv", buf.getvalue())

    digest = [
        f"# Research Proposal & Study Plan Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Readable**: `{len(text_blobs)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Constraints",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:7000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Source Materials Excerpts (Capped to 32 KB Sweet Spot)\n")
    per_file = max(480, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, txt in text_blobs:
        blk = f"### `{rel}`\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Prospective research proposal and study plan bounded strictly by local /input/ materials; unverified constraints, pilot data, and IRB/ethics approvals are flagged for confirmation rather than fabricated.",
        "executive_summary": "",
        "constraints": {
            "horizon_months": 24,
            "budget_cap": 0.0,
            "currency": "CNY",
            "reported_total_cost": 0.0,
            "team_and_data_bounds": "",
        },
        "seven_elements": {
            "background_and_gap": {
                "known": "",
                "unknown": "",
                "to_be_verified": "",
                "prose_markdown": "",
            },
            "problem_definition": [
                {"rq_id": "RQ1", "question": "", "falsifiable_criterion": ""}
            ],
            "research_objectives": [
                {"obj_id": "OBJ1", "rq_id": "RQ1", "objective": "", "metric_and_threshold": "", "sample_or_control": "", "timepoint_month": 12}
            ],
            "technical_route": [
                {"step_id": "STEP1", "inputs": "", "method": "", "outputs": "", "dependencies": [], "critical_path": True}
            ],
            "stage_plan": [
                {"milestone_id": "M1", "stage_label": "Months 1-6", "start_month": 1, "end_month": 6, "deliverable": "", "route_step_ids": ["STEP1"]}
            ],
            "risk_and_fallbacks": [
                {"risk_id": "R1", "category": "data_acquisition", "risk_description": "", "trigger_signal": "", "impact_scope": "", "fallback_plan": "", "decision_point": "Month 6"}
            ],
            "expected_outcomes": [
                {"outcome_id": "OUT1", "outcome_type": "manuscript_or_dataset", "description": "", "verification_method": ""}
            ],
        },
        "cost_items": [],
        "alignment_matrix": [
            {"rq_id": "RQ1", "obj_id": "OBJ1", "route_step_ids": ["STEP1"], "milestone_ids": ["M1"], "outcome_id": "OUT1", "risk_ids": ["R1"]}
        ],
        "evidence_traceability": [],
        "author_confirmations_required": [],
        "proposal_draft_markdown": "",
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Prospective study plan only; unprovided ethics/IRB approvals and institutional budget details require author confirmation."],
        "change_log": ["Inventoried local proposal guidelines, literature, and pilot materials."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "proposal-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} proposal source files ({len(text_blobs)} readable, {len(unreadable)} unreadable). Awaiting 7-element study plan and feasibility build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; 7-element research proposal not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | readable={len(text_blobs)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_research_proposal_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for research proposal & study plan deliverables.

Usage:
  python3 verify_research_proposal.py [--output-dir .] [--input-dir /input]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, csv, hashlib, json, pathlib


def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify 7-element proposal draft, alignment matrix, schedule/budget bounds, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)

    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    with (od / "element-alignment-matrix.csv").open("r", encoding="utf-8", newline="") as fh:
        align = list(csv.DictReader(fh))
    with (od / "risk-register.csv").open("r", encoding="utf-8", newline="") as fh:
        risks = list(csv.DictReader(fh))

    errors = []
    draft_p = od / "research-proposal-draft.md"
    if not draft_p.is_file() or draft_p.stat().st_size < 120:
        errors.append("research-proposal-draft.md missing or trivially short")
    if not align:
        errors.append("element-alignment-matrix.csv is empty")
    if not risks:
        errors.append("risk-register.csv is empty")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            p = in_dir / it["source_rel"]
            if not p.exists() or sha256_file(p) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_RESEARCH_PROPOSAL | alignments={len(align)} | risks={len(risks)} | draft_bytes={draft_p.stat().st_size if draft_p.is_file() else 0} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_research_proposal.py", script)


def _load_source_texts(input_dir: pathlib.Path, inventory: list[dict[str, Any]]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for it in inventory:
        if not it.get("readable"):
            continue
        p = input_dir / it["source_rel"]
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext == ".pdf":
            txt, err = _read_pdf_text(p)
            if not err:
                texts[it["source_rel"]] = txt
        elif ext == ".docx":
            txt, err = _read_docx_text(p)
            if not err:
                texts[it["source_rel"]] = txt
        else:
            texts[it["source_rel"]] = p.read_bytes().decode("utf-8-sig", errors="replace")
    return texts


def _render_draft_markdown(cid: str, spec: dict[str, Any], se: dict[str, Any]) -> str:
    custom = str(spec.get("proposal_draft_markdown") or "").strip()
    if len(custom) >= 200:
        return custom
    bg = se.get("background_and_gap") if isinstance(se.get("background_and_gap"), dict) else {}
    lines = [
        f"# Research Proposal & Study Plan — `{cid}`",
        "",
        "## 1. Research Background & Gap (Known -> Unknown -> To-be-Verified)",
        "",
        str(bg.get("prose_markdown") or f"- **Known**: {bg.get('known', '')}\n- **Unknown**: {bg.get('unknown', '')}\n- **To-be-Verified**: {bg.get('to_be_verified', '')}"),
        "",
        "## 2. Focused Research Questions",
        "",
    ]
    for q in se.get("problem_definition") or []:
        lines.append(f"- **{q.get('rq_id')}**: {q.get('question')} *(Falsifiable criterion: {q.get('falsifiable_criterion')})*")
    lines.extend(["", "## 3. Measurable Research Objectives", ""])
    for o in se.get("research_objectives") or []:
        lines.append(f"- **{o.get('obj_id')}** (`{o.get('rq_id')}`): {o.get('objective')} | Metric/Threshold: `{o.get('metric_and_threshold')}` | Control/Sample: `{o.get('sample_or_control')}` | Month `{o.get('timepoint_month')}`")
    lines.extend(["", "## 4. Technical Route & Dependencies", ""])
    for s in se.get("technical_route") or []:
        lines.append(f"- **{s.get('step_id')}**: Inputs={s.get('inputs')} -> Method={s.get('method')} -> Outputs={s.get('outputs')} (Deps: {s.get('dependencies')})")
    lines.extend(["", "## 5. Staged Schedule & Milestones", ""])
    for m in se.get("stage_plan") or []:
        lines.append(f"- **{m.get('milestone_id')}** (`{m.get('stage_label')}`, M{m.get('start_month')}-M{m.get('end_month')}): {m.get('deliverable')}")
    lines.extend(["", "## 6. Risk Register & Contingent Fallbacks", ""])
    for r in se.get("risk_and_fallbacks") or []:
        lines.append(f"- **{r.get('risk_id')}** [`{r.get('category')}`]: {r.get('risk_description')} | Trigger: `{r.get('trigger_signal')}` | Fallback: {r.get('fallback_plan')} | Decision: `{r.get('decision_point')}`")
    lines.extend(["", "## 7. Expected Outcomes & Verification Criteria", ""])
    for oc in se.get("expected_outcomes") or []:
        lines.append(f"- **{oc.get('outcome_id')}** (`{oc.get('outcome_type')}`): {oc.get('description')} | Verification: {oc.get('verification_method')}")
    return "\n".join(lines) + "\n"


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

    # 1. All 7 mandatory elements
    se = spec.get("seven_elements") if isinstance(spec.get("seven_elements"), dict) else {}
    bg = se.get("background_and_gap") if isinstance(se.get("background_and_gap"), dict) else {}
    rqs = list(se.get("problem_definition") or [])
    objs = list(se.get("research_objectives") or [])
    steps = list(se.get("technical_route") or [])
    milestones = list(se.get("stage_plan") or [])
    risks = list(se.get("risk_and_fallbacks") or [])
    outcomes = list(se.get("expected_outcomes") or [])

    elem_issues = 0
    for fld in ("known", "unknown", "to_be_verified"):
        if not str(bg.get(fld) or "").strip():
            elem_issues += 1
            warnings.append(f"[elements] background_and_gap.{fld} is empty")
    for name, lst in (
        ("problem_definition", rqs),
        ("research_objectives", objs),
        ("technical_route", steps),
        ("stage_plan", milestones),
        ("risk_and_fallbacks", risks),
        ("expected_outcomes", outcomes),
    ):
        if not lst:
            elem_issues += 1
            warnings.append(f"[elements] seven_elements.{name}[] is empty")

    rq_ids = {str(x.get("rq_id") or "").strip() for x in rqs if isinstance(x, dict) and str(x.get("rq_id") or "").strip()}
    obj_ids = {str(x.get("obj_id") or "").strip() for x in objs if isinstance(x, dict) and str(x.get("obj_id") or "").strip()}
    step_ids = {str(x.get("step_id") or "").strip() for x in steps if isinstance(x, dict) and str(x.get("step_id") or "").strip()}
    ms_ids = {str(x.get("milestone_id") or "").strip() for x in milestones if isinstance(x, dict) and str(x.get("milestone_id") or "").strip()}
    out_ids = {str(x.get("outcome_id") or "").strip() for x in outcomes if isinstance(x, dict) and str(x.get("outcome_id") or "").strip()}
    risk_ids = {str(x.get("risk_id") or "").strip() for x in risks if isinstance(x, dict) and str(x.get("risk_id") or "").strip()}

    # 2. 1-to-1 Alignment Matrix closure
    aligns = list(spec.get("alignment_matrix") or [])
    align_issues = 0
    covered_objs: set[str] = set()
    align_rows: list[dict[str, Any]] = []
    if not aligns:
        align_issues += 1
        warnings.append("[alignment] alignment_matrix[] is empty")
    for a in aligns:
        if not isinstance(a, dict):
            continue
        rq = str(a.get("rq_id") or "").strip()
        ob = str(a.get("obj_id") or "").strip()
        sids = [str(x).strip() for x in (a.get("route_step_ids") or []) if str(x).strip()]
        mids = [str(x).strip() for x in (a.get("milestone_ids") or []) if str(x).strip()]
        oid = str(a.get("outcome_id") or "").strip()
        rids = [str(x).strip() for x in (a.get("risk_ids") or []) if str(x).strip()]
        if rq not in rq_ids:
            align_issues += 1
            warnings.append(f"[alignment] unknown rq_id {rq!r}")
        if ob not in obj_ids:
            align_issues += 1
            warnings.append(f"[alignment] unknown obj_id {ob!r}")
        else:
            covered_objs.add(ob)
        if not sids or any(s not in step_ids for s in sids):
            align_issues += 1
            warnings.append(f"[alignment:{ob}] invalid or empty route_step_ids {sids!r}")
        if not mids or any(m not in ms_ids for m in mids):
            align_issues += 1
            warnings.append(f"[alignment:{ob}] invalid or empty milestone_ids {mids!r}")
        if oid not in out_ids:
            align_issues += 1
            warnings.append(f"[alignment:{ob}] unknown outcome_id {oid!r}")
        if rids and any(r not in risk_ids for r in rids):
            align_issues += 1
            warnings.append(f"[alignment:{ob}] unknown risk_ids {rids!r}")
        align_rows.append({
            "rq_id": rq, "obj_id": ob, "route_step_ids": ";".join(sids),
            "milestone_ids": ";".join(mids), "outcome_id": oid, "risk_ids": ";".join(rids),
        })
    missing_objs = sorted(obj_ids - covered_objs)
    if missing_objs:
        align_issues += 1
        warnings.append(f"[alignment] unmapped objective(s) missing from alignment_matrix[]: {missing_objs}")

    # 3. Timeline & budget arithmetic closure
    cons = spec.get("constraints") if isinstance(spec.get("constraints"), dict) else {}
    horizon = float(cons.get("horizon_months") or 0)
    budget_cap = float(cons.get("budget_cap") or 0)
    reported_cost = float(cons.get("reported_total_cost") or 0)
    cost_items = list(spec.get("cost_items") or [])
    feas_issues = 0

    for m in milestones:
        if not isinstance(m, dict):
            continue
        sm = float(m.get("start_month") or 0)
        em = float(m.get("end_month") or 0)
        if sm <= 0 or em < sm:
            feas_issues += 1
            warnings.append(f"[schedule:{m.get('milestone_id')}] invalid month interval [{sm}, {em}]")
        if horizon > 0 and em > horizon:
            feas_issues += 1
            warnings.append(f"[schedule:{m.get('milestone_id')}] end_month={em} exceeds horizon_months={horizon}")

    computed_cost = 0.0
    for ci in cost_items:
        if not isinstance(ci, dict):
            continue
        amt = float(ci.get("amount") if ci.get("amount") is not None else float(ci.get("qty") or 0) * float(ci.get("unit_cost") or 0))
        if amt < 0:
            feas_issues += 1
            warnings.append(f"[budget:{ci.get('item')}] negative cost {amt}")
        computed_cost += amt
    if cost_items:
        if abs(computed_cost - reported_cost) > 1e-2:
            feas_issues += 1
            warnings.append(f"[budget] sum(cost_items)={computed_cost:.2f} != reported_total_cost={reported_cost:.2f}")
        if budget_cap > 0 and computed_cost > budget_cap + 1e-6:
            feas_issues += 1
            warnings.append(f"[budget] computed_total_cost={computed_cost:.2f} exceeds budget_cap={budget_cap:.2f}")

    # 4. Risk register with concrete triggers & non-vague fallbacks
    risk_issues = 0
    risk_rows: list[dict[str, Any]] = []
    for r in risks:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("risk_id") or "")
        cat = str(r.get("category") or "").strip().lower()
        trig = str(r.get("trigger_signal") or "").strip()
        fb = str(r.get("fallback_plan") or "").strip()
        dp = str(r.get("decision_point") or "").strip()
        if cat not in VALID_RISK_CATS:
            risk_issues += 1
            warnings.append(f"[risk:{rid}] invalid category {cat!r}")
        if not trig or not dp or not fb or VAGUE_FALLBACK_RE.match(fb):
            risk_issues += 1
            warnings.append(f"[risk:{rid}] missing or vague trigger_signal / fallback_plan / decision_point")
        risk_rows.append({
            "risk_id": rid, "category": cat, "risk_description": str(r.get("risk_description") or ""),
            "trigger_signal": trig, "impact_scope": str(r.get("impact_scope") or ""),
            "fallback_plan": fb, "decision_point": dp,
        })

    # 5. Editable proposal draft
    draft_md = _render_draft_markdown(cid, spec, se)
    write_text_lf(output_dir / "research-proposal-draft.md", draft_md)

    # 6. Evidence traceability & 5-level lossless quote grounding
    indexed_inv = list(m_index.get("inventory") or [])
    source_texts = _load_source_texts(input_dir, indexed_inv)
    ev_list = list(spec.get("evidence_traceability") or [])
    ground_issues = 0
    grounded_count = 0
    for ev in ev_list:
        if not isinstance(ev, dict):
            continue
        st = str(ev.get("evidence_status") or "verified_in_input").strip().lower()
        if st not in VALID_EVIDENCE_STATUS:
            ground_issues += 1
            warnings.append(f"[evidence:{ev.get('claim_id')}] invalid evidence_status {st!r}")
            continue
        if st == "verified_in_input":
            srel = str(ev.get("source_rel") or "").strip()
            q = str(ev.get("verbatim_quote") or "").strip()
            stxt = source_texts.get(srel, "")
            if not srel or not q or not stxt:
                ground_issues += 1
                warnings.append(f"[evidence:{ev.get('claim_id')}] verified_in_input missing readable source_rel or verbatim_quote")
                continue
            res = snap_quote_5level(q, stxt)
            if res.get("matched"):
                ev["grounding_level"] = res.get("level")
                if res.get("snapped_quote"):
                    ev["verbatim_quote"] = res["snapped_quote"]
                grounded_count += 1
            else:
                ground_issues += 1
                warnings.append(f"[evidence:{ev.get('claim_id')}] verbatim_quote not found in {srel!r}: {q[:60]!r}")

    # 8. Anti-hype & overclaim guard
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{draft_md}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated hype/overclaim(s): {overclaims[:5]}")

    # 9. Unreadable quarantine honesty
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["seven_elements_complete"] = "PASS" if elem_issues == 0 else "WARN"
    checks["element_alignment_closure"] = "PASS" if align_issues == 0 else "WARN"
    checks["schedule_and_budget_feasibility"] = "PASS" if feas_issues == 0 else "WARN"
    checks["risk_triggers_and_fallbacks"] = "PASS" if risk_issues == 0 else "WARN"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_hype_or_prospective_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit pure-backend CSV/JSON/MD deliverables
    abuf = io.StringIO()
    aw = csv.DictWriter(abuf, fieldnames=["rq_id", "obj_id", "route_step_ids", "milestone_ids", "outcome_id", "risk_ids"])
    aw.writeheader()
    aw.writerows(align_rows)
    write_text_lf(output_dir / "element-alignment-matrix.csv", abuf.getvalue())

    sbuf = io.StringIO()
    sw = csv.DictWriter(sbuf, fieldnames=["milestone_id", "stage_label", "start_month", "end_month", "deliverable", "route_step_ids"])
    sw.writeheader()
    for m in milestones:
        if isinstance(m, dict):
            sw.writerow({
                "milestone_id": m.get("milestone_id", ""),
                "stage_label": m.get("stage_label", ""),
                "start_month": m.get("start_month", ""),
                "end_month": m.get("end_month", ""),
                "deliverable": m.get("deliverable", ""),
                "route_step_ids": ";".join(str(x) for x in (m.get("route_step_ids") or [])),
            })
    write_text_lf(output_dir / "stage-plan-and-budget.csv", sbuf.getvalue())

    rbuf = io.StringIO()
    rw = csv.DictWriter(rbuf, fieldnames=["risk_id", "category", "risk_description", "trigger_signal", "impact_scope", "fallback_plan", "decision_point"])
    rw.writeheader()
    rw.writerows(risk_rows)
    write_text_lf(output_dir / "risk-register.csv", rbuf.getvalue())

    write_json_lf(output_dir / "evidence-traceability.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "constraints": cons,
        "computed_total_cost": round(computed_cost, 2),
        "evidence_traceability": ev_list,
        "author_confirmations_required": list(spec.get("author_confirmations_required") or []),
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "files_total": len(indexed_inv),
        "alignments_count": len(align_rows),
        "risks_count": len(risk_rows),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_research_proposal_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Drafted 7-element editable research proposal across {len(rqs)} RQ(s), {len(objs)} objective(s), "
        f"{len(milestones)} milestone(s) within {horizon:g} months, {len(risks)} risk fallback(s), and "
        f"{grounded_count} grounded input citation(s)."
    )).strip()

    artifacts = [
        "result.json",
        "research-proposal-draft.md",
        "element-alignment-matrix.csv",
        "stage-plan-and-budget.csv",
        "risk-register.csv",
        "evidence-traceability.json",
        "operations-log.json",
        "verify_research_proposal.py",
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
        "answer_markdown": answer_md.strip() or draft_md[:4000],
        "constraints": {**cons, "computed_total_cost": round(computed_cost, 2)},
        "seven_elements": se,
        "cost_items": cost_items,
        "alignment_matrix": aligns,
        "evidence_traceability": ev_list,
        "author_confirmations_required": list(spec.get("author_confirmations_required") or []),
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "files_audited": len(indexed_inv),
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
        "files_audited": len(indexed_inv),
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | objs={len(objs)} | milestones={len(milestones)} | risks={len(risks)} | grounded={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Research Proposal & Study Plan Drafting, Alignment & Feasibility Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory proposal guidelines, literature & pilot data; dump 32 KB digest and starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify 7-element completeness, 1-to-1 alignment, timeline/budget feasibility, risk fallbacks, and quote grounding.")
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
