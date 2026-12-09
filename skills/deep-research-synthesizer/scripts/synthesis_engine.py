#!/usr/bin/env python3
"""Deep Research & Evidence Synthesis Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (optional silent PyMuPDF/python-docx) for
structured multi-step deep research and literature evidence synthesis:
  1. `init`: Indexes all actual `/input/` sources into paragraph units with SHA-256
     provenance, extracts source metadata & search/protocol cues, writes `case-brief.md`,
     `synthesis-spec.starter.json`, and an honest non-overwriting early partial checkpoint.
  2. `build`: Enforces 10 deterministic guardrails across all 6 required pillars:
     (1) Acyclic sub-question DAG decomposition (Kahn topological validation),
     (2) Explicit search/screening protocol with stopping & dedup rules,
     (3) Replayable multi-step tool/action trace log,
     (4) 100% sub-question coverage in evidence-linked conclusions,
     (5) 5-level lossless quote grounding (`snap_quote_5level`),
     (6) Evidence strength enum & non-empty provenance guard,
     (7) Dual-anchor conflict side-by-side preservation (blocks vague hand-waving),
     (8) Exclusion-backed research gaps,
     (9) Bounded-scope overclaim guard (no global completeness/novelty/completed experiments),
     (10) Strict harness `output_contract` compliance & checkpoint cleanup.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import collections
import csv
import io
import json
import pathlib
import re
import xml.etree.ElementTree as ET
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
    try_import_optional,
    try_import_pymupdf,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "2.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
ALLOWED_STRENGTHS = ("high", "moderate", "low", "insufficient")
ALLOWED_STEP_STATUSES = ("succeeded", "retried_succeeded", "partial", "failed", "skipped")
GLOBAL_OVERCLAIM_RE = re.compile(
    r"(\b(?:globally\s+complete|exhaustive\s+world\s+literature|first\s+ever\s+globally|no\s+study\s+anywhere\s+in\s+the\s+world|proves?\s+global\s+novelty|completed\s+(?:wet-?lab|physical|clinical)\s+experiments?)\b|全球首次|全球尚无任何研究|已穷尽全部全球文献|已完成全部实验验证)",
    re.I,
)
NEG_PREFIX_RE = re.compile(r"(\b(?:neither|nor|not|no|never|without|cannot|do\s+not|does\s+not)\b|不宣称|并未|未完成|并非|绝不)", re.I)


def _has_unnegated_overclaim(text: str) -> bool:
    for m in GLOBAL_OVERCLAIM_RE.finditer(text):
        prefix = text[max(0, m.start() - 50):m.start()]
        if not NEG_PREFIX_RE.search(prefix):
            return True
    return False


def _safe_rel(path: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return path.name


def _write_csv_lf(path: pathlib.Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else str(r.get(k)).replace("\n", " ")) for k in fieldnames})
    write_text_lf(path, buf.getvalue())


def _split_paragraphs(text: str, source_id: str, page: int | None = None) -> list[dict[str, Any]]:
    paras: list[dict[str, Any]] = []
    cur_sec = "Body"
    for idx, blk in enumerate(re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")), start=1):
        b = blk.strip()
        if not b:
            continue
        hm = re.match(r"^#{1,6}\s+(.+)$", b.splitlines()[0].strip())
        if hm:
            cur_sec = hm.group(1).strip()[:85]
        pid = f"{source_id}:p{page}:P{idx:03d}" if page is not None else f"{source_id}:P{idx:03d}"
        paras.append({"paragraph_id": pid, "source_id": source_id, "section": cur_sec, "page": page, "text": b[:4000]})
    return paras


def _extract_paragraphs(path: pathlib.Path, rel_id: str, alerts: list[str]) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        rows = list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8-sig", errors="replace")), delimiter=delim))
        return [
            {
                "paragraph_id": f"{rel_id}:R{ri:03d}",
                "source_id": rel_id,
                "section": f"Table ({path.name})",
                "page": None,
                "text": "; ".join(f"{k}={v}" for k, v in row.items() if v)[:4000],
            }
            for ri, row in enumerate(rows, start=1)
        ]
    if ext == ".pdf":
        fitz_mod = try_import_pymupdf()
        if fitz_mod is None:
            alerts.append(f"PDF {rel_id}: PyMuPDF unavailable.")
            return []
        paras: list[dict[str, Any]] = []
        try:
            doc = fitz_mod.open(str(path))
            try:
                for pno in range(len(doc)):
                    txt = doc[pno].get_text("text") or ""
                    if txt.strip():
                        paras.extend(_split_paragraphs(txt, rel_id, page=pno + 1))
            finally:
                doc.close()
        except Exception as exc:
            alerts.append(f"PDF {rel_id}: parse error ({exc}).")
        if not paras:
            alerts.append(f"PDF {rel_id}: 0 text-layer pages extracted (possible scan).")
        return paras
    if ext == ".docx":
        docx_mod = try_import_optional("docx")
        if docx_mod is None:
            alerts.append(f"DOCX {rel_id}: python-docx unavailable.")
            return []
        try:
            d = docx_mod.Document(str(path))
            return _split_paragraphs("\n\n".join(p.text.strip() for p in d.paragraphs if p.text.strip()), rel_id)
        except Exception as exc:
            alerts.append(f"DOCX {rel_id}: parse error ({exc}).")
            return []
    if ext in (".xml", ".html", ".htm"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        try:
            root = ET.fromstring(raw)
            blks = [" ".join(t.strip() for t in el.itertext() if t.strip()) for el in root.iter() if el.tag.split("}")[-1].lower() in ("title", "article-title", "abstract", "p", "caption", "tr")]
            txt = "\n\n".join(b for b in blks if len(b) >= 8) or re.sub(r"<[^>]+>", " ", raw)
        except Exception:
            txt = re.sub(r"<[^>]+>", " ", raw)
        return _split_paragraphs(txt, rel_id)
    if ext in (".md", ".txt", ".rst", ".tex", ".json", ".jsonl", ".bib"):
        return _split_paragraphs(path.read_text(encoding="utf-8-sig", errors="replace"), rel_id)
    return []


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = pathlib.Path(args.case) if args.case else (input_dir / "case.json")
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    case_id = str(case_obj.get("case_id") or "UNKNOWN_CASE")

    inventory: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    alerts: list[str] = []

    files = sorted(p for p in input_dir.rglob("*") if p.is_file() and len(p.relative_to(input_dir).parts) <= 4) if input_dir.is_dir() else []
    for p in files:
        rel = _safe_rel(p, input_dir)
        is_meta = p.name.lower() in SKIP_META
        role = "metadata" if is_meta else "source_material"
        ps = [] if is_meta else _extract_paragraphs(p, rel, alerts)
        paragraphs.extend(ps)
        inventory.append({
            "file": rel,
            "role": role,
            "ext": p.suffix.lower(),
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
            "paragraphs": len(ps),
        })

    write_json_lf(work_dir / "material-index.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": case_id,
        "inventory": inventory,
        "paragraphs": paragraphs,
        "runtime_alerts": alerts,
    })

    src_files = [x["file"] for x in inventory if x["role"] == "source_material"]
    starter_spec = {
        "case_id": case_id,
        "status": "answered",
        "executive_summary": "TODO: bounded multi-source synthesis answering each decomposed sub-question with paragraph-level provenance, explicit conflicts, and grounded gaps.",
        "research_question": "TODO: exact primary research question from case.json/task.md",
        "sub_questions": [
            {
                "sub_question_id": "SQ1",
                "question": "TODO: foundational sub-question",
                "target": "TODO",
                "mechanism_or_method": "TODO",
                "comparator": "TODO",
                "time_scope": "TODO",
                "evidence_requirement": "TODO",
                "depends_on": [],
            },
            {
                "sub_question_id": "SQ2",
                "question": "TODO: comparative/mechanistic sub-question depending on SQ1",
                "target": "TODO",
                "mechanism_or_method": "TODO",
                "comparator": "TODO",
                "time_scope": "TODO",
                "evidence_requirement": "TODO",
                "depends_on": ["SQ1"],
            },
        ],
        "search_protocol": {
            "corpus_scope": f"Bounded synthesis across {len(src_files)} supplied source file(s); neither global completeness/novelty nor completed experiments are claimed.",
            "execution_plan": [
                {"stage": 1, "mode": "parallel", "sub_question_ids": ["SQ1"], "sources_targeted": src_files},
                {"stage": 2, "mode": "sequential", "sub_question_ids": ["SQ2"], "sources_targeted": src_files},
            ],
            "inclusion_criteria": ["TODO"],
            "exclusion_criteria": ["TODO"],
            "dedup_rule": "Deduplicate by source_id + paragraph_id before evidence extraction to avoid double counting.",
            "stopping_rule": "Stop once every sub-question is mapped across all supplied corpus sources and residual gaps/conflicts are documented.",
        },
        "step_trace": [
            {
                "step_id": "S01",
                "sub_question_id": "ALL",
                "action_or_tool": "synthesis_engine.py init",
                "inputs": f"{len(src_files)} source files under /input/",
                "outputs": f"{len(paragraphs)} indexed paragraphs in material-index.json",
                "status": "succeeded",
                "retry_or_fallback": "none",
            }
        ],
        "synthesis_conclusions": [
            {
                "conclusion_id": "K01",
                "sub_question_id": "SQ1",
                "statement": "TODO: evidence-backed conclusion answering SQ1",
                "evidence_strength": "moderate",
                "applicability_scope": "TODO: bounded scope",
                "evidence": [
                    {
                        "source_id": src_files[0] if src_files else "",
                        "paragraph_id": paragraphs[0]["paragraph_id"] if paragraphs else "",
                        "location": "",
                        "quote": "",
                    }
                ],
            }
        ],
        "conflicts": [],
        "research_gaps": [
            {
                "gap_id": "G01",
                "related_sub_question_id": "SQ2",
                "description": "TODO: concrete unresolved gap within bounded corpus",
                "exclusion_or_scope_evidence": "TODO: explicit scope/search evidence distinguishing gap from search omission",
                "source_id": src_files[0] if src_files else "",
                "location": "",
                "quote": "",
            }
        ],
        "uncertainties": {
            "corpus_bounds": ["Bounded to supplied input sources; neither global completeness/novelty nor completed experiments are claimed."],
            "conflicting_evidence": [],
            "human_confirmation_needed": [],
            "runtime_blocked": list(alerts),
        },
        "change_log": [
            {"step": "init", "detail": f"Indexed {len(src_files)} source file(s) into {len(paragraphs)} paragraphs."}
        ],
    }
    write_json_lf(work_dir / "synthesis-spec.starter.json", starter_spec)

    brief = [
        f"# Deep Research & Evidence Synthesis Brief — `{case_id}`",
        "",
        f"- **Source Files**: `{len(src_files)}` | **Indexed Paragraphs**: `{len(paragraphs)}` | **Alerts**: `{len(alerts)}`",
        "",
        "## Source Inventory",
    ]
    for it in inventory:
        brief.append(f"- `{it['file']}` (`{it['role']}`, {it['bytes']} B, {it['paragraphs']} paragraphs, sha256=`{it['sha256'][:12]}`)")
    brief.extend(["", "## Indexed Paragraph Previews (First 30)", ""])
    for p in paragraphs[:30]:
        brief.append(f"- `{p['paragraph_id']}` ({p['section']}): {p['text'][:220].replace(chr(10), ' ')}")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    # Dump full un-truncated case.json contract + all 9-10 actual sources into corpus-digest.md (up to 36 KB)
    dig = [
        f"# Full Case Contract & Multi-Source Corpus Digest — `{case_id}`",
        "",
        "## Exact `/input/case.json` Contract & Research Questions",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
        "## Complete Source Paragraphs",
        "",
    ]
    used_c = 0
    for para in paragraphs:
        pg = f" | p.{para['page']}" if para.get("page") else ""
        ch = f"### `{para['paragraph_id']}` ({para['section']}{pg})\n{para['text']}\n\n"
        if used_c + len(ch) > 32000:
            dig.append("*(Digest capped at 32 KB; inspect remaining files directly under /input/.)*")
            break
        dig.append(ch)
        used_c += len(ch)
    write_text_lf(work_dir / "corpus-digest.md", "".join(dig))

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    ckpt = adapt_result_to_contract({
        "case_id": case_id,
        "status": map_status_to_enum("partial", status_enum),
        "summary": f"Early init checkpoint: indexed {len(src_files)} source file(s) into {len(paragraphs)} paragraphs; synthesis pending.",
        "sources": [{"source_id": it["file"], "sha256": it["sha256"]} for it in inventory if it["role"] == "source_material"],
        "uncertainties": starter_spec["uncertainties"],
        "artifacts": ["result.json"],
        "change_log": starter_spec["change_log"],
        "result": {"answer_markdown": "Early partial checkpoint from init.", "artifacts": ["result.json"]},
    }, case_obj)
    ckpt_written = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)

    print(f"=== deep-research-synthesizer init (v{ENGINE_VERSION}) ===")
    print(f"case_id={case_id} | sources={len(src_files)} | paragraphs={len(paragraphs)} | alerts={len(alerts)} | ckpt={ckpt_written}")
    return 0


def _validate_dag(sub_questions: list[dict[str, Any]]) -> tuple[bool, list[str], list[str]]:
    """Kahn topological sort returning (acyclic_ok, topo_order, issues)."""
    ids = [str(sq.get("sub_question_id") or "").strip() for sq in sub_questions]
    id_set = set(ids)
    issues: list[str] = []
    if len(ids) != len(id_set):
        issues.append("duplicate sub_question_id detected")
    adj: dict[str, list[str]] = {sid: [] for sid in ids}
    indeg: dict[str, int] = {sid: 0 for sid in ids}
    for sq in sub_questions:
        sid = str(sq.get("sub_question_id") or "").strip()
        for dep in (sq.get("depends_on") or []):
            d = str(dep).strip()
            if d not in id_set:
                issues.append(f"{sid} depends on unknown sub_question_id {d!r}")
            else:
                adj[d].append(sid)
                indeg[sid] += 1
    q = collections.deque(sid for sid in ids if indeg[sid] == 0)
    order: list[str] = []
    while q:
        u = q.popleft()
        order.append(u)
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    if len(order) != len(id_set):
        issues.append("cycle detected in sub_questions depends_on DAG")
    return (not issues and bool(ids)), order, issues


def _ground_quote(quote: str, paragraphs: list[dict[str, Any]], source_id: str = "", paragraph_id: str = "") -> dict[str, Any]:
    q = (quote or "").strip()
    if not q or not paragraphs:
        return {"matched": False, "level": None, "snapped_quote": q, "matched_pid": ""}
    by_pid = {p["paragraph_id"]: p for p in paragraphs}
    if paragraph_id and paragraph_id in by_pid:
        r = snap_quote_5level(q, by_pid[paragraph_id]["text"])
        if r["matched"]:
            return {"matched": True, "level": r["level"], "snapped_quote": r["snapped_quote"] or q, "matched_pid": paragraph_id}
    prior = [p for p in paragraphs if source_id and (p["source_id"] == source_id or pathlib.Path(p["source_id"]).name == pathlib.Path(source_id).name)]
    for pool in (prior, paragraphs):
        for p in pool:
            r = snap_quote_5level(q, p["text"])
            if r["matched"]:
                return {"matched": True, "level": r["level"], "snapped_quote": r["snapped_quote"] or q, "matched_pid": p["paragraph_id"]}
    return {"matched": False, "level": None, "snapped_quote": q, "matched_pid": ""}


def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    input_dir = pathlib.Path(args.input).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    case_path = pathlib.Path(args.case) if args.case else (input_dir / "case.json")
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    index_path = pathlib.Path(args.index) if args.index else (work_dir / "material-index.json")
    m_index = read_json_strict(index_path) if index_path.is_file() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).is_file()) else ""

    paragraphs = list(m_index.get("paragraphs") or [])
    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, str] = {}
    quotes_total, quotes_matched = 0, 0

    # 1. Sub-question DAG validation
    sub_qs = list(spec.get("sub_questions") or [])
    dag_ok, topo_order, dag_issues = _validate_dag(sub_qs)
    for di in dag_issues:
        warnings.append(f"[dag] {di}")
    checks["subquestion_dag_valid"] = "PASS" if dag_ok else "WARN"
    sq_ids = {str(sq.get("sub_question_id") or "").strip() for sq in sub_qs if sq.get("sub_question_id")}

    # 2. Search protocol completeness
    proto = spec.get("search_protocol") if isinstance(spec.get("search_protocol"), dict) else {}
    proto_ok = bool(proto.get("execution_plan") and proto.get("stopping_rule") and proto.get("dedup_rule"))
    if not proto_ok:
        warnings.append("[protocol] search_protocol must include execution_plan, stopping_rule, and dedup_rule.")
    checks["search_protocol_complete"] = "PASS" if proto_ok else "WARN"

    # 3. Replayable step trace log
    step_trace = list(spec.get("step_trace") or [])
    trace_ok = bool(step_trace)
    for st in step_trace:
        s_val = str(st.get("status") or "").lower()
        if s_val not in ALLOWED_STEP_STATUSES:
            trace_ok = False
            warnings.append(f"[trace:{st.get('step_id')}] invalid status {s_val!r}.")
    if not step_trace:
        warnings.append("[trace] step_trace[] is empty; record replayable step provenance.")
    checks["replayable_step_trace"] = "PASS" if trace_ok else "WARN"

    # 4 & 5 & 6. Synthesis conclusions, sub-question coverage, strength enum & 5-level quote grounding
    conclusions = list(spec.get("synthesis_conclusions") or [])
    covered_sqs: set[str] = set()
    strength_ok = bool(conclusions)
    ev_matrix_rows: list[dict[str, Any]] = []
    norm_conclusions: list[dict[str, Any]] = []

    for ci, kc in enumerate(conclusions, start=1):
        kid = str(kc.get("conclusion_id") or f"K{ci:02d}")
        sq_ref = str(kc.get("sub_question_id") or "").strip()
        if sq_ref:
            covered_sqs.add(sq_ref)
        stren = str(kc.get("evidence_strength") or "").strip().lower()
        if stren not in ALLOWED_STRENGTHS:
            strength_ok = False
            warnings.append(f"[{kid}] invalid evidence_strength {stren!r}; allowed: {ALLOWED_STRENGTHS}.")
        evs = list(kc.get("evidence") or [])
        if stren != "insufficient" and not any(str(e.get("quote") or "").strip() for e in evs if isinstance(e, dict)):
            strength_ok = False
            warnings.append(f"[{kid}] evidence_strength={stren!r} has 0 verbatim evidence quotes.")
        norm_evs = []
        for ei, ev in enumerate(evs, start=1):
            if not isinstance(ev, dict):
                continue
            qt = str(ev.get("quote") or "").strip()
            sid = str(ev.get("source_id") or "").strip()
            pid = str(ev.get("paragraph_id") or "").strip()
            loc = str(ev.get("location") or "").strip()
            g = _ground_quote(qt, paragraphs, sid, pid) if qt else {"matched": False, "level": None, "snapped_quote": "", "matched_pid": ""}
            if qt:
                quotes_total += 1
                if g["matched"]:
                    quotes_matched += 1
                elif paragraphs:
                    warnings.append(f"[{kid}] evidence #{ei} quote ungrounded: {qt[:55]!r}")
            ne = {
                "source_id": sid,
                "paragraph_id": g["matched_pid"] or pid,
                "location": loc,
                "quote": g["snapped_quote"] if g["matched"] else qt,
                "quote_verified": g["matched"],
                "match_level": g["level"] or "",
            }
            norm_evs.append(ne)
            ev_matrix_rows.append({
                "conclusion_id": kid,
                "sub_question_id": sq_ref,
                "evidence_strength": stren,
                "statement": kc.get("statement", ""),
                "source_id": ne["source_id"],
                "location": ne["location"],
                "paragraph_id": ne["paragraph_id"],
                "quote": ne["quote"],
                "quote_verified": ne["quote_verified"],
                "applicability_scope": kc.get("applicability_scope", ""),
            })
        norm_conclusions.append({**kc, "conclusion_id": kid, "evidence_strength": stren, "evidence": norm_evs})

    uncovered_sqs = sorted(sq_ids - covered_sqs)
    if uncovered_sqs:
        warnings.append(f"[coverage] sub_question(s) without synthesis conclusion: {uncovered_sqs}")
    checks["subquestion_coverage_100pct"] = "PASS" if (sq_ids and not uncovered_sqs) else "WARN"
    checks["evidence_strength_and_anchors"] = "PASS" if strength_ok else "WARN"

    # 7. Dual-anchor conflicts check
    conflicts = list(spec.get("conflicts") or [])
    conflict_ok = True
    for fi, cf in enumerate(conflicts, start=1):
        for side_k in ("side_a", "side_b"):
            sd = cf.get(side_k) if isinstance(cf.get(side_k), dict) else {}
            qt = str(sd.get("quote") or "").strip()
            loc = str(sd.get("location") or "").strip()
            if not qt or not loc:
                conflict_ok = False
                warnings.append(f"[conflict #{fi}] {side_k} missing location or verbatim quote.")
            else:
                quotes_total += 1
                g = _ground_quote(qt, paragraphs, str(sd.get("source_id") or ""), str(sd.get("paragraph_id") or ""))
                if g["matched"]:
                    quotes_matched += 1
                elif paragraphs:
                    warnings.append(f"[conflict #{fi}] {side_k} quote ungrounded: {qt[:50]!r}")
        if not str(cf.get("divergence_reason") or "").strip():
            conflict_ok = False
            warnings.append(f"[conflict #{fi}] missing divergence_reason.")
    checks["conflict_dual_anchors"] = "PASS" if conflict_ok else "WARN"

    # 8. Grounded research gaps
    gaps = list(spec.get("research_gaps") or [])
    gap_ok = bool(gaps)
    for gi, gp in enumerate(gaps, start=1):
        excl = str(gp.get("exclusion_or_scope_evidence") or "").strip()
        if not excl or excl.startswith("TODO"):
            gap_ok = False
            warnings.append(f"[gap:{gp.get('gap_id', gi)}] missing exclusion_or_scope_evidence.")
        qt = str(gp.get("quote") or "").strip()
        if qt:
            quotes_total += 1
            g = _ground_quote(qt, paragraphs, str(gp.get("source_id") or ""))
            if g["matched"]:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[gap:{gp.get('gap_id', gi)}] quote ungrounded: {qt[:50]!r}")
    checks["grounded_research_gaps"] = "PASS" if gap_ok else "WARN"

    # 9. Bounded-scope overclaim guard & quote grounding summary
    prose_blob = " ".join([
        str(spec.get("executive_summary") or ""),
        str(proto.get("corpus_scope") or ""),
        " ".join(str(g.get("description") or "") for g in gaps),
        answer_md,
    ])
    overclaim = _has_unnegated_overclaim(prose_blob)
    if overclaim:
        warnings.append("[scope] text overclaims global completeness/novelty or completed experiments beyond supplied corpus.")
    checks["bounded_scope_no_overclaim"] = "PASS" if not overclaim else "WARN"
    checks["quote_grounding_5level"] = "PASS" if (not paragraphs or quotes_matched == quotes_total) else "WARN"

    # Write CSV & Markdown artifacts
    _write_csv_lf(output_dir / "evidence-matrix.csv", [
        "conclusion_id", "sub_question_id", "evidence_strength", "statement",
        "source_id", "location", "paragraph_id", "quote", "quote_verified", "applicability_scope",
    ], ev_matrix_rows)
    _write_csv_lf(output_dir / "step-trace.csv", [
        "step_id", "sub_question_id", "action_or_tool", "inputs", "outputs", "status", "retry_or_fallback",
    ], step_trace)
    _write_csv_lf(output_dir / "subquestions-dag.csv", [
        "sub_question_id", "question", "target", "mechanism_or_method", "comparator", "time_scope", "evidence_requirement", "depends_on",
    ], [{**sq, "depends_on": "; ".join(str(d) for d in (sq.get("depends_on") or []))} for sq in sub_qs])

    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or "Completed bounded deep research synthesis.").strip()
    rep = [
        f"# Deep Research & Literature Evidence Synthesis Report — `{cid_str}`",
        "",
        f"- **Sub-questions (DAG order)**: `{topo_order}` | **Conclusions**: `{len(norm_conclusions)}` | **Conflicts**: `{len(conflicts)}` | **Gaps**: `{len(gaps)}` | **Grounded Quotes**: `{quotes_matched}/{quotes_total}`",
        "",
        "## 1. Executive Summary & Bounded Scope",
        "",
        exec_sum,
        "",
        f"- **Research Question**: {spec.get('research_question', '')}",
        f"- **Corpus Scope**: {proto.get('corpus_scope', '')}",
        f"- **Stopping Rule**: {proto.get('stopping_rule', '')}",
        "",
        "## 2. Sub-Question Decomposition Tree (DAG)",
        "",
    ]
    for sq in sub_qs:
        rep.append(f"- **`{sq.get('sub_question_id')}`** (depends_on=`{sq.get('depends_on', [])}`): {sq.get('question')} | Target: {sq.get('target')} | Evidence req: {sq.get('evidence_requirement')}")
    rep.extend(["", "## 3. Evidence-Anchored Synthesis Conclusions", ""])
    for kc in norm_conclusions:
        rep.append(f"### `{kc['conclusion_id']}` (answers `{kc.get('sub_question_id')}`, strength=`{kc['evidence_strength']}`)")
        rep.append(f"- **Conclusion**: {kc.get('statement')}")
        rep.append(f"- **Scope**: {kc.get('applicability_scope', '')}")
        for ev in kc["evidence"]:
            if ev.get("quote"):
                rep.append(f"  - `{ev['source_id']}` | `{ev['location']}` (`{ev['paragraph_id']}`, verified=`{ev['quote_verified']}`): \"{ev['quote']}\"")
        rep.append("")
    rep.extend(["## 4. Conflicting Evidence (Side-by-Side)", ""])
    if conflicts:
        for fi, cf in enumerate(conflicts, start=1):
            sa, sb = cf.get("side_a") or {}, cf.get("side_b") or {}
            rep.extend([
                f"- **Conflict {fi}**: {cf.get('summary', '')} | Why divergent: {cf.get('divergence_reason', '')}",
                f"  - Side A (`{sa.get('source_id', '')}` {sa.get('location', '')}): \"{sa.get('quote', '')}\"",
                f"  - Side B (`{sb.get('source_id', '')}` {sb.get('location', '')}): \"{sb.get('quote', '')}\"",
            ])
    else:
        rep.append("- No direct cross-source conflicts detected.")
    rep.extend(["", "## 5. Grounded Research Gaps", ""])
    for gp in gaps:
        rep.append(f"- **`{gp.get('gap_id')}`** (SQ=`{gp.get('related_sub_question_id', '')}`): {gp.get('description')} | Scope/Exclusion evidence: {gp.get('exclusion_or_scope_evidence')}")
    if answer_md.strip():
        rep.extend(["", "## Additional Notes", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "synthesis-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "synthesis-report.md",
        "evidence-matrix.csv",
        "subquestions-dag.csv",
        "step-trace.csv",
        "validation.json",
    ]
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)
    sources_list = [{"source_id": it["file"], "sha256": it["sha256"], "bytes": it["bytes"]} for it in (m_index.get("inventory") or []) if it.get("role") == "source_material"]
    uncertainties = spec.get("uncertainties") or {"corpus_bounds": ["Bounded to supplied sources."], "runtime_blocked": list(m_index.get("runtime_alerts") or [])}

    scorecard = {
        "sub_questions_total": len(sub_qs),
        "sub_questions_covered": f"{len(sq_ids & covered_sqs)}/{len(sq_ids)}",
        "conclusions_total": len(norm_conclusions),
        "conflicts_dual_anchored": len(conflicts),
        "research_gaps_grounded": len(gaps),
        "replay_trace_steps": len(step_trace),
        "quotes_grounded": f"{quotes_matched}/{quotes_total}",
        "warnings_count": len(warnings),
    }

    raw_result = {
        "case_id": cid_str,
        "status": mapped_status,
        "summary": exec_sum,
        "research_question": spec.get("research_question", ""),
        "sub_questions": sub_qs,
        "search_protocol": proto,
        "step_trace": step_trace,
        "synthesis_conclusions": norm_conclusions,
        "evidence_matrix": ev_matrix_rows,
        "conflicts": conflicts,
        "research_gaps": gaps,
        "quality_scorecard": scorecard,
        "sources": sources_list,
        "uncertainties": uncertainties,
        "uncertainty": uncertainties,
        "artifacts": artifacts,
        "change_log": list(spec.get("change_log") or []),
        "result": {
            "answer_markdown": (answer_md.strip() or exec_sum),
            "quality_scorecard": scorecard,
            "sub_questions": sub_qs,
            "synthesis_conclusions": norm_conclusions,
            "conflicts": conflicts,
            "research_gaps": gaps,
            "artifacts": artifacts,
            "change_log": list(spec.get("change_log") or []),
        },
    }
    if isinstance(spec.get("contract_fields"), dict):
        for ck, cv in spec["contract_fields"].items():
            if ck not in ("case_id", "status"):
                raw_result[ck] = cv
    adapted = adapt_result_to_contract(raw_result, case_obj)
    clear_checkpoint_marker(work_dir)
    result_path = output_dir / "result.json"
    write_json_lf(result_path, adapted)

    hc = validate_harness_contract(result_path, case_path if case_path.is_file() else None, work_dir, harness_contract=True)
    checks["harness_contract"] = "PASS" if hc["valid"] else "FAIL"
    errors.extend(hc["errors"])
    warnings.extend(hc["warnings"])

    val_obj = {
        "engine_version": ENGINE_VERSION,
        "case_id": adapted.get("case_id"),
        "status": adapted.get("status"),
        "valid": len(errors) == 0,
        "checks": checks,
        "metrics": {
            "sub_questions": len(sub_qs),
            "conclusions": len(norm_conclusions),
            "conflicts": len(conflicts),
            "research_gaps": len(gaps),
            "trace_steps": len(step_trace),
            "quotes_grounded": f"{quotes_matched}/{quotes_total}",
        },
        "errors": errors,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val_obj)

    print(f"=== deep-research-synthesizer build (v{ENGINE_VERSION}) ===")
    print(f"case_id={adapted.get('case_id')} | status={adapted.get('status')} | valid={val_obj['valid']} | sqs={len(sub_qs)} | conclusions={len(norm_conclusions)} | quotes={quotes_matched}/{quotes_total}")
    print(f"errors={len(errors)} | warnings={len(warnings)}")
    for e in errors[:6]:
        print(f"  [ERR] {e}")
    for w in warnings[:10]:
        print(f"  [WARN] {w}")
    return 1 if (args.strict and (errors or warnings)) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="synthesis_engine.py", description="Deterministic deep research decomposition, protocol, trace & evidence synthesis engine.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("init", help="Index input sources into paragraphs, write case-brief.md, starter spec & partial checkpoint.")
    pi.add_argument("--case", default="")
    pi.add_argument("--input", required=True)
    pi.add_argument("--work", required=True)
    pi.add_argument("--output", required=True)
    pi.set_defaults(func=cmd_init)

    pb = sub.add_parser("build", help="Audit synthesis-spec.json across 10 deterministic guardrails and render deliverables.")
    pb.add_argument("--spec", required=True)
    pb.add_argument("--answer-file", default="")
    pb.add_argument("--case", default="")
    pb.add_argument("--input", required=True)
    pb.add_argument("--index", default="")
    pb.add_argument("--work", required=True)
    pb.add_argument("--output", required=True)
    pb.add_argument("--strict", action="store_true")
    pb.set_defaults(func=cmd_build)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
