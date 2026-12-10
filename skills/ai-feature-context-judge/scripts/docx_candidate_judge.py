#!/usr/bin/env python3
"""Contextual AI-Feature Editing Judgment Engine (v1.0.0) for ai-53cb5f80.

Zero-dependency Python 3.9+ stdlib core reading Word `.docx` paragraphs, tables,
native Word comments (`word/comments.xml` + comment ranges), `<w:highlight>` spans,
and `input.json`/`case.json` `candidate_groups[]`:
  1. `init`: Extracts every paragraph, table, highlighted span, native Word comment,
     and grouped candidate (`candidate_groups[]`), emitting `corpus-digest.md`,
     `candidates-inventory.json`, `judge-spec.starter.json`, and an honest `partial`
     checkpoint without altering source files.
  2. `build`: Enforces 8 deterministic contextual-judgment guardrails:
     (1) 100pct candidate-ID coverage (every listed candidate judged exactly once;
         grouped ordinals in `candidate_groups[]` produce ONE merged judgment),
     (2) Zero unauthorized scope expansion (no unlisted candidate IDs invented),
     (3) Strict binary verdict (`应修改` or `应保留` ONLY — no vague middle verdicts),
     (4) Non-empty observed feature description, contextual function, traceable evidence,
         and handling direction per candidate,
     (5) Zero text rewriting enforcement (blocks returning full rewritten manuscript prose
         when the task forbids rewriting),
     (6) Verbatim quote grounding (`snap_quote_5level`) against source `.docx`/text,
     (7) Unified outer fields (`case_id`, `result`, `evidence`, `status`, `uncertainties`)
         with per-candidate list preserved inside `result`,
     (8) Standalone `verify_context_judgment.py`, `judgments.csv`, `judgment-report.md`,
         `result.json`, and `validation.json`.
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
    read_json_strict,
    sha256_file,
    snap_quote_5level,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
VALID_VERDICTS = {"应修改", "应保留"}
CAND_ID_RE = re.compile(r"\b(?:C0[1-9]-\d+|E\d{2}|CAND[-_]?\d+)\b")


def _safe_rel(p: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return p.name


def _extract_docx_rich(path: pathlib.Path) -> tuple[dict[str, Any], str]:
    """Extract paragraphs, highlighted runs, tables, and native comments from `.docx`."""
    try:
        with zipfile.ZipFile(path, "r") as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                return {}, "docx_missing_document_xml"

            comments: dict[str, dict[str, str]] = {}
            if "word/comments.xml" in names:
                croot = ET.fromstring(zf.read("word/comments.xml"))
                for cel in croot.iter(f"{{{W_NS}}}comment"):
                    cid = cel.attrib.get(f"{{{W_NS}}}id", "")
                    author = cel.attrib.get(f"{{{W_NS}}}author", "")
                    ctext = "".join(t.text or "" for t in cel.iter(f"{{{W_NS}}}t")).strip()
                    comments[cid] = {"id": cid, "author": author, "text": ctext}

            droot = ET.fromstring(zf.read("word/document.xml"))
            paragraphs: list[dict[str, Any]] = []
            active_comments: set[str] = set()
            comment_anchors: dict[str, list[str]] = {}

            p_idx = 0
            for pel in droot.iter(f"{{{W_NS}}}p"):
                p_idx += 1
                parts: list[str] = []
                highlights: list[dict[str, str]] = []
                para_cids: list[str] = []
                for child in pel:
                    tag = child.tag
                    if tag == f"{{{W_NS}}}commentRangeStart":
                        cid = child.attrib.get(f"{{{W_NS}}}id", "")
                        if cid:
                            active_comments.add(cid)
                            if cid not in para_cids:
                                para_cids.append(cid)
                    elif tag == f"{{{W_NS}}}commentRangeEnd":
                        cid = child.attrib.get(f"{{{W_NS}}}id", "")
                        active_comments.discard(cid)
                    elif tag == f"{{{W_NS}}}r":
                        rtxt = "".join(t.text or "" for t in child.iter(f"{{{W_NS}}}t"))
                        if not rtxt:
                            continue
                        parts.append(rtxt)
                        for cid in active_comments:
                            comment_anchors.setdefault(cid, []).append(rtxt)
                            if cid not in para_cids:
                                para_cids.append(cid)
                        rpr = child.find(f"{{{W_NS}}}rPr")
                        if rpr is not None:
                            hl = rpr.find(f"{{{W_NS}}}highlight")
                            if hl is not None:
                                col = hl.attrib.get(f"{{{W_NS}}}val", "yellow")
                                highlights.append({"color": col, "text": rtxt})
                    else:
                        sub_txt = "".join(t.text or "" for t in child.iter(f"{{{W_NS}}}t"))
                        if sub_txt:
                            parts.append(sub_txt)

                full_line = "".join(parts).strip()
                if full_line:
                    paragraphs.append({
                        "para_idx": p_idx,
                        "text": full_line,
                        "highlights": highlights,
                        "comment_ids": para_cids,
                    })

            tables: list[list[list[str]]] = []
            for tbl in droot.iter(f"{{{W_NS}}}tbl"):
                t_rows: list[list[str]] = []
                for tr in tbl.findall(f"{{{W_NS}}}tr"):
                    cells = ["".join(t.text or "" for t in tc.iter(f"{{{W_NS}}}t")).strip() for tc in tr.findall(f"{{{W_NS}}}tc")]
                    if any(cells):
                        t_rows.append(cells)
                if t_rows:
                    tables.append(t_rows)

            enriched_comments = []
            for cid, cinfo in comments.items():
                enriched_comments.append({
                    **cinfo,
                    "anchored_text": "".join(comment_anchors.get(cid, [])).strip(),
                })

            return {
                "paragraphs": paragraphs,
                "tables": tables,
                "comments": enriched_comments,
                "full_text": "\n\n".join(p["text"] for p in paragraphs),
            }, ""
    except Exception as exc:
        return {}, f"docx_error:{type(exc).__name__}"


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
    cand_groups = case_obj.get("candidate_groups") if isinstance(case_obj.get("candidate_groups"), list) else []

    inventory: list[dict[str, Any]] = []
    docx_records: list[dict[str, Any]] = []
    text_blobs: list[tuple[str, str]] = []
    detected_ids: list[str] = []

    for g in cand_groups:
        if isinstance(g, dict) and g.get("id"):
            gid = str(g["id"]).strip()
            if gid not in detected_ids:
                detected_ids.append(gid)

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in {"case.json", "input.json", "sample-case.json"}:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        if ext == ".docx":
            info, err = _extract_docx_rich(p)
            if err:
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err})
            else:
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "", "paragraphs": len(info["paragraphs"]), "comments": len(info["comments"])})
                docx_records.append({"source_rel": rel, **info})
                all_scan = info["full_text"] + "\n" + "\n".join(c["text"] for c in info["comments"])
                for m in CAND_ID_RE.findall(all_scan):
                    if m not in detected_ids:
                        detected_ids.append(m)
        elif ext in {".md", ".txt", ".json", ".csv", ".tsv"}:
            txt = p.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
            inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
            text_blobs.append((rel, txt))
            for m in CAND_ID_RE.findall(txt):
                if m not in detected_ids:
                    detected_ids.append(m)

    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "candidate_groups": cand_groups,
        "detected_candidate_ids": detected_ids,
        "inventory": inventory,
    }
    write_json_lf(work_dir / "material-index.json", m_index)
    write_json_lf(work_dir / "candidates-inventory.json", {"case_id": cid, "candidate_groups": cand_groups, "detected_candidate_ids": detected_ids, "docx_records": docx_records})

    digest = [
        f"# AI 特征语境判别案例摘要 — `{cid}`",
        "",
        f"- **识别到的候选编号 ({len(detected_ids)})**: `{detected_ids}`",
        f"- **分组候选 (`candidate_groups`)**: `{len(cand_groups)}` 组（同组多处高亮只输出一次判断）",
        "",
        "## `input.json` / `case.json` 关键配置",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:4000],
        "```",
        "",
    ]
    for dr in docx_records:
        digest.append(f"## Word 文档: `{dr['source_rel']}`（{len(dr['paragraphs'])} 段，{len(dr['comments'])} 条原生批注，{len(dr['tables'])} 张表）\n")
        if dr["comments"]:
            digest.append("### 原生批注 (`word/comments.xml`)")
            for cm in dr["comments"]:
                digest.append(f"- [批注 #{cm['id']}] 锚定文本=`{cm['anchored_text'][:120]}` | 批注内容: {cm['text']}")
            digest.append("")
        digest.append("### 正文段落（含高亮标记）")
        for pr in dr["paragraphs"]:
            hl_str = f" [HIGHLIGHT: {[h['text'] for h in pr['highlights']]}]" if pr["highlights"] else ""
            cm_str = f" [COMMENTS: {pr['comment_ids']}]" if pr["comment_ids"] else ""
            digest.append(f"- **P{pr['para_idx']}**{cm_str}{hl_str}: {pr['text'][:500]}")
        digest.append("")
        if dr["tables"]:
            digest.append("### Word 表格")
            for ti, tb in enumerate(dr["tables"], 1):
                digest.append(f"#### Table {ti}")
                for row in tb[:20]:
                    digest.append("| " + " | ".join(c[:100] for c in row) + " |")
            digest.append("")

    budget = 34000
    used = sum(len(x) + 1 for x in digest)
    if text_blobs and used < budget:
        digest.append("## 随附文本材料\n")
        per = max(1200, (budget - used - 500) // max(1, len(text_blobs)))
        for rel, txt in text_blobs:
            digest.extend([f"### `{rel}`", txt[:per].rstrip(), ""])
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter_judgments = [
        {
            "candidate_id": cid_item,
            "observed_feature": "用普通语言描述观察到的表达特征（不把表层触发等同于正式命中或应修改）。",
            "verdict": "应保留",
            "contextual_function": "说明该表达在当前句段中承担的学术功能（如定义/方法顺序/证据限定/结论边界或无信息包装）。",
            "traceable_evidence": "逐字短引或明确原文/批注位置。",
            "handling_direction": "说明保留理由或建议修改方向（注意：本题不改写原文）。",
            "is_grouped_candidate": any(g.get("id") == cid_item for g in cand_groups if isinstance(g, dict)),
        }
        for cid_item in (detected_ids or ["C01-1"])
    ]
    starter = {
        "case_id": cid,
        "expected_candidate_ids": detected_ids,
        "judgments": starter_judgments,
        "uncertainties": [],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "judge-spec.starter.json", starter)

    ckpt = adapt_result_to_contract(
        {
            "case_id": cid,
            "result": {"judgments": [], "rewrote_original_text": False},
            "evidence": [],
            "status": "partial",
            "uncertainties": ["Initial DOCX + comment extraction complete; contextual candidate judgments pending."],
        },
        case_obj,
    )
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK: case_id={cid} detected_candidates={len(detected_ids)} docx={len(docx_records)}")
    return 0


def _render_verify_script() -> str:
    return f"""#!/usr/bin/env python3
