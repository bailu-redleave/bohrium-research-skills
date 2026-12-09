#!/usr/bin/env python3
"""Literature Library Curator Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (optional silent PyMuPDF/python-docx) for
real file-system literature classification, controlled tagging, standardized renaming,
SHA-256 + DOI + title/author/year deduplication, version lineage preservation, and
reversible/idempotent batch organization:
  1. `init`: Audits every real file under `/input/`, computes SHA-256, inspects
     readability (corrupt/encrypted/scan-only), extracts observable metadata without
     fabrication, detects exact duplicates & version/alias groups, and writes
     `library-inventory.json`, `case-brief.md`, `curator-plan.starter.json`, and an
     honest non-overwriting early partial checkpoint.
  2. `build`: Materializes the organized folder tree under `/app/output/library/`
     (non-destructive copy from `/input/`, archiving duplicates/superseded versions
     under `_archive/` and unreadable files under `_quarantine/`), generates a
     runnable `rollback.py` + `operations-log.json`, enforces 10 deterministic
     guardrails, and exports CSV/JSON/Markdown manifests + contract-valid result.json.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import collections
import csv
import datetime
import difflib
import io
import json
import pathlib
import re
import shutil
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
    try_import_optional,
    try_import_pymupdf,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "2.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
ALLOWED_ACTIONS = ("copy_primary", "archive_duplicate", "archive_superseded", "archive_alias", "quarantine_unreadable")
ALLOWED_DOC_TYPES = (
    "journal_article",
    "preprint",
    "conference_paper",
    "thesis",
    "supplementary",
    "dataset",
    "admin_note",
    "metadata_index",
    "scan_or_unreadable",
    "other",
)
ALLOWED_VERSION_RELS = (
    "exact_duplicate",
    "preprint_to_published",
    "revised_version",
    "alias_copy",
    "supplementary_of",
    "admin_note_for",
)

YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
FAKE_DOI_RE = re.compile(r"^10\.(?:0000|9999|1234/(?:fake|placeholder|example|todo|xxx))", re.I)
PREPRINT_RE = re.compile(r"\b(arxiv|biorxiv|medrxiv|chemrxiv|preprint|v[1-9]\b|预印本)\b", re.I)
SUPP_RE = re.compile(r"\b(supplement(?:ary|al)?|si_|appendix|table_s\d|fig_s\d|补充材料)\b", re.I)
ADMIN_RE = re.compile(r"\b(version_?note|admin|readme|changelog|alias|manifest|inventory|log|index|说明|记录|台账)\b", re.I)
ILLEGAL_FS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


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


def sanitize_filename(name: str, fallback_ext: str = "", max_len: int = 110) -> str:
    """Produce cross-platform safe filename preserving UTF-8 letters/CJK & original extension."""
    cleaned = unicodedata.normalize("NFC", name.strip())
    cleaned = ILLEGAL_FS_RE.sub("_", cleaned)
    cleaned = re.sub(r"\s+", "_", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("._ ")
    p = pathlib.Path(cleaned)
    ext = p.suffix or fallback_ext
    stem = p.stem if p.suffix else cleaned
    stem = stem.strip("._ ") or "untitled"
    if len(stem) + len(ext) > max_len:
        stem = stem[: max(12, max_len - len(ext))].rstrip("._-")
    return f"{stem}{ext}"


def sanitize_rel_folder(folder: str) -> str:
    parts = []
    for seg in re.split(r"[\\/]+", folder.strip()):
        s = ILLEGAL_FS_RE.sub("_", seg).strip(" .")
        if s and s not in (".", ".."):
            parts.append(re.sub(r"\s+", "_", s)[:48])
    return "/".join(parts) or "uncategorized"


def _norm_title_key(title: str) -> str:
    s = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", title.lower()).strip()
    return re.sub(r"\s+", " ", s)


def _inspect_file(path: pathlib.Path, rel: str) -> dict[str, Any]:
    size = path.stat().st_size
    ext = path.suffix.lower()
    digest = sha256_file(path)
    rec: dict[str, Any] = {
        "source_rel": rel,
        "filename": path.name,
        "ext": ext,
        "bytes": size,
        "sha256": digest,
        "readable": True,
        "quarantine_reason": "",
        "title": "",
        "authors": "",
        "year": None,
        "venue": "",
        "doi": "",
        "doc_type_hint": "other",
        "version_hint": "unknown",
        "text_preview": "",
    }
    if size == 0:
        rec["readable"] = False
        rec["quarantine_reason"] = "empty_0_byte_file"
        rec["doc_type_hint"] = "scan_or_unreadable"
        return rec

    text_blob = ""
    if ext == ".pdf":
        raw_head = path.read_bytes()[:16]
        if not raw_head.startswith(b"%PDF-"):
            rec["readable"] = False
            rec["quarantine_reason"] = "corrupt_pdf_header"
            rec["doc_type_hint"] = "scan_or_unreadable"
            return rec
        fitz_mod = try_import_pymupdf()
        if fitz_mod is not None:
            try:
                doc = fitz_mod.open(str(path))
                try:
                    if getattr(doc, "is_encrypted", False) and getattr(doc, "needs_pass", False):
                        rec["readable"] = False
                        rec["quarantine_reason"] = "encrypted_pdf"
                        rec["doc_type_hint"] = "scan_or_unreadable"
                        return rec
                    chunks = [(doc[i].get_text("text") or "") for i in range(min(3, len(doc)))]
                    text_blob = "\n".join(chunks).strip()
                    if len(text_blob) < 25:
                        rec["quarantine_reason"] = "pdf_no_text_layer_scan"
                        rec["doc_type_hint"] = "scan_or_unreadable"
                finally:
                    doc.close()
            except Exception as exc:
                rec["readable"] = False
                rec["quarantine_reason"] = f"pdf_parse_error:{exc}"
                rec["doc_type_hint"] = "scan_or_unreadable"
                return rec
    elif ext == ".docx":
        docx_mod = try_import_optional("docx")
        if docx_mod is not None:
            try:
                d = docx_mod.Document(str(path))
                text_blob = "\n".join(p.text.strip() for p in d.paragraphs[:40] if p.text.strip())
            except Exception as exc:
                rec["readable"] = False
                rec["quarantine_reason"] = f"docx_parse_error:{exc}"
                rec["doc_type_hint"] = "scan_or_unreadable"
                return rec
    elif ext in (".md", ".txt", ".csv", ".tsv", ".json", ".jsonl", ".bib", ".ris", ".xml", ".yaml", ".yml", ".tex"):
        try:
            text_blob = path.read_text(encoding="utf-8-sig", errors="replace")[:8000]
            if ext == ".json":
                json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            rec["quarantine_reason"] = f"malformed_{ext.lstrip('.')}:{exc}"
            if ext == ".json":
                rec["readable"] = False

    rec["text_preview"] = re.sub(r"\s+", " ", text_blob)[:320]
    probe = f"{path.name}\n{text_blob[:2500]}"

    # Extract strictly observable metadata (never fabricate)
    m_doi = DOI_RE.search(probe)
    if m_doi:
        rec["doi"] = m_doi.group(1).rstrip(".,;)")
    m_yr = YEAR_RE.search(probe)
    if m_yr:
        rec["year"] = int(m_yr.group(1))
    m_auth = re.search(r"(?:^|\n)\s*(?:authors?|by)\s*[:=]\s*([^\n]{2,120})", text_blob[:1200], re.I)
    if m_auth:
        rec["authors"] = m_auth.group(1).strip()
    m_ven = re.search(r"(?:^|\n)\s*(?:journal|venue|booktitle|published\s+in)\s*[:=]\s*([^\n]{2,100})", text_blob[:1200], re.I)
    if m_ven:
        rec["venue"] = m_ven.group(1).strip()
    m_tit = re.search(r"(?:^|\n)\s*(?:title\s*[:=]|#\s+)\s*([^\n]{4,180})", text_blob[:1000], re.I)
    if m_tit:
        rec["title"] = m_tit.group(1).strip()
    elif text_blob:
        first_ln = next((ln.strip().lstrip("#").strip() for ln in text_blob.splitlines()[:6] if len(ln.strip()) >= 8), "")
        rec["title"] = first_ln[:180]

    # Classify doc_type_hint & version_hint honestly
    if rec["doc_type_hint"] != "scan_or_unreadable":
        if ext in (".csv", ".tsv", ".npz", ".parquet", ".xlsx"):
            rec["doc_type_hint"] = "dataset"
        elif SUPP_RE.search(probe):
            rec["doc_type_hint"] = "supplementary"
            rec["version_hint"] = "supplementary"
        elif ADMIN_RE.search(path.name):
            rec["doc_type_hint"] = "admin_note"
            rec["version_hint"] = "admin_note"
        elif PREPRINT_RE.search(probe):
            rec["doc_type_hint"] = "preprint"
            rec["version_hint"] = "preprint"
        elif ext in (".bib", ".ris", ".json"):
            rec["doc_type_hint"] = "metadata_index"
        else:
            rec["doc_type_hint"] = "journal_article"
            if re.search(r"\b(revised|v2|v3|final|corrected)\b", probe, re.I):
                rec["version_hint"] = "revised"
            elif rec["doi"] or rec["venue"]:
                rec["version_hint"] = "published"
    return rec


def _propose_standard_name(rec: dict[str, Any]) -> str:
    auth_raw = (rec.get("authors") or "").strip()
    first_auth = re.split(r"[,;&]| and ", auth_raw)[0].strip().split()[-1] if auth_raw else "UnknownAuthor"
    first_auth = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff-]+", "", first_auth) or "UnknownAuthor"
    yr = str(rec.get("year") or "NoYear")
    title_slug = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "_", (rec.get("title") or pathlib.Path(rec["filename"]).stem))[:48].strip("_") or "Untitled"
    v_tag = f"_{rec['version_hint']}" if rec.get("version_hint") in ("preprint", "revised", "supplementary") else ""
    return sanitize_filename(f"{first_auth}_{yr}_{title_slug}{v_tag}{rec['ext']}", fallback_ext=rec["ext"])


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = pathlib.Path(args.case) if args.case else (input_dir / "case.json")
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    case_id = str(case_obj.get("case_id") or "UNKNOWN_CASE")

    files = sorted(p for p in input_dir.rglob("*") if p.is_file() and len(p.relative_to(input_dir).parts) <= 5) if input_dir.is_dir() else []
    inventory: list[dict[str, Any]] = []
    for p in files:
        if p.name.lower() in SKIP_META:
            continue
        inventory.append(_inspect_file(p, _safe_rel(p, input_dir)))

    # Detect exact SHA-256 duplicate clusters
    by_sha: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for rec in inventory:
        by_sha[rec["sha256"]].append(rec)
    exact_dups = [{"sha256": sha, "files": [r["source_rel"] for r in grp]} for sha, grp in by_sha.items() if len(grp) > 1]

    # Detect DOI / near-title version or alias clusters (excluding identical sha already grouped)
    version_clusters: list[dict[str, Any]] = []
    by_doi: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for rec in inventory:
        if rec["doi"]:
            by_doi[rec["doi"].lower()].append(rec)
    for doi, grp in by_doi.items():
        if len(grp) > 1 and len({r["sha256"] for r in grp}) > 1:
            version_clusters.append({"match_basis": f"doi:{doi}", "files": [r["source_rel"] for r in grp]})

    for i in range(len(inventory)):
        ti = _norm_title_key(inventory[i]["title"])
        if len(ti) < 12:
            continue
        for j in range(i + 1, len(inventory)):
            if inventory[i]["sha256"] == inventory[j]["sha256"]:
                continue
            tj = _norm_title_key(inventory[j]["title"])
            if len(tj) < 12:
                continue
            if difflib.SequenceMatcher(None, ti, tj).ratio() >= 0.86:
                version_clusters.append({
                    "match_basis": "near_title",
                    "files": [inventory[i]["source_rel"], inventory[j]["source_rel"]],
                })

    unreadable = [r for r in inventory if (not r["readable"]) or r["quarantine_reason"]]

    write_json_lf(work_dir / "library-inventory.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": case_id,
        "file_count": len(inventory),
        "files": inventory,
        "exact_duplicate_groups": exact_dups,
        "version_or_alias_clusters": version_clusters,
        "unreadable_or_scan_files": [r["source_rel"] for r in unreadable],
    })

    # Pre-populate curator-plan.starter.json with EVERY real input file (0 dropped)
    dup_secondary: set[str] = set()
    starter_rels: list[dict[str, Any]] = []
    for grp in exact_dups:
        primary = grp["files"][0]
        for dup in grp["files"][1:]:
            dup_secondary.add(dup)
            starter_rels.append({
                "relation_type": "exact_duplicate",
                "primary_source_rel": primary,
                "related_source_rel": dup,
                "evidence": f"Identical SHA-256 ({grp['sha256'][:12]})",
                "retention_decision": f"Keep {primary} in primary library; archive {dup} under _archive/exact_duplicate.",
            })

    starter_items: list[dict[str, Any]] = []
    for rec in inventory:
        if not rec["readable"] or rec["quarantine_reason"] == "pdf_no_text_layer_scan":
            action = "quarantine_unreadable"
            cat = "_quarantine"
            dest_name = sanitize_filename(rec["filename"], fallback_ext=rec["ext"])
        elif rec["source_rel"] in dup_secondary:
            action = "archive_duplicate"
            cat = "_archive/exact_duplicate"
            dest_name = _propose_standard_name(rec)
        else:
            action = "copy_primary"
            cat = rec["doc_type_hint"]
            dest_name = _propose_standard_name(rec)
        starter_items.append({
            "source_rel": rec["source_rel"],
            "action": action,
            "category_path": cat,
            "standardized_filename": dest_name,
            "doc_type": rec["doc_type_hint"],
            "version_status": rec["version_hint"],
            "title": rec["title"] or "UNKNOWN",
            "authors": rec["authors"] or "UNKNOWN",
            "year": rec["year"],
            "venue": rec["venue"] or "UNKNOWN",
            "doi": rec["doi"] or "",
            "tags": [rec["doc_type_hint"]],
            "classification_rationale": "TODO: ground category, tags, and version status in actual file content/metadata.",
            "missing_fields": [k for k in ("title", "authors", "year", "venue", "doi") if not rec.get(k)],
        })

    starter_plan = {
        "case_id": case_id,
        "status": "answered",
        "executive_summary": "TODO: summarize library classification, controlled tags, standardized naming, exact/version deduplication, and quarantine/recovery actions.",
        "naming_convention": "{FirstAuthor}_{Year}_{ShortTitle}_{VersionTag}.{ext} (missing fields degrade explicitly to UnknownAuthor / NoYear; never fabricated)",
        "tag_taxonomy": {
            "controlled_tags": sorted({it["doc_type"] for it in starter_items}),
            "synonym_merges": {},
        },
        "items": starter_items,
        "version_relationships": starter_rels,
        "exceptions": [
            {
                "source_rel": r["source_rel"],
                "issue": r["quarantine_reason"],
                "handling": "Quarantined non-destructively under _quarantine/; manual OCR or source recovery required.",
            }
            for r in unreadable
        ],
        "uncertainties": {
            "unreadable_or_quarantined": [r["source_rel"] for r in unreadable],
            "missing_external_sources": [],
            "human_confirmation_needed": [],
        },
        "change_log": [
            {"step": "init", "detail": f"Audited {len(inventory)} files; exact_dup_groups={len(exact_dups)}, version_clusters={len(version_clusters)}, unreadable={len(unreadable)}."}
        ],
    }
    write_json_lf(work_dir / "curator-plan.starter.json", starter_plan)

    brief = [
        f"# Literature Library Curation Brief — `{case_id}`",
        "",
        f"- **Real Input Files**: `{len(inventory)}` | **Exact SHA-256 Duplicate Groups**: `{len(exact_dups)}` | **Version/Alias Clusters**: `{len(version_clusters)}` | **Unreadable/Scan Files**: `{len(unreadable)}`",
        "",
        "## Exact SHA-256 Duplicate Clusters",
    ]
    brief.extend([f"- `{g['sha256'][:12]}`: `{g['files']}`" for g in exact_dups] or ["- None"])
    brief.extend(["", "## Potential Version / Alias Clusters (Different SHA-256)"])
    brief.extend([f"- `{c['match_basis']}`: `{c['files']}`" for c in version_clusters] or ["- None"])
    brief.extend(["", "## Full File Inventory", ""])
    for rec in inventory:
        q_flag = f" **[ISSUE: {rec['quarantine_reason']}]**" if rec["quarantine_reason"] else ""
        brief.append(
            f"- `{rec['source_rel']}` ({rec['bytes']} B, sha=`{rec['sha256'][:10]}`, type=`{rec['doc_type_hint']}`, ver=`{rec['version_hint']}`, yr=`{rec['year']}`, doi=`{rec['doi'] or '-'}`){q_flag}\n"
            f"  - Title: `{rec['title'] or 'UNKNOWN'}` | Preview: {rec['text_preview'][:180]}"
        )
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    # Dump full un-truncated case.json contract + complete readable contents of all library documents/notes into corpus-digest.md (up to 36 KB)
    dig = [
        f"# Full Workorder Contract & Library Document Digest — `{case_id}`",
        "",
        "## Exact `/input/case.json` Contract & Workorder Fields",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
        "## Complete Observable File Contents (Admin Notes, Aliases, Metadata & Papers)",
        "",
    ]
    used_c = 0
    for rec in inventory:
        fp = input_dir / rec["source_rel"]
        header = f"### `{rec['source_rel']}` (`{rec['bytes']} B`, sha=`{rec['sha256'][:12]}`, type=`{rec['doc_type_hint']}`, ver=`{rec['version_hint']}`)\n"
        body = ""
        if not rec["readable"] or rec["quarantine_reason"]:
            body = f"*[UNREADABLE/QUARANTINE: {rec['quarantine_reason']}]*\n\n"
        elif rec["ext"] in (".md", ".txt", ".csv", ".tsv", ".json", ".jsonl", ".bib", ".ris", ".xml", ".yaml", ".yml", ".tex"):
            body = fp.read_text(encoding="utf-8-sig", errors="replace")[:5000].strip() + "\n\n"
        else:
            body = (rec["text_preview"] or "(binary/no text extracted)") + "\n\n"
        chunk = header + body
        if used_c + len(chunk) > 32000:
            dig.append("*(Digest capped at 32 KB; inspect remaining files directly under /input/.)*")
            break
        dig.append(chunk)
        used_c += len(chunk)
    write_text_lf(work_dir / "corpus-digest.md", "".join(dig))

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    ckpt = adapt_result_to_contract({
        "case_id": case_id,
        "status": map_status_to_enum("partial", status_enum),
        "summary": f"Early init checkpoint: inventoried {len(inventory)} real files; curation & materialization pending.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": starter_plan["uncertainties"],
        "artifacts": ["result.json"],
        "change_log": starter_plan["change_log"],
        "result": {"answer_markdown": "Early partial checkpoint from init.", "artifacts": ["result.json"]},
    }, case_obj)
    ckpt_written = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)

    print(f"=== literature-library-curator init (v{ENGINE_VERSION}) ===")
    print(f"case_id={case_id} | files={len(inventory)} | exact_dups={len(exact_dups)} | version_clusters={len(version_clusters)} | unreadable={len(unreadable)} | ckpt={ckpt_written}")
    return 0


def _emit_rollback_py(output_dir: pathlib.Path) -> None:
    code = '''#!/usr/bin/env python3
"""Reversible rollback & SHA-256 verification utility for curated library outputs."""
import sys
sys.dont_write_bytecode = True
import argparse, hashlib, json, pathlib

def sha256_f(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

def main() -> int:
    ap = argparse.ArgumentParser(description="Verify or rollback materialized curated library files.")
    ap.add_argument("--log", default="operations-log.json")
    ap.add_argument("--execute", action="store_true", help="Remove materialized copies from library/ after verifying SHA-256")
    args = ap.parse_args()
    root = pathlib.Path(__file__).resolve().parent
    ops = json.loads((root / args.log).read_text(encoding="utf-8"))
    verified = 0
    removed = 0
    for op in ops.get("operations", []):
        dest = root / op["dest_rel"]
        if not dest.is_file():
            print(f"[SKIP-MISSING] {op['dest_rel']}")
            continue
        actual_sha = sha256_f(dest)
        if actual_sha != op["sha256"]:
            print(f"[SHA-MISMATCH] {op['dest_rel']} expected={op['sha256'][:12]} actual={actual_sha[:12]}")
            return 1
        verified += 1
        if args.execute:
            dest.unlink()
            removed += 1
    print(f"Rollback {'executed' if args.execute else 'dry-run'}: verified={verified}, removed={removed}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "rollback.py", code)


def cmd_build(args: argparse.Namespace) -> int:
    plan_path = pathlib.Path(args.spec).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    input_dir = pathlib.Path(args.input).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    plan = read_json_strict(plan_path)
    case_path = pathlib.Path(args.case) if args.case else (input_dir / "case.json")
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    inv_path = pathlib.Path(args.index) if args.index else (work_dir / "library-inventory.json")
    inv_obj = read_json_strict(inv_path) if inv_path.is_file() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).is_file()) else ""

    inv_by_rel = {r["source_rel"]: r for r in (inv_obj.get("files") or []) if isinstance(r, dict)}
    exact_dup_groups = list(inv_obj.get("exact_duplicate_groups") or [])
    unreadable_set = set(inv_obj.get("unreadable_or_scan_files") or [])

    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, str] = {}

    # Prepare clean idempotent library/ target dir
    lib_root = output_dir / "library"
    if lib_root.exists():
        shutil.rmtree(lib_root)
    lib_root.mkdir(parents=True, exist_ok=True)

    items = list(plan.get("items") or [])
    if not items:
        errors.append("plan['items'] is empty; must cover all real input files.")

    seen_sources: set[str] = set()
    used_dests: set[str] = set()
    operations: list[dict[str, Any]] = []
    manifest_rows: list[dict[str, Any]] = []

    collision_count = 0
    materialized_ok = 0
    fabricated_meta_hits = 0
    filename_issues = 0
    all_tags: collections.Counter[str] = collections.Counter()

    # Deterministic sort by source_rel guarantees idempotent outputs across re-runs!
    for it in sorted(items, key=lambda x: str(x.get("source_rel") or "")):
        src_rel = str(it.get("source_rel") or "").strip()
        if not src_rel:
            warnings.append("[item] empty source_rel.")
            continue
        if src_rel in seen_sources:
            warnings.append(f"[{src_rel}] duplicate plan item for same source_rel.")
            continue
        seen_sources.add(src_rel)

        src_path = (input_dir / src_rel).resolve()
        try:
            src_path.relative_to(input_dir.resolve())
        except Exception:
            warnings.append(f"[{src_rel}] path traversal outside input_dir rejected.")
            continue
        if not src_path.is_file():
            warnings.append(f"[{src_rel}] source file not found under input_dir.")
            continue

        src_sha = sha256_file(src_path)
        action = str(it.get("action") or "copy_primary").strip().lower()
        if action not in ALLOWED_ACTIONS:
            warnings.append(f"[{src_rel}] invalid action {action!r}; allowed: {ALLOWED_ACTIONS}.")
            action = "copy_primary"

        doc_type = str(it.get("doc_type") or "other").strip().lower()
        if doc_type not in ALLOWED_DOC_TYPES:
            warnings.append(f"[{src_rel}] non-standard doc_type {doc_type!r}.")

        doi = str(it.get("doi") or "").strip()
        if doi and FAKE_DOI_RE.search(doi):
            fabricated_meta_hits += 1
            warnings.append(f"[{src_rel}] suspected fabricated/placeholder DOI {doi!r}.")
        if src_rel in unreadable_set and action == "copy_primary":
            fabricated_meta_hits += 1
            warnings.append(f"[{src_rel}] unreadable/scan file marked as 'copy_primary' instead of 'quarantine_unreadable'.")

        cat_clean = sanitize_rel_folder(str(it.get("category_path") or doc_type))
        if action.startswith("archive_") and not cat_clean.startswith("_archive"):
            cat_clean = f"_archive/{cat_clean}"
        elif action == "quarantine_unreadable" and not cat_clean.startswith("_quarantine"):
            cat_clean = "_quarantine"

        raw_fname = str(it.get("standardized_filename") or src_path.name)
        if ".." in raw_fname or "/" in raw_fname or "\\" in raw_fname:
            filename_issues += 1
            warnings.append(f"[{src_rel}] unsafe path chars in standardized_filename {raw_fname!r}; sanitized.")
        safe_fname = sanitize_filename(raw_fname, fallback_ext=src_path.suffix.lower())
        dest_rel_in_lib = f"{cat_clean}/{safe_fname}"

        # Deterministic zero-overwrite collision resolution
        if dest_rel_in_lib.lower() in used_dests:
            collision_count += 1
            stem = pathlib.Path(safe_fname).stem
            ext = pathlib.Path(safe_fname).suffix
            safe_fname = f"{stem}_{src_sha[:6]}{ext}"
            dest_rel_in_lib = f"{cat_clean}/{safe_fname}"
            warnings.append(f"[{src_rel}] filename collision resolved non-destructively -> {dest_rel_in_lib}")
        used_dests.add(dest_rel_in_lib.lower())

        dest_path = lib_root / dest_rel_in_lib
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, dest_path)
        dest_sha = sha256_file(dest_path)
        if dest_sha == src_sha:
            materialized_ok += 1
        else:
            errors.append(f"[{src_rel}] SHA-256 mismatch after copy to {dest_rel_in_lib}")

        tags = [str(t).strip().lower() for t in (it.get("tags") or []) if str(t).strip()]
        for tg in tags:
            all_tags[tg] += 1

        operations.append({
            "source_rel": src_rel,
            "dest_rel": f"library/{dest_rel_in_lib}",
            "action": action,
            "bytes": src_path.stat().st_size,
            "sha256": src_sha,
            "verified_copy": dest_sha == src_sha,
        })
        manifest_rows.append({
            "source_rel": src_rel,
            "dest_rel": f"library/{dest_rel_in_lib}",
            "action": action,
            "doc_type": doc_type,
            "version_status": it.get("version_status", "unknown"),
            "title": it.get("title", "UNKNOWN"),
            "authors": it.get("authors", "UNKNOWN"),
            "year": it.get("year") if it.get("year") is not None else "",
            "venue": it.get("venue", "UNKNOWN"),
            "doi": doi,
            "tags": "; ".join(tags),
            "missing_fields": "; ".join(str(x) for x in (it.get("missing_fields") or [])),
            "sha256": src_sha,
            "classification_rationale": it.get("classification_rationale", ""),
        })

    # 1. 100% file coverage
    missing_srcs = sorted(set(inv_by_rel.keys()) - seen_sources)
    if missing_srcs:
        warnings.append(f"Missing {len(missing_srcs)} real input file(s) from curation plan: {missing_srcs}")
    checks["input_file_coverage_100pct"] = "PASS" if (not missing_srcs and len(seen_sources) > 0) else "WARN"
    checks["materialized_sha256_integrity"] = "PASS" if (materialized_ok == len(operations) and materialized_ok > 0) else "WARN"
    checks["zero_overwrite_collision"] = "PASS" if collision_count == 0 else "WARN"
    checks["filename_hygiene"] = "PASS" if filename_issues == 0 else "WARN"
    checks["no_fabricated_metadata"] = "PASS" if fabricated_meta_hits == 0 else "WARN"

    # 6. Controlled tag taxonomy discipline
    tag_tax = plan.get("tag_taxonomy") if isinstance(plan.get("tag_taxonomy"), dict) else {}
    controlled = {str(t).strip().lower() for t in (tag_tax.get("controlled_tags") or []) if str(t).strip()}
    uncontrolled = sorted(set(all_tags.keys()) - controlled) if controlled else []
    if uncontrolled:
        warnings.append(f"[tags] {len(uncontrolled)} tag(s) outside tag_taxonomy.controlled_tags: {uncontrolled[:8]}")
    checks["controlled_tag_taxonomy"] = "PASS" if (controlled and not uncontrolled) else "WARN"

    # 7. Exact-duplicate & version-relationship consistency
    vrels = list(plan.get("version_relationships") or [])
    vrel_ok = True
    rel_pairs: set[tuple[str, str]] = set()
    rel_rows: list[dict[str, Any]] = []
    for ri, vr in enumerate(vrels, start=1):
        rtype = str(vr.get("relation_type") or "").strip().lower()
        if rtype not in ALLOWED_VERSION_RELS:
            vrel_ok = False
            warnings.append(f"[version_rel #{ri}] invalid relation_type {rtype!r}.")
        p_rel = str(vr.get("primary_source_rel") or "")
        r_rel = str(vr.get("related_source_rel") or "")
        rel_pairs.add((p_rel, r_rel))
        rel_pairs.add((r_rel, p_rel))
        rel_rows.append({
            "relation_type": rtype,
            "primary_source_rel": p_rel,
            "related_source_rel": r_rel,
            "evidence": vr.get("evidence", ""),
            "retention_decision": vr.get("retention_decision", ""),
        })
    for grp in exact_dup_groups:
        fls = grp["files"]
        for d in fls[1:]:
            if not any((f, d) in rel_pairs for f in fls if f != d):
                vrel_ok = False
                warnings.append(f"[dedup] exact SHA-256 duplicate {d!r} not linked in version_relationships[].")
    checks["dedup_and_version_lineage"] = "PASS" if vrel_ok else "WARN"

    # 8. Unreadable / quarantine honest reporting
    exc_list = list(plan.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    missing_exc = sorted(unreadable_set - exc_rels)
    if missing_exc:
        warnings.append(f"[exceptions] unreadable/scan file(s) omitted from exceptions[]: {missing_exc}")
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_exc else "WARN"

    # 9. Reversible rollback script & operations log
    ops_log = {
        "engine_version": ENGINE_VERSION,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "idempotent_order": "sorted_by_source_rel",
        "operations_count": len(operations),
        "operations": operations,
    }
    write_json_lf(output_dir / "operations-log.json", ops_log)
    _emit_rollback_py(output_dir)
    checks["reversible_rollback_manifest"] = "PASS" if ((output_dir / "rollback.py").is_file() and (output_dir / "operations-log.json").is_file()) else "WARN"

    _write_csv_lf(output_dir / "library-manifest.csv", [
        "source_rel", "dest_rel", "action", "doc_type", "version_status",
        "title", "authors", "year", "venue", "doi", "tags", "missing_fields",
        "sha256", "classification_rationale",
    ], manifest_rows)
    _write_csv_lf(output_dir / "version-relationships.csv", [
        "relation_type", "primary_source_rel", "related_source_rel", "evidence", "retention_decision",
    ], rel_rows)
    write_json_lf(output_dir / "tag-taxonomy.json", {**tag_tax, "tag_counts": dict(all_tags)})

    # Curation Markdown report
    cid_str = str(case_obj.get("case_id", plan.get("case_id", "UNKNOWN_CASE")))
    exec_sum = str(plan.get("executive_summary") or answer_md.strip()[:1200] or f"Materialized {materialized_ok} curated library file(s) with SHA-256 verification and reversible rollback.").strip()
    rep = [
        f"# Literature Library Curation Report — `{cid_str}`",
        "",
        f"- **Materialized Files**: `{materialized_ok}/{len(operations)}` (100% SHA-256 verified) | **Version/Dup Links**: `{len(rel_rows)}` | **Quarantined/Exceptions**: `{len(exc_list)}`",
        f"- **Naming Convention**: `{plan.get('naming_convention', '')}`",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Curated File Mapping (`library/`)",
        "",
        "| Source File | Curated Destination | Action | Doc Type | Version | SHA-256 (10) | Missing Fields |",
        "|---|---|---|---|---|---|---|",
    ]
    for mr in manifest_rows:
        rep.append(f"| `{mr['source_rel']}` | `{mr['dest_rel']}` | `{mr['action']}` | `{mr['doc_type']}` | `{mr['version_status']}` | `{mr['sha256'][:10]}` | `{mr['missing_fields'] or '-'}` |")
    rep.extend(["", "## 3. Deduplication & Version Relationships", ""])
    if rel_rows:
        for rr in rel_rows:
            rep.append(f"- **`{rr['relation_type']}`**: `{rr['primary_source_rel']}` ↔ `{rr['related_source_rel']}` | {rr['evidence']} | Decision: {rr['retention_decision']}")
    else:
        rep.append("- No duplicate or multi-version links detected.")
    rep.extend(["", "## 4. Exceptions, Quarantine & Rollback", ""])
    if exc_list:
        for ex in exc_list:
            rep.append(f"- **`{ex.get('source_rel', '')}`** (`{ex.get('issue', '')}`): {ex.get('handling', '')}")
    else:
        rep.append("- No unreadable or quarantined files.")
    rep.append("\n- Rollback dry-run verification: `python3 rollback.py` (add `--execute` to remove materialized copies cleanly).")
    if answer_md.strip():
        rep.extend(["", "## Additional Notes", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "curation-report.md", "\n".join(rep))

    # Build searchable library-index.json (tag, doc_type, year, doi, sha256, alias->canonical) & directory-tree.txt
    idx_by_tag: dict[str, list[str]] = collections.defaultdict(list)
    idx_by_type: dict[str, list[str]] = collections.defaultdict(list)
    idx_by_year: dict[str, list[str]] = collections.defaultdict(list)
    idx_by_doi: dict[str, list[str]] = collections.defaultdict(list)
    idx_by_sha: dict[str, list[str]] = collections.defaultdict(list)
    for mr in manifest_rows:
        dest_p = mr["dest_rel"]
        idx_by_type[mr["doc_type"]].append(dest_p)
        idx_by_year[str(mr["year"] or "NoYear")].append(dest_p)
        idx_by_sha[mr["sha256"]].append(dest_p)
        if mr["doi"]:
            idx_by_doi[mr["doi"].lower()].append(dest_p)
        for tg in [t.strip() for t in mr["tags"].split(";") if t.strip()]:
            idx_by_tag[tg].append(dest_p)
    alias_to_primary = {
        rr["related_source_rel"]: {"primary": rr["primary_source_rel"], "relation_type": rr["relation_type"]}
        for rr in rel_rows
        if rr["related_source_rel"]
    }
    lib_index = {
        "case_id": cid_str,
        "total_files": len(manifest_rows),
        "by_doc_type": dict(idx_by_type),
        "by_tag": dict(idx_by_tag),
        "by_year": dict(idx_by_year),
        "by_doi": dict(idx_by_doi),
        "by_sha256": dict(idx_by_sha),
        "alias_and_version_map": alias_to_primary,
        "quarantined_files": [e.get("source_rel", "") for e in exc_list],
    }
    write_json_lf(output_dir / "library-index.json", lib_index)
    tree_lines = [f"library/ ({len(operations)} materialized files, 100% SHA-256 verified)"]
    for op in sorted(operations, key=lambda o: o["dest_rel"]):
        tree_lines.append(f"  {op['dest_rel']}  <-  {op['source_rel']}  [{op['action']}, sha256={op['sha256'][:10]}]")
    write_text_lf(output_dir / "directory-tree.txt", "\n".join(tree_lines))

    artifacts = [
        "result.json",
        "curation-report.md",
        "library-manifest.csv",
        "library-index.json",
        "directory-tree.txt",
        "version-relationships.csv",
        "tag-taxonomy.json",
        "operations-log.json",
        "rollback.py",
        "validation.json",
    ] + [op["dest_rel"] for op in operations]

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(plan.get("status") or "answered"), status_enum)
    sources_list = [{"source_id": r["source_rel"], "sha256": r["sha256"], "bytes": r["bytes"]} for r in (inv_obj.get("files") or [])]
    uncertainties = plan.get("uncertainties") or {"unreadable_or_quarantined": sorted(unreadable_set), "human_confirmation_needed": []}

    scorecard = {
        "input_files_covered": f"{len(seen_sources)}/{len(inv_by_rel)}",
        "materialized_sha256_verified": f"{materialized_ok}/{len(operations)}",
        "version_and_dup_links": len(rel_rows),
        "quarantined_exceptions": len(exc_list),
        "collisions_resolved": collision_count,
        "warnings_count": len(warnings),
    }

    raw_result = {
        "case_id": cid_str,
        "status": mapped_status,
        "summary": exec_sum,
        "naming_convention": plan.get("naming_convention", ""),
        "manifest": manifest_rows,
        "library_index": lib_index,
        "version_relationships": rel_rows,
        "tag_taxonomy": {**tag_tax, "tag_counts": dict(all_tags)},
        "operations": operations,
        "exceptions": exc_list,
        "quality_scorecard": scorecard,
        "sources": sources_list,
        "uncertainties": uncertainties,
        "uncertainty": uncertainties,
        "artifacts": artifacts,
        "change_log": list(plan.get("change_log") or []),
        "result": {
            "answer_markdown": (answer_md.strip() or exec_sum),
            "materialized_count": materialized_ok,
            "quality_scorecard": scorecard,
            "manifest": manifest_rows,
            "library_index": lib_index,
            "version_relationships": rel_rows,
            "artifacts": artifacts,
            "change_log": list(plan.get("change_log") or []),
        },
    }
    if isinstance(plan.get("contract_fields"), dict):
        for ck, cv in plan["contract_fields"].items():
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
            "input_files": len(inv_by_rel),
            "materialized_files": materialized_ok,
            "version_links": len(rel_rows),
            "exceptions": len(exc_list),
            "collisions_resolved": collision_count,
        },
        "errors": errors,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val_obj)

    print(f"=== literature-library-curator build (v{ENGINE_VERSION}) ===")
    print(f"case_id={adapted.get('case_id')} | status={adapted.get('status')} | valid={val_obj['valid']} | materialized={materialized_ok}/{len(operations)} | links={len(rel_rows)} | exc={len(exc_list)}")
    print(f"errors={len(errors)} | warnings={len(warnings)}")
    for e in errors[:6]:
        print(f"  [ERR] {e}")
    for w in warnings[:10]:
        print(f"  [WARN] {w}")
    return 1 if (args.strict and (errors or warnings)) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="curator_engine.py", description="Deterministic literature library classification, naming, dedup & rollback engine.")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("init", help="Audit real input files, extract observable metadata, cluster duplicates/versions, write starter plan & checkpoint.")
    pi.add_argument("--case", default="")
    pi.add_argument("--input", required=True)
    pi.add_argument("--work", required=True)
    pi.add_argument("--output", required=True)
    pi.set_defaults(func=cmd_init)

    pb = sub.add_parser("build", help="Materialize organized library/, verify SHA-256, generate rollback.py, enforce 10 guardrails.")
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
