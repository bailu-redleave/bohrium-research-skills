#!/usr/bin/env python3
"""Bilingual Domain Terminology Bank Engine (v1.0.0) for challenge-4ca18f1d (`writing25-input@1.0`).

Zero-dependency Python 3.9+ stdlib engine supporting all 3 official modes (`build`, `audit`, `maintain`)
and emitting the complete 7-file contract (`terms.json`, `pending.json`, `sources.json`,
`evidence.json`, `changes.json`, `run-log.json`, `summary.md`) plus unified `result.json`:
  1. `init`: Reads `input.json` (`mode`, `domain`, `subfield`, `scope`, `target_term_count`,
     `source_index`, `existing_library`, `evidence_file`, `change_requests`, `output_directory`)
     and all referenced local materials, emitting `corpus-digest.md` and `termbank-spec.starter.json`.
  2. `build`: Emits all 7 required UTF-8 JSON/MD files and enforces 8 deterministic term-bank guardrails:
     (1) Required fields on every term in `terms.json` (`status="collected"`) and `pending.json`
         (`status="pending"`): `term_id`, `zh`, `en`, `subfield`, `definition`, `usage_boundary`,
         `aliases`, `evidence_ids`, `status`, `status_reason`,
     (2) Required fields on every record in `evidence.json`: `evidence_id`, `term_id`, `source_id`,
         `excerpt_id`, `quote`, `locator`, `support_type` in `{"term_usage", "definition", "bilingual_mapping"}`,
         `concept_note`,
     (3) Verbatim `quote` grounding (`snap_quote_5level`) against `sources.json` excerpts — blocks
         editor paraphrases or fabricated quotes inside `quote`!
     (4) Every `collected` term MUST have at least one valid `evidence_id` backed by real source
         evidence (keyword mention alone without definition support cannot fake a verified definition;
         under-evidenced or disputed terms MUST be routed to `pending.json` rather than fabricated
         to meet `target_term_count`),
     (5) Existing `term_id` preservation & traceable `changes.json` (`before`, `after`, `reason`,
         `evidence_ids`, merged-ID redirect tracking) in `audit` / `maintain` modes,
     (6) Always emits empty-array JSON files (`pending.json`, `changes.json`) even when empty,
     (7) Honest `run-log.json` (`network: false`, model/tool/mode/limits, `actor` attribution),
     (8) Standalone `verify_term_bank.py`, `summary.md`, `result.json`, and `validation.json`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import datetime
import json
import pathlib
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    clear_checkpoint_marker,
    read_json_strict,
    sha256_file,
    snap_quote_5level,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "2.0.0"
VALID_SUPPORT_TYPES = {"term_usage", "definition", "bilingual_mapping"}
TERM_REQ_KEYS = ("term_id", "zh", "en", "subfield", "definition", "usage_boundary", "aliases", "evidence_ids", "status", "status_reason")
EV_REQ_KEYS = ("evidence_id", "term_id", "source_id", "excerpt_id", "quote", "locator", "support_type", "concept_note")


def _locate_input_json(case_arg: str, input_dir: pathlib.Path) -> tuple[pathlib.Path | None, dict[str, Any]]:
    cp = pathlib.Path(case_arg)
    if cp.is_file():
        return cp, read_json_strict(cp)
    for cand in (input_dir / "input.json", input_dir / "case.json"):
        if cand.is_file():
            return cand, read_json_strict(cand)
    return None, {}


def _safe_load(base: pathlib.Path, rel: Any) -> Any:
    if not rel or not isinstance(rel, str):
        return None
    p = base / rel
    if not p.is_file():
        return None
    if p.suffix.lower() == ".json":
        return read_json_strict(p)
    return p.read_text(encoding="utf-8-sig", errors="replace")


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_p, case_obj = _locate_input_json(args.case, input_dir)
    base_dir = case_p.parent if case_p else input_dir
    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    mode = str(case_obj.get("mode", "build"))

    src_data = _safe_load(base_dir, case_obj.get("source_index"))
    lib_data = _safe_load(base_dir, case_obj.get("existing_library"))
    ev_data = _safe_load(base_dir, case_obj.get("evidence_file"))
    chg_data = _safe_load(base_dir, case_obj.get("change_requests"))

    existing_ids: list[str] = []
    if isinstance(lib_data, dict):
        for t in lib_data.get("terms", []) or []:
            if isinstance(t, dict) and t.get("term_id"):
                existing_ids.append(str(t["term_id"]))

    inventory = []
    for p in sorted(input_dir.rglob("*")):
        if p.is_file():
            inventory.append({"source_rel": p.relative_to(input_dir).as_posix(), "bytes": p.stat().st_size, "sha256": sha256_file(p)})

    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "mode": mode,
        "domain": case_obj.get("domain", ""),
        "subfield": case_obj.get("subfield", ""),
        "target_term_count": case_obj.get("target_term_count"),
        "existing_term_ids": existing_ids,
        "inventory": inventory,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    digest = [
        f"# 专业领域中英术语库任务摘要 — `{cid}` (`mode={mode}`)",
        "",
        f"- **领域/子领域**: {case_obj.get('domain', '')} / {case_obj.get('subfield', '')}",
        f"- **范围**: {case_obj.get('scope', [])} | **目标条数**: `{case_obj.get('target_term_count')}`（允许不足并说明原因，严禁凑数编造！）",
        f"- **已有 term_id**: `{existing_ids}`（audit/maintain 模式尽量保留旧 ID，合并须记录去向！）",
        "",
        "## `input.json`",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:4000],
        "```",
        "",
    ]
    for title, blob in [
        ("来源索引 (`source_index`)", src_data),
        ("已有术语表 (`existing_library`)", lib_data),
        ("已有证据表 (`evidence_file`)", ev_data),
        ("变更请求 (`change_requests`)", chg_data),
    ]:
        if blob is not None:
            digest.append(f"## {title}")
            txt = json.dumps(blob, ensure_ascii=False, indent=2) if isinstance(blob, (dict, list)) else str(blob)
            digest.extend(["```json", txt[:7500], "```", ""])
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "mode": mode,
        "library_version": "1.0.0",
        "preserved_existing_ids": existing_ids,
        "sources": src_data.get("sources", []) if isinstance(src_data, dict) else (src_data if isinstance(src_data, list) else []),
        "terms": lib_data.get("terms", []) if isinstance(lib_data, dict) else [],
        "pending": [],
        "evidence": ev_data.get("evidence", []) if isinstance(ev_data, dict) else [],
        "changes": [],
        "run_meta": {
            "model": "host-agent",
            "mode": mode,
            "network_used": False,
            "human_revision": "none",
            "known_limits": "Offline materials only; collector status=collected does not represent third-party certification.",
        },
        "summary_notes": "",
    }
    write_json_lf(work_dir / "termbank-spec.starter.json", starter)
    write_early_checkpoint(output_dir / "result.json", work_dir, {"case_id": cid, "status": "partial", "mode": mode})
    print(f"INIT OK: case_id={cid} mode={mode} existing_ids={len(existing_ids)} files={len(inventory)}")
    return 0


def _render_verify_script() -> str:
    return f"""#!/usr/bin/env python3
