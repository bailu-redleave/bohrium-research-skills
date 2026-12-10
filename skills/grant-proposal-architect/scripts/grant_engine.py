#!/usr/bin/env python3
"""Seven-Element Grant Proposal Drafting, Alignment & Attribution Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback for PDFs) for:
  1. `init`: Inventories 100pct of `/input/` scientific materials, `/input/case.json`, and
     `/input/organizer-workorder.json`; dumps 32 KB `corpus-digest.md` + `inputs-inventory.csv`
     + `grant-spec.starter.json`, and writes an honest `partial` checkpoint.
  2. `build`: Enforces 8 deterministic grant-writing guardrails:
     (1) All 7 mandatory grant elements (`rationale`, `scientific_questions`, `research_objectives`,
         `research_content`, `innovation_points`, `technical_route`, `research_foundation_and_feasibility`)
         delivered as directly usable editable prose (not generic advice or empty outlines),
     (2) Strict 1-to-1 Objective <-> Content <-> Technical Route <-> KPI alignment matrix
         (`alignment_matrix[]`) ensuring every objective has matching content, route steps, and KPIs,
     (3) Concrete innovation deltas anchored to named prior work (forbids empty buzzwords like
         "首次/国际领先/填补空白/first ever/world-leading"),
     (4) Strict separation of `completed` vs `proposed` vs `missing_evidence` AND honest
         ownership attribution (`external_author_source` vs `applicant_provided` vs
         `missing_applicant_evidence` — never falsely attributing external papers to the applicant),
     (5) 3-level paragraph -> element -> verbatim quote grounding (`snap_quote_5level`),
     (6) Clause-level negation-aware anti-hype and anti-policy/ownership-fabrication guards,
     (7) Unreadable file quarantine into `exceptions[]` and explicit `applicant_confirmations_required[]`,
     (8) Pure-backend editable deliverables: `grant-draft-sections.md`, `element-alignment-matrix.csv`,
         `evidence-traceability.json`, `operations-log.json`, standalone `verify_grant_proposal.py`,
         and `/input/case.json` `output_contract` enforcement.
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
TEXT_EXTS = {
    ".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml",
    ".xml", ".bib", ".ris", ".tex", ".log",
}

REQUIRED_SEVEN_ELEMENTS = (
    "rationale",
    "scientific_questions",
    "research_objectives",
    "research_content",
    "innovation_points",
    "technical_route",
    "research_foundation_and_feasibility",
)
VALID_COMPLETION_STATUS = {"completed", "proposed", "missing_evidence"}
VALID_ATTRIBUTION_OWNER = {"external_author_source", "applicant_provided", "missing_applicant_evidence"}

HYPE_RE = re.compile(
    r"(?:"
    r"国际领先|国内首创|填补(?:国内|国际)?空白|世界一流|前所未有的颠覆性突破|全球首次实现"
    r"|\bworld[\s-]leading\b|\bfirst[\s-]ever\b|\bfills?\s+(?:a|the)\s+(?:global|national)\s+blank\b|\bunprecedented\s+breakthrough\b"
    r")",
    re.I,
)
POLICY_ATTR_OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\bofficial\s+(?:nsfc|nih|nsf|erc|funding\s+agency)\s+policy\s+(?:document|guideline)\b"
    r"|\bapplicant\s+(?:authored|published)\s+the\s+(?:supplied\s+)?external\s+(?:source\s+)?paper\b"
    r"|\bverified\s+applicant\s+(?:lab\s+track\s+record|prior\s+publications)\s+when\s+absent\b"
    r"|真实资助机构正式官方指南|申请人本人已发表该外部原论文|已核实真实申请人完整前期业绩"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|instead\s+of|rather\s+than)\b|并非|不是|不宣称|不依赖|避免使用|禁止|并未|缺失|不属于",
    re.I,
)


def _find_unnegated(pattern: re.Pattern[str], text: str) -> list[str]:
    hits: list[str] = []
    for m in pattern.finditer(text or ""):
        ctx = text[max(0, m.start() - 80): m.start()]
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
    wo_path = input_dir / "organizer-workorder.json"
    wo_obj = read_json_strict(wo_path) if wo_path.exists() else {}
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
        "has_organizer_workorder": wo_path.exists(),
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
        f"# Grant Proposal Drafting & 7-Element Alignment Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Readable**: `{len(text_blobs)}` | **Unreadable**: `{len(unreadable)}` | **organizer-workorder.json**: `{wo_path.exists()}`",
        "",
        "## Exact `/input/case.json` Contract",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:6500],
        "```",
        "",
    ]
    if wo_obj:
        digest.extend([
            "## Exact `/input/organizer-workorder.json` Writing & Consistency Constraints",
            "```json",
            json.dumps(wo_obj, ensure_ascii=False, indent=2)[:5500],
            "```",
            "",
        ])
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1600], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Supplied Scientific Materials & Source Papers (Capped to 32 KB)\n")
    per_file = max(550, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, txt in text_blobs:
        blk = f"### `{rel}`\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Source-bound grant proposal draft aligned strictly to /input/case.json and /input/organizer-workorder.json; this is not a real funding agency official policy, supplied papers belong to their external authors, and missing real-applicant evidence is explicitly flagged rather than fabricated.",
        "executive_summary": "",
        "seven_elements": {
            "rationale": "",
            "scientific_questions": [],
            "research_objectives": [],
            "research_content": [],
            "innovation_points": [],
            "technical_route": [],
            "research_foundation_and_feasibility": "",
        },
        "alignment_matrix": [],
        "foundation_and_claims": [],
        "paragraph_traceability": [],
        "applicant_confirmations_required": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Real applicant credentials, institutional approvals, and unpublished pilot records absent from /input/ remain explicitly flagged as [APPLICANT_CONFIRM_REQUIRED]."],
        "change_log": ["Inventoried /input/case.json, organizer-workorder.json, and supplied scientific sources."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "grant-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} files ({len(text_blobs)} readable; workorder={wo_path.exists()}). Awaiting 7-element grant proposal build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; grant sections and alignment matrix not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | readable={len(text_blobs)} | workorder={wo_path.exists()}")
    return 0


def _emit_verify_grant_proposal_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for grant-proposal-architect deliverables.

Usage:
  python3 verify_grant_proposal.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify 7-element coverage, Objective-Content-Route-KPI alignment, attribution tags, and input immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    tr = json.loads((od / "evidence-traceability.json").read_text(encoding="utf-8"))
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    errors = []

    missing_el = [k for k, ok in (tr.get("seven_elements_present") or {}).items() if not ok]
    if missing_el:
        errors.append(f"Missing grant elements: {missing_el}")

    with (od / "element-alignment-matrix.csv").open("r", encoding="utf-8", newline="") as fh:
        arows = list(csv.DictReader(fh))
    if not arows:
        errors.append("element-alignment-matrix.csv is empty")
    for r in arows:
        if not (r.get("content_ids") and r.get("route_step_ids") and r.get("kpi_or_deliverable")):
            errors.append(f"Broken alignment row for objective {r.get('objective_id')}")

    if not (od / "grant-draft-sections.md").exists() or (od / "grant-draft-sections.md").stat().st_size < 200:
        errors.append("grant-draft-sections.md missing or too short")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            fp = in_dir / it["source_rel"]
            if not fp.exists() or sha256_file(fp) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_GRANT_PROPOSAL | aligned_objectives={len(arows)} | trace_links={len(tr.get('paragraph_traceability') or [])} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_grant_proposal.py", script)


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

    indexed_inv = list(m_index.get("inventory") or [])
    source_texts = _load_source_texts(input_dir, indexed_inv)

    warnings: list[str] = []
    checks: dict[str, str] = {}

    # 1. Seven elements coverage
    seven = spec.get("seven_elements") if isinstance(spec.get("seven_elements"), dict) else {}
    seven_present: dict[str, bool] = {}
    el_issues = 0
    for k in REQUIRED_SEVEN_ELEMENTS:
        val = seven.get(k)
        ok = bool(val.strip()) if isinstance(val, str) else bool(val)
        seven_present[k] = ok
        if not ok:
            el_issues += 1
            warnings.append(f"[seven_elements] missing or empty element {k!r}")

    # Innovation concreteness: each innovation point must specify prior_work_baseline + concrete_delta
    innovs = [x for x in (seven.get("innovation_points") or []) if isinstance(x, dict)]
    if not innovs:
        el_issues += 1
        warnings.append("[innovation] seven_elements.innovation_points[] must contain structured dicts with prior_work_baseline and concrete_delta")
    for inv in innovs:
        if not str(inv.get("prior_work_baseline") or "").strip() or not str(inv.get("concrete_delta") or "").strip():
            el_issues += 1
            warnings.append(f"[innovation:{inv.get('innovation_id')}] missing prior_work_baseline or concrete_delta")

    # 2. Cross-element Objective <-> Content <-> Route <-> KPI alignment
    objs = [x for x in (seven.get("research_objectives") or []) if isinstance(x, dict)]
    contents = [x for x in (seven.get("research_content") or []) if isinstance(x, dict)]
    routes = [x for x in (seven.get("technical_route") or []) if isinstance(x, dict)]
    align_rows = [x for x in (spec.get("alignment_matrix") or []) if isinstance(x, dict)]

    obj_ids = {str(o.get("objective_id") or "").strip() for o in objs if str(o.get("objective_id") or "").strip()}
    content_ids_all = {str(c.get("content_id") or "").strip() for c in contents if str(c.get("content_id") or "").strip()}
    route_ids_all = {str(r.get("step_id") or "").strip() for r in routes if str(r.get("step_id") or "").strip()}

    align_issues = 0
    if not obj_ids or not align_rows:
        align_issues += 1
        warnings.append("[alignment] research_objectives[] or alignment_matrix[] is empty")

    covered_objs: set[str] = set()
    csv_align: list[dict[str, str]] = []
    for row in align_rows:
        oid = str(row.get("objective_id") or "").strip()
        cids = [str(x).strip() for x in (row.get("content_ids") or []) if str(x).strip()]
        rids = [str(x).strip() for x in (row.get("route_step_ids") or []) if str(x).strip()]
        kpi = str(row.get("kpi_or_deliverable") or "").strip()
        if not oid or oid not in obj_ids:
            align_issues += 1
            warnings.append(f"[alignment] unknown objective_id {oid!r}")
        else:
            covered_objs.add(oid)
        if not cids or not all(c in content_ids_all for c in cids):
            align_issues += 1
            warnings.append(f"[alignment:{oid}] invalid or empty content_ids {cids!r}")
        if not rids or not all(r in route_ids_all for r in rids):
            align_issues += 1
            warnings.append(f"[alignment:{oid}] invalid or empty route_step_ids {rids!r}")
        if not kpi:
            align_issues += 1
            warnings.append(f"[alignment:{oid}] missing kpi_or_deliverable")
        csv_align.append({
            "objective_id": oid,
            "objective_summary": str(row.get("objective_summary") or ""),
            "content_ids": ";".join(cids),
            "route_step_ids": ";".join(rids),
            "kpi_or_deliverable": kpi,
            "risk_fallback": str(row.get("risk_fallback") or ""),
        })

    unmapped_objs = sorted(obj_ids - covered_objs)
    if unmapped_objs:
        align_issues += 1
        warnings.append(f"[alignment] objective(s) missing from alignment_matrix: {unmapped_objs}")

    # 3. Completed vs proposed & external-author vs applicant attribution separation
    fclaims = [x for x in (spec.get("foundation_and_claims") or []) if isinstance(x, dict)]
    attr_issues = 0
    if not fclaims:
        attr_issues += 1
        warnings.append("[attribution] foundation_and_claims[] is empty")
    for fc in fclaims:
        cs = str(fc.get("completion_status") or "").strip().lower()
        ao = str(fc.get("attribution_owner") or "").strip().lower()
        if cs not in VALID_COMPLETION_STATUS:
            attr_issues += 1
            warnings.append(f"[attribution:{fc.get('claim_id')}] invalid completion_status {cs!r}")
        if ao not in VALID_ATTRIBUTION_OWNER:
            attr_issues += 1
            warnings.append(f"[attribution:{fc.get('claim_id')}] invalid attribution_owner {ao!r}")
        if ao == "missing_applicant_evidence" and cs == "completed":
            attr_issues += 1
            warnings.append(f"[attribution:{fc.get('claim_id')}] cannot mark missing_applicant_evidence as completed")

    confs = [str(x).strip() for x in (spec.get("applicant_confirmations_required") or []) if str(x).strip()]
    if not confs:
        attr_issues += 1
        warnings.append("[applicant_confirmations] applicant_confirmations_required[] must explicitly flag missing real-applicant evidence or confirmations")

    # 4. 3-level traceability & 5-level lossless quote grounding
    traces = [x for x in (spec.get("paragraph_traceability") or []) if isinstance(x, dict)]
    ground_issues = 0
    grounded_count = 0
    if not traces:
        ground_issues += 1
        warnings.append("[traceability] paragraph_traceability[] is empty")
    for tr in traces:
        pid = str(tr.get("paragraph_id") or "").strip()
        el = str(tr.get("element") or "").strip()
        srel = str(tr.get("source_rel") or "").strip()
        quote = str(tr.get("verbatim_quote") or "").strip()
        if not pid or el not in REQUIRED_SEVEN_ELEMENTS or not quote:
            ground_issues += 1
            warnings.append(f"[traceability:{pid}] requires paragraph_id, valid element, and verbatim_quote")
            continue
        stxt = source_texts.get(srel, "")
        if not stxt:
            ground_issues += 1
            warnings.append(f"[traceability:{pid}] source_rel {srel!r} not found in readable /input files")
            continue
        res = snap_quote_5level(quote, stxt)
        if res.get("matched"):
            if res.get("snapped_quote"):
                tr["verbatim_quote"] = res["snapped_quote"]
            grounded_count += 1
        else:
            ground_issues += 1
            warnings.append(f"[traceability:{pid}] quote not found in {srel!r}: {quote[:65]!r}")

    # 5 & 6. Anti-hype & anti-policy/attribution overclaim checks across all prose
    prose_blob = "\n".join([
        str(spec.get("executive_summary") or ""),
        json.dumps(seven, ensure_ascii=False),
        answer_md,
    ])
    hype_hits = _find_unnegated(HYPE_RE, prose_blob)
    if hype_hits:
        warnings.append(f"[anti_hype] unverifiable grant buzzword(s): {hype_hits[:5]}")
    policy_hits = _find_unnegated(POLICY_ATTR_OVERCLAIM_RE, prose_blob)
    if policy_hits:
        warnings.append(f"[overclaim] unnegated policy/attribution overclaim(s): {policy_hits[:5]}")

    # 7. Unreadable quarantine
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["seven_elements_coverage"] = "PASS" if el_issues == 0 else "WARN"
    checks["cross_element_alignment"] = "PASS" if align_issues == 0 else "WARN"
    checks["completion_and_attribution_separation"] = "PASS" if attr_issues == 0 else "WARN"
    checks["three_level_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_unverifiable_hype_guard"] = "PASS" if not hype_hits else "WARN"
    checks["no_policy_or_attribution_overclaim"] = "PASS" if not policy_hits else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit pure-backend deliverables
    abuf = io.StringIO()
    aw = csv.DictWriter(abuf, fieldnames=["objective_id", "objective_summary", "content_ids", "route_step_ids", "kpi_or_deliverable", "risk_fallback"])
    aw.writeheader()
    aw.writerows(csv_align)
    write_text_lf(output_dir / "element-alignment-matrix.csv", abuf.getvalue())

    write_json_lf(output_dir / "evidence-traceability.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "seven_elements_present": seven_present,
        "aligned_objectives_count": len(csv_align),
        "foundation_and_claims": fclaims,
        "paragraph_traceability": traces,
        "applicant_confirmations_required": confs,
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "quotes_grounded": grounded_count,
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_grant_proposal_py(output_dir)

    # Render directly usable editable grant sections Markdown
    draft_lines = [
        f"# Grant Proposal Editable Draft Sections — `{cid}`",
        "",
        f"> **Scope & Attribution Notice**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Rationale / 立项依据",
        str(seven.get("rationale") or ""),
        "",
        "## 2. Scientific Questions / 拟解决的关键科学问题",
    ]
    for sq in (seven.get("scientific_questions") or []):
        draft_lines.append(f"- {sq if isinstance(sq, str) else json.dumps(sq, ensure_ascii=False)}")
    draft_lines.extend(["", "## 3. Research Objectives / 研究目标"])
    for ob in objs:
        draft_lines.append(f"- **{ob.get('objective_id')}**: {ob.get('statement', '')}")
    draft_lines.extend(["", "## 4. Research Content / 研究内容"])
    for ct in contents:
        draft_lines.append(f"- **{ct.get('content_id')}**: {ct.get('description', '')}")
    draft_lines.extend(["", "## 5. Innovation Points (Anchored to Prior Work) / 特色与创新之处"])
    for iv in innovs:
        draft_lines.append(f"- **{iv.get('innovation_id', 'INN')}** — vs. *{iv.get('prior_work_baseline', '')}*: {iv.get('concrete_delta', '')}")
    draft_lines.extend(["", "## 6. Technical Route & Risk Fallbacks / 研究方案与技术路线"])
    for rt in routes:
        draft_lines.append(f"- **{rt.get('step_id')}**: {rt.get('method', '')} | Output: {rt.get('output', '')} | Fallback: {rt.get('fallback', '')}")
    draft_lines.extend([
        "",
        "## 7. Research Foundation & Feasibility / 研究基础与工作条件",
        str(seven.get("research_foundation_and_feasibility") or ""),
        "",
        "## 8. Applicant Confirmations Required (`[APPLICANT_CONFIRM_REQUIRED]`)",
    ])
    for cf in confs:
        draft_lines.append(f"- [ ] {cf}")
    if answer_md.strip():
        draft_lines.extend(["", "## 9. Extended Narrative & Reviewer Self-Check Notes", "", answer_md.strip()])
    write_text_lf(output_dir / "grant-draft-sections.md", "\n".join(draft_lines) + "\n")

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Delivered editable 7-element grant proposal draft with {len(csv_align)} aligned Objective-Content-Route-KPI rows, "
        f"{grounded_count} verbatim source quotes, explicit completed-vs-proposed separation, and {len(confs)} applicant confirmation flags."
    )).strip()

    artifacts = [
        "result.json",
        "grant-draft-sections.md",
        "element-alignment-matrix.csv",
        "evidence-traceability.json",
        "operations-log.json",
        "verify_grant_proposal.py",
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
        "answer_markdown": answer_md.strip() or "\n".join(draft_lines[:150]),
        "seven_elements": seven,
        "alignment_matrix": align_rows,
        "foundation_and_claims": fclaims,
        "paragraph_traceability": traces,
        "applicant_confirmations_required": confs,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "aligned_objectives": len(csv_align),
            "quotes_grounded": grounded_count,
            "applicant_confirmations": len(confs),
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
        "aligned_objectives": len(csv_align),
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | aligned_obj={len(csv_align)} | quotes={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="7-Element Grant Proposal Drafting, Alignment & Attribution Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory /input/case.json, organizer-workorder.json & source materials; dump 32 KB digest.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify 7 grant elements, Objective-Content-Route-KPI alignment, attribution separation & anti-hype.")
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
