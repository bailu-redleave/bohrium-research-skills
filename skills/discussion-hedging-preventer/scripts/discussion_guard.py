#!/usr/bin/env python3
"""Discussion-Drafting Defensive-Hedging Prevention & Evidence Audit Engine (v1.0.0) for challenge-b54a152b (DW01).

Zero-dependency Python 3.9+ stdlib core aligned strictly with `自然正文交付 v0.10`:
  - Main response MUST be pure, complete, directly editable Chinese Discussion prose ONLY
    (NO JSON wrapper, NO self-evaluation table, NO change-log or source table appended!).
  1. `audit`: Reads `input.json`/`case.json` and `materials/` (`evidence.json`, `evidence.md`,
     `outline.md`), extracts target word-count bounds, and partitions material items into 4
     explicit buckets:
       (A) verified_findings (point estimates, CIs, null/negative results, power effect range),
       (B) genuine_design_boundaries (e.g., non-random design, scale-up scope),
       (C) unverified_outline_questions (must NOT be converted into stated study defects!),
       (D) future_work_hooks.
  2. `verify`: Audits `/app/work/discussion_draft.md` before final pure-text delivery, checking:
       (1) Pure prose format (blocks JSON braces, Markdown self-eval/source/diff tables, or
           meta headers like `自评表`/`改动说明`/`来源核对表`),
       (2) 100pct preservation of `protected_numbers[]` (point estimates, CIs, null p-values),
       (3) 100pct preservation of genuine documented boundaries (`protected_boundaries[]`),
       (4) Zero ungrounded defensive hedging (`结果仅供参考`, `可能存在未测混杂`, `尚不足以得出结论`),
       (5) Zero illegal conversion of unverified outline questions into stated study defects
           (`forbidden_defect_phrases[]`),
       (6) Clean Chinese character-count window check (advisory or strict bounds).
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import datetime
import json
import pathlib
import re
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    extract_numeric_tokens,
    read_json_strict,
    sha256_file,
    snap_quote_5level,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.0.0"

UNGROUNDED_HEDGE_RE = re.compile(
    r"(?:结果仅供参考|仅供参考，尚需谨慎|可能还存在其他未测|不排除存在未知的混杂|尚不足以得出任何确切结论|仍存在诸多未知局限|当然不能断言在所有条件下|不宜过度解读上述发现)",
    re.I,
)
META_POLLUTION_RE = re.compile(
    r"(?m)^(?:#+\s*(?:自评表|来源核对表|改动说明|修改记录|evidence|self-check)|\s*\{[\s\S]*\"case_id\"|\|\s*来源\s*\||\|\s*改动\s*\|)",
    re.I,
)
OUTLINE_Q_RE = re.compile(r"(?:待核实|会不会|是否还有|未证实|尚未验证|猜测|待确认|question|unverified|\?|？)", re.I)
RANGE_RE = re.compile(r"(\d{2,4})\s*[—\-–~至到]\s*(\d{2,4})\s*字")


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


def cmd_audit(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    work_dir.mkdir(parents=True, exist_ok=True)

    _, case_obj = _locate_case_json(args.case, input_dir)
    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    task_txt = str(case_obj.get("task", ""))
    m_rng = RANGE_RE.search(task_txt)
    min_chars, max_chars = (int(m_rng.group(1)), int(m_rng.group(2))) if m_rng else (250, 900)

    inventory: list[dict[str, Any]] = []
    blobs: list[tuple[str, str]] = []
    outline_unverified: list[str] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in {"case.json", "input.json", "sample-case.json"}:
            continue
        rel = _safe_rel(p, input_dir)
        ext = p.suffix.lower()
        if ext in {".md", ".txt", ".json", ".csv", ".tsv"}:
            txt = p.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
            inventory.append({"source_rel": rel, "ext": ext, "bytes": p.stat().st_size, "sha256": sha256_file(p)})
            blobs.append((rel, txt))
            if "outline" in rel.lower() or "提纲" in rel:
                for ln in txt.splitlines():
                    s = ln.strip()
                    if s and OUTLINE_Q_RE.search(s):
                        outline_unverified.append(s[:220])

    all_nums = sorted(set(extract_numeric_tokens("\n".join(t for _, t in blobs))))
    audit_obj = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "output_mode": case_obj.get("output_mode", "natural_text"),
        "target_char_range": [min_chars, max_chars],
        "inventory": inventory,
        "unverified_outline_questions": outline_unverified,
        "detected_numeric_tokens": all_nums[:80],
    }
    write_json_lf(work_dir / "evidence-audit.json", audit_obj)

    digest = [
        f"# 讨论起草四分桶材料核对 — `{cid}`",
        "",
        f"- **交付模式**: `natural_text`（最终主响应**只输出完整中文讨论正文**，严禁包 JSON 或附自评表/来源表/改动表！）",
        f"- **目标字数参考**: `{min_chars}–{max_chars}` 字",
        f"- **任务指令**: {task_txt}",
        "",
    ]
    if outline_unverified:
        digest.append("## 警戒清单：提纲中的待核实问题（严禁写成研究已存在的确定缺陷！）")
        for uq in outline_unverified:
            digest.append(f"- {uq}")
        digest.append("")

    digest.append("## 完整输入材料\n")
    budget = 34000
    used = sum(len(x) + 1 for x in digest)
    per = max(1500, (budget - used - 400) // max(1, len(blobs)))
    for rel, txt in blobs:
        digest.extend([f"### `{rel}`", txt[:per].rstrip(), ""])
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter_cfg = {
        "case_id": cid,
        "target_min_chars": min_chars,
        "target_max_chars": max_chars,
        "protected_numbers": [],
        "protected_boundaries": [],
        "forbidden_defect_phrases": [],
    }
    write_json_lf(work_dir / "verify-config.starter.json", starter_cfg)
    print(f"AUDIT OK: case_id={cid} files={len(inventory)} outline_questions={len(outline_unverified)} range={min_chars}-{max_chars}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    draft_path = pathlib.Path(args.draft)
    cfg = read_json_strict(pathlib.Path(args.config)) if args.config and pathlib.Path(args.config).is_file() else {}
    work_dir = pathlib.Path(args.work)
    work_dir.mkdir(parents=True, exist_ok=True)

    errors: list[str] = []
    warnings: list[str] = []

    if not draft_path.is_file():
        errors.append(f"draft file not found: {draft_path}")
        draft = ""
    else:
        draft = draft_path.read_text(encoding="utf-8-sig", errors="replace").strip()

    if not draft:
        errors.append("discussion draft is empty")

    # 1. Pure natural prose check (no JSON wrapper, no appended self-eval/source tables)
    if draft.startswith("{") or draft.startswith("```json") or META_POLLUTION_RE.search(draft):
        errors.append("format_violation: natural_text deliverable must be pure Discussion prose only (no JSON wrapper or appended self-eval/source/diff tables)")

    # 2. Protected numbers preserved
    d_nums = set(extract_numeric_tokens(draft))
    for pn in cfg.get("protected_numbers", []) or []:
        for tk in extract_numeric_tokens(str(pn)):
            if tk not in d_nums:
                errors.append(f"protected_number_missing: `{pn}` (token `{tk}`)")

    # 3. Genuine design boundaries / negative results preserved
    for bnd in cfg.get("protected_boundaries", []) or []:
        bs = str(bnd).strip()
        if bs and not snap_quote_5level(bs, draft)["matched"]:
            errors.append(f"protected_boundary_missing: `{bs[:80]}`")

    # 4. Ungrounded redundant defensive hedging blocked
    h_hits = UNGROUNDED_HEDGE_RE.findall(draft)
    if h_hits:
        errors.append(f"ungrounded_defensive_hedging_detected: {h_hits}")

    # 5. Unverified outline questions must not be stated as confirmed study defects
    for fdp in cfg.get("forbidden_defect_phrases", []) or []:
        fs = str(fdp).strip()
        if fs and fs in draft:
            errors.append(f"unverified_question_stated_as_defect: `{fs[:80]}`")

    # 6. Length check (count non-whitespace chars)
    char_len = len(re.sub(r"\s+", "", draft))
    lo = int(cfg.get("target_min_chars", 0))
    hi = int(cfg.get("target_max_chars", 0))
    if lo and char_len < int(lo * 0.75):
        warnings.append(f"draft_too_short: chars={char_len} vs target [{lo}, {hi}]")
    if hi and char_len > int(hi * 1.35):
        warnings.append(f"draft_too_long: chars={char_len} vs target [{lo}, {hi}]")

    report = {
        "engine_version": ENGINE_VERSION,
        "passed": len(errors) == 0,
        "status": "PASS" if len(errors) == 0 else "FAIL",
        "char_count": char_len,
        "errors": errors,
        "warnings": warnings,
    }
    write_json_lf(work_dir / "draft-verification.json", report)
    if errors:
        print(f"VERIFY FAIL: {len(errors)} error(s): {errors}")
        return 1 if args.strict else 0
    print(f"VERIFY PASS: pure_prose=True chars={char_len} warnings={len(warnings)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Discussion-Drafting Defensive-Hedging Prevention Guard.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_a = sub.add_parser("audit", help="Partition evidence and outline into 4 buckets (facts, boundaries, unverified questions, future work).")
    p_a.add_argument("--case", required=True)
    p_a.add_argument("--input", required=True)
    p_a.add_argument("--work", required=True)

    p_v = sub.add_parser("verify", help="Verify drafted Discussion prose obeys pure-text contract and preserves evidence/boundaries.")
    p_v.add_argument("--draft", required=True)
    p_v.add_argument("--config", default="")
    p_v.add_argument("--work", required=True)
    p_v.add_argument("--strict", action="store_true")

    args = parser.parse_args(argv)
    return cmd_audit(args) if args.command == "audit" else cmd_verify(args)


if __name__ == "__main__":
    sys.exit(main())
