#!/usr/bin/env python3
"""Unified zero-dependency CLI for Citation Integrity v3.1 (Python 3.9+ standard library only).

Subcommands:
  audit           Audit manuscript (MD/TXT/HTML/TeX/DOCX) + libraries (BibTeX/RIS/EndNote/CNKI/NBIB/CSL/CSV/TXT),
                  diagnose placement flaws ('挂得对'), detect multi-signal duplicates ('收得净', even in-manuscript
                  without external libraries), check author-year closed-loop consistency, and validate citation_map ('对得上').
  evidence        Extract local source files (PDF/DOCX/TXT/MD/abstracts), cross-check local metadata offline,
                  retrieve claim passages + numeric flags, and optionally verify online via Crossref/arXiv/OpenAlex.
  dedup           Merge verified duplicate clusters into a canonical library with provenance, conflicts, and key_map.
  format-refs     Convert/format libraries to GB/T 7714-2015, APA 7th, IEEE, Vancouver, BibTeX, RIS, EndNote, CSL-JSON.
  convert-style   Atomically convert BOTH in-text citations and reference list between numeric, author-year, and keyed styles.
  renumber        Atomically renumber numeric citations & reference lists (MD/TXT/HTML/TeX/DOCX) or sync TeX keys.
  snapshot        Compute SHA-256 reproducibility manifest for input files.
  contract-check  Validate result.json against Bohrium --harness-contract / JSON Schema and check deliverables.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

sys.dont_write_bytecode = True

# Ensure local citlib is importable regardless of current working directory
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from citlib.common import CitationToolError, build_input_snapshot, read_text, strict_json, write_json, write_text
from citlib.contract import check_contract, contract_schema
from citlib.converter import convert_manuscript_style
from citlib.dedup import apply_dedup_merges, duplicate_analysis
from citlib.formatter import format_library
from citlib.manuscript import audit_manuscript
from citlib.parsers import load_libraries
from citlib.renumber import renumber_manuscript, sync_tex_keys
from citlib.verifier import match_records_and_claims_to_sources, validate_citation_map, verify_metadata_online


def _infer_markup(output_path: Path, explicit: Optional[str]) -> str:
    if explicit:
        return explicit
    sfx = output_path.suffix.lower()
    if sfx in {".html", ".htm"}:
        return "html"
    if sfx == ".txt":
        return "plain"
    return "markdown"


def _extract_order_keys(order_from: Path) -> List[str]:
    data = strict_json(read_text(order_from))
    if not isinstance(data, dict):
        raise CitationToolError(f"{order_from}: expected JSON object for --order-from")
    keys: List[str] = []
    if isinstance(data.get("keyed_citations"), list) and data["keyed_citations"]:
        for item in data["keyed_citations"]:
            if isinstance(item, dict) and not item.get("is_nocite_all"):
                for k in item.get("keys", []):
                    if str(k) not in keys:
                        keys.append(str(k))
    if not keys and isinstance(data.get("first_appearance_numeric_labels"), list) and isinstance(data.get("reference_library_matches"), list):
        match_by_lbl = {
            str(m["label"]): (m.get("candidate_source_ids") or [None])[0]
            for m in data["reference_library_matches"]
            if isinstance(m, dict)
        }
        for lbl in data["first_appearance_numeric_labels"]:
            sid = match_by_lbl.get(str(lbl))
            if sid and str(sid) not in keys:
                keys.append(str(sid))
    if not keys and isinstance(data.get("mapping"), list):
        for item in data["mapping"]:
            if isinstance(item, dict) and item.get("merged_into") is None:
                lbl = str(item.get("old_label") or "")
                if lbl and lbl not in keys:
                    keys.append(lbl)
    return keys


def cmd_audit(args: argparse.Namespace) -> int:
    if not args.manuscript and not args.library:
        raise CitationToolError("Provide at least --manuscript or --library.")
    records = load_libraries(args.library) if args.library else []
    input_paths: List[Path] = []
    if args.manuscript:
        input_paths.append(args.manuscript)
    if args.library:
        input_paths.extend(args.library)

    report: Dict[str, object] = {
        "input_snapshot": build_input_snapshot(input_paths),
    }
    ms_ref_records: List[Dict[str, object]] = []
    if args.manuscript:
        ms_report = audit_manuscript(args.manuscript, records)
        ms_ref_records = list(ms_report.pop("manuscript_reference_records", []))
        report.update(ms_report)
    else:
        report["summary"] = {"library_records": len(records)}

    # Always run duplicate analysis: on loaded libraries AND on manuscript's own reference entries!
    ms_dups = duplicate_analysis(ms_ref_records) if len(ms_ref_records) >= 2 else None
    if records:
        report["duplicates"] = duplicate_analysis(records)
        if ms_dups:
            report["manuscript_reference_duplicates"] = ms_dups
    else:
        report["duplicates"] = ms_dups
        report["manuscript_reference_duplicates"] = ms_dups
    report["records"] = records if records else ms_ref_records

    exit_code = 0
    if args.citation_map:
        if not args.manuscript:
            raise CitationToolError("--citation-map requires --manuscript.")
        ev_cov = validate_citation_map(report, records if records else ms_ref_records, args.citation_map)
        report["evidence_coverage"] = ev_cov
        if args.strict and ev_cov["status"] != "passed":
            exit_code = 1

    if args.strict and report.get("summary", {}).get("error_count", 0) > 0:
        exit_code = 1

    write_json(args.output, report, force=args.force)
    stdout_summary: Dict[str, object] = {
        "output": str(args.output),
        "summary": report.get("summary"),
    }
    if report.get("duplicates"):
        stdout_summary["duplicates_summary"] = report["duplicates"]["summary"]
    if "evidence_coverage" in report:
        ec = report["evidence_coverage"]
        stdout_summary["evidence_coverage"] = {
            "status": ec["status"],
            "covered": ec["covered_slots"],
            "total": ec["total_slots"],
            "missing": ec["missing_count"],
            "invalid": ec["invalid_count"],
            "needs_review": ec["needs_review_count"],
        }
    print(json.dumps(stdout_summary, ensure_ascii=False))
    return exit_code


def cmd_evidence(args: argparse.Namespace) -> int:
    records = load_libraries(args.library) if args.library else []
    audit_rep = audit_manuscript(args.manuscript, records) if args.manuscript else {"citation_slots": []}
    ms_ref_records = list(audit_rep.get("manuscript_reference_records") or [])
    active_records = records if records else ms_ref_records

    result: Dict[str, object] = {
        "manuscript": str(args.manuscript) if args.manuscript else None,
        "libraries": [str(p) for p in (args.library or [])],
    }
    if args.sources or active_records:
        result["local_evidence"] = match_records_and_claims_to_sources(audit_rep, active_records, args.sources or [])
    if args.online:
        if not active_records:
            raise CitationToolError("--online requires at least one --library or a manuscript with parsed references.")
        result["online_metadata_verification"] = verify_metadata_online(
            active_records, timeout=args.timeout, max_records=args.max_online
        )
    write_json(args.output, result, force=args.force)
    summary: Dict[str, object] = {"output": str(args.output)}
    if "local_evidence" in result:
        le = result["local_evidence"]
        summary["local_files_indexed"] = len(le["indexed_local_files"])
        summary["local_metadata_mismatches"] = sum(
            1 for c in le.get("local_metadata_checks", []) if c.get("status") == "local_mismatch"
        )
        summary["claim_briefs"] = len(le["claim_evidence_briefs"])
        summary["claims_with_unmatched_numbers"] = sum(
            1 for b in le["claim_evidence_briefs"] if b["claim_numbers_not_in_top_passages"]
        )
    if "online_metadata_verification" in result:
        summary["online_summary"] = result["online_metadata_verification"]["summary"]
    print(json.dumps(summary, ensure_ascii=False))
    return 0


def cmd_dedup(args: argparse.Namespace) -> int:
    records = load_libraries(args.library)
    explicit: List[Tuple[str, str]] = []
    for pair in args.merge:
        if "=" not in pair:
            raise CitationToolError("--merge expects DUPLICATE=RETAINED (record_id, key, or source_id)")
        dup, keep = pair.split("=", 1)
        explicit.append((dup.strip(), keep.strip()))

    res = apply_dedup_merges(
        records,
        explicit_merges=explicit,
        auto_merge_safe=not args.no_auto,
        prefer_lang=args.prefer_lang,
    )
    canonical = res["canonical_records"]
    if args.output_library:
        markup = _infer_markup(args.output_library, args.markup)
        fmt_res = format_library(canonical, args.format, markup=markup)
        write_text(args.output_library, str(fmt_res["rendered"]), force=args.force)

    report_payload = {
        "input_snapshot": build_input_snapshot(args.library),
        "summary": res["summary"],
        "merged_clusters": res["merged_clusters"],
        "unresolved_review_candidates": res["unresolved_review_candidates"],
        "key_map": res["key_map"],
    }
    write_json(args.report, report_payload, force=args.force)
    print(json.dumps({
        "report": str(args.report),
        "output_library": str(args.output_library) if args.output_library else None,
        "summary": res["summary"],
    }, ensure_ascii=False))
    return 0


def cmd_format_refs(args: argparse.Namespace) -> int:
    records = load_libraries(args.library)
    order_keys = _extract_order_keys(args.order_from) if args.order_from else None
    markup = _infer_markup(args.output, args.markup)
    res = format_library(records, args.style, order_keys=order_keys, markup=markup)
    write_text(args.output, str(res["rendered"]), force=args.force)
    if args.report:
        report_payload = {k: v for k, v in res.items() if k not in {"rendered", "ordered_records"}}
        write_json(args.report, report_payload, force=args.force)
    print(json.dumps({
        "output": str(args.output),
        "style": res["style"],
        "markup": markup,
        "count": res["count"],
        "missing_core_field_entries": len(res["records_with_missing_core_fields"]),
        "year_suffixes_assigned": len(res["year_disambiguation_suffixes"]),
    }, ensure_ascii=False))
    return 0


def cmd_convert_style(args: argparse.Namespace) -> int:
    if args.report and args.report.exists() and not args.force:
        raise CitationToolError(f"Refusing to overwrite existing report: {args.report}; use --force")
    records = load_libraries(args.library) if args.library else []
    markup = _infer_markup(args.output, args.markup)
    result = convert_manuscript_style(
        args.manuscript,
        args.output,
        target_style=args.to,
        records=records,
        markup=markup,
        min_run=args.compress,
        dash=args.range_dash,
    )
    if args.report:
        try:
            write_json(args.report, result, force=args.force)
        except Exception:
            if args.output.exists():
                args.output.unlink()
            raise
    print(json.dumps({
        "output": str(args.output),
        "source_mode": result["source_mode"],
        "target_style": result["target_style"],
        "converted_references": result["converted_reference_count"],
        "unmatched_or_ambiguous": result["unmatched_or_ambiguous_count"],
        "changes": result["change_count"],
    }, ensure_ascii=False))
    return 0


def cmd_renumber(args: argparse.Namespace) -> int:
    if args.mapping.exists() and not args.force:
        raise CitationToolError(f"Refusing to overwrite existing mapping: {args.mapping}; use --force")

    if args.key_merge:
        if args.merge_label:
            raise CitationToolError("Use either --merge-label (numeric) or --key-merge (TeX/Pandoc), not both.")
        kmerges: Dict[str, str] = {}
        for pair in args.key_merge:
            if "=" not in pair:
                raise CitationToolError("--key-merge expects DUPLICATE_KEY=RETAINED_KEY")
            dup, keep = (x.strip() for x in pair.split("=", 1))
            if not dup or not keep or dup == keep:
                raise CitationToolError(f"Invalid --key-merge pair: {pair}")
            kmerges[dup] = keep
        result = sync_tex_keys(args.manuscript, args.output, kmerges, reorder_bibitems=not args.no_reorder_bibitems)
    else:
        merges: Dict[str, str] = {}
        for pair in args.merge_label:
            m = re.fullmatch(r"([0-9]+)=([0-9]+)", pair)
            if not m:
                raise CitationToolError("--merge-label expects DUPLICATE=RETAINED numeric labels (e.g., 3=2)")
            dup, keep = str(int(m.group(1))), str(int(m.group(2)))
            if dup in merges:
                raise CitationToolError(f"Duplicate label {dup} specified more than once.")
            merges[dup] = keep
        result = renumber_manuscript(
            args.manuscript,
            args.output,
            uncited=args.uncited,
            approved_merges=merges,
            min_run=args.compress,
            dash=args.range_dash,
            bare_superscript=args.bare_superscript,
        )

    try:
        write_json(args.mapping, result, force=args.force)
    except Exception:
        if args.output.exists():
            args.output.unlink()
        raise
    print(json.dumps({
        "mode": result["mode"],
        "manuscript": str(args.output),
        "mapping": str(args.mapping),
        "changes": result["change_count"],
    }, ensure_ascii=False))
    return 0


def cmd_snapshot(args: argparse.Namespace) -> int:
    snap = build_input_snapshot(args.inputs)
    write_json(args.output, snap, force=args.force)
    print(json.dumps({"output": str(args.output), "files": len(snap["inputs"])}, ensure_ascii=False))
    return 0


def cmd_contract(args: argparse.Namespace) -> int:
    report = check_contract(
        args.case,
        args.result,
        args.output_root,
        harness_contract=args.harness_contract,
        report_path=args.report,
    )
    write_json(args.report, report, force=args.force)
    print(json.dumps({
        "report": str(args.report),
        "status": report["status"],
        "errors": len(report["errors"]),
        "warnings": len(report["warnings"]),
        "manual_checks": len(report["manual_checks"]),
    }, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 1


_DEC_HDR_RE = re.compile(r"^(?:===|@@)\s+([A-Za-z_][A-Za-z0-9_-]*)(?:\s+(.+?))?\s*$")
_DEC_KV_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_.-]*)\s*:\s*(.*)$")
_DEC_ALLOWED: Dict[str, set] = {
    "cite": {"after", "marker", "context", "source_id", "work_id", "reason"},
    "uncite": {"marker", "context", "source_id", "reason"},
    "replace": {"old_marker", "new_marker", "context", "source_id", "reason"},
    "judge": {
        "citation_id", "manuscript_locator", "marker", "new_label", "key", "occurrence_index",
        "source_id", "work_id", "claim_text", "claim_support", "evidence_level",
        "source_locator", "rationale", "action", "note",
    },
}


def _parse_decision_blocks(paths: Sequence[Path]) -> List[Dict[str, object]]:
    blocks: List[Dict[str, object]] = []
    for p in paths:
        raw = read_text(p)
        cur: Optional[Dict[str, object]] = None
        cur_k: Optional[str] = None
        buf: List[str] = []

        def _flush_k() -> None:
            nonlocal cur_k, buf
            if cur is not None and cur_k is not None:
                fields = cur["fields"]
                assert isinstance(fields, dict)
                fields[cur_k] = "\n".join(buf).strip()
            cur_k = None
            buf = []

        def _flush_b() -> None:
            nonlocal cur
            _flush_k()
            if cur is not None:
                blocks.append(cur)
            cur = None

        for ln in raw.replace("\r\n", "\n").splitlines():
            hm = _DEC_HDR_RE.match(ln)
            if hm:
                _flush_b()
                cur = {"kind": hm.group(1).lower(), "id": (hm.group(2) or "").strip(), "fields": {}}
                continue
            if cur is None:
                continue
            kv = _DEC_KV_RE.match(ln)
            if kv:
                ck = kv.group(1).lower()
                wf = _DEC_ALLOWED.get(str(cur["kind"]))
                if wf is None or ck in wf:
                    _flush_k()
                    cur_k = ck
                    if kv.group(2) != "":
                        buf.append(kv.group(2))
                    continue
            if cur_k is not None:
                buf.append(ln)
        _flush_b()
    return blocks


def cmd_apply_decisions(args: argparse.Namespace) -> int:
    """Apply zero-escape === cite / uncite / replace / judge blocks to manuscript & emit changes + citation_map."""
    blocks = _parse_decision_blocks(args.decisions)
    changes: List[Dict[str, object]] = []
    judges_by_id: Dict[str, Dict[str, object]] = {}
    warnings: List[str] = []

    text = read_text(args.manuscript) if args.manuscript else ""
    tracked = text

    def _find_window(hay: str, ctx: str) -> Tuple[int, int]:
        if not ctx:
            return 0, len(hay)
        idx = hay.find(ctx)
        if idx != -1:
            return idx, idx + len(ctx)
        return -1, -1

    for idx_b, blk in enumerate(blocks, 1):
        kind = str(blk["kind"])
        bid = str(blk["id"])
        f = blk["fields"]
        assert isinstance(f, dict)
        if kind == "cite":
            if not args.manuscript:
                warnings.append(f"cite block #{idx_b} skipped: no --manuscript supplied")
                continue
            after = str(f.get("after") or "")
            marker = str(f.get("marker") or "").strip()
            ctx = str(f.get("context") or "")
            reason = str(f.get("reason") or "Clause-level citation insertion")
            if not after or not marker:
                warnings.append(f"cite block #{idx_b}: requires both after: and marker:")
                continue
            lo, hi = _find_window(text, ctx)
            pos = text.find(after, lo, hi) if lo != -1 else -1
            if pos == -1:
                warnings.append(f"cite block #{idx_b}: anchor after={after!r} not found")
                continue
            ins_at = pos + len(after)
            sep = "" if (after.endswith((" ", "\t")) or marker.startswith((" ", "\t", "["))) else " "
            # Keep space before author-year parens or after English words when appropriate
            if not sep and marker.startswith("(") and not after.endswith(" "):
                sep = " "
            before_snip = text[max(0, pos - 20):min(len(text), ins_at + 20)]
            text = text[:ins_at] + sep + marker + text[ins_at:]
            after_snip = text[max(0, pos - 20):min(len(text), ins_at + len(sep) + len(marker) + 20)]
            tpos = tracked.find(after)
            if tpos != -1:
                ti = tpos + len(after)
                tracked = tracked[:ti] + f"{{++{sep}{marker}++}}" + tracked[ti:]
            ln_no = text.count("\n", 0, pos) + 1
            changes.append({
                "locator": f"L{ln_no}", "action": "insert_citation",
                "before": before_snip, "after": after_snip, "reason": reason,
                "source_id": str(f.get("source_id") or ""), "work_id": str(f.get("work_id") or ""),
            })
        elif kind == "uncite":
            if not args.manuscript:
                continue
            marker = str(f.get("marker") or "").strip()
            ctx = str(f.get("context") or "")
            reason = str(f.get("reason") or "Removed unsupported citation")
            lo, hi = _find_window(text, ctx)
            pos = text.find(marker, lo, hi) if (marker and lo != -1) else -1
            if pos == -1:
                warnings.append(f"uncite block #{idx_b}: marker={marker!r} not found in context")
                continue
            end_p = pos + len(marker)
            start_p = pos - 1 if (pos > 0 and text[pos - 1] == " " and (end_p >= len(text) or text[end_p] in " .,;:!?")) else pos
            before_snip = text[max(0, start_p - 20):min(len(text), end_p + 20)]
            text = text[:start_p] + text[end_p:]
            after_snip = text[max(0, start_p - 20):min(len(text), start_p + 20)]
            tpos = tracked.find(marker)
            if tpos != -1:
                tracked = tracked[:tpos] + f"~~{marker}~~" + tracked[tpos + len(marker):]
            ln_no = text.count("\n", 0, start_p) + 1
            changes.append({
                "locator": f"L{ln_no}", "action": "remove_citation",
                "before": before_snip, "after": after_snip, "reason": reason,
                "source_id": str(f.get("source_id") or ""),
            })
        elif kind == "replace":
            if not args.manuscript:
                continue
            old_m = str(f.get("old_marker") or "").strip()
            new_m = str(f.get("new_marker") or "").strip()
            ctx = str(f.get("context") or "")
            reason = str(f.get("reason") or "Replaced citation marker")
            lo, hi = _find_window(text, ctx)
            pos = text.find(old_m, lo, hi) if (old_m and lo != -1) else -1
            if pos == -1:
                warnings.append(f"replace block #{idx_b}: old_marker={old_m!r} not found")
                continue
            before_snip = text[max(0, pos - 20):min(len(text), pos + len(old_m) + 20)]
            text = text[:pos] + new_m + text[pos + len(old_m):]
            after_snip = text[max(0, pos - 20):min(len(text), pos + len(new_m) + 20)]
            tpos = tracked.find(old_m)
            if tpos != -1:
                tracked = tracked[:tpos] + f"~~{old_m}~~{{++{new_m}++}}" + tracked[tpos + len(old_m):]
            ln_no = text.count("\n", 0, pos) + 1
            changes.append({
                "locator": f"L{ln_no}", "action": "replace_citation",
                "before": before_snip, "after": after_snip, "reason": reason,
                "source_id": str(f.get("source_id") or ""),
            })
        elif kind == "judge":
            cid = str(f.get("citation_id") or bid or f"c{idx_b:04d}")
            ev_lvl = str(f.get("evidence_level") or "not_checked").strip().lower()
            sup = str(f.get("claim_support") or "indeterminate").strip().lower()
            if sup == "supported" and ev_lvl in ("metadata_only", "not_checked"):
                warnings.append(f"judge {cid}: downgraded claim_support from 'supported' to 'indeterminate' because evidence_level={ev_lvl!r}")
                sup = "indeterminate"
            rec: Dict[str, object] = {
                "citation_id": cid,
                "source_id": str(f.get("source_id") or ""),
                "work_id": str(f.get("work_id") or f.get("source_id") or ""),
                "claim_text": str(f.get("claim_text") or ""),
                "claim_support": sup,
                "evidence_level": ev_lvl,
                "source_locator": str(f.get("source_locator") or ""),
                "rationale": str(f.get("rationale") or f.get("note") or ""),
                "action": str(f.get("action") or "kept"),
            }
            for opt in ("manuscript_locator", "new_label", "key"):
                if f.get(opt):
                    rec[opt] = str(f[opt])
            if f.get("occurrence_index") and str(f["occurrence_index"]).isdigit():
                rec["occurrence_index"] = int(str(f["occurrence_index"]))
            judges_by_id[cid] = rec

    if args.manuscript and args.output:
        write_text(args.output, text, force=args.force)
    if args.tracked_diff and args.manuscript:
        write_text(args.tracked_diff, tracked, force=args.force)
    if args.changes:
        write_json(args.changes, {"changes": changes, "warnings": warnings}, force=args.force)
    if args.citation_map:
        write_json(args.citation_map, {"entries": list(judges_by_id.values())}, force=args.force)

    print(json.dumps({
        "applied_changes": len(changes),
        "judge_entries": len(judges_by_id),
        "warnings": warnings,
    }, ensure_ascii=False))
    return 0


def _parse_answers_file(path: Path) -> Dict[str, object]:
    raw = read_text(path).strip()
    if not raw:
        return {}
    if raw.startswith("{"):
        obj = strict_json(raw)
        if not isinstance(obj, dict):
            raise CitationToolError("--answers JSON must be an object")
        return obj
    out: Dict[str, object] = {}
    cur_k: Optional[str] = None
    buf: List[str] = []
    hdr_re = re.compile(r"^(?:===|@@)\s+([A-Za-z_][A-Za-z0-9_.-]*)\s*$")
    has_hdr = any(hdr_re.match(ln) for ln in raw.splitlines())
    if has_hdr:
        for ln in raw.replace("\r\n", "\n").splitlines():
            hm = hdr_re.match(ln)
            if hm:
                if cur_k is not None:
                    v = "\n".join(buf).strip()
                    out[cur_k] = json.loads(v) if (v.startswith("{") or v.startswith("[")) else v
                cur_k = hm.group(1).strip()
                buf = []
            elif cur_k is not None:
                buf.append(ln)
        if cur_k is not None:
            v = "\n".join(buf).strip()
            out[cur_k] = json.loads(v) if (v.startswith("{") or v.startswith("[")) else v
    else:
        for ln in raw.replace("\r\n", "\n").splitlines():
            km = _DEC_KV_RE.match(ln.strip())
            if km:
                k, v = km.group(1).strip(), km.group(2).strip()
                out[k] = json.loads(v) if (v.startswith("{") or v.startswith("[")) else v
    return out


def cmd_assemble(args: argparse.Namespace) -> int:
    """Assemble contract-compliant result.json from delivered artifacts + optional --answers & run contract-check."""
    case = strict_json(read_text(args.case))
    if not isinstance(case, dict):
        raise CitationToolError("case.json must be a JSON object")
    case_id = case.get("case_id", case.get("id"))
    out_root = args.output_root.resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    def _rel(p: Optional[Path]) -> Optional[str]:
        if not p or not p.exists():
            return None
        try:
            return p.resolve().relative_to(out_root).as_posix()
        except ValueError:
            return p.name

    cmap_obj = strict_json(read_text(args.citation_map)) if (args.citation_map and args.citation_map.is_file()) else None
    chg_obj = strict_json(read_text(args.changes)) if (args.changes and args.changes.is_file()) else None
    dedup_obj = strict_json(read_text(args.dedup_report)) if (args.dedup_report and args.dedup_report.is_file()) else None
    answers = _parse_answers_file(args.answers) if (args.answers and args.answers.is_file()) else {}

    artifacts = [x for x in (_rel(args.manuscript), _rel(args.library), _rel(args.citation_map), _rel(args.changes), _rel(args.dedup_report)) if x]
    chg_list = (chg_obj.get("changes") if isinstance(chg_obj, dict) else chg_obj) if chg_obj is not None else []
    cmap_list = (cmap_obj.get("entries") if isinstance(cmap_obj, dict) else cmap_obj) if cmap_obj is not None else []

    schema = contract_schema(case["output_contract"]) if "output_contract" in case else {"properties": {}, "additionalProperties": True}
    props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    st_prop = props.get("status") if isinstance(props.get("status"), dict) else {}
    st_enum = st_prop.get("enum") if isinstance(st_prop.get("enum"), list) else None
    desired_st = str(args.status or answers.get("status") or "complete")
    if st_enum:
        allowed = [str(x) for x in st_enum]
        if desired_st not in allowed:
            for cand in ("complete", "success", "answered", "completed", "partial"):
                if cand in allowed:
                    desired_st = cand
                    break
            else:
                desired_st = allowed[0]

    auto_map: Dict[str, object] = {
        "case_id": case_id,
        "status": desired_st,
        "manuscript_path": _rel(args.manuscript) or "",
        "bibliography_path": _rel(args.library) or "",
        "library_path": _rel(args.library) or "",
        "citation_map": cmap_list,
        "claim_checks": cmap_list,
        "changes": chg_list,
        "change_records": chg_list,
        "change_log": chg_list,
        "dedup_report": dedup_obj or {},
        "sources": [],
        "uncertainty": [],
        "uncertainties": [],
        "artifacts": artifacts,
    }

    res: Dict[str, object] = {}
    if case_id is not None:
        res["case_id"] = case_id
    for k, pdef in props.items():
        if k == "case_id":
            continue
        if k in answers:
            res[k] = answers[k]
        elif k in auto_map:
            res[k] = auto_map[k]
        else:
            t = pdef.get("type") if isinstance(pdef, dict) else None
            t0 = t[0] if isinstance(t, list) and t else t
            res[k] = [] if t0 == "array" else ({} if t0 == "object" else ("" if t0 == "string" else None))
    if schema.get("additionalProperties") is not False:
        for k, v in answers.items():
            if k != "case_id":
                res[k] = v
        for k in ("status", "sources", "uncertainty", "change_records", "artifacts"):
            res.setdefault(k, auto_map[k])

    result_path = out_root / "result.json"
    write_json(result_path, res, force=True)
    report = check_contract(args.case, result_path, out_root, harness_contract=True, report_path=args.report)
    if args.report:
        write_json(args.report, report, force=True)
    unfilled = [k for k in props if k != "case_id" and k not in answers and k not in auto_map and res.get(k) in (None, "", [], {})]
    print(json.dumps({
        "result": str(result_path),
        "status": report["status"],
        "errors": len(report["errors"]),
        "warnings": len(report["warnings"]),
        "unfilled_fields": unfilled,
    }, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", help="Audit manuscript, libraries, duplicates, placement, and citation_map bindings")
    p_audit.add_argument("--manuscript", type=Path, help="Manuscript file (.md/.txt/.tex/.html/.docx)")
    p_audit.add_argument("--library", type=Path, action="append", default=[], help="Reference library (.bib/.ris/.enw/.xml/.nbib/.txt/.json/.csv/.tsv)")
    p_audit.add_argument("--citation-map", type=Path, help="Optional citation_map.json to validate work bindings & coverage")
    p_audit.add_argument("--strict", action="store_true", help="Exit with code 1 if errors or invalid/missing citation_map entries are found")
    p_audit.add_argument("--output", type=Path, required=True)
    p_audit.add_argument("--force", action="store_true")
    p_audit.set_defaults(func=cmd_audit)

    p_ev = sub.add_parser("evidence", help="Index local source papers/abstracts, cross-check local metadata offline, and optionally verify online")
    p_ev.add_argument("--manuscript", type=Path)
    p_ev.add_argument("--library", type=Path, action="append", default=[])
    p_ev.add_argument("--sources", type=Path, action="append", default=[], help="Local source files or directories (PDF/DOCX/TXT/MD/HTML)")
    p_ev.add_argument("--online", action="store_true", help="Optionally query Crossref/arXiv/OpenAlex for DOI/metadata/retraction check (offline-safe)")
    p_ev.add_argument("--timeout", type=float, default=6.0)
    p_ev.add_argument("--max-online", type=int, default=50)
    p_ev.add_argument("--output", type=Path, required=True)
    p_ev.add_argument("--force", action="store_true")
    p_ev.set_defaults(func=cmd_evidence)

    p_dedup = sub.add_parser("dedup", help="Merge verified duplicate records into a canonical library + explainable dedup_report")
    p_dedup.add_argument("--library", type=Path, action="append", required=True)
    p_dedup.add_argument("--merge", action="append", default=[], metavar="DUP=KEPT", help="Explicitly merge duplicate record_id/key/source_id into retained record")
    p_dedup.add_argument("--no-auto", action="store_true", help="Disable automatic safe-cluster merging")
    p_dedup.add_argument("--prefer-lang", choices=("zh", "en"), help="Preferred display language when merging bilingual records")
    p_dedup.add_argument("--output-library", type=Path, help="Optional output path for canonical merged library")
    p_dedup.add_argument("--format", choices=("bibtex", "ris", "endnote", "csl-json", "gbt7714", "gbt7714-ay", "apa7", "ieee", "vancouver"), default="bibtex")
    p_dedup.add_argument("--markup", choices=("markdown", "plain", "html"))
    p_dedup.add_argument("--report", type=Path, required=True)
    p_dedup.add_argument("--force", action="store_true")
    p_dedup.set_defaults(func=cmd_dedup)

    p_fmt = sub.add_parser("format-refs", help="Format or convert reference libraries to standard styles or structured formats")
    p_fmt.add_argument("--library", type=Path, action="append", required=True)
    p_fmt.add_argument("--style", choices=("gbt7714", "gbt7714-ay", "apa7", "ieee", "vancouver", "bibtex", "ris", "endnote", "csl-json"), required=True)
    p_fmt.add_argument("--markup", choices=("markdown", "plain", "html"), help="Italic markup style (defaults by output suffix)")
    p_fmt.add_argument("--order-from", type=Path, help="Optional audit.json or number_map.json to match manuscript first-appearance order")
    p_fmt.add_argument("--output", type=Path, required=True)
    p_fmt.add_argument("--report", type=Path, help="Optional JSON report for missing fields and year suffixes")
    p_fmt.add_argument("--force", action="store_true")
    p_fmt.set_defaults(func=cmd_format_refs)

    p_conv = sub.add_parser("convert-style", help="Atomically convert both in-text citations and reference list between numeric, author-year, and keyed styles")
    p_conv.add_argument("--manuscript", type=Path, required=True)
    p_conv.add_argument("--library", type=Path, action="append", default=[])
    p_conv.add_argument("--to", choices=("gbt7714", "gbt7714-ay", "apa7", "ieee", "vancouver"), required=True)
    p_conv.add_argument("--markup", choices=("markdown", "plain", "html"))
    p_conv.add_argument("--compress", type=int, choices=(0, 2, 3), default=3)
    p_conv.add_argument("--range-dash", choices=("-", "–"), default="-")
    p_conv.add_argument("--output", type=Path, required=True)
    p_conv.add_argument("--report", type=Path, help="Optional style conversion map & change log JSON")
    p_conv.add_argument("--force", action="store_true")
    p_conv.set_defaults(func=cmd_convert_style)

    p_ren = sub.add_parser("renumber", help="Atomically renumber citations & reference list (MD/TXT/HTML/TeX/DOCX) or sync TeX keys")
    p_ren.add_argument("--manuscript", type=Path, required=True)
    p_ren.add_argument("--output", type=Path, required=True)
    p_ren.add_argument("--mapping", type=Path, required=True)
    p_ren.add_argument("--uncited", choices=("error", "keep", "drop"), default="error")
    p_ren.add_argument("--merge-label", action="append", default=[], metavar="DUP=KEPT")
    p_ren.add_argument("--key-merge", action="append", default=[], metavar="DUP_KEY=KEPT_KEY")
    p_ren.add_argument("--no-reorder-bibitems", action="store_true")
    p_ren.add_argument("--compress", type=int, choices=(0, 2, 3), default=3, help="Min consecutive run length to compress (3 -> 1-3, 2 -> 1-2, 0 -> no ranges)")
    p_ren.add_argument("--range-dash", choices=("-", "–"), default="-")
    p_ren.add_argument("--bare-superscript", action="store_true", help="Also synchronize unbracketed DOCX superscript numeric citations (guarded against units/exponents)")
    p_ren.add_argument("--force", action="store_true")
    p_ren.set_defaults(func=cmd_renumber)

    p_snap = sub.add_parser("snapshot", help="Hash input files into a SHA-256 manifest")
    p_snap.add_argument("--output", type=Path, required=True)
    p_snap.add_argument("--force", action="store_true")
    p_snap.add_argument("inputs", type=Path, nargs="+")
    p_snap.set_defaults(func=cmd_snapshot)

    p_cc = sub.add_parser("contract-check", help="Validate result.json against case output_contract")
    p_cc.add_argument("--case", type=Path, required=True)
    p_cc.add_argument("--result", type=Path, required=True)
    p_cc.add_argument("--output-root", type=Path, required=True)
    p_cc.add_argument("--report", type=Path, required=True)
    p_cc.add_argument("--harness-contract", action="store_true")
    p_cc.add_argument("--force", action="store_true")
    p_cc.set_defaults(func=cmd_contract)

    p_dec = sub.add_parser("apply-decisions", help="Apply zero-escape === cite/uncite/replace/judge blocks to manuscript and emit tracked diff, changes.json, citation_map.json")
    p_dec.add_argument("--decisions", type=Path, action="append", required=True, help="Zero-escape === decision block file(s)")
    p_dec.add_argument("--manuscript", type=Path, help="Input manuscript file (.md/.txt/.tex/.html)")
    p_dec.add_argument("--output", type=Path, help="Edited clean manuscript output path")
    p_dec.add_argument("--tracked-diff", type=Path, help="Optional tracked-changes inline diff output path")
    p_dec.add_argument("--changes", type=Path, help="Optional structured changes.json output path")
    p_dec.add_argument("--citation-map", type=Path, help="Optional citation_map.json output path")
    p_dec.add_argument("--force", action="store_true")
    p_dec.set_defaults(func=cmd_apply_decisions)

    p_asm = sub.add_parser("assemble", help="Assemble contract-compliant result.json from delivered artifacts + optional --answers and run harness contract-check")
    p_asm.add_argument("--case", type=Path, required=True)
    p_asm.add_argument("--output-root", type=Path, required=True)
    p_asm.add_argument("--manuscript", type=Path)
    p_asm.add_argument("--library", type=Path)
    p_asm.add_argument("--citation-map", type=Path)
    p_asm.add_argument("--changes", type=Path)
    p_asm.add_argument("--dedup-report", type=Path)
    p_asm.add_argument("--answers", type=Path, help="Optional JSON or === block / key:value file for custom output_contract fields")
    p_asm.add_argument("--status", default=None)
    p_asm.add_argument("--report", type=Path, help="Optional contract_check.json report path")
    p_asm.add_argument("--force", action="store_true")
    p_asm.set_defaults(func=cmd_assemble)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        inputs: List[Path] = []
        for key in ("manuscript", "library", "inputs", "case", "result", "citation_map", "order_from"):
            val = getattr(args, key, None)
            if isinstance(val, Path):
                inputs.append(val.resolve())
            elif isinstance(val, list):
                inputs.extend(p.resolve() for p in val if isinstance(p, Path))
        outputs = [
            getattr(args, key).resolve()
            for key in ("output", "output_library", "mapping", "report")
            if isinstance(getattr(args, key, None), Path)
        ]
        if len(outputs) != len(set(outputs)) or any(p in inputs for p in outputs):
            raise CitationToolError("Output paths must be distinct and must never overwrite input files.")
        code = args.func(args)
        return int(code) if code is not None else 0
    except CitationToolError as exc:
        print(f"citation_manager: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