\"\"\"Standalone verifier for ai-feature-context-judge v{ENGINE_VERSION}.\"\"\"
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
    judgments = d["result"].get("judgments", []) if isinstance(d["result"], dict) else []
    if not judgments:
        print("VERIFY FAIL: empty judgments[]")
        return 1
    for j in judgments:
        if j.get("verdict") not in ("应修改", "应保留"):
            print(f"VERIFY FAIL: invalid binary verdict {{j.get('verdict')}} on {{j.get('candidate_id')}}")
            return 1
    print(f"VERIFY PASS: {{len(judgments)}} candidate judgment(s) verified with strict binary verdicts.")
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

    # Load full corpus text for quote grounding
    corpus_parts: list[str] = []
    cand_inv_p = work_dir / "candidates-inventory.json"
    if cand_inv_p.is_file():
        cinv = read_json_strict(cand_inv_p)
        for dr in cinv.get("docx_records", []):
            corpus_parts.append(dr.get("full_text", ""))
            for cm in dr.get("comments", []):
                corpus_parts.append(cm.get("text", "") + " " + cm.get("anchored_text", ""))
    for it in m_index.get("inventory", []):
        rel = it.get("source_rel", "")
        p = input_dir / rel
        if it.get("readable") and p.is_file() and p.suffix.lower() in {".md", ".txt", ".json", ".csv", ".tsv"}:
            corpus_parts.append(p.read_text(encoding="utf-8-sig", errors="replace"))
    corpus_text = "\n\n".join(corpus_parts)

    expected_ids = [str(x).strip() for x in spec.get("expected_candidate_ids", []) if str(x).strip()]
    judgments = spec.get("judgments") if isinstance(spec.get("judgments"), list) else []
    if not judgments:
        errors.append("judgments[] must not be empty.")

    seen_ids: list[str] = []
    evidence_list: list[dict[str, Any]] = []
    for idx, j in enumerate(judgments, 1):
        if not isinstance(j, dict):
            errors.append(f"judgments[{idx}]: must be an object")
            continue
        jid = str(j.get("candidate_id", "")).strip()
        verdict = str(j.get("verdict", "")).strip()
        feat = str(j.get("observed_feature", "")).strip()
        func = str(j.get("contextual_function", "")).strip()
        ev = str(j.get("traceable_evidence", "")).strip()
        hdir = str(j.get("handling_direction", "")).strip()
        if not jid:
            errors.append(f"judgments[{idx}]: missing candidate_id")
        elif jid in seen_ids:
            errors.append(f"duplicate candidate_id `{jid}` (grouped candidates must output once)")
        else:
            seen_ids.append(jid)
        if verdict not in VALID_VERDICTS:
            errors.append(f"{jid}: verdict `{verdict}` invalid; must be strictly one of {sorted(VALID_VERDICTS)}")
        if not feat or not func or not ev or not hdir:
            errors.append(f"{jid}: observed_feature, contextual_function, traceable_evidence, and handling_direction are all required")
        if j.get("rewritten_text") or j.get("replacement_paragraph"):
            errors.append(f"{jid}: rewriting original text is forbidden in context-judgment task")
        if corpus_text and ev:
            q_match = snap_quote_5level(ev, corpus_text)
            if not q_match["matched"]:
                warnings.append(f"{jid}: traceable_evidence did not match verbatim; ensure exact source anchor")
        evidence_list.append({
            "candidate_id": jid,
            "verdict": verdict,
            "traceable_evidence": ev,
            "contextual_function": func,
        })

    if expected_ids:
        missing = [x for x in expected_ids if x not in seen_ids]
        extra = [x for x in seen_ids if x not in expected_ids]
        if missing:
            errors.append(f"missing expected candidate_id(s): {missing}")
        if extra:
            errors.append(f"out_of_scope candidate_id(s) added beyond candidate list: {extra}")

    # Export CSV & Markdown report
    cbuf = io.StringIO()
    cw = csv.DictWriter(cbuf, fieldnames=["candidate_id", "verdict", "observed_feature", "contextual_function", "traceable_evidence", "handling_direction"])
    cw.writeheader()
    for j in judgments:
        if isinstance(j, dict):
            cw.writerow({k: j.get(k, "") for k in ("candidate_id", "verdict", "observed_feature", "contextual_function", "traceable_evidence", "handling_direction")})
    write_text_lf(output_dir / "judgments.csv", cbuf.getvalue())

    md = [f"# AI 特征语境判别报告 — `{cid}`", ""]
    for j in judgments:
        if isinstance(j, dict):
            md.append(f"### {j.get('candidate_id')} — **{j.get('verdict')}**")
            md.append(f"- **观察特征**: {j.get('observed_feature')}")
            md.append(f"- **语境功能**: {j.get('contextual_function')}")
            md.append(f"- **可回查依据**: {j.get('traceable_evidence')}")
            md.append(f"- **处理方向**: {j.get('handling_direction')}")
            md.append("")
    write_text_lf(output_dir / "judgment-report.md", "\n".join(md))
    write_text_lf(output_dir / "verify_context_judgment.py", _render_verify_script())

    base_result: dict[str, Any] = {
        "case_id": cid,
        "result": {
            "judgments": judgments,
            "summary_counts": {
                "total": len(judgments),
                "revise": sum(1 for j in judgments if isinstance(j, dict) and j.get("verdict") == "应修改"),
                "keep": sum(1 for j in judgments if isinstance(j, dict) and j.get("verdict") == "应保留"),
            },
            "rewrote_original_text": False,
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
        "judgments_count": len(judgments),
    }
    write_json_lf(output_dir / "validation.json", validation)
    if errors:
        print(f"BUILD FAIL: {len(errors)} error(s): {errors}")
        return 1 if args.strict else 0
    print(f"BUILD PASS: case_id={cid} judgments={len(judgments)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Contextual AI-Feature Editing Judgment Engine.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_init = sub.add_parser("init", help="Extract Word paragraphs, highlights, native comments, and candidate_groups.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)

    p_build = sub.add_parser("build", help="Validate strict binary judgments and emit unified result.json.")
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
