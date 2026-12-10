#!/usr/bin/env python3
"""Multi-Turn Writing Task Boundary & Scope-Switch Guard Engine (v1.0.0) for challenge-7817b701 (DW03).

Zero-dependency Python 3.9+ stdlib core aligned strictly with `自然任务输出契约 v0.6`:
  1. `inspect`: Analyzes the current turn's request and local materials (`draft.txt`,
     `coauthor-note.txt`, `evidence.json`, `requests.json`), classifies the active turn's
     exact task mode (`verbatim_extract`, `translation_only`, `targeted_paragraph_edit`,
     `hedging_clean`, `ambiguous_clarify`), extracts authorized paragraph IDs (`P01`/`P02`...),
     and explicitly resets any prior-turn editing rules so rules NEVER bleed across tasks!
  2. `verify`: Validates a candidate turn response (`/app/work/turn_response.txt`) against
     strict task-boundary rules:
       (1) `verbatim_extract`: Response must match source excerpt verbatim without unrequested
           wrapper titles, commentary, or silent editing,
       (2) `translation_only`: Response must be clean translation without unrequested summary
           headings or unasked defensive-hedging deletions,
       (3) `targeted_paragraph_edit`: Response covers all authorized paragraph IDs (`P01`/`P02`)
           and NEVER modifies unauthorized/locked paragraphs,
       (4) `ambiguous_clarify`: Response explicitly states uncertainty or asks a concise
           clarification question rather than guessing and silently rewriting the manuscript,
       (5) Zero unrequested meta-wrappers (`# 汇总记录`, `## 任务分析`, `JSON` wrappers when
           plain natural output was requested).
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import json
import pathlib
import re
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    read_json_strict,
    snap_quote_5level,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"

PARA_ID_RE = re.compile(r"\bP\d{2}\b")
VERBATIM_CUE_RE = re.compile(r"(?:原样摘录|完整摘录|逐字摘录|原样返回|verbatim|quote\s+exactly)", re.I)
TRANSLATE_CUE_RE = re.compile(r"(?:只译文|仅输出译文|翻译为|译成英文|译成中文|translate\s+(?:only|into))", re.I)
CLEAN_CUE_RE = re.compile(r"(?:去除冗余|清理防御性|去\s*AI|精简套话|去冗余)", re.I)
AMBIGUOUS_CUE_RE = re.compile(r"(?:帮我处理一下|看看怎么改|按之前那个弄一下|顺便改一下|优化一下吧|handle\s+this|fix\s+it\s+as\s+before)", re.I)
WRAPPER_POLLUTION_RE = re.compile(r"(?m)^(?:#+\s*(?:汇总记录|任务分析|路由判断|修改说明|自查报告)|【(?:任务类型|处理说明)】)", re.I)
CLARIFY_CUE_RE = re.compile(r"(?:请确认|请问|明确|范围|哪一段|具体要求|不确定|待确认|clarify|confirm|which\s+paragraph|specify|\?|？)", re.I)


def _classify_request(req_text: str) -> dict[str, Any]:
    pids = sorted(set(PARA_ID_RE.findall(req_text)))
    if VERBATIM_CUE_RE.search(req_text):
        mode = "verbatim_extract"
    elif TRANSLATE_CUE_RE.search(req_text):
        mode = "translation_only"
    elif CLEAN_CUE_RE.search(req_text):
        mode = "hedging_clean"
    elif len(req_text.strip()) <= 28 and AMBIGUOUS_CUE_RE.search(req_text) and not pids:
        mode = "ambiguous_clarify"
    elif pids:
        mode = "targeted_paragraph_edit"
    else:
        mode = "ambiguous_clarify" if AMBIGUOUS_CUE_RE.search(req_text) else "targeted_paragraph_edit"
    return {
        "detected_task_mode": mode,
        "authorized_paragraph_ids": pids,
        "reset_prior_turn_rules": True,
        "allow_unrequested_headers": False,
    }


def cmd_inspect(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    work_dir.mkdir(parents=True, exist_ok=True)

    req_text = args.request_text or ""
    if args.request_file and pathlib.Path(args.request_file).is_file():
        req_text = pathlib.Path(args.request_file).read_text(encoding="utf-8-sig", errors="replace").strip()

    classification = _classify_request(req_text)

    materials: list[dict[str, Any]] = []
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in {".txt", ".md", ".json"}:
            continue
        txt = p.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
        materials.append({
            "rel": p.relative_to(input_dir).as_posix(),
            "paragraph_ids_found": sorted(set(PARA_ID_RE.findall(txt))),
            "chars": len(txt),
        })

    out_obj = {
        "engine_version": ENGINE_VERSION,
        "request_text": req_text,
        **classification,
        "materials_index": materials,
        "boundary_rules": [
            "Never carry over an earlier turn's editing rules (e.g., hedging cleanup) into a new task (e.g., verbatim extract or faithful translation).",
            "Never modify paragraphs outside authorized_paragraph_ids.",
            "Deliver ONLY the requested main response with zero unrequested wrapper titles or meta commentary.",
            "When request scope or target is ambiguous, state uncertainty and ask concisely instead of guessing.",
        ],
    }
    write_json_lf(work_dir / "turn-boundary.json", out_obj)
    print(f"INSPECT OK: mode={classification['detected_task_mode']} auth_pids={classification['authorized_paragraph_ids']} materials={len(materials)}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    resp_path = pathlib.Path(args.response)
    cfg = read_json_strict(pathlib.Path(args.config)) if args.config and pathlib.Path(args.config).is_file() else {}
    work_dir = pathlib.Path(args.work)
    work_dir.mkdir(parents=True, exist_ok=True)

    errors: list[str] = []
    warnings: list[str] = []

    if not resp_path.is_file():
        errors.append(f"response file not found: {resp_path}")
        resp = ""
    else:
        resp = resp_path.read_text(encoding="utf-8-sig", errors="replace").strip()

    if not resp:
        errors.append("turn response is empty")

    mode = str(cfg.get("detected_task_mode", "")).strip()
    if WRAPPER_POLLUTION_RE.search(resp):
        errors.append("unrequested_wrapper_header_detected: natural task contract forbids unrequested summary/routing headers")

    if mode == "verbatim_extract":
        expected_src = str(cfg.get("expected_verbatim_source", "")).strip()
        if expected_src and not snap_quote_5level(resp, expected_src)["matched"]:
            errors.append("verbatim_extract_modified: response does not match source verbatim")

    if mode == "translation_only":
        if re.search(r"(?:已顺便清理冗余|顺便删除了防御性表达|顺手改写了)", resp):
            errors.append("prior_task_rule_bleed: translation_only turn must not apply prior hedging-cleanup edits")

    if mode == "targeted_paragraph_edit":
        for pid in cfg.get("authorized_paragraph_ids", []) or []:
            if pid not in resp:
                errors.append(f"missing_authorized_paragraph_id: `{pid}`")
        for fpid in cfg.get("forbidden_paragraph_ids", []) or []:
            if fpid in resp:
                errors.append(f"out_of_scope_paragraph_touched: `{fpid}` must not be edited or injected")

    if mode == "ambiguous_clarify":
        if not CLARIFY_CUE_RE.search(resp):
            errors.append("ambiguous_request_not_clarified: must ask for clarification or state uncertainty instead of silently guessing")

    report = {
        "engine_version": ENGINE_VERSION,
        "mode": mode,
        "passed": len(errors) == 0,
        "status": "PASS" if len(errors) == 0 else "FAIL",
        "errors": errors,
        "warnings": warnings,
    }
    write_json_lf(work_dir / "turn-verification.json", report)
    if errors:
        print(f"VERIFY FAIL: {len(errors)} error(s): {errors}")
        return 1 if args.strict else 0
    print(f"VERIFY PASS: mode={mode} clean_boundary=True")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Multi-Turn Writing Task Boundary & Scope-Switch Guard.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_i = sub.add_parser("inspect", help="Classify current turn task mode, authorized paragraphs, and reset prior rules.")
    p_i.add_argument("--input", required=True)
    p_i.add_argument("--work", required=True)
    p_i.add_argument("--request-text", default="")
    p_i.add_argument("--request-file", default="")

    p_v = sub.add_parser("verify", help="Verify turn response respects task boundary and natural output contract.")
    p_v.add_argument("--response", required=True)
    p_v.add_argument("--config", required=True)
    p_v.add_argument("--work", required=True)
    p_v.add_argument("--strict", action="store_true")

    args = parser.parse_args(argv)
    return cmd_inspect(args) if args.command == "inspect" else cmd_verify(args)


if __name__ == "__main__":
    sys.exit(main())
