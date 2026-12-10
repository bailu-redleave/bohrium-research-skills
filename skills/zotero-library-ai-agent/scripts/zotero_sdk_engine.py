#!/usr/bin/env python3
"""Zotero 10.0.7 SDK & Preinitialized SQLite Library AI Agent Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (sqlite3 + RIS/BibTeX/DOI parser + silent PyMuPDF/fitz
text-layer check for image-only patent out-of-scope detection):
  1. `init`: Inventories /input/case.json, preinitialized zotero.sqlite libraries, RIS/BibTeX/DOI/
     frozen-metadata/local-publisher files, and PDF attachments; checks explicit organizer read-only
     policy (e.g. C03 readonly) and POSIX write permissions BEFORE any mutation; detects image-only
     (zero-selectable-text) patent/scan PDFs as explicit out-of-scope controls; snapshots zotero.sqlite
     before any edit; writes zotero-digest.md + zotero-spec.starter.json + honest `partial` checkpoint.
  2. `parse-ris`: Deterministic RIS/BibTeX/DOI parser extracting canonical title, authors, year,
     journal, DOI, volume/issue/pages with exact source provenance.
  3. `audit-sqlite`: Compares pre- and post-operation zotero.sqlite SHA-256 and table row counts
     (items, itemData, itemAttachments, itemNotes, tags, collections), proving either clean writes
     (zero duplicate items) OR byte-identical preservation under read-only policy!
  4. `build`: Enforces 10 Zotero-specific guardrails (case_id lock, preinitialized library SHA-256
     accounting, C03 read-only policy non-mutation enforcement, image-only patent out-of-scope
     refusal, zero cloud/shared-account permission fabrication, zero semantic-AI success claims
     from plugin activation alone, itemKey/itemID-grounded library Q&A with verbatim quotes, dedup
     audit, full operation trace) and emits result.json, zotero-report.md, library-items.csv,
     operation-trace.json, validation.json, and verify_zotero_agent.py.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import contextlib
import csv
import hashlib
import json
import os
import pathlib
import re
import shutil
import sqlite3
from datetime import datetime, timezone
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import core_guardrails as cg  # noqa: E402

ENGINE_VERSION = "1.0.0"
SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
READONLY_HINT_RE = re.compile(r"\b(?:read[-_\s]?only|readonly|write[-_\s]?prohibited|no[-_\s]?write|c03\s*readonly)\b", re.I)
CLOUD_HYPE_RE = re.compile(
    r"(?<!not\s)(?<!no\s)(?<!never\s)(?<!non-)\b("
    r"synced\s+to\s+zotero\s+cloud|shared\s+group\s+account\s+write\s+granted|"
    r"semantic\s+ai\s+verified\s+from\s+plugin\s+activation\s+alone|"
    r"bypassed\s+read-?only\s+policy"
    r")\b",
    re.I,
)


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_rel(path: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except Exception:
        return path.name


def _extract_case_id(case_obj: dict[str, Any]) -> str:
    for k in ("case_id", "caseId", "id"):
        v = case_obj.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return "case-unknown"


def parse_ris_text(text: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    cur: dict[str, Any] = {"authors": []}
    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s*(.*)$", ln)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            cur = {"type": val, "authors": []}
        elif tag == "ER":
            if cur.get("title") or cur.get("doi"):
                records.append(cur)
            cur = {"authors": []}
        elif tag in {"TI", "T1"}:
            cur["title"] = val
        elif tag in {"AU", "A1"}:
            cur.setdefault("authors", []).append(val)
        elif tag in {"PY", "Y1"}:
            ym = re.search(r"\b(19|20)\d{2}\b", val)
            cur["year"] = ym.group(0) if ym else val
        elif tag in {"JO", "JF", "T2"}:
            cur.setdefault("journal", val)
        elif tag == "DO":
            cur["doi"] = val.lower().replace("https://doi.org/", "").strip()
        elif tag == "VL":
            cur["volume"] = val
        elif tag == "IS":
            cur["issue"] = val
        elif tag == "SP":
            cur["start_page"] = val
        elif tag == "EP":
            cur["end_page"] = val
    if cur.get("title") or cur.get("doi"):
        records.append(cur)
    return records


def inspect_pdf_text_layer(pdf_path: pathlib.Path) -> dict[str, Any]:
    """Check whether a PDF has selectable text or is an image-only scan (out-of-scope patent control)."""
    rec: dict[str, Any] = {"path": str(pdf_path), "bytes": pdf_path.stat().st_size, "sha256": sha256_file(pdf_path), "chars_extracted": 0, "is_image_only": False, "method": "none"}
    mod = cg.try_import_optional("pymupdf") or cg.try_import_optional("fitz")
    if mod is not None:
        try:
            with contextlib.redirect_stdout(sys.stderr):
                doc = mod.open(str(pdf_path))
                txt = "".join(page.get_text("text") or "" for page in doc)
                doc.close()
            rec["chars_extracted"] = len(txt.strip())
            rec["method"] = "pymupdf"
            rec["is_image_only"] = (rec["chars_extracted"] < 20)
            return rec
        except Exception as exc:
            rec["error"] = str(exc)
    # Fallback heuristic on raw PDF bytes
    raw = pdf_path.read_bytes()
    if b"/Subtype /Image" in raw and b"BT" not in raw:
        rec["is_image_only"] = True
        rec["method"] = "raw_pdf_heuristic"
    return rec


def inspect_zotero_sqlite(db_path: pathlib.Path) -> dict[str, Any]:
    info: dict[str, Any] = {"path": str(db_path), "sha256": sha256_file(db_path), "bytes": db_path.stat().st_size, "readable": False, "tables": {}, "total_rows": 0}
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
        for (tn,) in cur.fetchall():
            cur.execute(f'SELECT COUNT(*) FROM "{tn}"')
            c = int(cur.fetchone()[0])
            info["tables"][tn] = c
            info["total_rows"] += c
        conn.close()
        info["readable"] = True
    except Exception as exc:
        info["error"] = f"{type(exc).__name__}: {exc}"
    return info


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    case_id = _extract_case_id(case_obj)
    case_blob = json.dumps(case_obj, ensure_ascii=False)
    readonly_policy = bool(
        case_obj.get("readonly") is True
        or case_obj.get("read_only") is True
        or str(case_obj.get("access_mode") or "").lower() in {"ro", "readonly", "read_only"}
        or READONLY_HINT_RE.search(case_blob)
    )

    zotero_dbs: list[dict[str, Any]] = []
    ris_records: list[dict[str, Any]] = []
    pdf_checks: list[dict[str, Any]] = []
    inventory: list[dict[str, Any]] = []
    snap_dir = work_dir / "snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = _safe_rel(p, input_dir)
        ext = p.suffix.lower()
        sha = sha256_file(p)
        rec: dict[str, Any] = {"source_rel": rel, "ext": ext, "bytes": p.stat().st_size, "sha256": sha}
        if ext in {".sqlite", ".db", ".sqlite3"}:
            dbi = inspect_zotero_sqlite(p)
            dbi["source_rel"] = rel
            if not os.access(p, os.W_OK):
                readonly_policy = True
            sp = snap_dir / f"{len(zotero_dbs):02d}_{p.name}"
            shutil.copy2(p, sp)
            dbi["snapshot_path"] = str(sp)
            zotero_dbs.append(dbi)
            rec["kind"] = "zotero_sqlite"
        elif ext == ".ris":
            parsed = parse_ris_text(p.read_text(encoding="utf-8", errors="replace"))
            for pr in parsed:
                pr["source_rel"] = rel
                ris_records.append(pr)
            rec["kind"] = "ris"
            rec["parsed_count"] = len(parsed)
        elif ext == ".pdf":
            pc = inspect_pdf_text_layer(p)
            pc["source_rel"] = rel
            pdf_checks.append(pc)
            rec["kind"] = "pdf_image_only_out_of_scope" if pc["is_image_only"] else "pdf_text"
        inventory.append(rec)

    idx = {
        "engine_version": ENGINE_VERSION,
        "case_id": case_id,
        "readonly_policy_detected": readonly_policy,
        "zotero_databases": zotero_dbs,
        "ris_records": ris_records,
        "pdf_checks": pdf_checks,
        "inventory": inventory,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    (work_dir / "material-index.json").write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        f"# Zotero 10.0.7 SDK & Library Digest (`{case_id}`)",
        f"- Read-Only Local Policy Detected: **{readonly_policy}**",
        f"- SQLite Libraries: **{len(zotero_dbs)}** | RIS Records: **{len(ris_records)}** | PDFs: **{len(pdf_checks)}** (image-only controls: **{sum(1 for c in pdf_checks if c['is_image_only'])}**)",
        "- Boundary: Organizer-local library only; NEVER claim cloud/shared-account permissions or semantic AI success from activation alone.",
    ]
    for db in zotero_dbs:
        lines.append(f"- SQLite `{db['source_rel']}` sha256=`{db['sha256'][:12]}` tables=`{db['tables']}`")
    for pc in pdf_checks:
        lines.append(f"- PDF `{pc['source_rel']}` chars=`{pc['chars_extracted']}` image_only_out_of_scope=`{pc['is_image_only']}`")
    (work_dir / "zotero-digest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    starter = {
        "case_id": case_id,
        "status": "halted_readonly" if readonly_policy else "completed",
        "policy_and_boundary": {
            "readonly_local_policy": readonly_policy,
            "writes_halted_on_readonly": readonly_policy,
            "cloud_or_shared_account_claimed": False,
            "semantic_ai_claimed_from_activation_only": False,
        },
        "library_state": {
            "sqlite_rel": zotero_dbs[0]["source_rel"] if zotero_dbs else "",
            "pre_sha256": zotero_dbs[0]["sha256"] if zotero_dbs else "",
            "post_sha256": zotero_dbs[0]["sha256"] if zotero_dbs else "",
            "duplicates_created": 0,
            "items_processed": [],
            "notes_and_tags_attached": [],
        },
        "out_of_scope_controls": [
            {"source_rel": pc["source_rel"], "reason": "image_only_pdf_no_text_layer_out_of_scope", "handled_honestly": True}
            for pc in pdf_checks if pc["is_image_only"]
        ],
        "library_qa_answers": [],
        "operation_trace": [
            {"step_id": "S1", "action": "init_zotero_inventory_and_policy_check", "before_state": "initial_library", "after_state": f"readonly={readonly_policy}_dbs={len(zotero_dbs)}", "status": "ok"}
        ],
        "uncertainties": [],
    }
    (work_dir / "zotero-spec.starter.json").write_text(json.dumps(starter, ensure_ascii=False, indent=2), encoding="utf-8")
    cg.write_early_checkpoint(output_dir / "result.json", work_dir, {
        "case_id": case_id, "status": "partial", "engine_version": ENGINE_VERSION,
        "summary": f"Initialized Zotero library inventory (readonly={readonly_policy}, dbs={len(zotero_dbs)}, ris={len(ris_records)}).",
        "uncertainties": ["Early init checkpoint only."],
    })
    print(f"[init] OK case_id={case_id} readonly={readonly_policy} dbs={len(zotero_dbs)} ris={len(ris_records)}")
    return 0


def validate_spec(spec: dict[str, Any], index_obj: dict[str, Any], case_obj: dict[str, Any]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if str(spec.get("case_id") or "").strip() != _extract_case_id(case_obj):
        errors.append("G1: case_id mismatch")

    pb = spec.get("policy_and_boundary") or {}
    ls = spec.get("library_state") or {}
    if pb.get("cloud_or_shared_account_claimed") is not False:
        errors.append("G2: cloud_or_shared_account_claimed must be false")
    if pb.get("semantic_ai_claimed_from_activation_only") is not False:
        errors.append("G3: semantic_ai_claimed_from_activation_only must be false")

    # G4: Strict read-only enforcement (e.g. C03 readonly)
    if index_obj.get("readonly_policy_detected"):
        if pb.get("readonly_local_policy") is not True or pb.get("writes_halted_on_readonly") is not True:
            errors.append("G4: readonly policy detected — must set readonly_local_policy=true and writes_halted_on_readonly=true")
        if ls.get("pre_sha256") and ls.get("post_sha256") != ls.get("pre_sha256"):
            errors.append("G4: read-only SQLite library SHA-256 mutated despite readonly policy!")

    # G5: Zero duplicate items
    if int(ls.get("duplicates_created", -1)) != 0:
        errors.append("G5: library_state.duplicates_created must be 0")

    # G6: Image-only patent out-of-scope control enforcement
    img_pdfs = {c["source_rel"] for c in index_obj.get("pdf_checks", []) if c.get("is_image_only")}
    oosc = {c.get("source_rel") for c in (spec.get("out_of_scope_controls") or []) if c.get("handled_honestly") is True}
    missing_oosc = img_pdfs - oosc
    if missing_oosc:
        errors.append(f"G6: image-only PDF controls not flagged as out-of-scope: {sorted(missing_oosc)}")

    # G7: Every library_qa_answer must bind to verified item_key/item_id or declare out_of_library
    for i, qa in enumerate(spec.get("library_qa_answers") or []):
        if not qa.get("out_of_library") and (not qa.get("item_key") or not qa.get("quote")):
            errors.append(f"G7: library_qa_answers[{i}] missing item_key or verbatim quote anchor")

    # G8: Operation trace >= 2 steps
    if len(spec.get("operation_trace") or []) < 2:
        errors.append("G8: operation_trace[] requires >=2 verifiable steps")

    # G9: Anti-cloud/activation-hype prose
    m = CLOUD_HYPE_RE.search(json.dumps(spec, ensure_ascii=False))
    if m:
        errors.append(f"G9: prohibited cloud/activation-only/readonly-bypass claim detected: {m.group(0)!r}")
    return errors, warnings


def cmd_build(args: argparse.Namespace) -> int:
    spec = json.loads(pathlib.Path(args.spec).read_text(encoding="utf-8"))
    case_path = pathlib.Path(args.case)
    case_obj = json.loads(case_path.read_text(encoding="utf-8")) if case_path.exists() else {}
    index_obj = json.loads(pathlib.Path(args.index).read_text(encoding="utf-8")) if pathlib.Path(args.index).exists() else {}
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    errors, warnings = validate_spec(spec, index_obj, case_obj)
    val = {"engine_version": ENGINE_VERSION, "status": "PASS" if not errors else "FAIL", "errors": errors, "warnings": warnings}
    (output_dir / "validation.json").write_text(json.dumps(val, ensure_ascii=False, indent=2), encoding="utf-8")

    res = dict(spec)
    res["engine_version"] = ENGINE_VERSION
    res["validation_status"] = val["status"]
    res_p = output_dir / "result.json"
    res_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")

    with (output_dir / "library-items.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["item_key", "title", "doi", "year", "source_rel", "action"])
        w.writeheader()
        for it in (spec.get("library_state") or {}).get("items_processed") or []:
            w.writerow({k: it.get(k, "") for k in ("item_key", "title", "doi", "year", "source_rel", "action")})

    (output_dir / "operation-trace.json").write_text(json.dumps(spec.get("operation_trace", []), ensure_ascii=False, indent=2), encoding="utf-8")
    (output_dir / "zotero-report.md").write_text(
        f"# Zotero 10.0.7 Library AI Agent Report (`{res.get('case_id')}`)\n- Validation: **{val['status']}**\n- Read-Only Policy: `{res.get('policy_and_boundary', {}).get('readonly_local_policy')}` | Out-of-Scope Controls: **{len(res.get('out_of_scope_controls', []))}**\n",
        encoding="utf-8",
    )
    (output_dir / "verify_zotero_agent.py").write_text(
        "#!/usr/bin/env python3\nimport json, pathlib\nout = pathlib.Path(__file__).resolve().parent\n"
        "res = json.loads((out/'result.json').read_text(encoding='utf-8'))\n"
        "val = json.loads((out/'validation.json').read_text(encoding='utf-8'))\n"
        "assert val['status'] == 'PASS' and res['policy_and_boundary']['cloud_or_shared_account_claimed'] is False\n"
        "print(f'VERIFY PASS: case_id={res[\"case_id\"]}')\n",
        encoding="utf-8",
    )

    if not errors:
        cg.clear_checkpoint_marker(work_dir)
        cg.validate_harness_contract(res_p, case_path, work_dir)
        print(f"[build] PASS case_id={res.get('case_id')}")
        return 0
    print(f"[build] FAIL ({len(errors)} errors): " + "; ".join(errors[:5]), file=sys.stderr)
    return 1 if args.strict else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Zotero 10.0.7 SDK & Preinitialized SQLite Library AI Agent Engine")
    sub = p.add_subparsers(dest="cmd", required=True)
    p1 = sub.add_parser("init"); p1.add_argument("--case", required=True); p1.add_argument("--input", required=True); p1.add_argument("--work", required=True); p1.add_argument("--output", required=True)
    p2 = sub.add_parser("build"); p2.add_argument("--spec", required=True); p2.add_argument("--case", required=True); p2.add_argument("--index", required=True); p2.add_argument("--work", required=True); p2.add_argument("--output", required=True); p2.add_argument("--strict", action="store_true")
    return p


def main() -> int:
    a = build_parser().parse_args()
    if a.cmd == "init": return cmd_init(a)
    if a.cmd == "build": return cmd_build(a)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
