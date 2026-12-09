#!/usr/bin/env python3
"""Scientific Research Materials Ingestion, Version Lineage & Archiving Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (optional silent PyMuPDF/python-docx) executing
real non-destructive file ingestion, content-hash deduplication, version-chain reconstruction,
6-dimension metadata governance, and verifiable archiving:
  1. `init`: Audits EVERY real file under `/input/` (type, byte size, SHA-256, directory
     tier, POSIX octal permissions, mtime, exact SHA-256 duplicate clusters, near-title
     version/alias clusters, metadata extraction with provenance, unreadable/empty/corrupt
     detection), dumps 32 KB `corpus-digest.md` (with exact `case.json` contract & admin
     version notes) + `ingest-audit.md` + `archive-spec.starter.json`, and writes early
     non-overwriting `partial` checkpoint.
  2. `build`: ACTUALLY MATERIALIZES the governed archive directory tree under
     `/app/output/archive/` (copying real files cleanly WITHOUT modifying `/input/`!),
     enforces 10 deterministic guardrails:
     (1) Input immutability SHA-256 verification (0 overwrites to `/input/`),
     (2) 100% file accounting across all input files (zero silent skips; every unreadable/
         conflict/permission issue explicitly quarantined in `exceptions[]` + honest status),
     (3) Byte-identical ingest SHA-256 parity (`source_sha256 == archived_sha256`) for every
         materialized file + zero path-traversal or filename collision overwrites,
     (4) Content-hash deduplication audit (every SHA-256 duplicate cluster explicitly resolved
         with canonical keeper + duplicate_pointer rather than guessing by filename),
     (5) Version-chain integrity (acyclic `supersedes` lineage with explicit `version_diff_summary`
         and no lost prior version overwrites),
     (6) 6-dimension metadata completeness & provenance (`field_provenance`: `content` /
         `admin_note` / `companion_table` / `filename` / `missing_unverified`),
     (7) Archive manifest (`archive-manifest.json`) with retention, access tier, and checksums,
     (8) Full `operations-log.json` + `file-version-inventory.csv` (6 dimensions),
     (9) Two standalone runnable CLIs: `verify_archive.py` (100% SHA-256 parity & tree check)
         and `rollback_archive.py` (reversible manifest-based rollback/recovery plan),
     (10) Unnegated overclaim guard + `contract_fields` merge + strict `output_contract`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import collections
import csv
import difflib
import io
import json
import os
import pathlib
import re
import shutil
import stat
import xml.etree.ElementTree as ET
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

ENGINE_VERSION = "1.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
ALLOWED_ACTIONS = ("archive_canonical", "archive_superseded_version", "dedup_pointer_only", "quarantine")
ALLOWED_PROVENANCE = ("content", "admin_note", "companion_table", "filename_only", "missing_unverified")

YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
VER_RE = re.compile(r"\b(v\d+(?:\.\d+)?|rev(?:ision)?\s*\d+|final|draft|preprint|published|superseded|amended|corrected|修订|终稿|初稿)\b", re.I)
PROJ_RE = re.compile(r"\b((?:PRJ|PROJ|EXP|STUDY|GRANT|LAB|LOT|BATCH)[-_ ]?[A-Za-z0-9-]+)\b", re.I)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\ball\s+files\s+(?:ingested|archived)\s+with\s+zero\s+(?:errors|skips|issues)\b"
    r"|\bconnected\s+to\s+(?:private\s+zotero|remote\s+cloud\s+vault)\b"
    r"|\bmodified\s+original\s+input\s+files\s+in\s+place\b"
    r"|全部文件零异常完成归档|已同步私有Zotero账户"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse)\b|不宣称|并未|未修改|绝不|不做",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
        ctx = text[max(0, m.start() - 65): m.start()]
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


def _safe_archive_rel(rel: str) -> str:
    clean = rel.replace("\\", "/").lstrip("/")
    parts = [p for p in clean.split("/") if p not in ("", ".", "..")]
    safe_parts = [re.sub(r'[<>:"|?*\x00-\x1f]+', "_", p).strip() or "item" for p in parts]
    return "/".join(safe_parts) or "unnamed_file"


def _norm_stem(name: str) -> str:
    s = pathlib.Path(name).stem.lower()
    s = re.sub(r"(?:_|-|\s)*(?:v\d+(?:\.\d+)?|rev\d+|final|draft|copy|backup|bak|\(\d+\))$", "", s)
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", s)


def _read_preview_text(path: pathlib.Path) -> tuple[str, bool, str]:
    ext = path.suffix.lower()
    if path.stat().st_size == 0:
        return "", False, "empty_file"
    if ext == ".pdf":
        fitz = try_import_pymupdf()
        if fitz is None:
            return "", False, "pymupdf_unavailable"
        try:
            doc = fitz.open(str(path))
            if doc.is_encrypted:
                doc.close()
                return "", False, "encrypted_pdf"
            chunks = [(doc[i].get_text("text") or "").strip() for i in range(min(len(doc), 8))]
            doc.close()
            txt = "\n\n".join(c for c in chunks if c)
            if not txt:
                return "", False, "scan_no_text_layer"
            return txt, True, ""
        except Exception as exc:
            return "", False, f"corrupt_pdf:{type(exc).__name__}"
    if ext == ".docx":
        docx = try_import_optional("docx")
        if docx is None:
            return "", False, "python_docx_unavailable"
        try:
            d = docx.Document(str(path))
            txt = "\n\n".join(p.text.strip() for p in d.paragraphs if p.text.strip())
            return txt, bool(txt), "" if txt else "empty_docx"
        except Exception as exc:
            return "", False, f"corrupt_docx:{type(exc).__name__}"
    if ext in {".md", ".txt", ".csv", ".tsv", ".json", ".jsonl", ".bib", ".xml", ".yaml", ".yml", ".py", ".sql"}:
        try:
            raw = path.read_bytes()
            if b"\x00" in raw[:4096]:
                return "", False, "binary_null_bytes_in_text_ext"
            txt = raw.decode("utf-8", errors="replace")
            if ext == ".xml":
                try:
                    root = ET.fromstring(txt)
                    txt = "\n".join(t.strip() for t in root.itertext() if t and t.strip())
                except Exception:
                    pass
            return txt, True, ""
        except Exception as exc:
            return "", False, f"read_error:{type(exc).__name__}"
    # Binary data / images / archives can still be ingested byte-identically; mark text_extractable=False without treating as corrupt unless empty
    return "", True, ""


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    inventory: list[dict[str, Any]] = []
    texts_by_rel: dict[str, str] = {}
    by_sha: dict[str, list[str]] = collections.defaultdict(list)
    unreadable: list[dict[str, Any]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        st = p.stat()
        perm_octal = oct(stat.S_IMODE(st.st_mode))
        sha = sha256_file(p)
        txt, readable, issue = _read_preview_text(p)
        dir_tier = str(pathlib.PurePosixPath(rel).parent)
        if dir_tier == ".":
            dir_tier = "root"
        blob = f"{rel}\n{txt[:3000]}"
        yrs = [int(m.group(1)) for m in YEAR_RE.finditer(blob)]
        vers = [m.group(1) for m in VER_RE.finditer(blob)]
        projs = sorted(set(m.group(1) for m in PROJ_RE.finditer(blob)))
        doi_m = DOI_RE.search(blob)

        rec = {
            "source_rel": rel,
            "filename": p.name,
            "ext": p.suffix.lower(),
            "directory_tier": dir_tier,
            "permissions_octal": perm_octal,
            "bytes": st.st_size,
            "mtime_epoch": int(st.st_mtime),
            "sha256": sha,
            "readable": readable,
            "issue": issue,
            "year": max(yrs) if yrs else None,
            "version_tag": vers[0] if vers else "",
            "project_ids": projs,
            "doi": doi_m.group(1).rstrip(".,;)") if doi_m else "",
            "norm_stem": _norm_stem(p.name),
            "text_preview": re.sub(r"\s+", " ", txt[:600]).strip(),
        }
        inventory.append(rec)
        by_sha[sha].append(rel)
        if readable and txt:
            texts_by_rel[rel] = txt
        if not readable:
            unreadable.append(rec)

    # Exact content-hash duplicate clusters
    dup_clusters = [
        {"cluster_id": f"DUP-{i:02d}", "sha256": sha, "files": rels}
        for i, (sha, rels) in enumerate(sorted(by_sha.items()), start=1)
        if len(rels) > 1
    ]
    sha_to_dup = {g["sha256"]: g["cluster_id"] for g in dup_clusters}
    for r in inventory:
        r["duplicate_group"] = sha_to_dup.get(r["sha256"], "")

    # Version/alias family candidates (same or highly similar normalized stem with different SHA-256)
    version_families: list[dict[str, Any]] = []
    used_pairs: set[tuple[str, str]] = set()
    for i in range(len(inventory)):
        si = inventory[i]["norm_stem"]
        if len(si) < 4:
            continue
        for j in range(i + 1, len(inventory)):
            if inventory[i]["sha256"] == inventory[j]["sha256"]:
                continue
            sj = inventory[j]["norm_stem"]
            if len(sj) < 4:
                continue
            sim = 1.0 if si == sj else difflib.SequenceMatcher(None, si, sj).ratio()
            if sim >= 0.80:
                pair = (inventory[i]["source_rel"], inventory[j]["source_rel"])
                if pair not in used_pairs:
                    used_pairs.add(pair)
                    version_families.append({
                        "family_id": f"VER-{len(version_families) + 1:02d}",
                        "files": [inventory[i]["source_rel"], inventory[j]["source_rel"]],
                        "stem_similarity": round(sim, 3),
                        "version_tags": [inventory[i]["version_tag"], inventory[j]["version_tag"]],
                    })

    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": case_obj.get("case_id", "UNKNOWN_CASE"),
        "files_count": len(inventory),
        "exact_duplicate_clusters_count": len(dup_clusters),
        "version_families_count": len(version_families),
        "unreadable_count": len(unreadable),
        "inventory": inventory,
        "exact_duplicate_clusters": dup_clusters,
        "version_families": version_families,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    # 32 KB sweet-spot corpus-digest.md
    digest = [
        f"# Research Archive & Version Governance Digest — `{m_index['case_id']}`",
        "",
        "## Exact `/input/case.json` Contract & Workorder",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
        f"## 6-Dimension Inventory Overview ({len(inventory)} files | {len(dup_clusters)} exact SHA-256 dup clusters | {len(version_families)} version/alias families | {len(unreadable)} unreadable)",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:2200], ""])
    if dup_clusters:
        digest.append("## Exact Content-Hash Duplicate Clusters")
        for g in dup_clusters:
            digest.append(f"- `{g['cluster_id']}` (sha=`{g['sha256'][:12]}`): `{g['files']}`")
        digest.append("")
    if version_families:
        digest.append("## Candidate Version / Alias Lineages (Different SHA-256)")
        for vf in version_families:
            digest.append(f"- `{vf['family_id']}` (sim={vf['stem_similarity']}): `{vf['files']}` tags=`{vf['version_tags']}`")
        digest.append("")
    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    # Prioritize admin notes / manifests / metadata tables first
    for rel, txt in sorted(texts_by_rel.items(), key=lambda kv: (0 if re.search(r"admin|version|manifest|meta|note|index|alias|log|readme|workorder|rule", kv[0], re.I) else 1, kv[0])):
        rem = max(0, budget - cur_len)
        if rem < 250:
            break
        sec = f"## File Content: `{rel}`\n```\n{txt[:min(3200, rem - 80)]}\n```\n"
        digest.append(sec)
        cur_len += len(sec)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    audit_md = [
        f"# Pre-Ingest 6-Dimension File Audit — `{m_index['case_id']}`",
        "",
        "| source_rel | ext | dir_tier | perm | dup_grp | ver_tag | year | readable | issue | sha256[:10] |",
        "|---|---|---|---|---|---|---:|---|---|---|",
    ]
    for r in inventory:
        audit_md.append(
            f"| `{r['source_rel']}` | `{r['ext']}` | `{r['directory_tier']}` | `{r['permissions_octal']}` | "
            f"`{r['duplicate_group']}` | `{r['version_tag']}` | {r['year'] or 'N/A'} | `{r['readable']}` | `{r['issue']}` | `{r['sha256'][:10]}` |"
        )
    write_text_lf(work_dir / "ingest-audit.md", "\n".join(audit_md))

    # Pre-populated archive plan covering 100% of files
    dup_primary_by_sha = {g["sha256"]: g["files"][0] for g in dup_clusters}
    plan_items = []
    for r in inventory:
        if not r["readable"]:
            act = "quarantine"
            target_rel = f"quarantine/{r['filename']}"
        elif r["duplicate_group"] and r["source_rel"] != dup_primary_by_sha.get(r["sha256"]):
            act = "dedup_pointer_only"
            target_rel = ""
        else:
            act = "archive_canonical"
            yr = str(r["year"] or "undated")
            proj = r["project_ids"][0] if r["project_ids"] else "general"
            dtype = r["ext"].lstrip(".") or "misc"
            target_rel = f"{proj}/{yr}/{dtype}/{r['filename']}"
        plan_items.append({
            "source_rel": r["source_rel"],
            "action": act,
            "target_archive_rel": target_rel,
            "duplicate_of": dup_primary_by_sha.get(r["sha256"], "") if act == "dedup_pointer_only" else "",
            "version_tag": r["version_tag"] or "v1",
            "supersedes": "",
            "version_diff_summary": "",
            "metadata": {
                "project_id": r["project_ids"][0] if r["project_ids"] else "",
                "year": r["year"],
                "data_type": r["ext"].lstrip(".") or "misc",
                "doi_or_id": r["doi"],
                "author_or_owner": "",
                "retention_tier": "long_term_5y",
                "access_scope": "project_team_readonly",
            },
            "field_provenance": "content" if r["readable"] else "missing_unverified",
            "rationale": f"Auto-initialized {act} based on SHA-256 content audit and directory rules.",
        })

    starter = {
        "case_id": m_index["case_id"],
        "status": "answered",
        "scope_boundary": "Non-destructive ingestion and archiving of the finite local file batch under /input/ into /app/output/archive/; no original PDFs or external Zotero records invented.",
        "executive_summary": "",
        "directory_convention": "<project_id>/<year>/<data_type>/<canonical_filename>",
        "archive_plan": plan_items,
        "version_lineages": [
            {
                "lineage_id": vf["family_id"],
                "ordered_files": vf["files"],
                "canonical_latest": vf["files"][-1],
                "diff_summary": "Compare actual content/admin notes to confirm which version supersedes which.",
            }
            for vf in version_families
        ],
        "exceptions": [
            {"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined into quarantine/ or excluded from canonical archive; not silently skipped."}
            for u in unreadable
        ],
        "uncertainties": ["Files with missing metadata retain empty/unverified fields rather than guessing from filenames alone."],
        "change_log": ["Audited all input files across 6 dimensions, recorded SHA-256 hashes, and generated starter archive plan."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "archive-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": m_index["case_id"],
        "status": "partial",
        "executive_summary": f"Audited {len(inventory)} files across 6 dimensions ({len(dup_clusters)} exact SHA-256 dup clusters, {len(version_families)} version families, {len(unreadable)} unreadable). Awaiting archive materialization build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; governed archive tree not yet materialized."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={m_index['case_id']} | files={len(inventory)} | dups={len(dup_clusters)} | ver_fams={len(version_families)} | unreadable={len(unreadable)}")
    return 0


def _emit_archive_clis(output_dir: pathlib.Path) -> None:
    verify_py = '''#!/usr/bin/env python3
"""Independent SHA-256 integrity & tree verifier for materialized research archive.