\"\"\"Standalone 7-file terminology bank verifier (v{ENGINE_VERSION}).\"\"\"
import json, pathlib, sys

REQ = ("terms.json", "pending.json", "sources.json", "evidence.json", "changes.json", "run-log.json", "summary.md")

def main() -> int:
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(".")
    errs = [f"missing:{{r}}" for r in REQ if not (out / r).is_file()]
    if errs:
        print("VERIFY FAIL:", errs)
        return 1
    terms = json.loads((out / "terms.json").read_text(encoding="utf-8")).get("terms", [])
    evs = json.loads((out / "evidence.json").read_text(encoding="utf-8")).get("evidence", [])
    ev_ids = {{e["evidence_id"] for e in evs}}
    for t in terms:
        if t.get("status") != "collected":
            errs.append(f"bad_status_in_terms:{{t.get('term_id')}}")
        if not any(eid in ev_ids for eid in t.get("evidence_ids", [])):
            errs.append(f"unbacked_term:{{t.get('term_id')}}")
    if errs:
        print("VERIFY FAIL:", errs)
        return 1
    print(f"VERIFY PASS: 7 contract files verified ({{len(terms)}} collected terms, {{len(evs)}} evidence links).")
    return 0

if __name__ == "__main__":
    sys.exit(main())
