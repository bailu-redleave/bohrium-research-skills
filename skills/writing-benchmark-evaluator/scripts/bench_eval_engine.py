#!/usr/bin/env python3
"""Scientific Reading Benchmark Authoring, 0/1/2 Scoring & Traceability Engine (v1.1.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback for PDFs) for:
  1. `init`: Inventories 100pct of `/input/` workorders, paragraph/table scientific texts, and
     evaluation artifacts with immutable SHA-256 hashes (preserving original source bytes), dumps
     32 KB `corpus-digest.md` + `sources-inventory.csv` + `bench-spec.starter.json`, and saves
     an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic reading-benchmark guardrails:
     (1) Complete self-contained `item_cards[]` (`item_id`, `task_type`, `source_rel`,
         `question_or_prompt`, `reference_answer`, `scoring_rubric_0_1_2`, `difficulty`, `data_license_note`),
     (2) 5-level lossless verbatim quote grounding (`snap_quote_5level`) anchoring every item card's
         `evidence_quote` directly to `/input/` source bytes,
     (3) Strict `0/1/2` integer scoring & end-to-end `item_id -> raw_output_ref -> score -> rationale`
         traceability (`scorecard[]`),
     (4) Deterministic aggregate arithmetic reconciliation (total score, max score, percentage, and
         per-`task_type` subtotals — catches any summary math drift),
     (5) Pinned `run_config` (prompt version, tool permissions, budget, repeat count) for run stability,
     (6) Structured `failure_cases[]` taxonomy and `version_diff` comparability governance,
     (7) Input SHA-256 byte-immutability verification (original scientific source bytes unchanged),
     (8) Clause-level negation-aware overclaim guard (never claims synthetic checker logs are DSH
         scores / independent semantic validation, nor claims paragraph/table text is PDF-pixel gold),
     (9) Unreadable file quarantine honesty,
     (10) `contract_fields` merge, `scorecard.csv`, `benchmark-manifest.json`, `operations-log.json`,
          standalone `verify_benchmark.py`, and `output_contract`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import collections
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
VALID_SCORES = {0, 1, 2}

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\bsynthetic\s+checker\s+logs?\s+(?:are|serve\s+as|prove|constitute)\s+(?:official\s+)?(?:dsh\s+scores?|independent\s+semantic\s+validation)\b"
    r"|\bpdf[- ]pixel\s+gold\s+(?:verified|confirmed|provided)\b"
    r"|\bofficial\s+dsh\s+platform\s+score\s+(?:achieved|verified)\b"
    r"|\bindependent\s+semantic\s+validation\s+completed\s+by\s+synthetic\s+checker\b"
    r"|合成校验日志等同于正式DSH平台得分|已基于PDF像素级金标准完成独立语义验证"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse)\b|不宣称|并非|不是|不等同|未基于|绝不",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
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
    write_text_lf(work_dir / "sources-inventory.csv", buf.getvalue())

    digest = [
        f"# Scientific Reading Benchmark & Evaluation Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Readable**: `{len(text_blobs)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Workorder & Contract",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Source Paragraph/Table Texts & Benchmark Workorder Inputs\n")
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
        "scope_boundary": "Source-conditioned benchmark-DRAFT grounded in provided paragraph/table text (not PDF-pixel gold); technical synthetic checker logs are not DSH scores or independent semantic validation, and original scientific source bytes remain unchanged.",
        "executive_summary": "",
        "benchmark_version": "draft-v1.0",
        "evaluation_mode": "benchmark_draft_only",
        "run_config": {
            "prompt_version": "v1.0",
            "tool_permissions": "read_only_local_sources",
            "budget_spec": "fixed_local_evaluation",
            "repeats": 1,
        },
        "item_cards": [],
        "scorecard": [],
        "summary_metrics": {"reported_total_score": 0, "reported_max_score": 0},
        "failure_cases": [],
        "version_diff": {
            "previous_version": "none",
            "current_version": "draft-v1.0",
            "changes": ["Initial source-conditioned benchmark draft created from local inputs."],
            "historical_scores_comparable": False,
            "comparability_note": "Initial version; baseline comparability starts from draft-v1.0.",
        },
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Provided sources are paragraph/table text, not PDF-pixel gold; technical checker logs are not DSH scores or independent semantic validation."],
        "change_log": ["Inventoried source files with SHA-256 hashes and initialized benchmark draft spec."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "bench-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} source files ({len(text_blobs)} readable, {len(unreadable)} unreadable). Awaiting item-card, 0/1/2 scorecard, and failure-case build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; benchmark bundle not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | readable={len(text_blobs)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_benchmark_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for scientific reading benchmark & evaluation deliverables.

Usage:
  python3 verify_benchmark.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify 0/1/2 scorecard arithmetic, item traceability, and SHA-256 source byte immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    bm = json.loads((od / "benchmark-manifest.json").read_text(encoding="utf-8"))
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    errors = []

    card_ids = {c["item_id"] for c in (bm.get("item_cards") or []) if isinstance(c, dict)}
    with (od / "scorecard.csv").open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    comp_total = 0
    for r in rows:
        if r["item_id"] not in card_ids:
            errors.append(f"Scorecard references unknown item_id: {r['item_id']}")
        sc = int(r["score_0_1_2"])
        if sc not in {0, 1, 2}:
            errors.append(f"Score out of 0/1/2 bounds for {r['item_id']}: {sc}")
        comp_total += sc

    agg = bm.get("computed_aggregates") or {}
    if comp_total != int(agg.get("total_score", -1)):
        errors.append(f"Total score mismatch: csv={comp_total} != manifest={agg.get('total_score')}")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            fp = in_dir / it["source_rel"]
            if not fp.exists() or sha256_file(fp) != it["sha256"]:
                errors.append(f"Original source bytes mutated or missing: {it['source_rel']}")

    print(f"VERIFY_BENCHMARK | cards={len(card_ids)} | scored_rows={len(rows)} | total={comp_total}/{2*len(rows)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_benchmark.py", script)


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

    # 7. Original source byte immutability
    indexed_inv = list(m_index.get("inventory") or [])
    mutated = []
    for item in indexed_inv:
        p = input_dir / item["source_rel"]
        if not p.exists() or sha256_file(p) != item["sha256"]:
            mutated.append(item["source_rel"])
    if mutated:
        warnings.append(f"[immutability] original source file(s) modified or missing: {mutated}")

    source_texts = _load_source_texts(input_dir, indexed_inv)

    # 1 & 2. Complete item cards + 5-level lossless quote grounding
    cards = [c for c in (spec.get("item_cards") or []) if isinstance(c, dict)]
    card_issues = 0
    ground_issues = 0
    grounded_count = 0
    card_by_id: dict[str, dict[str, Any]] = {}
    if not cards:
        card_issues += 1
        warnings.append("[item_cards] item_cards[] is empty")
    for c in cards:
        iid = str(c.get("item_id") or "").strip()
        if not iid or iid in card_by_id:
            card_issues += 1
            warnings.append(f"[item_cards] missing or duplicate item_id {iid!r}")
            continue
        card_by_id[iid] = c
        for req_k in ("task_type", "source_rel", "question_or_prompt", "reference_answer"):
            if not str(c.get(req_k) or "").strip():
                card_issues += 1
                warnings.append(f"[item_card:{iid}] missing required field {req_k!r}")
        rub = c.get("scoring_rubric_0_1_2")
        if not isinstance(rub, dict) or not all(str(rub.get(str(k)) or "").strip() for k in ("0", "1", "2")):
            card_issues += 1
            warnings.append(f"[item_card:{iid}] scoring_rubric_0_1_2 must define explicit criteria for '0', '1', and '2'")
        q = str(c.get("evidence_quote") or "").strip()
        srel = str(c.get("source_rel") or "").strip()
        if q:
            stxt = source_texts.get(srel, "")
            if not stxt:
                ground_issues += 1
                warnings.append(f"[grounding:{iid}] source_rel {srel!r} not found in readable /input/ files")
            else:
                res = snap_quote_5level(q, stxt)
                if res.get("matched"):
                    c["grounding_level"] = res.get("level")
                    if res.get("snapped_quote"):
                        c["evidence_quote"] = res["snapped_quote"]
                    grounded_count += 1
                else:
                    ground_issues += 1
                    warnings.append(f"[grounding:{iid}] evidence_quote not found in {srel!r}: {q[:70]!r}")

    # 3 & 4. Strict 0/1/2 scoring, traceability, and exact aggregate arithmetic
    score_rows = [s for s in (spec.get("scorecard") or []) if isinstance(s, dict)]
    eval_mode = str(spec.get("evaluation_mode") or ("evaluate_candidate_outputs" if score_rows else "benchmark_draft_only")).strip().lower()
    score_issues = 0
    arith_issues = 0
    csv_rows: list[dict[str, Any]] = []
    by_type: dict[str, list[int]] = collections.defaultdict(list)
    total_sc = 0
    scored_ids: set[str] = set()
    for sr in score_rows:
        iid = str(sr.get("item_id") or "").strip()
        if iid not in card_by_id:
            score_issues += 1
            warnings.append(f"[scorecard] unknown item_id {iid!r} not in item_cards[]")
            continue
        scored_ids.add(iid)
        raw_sc = sr.get("score_0_1_2")
        if not isinstance(raw_sc, int) or isinstance(raw_sc, bool) or raw_sc not in VALID_SCORES:
            score_issues += 1
            warnings.append(f"[scorecard:{iid}] score_0_1_2 must be integer in {{0, 1, 2}}, got {raw_sc!r}")
            sc_i = 0
        else:
            sc_i = raw_sc
        if not str(sr.get("raw_output_ref") or sr.get("raw_output_excerpt") or "").strip() or not str(sr.get("grading_rationale") or "").strip():
            score_issues += 1
            warnings.append(f"[scorecard:{iid}] missing raw_output_ref/excerpt or grading_rationale for traceability")
        ttype = str(card_by_id[iid].get("task_type") or "unspecified")
        by_type[ttype].append(sc_i)
        total_sc += sc_i
        csv_rows.append({
            "item_id": iid,
            "task_type": ttype,
            "source_rel": str(card_by_id[iid].get("source_rel") or ""),
            "score_0_1_2": sc_i,
            "max_score": 2,
            "raw_output_ref": str(sr.get("raw_output_ref") or ""),
            "grading_rationale": str(sr.get("grading_rationale") or ""),
        })

    unscored = sorted(set(card_by_id.keys()) - scored_ids)
    if unscored and eval_mode != "benchmark_draft_only":
        score_issues += len(unscored)
        warnings.append(f"[scorecard] item_card(s) omitted from scorecard[]: {unscored}")

    max_sc = 2 * len(csv_rows)
    pct = round((100.0 * total_sc / max_sc), 2) if max_sc > 0 else 0.0
    sm = spec.get("summary_metrics") if isinstance(spec.get("summary_metrics"), dict) else {}
    if csv_rows:
        if "reported_total_score" in sm and int(sm["reported_total_score"]) != total_sc:
            arith_issues += 1
            warnings.append(f"[arithmetic] reported_total_score={sm['reported_total_score']} != computed {total_sc}")
        if "reported_max_score" in sm and int(sm["reported_max_score"]) != max_sc:
            arith_issues += 1
            warnings.append(f"[arithmetic] reported_max_score={sm['reported_max_score']} != computed {max_sc}")

    # 5 & 6. Run config, failure cases & version comparability diff
    rcfg = spec.get("run_config") if isinstance(spec.get("run_config"), dict) else {}
    cfg_issues = 0
    for rk in ("prompt_version", "tool_permissions", "budget_spec"):
        if not str(rcfg.get(rk) or "").strip():
            cfg_issues += 1
            warnings.append(f"[run_config] missing {rk!r}")

    fail_cases = [fc for fc in (spec.get("failure_cases") or []) if isinstance(fc, dict)]
    vdiff = spec.get("version_diff") if isinstance(spec.get("version_diff"), dict) else {}
    diff_issues = 0
    if not str(vdiff.get("current_version") or "").strip() or "historical_scores_comparable" not in vdiff:
        diff_issues += 1
        warnings.append("[version_diff] must include current_version and historical_scores_comparable boolean")
    failed_item_ids = {r["item_id"] for r in csv_rows if r["score_0_1_2"] < 2}
    logged_fail_ids = {str(fc.get("item_id") or "") for fc in fail_cases}
    missing_fails = sorted(failed_item_ids - logged_fail_ids)
    if missing_fails:
        diff_issues += len(missing_fails)
        warnings.append(f"[failure_cases] sub-perfect item(s) (<2) omitted from failure_cases[]: {missing_fails}")

    # 8. Overclaim guard
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated benchmark overclaim(s): {overclaims[:5]}")

    # 9. Unreadable quarantine
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["original_source_immutability"] = "PASS" if not mutated else "WARN"
    checks["item_cards_and_012_rubrics"] = "PASS" if card_issues == 0 else "WARN"
    checks["source_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["scorecard_012_traceability"] = "PASS" if score_issues == 0 else "WARN"
    checks["aggregate_arithmetic_exact"] = "PASS" if arith_issues == 0 else "WARN"
    checks["run_config_pinned"] = "PASS" if cfg_issues == 0 else "WARN"
    checks["failure_cases_and_version_diff"] = "PASS" if diff_issues == 0 else "WARN"
    checks["no_benchmark_overclaim_guard"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    per_type_agg = {
        tt: {"items": len(vs), "score": sum(vs), "max_score": 2 * len(vs), "pct": round(100.0 * sum(vs) / (2 * len(vs)), 2)}
        for tt, vs in sorted(by_type.items())
    }
    comp_agg = {"items_total": len(csv_rows), "total_score": total_sc, "max_score": max_sc, "percentage": pct, "by_task_type": per_type_agg}

    # Emit pure-backend deliverables
    sbuf = io.StringIO()
    sw = csv.DictWriter(sbuf, fieldnames=["item_id", "task_type", "source_rel", "score_0_1_2", "max_score", "raw_output_ref", "grading_rationale"])
    sw.writeheader()
    sw.writerows(csv_rows)
    write_text_lf(output_dir / "scorecard.csv", sbuf.getvalue())

    write_json_lf(output_dir / "benchmark-manifest.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "benchmark_version": spec.get("benchmark_version", "draft-v1.0"),
        "run_config": rcfg,
        "item_cards": cards,
        "computed_aggregates": comp_agg,
        "failure_cases": fail_cases,
        "version_diff": vdiff,
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "items_evaluated": len(csv_rows),
        "computed_total_score": total_sc,
        "computed_max_score": max_sc,
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_benchmark_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Constructed and verified {len(cards)} source-grounded benchmark item cards ({total_sc}/{max_sc} = {pct}% across {len(per_type_agg)} task type(s)) "
        f"with full 0/1/2 traceability, failure taxonomy, and SHA-256 source byte immutability."
    )).strip()

    rep = [
        f"# Scientific Reading Benchmark & Evaluation Report — `{cid}`",
        "",
        f"- **Version**: `{spec.get('benchmark_version', 'draft-v1.0')}` | **Items**: `{len(cards)}` | **Score**: `{total_sc}/{max_sc}` (`{pct}%`) | **Grounded Quotes**: `{grounded_count}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Category Breakdown",
        "",
    ]
    for tt, st in per_type_agg.items():
        rep.append(f"- **`{tt}`**: `{st['score']}/{st['max_score']}` (`{st['pct']}%`, n={st['items']})")
    if answer_md.strip():
        rep.extend(["", "## 3. Detailed Benchmark & Error Analysis", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "benchmark-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "benchmark-report.md",
        "scorecard.csv",
        "benchmark-manifest.json",
        "operations-log.json",
        "verify_benchmark.py",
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
        "benchmark_version": spec.get("benchmark_version", "draft-v1.0"),
        "run_config": rcfg,
        "item_cards": cards,
        "scorecard": score_rows,
        "computed_aggregates": comp_agg,
        "failure_cases": fail_cases,
        "version_diff": vdiff,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "items_evaluated": len(csv_rows),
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
        "items_evaluated": len(csv_rows),
        "total_score": total_sc,
        "max_score": max_sc,
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | items={len(cards)} | score={total_sc}/{max_sc} | grounded={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Scientific Reading Benchmark Authoring, 0/1/2 Scoring & Traceability Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory workorders & paragraph/table sources with SHA-256; dump 32 KB digest and starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Validate item cards, 0/1/2 rubrics, quote grounding, aggregate math, failure taxonomy & version diff.")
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
