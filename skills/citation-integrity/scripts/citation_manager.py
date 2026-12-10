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
from citlib.contract import check_contract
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
