#!/usr/bin/env python3
"""Latest Literature Discovery, Watermark Incremental Diff & Idempotent Alert Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback for PDFs) for:
  1. `init`: Inventories 100pct of `/input/` snapshots, Crossref/EuropePMC/publisher API responses,
     retained reference graphs, and organizer-local incremental import states; normalizes canonical
     dedup keys (`doi:` > `arxiv:` version-stripped > `pmid:`/`pmcid:` > normalized title > `file:`),
     detects multi-source duplicates and preprint->published->revision/erratum/retraction version chains,
     dumps 32 KB `corpus-digest.md` + `snapshot-inventory.csv` + `tracker-spec.starter.json`, and
     writes an early `partial` checkpoint.
  2. `build`: Enforces 10 deterministic guardrails:
     (1) Fixed UTC time-window validity (`window_start_utc <= window_end_utc`, ISO-8601 UTC),
     (2) Watermark & prior-snapshot provenance (`prior_watermark_id` + `current_watermark_id`),
     (3) 100pct incremental classification accounting (`new_discovery`, `delayed_index_catchup`,
         `version_update`, `erratum_or_retraction`, `already_seen_suppressed`, `duplicate_suppressed`,
         `out_of_scope_filtered`, `unreadable_quarantined`),
     (4) Canonical dedup & version-chain integrity (never double-alerts duplicate copies),
     (5) Alert suppression & retraction-escalation hygiene (zero `already_seen_suppressed` or
         `duplicate_suppressed` records leaked into `alerts_dispatched[]`; retractions/errata
         must be escalated rather than suppressed),
     (6) Idempotent replay key (`idempotency_key` SHA-256 over subscription + window + dispatched keys),
     (7) 5-level lossless quote grounding for key incremental metadata/evidence quotes,
     (8) Clause-level negation-aware overclaim guard (no live remote coverage / global novelty /
         global latest-publication / fabricated full-text or citation status claims),
     (9) Unreadable/corrupt input quarantine honesty,
     (10) `contract_fields` merge, `incremental-diff.csv`, `version-chains.json`, `alert-digest.json`,
          `operations-log.json`, standalone runnable `verify_increment.py`, and `output_contract`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import collections
import csv
import datetime
import hashlib
import io
import json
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

ENGINE_VERSION = "1.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".bib", ".ris", ".xml", ".yaml", ".yml"}
VALID_EVENT_CLASSES = {
    "new_discovery",
    "delayed_index_catchup",
    "version_update",
    "erratum_or_retraction",
    "already_seen_suppressed",
    "duplicate_suppressed",
    "out_of_scope_filtered",
    "unreadable_quarantined",
}
SUPPRESSED_CLASSES = {"already_seen_suppressed", "duplicate_suppressed", "out_of_scope_filtered", "unreadable_quarantined"}

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
ARXIV_RE = re.compile(r"\b(?:arXiv:)?(\d{4}\.\d{4,5})(v\d+)?\b", re.I)
PMID_RE = re.compile(r"\bPMID[:\s]*(\d{6,9})\b", re.I)
ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2}))?$")
RETRACT_HINT_RE = re.compile(r"\b(?:retract(?:ed|ion)|erratum|corrigendum|expression\s+of\s+concern|withdrawn)\b", re.I)
PRIOR_HINT_RE = re.compile(r"(?:prior|baseline|previous|old_snapshot|watermark_0|t0|state_prev)", re.I)

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\blive\s+remote\s+(?:coverage|api\s+crawl|database\s+sync|monitoring)\b"
    r"|\bglobal\s+(?:novelty|latest[- ]publication)\s+(?:verified|guaranteed|confirmed)\b"
    r"|\bworldwide\s+(?:real[- ]time|exhaustive)\s+(?:coverage|tracking)\b"
    r"|\bfabricated\s+(?:full[- ]text|citation|status)\b"
    r"|已实时联网追踪全球最新文献|保证全球首创与最新发表覆盖"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse)\b|不宣称|并未|未进行|非实时|绝不|不做",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
        ctx = text[max(0, m.start() - 75): m.start()]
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


def _norm_doi(raw: str) -> str:
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", (raw or "").strip(), flags=re.I)
    return s.lower().rstrip(".,;)")


def _norm_title(title: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (title or "").lower())


def _canonical_key(doi: str, arxiv_base: str, pmid: str, title: str, fallback: str) -> str:
    nd = _norm_doi(doi)
    if nd:
        return f"doi:{nd}"
    if arxiv_base:
        return f"arxiv:{arxiv_base.lower()}"
    if pmid:
        return f"pmid:{pmid}"
    nt = _norm_title(title)
    if len(nt) >= 12:
        return f"title:{nt[:80]}"
    return f"file:{fallback.lower()}"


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


def _extract_tracker_records(path: pathlib.Path, rel: str, raw_text: str) -> list[dict[str, Any]]:
    ext = path.suffix.lower()
    in_prior = bool(PRIOR_HINT_RE.search(rel))
    records: list[dict[str, Any]] = []

    def _from_dict(idx: int, obj: dict[str, Any]) -> dict[str, Any]:
        # Support Crossref (`DOI`, `title` list, `published-print`), EuropePMC (`pmid`, `firstPublicationDate`), and flat schemas
        rid = str(obj.get("record_id") or obj.get("paper_id") or obj.get("id") or obj.get("pmid") or f"{path.stem}#{idx}").strip()
        raw_title = obj.get("title") or obj.get("paper_title") or obj.get("name") or ""
        if isinstance(raw_title, list):
            title = " ".join(str(x) for x in raw_title if x).strip()
        else:
            title = str(raw_title).strip()
        blob = json.dumps(obj, ensure_ascii=False)
        doi = str(obj.get("doi") or obj.get("DOI") or "").strip()
        if not doi:
            m = DOI_RE.search(blob)
            doi = m.group(1) if m else ""
        arx_raw = str(obj.get("arxiv_id") or obj.get("arxiv") or "").strip()
        arx_base, arx_ver = "", ""
        if arx_raw:
            m = ARXIV_RE.search(arx_raw)
            if m:
                arx_base, arx_ver = m.group(1), (m.group(2) or "")
        else:
            m = ARXIV_RE.search(blob)
            if m:
                arx_base, arx_ver = m.group(1), (m.group(2) or "")
        pmid = str(obj.get("pmid") or "").strip()
        if not pmid:
            m = PMID_RE.search(blob)
            pmid = m.group(1) if m else ""
        pub_date = str(obj.get("pub_date") or obj.get("published_date") or obj.get("firstPublicationDate") or obj.get("year") or "").strip()[:25]
        idx_date = str(obj.get("indexed_date") or obj.get("imported_at") or obj.get("created_date") or obj.get("firstIndexDate") or "").strip()[:25]
        ver_stage = str(obj.get("version_stage") or obj.get("type") or obj.get("pubType") or ("preprint" if arx_base and not doi else "published")).strip()
        retract_flag = bool(obj.get("is_retracted") or obj.get("retracted") or RETRACT_HINT_RE.search(title + " " + ver_stage + " " + str(obj.get("status_note") or "")))
        snap_role = str(obj.get("snapshot_role") or ("prior_snapshot" if in_prior else "current_snapshot")).strip()
        ck = _canonical_key(doi, arx_base, pmid, title, f"{rel}#{idx}")
        return {
            "record_id": rid,
            "source_rel": rel,
            "snapshot_role": snap_role,
            "title": title or path.stem,
            "norm_title": _norm_title(title)[:80],
            "doi": _norm_doi(doi),
            "arxiv_base": arx_base,
            "arxiv_version": arx_ver,
            "pmid": pmid,
            "pub_date": pub_date,
            "indexed_date": idx_date,
            "version_stage": ver_stage,
            "retraction_or_erratum_hint": retract_flag,
            "canonical_key": ck,
            "excerpt": str(obj.get("abstract") or obj.get("summary") or obj.get("status_note") or blob)[:360],
        }

    if ext in {".csv", ".tsv"}:
        delim = "\t" if ext == ".tsv" else ","
        rows = list(csv.DictReader(io.StringIO(raw_text), delimiter=delim))
        if rows and any(k and k.lower() in {"title", "doi", "arxiv_id", "record_id", "paper_id", "pub_date", "indexed_date"} for k in rows[0].keys()):
            for i, row in enumerate(rows, 1):
                clean = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k}
                records.append(_from_dict(i, clean))
            return records

    if ext == ".jsonl":
        for i, ln in enumerate(raw_text.splitlines(), 1):
            s = ln.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
                if isinstance(obj, dict):
                    records.append(_from_dict(i, obj))
            except Exception:
                pass
        if records:
            return records

    if ext == ".json":
        try:
            obj = json.loads(raw_text)
            items = None
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                items = obj
            elif isinstance(obj, dict):
                # Crossref: message.items; EuropePMC: resultList.result; generic lists
                if isinstance(obj.get("message"), dict) and isinstance(obj["message"].get("items"), list):
                    items = obj["message"]["items"]
                elif isinstance(obj.get("resultList"), dict) and isinstance(obj["resultList"].get("result"), list):
                    items = obj["resultList"]["result"]
                else:
                    for k in ("records", "papers", "items", "results", "entries", "imports", "documents"):
                        if isinstance(obj.get(k), list) and obj[k] and isinstance(obj[k][0], dict):
                            items = obj[k]
                            break
            if items is not None:
                for i, it in enumerate(items, 1):
                    if isinstance(it, dict):
                        records.append(_from_dict(i, it))
                return records
        except Exception:
            pass

    # Fallback: single document record
    first_ln = next((ln.strip().lstrip("#").strip() for ln in raw_text.splitlines() if ln.strip()), path.stem)
    doi_m = DOI_RE.search(raw_text[:4000])
    arx_m = ARXIV_RE.search(raw_text[:4000])
    pmid_m = PMID_RE.search(raw_text[:4000])
    records.append({
        "record_id": path.stem,
        "source_rel": rel,
        "snapshot_role": "prior_snapshot" if in_prior else "current_snapshot",
        "title": first_ln[:180],
        "norm_title": _norm_title(first_ln)[:80],
        "doi": _norm_doi(doi_m.group(1)) if doi_m else "",
        "arxiv_base": arx_m.group(1) if arx_m else "",
        "arxiv_version": (arx_m.group(2) or "") if arx_m else "",
        "pmid": pmid_m.group(1) if pmid_m else "",
        "pub_date": "",
        "indexed_date": "",
        "version_stage": "document",
        "retraction_or_erratum_hint": bool(RETRACT_HINT_RE.search(raw_text[:1200])),
        "canonical_key": _canonical_key(doi_m.group(1) if doi_m else "", arx_m.group(1) if arx_m else "", pmid_m.group(1) if pmid_m else "", first_ln, rel),
        "excerpt": re.sub(r"\s+", " ", raw_text[:360]).strip(),
    })
    return records


def _build_version_chains(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group multi-source duplicates and preprint->published->erratum chains by canonical key or matching normalized title."""
    groups: dict[str, list[int]] = collections.defaultdict(list)
    title_to_group: dict[str, str] = {}
    for idx, r in enumerate(records):
        nt = r.get("norm_title") or ""
        ck = r["canonical_key"]
        if len(nt) >= 16 and nt in title_to_group:
            gkey = title_to_group[nt]
        else:
            gkey = ck
            if len(nt) >= 16:
                title_to_group[nt] = gkey
        groups[gkey].append(idx)

    chains: list[dict[str, Any]] = []
    cid_num = 0
    for gkey, idxs in sorted(groups.items()):
        if len(idxs) > 1:
            cid_num += 1
            vc_id = f"VC_{cid_num:02d}"
            for i in idxs:
                records[i]["version_chain_id"] = vc_id
            stages = sorted({records[i].get("version_stage", "") for i in idxs})
            roles = sorted({records[i].get("snapshot_role", "") for i in idxs})
            chains.append({
                "version_chain_id": vc_id,
                "anchor_key": gkey,
                "record_ids": [records[i]["record_id"] for i in idxs],
                "snapshot_roles": roles,
                "version_stages": stages,
                "has_retraction_or_erratum": any(records[i].get("retraction_or_erratum_hint") for i in idxs),
            })
        else:
            records[idxs[0]]["version_chain_id"] = ""
    return chains


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    inventory, all_records, unreadable, text_blobs = [], [], [], []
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
        if ext == ".pdf":
            txt, err = _read_pdf_text(p)
            if err:
                rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                text_blobs.append((rel, txt))
                all_records.extend(_extract_tracker_records(p, rel, txt))
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": "binary_null_bytes"}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                text_blobs.append((rel, txt))
                all_records.extend(_extract_tracker_records(p, rel, txt))
        else:
            rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": f"unsupported_ext:{ext}"}
            inventory.append(rec)
            unreadable.append(rec)

    chains = _build_version_chains(all_records)
    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_count": len(inventory),
        "records_count": len(all_records),
        "version_chains_count": len(chains),
        "inventory": inventory,
        "records": all_records,
        "version_chains": chains,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["record_id", "source_rel", "snapshot_role", "canonical_key", "version_chain_id", "pub_date", "indexed_date", "version_stage", "retraction_or_erratum_hint", "title"])
    w.writeheader()
    for r in all_records:
        w.writerow({k: r.get(k, "") for k in w.fieldnames})
    write_text_lf(work_dir / "snapshot-inventory.csv", buf.getvalue())

    digest = [
        f"# Latest Literature Tracking & Incremental Watermark Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Extracted Records**: `{len(all_records)}` | **Version/Dup Chains**: `{len(chains)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Subscription Scope",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])
    if chains:
        digest.extend(["## Auto-Detected Version / Duplicate Chains", "```json", json.dumps(chains, ensure_ascii=False, indent=2)[:2800], "```", ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## All Snapshot Records (Prior vs Current Incremental Import States)\n")
    for r in all_records:
        line = f"- `{r['record_id']}` (`{r['source_rel']}` | role=`{r['snapshot_role']}` | key=`{r['canonical_key']}` | vc=`{r['version_chain_id'] or '-'}` | pub=`{r['pub_date']}` | idx=`{r['indexed_date']}` | retract=`{r['retraction_or_erratum_hint']}`): **{r['title'][:95]}**"
        if cur_len + len(line) + 1 <= budget - 7500:
            digest.append(line)
            cur_len += len(line) + 1
    digest.append("\n## Source Excerpts (Capped to 32 KB Sweet Spot)\n")
    per_file = max(400, (budget - cur_len - 1000) // max(1, len(text_blobs)))
    for rel, txt in text_blobs:
        blk = f"### `{rel}`\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Organizer-local incremental import states and finite Crossref/EuropePMC/publisher snapshots only; no live remote coverage, global novelty/latest-publication, or fabricated full-text/citation status is claimed.",
        "executive_summary": "",
        "subscription_config": {
            "subscription_id": f"sub_{cid.lower()}",
            "topic_query": "",
            "timezone": "UTC",
            "window_start_utc": "2025-01-01T00:00:00Z",
            "window_end_utc": "2025-01-31T23:59:59Z",
            "prior_watermark_id": "snapshot_t0",
            "current_watermark_id": "snapshot_t1",
            "delayed_indexing_catchup_enabled": True,
        },
        "alert_policy": {
            "max_digest_items": 20,
            "suppress_already_seen": True,
            "suppress_duplicates": True,
            "escalate_retractions_immediately": True,
        },
        "incremental_records": [
            {
                "record_id": r["record_id"],
                "source_rel": r["source_rel"],
                "event_class": "already_seen_suppressed" if r["snapshot_role"] == "prior_snapshot" else "new_discovery",
                "alert_action": "suppress" if r["snapshot_role"] == "prior_snapshot" else "digest",
                "rationale": "",
            }
            for r in all_records
        ],
        "alerts_dispatched": [],
        "evidence_quotes": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Finite local snapshots and incremental import states only; no live remote API coverage or global latest-publication completeness is claimed."],
        "change_log": ["Inventoried prior/current snapshots, linked version/duplicate chains, and initialized incremental tracker spec."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "tracker-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} files ({len(all_records)} records, {len(chains)} version/duplicate chains). Awaiting watermark diff & alert build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; incremental diff not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | records={len(all_records)} | chains={len(chains)} | unreadable={len(unreadable)}")
    return 0


def _compute_idempotency_key(sub_cfg: dict[str, Any], dispatched: list[dict[str, Any]]) -> str:
    payload = {
        "subscription_id": str(sub_cfg.get("subscription_id") or ""),
        "window_start_utc": str(sub_cfg.get("window_start_utc") or ""),
        "window_end_utc": str(sub_cfg.get("window_end_utc") or ""),
        "prior_watermark_id": str(sub_cfg.get("prior_watermark_id") or ""),
        "current_watermark_id": str(sub_cfg.get("current_watermark_id") or ""),
        "dispatched_ids": sorted(str(a.get("record_id") or "") for a in dispatched if isinstance(a, dict)),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _emit_verify_increment_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification & idempotency replay CLI for latest-literature-tracker outputs.

Usage:
  python3 verify_increment.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify UTC window bounds, idempotency key, alert suppression hygiene, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    digest = json.loads((od / "alert-digest.json").read_text(encoding="utf-8"))
    errors = []

    sub = ops.get("subscription_config") or {}
    ws, we = str(sub.get("window_start_utc") or ""), str(sub.get("window_end_utc") or "")
    if not ws or not we or ws > we:
        errors.append(f"Invalid UTC window: [{ws}, {we}]")

    payload = {
        "subscription_id": str(sub.get("subscription_id") or ""),
        "window_start_utc": ws,
        "window_end_utc": we,
        "prior_watermark_id": str(sub.get("prior_watermark_id") or ""),
        "current_watermark_id": str(sub.get("current_watermark_id") or ""),
        "dispatched_ids": sorted(str(a.get("record_id") or "") for a in (digest.get("alerts_dispatched") or []) if isinstance(a, dict)),
    }
    expected_key = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    if digest.get("idempotency_key") != expected_key:
        errors.append(f"Idempotency key mismatch: {digest.get('idempotency_key')} != {expected_key}")

    with (od / "incremental-diff.csv").open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if len(rows) < int(ops.get("records_total", 0)):
        errors.append(f"Incremental diff ledger incomplete: {len(rows)} < {ops.get('records_total')}")

    suppressed_ids = {r["record_id"] for r in rows if r["event_class"] in {"already_seen_suppressed", "duplicate_suppressed", "out_of_scope_filtered", "unreadable_quarantined"}}
    leaked = [a.get("record_id") for a in (digest.get("alerts_dispatched") or []) if a.get("record_id") in suppressed_ids]
    if leaked:
        errors.append(f"Suppressed record(s) leaked into alerts_dispatched: {leaked}")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            p = in_dir / it["source_rel"]
            if not p.exists() or sha256_file(p) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_INCREMENT | records={len(rows)} | alerts={len(digest.get('alerts_dispatched') or [])} | idempotency_ok={expected_key == digest.get('idempotency_key')} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_increment.py", script)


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

    # 1. Fixed UTC window & 2. Watermark provenance
    sub_cfg = spec.get("subscription_config") if isinstance(spec.get("subscription_config"), dict) else {}
    ws = str(sub_cfg.get("window_start_utc") or "").strip()
    we = str(sub_cfg.get("window_end_utc") or "").strip()
    window_issues = 0
    if not ISO_UTC_RE.match(ws) or not ISO_UTC_RE.match(we) or ws > we:
        window_issues += 1
        warnings.append(f"[window] invalid or inverted UTC window: start={ws!r}, end={we!r}")

    wm_issues = 0
    prior_wm = str(sub_cfg.get("prior_watermark_id") or "").strip()
    curr_wm = str(sub_cfg.get("current_watermark_id") or "").strip()
    if not prior_wm or not curr_wm or prior_wm == curr_wm:
        wm_issues += 1
        warnings.append(f"[watermark] prior_watermark_id ({prior_wm!r}) and current_watermark_id ({curr_wm!r}) must be non-empty and distinct")

    # 3. 100% incremental classification accounting
    inc_recs = list(spec.get("incremental_records") or [])
    by_rid: dict[str, dict[str, Any]] = {}
    by_rel: dict[str, dict[str, Any]] = {}
    class_issues = 0
    for ir in inc_recs:
        if not isinstance(ir, dict):
            continue
        ec = str(ir.get("event_class") or "").strip().lower()
        if ec not in VALID_EVENT_CLASSES:
            class_issues += 1
            warnings.append(f"[diff:{ir.get('record_id')}] invalid event_class {ec!r}")
        if not str(ir.get("rationale") or "").strip():
            class_issues += 1
            warnings.append(f"[diff:{ir.get('record_id')}] missing classification rationale")
        if ir.get("record_id"):
            by_rid[str(ir["record_id"])] = ir
        if ir.get("source_rel"):
            by_rel[str(ir["source_rel"])] = ir

    indexed_records = list(m_index.get("records") or [])
    rel_counts = collections.Counter(r["source_rel"] for r in indexed_records)
    unclassified: list[str] = []
    diff_rows: list[dict[str, Any]] = []
    suppressed_rids: set[str] = set()
    retraction_rids: set[str] = set()

    for r in indexed_records:
        ir = by_rid.get(r["record_id"])
        if ir is None and rel_counts[r["source_rel"]] == 1:
            ir = by_rel.get(r["source_rel"])
        if ir is None:
            unclassified.append(r["record_id"])
            diff_rows.append({
                "record_id": r["record_id"],
                "source_rel": r["source_rel"],
                "snapshot_role": r["snapshot_role"],
                "canonical_key": r["canonical_key"],
                "version_chain_id": r.get("version_chain_id", ""),
                "pub_date": r.get("pub_date", ""),
                "indexed_date": r.get("indexed_date", ""),
                "event_class": "UNCLASSIFIED",
                "alert_action": "",
                "rationale": "",
            })
        else:
            ec = str(ir.get("event_class") or "").strip().lower()
            if ec in SUPPRESSED_CLASSES:
                suppressed_rids.add(r["record_id"])
            if ec == "erratum_or_retraction":
                retraction_rids.add(r["record_id"])
            diff_rows.append({
                "record_id": r["record_id"],
                "source_rel": r["source_rel"],
                "snapshot_role": r["snapshot_role"],
                "canonical_key": r["canonical_key"],
                "version_chain_id": r.get("version_chain_id", ""),
                "pub_date": r.get("pub_date", ""),
                "indexed_date": r.get("indexed_date", ""),
                "event_class": ec,
                "alert_action": str(ir.get("alert_action") or ""),
                "rationale": str(ir.get("rationale") or ""),
            })
    if unclassified:
        class_issues += len(unclassified)
        warnings.append(f"[diff] {len(unclassified)} record(s) missing incremental classification: {unclassified[:10]}")

    # 4. Version-chain & duplicate suppression integrity + 5. Alert suppression & retraction escalation
    alerts = list(spec.get("alerts_dispatched") or [])
    alert_rids = [str(a.get("record_id") or "") for a in alerts if isinstance(a, dict)]
    alert_rid_set = set(alert_rids)
    chain_issues = 0
    for vc in m_index.get("version_chains") or []:
        rids_in_vc = vc.get("record_ids") or []
        dispatched_in_vc = [rid for rid in rids_in_vc if rid in alert_rid_set]
        if len(dispatched_in_vc) > 1:
            chain_issues += 1
            warnings.append(f"[version_chain:{vc['version_chain_id']}] duplicate alerts dispatched for same paper/version chain: {dispatched_in_vc}")

    alert_issues = 0
    leaked_suppressed = sorted(alert_rid_set & suppressed_rids)
    if leaked_suppressed:
        alert_issues += len(leaked_suppressed)
        warnings.append(f"[alerts] suppressed/already-seen record(s) leaked into alerts_dispatched[]: {leaked_suppressed}")
    if len(alert_rids) != len(alert_rid_set):
        alert_issues += 1
        warnings.append("[alerts] duplicate record_id entries inside alerts_dispatched[]")
    unalerted_retractions = sorted(retraction_rids - alert_rid_set)
    if unalerted_retractions:
        alert_issues += len(unalerted_retractions)
        warnings.append(f"[alerts] erratum_or_retraction record(s) omitted from alerts_dispatched[]: {unalerted_retractions}")

    # 6. Idempotency key
    idem_key = _compute_idempotency_key(sub_cfg, alerts)

    # 7. 5-level lossless quote grounding
    source_texts = _load_source_texts(input_dir, list(m_index.get("inventory") or []))
    ev_quotes = list(spec.get("evidence_quotes") or [])
    ground_issues = 0
    grounded_count = 0
    for ev in ev_quotes:
        if not isinstance(ev, dict):
            continue
        q = str(ev.get("verbatim_quote") or "").strip()
        srel = str(ev.get("source_rel") or "").strip()
        if not q:
            continue
        src_txt = source_texts.get(srel, "")
        if not src_txt:
            ground_issues += 1
            warnings.append(f"[grounding] source_rel {srel!r} not found in readable /input/ files")
            continue
        res = snap_quote_5level(q, src_txt)
        if res.get("matched"):
            ev["grounding_level"] = res.get("level")
            if res.get("snapped_quote"):
                ev["verbatim_quote"] = res["snapped_quote"]
            grounded_count += 1
        else:
            ground_issues += 1
            warnings.append(f"[grounding] verbatim_quote not found in {srel!r}: {q[:70]!r}")

    # 8. Overclaim guard
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated scope overclaim(s): {overclaims[:5]}")

    # 9. Unreadable quarantine honesty
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["utc_window_valid"] = "PASS" if window_issues == 0 else "WARN"
    checks["watermark_provenance"] = "PASS" if wm_issues == 0 else "WARN"
    checks["all_record_diff_100pct"] = "PASS" if class_issues == 0 else "WARN"
    checks["version_chain_dedup_integrity"] = "PASS" if chain_issues == 0 else "WARN"
    checks["alert_suppression_and_retraction_hygiene"] = "PASS" if alert_issues == 0 else "WARN"
    checks["idempotent_replay_key"] = "PASS"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_scope_overclaim_guard"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit pure backend audit deliverables
    dbuf = io.StringIO()
    dw = csv.DictWriter(dbuf, fieldnames=["record_id", "source_rel", "snapshot_role", "canonical_key", "version_chain_id", "pub_date", "indexed_date", "event_class", "alert_action", "rationale"])
    dw.writeheader()
    dw.writerows(diff_rows)
    write_text_lf(output_dir / "incremental-diff.csv", dbuf.getvalue())

    write_json_lf(output_dir / "version-chains.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "version_chains": list(m_index.get("version_chains") or []),
    })
    write_json_lf(output_dir / "alert-digest.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "idempotency_key": idem_key,
        "subscription_config": sub_cfg,
        "alert_policy": spec.get("alert_policy") or {},
        "alerts_dispatched": alerts,
        "suppressed_count": len(suppressed_rids),
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "subscription_config": sub_cfg,
        "idempotency_key": idem_key,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "records_total": len(indexed_records),
        "alerts_count": len(alerts),
        "suppressed_count": len(suppressed_rids),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_increment_py(output_dir)

    cls_counts = collections.Counter(r["event_class"] for r in diff_rows)
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Executed watermark incremental diff [{ws} .. {we}] ({prior_wm} -> {curr_wm}) across {len(indexed_records)} records: "
        f"{dict(cls_counts)}; dispatched {len(alerts)} deduplicated alert(s) (idempotency_key={idem_key[:12]})."
    )).strip()

    rep = [
        f"# Latest Literature Tracking & Incremental Diff Report — `{cid}`",
        "",
        f"- **UTC Window**: `[{ws}, {we}]` | **Watermark**: `{prior_wm} -> {curr_wm}` | **Idempotency Key**: `{idem_key[:16]}`",
        f"- **Classifications**: `{dict(cls_counts)}` | **Dispatched Alerts**: `{len(alerts)}` | **Suppressed**: `{len(suppressed_rids)}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Dispatched Alerts",
        "",
    ]
    for a in alerts:
        rep.append(f"- **`{a.get('record_id')}`** (`{a.get('priority', 'normal')}` | `{a.get('event_class', '')}`): {a.get('headline', a.get('title', ''))}")
    if answer_md.strip():
        rep.extend(["", "## 3. Detailed Tracking & Provenance Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "tracking-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "tracking-report.md",
        "incremental-diff.csv",
        "version-chains.json",
        "alert-digest.json",
        "operations-log.json",
        "verify_increment.py",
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
        "subscription_config": sub_cfg,
        "idempotency_key": idem_key,
        "classification_counts": dict(cls_counts),
        "incremental_records": inc_recs,
        "version_chains": list(m_index.get("version_chains") or []),
        "alerts_dispatched": alerts,
        "evidence_quotes": ev_quotes,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "records_classified": len(indexed_records),
            "alerts_dispatched": len(alerts),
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
        "records_classified": len(indexed_records),
        "alerts_dispatched": len(alerts),
        "idempotency_key": idem_key,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | records={len(indexed_records)} | alerts={len(alerts)} | suppressed={len(suppressed_rids)} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Latest Literature Tracking, Watermark Diff & Idempotent Alert Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory snapshots, Crossref/EuropePMC records, link version chains, dump 32 KB digest.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify UTC window, watermark diff, version-chain dedup, alert hygiene, and idempotency.")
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