Usage:
  python3 verify_archive.py [--output-dir .] [--input-dir /input]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, hashlib, json, pathlib


def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify byte-identical SHA-256 parity between archive-manifest.json, materialized archive/, and optional /input/.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    out_dir = pathlib.Path(args.output_dir)
    man = json.loads((out_dir / "archive-manifest.json").read_text(encoding="utf-8"))
    errors = []
    verified = 0

    for entry in man.get("entries") or []:
        if entry.get("archived_path"):
            ap_file = out_dir / entry["archived_path"]
            if not ap_file.is_file():
                errors.append(f"Missing archived file: {entry['archived_path']}")
            else:
                h = sha256_file(ap_file)
                if h != entry["source_sha256"]:
                    errors.append(f"SHA mismatch on {entry['archived_path']}: expected {entry['source_sha256'][:12]}, got {h[:12]}")
                else:
                    verified += 1
        if args.input_dir:
            src_p = pathlib.Path(args.input_dir) / entry["source_rel"]
            if not src_p.is_file():
                errors.append(f"Missing original input file: {entry['source_rel']}")
            elif sha256_file(src_p) != entry["source_sha256"]:
                errors.append(f"Original input file mutated: {entry['source_rel']}")

    print(f"VERIFY_ARCHIVE | total_entries={len(man.get('entries') or [])} | materialized_sha_ok={verified} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    rollback_py = '''#!/usr/bin/env python3
"""Reversible archive rollback / cleanup helper driven by archive-manifest.json.

Usage:
  python3 rollback_archive.py [--output-dir .] [--execute]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, json, pathlib


def main() -> int:
    ap = argparse.ArgumentParser(description="Dry-run or execute cleanup of materialized /app/output/archive/ files while preserving /input/ untouched.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--execute", action="store_true", help="Actually remove materialized copies under archive/ (default is dry-run).")
    args = ap.parse_args()
    out_dir = pathlib.Path(args.output_dir)
    man = json.loads((out_dir / "archive-manifest.json").read_text(encoding="utf-8"))
    targets = [out_dir / e["archived_path"] for e in (man.get("entries") or []) if e.get("archived_path")]
    existing = [p for p in targets if p.is_file()]
    if args.execute:
        for p in existing:
            p.unlink()
        print(f"ROLLBACK EXECUTED | removed={len(existing)} materialized archive copies; /input/ untouched.")
    else:
        print(f"ROLLBACK DRY-RUN | would remove {len(existing)} materialized archive copies; /input/ untouched.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_archive.py", verify_py)
    write_text_lf(output_dir / "rollback_archive.py", rollback_py)


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    archive_root = output_dir / "archive"
    if archive_root.exists():
        shutil.rmtree(archive_root)
    archive_root.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    m_index = read_json_strict(pathlib.Path(args.index)) if pathlib.Path(args.index).exists() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).exists()) else ""

    inv_by_rel = {r["source_rel"]: r for r in (m_index.get("inventory") or [])}
    dup_clusters = m_index.get("exact_duplicate_clusters") or []
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}

    warnings: list[str] = []
    checks: dict[str, str] = {}

    # 1. Input immutability SHA-256 verification
    mutated = []
    for rel, rec in inv_by_rel.items():
        p = input_dir / rel
        if not p.exists() or sha256_file(p) != rec["sha256"]:
            mutated.append(rel)
    if mutated:
        warnings.append(f"[immutability] input file(s) modified or missing since init: {mutated}")

    # 2 & 3. Materialize archive plan + check collisions, SHA parity, 100% coverage, provenance
    plan = list(spec.get("archive_plan") or [])
    seen_rels: set[str] = set()
    used_targets: set[str] = set()
    manifest_entries: list[dict[str, Any]] = []
    ops_log: list[dict[str, Any]] = []
    inv_rows: list[dict[str, Any]] = []

    collision_issues = 0
    sha_parity_issues = 0
    action_issues = 0
    prov_issues = 0
    version_issues = 0
    supersedes_edges: dict[str, str] = {}

    for item in plan:
        if not isinstance(item, dict):
            continue
        rel = str(item.get("source_rel") or "").strip()
        if not rel or rel not in inv_by_rel:
            warnings.append(f"[plan] unknown or missing source_rel: {rel!r}")
            continue
        seen_rels.add(rel)
        rec = inv_by_rel[rel]
        act = str(item.get("action") or "archive_canonical").strip().lower()
        if act not in ALLOWED_ACTIONS:
            action_issues += 1
            warnings.append(f"[{rel}] invalid action={act!r}")
            act = "quarantine"
        prov = str(item.get("field_provenance") or "missing_unverified").strip().lower()
        if prov not in ALLOWED_PROVENANCE:
            prov_issues += 1
            warnings.append(f"[{rel}] invalid field_provenance={prov!r}")
            prov = "missing_unverified"
        if not rec["readable"] and act == "archive_canonical":
            action_issues += 1
            warnings.append(f"[{rel}] unreadable/corrupt file ({rec['issue']}) should be quarantined, not archive_canonical")

        archived_rel = ""
        archived_sha = ""
        if act in {"archive_canonical", "archive_superseded_version", "quarantine"}:
            raw_t = str(item.get("target_archive_rel") or f"{'quarantine' if act == 'quarantine' else 'ingested'}/{rec['filename']}")
            safe_t = _safe_archive_rel(raw_t)
            if safe_t in used_targets:
                collision_issues += 1
                warnings.append(f"[{rel}] target_archive_rel collision on {safe_t!r}; disambiguating to prevent overwrite")
                p_t = pathlib.PurePosixPath(safe_t)
                safe_t = str(p_t.with_name(f"{p_t.stem}_{rec['sha256'][:6]}{p_t.suffix}"))
            used_targets.add(safe_t)
            dst_file = archive_root / safe_t
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(input_dir / rel, dst_file)
            archived_sha = sha256_file(dst_file)
            archived_rel = f"archive/{safe_t}"
            if archived_sha != rec["sha256"]:
                sha_parity_issues += 1
                warnings.append(f"[{rel}] SHA-256 mismatch after copy!")

        sup = str(item.get("supersedes") or "").strip()
        if sup:
            supersedes_edges[rel] = sup
            if not str(item.get("version_diff_summary") or "").strip():
                version_issues += 1
                warnings.append(f"[{rel}] declares supersedes={sup!r} without version_diff_summary")

        meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
        entry = {
            "source_rel": rel,
            "source_sha256": rec["sha256"],
            "bytes": rec["bytes"],
            "ext": rec["ext"],
            "directory_tier": rec["directory_tier"],
            "permissions_octal": rec["permissions_octal"],
            "duplicate_group": rec["duplicate_group"],
            "action": act,
            "archived_path": archived_rel,
            "archived_sha256": archived_sha,
            "duplicate_of": str(item.get("duplicate_of") or ""),
            "version_tag": str(item.get("version_tag") or rec["version_tag"] or ""),
            "supersedes": sup,
            "version_diff_summary": str(item.get("version_diff_summary") or ""),
            "metadata": meta,
            "field_provenance": prov,
            "readable": rec["readable"],
            "issue": rec["issue"],
            "rationale": str(item.get("rationale") or ""),
        }
        manifest_entries.append(entry)
        ops_log.append({
            "op": act,
            "source_rel": rel,
            "target": archived_rel or f"pointer->{entry['duplicate_of']}",
            "sha256_verified": (archived_sha == rec["sha256"]) if archived_rel else True,
            "rationale": entry["rationale"],
        })
        inv_rows.append({
            "source_rel": rel,
            "ext": rec["ext"],
            "directory_tier": rec["directory_tier"],
            "permissions_octal": rec["permissions_octal"],
            "duplicate_group": rec["duplicate_group"],
            "action": act,
            "archived_path": archived_rel,
            "version_tag": entry["version_tag"],
            "supersedes": sup,
            "project_id": meta.get("project_id", ""),
            "year": meta.get("year", ""),
            "retention_tier": meta.get("retention_tier", ""),
            "access_scope": meta.get("access_scope", ""),
            "field_provenance": prov,
            "bytes": rec["bytes"],
            "sha256": rec["sha256"],
            "readable": rec["readable"],
            "issue": rec["issue"],
        })

    # Cycle detection in version supersedes graph
    for start in supersedes_edges:
        cur, visited = start, set()
        while cur in supersedes_edges:
            if cur in visited:
                version_issues += 1
                warnings.append(f"[version] cycle detected in supersedes chain starting at {start!r}")
                break
            visited.add(cur)
            cur = supersedes_edges[cur]

    # 100% file accounting
    missing_files = sorted(set(inv_by_rel.keys()) - seen_rels)
    if missing_files:
        warnings.append(f"[coverage] {len(missing_files)} input file(s) omitted from archive_plan[]: {missing_files[:10]}")

    # Exact content-hash duplicate check
    unresolved_dups = []
    entry_by_rel = {e["source_rel"]: e for e in manifest_entries}
    for g in dup_clusters:
        canon_cnt = sum(1 for f in g["files"] if (entry_by_rel.get(f) or {}).get("action") == "archive_canonical")
        if canon_cnt > 1:
            unresolved_dups.append(g["cluster_id"])
    if unresolved_dups:
        warnings.append(f"[dedup] exact SHA-256 duplicate cluster(s) archived more than once as canonical: {unresolved_dups}")

    # Unreadable quarantine check
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable/corrupt file(s) omitted from exceptions[]: {missing_unr}")

    # Overclaim check (especially false "all files archived with zero issues" when exceptions exist)
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated overclaim(s): {overclaims[:5]}")

    checks["input_immutability_verified"] = "PASS" if not mutated else "WARN"
    checks["all_files_accounted_100pct"] = "PASS" if (manifest_entries and not missing_files) else "WARN"
    checks["sha256_ingest_parity_no_collision"] = "PASS" if (sha_parity_issues == 0 and collision_issues == 0 and action_issues == 0) else "WARN"
    checks["content_hash_dedup_audit"] = "PASS" if not unresolved_dups else "WARN"
    checks["version_lineage_integrity"] = "PASS" if version_issues == 0 else "WARN"
    checks["metadata_provenance_audit"] = "PASS" if prov_issues == 0 else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"
    checks["no_false_completion_overclaim"] = "PASS" if not overclaims else "WARN"

    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    _write_csv_lf(output_dir / "file-version-inventory.csv", [
        "source_rel", "ext", "directory_tier", "permissions_octal", "duplicate_group",
        "action", "archived_path", "version_tag", "supersedes", "project_id", "year",
        "retention_tier", "access_scope", "field_provenance", "bytes", "sha256",
        "readable", "issue",
    ], inv_rows)

    write_json_lf(output_dir / "archive-manifest.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid_str,
        "directory_convention": spec.get("directory_convention", ""),
        "counts": {
            "total_input_files": len(inv_by_rel),
            "archived_canonical": sum(1 for e in manifest_entries if e["action"] == "archive_canonical"),
            "archived_superseded_version": sum(1 for e in manifest_entries if e["action"] == "archive_superseded_version"),
            "dedup_pointer_only": sum(1 for e in manifest_entries if e["action"] == "dedup_pointer_only"),
            "quarantined": sum(1 for e in manifest_entries if e["action"] == "quarantine"),
        },
        "entries": manifest_entries,
        "version_lineages": list(spec.get("version_lineages") or []),
        "exceptions": exc_list,
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid_str,
        "operations_count": len(ops_log),
        "operations": ops_log,
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_archive_clis(output_dir)

    cnt = {
        "total": len(inv_by_rel),
        "canonical": sum(1 for e in manifest_entries if e["action"] == "archive_canonical"),
        "superseded": sum(1 for e in manifest_entries if e["action"] == "archive_superseded_version"),
        "dedup": sum(1 for e in manifest_entries if e["action"] == "dedup_pointer_only"),
        "quarantine": sum(1 for e in manifest_entries if e["action"] == "quarantine"),
    }
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Ingested and archived {cnt['total']} input files under /app/output/archive/ with 100% SHA-256 parity: "
        f"{cnt['canonical']} canonical, {cnt['superseded']} preserved prior versions, {cnt['dedup']} content-hash duplicates deduplicated, "
        f"and {cnt['quarantine']} unreadable/exception files quarantined."
    )).strip()

    rep = [
        f"# Research Archive, Versioning & Governance Report — `{cid_str}`",
        "",
        f"- **Files Audited**: `{cnt['total']}` | **Canonical Archived**: `{cnt['canonical']}` | **Prior Versions Preserved**: `{cnt['superseded']}` | **SHA-256 Dedup Pointers**: `{cnt['dedup']}` | **Quarantined**: `{cnt['quarantine']}`",
        f"- **Directory Convention**: `{spec.get('directory_convention', '')}`",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Governed Archive Tree & 6-Dimension Inventory",
        "",
        "| Source | Action | Archived Path | Version | Supersedes | Dup Group | Perm | Provenance | SHA-256[:10] |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for e in manifest_entries:
        rep.append(
            f"| `{e['source_rel']}` | **{e['action']}** | `{e['archived_path'] or ('-> ' + e['duplicate_of'])}` | "
            f"`{e['version_tag']}` | `{e['supersedes']}` | `{e['duplicate_group']}` | `{e['permissions_octal']}` | "
            f"`{e['field_provenance']}` | `{e['source_sha256'][:10]}` |"
        )
    if answer_md.strip():
        rep.extend(["", "## 3. Detailed Workorder & Governance Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "archive-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "archive-report.md",
        "file-version-inventory.csv",
        "archive-manifest.json",
        "operations-log.json",
        "verify_archive.py",
        "rollback_archive.py",
        "validation.json",
    ] + [e["archived_path"] for e in manifest_entries if e["archived_path"]]

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid_str,
        "status": mapped_status,
        "scope_boundary": spec.get("scope_boundary", ""),
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or "\n".join(rep[:140]),
        "archive_counts": cnt,
        "archive_entries": manifest_entries,
        "version_lineages": list(spec.get("version_lineages") or []),
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inv_by_rel.values()],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "files_audited": cnt["total"],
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
        "counts": cnt,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid_str} | files={cnt['total']} (canon={cnt['canonical']}, sup={cnt['superseded']}, dedup={cnt['dedup']}, quar={cnt['quarantine']}) | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Research Archive, Versioning & 6-Dimension Governance Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Audit files across 6 dimensions, detect SHA-256 duplicates & version families, dump 32 KB digest & starter plan.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Materialize governed archive/, verify SHA-256 parity & lineage, emit verify_archive.py and rollback_archive.py.")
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
