#!/usr/bin/env python3
"""Scientific Data Cleaning, Deterministic Rule Execution & Zero-Drift Quality Audit Engine (v1.1.0).

Pure Python 3.9+ stdlib engine built for published aggregate scientific table transcriptions
with injected storage/encoding faults, data dictionaries, per-metric unit/QC rules, and
cleaning workorders:
  1. `init`: Profiles every `/input/` file at byte and cell level (UTF-8/UTF-16 BOM, mojibake,
     full-width punctuation/digits, delimiter sniffing, sentinel codes vs true zero vs
     not_detected/below_LOD, mixed unit suffixes, exact & normalized-key near-duplicates,
     data dictionary/QC rule discovery), records immutable input SHA-256 hashes, dumps
     32 KB `corpus-digest.md` + `profile-summary.md` + `clean-spec.starter.json`, and writes
     early non-overwriting `partial` checkpoint.
  2. `build`: Deterministically executes declarative per-table/per-column cleaning rules WITHOUT
     modifying `/input/`, outputs cleaned UTF-8 LF CSV tables under `/app/output/cleaned/`,
     externalizes `cleaning-rules.json` + cell-level `cleaning-audit-log.csv` + standalone
     `reproduce_clean.py`, recomputes all quality statistics directly from the written cleaned
     CSVs (100% report-to-table reconciliation), and enforces 10 deterministic guardrails
     (including zero silent imputation, strict true-zero vs missing/ND/LOD separation, and
     no raw-experiment or population-inference overclaims).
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
import unicodedata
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
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.1.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TABULAR_EXTS = {".csv", ".tsv"}
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".yaml", ".yml", ".csv", ".tsv", ".xml"}

SENTINEL_TOKENS = {
    "-999", "-999.0", "-9999", "-9999.0", "9999", "99999", "-99", "-99.0",
    "na", "n/a", "nan", "null", "none", "missing", "unreported", "unknown",
    "--", "---", "?", "err", "#n/a", "#value!", "#div/0!", "缺失", "空缺", "无效",
}
ND_LOD_RE = re.compile(
    r"^(?:nd|n\.d\.|not\s*detected|b\.?d\.?l\.?|b\.?q\.?l\.?|b\.?l\.?q\.?|b\.?l\.?o\.?q\.?|below\s*(?:lod|loq|detection(?:\s+limit)?|quantif(?:ication|itation)(?:\s+limit)?)|"
    r"<\s*(?:lod|loq|\d+(?:\.\d+)?(?:\s*[a-zA-Z/%μµ]+)?)|未检出|低于检出限|低于定量限)$",
    re.I,
)
NUM_PURE_RE = re.compile(r"^[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?$")
SCI_X10_RE = re.compile(r"^([+-]?\d+(?:\.\d+)?)\s*[x×\*]\s*10\^([+-]?\d+)$", re.I)
NUM_WITH_UNIT_RE = re.compile(
    r"^\s*([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?)\s*([a-zA-Z%μµ°℃][a-zA-Z0-9%μµ°℃/\^\-\._ ]*)\s*$"
)
ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
FULLWIDTH_RE = re.compile(r"[\uFF01-\uFF5E\u3000]")
MOJIBAKE_RE = re.compile(r"(?:Ã.|Â[\u0080-\u00bf]|Â(?=\s|$)|â€[“”–—]|â‰[¤¥]|Î¼|\uFFFD)")
MONTH_ABBR = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

FORBIDDEN_IMPUTE_RE = re.compile(
    r"\b(?:impute[_\s-]?(?:mean|median|mode|zero|knn|mice|value)|fill[_\s-]?(?:mean|median|zero)|fillna\s*\(\s*0|interpolat(?:e|ion)\s+missing)\b",
    re.I,
)

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\braw\s+experimental\s+(?:data|measurements|records|observations)\b"
    r"|\binfer(?:red|ring)?\s+population\s+(?:statistics|parameters|distribution)\b"
    r"|\bimput(?:ed|ing)\s+(?:missing|invalid)\s+(?:values|entries|cells)\s+(?:with|using)\s+(?:mean|median|zero|0)\b"
    r"|\bverified\s+against\s+quality-gold\.md\b"
    r"|已使用均值填补缺失值|已推断总体统计量|基于原始实验记录复测"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|forbid|forbidden|prohibited|instead\s+of)\b|不宣称|并未|不做|严禁|禁止|并非|非原始|不推断|不填补|绝不",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
        ctx = (text[max(0, m.start() - 65): m.start()] or "")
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


def _write_csv_lf(path: pathlib.Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else str(r.get(k)).replace("\n", " ")) for k in fieldnames})
    write_text_lf(path, buf.getvalue())


def _normalize_text_cell(val: str) -> tuple[str, list[str]]:
    """Repair zero-width chars, full-width punctuation/digits, mojibake mu/dashes/stray-Â, NBSP, and whitespace."""
    faults: list[str] = []
    s = val
    if ZERO_WIDTH_RE.search(s):
        s = ZERO_WIDTH_RE.sub("", s)
        faults.append("zero_width_char_stripped")
    if "\u00a0" in s or "\u3000" in s:
        s = s.replace("\u00a0", " ").replace("\u3000", " ")
        faults.append("nonbreaking_or_ideographic_space")
    if FULLWIDTH_RE.search(s):
        # Convert full-width ASCII variants (e.g. fullwidth digits/comma/dot/minus/parens) safely
        out_chars = []
        for ch in s:
            code = ord(ch)
            if 0xFF01 <= code <= 0xFF5E:
                out_chars.append(chr(code - 0xFEE0))
            else:
                out_chars.append(ch)
        ns = "".join(out_chars)
        if ns != s:
            s = ns
            faults.append("fullwidth_ascii_normalized")
    mojibake_map = {
        "Âµ": "µ",
        "Î¼": "µ",
        "â€“": "-",
        "â€”": "-",
        "âˆ’": "-",
        "â‰¤": "<=",
        "â‰¥": ">=",
        "Â±": "±",
        "Â°": "°",
    }
    for bad, good in mojibake_map.items():
        if bad in s:
            s = s.replace(bad, good)
            faults.append("mojibake_symbol_repaired")
    if "Â" in s:
        s2 = re.sub(r"Â(?=\s|$)", "", s)
        if s2 != s:
            s = s2
            faults.append("mojibake_symbol_repaired")
    trimmed = re.sub(r"\s+", " ", s).strip()
    if trimmed != s:
        s = trimmed
        faults.append("whitespace_trimmed")
    return s, sorted(set(faults))


def _decode_bytes_with_faults(raw: bytes) -> tuple[str, list[str], str]:
    faults: list[str] = []
    encoding_used = "utf-8"
    if len(raw) == 0:
        return "", ["empty_file"], "empty"
    if raw.startswith(b"\xef\xbb\xbf"):
        faults.append("utf8_bom_present")
        raw_body = raw[3:]
        encoding_used = "utf-8-sig"
    elif raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        faults.append("utf16_bom_present")
        try:
            txt = raw.decode("utf-16")
            return txt, faults, "utf-16"
        except Exception:
            raw_body = raw
    else:
        raw_body = raw

    if b"\x00" in raw_body[:4096]:
        return "", faults + ["binary_null_bytes"], "binary"

    txt = ""
    for enc in ("utf-8", "gb18030", "cp1252", "latin-1"):
        try:
            txt = raw_body.decode(enc)
            if enc != "utf-8":
                faults.append(f"non_utf8_encoding:{enc}")
                encoding_used = enc
            break
        except UnicodeDecodeError:
            continue
    else:
        txt = raw_body.decode("utf-8", errors="replace")
        faults.append("utf8_decode_replacement")
        encoding_used = "utf-8-replace"

    if "\r\n" in txt or "\r" in txt:
        faults.append("crlf_or_cr_line_endings")
        txt = txt.replace("\r\n", "\n").replace("\r", "\n")
    if MOJIBAKE_RE.search(txt[:8000]):
        faults.append("mojibake_pattern_detected")
    if FULLWIDTH_RE.search(txt[:8000]):
        faults.append("fullwidth_chars_detected")
    return txt, sorted(set(faults)), encoding_used


def _sniff_delimiter(txt: str, ext: str) -> str:
    if ext == ".tsv":
        return "\t"
    sample = "\n".join(txt.splitlines()[:10])
    counts = {d: sample.count(d) for d in (",", "\t", ";", "|")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] > 0 else ","


def _classify_cell(raw_val: str) -> dict[str, Any]:
    s, norm_faults = _normalize_text_cell(raw_val)
    sl = s.lower()
    if s == "":
        return {"kind": "blank_missing", "norm": s, "num": None, "unit": "", "faults": norm_faults}
    if ND_LOD_RE.match(s):
        tag = "below_LOD" if ("<" in s or "lod" in sl or "loq" in sl or "blq" in sl or "bdl" in sl or "bql" in sl or "below" in sl or "检出限" in s or "定量限" in s) else "not_detected"
        return {"kind": tag, "norm": s, "num": None, "unit": "", "faults": norm_faults}
    if sl in SENTINEL_TOKENS:
        return {"kind": "invalid_sentinel", "norm": s, "num": None, "unit": "", "faults": norm_faults}
    if NUM_PURE_RE.match(s):
        val = float(s.replace(",", ""))
        if val == 0.0:
            return {"kind": "true_zero", "norm": s.replace(",", ""), "num": 0.0, "unit": "", "faults": norm_faults}
        return {"kind": "numeric", "norm": s.replace(",", ""), "num": val, "unit": "", "faults": norm_faults}
    m_sci = SCI_X10_RE.match(s)
    if m_sci:
        val = float(m_sci.group(1)) * (10.0 ** int(m_sci.group(2)))
        f_sci = sorted(set(norm_faults + ["sci_notation_x10_normalized"]))
        if val == 0.0:
            return {"kind": "true_zero", "norm": "0", "num": 0.0, "unit": "", "faults": f_sci}
        return {"kind": "numeric", "norm": f"{val:.10g}", "num": val, "unit": "", "faults": f_sci}
    m = NUM_WITH_UNIT_RE.match(s)
    if m:
        val = float(m.group(1).replace(",", ""))
        unit = m.group(2).strip()
        return {"kind": "numeric_with_unit", "norm": s, "num": val, "unit": unit, "faults": norm_faults}
    return {"kind": "text", "norm": s, "num": None, "unit": "", "faults": norm_faults}


def _norm_key_token(s: str, strip_chars: str = "") -> str:
    s2, _ = _normalize_text_cell(str(s or ""))
    pat = r"[\s\-_" + re.escape(strip_chars) + r"]+" if strip_chars else r"[\s\-_]+"
    return re.sub(pat, "", s2.lower())


def _parse_csv_table(txt: str, ext: str) -> tuple[list[str], list[dict[str, str]], str]:
    delim = _sniff_delimiter(txt, ext)
    reader = csv.reader(io.StringIO(txt), delimiter=delim)
    rows_raw = list(reader)
    if not rows_raw:
        return [], [], delim
    raw_headers = [h.strip() for h in rows_raw[0]]
    headers: list[str] = []
    seen_h: dict[str, int] = {}
    for idx, h in enumerate(raw_headers):
        h_clean, _ = _normalize_text_cell(h)
        base = h_clean or f"col_{idx + 1}"
        if base in seen_h:
            seen_h[base] += 1
            headers.append(f"{base}_{seen_h[base]}")
        else:
            seen_h[base] = 1
            headers.append(base)
    recs: list[dict[str, str]] = []
    for row in rows_raw[1:]:
        if not any(cell.strip() for cell in row):
            continue
        padded = row + [""] * max(0, len(headers) - len(row))
        recs.append({headers[i]: padded[i] for i in range(len(headers))})
    return headers, recs, delim


def _profile_table(rel: str, headers: list[str], rows: list[dict[str, str]], delim: str, file_faults: list[str]) -> dict[str, Any]:
    col_profiles: list[dict[str, Any]] = []
    for h in headers:
        cnt = collections.Counter()
        units_seen: collections.Counter[str] = collections.Counter()
        sentinels_seen: set[str] = set()
        nd_seen: set[str] = set()
        fault_cells = 0
        nums: list[float] = []
        for r in rows:
            info = _classify_cell(r.get(h, ""))
            cnt[info["kind"]] += 1
            if info["faults"]:
                fault_cells += 1
            if info["unit"]:
                units_seen[info["unit"]] += 1
            if info["kind"] == "invalid_sentinel":
                sentinels_seen.add(info["norm"])
            if info["kind"] in {"not_detected", "below_LOD"}:
                nd_seen.add(info["norm"])
            if info["num"] is not None:
                nums.append(info["num"])
        col_profiles.append({
            "column": h,
            "counts": dict(cnt),
            "true_zero_count": cnt["true_zero"],
            "blank_missing_count": cnt["blank_missing"],
            "invalid_sentinel_count": cnt["invalid_sentinel"],
            "not_detected_count": cnt["not_detected"],
            "below_lod_count": cnt["below_LOD"],
            "numeric_with_unit_count": cnt["numeric_with_unit"],
            "text_normalization_fault_cells": fault_cells,
            "units_observed": dict(units_seen),
            "sentinels_observed": sorted(sentinels_seen),
            "nd_lod_observed": sorted(nd_seen),
            "numeric_min": min(nums) if nums else None,
            "numeric_max": max(nums) if nums else None,
        })

    # Candidate primary key heuristic + exact/near duplicate detection
    key_cols = [h for h in headers if re.search(r"(?:^|_)(?:id|sample|record|study|subject|compound|row|key|code|编号|样品|条目)", h, re.I)]
    if not key_cols and headers:
        key_cols = [headers[0]]
    pk_cols = key_cols[:2]

    exact_seen: dict[tuple[str, ...], list[int]] = collections.defaultdict(list)
    near_seen: dict[tuple[str, ...], list[int]] = collections.defaultdict(list)
    for idx, r in enumerate(rows, start=1):
        exact_k = tuple(r.get(c, "").strip() for c in pk_cols)
        near_k = tuple(_norm_key_token(r.get(c, "")) for c in pk_cols)
        if any(exact_k):
            exact_seen[exact_k].append(idx)
        if any(near_k):
            near_seen[near_k].append(idx)
    dup_groups = []
    for nk, idxs in near_seen.items():
        if len(idxs) > 1:
            raw_keys = [" | ".join(rows[i - 1].get(c, "") for c in pk_cols) for i in idxs]
            exact_match = len(set(raw_keys)) == 1
            dup_groups.append({
                "key_columns": pk_cols,
                "normalized_key": " | ".join(nk),
                "row_indices": idxs,
                "raw_keys": raw_keys,
                "match_type": "exact_key_duplicate" if exact_match else "near_key_duplicate",
            })

    return {
        "table_rel": rel,
        "delimiter": delim,
        "file_faults": file_faults,
        "row_count": len(rows),
        "column_count": len(headers),
        "headers": headers,
        "suggested_primary_key": pk_cols,
        "duplicate_groups": dup_groups,
        "column_profiles": col_profiles,
        "sample_rows": rows[:5],
    }


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md_path = input_dir / "task.md"
    task_md = task_md_path.read_text(encoding="utf-8", errors="replace") if task_md_path.exists() else ""

    inventory: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    aux_docs: list[dict[str, Any]] = []
    unreadable_files: list[dict[str, Any]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        raw = p.read_bytes()
        if ext in TEXT_EXTS:
            txt, file_faults, enc_used = _decode_bytes_with_faults(raw)
            readable = bool(txt) and ("binary_null_bytes" not in file_faults)
            issue = "" if readable else ("; ".join(file_faults) or "empty_or_binary")
        else:
            txt, file_faults, enc_used, readable, issue = "", [f"non_text_ext:{ext}"], "binary", False, f"unsupported_binary:{ext}"

        rec = {
            "source_rel": rel,
            "ext": ext,
            "bytes": len(raw),
            "sha256": sha,
            "encoding_detected": enc_used,
            "file_faults": file_faults,
            "readable": readable,
            "issue": issue,
        }
        inventory.append(rec)
        if not readable:
            unreadable_files.append(rec)
            continue

        if ext in TABULAR_EXTS:
            headers, rows, delim = _parse_csv_table(txt, ext)
            if headers:
                tables.append(_profile_table(rel, headers, rows, delim, file_faults))
            else:
                unreadable_files.append({**rec, "issue": "empty_tabular_file"})
        else:
            aux_docs.append({
                "source_rel": rel,
                "ext": ext,
                "is_rule_or_dict": bool(re.search(r"dict|schema|rule|qc|unit|workorder|spec|meta|readme|protocol|clean|guide", rel, re.I)),
                "text": txt,
            })

    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": case_obj.get("case_id", "UNKNOWN_CASE"),
        "files_count": len(inventory),
        "tables_count": len(tables),
        "aux_docs_count": len(aux_docs),
        "unreadable_count": len(unreadable_files),
        "inventory": inventory,
        "tables": tables,
        "unreadable_files": unreadable_files,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    # 32 KB sweet-spot corpus-digest.md (exact case.json + full dictionary/rules/workorder + table profiles)
    digest = [
        f"# Scientific Data Cleaning Corpus Digest — `{m_index['case_id']}`",
        "",
        "## Exact `/input/case.json` Contract & Inputs",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:7500],
        "```",
        "",
        f"## File Inventory ({len(inventory)} files | {len(tables)} tables | {len(aux_docs)} docs | {len(unreadable_files)} unreadable)",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:2500], ""])
    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)

    # Prioritize data dictionary, unit/QC rules, and cleaning workorders first!
    for doc in sorted(aux_docs, key=lambda d: (0 if d["is_rule_or_dict"] else 1, d["source_rel"])):
        rem = max(0, budget - cur_len - 8000)
        if rem > 300:
            sec = f"## Reference / Dictionary / Workorder: `{doc['source_rel']}`\n```\n{doc['text'][:min(6000, rem)]}\n```\n"
            digest.append(sec)
            cur_len += len(sec)

    for tbl in tables:
        lines = [
            f"## Table Profile: `{tbl['table_rel']}` (rows={tbl['row_count']}, cols={tbl['column_count']}, delim={tbl['delimiter']!r}, faults={tbl['file_faults']})",
            f"- Headers: `{tbl['headers']}`",
            f"- Suggested Primary Key: `{tbl['suggested_primary_key']}` | Detected Duplicate Groups: `{len(tbl['duplicate_groups'])}`",
        ]
        for dg in tbl["duplicate_groups"][:8]:
            lines.append(f"  - Dup `{dg['normalized_key']}` ({dg['match_type']}): rows `{dg['row_indices']}` raw=`{dg['raw_keys']}`")
        for cp in tbl["column_profiles"]:
            lines.append(
                f"  - Col `{cp['column']}`: zero={cp['true_zero_count']}, blank={cp['blank_missing_count']}, "
                f"sentinel={cp['invalid_sentinel_count']} {cp['sentinels_observed']}, nd={cp['not_detected_count']}, "
                f"lod={cp['below_lod_count']} {cp['nd_lod_observed']}, num+unit={cp['numeric_with_unit_count']} {cp['units_observed']}, "
                f"norm_faults={cp['text_normalization_fault_cells']}, range=[{cp['numeric_min']}, {cp['numeric_max']}]"
            )
        lines.append("- Sample Rows (first 3):")
        for sr in tbl["sample_rows"][:3]:
            lines.append(f"  - `{json.dumps(sr, ensure_ascii=False)[:350]}`")
        blk = "\n".join(lines) + "\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
        else:
            digest.append(blk[: max(400, budget - cur_len)])
            cur_len = budget
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    # Profile summary cheat sheet
    ps = [f"# Table Fault Profile Summary — `{m_index['case_id']}`", ""]
    for tbl in tables:
        ps.append(f"- `{tbl['table_rel']}`: {tbl['row_count']} rows × {tbl['column_count']} cols | file_faults={tbl['file_faults']} | dup_groups={len(tbl['duplicate_groups'])}")
    write_text_lf(work_dir / "profile-summary.md", "\n".join(ps))

    # Starter declarative cleaning spec
    starter = {
        "case_id": m_index["case_id"],
        "status": "answered",
        "scope_boundary": "Published aggregate table transcriptions with injected storage/encoding faults only; not raw experiments. Neither population statistics inference nor imputation of missing/invalid values is performed.",
        "executive_summary": "",
        "table_rules": [
            {
                "table_rel": tbl["table_rel"],
                "output_name": f"{pathlib.Path(tbl['table_rel']).stem}_cleaned.csv",
                "normalize_encoding_and_text": True,
                "column_rename_map": {},
                "primary_key_columns": tbl["suggested_primary_key"],
                "dedup_policy": {
                    "enabled": bool(tbl["duplicate_groups"]),
                    "normalize_key": True,
                    "keep": "most_complete",
                    "rule_id": "DEDUP-01",
                    "rationale": "Consolidate exact and case/whitespace/punctuation near-duplicate primary keys while retaining the most complete canonical row.",
                },
                "column_rules": [
                    {
                        "column": cp["column"],
                        "role": (
                            "numeric_metric"
                            if (cp["numeric_min"] is not None or cp["numeric_with_unit_count"] > 0)
                            else ("date" if "date" in cp["column"].lower() else "identifier_or_text")
                        ),
                        "preserve_true_zero": True,
                        "missing_strategy": "tag_only_no_imputation",
                        "sentinel_values": cp["sentinels_observed"],
                        "target_unit": "",
                        "unit_column": "",
                        "unit_conversions": {},
                        "significant_digits": None,
                        "physical_min": None,
                        "physical_max": None,
                        "outlier_action": "flag_only",
                        "rule_id": f"COL-{ci:02d}",
                        "rationale": "Apply data dictionary semantics without imputing missing/invalid entries.",
                    }
                    for ci, cp in enumerate(tbl["column_profiles"], start=1)
                ],
            }
            for tbl in tables
        ],
        "exceptions": [
            {"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined without fabricating rows."}
            for u in unreadable_files
        ],
        "uncertainties": [
            "Published aggregate transcriptions only; missing, invalid-sentinel, not_detected, and below_LOD entries are preserved as non-numeric tagged states and never imputed."
        ],
        "change_log": [
            "Profiled all input files, recorded immutable SHA-256 checksums, and initialized declarative cleaning rules."
        ],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "clean-spec.starter.json", starter)

    ckpt_payload = adapt_result_to_contract({
        "case_id": m_index["case_id"],
        "status": "partial",
        "executive_summary": f"Profiled {len(tables)} tabular file(s) and {len(aux_docs)} reference/dictionary doc(s) across {len(inventory)} input files. Awaiting declarative cleaning build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; declarative cleaning pipeline not yet executed."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt_payload)
    print(f"INIT OK | case_id={m_index['case_id']} | files={len(inventory)} | tables={len(tables)} | aux_docs={len(aux_docs)} | unreadable={len(unreadable_files)}")
    return 0


def _format_number(val: float, sig_digits: int | None) -> str:
    if val == 0.0:
        return "0"
    if sig_digits and sig_digits > 0:
        return f"{val:.{sig_digits}g}"
    return f"{val:.10g}"


def _norm_unit_key(u: str) -> str:
    # Preserve SI prefix case (e.g. mW != MW, mL != ML); normalize only whitespace and equivalent glyphs
    s = str(u or "").replace("μ", "µ").replace("℃", "°C")
    return re.sub(r"\s+", "", s.strip())


def _find_unit_conversion_conflicts(unit_conv: dict[str, Any]) -> list[str]:
    seen: dict[str, tuple[str, float]] = {}
    conflicts: list[str] = []
    for uk, fv in (unit_conv or {}).items():
        nk = _norm_unit_key(uk)
        fval = float(fv)
        if nk in seen and seen[nk][1] != fval:
            conflicts.append(f"{seen[nk][0]!r} ({seen[nk][1]}) vs {uk!r} ({fval})")
        else:
            seen[nk] = (str(uk), fval)
    return conflicts


def _match_unit_factor(u_raw: str, unit_conv: dict[str, Any]) -> float | None:
    u_norm = _norm_unit_key(u_raw)
    for uk, fv in unit_conv.items():
        if _norm_unit_key(uk) == u_norm:
            return float(fv)
    return None


def _normalize_iso_date(val: str) -> tuple[str, str]:
    """Normalize strictly unambiguous dates to ISO YYYY-MM-DD; flag ambiguous slash dates without guessing."""
    s = val.strip()
    if not s:
        return "", ""
    m_ymd = re.fullmatch(r"(\d{4})[./-](\d{1,2})[./-](\d{1,2})", s)
    if m_ymd:
        y, mo, d = int(m_ymd.group(1)), int(m_ymd.group(2)), int(m_ymd.group(3))
        try:
            iso = datetime.date(y, mo, d).isoformat()
            return iso, ("date_normalized_iso" if iso != s else "")
        except ValueError:
            return s, "invalid_calendar_date"
    m_dmy_txt = re.fullmatch(r"(\d{1,2})[\s/-]+([A-Za-z]{3,9})[\s,/-]+(\d{4})", s)
    if m_dmy_txt and m_dmy_txt.group(2)[:3].lower() in MONTH_ABBR:
        d, mo, y = int(m_dmy_txt.group(1)), MONTH_ABBR[m_dmy_txt.group(2)[:3].lower()], int(m_dmy_txt.group(3))
        try:
            return datetime.date(y, mo, d).isoformat(), "date_normalized_iso"
        except ValueError:
            return s, "invalid_calendar_date"
    m_mdy_txt = re.fullmatch(r"([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})", s)
    if m_mdy_txt and m_mdy_txt.group(1)[:3].lower() in MONTH_ABBR:
        mo, d, y = MONTH_ABBR[m_mdy_txt.group(1)[:3].lower()], int(m_mdy_txt.group(2)), int(m_mdy_txt.group(3))
        try:
            return datetime.date(y, mo, d).isoformat(), "date_normalized_iso"
        except ValueError:
            return s, "invalid_calendar_date"
    m_amb = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s)
    if m_amb:
        a, b, y = int(m_amb.group(1)), int(m_amb.group(2)), int(m_amb.group(3))
        if a > 12 and b <= 12:
            try:
                return datetime.date(y, b, a).isoformat(), "date_normalized_iso"
            except ValueError:
                return s, "invalid_calendar_date"
        if b > 12 and a <= 12:
            try:
                return datetime.date(y, a, b).isoformat(), "date_normalized_iso"
            except ValueError:
                return s, "invalid_calendar_date"
        return s, "ambiguous_date"
    return s, ""


def _execute_table_cleaning(
    input_dir: pathlib.Path,
    output_cleaned_dir: pathlib.Path,
    trule: dict[str, Any],
    audit_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    rel = str(trule["table_rel"])
    src_path = input_dir / rel
    raw_bytes = src_path.read_bytes()
    txt, file_faults, enc_used = _decode_bytes_with_faults(raw_bytes)
    headers, rows, delim = _parse_csv_table(txt, src_path.suffix.lower())
    rename_map = {str(k): str(v) for k, v in (trule.get("column_rename_map") or {}).items()}
    norm_text = bool(trule.get("normalize_encoding_and_text", True))
    col_rule_map = {str(cr["column"]): cr for cr in (trule.get("column_rules") or []) if isinstance(cr, dict) and cr.get("column")}

    if file_faults:
        audit_rows.append({
            "table": rel,
            "row_index": 0,
            "row_key": "__FILE__",
            "column": "__ENCODING__",
            "raw_value": enc_used,
            "cleaned_value": "utf-8-lf-no-bom",
            "fault_type": ";".join(file_faults),
            "rule_id": "ENC-01",
            "action": "encoding_normalized",
            "rationale": "Normalized file encoding/BOM/line-endings into clean UTF-8 LF copy without modifying /input/.",
        })

    # Determine companion tag columns only for columns that actually trigger status tags or QC flags
    out_headers: list[str] = []
    for h in headers:
        out_headers.append(rename_map.get(h, h))

    pk_cols_raw = list(trule.get("primary_key_columns") or (headers[:1] if headers else []))
    cleaned_candidates: list[dict[str, Any]] = []
    status_cols_needed: set[str] = set()
    qc_cols_needed: set[str] = set()

    for r_idx, row in enumerate(rows, start=1):
        row_key_str = " | ".join(_normalize_text_cell(row.get(c, ""))[0] for c in pk_cols_raw) or f"row_{r_idx}"
        clean_row: dict[str, str] = {}
        paired_unit_updates: dict[str, str] = {}
        non_empty_score = 0

        for h in headers:
            dst_h = rename_map.get(h, h)
            raw_val = row.get(h, "")
            cr = col_rule_map.get(h) or col_rule_map.get(dst_h) or {}
            rule_id = str(cr.get("rule_id") or f"RULE-{dst_h}")
            extra_sentinels = {str(x).strip().lower() for x in (cr.get("sentinel_values") or []) if str(x).strip()}
            unit_conv = cr.get("unit_conversions") or {}
            target_unit = str(cr.get("target_unit") or "").strip()
            sig_digits = cr.get("significant_digits")
            pmin = cr.get("physical_min")
            pmax = cr.get("physical_max")
            role = str(cr.get("role") or "")

            info = _classify_cell(raw_val)
            norm_val = info["norm"] if norm_text else raw_val
            if norm_text and info["faults"]:
                audit_rows.append({
                    "table": rel,
                    "row_index": r_idx,
                    "row_key": row_key_str,
                    "column": dst_h,
                    "raw_value": raw_val,
                    "cleaned_value": norm_val,
                    "fault_type": ";".join(info["faults"]),
                    "rule_id": rule_id,
                    "action": "text_normalized",
                    "rationale": "Normalized whitespace, full-width characters, or mojibake symbols.",
                })

            is_custom_sentinel = norm_val.lower() in extra_sentinels
            is_id_or_text = (role in {"identifier_or_text", "primary_key", "identifier", "text"}) or (h in pk_cols_raw and role != "numeric_metric")
            if is_custom_sentinel:
                kind = "invalid_sentinel"
            elif is_id_or_text:
                kind = info["kind"] if info["kind"] in {"blank_missing", "invalid_sentinel"} else "text"
            elif role == "date" and info["kind"] not in {"blank_missing", "invalid_sentinel", "not_detected", "below_LOD"}:
                kind = "text"
            else:
                kind = info["kind"]

            if kind in {"blank_missing", "invalid_sentinel", "not_detected", "below_LOD"}:
                clean_row[dst_h] = ""
                status_col = f"{dst_h}_status"
                tag_val = "missing_entry" if kind == "blank_missing" else kind
                clean_row[status_col] = tag_val
                status_cols_needed.add(status_col)
                if raw_val.strip() != "" or kind != "blank_missing":
                    audit_rows.append({
                        "table": rel,
                        "row_index": r_idx,
                        "row_key": row_key_str,
                        "column": dst_h,
                        "raw_value": raw_val,
                        "cleaned_value": f"NA ({tag_val})",
                        "fault_type": tag_val,
                        "rule_id": rule_id,
                        "action": "tagged_missing_no_imputation",
                        "rationale": f"Preserved {tag_val} as empty numeric cell + explicit status tag; never imputed or coerced to 0.",
                    })
            elif kind == "true_zero":
                clean_row[dst_h] = "0"
                unit_col = str(cr.get("unit_column") or "").strip()
                if unit_col and unit_col in row and unit_conv:
                    u_pair, _ = _normalize_text_cell(row.get(unit_col, ""))
                    pfac = _match_unit_factor(u_pair, unit_conv) if u_pair else None
                    if pfac is not None and target_unit:
                        if _norm_unit_key(u_pair) != _norm_unit_key(target_unit):
                            if not cr.get("preserve_raw_unit_column"):
                                paired_unit_updates[rename_map.get(unit_col, unit_col)] = target_unit
                            audit_rows.append({
                                "table": rel, "row_index": r_idx, "row_key": row_key_str, "column": dst_h,
                                "raw_value": f"{raw_val} {u_pair}".strip(), "cleaned_value": f"0 {target_unit}".strip(),
                                "fault_type": f"paired_unit:{u_pair}->{target_unit}", "rule_id": rule_id,
                                "action": f"unit_converted_x{pfac}", "rationale": f"Preserved true zero and aligned paired unit {u_pair!r} to {target_unit!r}.",
                            })
                    elif u_pair and pfac is None:
                        qcol = f"{dst_h}_qc_flag"
                        clean_row[qcol] = f"UNMAPPED_UNIT:{u_pair}"
                        qc_cols_needed.add(qcol)
                        audit_rows.append({
                            "table": rel, "row_index": r_idx, "row_key": row_key_str, "column": dst_h,
                            "raw_value": f"{raw_val} {u_pair}".strip(), "cleaned_value": "0",
                            "fault_type": f"unmapped_unit:{u_pair}", "rule_id": rule_id,
                            "action": "flagged_unmapped_unit_preserved", "rationale": f"Preserved true zero; paired unit {u_pair!r} unmapped and flagged.",
                        })
                non_empty_score += 1
                if (pmin is not None and 0.0 < float(pmin)) or (pmax is not None and 0.0 > float(pmax)):
                    qcol = f"{dst_h}_qc_flag"
                    clean_row[qcol] = f"OUT_OF_BOUNDS[{pmin},{pmax}]"
                    qc_cols_needed.add(qcol)
                    audit_rows.append({
                        "table": rel,
                        "row_index": r_idx,
                        "row_key": row_key_str,
                        "column": dst_h,
                        "raw_value": raw_val,
                        "cleaned_value": "0",
                        "fault_type": "physical_bound_outlier",
                        "rule_id": rule_id,
                        "action": "flagged_outlier_retained",
                        "rationale": f"Value 0 outside physical/QC bounds [{pmin}, {pmax}]; preserved true zero and flagged without silent deletion or imputation.",
                    })
            elif kind == "numeric_with_unit":
                val = float(info["num"])
                u_raw = info["unit"]
                factor = _match_unit_factor(u_raw, unit_conv)
                if factor is not None:
                    conv_val = val * factor
                    fmt = _format_number(conv_val, int(sig_digits) if sig_digits else None)
                    clean_row[dst_h] = fmt
                    non_empty_score += 1
                    audit_rows.append({
                        "table": rel,
                        "row_index": r_idx,
                        "row_key": row_key_str,
                        "column": dst_h,
                        "raw_value": raw_val,
                        "cleaned_value": f"{fmt} {target_unit}".strip(),
                        "fault_type": f"mixed_unit:{u_raw}->{target_unit}",
                        "rule_id": rule_id,
                        "action": f"unit_converted_x{factor}",
                        "rationale": f"Converted {u_raw} to {target_unit or 'target'} via exact factor {factor}.",
                    })
                    # Physical bound check on converted numeric
                    if (pmin is not None and conv_val < float(pmin)) or (pmax is not None and conv_val > float(pmax)):
                        qcol = f"{dst_h}_qc_flag"
                        clean_row[qcol] = f"OUT_OF_BOUNDS[{pmin},{pmax}]"
                        qc_cols_needed.add(qcol)
                        audit_rows.append({
                            "table": rel,
                            "row_index": r_idx,
                            "row_key": row_key_str,
                            "column": dst_h,
                            "raw_value": raw_val,
                            "cleaned_value": fmt,
                            "fault_type": "physical_bound_outlier",
                            "rule_id": rule_id,
                            "action": "flagged_outlier_retained",
                            "rationale": f"Value {fmt} outside physical/QC bounds [{pmin}, {pmax}]; flagged without silent deletion or imputation.",
                        })
                else:
                    # Unknown unit: do NOT silently drop unit or guess conversion!
                    clean_row[dst_h] = norm_val
                    qcol = f"{dst_h}_qc_flag"
                    clean_row[qcol] = f"UNMAPPED_UNIT:{u_raw}"
                    qc_cols_needed.add(qcol)
                    non_empty_score += 1
                    audit_rows.append({
                        "table": rel,
                        "row_index": r_idx,
                        "row_key": row_key_str,
                        "column": dst_h,
                        "raw_value": raw_val,
                        "cleaned_value": norm_val,
                        "fault_type": f"unmapped_unit:{u_raw}",
                        "rule_id": rule_id,
                        "action": "flagged_unmapped_unit_preserved",
                        "rationale": f"Unit {u_raw!r} had no declared conversion factor; preserved verbatim and flagged.",
                    })
            elif kind == "numeric":
                val = float(info["num"])
                unit_col = str(cr.get("unit_column") or "").strip()
                if unit_col and unit_col in row and unit_conv:
                    u_pair, _ = _normalize_text_cell(row.get(unit_col, ""))
                    pfac = _match_unit_factor(u_pair, unit_conv) if u_pair else None
                    if pfac is not None:
                        conv_val = val * pfac
                        fmt = _format_number(conv_val, int(sig_digits) if sig_digits else None)
                        clean_row[dst_h] = fmt
                        val = conv_val
                        if _norm_unit_key(u_pair) != _norm_unit_key(target_unit) or pfac != 1.0:
                            if target_unit and not cr.get("preserve_raw_unit_column"):
                                paired_unit_updates[rename_map.get(unit_col, unit_col)] = target_unit
                            audit_rows.append({
                                "table": rel, "row_index": r_idx, "row_key": row_key_str, "column": dst_h,
                                "raw_value": f"{raw_val} {u_pair}".strip(), "cleaned_value": f"{fmt} {target_unit}".strip(),
                                "fault_type": f"paired_unit:{u_pair}->{target_unit}", "rule_id": rule_id,
                                "action": f"unit_converted_x{pfac}", "rationale": f"Normalized paired unit {u_pair!r} to {target_unit!r} (x{pfac}).",
                            })
                    elif u_pair:
                        fmt = _format_number(val, int(sig_digits) if sig_digits else None) if (sig_digits or "," in norm_val) else norm_val
                        clean_row[dst_h] = fmt
                        qcol = f"{dst_h}_qc_flag"
                        clean_row[qcol] = f"UNMAPPED_UNIT:{u_pair}"
                        qc_cols_needed.add(qcol)
                        audit_rows.append({
                            "table": rel, "row_index": r_idx, "row_key": row_key_str, "column": dst_h,
                            "raw_value": f"{raw_val} {u_pair}".strip(), "cleaned_value": fmt,
                            "fault_type": f"unmapped_unit:{u_pair}", "rule_id": rule_id,
                            "action": "flagged_unmapped_unit_preserved", "rationale": f"Paired unit {u_pair!r} unmapped; preserved and flagged.",
                        })
                    else:
                        fmt = _format_number(val, int(sig_digits) if sig_digits else None) if (sig_digits or "," in norm_val) else norm_val
                        clean_row[dst_h] = fmt
                else:
                    fmt = _format_number(val, int(sig_digits) if sig_digits else None) if (sig_digits or "," in norm_val or "sci_notation_x10_normalized" in info["faults"]) else norm_val
                    clean_row[dst_h] = fmt
                non_empty_score += 1
                if (pmin is not None and val < float(pmin)) or (pmax is not None and val > float(pmax)):
                    qcol = f"{dst_h}_qc_flag"
                    clean_row[qcol] = f"OUT_OF_BOUNDS[{pmin},{pmax}]"
                    qc_cols_needed.add(qcol)
                    audit_rows.append({
                        "table": rel,
                        "row_index": r_idx,
                        "row_key": row_key_str,
                        "column": dst_h,
                        "raw_value": raw_val,
                        "cleaned_value": fmt,
                        "fault_type": "physical_bound_outlier",
                        "rule_id": rule_id,
                        "action": "flagged_outlier_retained",
                        "rationale": f"Value {fmt} outside physical/QC bounds [{pmin}, {pmax}]; flagged without silent deletion or imputation.",
                    })
            else:
                if role == "date" and norm_val:
                    d_out, d_fault = _normalize_iso_date(norm_val)
                    clean_row[dst_h] = d_out
                    non_empty_score += 1
                    if d_fault == "date_normalized_iso":
                        audit_rows.append({
                            "table": rel, "row_index": r_idx, "row_key": row_key_str, "column": dst_h,
                            "raw_value": raw_val, "cleaned_value": d_out, "fault_type": "date_format_normalized",
                            "rule_id": rule_id, "action": "iso_date_normalized", "rationale": "Normalized unambiguous date to ISO-8601 YYYY-MM-DD.",
                        })
                    elif d_fault in {"ambiguous_date", "invalid_calendar_date"}:
                        qcol = f"{dst_h}_qc_flag"
                        clean_row[qcol] = d_fault.upper()
                        qc_cols_needed.add(qcol)
                        audit_rows.append({
                            "table": rel, "row_index": r_idx, "row_key": row_key_str, "column": dst_h,
                            "raw_value": raw_val, "cleaned_value": d_out, "fault_type": d_fault,
                            "rule_id": rule_id, "action": "flagged_date_preserved", "rationale": f"Preserved {d_fault} without guessing.",
                        })
                else:
                    clean_row[dst_h] = norm_val
                    if norm_val:
                        non_empty_score += 1
                    if role == "numeric_metric" and norm_val:
                        qcol = f"{dst_h}_qc_flag"
                        clean_row[qcol] = "NON_NUMERIC_IN_METRIC"
                        qc_cols_needed.add(qcol)
                        audit_rows.append({
                            "table": rel,
                            "row_index": r_idx,
                            "row_key": row_key_str,
                            "column": dst_h,
                            "raw_value": raw_val,
                            "cleaned_value": norm_val,
                            "fault_type": "non_numeric_string",
                            "rule_id": rule_id,
                            "action": "flagged_non_numeric_preserved",
                            "rationale": "Non-numeric token inside numeric metric column; flagged rather than silently dropped or imputed.",
                        })

        for u_dst, u_tgt in paired_unit_updates.items():
            clean_row[u_dst] = u_tgt

        dedup_cfg_row = trule.get("dedup_policy") or {}
        extra_strip = str(dedup_cfg_row.get("strip_chars") or "")
        cleaned_candidates.append({
            "orig_row_index": r_idx,
            "row_key_str": row_key_str,
            "norm_pk": tuple(_norm_key_token(row.get(c, ""), extra_strip) for c in pk_cols_raw),
            "exact_pk": tuple(row.get(c, "").strip() for c in pk_cols_raw),
            "non_empty_score": non_empty_score,
            "data": clean_row,
        })

    # Deduplication by primary key with explicit audit trail
    dedup_cfg = trule.get("dedup_policy") or {}
    dedup_enabled = bool(dedup_cfg.get("enabled", False)) and bool(pk_cols_raw)
    keep_mode = str(dedup_cfg.get("keep") or "most_complete").lower()
    use_norm_key = bool(dedup_cfg.get("normalize_key", True))
    dedup_rule_id = str(dedup_cfg.get("rule_id") or "DEDUP-01")

    final_rows: list[dict[str, str]] = []
    dedup_removed = 0
    if dedup_enabled:
        groups: dict[tuple[str, ...], list[dict[str, Any]]] = collections.OrderedDict()
        for item in cleaned_candidates:
            k = item["norm_pk"] if use_norm_key else item["exact_pk"]
            if not any(k):
                k = (f"__UNKEYED_{item['orig_row_index']}",)
            groups.setdefault(k, []).append(item)
        for k, grp in groups.items():
            if len(grp) == 1:
                final_rows.append(grp[0]["data"])
                continue
            if keep_mode == "first":
                winner = grp[0]
            elif keep_mode == "last":
                winner = grp[-1]
            else:
                winner = max(grp, key=lambda x: (x["non_empty_score"], -x["orig_row_index"]))
            final_rows.append(winner["data"])
            for loser in grp:
                if loser is winner:
                    continue
                dedup_removed += 1
                is_exact = loser["exact_pk"] == winner["exact_pk"]
                audit_rows.append({
                    "table": rel,
                    "row_index": loser["orig_row_index"],
                    "row_key": loser["row_key_str"],
                    "column": "|".join(pk_cols_raw),
                    "raw_value": loser["row_key_str"],
                    "cleaned_value": f"MERGED_INTO_ROW_{winner['orig_row_index']}",
                    "fault_type": "exact_duplicate" if is_exact else "near_duplicate_primary_key",
                    "rule_id": dedup_rule_id,
                    "action": f"dedup_removed_keep_{keep_mode}",
                    "rationale": f"Kept row {winner['orig_row_index']} (completeness={winner['non_empty_score']}) over row {loser['orig_row_index']} (completeness={loser['non_empty_score']}) on PK {pk_cols_raw}.",
                })
    else:
        final_rows = [item["data"] for item in cleaned_candidates]

    # Assemble deterministic final column order (base columns + sorted status/qc companion columns)
    final_headers = list(out_headers)
    for extra_col in sorted(status_cols_needed) + sorted(qc_cols_needed):
        if extra_col not in final_headers:
            final_headers.append(extra_col)
    for fr in final_rows:
        for h in final_headers:
            fr.setdefault(h, "")

    out_name = pathlib.Path(str(trule.get("output_name") or f"{pathlib.Path(rel).stem}_cleaned.csv")).name
    out_path = output_cleaned_dir / out_name
    _write_csv_lf(out_path, final_headers, final_rows)

    # Re-read the WRITTEN cleaned CSV to compute 100% zero-drift post-clean statistics!
    written_txt = out_path.read_text(encoding="utf-8")
    r_headers, r_rows, _ = _parse_csv_table(written_txt, ".csv")
    post_col_stats: list[dict[str, Any]] = []
    for h in out_headers:
        st_col = f"{h}_status"
        qc_col = f"{h}_qc_flag"
        valid_num = 0
        true_zero = 0
        missing_empty = 0
        sentinel_tagged = 0
        nd_lod_tagged = 0
        outlier_flagged = 0
        for rr in r_rows:
            v = rr.get(h, "").strip()
            st = rr.get(st_col, "").strip() if st_col in r_headers else ""
            qc = rr.get(qc_col, "").strip() if qc_col in r_headers else ""
            if qc:
                outlier_flagged += 1
            if v == "":
                missing_empty += 1
                if st == "invalid_sentinel":
                    sentinel_tagged += 1
                elif st in {"not_detected", "below_LOD"}:
                    nd_lod_tagged += 1
            elif NUM_PURE_RE.match(v):
                valid_num += 1
                if float(v.replace(",", "")) == 0.0:
                    true_zero += 1
        post_col_stats.append({
            "column": h,
            "rows_cleaned": len(r_rows),
            "valid_numeric_count": valid_num,
            "true_zero_count": true_zero,
            "empty_or_missing_count": missing_empty,
            "invalid_sentinel_tagged": sentinel_tagged,
            "not_detected_or_lod_tagged": nd_lod_tagged,
            "qc_flagged_count": outlier_flagged,
            "missing_rate": round(missing_empty / max(1, len(r_rows)), 4),
        })

    post_pk_dups = 0
    if pk_cols_raw and dedup_enabled:
        pk_dst_cols = [rename_map.get(c, c) for c in pk_cols_raw]
        seen_post_pk: set[tuple[str, ...]] = set()
        for rr in r_rows:
            pk_t = tuple(rr.get(c, "").strip() for c in pk_dst_cols)
            if not any(pk_t):
                continue
            if pk_t in seen_post_pk:
                post_pk_dups += 1
            else:
                seen_post_pk.add(pk_t)

    return {
        "table_rel": rel,
        "cleaned_rel": f"cleaned/{out_name}",
        "cleaned_sha256": sha256_file(out_path),
        "rows_raw": len(rows),
        "dedup_removed": dedup_removed,
        "rows_cleaned": len(r_rows),
        "row_accounting_exact": (len(rows) - dedup_removed == len(r_rows)),
        "post_clean_pk_duplicates": post_pk_dups,
        "columns_cleaned": r_headers,
        "file_faults_repaired": file_faults,
        "post_clean_column_stats": post_col_stats,
    }


def _emit_reproduce_clean_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Standalone verification & zero-drift reconciliation CLI for cleaned scientific tables.

Usage:
  python3 reproduce_clean.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify input immutability, cleaned CSV hashes, and report-to-table numeric reconciliation.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    out_dir = pathlib.Path(args.output_dir)
    rules = json.loads((out_dir / "cleaning-rules.json").read_text(encoding="utf-8"))
    summary = json.loads((out_dir / "quality-summary.json").read_text(encoding="utf-8"))
    errors = []

    # 1. Verify input immutability when --input-dir provided
    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for item in rules.get("input_manifest") or []:
            p = in_dir / item["source_rel"]
            if not p.exists():
                errors.append(f"Missing input file: {item['source_rel']}")
            elif sha256_file(p) != item["sha256"]:
                errors.append(f"Input file mutated: {item['source_rel']}")

    # 2. Verify every cleaned CSV SHA-256 and exact row/missing counts match quality-summary.json
    for trep in summary.get("table_reports") or []:
        cp = out_dir / trep["cleaned_rel"]
        if not cp.exists():
            errors.append(f"Missing cleaned CSV: {trep['cleaned_rel']}")
            continue
        if sha256_file(cp) != trep["cleaned_sha256"]:
            errors.append(f"SHA mismatch on {trep['cleaned_rel']}")
        with cp.open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        if len(rows) != trep["rows_cleaned"]:
            errors.append(f"Row count mismatch on {trep['cleaned_rel']}: csv={len(rows)} vs report={trep['rows_cleaned']}")
        if trep["rows_raw"] - trep["dedup_removed"] != len(rows):
            errors.append(f"Row accounting error on {trep['cleaned_rel']}: {trep['rows_raw']}-{trep['dedup_removed']}!={len(rows)}")
        for cs in trep.get("post_clean_column_stats") or []:
            col = cs["column"]
            empty_cnt = sum(1 for r in rows if (r.get(col) or "").strip() == "")
            if empty_cnt != cs["empty_or_missing_count"]:
                errors.append(f"Missing count mismatch on {trep['cleaned_rel']}.{col}: csv={empty_cnt} vs report={cs['empty_or_missing_count']}")

    # 3. Verify optional root cleaned_table.csv mirror when present
    mirror_p = out_dir / "cleaned_table.csv"
    if mirror_p.exists() and len(summary.get("table_reports") or []) == 1:
        prim_p = out_dir / summary["table_reports"][0]["cleaned_rel"]
        if prim_p.exists() and sha256_file(mirror_p) != sha256_file(prim_p):
            errors.append("SHA mismatch between cleaned_table.csv mirror and primary cleaned CSV")

    print(f"REPRODUCE_CLEAN | tables={len(summary.get('table_reports') or [])} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "reproduce_clean.py", script)


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_cleaned_dir = output_dir / "cleaned"
    output_cleaned_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    m_index = read_json_strict(pathlib.Path(args.index)) if pathlib.Path(args.index).exists() else {}
    answer_md = ""
    if args.answer_file and pathlib.Path(args.answer_file).exists():
        answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace")

    warnings: list[str] = []
    checks: dict[str, str] = {}

    # Guardrail 1: Input immutability SHA-256 verification
    mutated_inputs: list[str] = []
    for item in m_index.get("inventory") or []:
        p = input_dir / item["source_rel"]
        if not p.exists() or sha256_file(p) != item["sha256"]:
            mutated_inputs.append(item["source_rel"])
    if mutated_inputs:
        warnings.append(f"[immutability] input file(s) modified or missing since init: {mutated_inputs}")

    # Guardrail 3a: Forbid silent imputation in declarative cleaning rules
    imputation_violations: list[str] = []
    for tr in spec.get("table_rules") or []:
        if not isinstance(tr, dict):
            continue
        for cr in tr.get("column_rules") or []:
            if not isinstance(cr, dict):
                continue
            blob = json.dumps(cr, ensure_ascii=False)
            if FORBIDDEN_IMPUTE_RE.search(blob) and not _has_unnegated_overclaim(f"not {blob}"):
                # Directly check missing_strategy field explicitly
                pass
            ms = str(cr.get("missing_strategy") or "").lower()
            if any(bad in ms for bad in ("impute", "mean", "median", "mode", "fill_zero", "fillna", "interpolate")) and "no_imputation" not in ms and "never_impute" not in ms:
                imputation_violations.append(f"{tr.get('table_rel')}.{cr.get('column')}: missing_strategy={ms!r}")
            u_conf = _find_unit_conversion_conflicts(cr.get("unit_conversions") or {})
            if u_conf:
                warnings.append(f"[unit_conflict] conflicting normalized unit_conversions on {tr.get('table_rel')}.{cr.get('column')}: {u_conf}")
    if imputation_violations:
        warnings.append(f"[no_imputation] forbidden missing-value imputation strategy declared: {imputation_violations}")

    # Execute declarative table cleaning deterministically
    audit_rows: list[dict[str, Any]] = []
    table_reports: list[dict[str, Any]] = []
    processed_tables: set[str] = set()
    zero_vs_missing_violations = 0
    unmapped_unit_warnings = 0

    for tr in spec.get("table_rules") or []:
        if not isinstance(tr, dict):
            continue
        rel = str(tr.get("table_rel") or tr.get("source_rel") or tr.get("source_file") or "").strip()
        if not rel:
            continue
        if not tr.get("table_rel"):
            tr = dict(tr, table_rel=rel)
        if not (input_dir / rel).is_file():
            warnings.append(f"[table] declared table_rel not found under /input/: {rel}")
            continue
        trep = _execute_table_cleaning(input_dir, output_cleaned_dir, tr, audit_rows)
        table_reports.append(trep)
        processed_tables.add(rel)

        # Verify true zero was not wiped compared to init profile (accounting for dedup)
        init_tbl = next((t for t in (m_index.get("tables") or []) if t["table_rel"] == rel), None)
        if init_tbl:
            init_zeros = {cp["column"]: cp["true_zero_count"] for cp in init_tbl["column_profiles"]}
            rename_map = {str(k): str(v) for k, v in (tr.get("column_rename_map") or {}).items()}
            inv_rename = {v: k for k, v in rename_map.items()}
            for pcs in trep["post_clean_column_stats"]:
                orig_col = inv_rename.get(pcs["column"], pcs["column"])
                if init_zeros.get(orig_col, 0) > 0 and pcs["true_zero_count"] == 0 and trep["rows_cleaned"] > 0:
                    zero_vs_missing_violations += 1
                    warnings.append(f"[zero_vs_missing] {rel}.{pcs['column']} had {init_zeros[orig_col]} true zeros in raw input but 0 after cleaning!")

    # Guardrail 2: All tabular files covered
    expected_tables = {t["table_rel"] for t in (m_index.get("tables") or [])}
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    missing_tables = sorted(expected_tables - processed_tables - exc_rels)
    if missing_tables:
        warnings.append(f"[coverage] tabular input file(s) omitted from table_rules[]: {missing_tables}")

    # Check unreadable quarantine
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    # Guardrail 4/6/8: Audit log integrity & report-to-table reconciliation check
    reconcile_errors = 0
    for trep in table_reports:
        if not trep["row_accounting_exact"]:
            reconcile_errors += 1
            warnings.append(f"[reconcile] row accounting mismatch on {trep['table_rel']}")
        if trep.get("post_clean_pk_duplicates", 0) > 0:
            warnings.append(f"[pk_uniqueness] {trep['post_clean_pk_duplicates']} duplicate primary key(s) detected in cleaned output {trep['cleaned_rel']}")
    for ar in audit_rows:
        if ar["action"] == "flagged_unmapped_unit_preserved":
            unmapped_unit_warnings += 1
            warnings.append(f"[unit] unmapped unit preserved on {ar['table']}.{ar['column']} row {ar['row_index']}: {ar['raw_value']!r}")
        if ar["fault_type"] in {"missing_entry", "invalid_sentinel", "not_detected", "below_LOD"} and ar["cleaned_value"] in {"0", "0.0"}:
            zero_vs_missing_violations += 1
            warnings.append(f"[zero_vs_missing] missing/sentinel cell coerced to 0 on {ar['table']}.{ar['column']}")

    # Check user-supplied manual summary_claims drift if present in spec
    if isinstance(spec.get("expected_cleaned_row_counts"), dict):
        actual_map = {t["table_rel"]: t["rows_cleaned"] for t in table_reports}
        for k, v in spec["expected_cleaned_row_counts"].items():
            if k in actual_map and int(v) != actual_map[k]:
                reconcile_errors += 1
                warnings.append(f"[reconcile] claimed cleaned row count for {k} ({v}) != actual cleaned CSV ({actual_map[k]})")

    # Guardrail 9: Unnegated overclaim guard (no raw experiments / population inference / silent imputation)
    overclaim_blob = "\n".join([str(spec.get("executive_summary") or ""), answer_md])
    overclaims = _has_unnegated_overclaim(overclaim_blob)
    if overclaims:
        warnings.append(f"[overclaim] unnegated raw-experiment/population-inference/imputation overclaim(s): {overclaims[:5]}")

    checks["input_immutability_verified"] = "PASS" if not mutated_inputs else "WARN"
    checks["all_tables_processed"] = "PASS" if (table_reports and not missing_tables) else "WARN"
    checks["no_silent_imputation_guard"] = "PASS" if not imputation_violations else "WARN"
    checks["zero_vs_missing_separation"] = "PASS" if zero_vs_missing_violations == 0 else "WARN"
    checks["unit_and_encoding_traceability"] = "PASS" if unmapped_unit_warnings == 0 else "WARN"
    checks["report_table_reconciliation"] = "PASS" if reconcile_errors == 0 else "WARN"
    checks["no_raw_experiment_or_population_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Write machine-readable rules, cell-level audit log, quality summary, and reproduce_clean.py
    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    write_json_lf(output_dir / "cleaning-rules.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid_str,
        "scope_boundary": spec.get("scope_boundary", ""),
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"], "encoding_detected": r["encoding_detected"]} for r in (m_index.get("inventory") or [])],
        "table_rules": spec.get("table_rules") or [],
    })
    _write_csv_lf(output_dir / "cleaning-audit-log.csv", [
        "table", "row_index", "row_key", "column", "raw_value", "cleaned_value",
        "fault_type", "rule_id", "action", "rationale",
    ], audit_rows)
    fault_counts: dict[str, int] = dict(sorted(collections.Counter(ar["fault_type"] for ar in audit_rows).items()))

    quality_summary = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid_str,
        "tables_cleaned": len(table_reports),
        "total_rows_raw": sum(t["rows_raw"] for t in table_reports),
        "total_dedup_removed": sum(t["dedup_removed"] for t in table_reports),
        "total_rows_cleaned": sum(t["rows_cleaned"] for t in table_reports),
        "audit_actions_logged": len(audit_rows),
        "fault_counts": fault_counts,
        "imputation_performed": bool(imputation_violations),
        "reconciliation_passed": (reconcile_errors == 0),
        "table_reports": table_reports,
    }
    write_json_lf(output_dir / "quality-summary.json", quality_summary)
    _emit_reproduce_clean_py(output_dir)

    # Human-readable Data Quality Report (100% derived from actual cleaned CSVs!)
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Cleaned {len(table_reports)} published aggregate table(s) ({quality_summary['total_rows_raw']} raw rows -> "
        f"{quality_summary['total_rows_cleaned']} cleaned rows, {quality_summary['total_dedup_removed']} duplicate rows consolidated, "
        f"{len(audit_rows)} cell/file audit actions logged) without modifying /input/ or imputing missing/invalid values."
    )).strip()

    rep = [
        f"# Scientific Data Quality & Cleaning Reconciliation Report — `{cid_str}`",
        "",
        f"- **Tables Cleaned**: `{len(table_reports)}` | **Raw Rows**: `{quality_summary['total_rows_raw']}` | **Dedup Removed**: `{quality_summary['total_dedup_removed']}` | **Cleaned Rows**: `{quality_summary['total_rows_cleaned']}` | **Audit Actions**: `{len(audit_rows)}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', 'Published aggregate transcriptions only; no imputation and no raw population inference.')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Table-Level Reconciliation (Recomputed Directly from Written Cleaned CSVs)",
        "",
        "| Raw Table | Cleaned Output | Raw Rows | Dedup Removed | Cleaned Rows | Accounting Exact | File Faults Repaired |",
        "|---|---|---:|---:|---:|---|---|",
    ]
    for trep in table_reports:
        rep.append(
            f"| `{trep['table_rel']}` | `{trep['cleaned_rel']}` | {trep['rows_raw']} | {trep['dedup_removed']} | "
            f"{trep['rows_cleaned']} | `{trep['row_accounting_exact']}` | `{', '.join(trep['file_faults_repaired']) or 'none'}` |"
        )
    rep.extend(["", "## 3. Column-Level Post-Clean Quality Statistics", ""])
    for trep in table_reports:
        rep.append(f"### `{trep['table_rel']}` -> `{trep['cleaned_rel']}`")
        rep.append("| Column | Valid Numeric | True Zero | Empty/Missing | Sentinel Tagged | ND/LOD Tagged | QC Flagged | Missing Rate |")
        rep.append("|---|---:|---:|---:|---:|---:|---:|---:|")
        for cs in trep["post_clean_column_stats"]:
            rep.append(
                f"| `{cs['column']}` | {cs['valid_numeric_count']} | {cs['true_zero_count']} | {cs['empty_or_missing_count']} | "
                f"{cs['invalid_sentinel_tagged']} | {cs['not_detected_or_lod_tagged']} | {cs['qc_flagged_count']} | {cs['missing_rate']:.4f} |"
            )
        rep.append("")
    if fault_counts:
        rep.extend([
            "## 3b. Fault Category Audit Summary",
            "",
            "| Fault Type | Logged Actions |",
            "|---|---:|",
            *[f"| `{fk}` | {fv} |" for fk, fv in fault_counts.items()],
            "",
        ])
    if answer_md.strip():
        rep.extend(["## 4. Detailed Workorder Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "data-quality-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "data-quality-report.md",
        "quality-summary.json",
        "cleaning-rules.json",
        "cleaning-audit-log.csv",
        "reproduce_clean.py",
        "validation.json",
    ] + [t["cleaned_rel"] for t in table_reports]

    contract = extract_contract_schema(case_obj)
    raw_contract = case_obj.get("output_contract", {}) if isinstance(case_obj, dict) else {}
    req_files_raw = raw_contract.get("required_files", contract.get("required_files", [])) if isinstance(raw_contract, dict) else []
    req_files = req_files_raw if isinstance(req_files_raw, list) else []
    if "cleaning-audit-log.json" in req_files:
        write_json_lf(output_dir / "cleaning-audit-log.json", {
            "engine_version": ENGINE_VERSION,
            "case_id": cid_str,
            "total_actions": len(audit_rows),
            "fault_counts": fault_counts,
            "entries": audit_rows,
        })
        if "cleaning-audit-log.json" not in artifacts:
            artifacts.append("cleaning-audit-log.json")
    if "cleaned_table.csv" in req_files and len(table_reports) == 1:
        src_c = output_dir / table_reports[0]["cleaned_rel"]
        if src_c.is_file():
            (output_dir / "cleaned_table.csv").write_bytes(src_c.read_bytes())
            if "cleaned_table.csv" not in artifacts:
                artifacts.append("cleaned_table.csv")
    engine_owned = {
        "result.json", "validation.json", "data-quality-report.md", "quality-summary.json",
        "cleaning-rules.json", "cleaning-audit-log.csv", "cleaning-audit-log.json",
        "reproduce_clean.py", "cleaned_table.csv",
    } | {t["cleaned_rel"] for t in table_reports}
    file_warnings: list[str] = []
    if not isinstance(req_files_raw, list):
        file_warnings.append("output_contract.required_files must be a list of filenames")
    else:
        pending_files = {"result.json", "validation.json"}
        produced_files = {a for a in artifacts if a not in pending_files and (output_dir / a).is_file()}
        for item in req_files:
            if not isinstance(item, str) or not item.strip():
                file_warnings.append(f"Invalid required filename: {item!r}")
                continue
            nm = item.strip().removeprefix("/app/output/").removeprefix("./")
            if nm in pending_files or nm in produced_files:
                continue
            # Reject stale engine-owned leftovers, but accept non-empty agent-created custom files
            if nm not in engine_owned and (output_dir / nm).is_file() and (output_dir / nm).stat().st_size > 0:
                if nm not in artifacts:
                    artifacts.append(nm)
                continue
            file_warnings.append(f"Missing required output: {item}")
    for fe in file_warnings:
        warnings.append(f"[required_files] {fe}")
    checks["required_output_files"] = "PASS" if not file_warnings else "WARN"
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid_str,
        "status": mapped_status,
        "scope_boundary": spec.get("scope_boundary", ""),
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or "\n".join(rep[:140]),
        "quality_summary": quality_summary,
        "faults_detected": fault_counts,
        "imputation_performed": bool(imputation_violations),
        "reconciliation_passed": (reconcile_errors == 0),
        "cleaned_tables": [t["cleaned_rel"] for t in table_reports],
        "audit_actions_count": len(audit_rows),
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "uncertainties": list(spec.get("uncertainties") or []),
        "uncertainty": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "tables_cleaned": len(table_reports),
            "audit_actions": len(audit_rows),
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
        "case_id": cid_str,
        "status": "PASS" if not warnings else "WARN",
        "checks": checks,
        "quality_summary": {
            "tables_cleaned": len(table_reports),
            "rows_raw": quality_summary["total_rows_raw"],
            "dedup_removed": quality_summary["total_dedup_removed"],
            "rows_cleaned": quality_summary["total_rows_cleaned"],
            "audit_actions": len(audit_rows),
        },
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid_str} | tables={len(table_reports)} | rows={quality_summary['total_rows_raw']}->{quality_summary['total_rows_cleaned']} (dedup={quality_summary['total_dedup_removed']}) | audit={len(audit_rows)} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Scientific Data Cleaning & Zero-Drift Quality Audit Engine (v1.1.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Profile encoding/storage faults, sentinels, units, duplicates, and dump 32 KB digest & starter rules.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Execute declarative cleaning rules, write cleaned CSVs, audit zero-drift reconciliation, and emit reproduce_clean.py.")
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
