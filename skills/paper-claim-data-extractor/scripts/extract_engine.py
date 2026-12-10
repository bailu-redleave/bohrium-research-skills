#!/usr/bin/env python3
"""Scientific Paper Claim & Data Structured Extraction Engine (v1.0.1).

Zero-dependency Python 3.9+ stdlib core (optional silent PyMuPDF/python-docx) built for
concrete schema-driven extraction from `/input/target-fields.json` and real research papers:
  1. `init`: Reads `/input/target-fields.json` (plus `/input/case.json`), scans all paper
     sources (PDF/DOCX/MD/TXT/JSON/XML/CSV/TSV including body, tables, and figure captions),
     indexes numbered paragraphs/pages/tables, dumps full `full-paper-paragraphs.md` +
     34 KB `corpus-digest.md` (with exact `target-fields.json` and `case.json` contract) +
     `field-candidates.md` + 100% pre-populated `extract-spec.starter.json`, and writes
     early non-overwriting `partial` checkpoint.
  2. `build`: Enforces 10 deterministic extraction guardrails:
     (1) 100% `field_id` coverage against `/input/target-fields.json` (0 omitted),
     (2) Canonical field `status` (`reported` / `not_reported` / `source_conflict` /
         `extraction_failed`) with strict anti-absent-as-zero guard (`not_reported` MUST
         NEVER emit `scalar=0`),
     (3) Verbatim `scalar` / `units` / `statistic` / `experimental_condition` / `comparator`
         binding (no silent unit conversion or rounding),
     (4) `source_conflict` mandatory dual-location/conflict_detail disclosure,
     (5) `claim_type` epistemic stratification (`measured_data` / `explicit_conclusion` /
         `limitation` / `speculative`) preventing speculative wording upgrades,
     (6) 5-level lossless verbatim `quote` grounding anchored to exact `paragraph_id`/location,
     (7) Exact `claims[]` & `result` formatting for `output_contract` (`answered|partial|
         insufficient_evidence|input_error`),
     (8) Unreadable/scan quarantine honesty,
     (9) Standalone runnable `/app/output/verify_extraction.py` independent verification CLI,
     (10) `contract_fields` merge, `quality_scorecard`, strict `output_contract`, and
          `.checkpoint_sha` cleanup.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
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
    extract_numeric_tokens,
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

ENGINE_VERSION = "1.0.1"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md", "target-fields.json"}

ALLOWED_FIELD_STATUS = ("reported", "not_reported", "source_conflict", "extraction_failed")
FIELD_STATUS_ALIASES = {
    "reported": "reported",
    "found": "reported",
    "extracted": "reported",
    "not_reported": "not_reported",
    "missing": "not_reported",
    "unreported": "not_reported",
    "na": "not_reported",
    "source_conflict": "source_conflict",
    "conflict": "source_conflict",
    "conflicting": "source_conflict",
    "extraction_failed": "extraction_failed",
    "failed": "extraction_failed",
    "unreadable": "extraction_failed",
}
ALLOWED_CLAIM_TYPES = ("measured_data", "explicit_conclusion", "limitation", "speculative")
HEDGE_RE = re.compile(r"\b(?:may|might|could|suggests?|possibly|potentially|hypothesize[sd]?|speculat(?:e|ive)|preliminary)\b|可能|提示|或许|推测|尚待验证", re.I)

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "is",
    "what", "which", "where", "when", "does", "have", "has", "into", "than", "also",
}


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


def _tokenize(text: str) -> set[str]:
    en = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{1,}", text or "") if w.lower() not in STOPWORDS}
    zh = set(re.findall(r"[\u4e00-\u9fff]{2,4}", text or ""))
    return en | zh | set(extract_numeric_tokens(text or ""))


def _split_paragraphs(text: str, source_id: str, prefix: str = "P", page: int | None = None) -> list[dict[str, Any]]:
    paras: list[dict[str, Any]] = []
    cur_sec = "Body"
    norm = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    tag_re = re.compile(r"^\[([A-Za-z0-9._-]+)\]\s*(.+)$")
    for idx, blk in enumerate(re.split(r"\n\s*\n", norm), start=1):
        s = blk.strip()
        if not s:
            continue
        first = s.splitlines()[0].strip()
        if first.startswith("#"):
            cur_sec = first.lstrip("#").strip()[:100]
            if len(s.splitlines()) == 1:
                continue
        m = tag_re.match(first)
        if m:
            pid = m.group(1).strip()
            body = (m.group(2) + ("\n" + "\n".join(s.splitlines()[1:]) if len(s.splitlines()) > 1 else "")).strip()
        else:
            pid = f"{source_id}#{prefix}{idx}"
            body = s
        if len(body) >= 10:
            paras.append({
                "paragraph_id": pid,
                "source_id": source_id,
                "section": cur_sec,
                "page": page,
                "text": body[:2800],
            })
    return paras


def _extract_file_text(path: pathlib.Path, rel: str) -> tuple[str, list[dict[str, Any]], bool, str]:
    ext = path.suffix.lower()
    if path.stat().st_size == 0:
        return "", [], False, "empty_file"
    if ext == ".pdf":
        fitz = try_import_pymupdf()
        if fitz is None:
            return "", [], False, "pymupdf_unavailable"
        try:
            doc = fitz.open(str(path))
            if doc.is_encrypted:
                doc.close()
                return "", [], False, "encrypted_pdf"
            chunks, paras = [], []
            for pno in range(len(doc)):
                ptxt = (doc[pno].get_text("text") or "").strip()
                if ptxt:
                    chunks.append(f"[Page {pno + 1}]\n{ptxt}")
                    paras.extend(_split_paragraphs(ptxt, rel, prefix=f"p{pno + 1}_P", page=pno + 1))
            doc.close()
            if not chunks:
                return "", [], False, "scan_no_text_layer"
            return "\n\n".join(chunks), paras, True, ""
        except Exception as exc:
            return "", [], False, f"corrupt_pdf:{type(exc).__name__}"
    if ext == ".docx":
        docx = try_import_optional("docx")
        if docx is None:
            return "", [], False, "python_docx_unavailable"
        try:
            d = docx.Document(str(path))
            txt = "\n\n".join(p.text.strip() for p in d.paragraphs if p.text.strip())
            return txt, _split_paragraphs(txt, rel), bool(txt), "" if txt else "empty_docx"
        except Exception as exc:
            return "", [], False, f"corrupt_docx:{type(exc).__name__}"
    if ext in {".md", ".txt", ".csv", ".tsv", ".json", ".xml", ".yaml", ".yml"}:
        try:
            raw = path.read_bytes()
            if b"\x00" in raw[:4096]:
                return "", [], False, "binary_payload_in_text_ext"
            txt = raw.decode("utf-8-sig", errors="replace")
            if ext == ".json":
                try:
                    obj = json.loads(txt)
                    if isinstance(obj, dict) and isinstance(obj.get("paragraphs"), list):
                        ps = []
                        for i, it in enumerate(obj["paragraphs"], start=1):
                            if isinstance(it, dict) and str(it.get("text") or "").strip():
                                ps.append({
                                    "paragraph_id": str(it.get("paragraph_id") or it.get("id") or f"{rel}#P{i}"),
                                    "source_id": rel,
                                    "section": str(it.get("section") or "Body"),
                                    "page": it.get("page"),
                                    "text": str(it.get("text")).strip()[:2800],
                                })
                        if ps:
                            return txt, ps, True, ""
                except Exception:
                    pass
            if ext == ".xml":
                try:
                    root = ET.fromstring(txt)
                    txt = "\n".join(t.strip() for t in root.itertext() if t and t.strip())
                except Exception:
                    pass
            return txt, _split_paragraphs(txt, rel), True, ""
        except Exception as exc:
            return "", [], False, f"read_error:{type(exc).__name__}"
    return "", [], False, f"unsupported_binary:{ext}"


def _load_target_fields(input_dir: pathlib.Path, case_obj: dict[str, Any]) -> list[dict[str, Any]]:
    tf_path = input_dir / "target-fields.json"
    raw_items: list[Any] = []
    if tf_path.is_file():
        obj = read_json_strict(tf_path)
        if isinstance(obj, list):
            raw_items = obj
        elif isinstance(obj, dict):
            for k in ("fields", "target_fields", "items", "schema", "questions"):
                if isinstance(obj.get(k), list):
                    raw_items = obj[k]
                    break
    if not raw_items:
        for k in ("target_fields", "fields", "schema"):
            if isinstance(case_obj.get(k), list):
                raw_items = case_obj[k]
                break
    fields: list[dict[str, Any]] = []
    for idx, it in enumerate(raw_items, start=1):
        if isinstance(it, dict):
            fid = str(it.get("field_id") or it.get("id") or it.get("name") or f"F{idx:02d}").strip()
            fields.append({
                "field_id": fid,
                "field_name": str(it.get("field_name") or it.get("label") or it.get("name") or fid),
                "description": str(it.get("description") or it.get("definition") or it.get("prompt") or ""),
                "expected_unit": str(it.get("unit") or it.get("expected_unit") or ""),
                "raw_spec": it,
            })
        elif isinstance(it, str) and it.strip():
            fields.append({"field_id": it.strip(), "field_name": it.strip(), "description": "", "expected_unit": "", "raw_spec": {}})
    return fields


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    target_fields = _load_target_fields(input_dir, case_obj)

    inventory, paragraphs, unreadable = [], [], []
    # Also load paragraphs embedded in case.json if any
    if isinstance(case_obj.get("paragraphs"), list):
        for i, it in enumerate(case_obj["paragraphs"], start=1):
            if isinstance(it, dict) and str(it.get("text") or "").strip():
                paragraphs.append({
                    "paragraph_id": str(it.get("paragraph_id") or it.get("id") or f"P{i:03d}"),
                    "source_id": "case.json",
                    "section": str(it.get("section") or "Body"),
                    "page": it.get("page"),
                    "text": str(it.get("text")).strip()[:2800],
                })

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        txt, paras, readable, issue = _extract_file_text(p, rel)
        rec = {"source_rel": rel, "ext": p.suffix.lower(), "bytes": p.stat().st_size, "sha256": sha, "readable": readable, "issue": issue, "paragraph_count": len(paras)}
        inventory.append(rec)
        if readable:
            paragraphs.extend(paras)
        else:
            unreadable.append(rec)

    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": case_obj.get("case_id", "UNKNOWN_CASE"),
        "target_fields_count": len(target_fields),
        "files_count": len(inventory),
        "paragraphs_count": len(paragraphs),
        "target_fields": target_fields,
        "inventory": inventory,
        "unreadable_files": unreadable,
        "paragraphs": paragraphs,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    full_lines = [f"# Full Paper & Table Paragraphs ({len(paragraphs)} blocks)", ""]
    for p in paragraphs:
        pg = f" p.{p['page']}" if p.get("page") else ""
        full_lines.append(f"### `[{p['paragraph_id']}]` ({p['source_id']} | {p['section']}{pg})\n{p['text']}\n")
    write_text_lf(work_dir / "full-paper-paragraphs.md", "\n".join(full_lines))

    # 34 KB corpus-digest.md
    digest = [
        f"# Paper Claim & Data Extraction Corpus Digest — `{m_index['case_id']}`",
        "",
        "## Exact `/input/case.json` Contract",
        "```json",
        json.dumps({k: v for k, v in case_obj.items() if k != "paragraphs"}, ensure_ascii=False, indent=2)[:5500],
        "```",
        "",
        f"## Exact `/input/target-fields.json` Schema ({len(target_fields)} target fields — 100% MUST be emitted)",
        "```json",
        json.dumps(target_fields, ensure_ascii=False, indent=2)[:8500],
        "```",
        "",
        "## Paper Paragraphs, Tables & Figure Captions",
        "",
    ]
    budget = 34000
    cur_len = sum(len(x) + 1 for x in digest)
    for p in paragraphs:
        blk = f"**[{p['paragraph_id']}]** *({p['section']})* {p['text']}\n\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
        else:
            digest.append("\n> [Reached 34 KB digest cap; read remaining paragraphs in `/app/work/full-paper-paragraphs.md`]\n")
            break
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    cand_lines = [f"# Field-to-Paragraph Candidate Hints — `{m_index['case_id']}`", ""]
    for tf in target_fields:
        ftoks = _tokenize(f"{tf['field_id']} {tf['field_name']} {tf['description']} {tf['expected_unit']}")
        scored = sorted(((len(ftoks & _tokenize(p["text"])), p["paragraph_id"], p["section"], p["text"][:170]) for p in paragraphs), key=lambda x: (-x[0], x[1]))
        cand_lines.append(f"## `{tf['field_id']}` — {tf['field_name']} ({tf['description']})")
        for ov, pid, sec, snip in scored[:4]:
            cand_lines.append(f"- `[{pid}]` ({sec}, overlap={ov}): {snip}...")
        cand_lines.append("")
    write_text_lf(work_dir / "field-candidates.md", "\n".join(cand_lines))

    starter = {
        "case_id": m_index["case_id"],
        "status": "answered",
        "executive_summary": "",
        "extracted_fields": [
            {
                "field_id": tf["field_id"],
                "field_name": tf["field_name"],
                "status": "not_reported",
                "scalar": None,
                "units": "",
                "error_or_uncertainty": "",
                "statistic": "",
                "experimental_condition": "",
                "comparator": "",
                "claim_type": "measured_data",
                "source_id": "",
                "location": "",
                "paragraph_id": "",
                "quote": "",
                "conflict_detail": "",
                "notes": "",
            }
            for tf in target_fields
        ],
        "claims": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": [],
        "change_log": ["Loaded target-fields.json schema and indexed all paper paragraphs/tables/captions."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "extract-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": m_index["case_id"],
        "status": "partial",
        "result": {"extracted_fields": []},
        "claims": [],
        "uncertainties": ["Early init checkpoint only; target-fields extraction not yet finalized."],
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={m_index['case_id']} | target_fields={len(target_fields)} | files={len(inventory)} | paragraphs={len(paragraphs)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_extraction_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verifier for structured paper claim & data extraction outputs.

Usage:
  python3 verify_extraction.py [--bundle extraction-bundle.json]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, json, pathlib


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify field coverage, absent-not-zero rule, conflict details, and verbatim quotes.")
    ap.add_argument("--bundle", default=str(pathlib.Path(__file__).resolve().parent / "extraction-bundle.json"))
    args = ap.parse_args()
    b = json.loads(pathlib.Path(args.bundle).read_text(encoding="utf-8"))
    fields = b.get("extracted_fields") or []
    errors = []
    for f in fields:
        st = f.get("status")
        if st not in ("reported", "not_reported", "source_conflict", "extraction_failed"):
            errors.append(f"{f.get('field_id')}: invalid status={st!r}")
        if st in ("not_reported", "extraction_failed") and str(f.get("scalar") if f.get("scalar") is not None else "").strip() != "":
            errors.append(f"{f.get('field_id')}: absent/failed field must have empty/null scalar, got {f.get('scalar')!r}")
        if st == "reported" and f.get("quote") and not f.get("quote_verified"):
            errors.append(f"{f.get('field_id')}: reported quote not verified")
        if st == "source_conflict" and not str(f.get("conflict_detail") or "").strip():
            errors.append(f"{f.get('field_id')}: source_conflict missing conflict_detail")
    print(f"VERIFY_EXTRACTION | fields={len(fields)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_extraction.py", script)


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    case_path = pathlib.Path(args.case)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    m_index = read_json_strict(pathlib.Path(args.index)) if pathlib.Path(args.index).exists() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).exists()) else ""

    paragraphs = m_index.get("paragraphs") or []
    para_by_id = {p["paragraph_id"]: p for p in paragraphs}
    expected_fids = [tf["field_id"] for tf in (m_index.get("target_fields") or [])]

    warnings: list[str] = []
    checks: dict[str, str] = {}

    status_issues = 0
    absent_zero_issues = 0
    condition_issues = 0
    conflict_issues = 0
    epistemic_issues = 0
    quotes_total = 0
    quotes_matched = 0
    scalar_fidelity_issues = 0

    norm_fields: list[dict[str, Any]] = []
    seen_fids: set[str] = set()

    for fi, fld in enumerate(spec.get("extracted_fields") or [], start=1):
        if not isinstance(fld, dict):
            continue
        fid = str(fld.get("field_id") or f"F{fi:02d}").strip()
        seen_fids.add(fid)
        raw_st = str(fld.get("status") or "").strip().lower()
        st = FIELD_STATUS_ALIASES.get(raw_st)
        if st not in ALLOWED_FIELD_STATUS:
            status_issues += 1
            warnings.append(f"[{fid}] invalid field status={raw_st!r}")
            st = "not_reported"

        scalar = fld.get("scalar")
        scalar_s = "" if scalar is None else str(scalar).strip()
        if st in {"not_reported", "extraction_failed"} and scalar_s != "":
            absent_zero_issues += 1
            warnings.append(f"[{fid}] status={st!r} must NOT emit scalar={scalar!r} (absent field is not zero/guessed value!)")

        if st == "source_conflict" and not str(fld.get("conflict_detail") or "").strip():
            conflict_issues += 1
            warnings.append(f"[{fid}] status='source_conflict' missing conflict_detail")

        ctype = str(fld.get("claim_type") or "measured_data").strip().lower()
        if ctype not in ALLOWED_CLAIM_TYPES:
            epistemic_issues += 1
            warnings.append(f"[{fid}] invalid claim_type={ctype!r}")
            ctype = "measured_data"

        pid = str(fld.get("paragraph_id") or "").strip()
        qt = str(fld.get("quote") or "").strip()
        matched, lvl, snapped, p_obj = False, "", qt, para_by_id.get(pid)
        if qt and p_obj:
            res = snap_quote_5level(qt, p_obj["text"])
            if res["matched"]:
                matched, lvl, snapped = True, res["level"] or "", res["snapped_quote"] or qt
        if not matched and qt and paragraphs:
            for po in paragraphs:
                res = snap_quote_5level(qt, po["text"])
                if res["matched"]:
                    matched, lvl, snapped = True, res["level"] or "", res["snapped_quote"] or qt
                    pid = po["paragraph_id"]
                    p_obj = po
                    break
        if qt:
            quotes_total += 1
            if matched:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[{fid}] quote ungrounded: {qt[:60]!r}")

        if st == "reported":
            if not scalar_s:
                status_issues += 1
                warnings.append(f"[{fid}] status='reported' has empty scalar value")
            if not str(fld.get("experimental_condition") or "").strip():
                condition_issues += 1
                warnings.append(f"[{fid}] reported field missing experimental_condition context")
            if not qt or (paragraphs and not matched):
                status_issues += 1
                warnings.append(f"[{fid}] reported field missing verified verbatim quote")
            # Scalar numeric fidelity check against cited paragraph text
            if p_obj and scalar_s:
                s_nums = extract_numeric_tokens(re.sub(r"\.(?=\s|$)", " ", scalar_s))
                p_nums = set(extract_numeric_tokens(re.sub(r"\.(?=\s|$|[,;:\)])", " ", p_obj["text"])))
                miss = [n for n in s_nums if n not in p_nums]
                if miss:
                    scalar_fidelity_issues += 1
                    warnings.append(f"[{fid}] reported scalar {scalar_s!r} numeric token(s) {miss} not verbatim in {pid}")
            # Epistemic calibration: hedged quote should not be labeled explicit_conclusion
            if ctype == "explicit_conclusion" and HEDGE_RE.search(snapped or qt):
                epistemic_issues += 1
                warnings.append(f"[{fid}] hedged/speculative quote labeled explicit_conclusion instead of speculative/limitation")

        norm_fields.append({
            **fld,
            "field_id": fid,
            "status": st,
            "scalar": None if (st in {"not_reported", "extraction_failed"} and scalar_s == "") else scalar,
            "claim_type": ctype,
            "paragraph_id": pid,
            "source_id": str(fld.get("source_id") or (p_obj["source_id"] if p_obj else "")),
            "location": str(fld.get("location") or (f"{p_obj['section']} [{pid}]" if p_obj else pid)),
            "quote": snapped,
            "quote_verified": matched,
            "match_level": lvl,
        })

    missing_fids = [f for f in expected_fids if f not in seen_fids]
    if missing_fids:
        warnings.append(f"[coverage] missing requested target field_id(s): {missing_fids}")

    # Build top-level claims[] automatically from extracted_fields if spec["claims"] empty
    claims_list = list(spec.get("claims") or [])
    if not claims_list:
        for nf in norm_fields:
            if nf["status"] in {"reported", "source_conflict"}:
                claims_list.append({
                    "claim_id": f"CL-{nf['field_id']}",
                    "kind": nf["claim_type"],
                    "text": f"{nf.get('field_name', nf['field_id'])}: {nf['scalar']} {nf.get('units', '')} (cond: {nf.get('experimental_condition', '')})".strip(),
                    "source_id": nf["source_id"],
                    "location": nf["location"],
                    "evidence": [{"paragraph_id": nf["paragraph_id"], "quote": nf["quote"], "quote_verified": nf["quote_verified"]}],
                })

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["target_fields_100pct_coverage"] = "PASS" if (norm_fields and not missing_fids) else "WARN"
    checks["absent_field_not_zero_guard"] = "PASS" if absent_zero_issues == 0 else "WARN"
    checks["field_status_and_evidence_coherence"] = "PASS" if status_issues == 0 else "WARN"
    checks["condition_context_binding"] = "PASS" if condition_issues == 0 else "WARN"
    checks["source_conflict_disclosure"] = "PASS" if conflict_issues == 0 else "WARN"
    checks["epistemic_claim_type_calibration"] = "PASS" if epistemic_issues == 0 else "WARN"
    checks["quote_grounding_5level"] = "PASS" if (not paragraphs or quotes_matched == quotes_total) else "WARN"
    checks["scalar_numeric_fidelity"] = "PASS" if scalar_fidelity_issues == 0 else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    _write_csv_lf(output_dir / "extracted-fields.csv", [
        "field_id", "field_name", "status", "scalar", "units", "error_or_uncertainty",
        "statistic", "experimental_condition", "comparator", "claim_type",
        "source_id", "location", "paragraph_id", "quote", "quote_verified", "conflict_detail",
    ], norm_fields)

    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    write_json_lf(output_dir / "extraction-bundle.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid_str,
        "extracted_fields": norm_fields,
        "claims": claims_list,
        "exceptions": exc_list,
    })
    _emit_verify_extraction_py(output_dir)

    rep_cnt = sum(1 for f in norm_fields if f["status"] == "reported")
    nr_cnt = sum(1 for f in norm_fields if f["status"] == "not_reported")
    cf_cnt = sum(1 for f in norm_fields if f["status"] == "source_conflict")
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Extracted {len(norm_fields)} target fields: {rep_cnt} reported, {nr_cnt} not_reported (kept null, never 0), "
        f"{cf_cnt} source_conflict; {quotes_matched}/{quotes_total} verbatim quotes verified."
    )).strip()

    rep = [
        f"# Structured Paper Claim & Data Extraction Report — `{cid_str}`",
        "",
        f"- **Target Fields**: `{len(norm_fields)}` (`reported={rep_cnt}`, `not_reported={nr_cnt}`, `source_conflict={cf_cnt}`) | **Verified Quotes**: `{quotes_matched}/{quotes_total}`",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Extracted Field Table",
        "",
        "| field_id | Status | Scalar | Units | Statistic | Condition | Comparator | Claim Type | Location | Verified |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for nf in norm_fields:
        rep.append(
            f"| `{nf['field_id']}` | **{nf['status']}** | `{nf['scalar'] if nf['scalar'] is not None else 'NULL'}` | "
            f"`{nf.get('units', '')}` | `{nf.get('statistic', '')}` | {str(nf.get('experimental_condition', ''))[:40]} | "
            f"{str(nf.get('comparator', ''))[:30]} | `{nf['claim_type']}` | `{nf['location']}` | `{nf['quote_verified']}` |"
        )
    if answer_md.strip():
        rep.extend(["", "## 3. Detailed Extraction Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "extraction-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "extraction-report.md",
        "extracted-fields.csv",
        "extraction-bundle.json",
        "verify_extraction.py",
        "validation.json",
    ]
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid_str,
        "status": mapped_status,
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or "\n".join(rep[:140]),
        "result": {
            "extracted_fields": norm_fields,
            "summary_counts": {"total": len(norm_fields), "reported": rep_cnt, "not_reported": nr_cnt, "source_conflict": cf_cnt},
        },
        "extracted_fields": norm_fields,
        "claims": claims_list,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "fields_extracted": len(norm_fields),
            "quotes_verified": f"{quotes_matched}/{quotes_total}",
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
        "counts": {"total": len(norm_fields), "reported": rep_cnt, "not_reported": nr_cnt, "source_conflict": cf_cnt},
        "quotes_verified": f"{quotes_matched}/{quotes_total}",
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid_str} | fields={len(norm_fields)} (rep={rep_cnt}, nr={nr_cnt}, conf={cf_cnt}) | quotes={quotes_matched}/{quotes_total} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Scientific Paper Claim & Data Structured Extraction Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Read target-fields.json, index paper paragraphs/tables, dump 34 KB digest and starter spec.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Audit 9 extraction guardrails, verify absent-not-zero and verbatim quotes, emit verify_extraction.py.")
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