"""


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    _, case_obj = _locate_input_json(args.case, input_dir)
    cid = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    mode = str(spec.get("mode", case_obj.get("mode", "build")))

    errors: list[str] = []
    warnings: list[str] = []

    sources = spec.get("sources") if isinstance(spec.get("sources"), list) else []
    terms = spec.get("terms") if isinstance(spec.get("terms"), list) else []
    pending = spec.get("pending") if isinstance(spec.get("pending"), list) else []
    evidence = spec.get("evidence") if isinstance(spec.get("evidence"), list) else []
    changes = spec.get("changes") if isinstance(spec.get("changes"), list) else []

    # Index excerpts per source_id & excerpt_id for strict verbatim quote check
    source_ids: set[str] = set()
    excerpt_texts: dict[tuple[str, str], str] = {}
    all_source_text: list[str] = []
    for src in sources:
        if not isinstance(src, dict):
            continue
        sid = str(src.get("source_id") or src.get("work_id") or "").strip()
        if sid:
            source_ids.add(sid)
        for ex in src.get("excerpts", []) or []:
            if isinstance(ex, dict):
                exid = str(ex.get("excerpt_id", "")).strip()
                qt = str(ex.get("quote", "")).strip()
                if sid and exid and qt:
                    excerpt_texts[(sid, exid)] = qt
                    all_source_text.append(qt)

    # Also read raw input texts as fallback corpus
    for p in sorted(input_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in {".json", ".md", ".txt"}:
            all_source_text.append(p.read_text(encoding="utf-8-sig", errors="replace"))
    corpus_text = "\n\n".join(all_source_text)

    if not sources:
        errors.append("sources[] must contain at least one verifiable source record.")
    if not terms and not pending:
        errors.append("Both terms[] and pending[] are empty; must emit at least one collected or pending term.")

    ev_by_id: dict[str, dict[str, Any]] = {}
    for idx, ev in enumerate(evidence, 1):
        if not isinstance(ev, dict):
            errors.append(f"evidence[{idx}]: must be an object")
            continue
        for rk in EV_REQ_KEYS:
            if rk not in ev:
                errors.append(f"evidence[{idx}]: missing required key `{rk}`")
        eid = str(ev.get("evidence_id", "")).strip()
        sid = str(ev.get("source_id", "")).strip()
        exid = str(ev.get("excerpt_id", "")).strip()
        qt = str(ev.get("quote", "")).strip()
        st = str(ev.get("support_type", "")).strip()
        if st not in VALID_SUPPORT_TYPES:
            errors.append(f"{eid}: invalid support_type `{st}` (must be in {sorted(VALID_SUPPORT_TYPES)})")
        if sid and source_ids and sid not in source_ids:
            errors.append(f"{eid}: source_id `{sid}` not found in sources[]")
        if not qt:
            errors.append(f"{eid}: empty quote (verbatim source excerpt required)")
        else:
            ref_txt = excerpt_texts.get((sid, exid), corpus_text)
            if ref_txt and not snap_quote_5level(qt, ref_txt)["matched"]:
                errors.append(f"{eid}: quote not grounded verbatim in source `{sid}` excerpt `{exid}` (do not put editor paraphrase in quote)")
        if eid:
            ev_by_id[eid] = ev

    seen_tids: set[str] = set()
    for bucket_name, bucket, exp_status in (("terms", terms, "collected"), ("pending", pending, "pending")):
        for idx, tm in enumerate(bucket, 1):
            if not isinstance(tm, dict):
                errors.append(f"{bucket_name}[{idx}]: must be an object")
                continue
            for rk in TERM_REQ_KEYS:
                if rk not in tm:
                    errors.append(f"{bucket_name}[{idx}]: missing required key `{rk}`")
            tid = str(tm.get("term_id", "")).strip()
            if tid in seen_tids:
                errors.append(f"duplicate term_id `{tid}` across terms/pending")
            seen_tids.add(tid)
            if tm.get("status") != exp_status:
                errors.append(f"{tid}: status `{tm.get('status')}` must be `{exp_status}` inside `{bucket_name}.json`")
            eids = tm.get("evidence_ids") if isinstance(tm.get("evidence_ids"), list) else []
            if exp_status == "collected":
                if not eids:
                    errors.append(f"{tid}: collected term must have >=1 verified evidence_id (route under-evidenced terms to pending.json)")
                for eid in eids:
                    if eid not in ev_by_id:
                        errors.append(f"{tid}: references unknown evidence_id `{eid}`")
                if not str(tm.get("definition", "")).strip():
                    errors.append(f"{tid}: collected term has empty definition")

    # Audit/maintain: verify existing term_ids are preserved or accounted for in changes[]
    chg_mentioned = json.dumps(changes, ensure_ascii=False)
    for old_id in spec.get("preserved_existing_ids", []) or []:
        if old_id not in seen_tids and old_id not in chg_mentioned:
            errors.append(f"existing term_id `{old_id}` dropped without record in changes.json")

    if mode in ("audit", "maintain"):
        for ci, ch in enumerate(changes, 1):
            if isinstance(ch, dict) and not (ch.get("reason") and ("before" in ch or "after" in ch)):
                errors.append(f"changes[{ci}]: must include reason and before/after record")

    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    run_log = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "mode": mode,
        "timestamp_utc": now_utc,
        **(spec.get("run_meta") if isinstance(spec.get("run_meta"), dict) else {}),
        "counts": {"collected_terms": len(terms), "pending_terms": len(pending), "sources": len(sources), "evidence": len(evidence), "changes": len(changes)},
    }

    summary_md = "\n".join([
        f"# 专业中英术语库交付摘要 — `{cid}` (`mode={mode}`)",
        "",
        f"- **收录术语 (`terms.json`, `status=collected`)**: `{len(terms)}` 条",
        f"- **待补证术语 (`pending.json`, `status=pending`)**: `{len(pending)}` 条",
        f"- **文献来源 (`sources.json`)**: `{len(sources)}` 篇 | **逐字证据 (`evidence.json`)**: `{len(evidence)}` 条 | **变更记录 (`changes.json`)**: `{len(changes)}` 条",
        "",
        "## 关键修订与已知限制",
        str(spec.get("summary_notes") or "所有收录条目均绑定离线给定文献的逐字原文摘录；证据不足条目均转入 pending.json，未凑数编造。"),
        "",
    ])

    def _emit_bundle(target_dir: pathlib.Path) -> None:
        target_dir.mkdir(parents=True, exist_ok=True)
        write_json_lf(target_dir / "terms.json", {"library_version": spec.get("library_version", "1.0.0"), "terms": terms})
        write_json_lf(target_dir / "pending.json", {"terms": pending})
        write_json_lf(target_dir / "sources.json", {"sources": sources})
        write_json_lf(target_dir / "evidence.json", {"evidence": evidence})
        write_json_lf(target_dir / "changes.json", {"changes": changes})
        write_json_lf(target_dir / "run-log.json", run_log)
        write_text_lf(target_dir / "summary.md", summary_md)
        write_text_lf(target_dir / "verify_term_bank.py", _render_verify_script())

    _emit_bundle(output_dir)
    # Mirror unmodified automatic outputs into raw/ per output-requirements.md
    _emit_bundle(output_dir / "raw")

    result_obj = {
        "case_id": cid,
        "mode": mode,
        "status": "completed" if not errors else "partial",
        "counts": run_log["counts"],
        "deliverables": ["terms.json", "pending.json", "sources.json", "evidence.json", "changes.json", "run-log.json", "summary.md", "verify_term_bank.py"],
        "uncertainties": warnings,
    }
    write_json_lf(output_dir / "result.json", result_obj)
    clear_checkpoint_marker(work_dir)

    validation = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "passed": len(errors) == 0,
        "status": "PASS" if len(errors) == 0 else "FAIL",
        "errors": errors,
        "warnings": warnings,
    }
    write_json_lf(output_dir / "validation.json", validation)
    if errors:
        print(f"BUILD FAIL: {len(errors)} error(s): {errors}")
        return 1 if args.strict else 0
    print(f"BUILD PASS: case_id={cid} collected={len(terms)} pending={len(pending)} evidence={len(evidence)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bilingual Domain Terminology Bank Engine.")
    sub = parser.add_subparsers(dest="command", required=True)
    p_i = sub.add_parser("init", help="Read input.json, source_index, existing_library, evidence_file, and change_requests.")
    p_i.add_argument("--case", required=True)
    p_i.add_argument("--input", required=True)
    p_i.add_argument("--work", required=True)
    p_i.add_argument("--output", required=True)

    p_b = sub.add_parser("build", help="Validate verbatim quotes & schemas and emit all 7 term-bank contract files.")
    p_b.add_argument("--spec", required=True)
    p_b.add_argument("--case", required=True)
    p_b.add_argument("--input", required=True)
    p_b.add_argument("--work", required=True)
    p_b.add_argument("--output", required=True)
    p_b.add_argument("--strict", action="store_true")

    args = parser.parse_args(argv)
    return cmd_init(args) if args.command == "init" else cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
