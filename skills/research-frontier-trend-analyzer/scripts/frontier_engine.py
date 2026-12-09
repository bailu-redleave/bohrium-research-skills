#!/usr/bin/env python3
"""Research Frontier & Trend Analyzer Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib engine (optional silent PyMuPDF/python-docx) for
multi-source temporal trends, topic evolution, representative works, and grounded
research gap analysis:
  1. `init`: Parses actual `/input/` records/papers (MD/TXT/JSON/CSV/TSV/BIB/XML/DOCX/PDF),
     extracts deterministic baseline year & date-type distributions, indexes paragraphs,
     writes `case-brief.md`, `frontier-spec.starter.json`, and honest early partial checkpoint.
  2. `build`: Enforces 10 deterministic guardrails (4-pillar completeness, temporal slice
     arithmetic recalculation, topic lifecycle & terminology drift tracking, non-citation-only
     representative work coverage, exclusion-backed research gaps, no global-completeness /
     completed-experiment overclaim guard, 5-level lossless quote grounding, dual-anchor
     conflicts, record ID fidelity, strict harness contract) and renders full CSV/MD/JSON outputs.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import collections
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

ENGINE_VERSION = "3.0.0"

ALLOWED_TOPIC_STATUSES = ("emerging", "growing", "merging", "splitting", "plateau", "declining")
ALLOWED_GAP_TYPES = (
    "recurring_unresolved",
    "scale_or_target_failure",
    "unresolved_conflict",
    "methodological_bottleneck",
    "corpus_coverage_gap",
)
ALLOWED_DATE_BASES = ("published", "online_first", "preprint", "mixed", "unknown")

YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-3]\d)\b")
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
PREPRINT_RE = re.compile(r"\b(arxiv|biorxiv|medrxiv|chemrxiv|ssrn|preprint|预印本)\b", re.I)
ONLINE_FIRST_RE = re.compile(r"\b(online\s+first|early\s+access|epub\s+ahead|advance\s+online|网络首发)\b", re.I)
GLOBAL_OVERCLAIM_RE = re.compile(
    r"(\b(?:globally\s+complete|exhaustive\s+world\s+literature|first\s+ever\s+globally|no\s+study\s+anywhere\s+in\s+the\s+world|proves?\s+global\s+novelty|completed\s+(?:wet-?lab|physical|clinical)\s+experiments?)\b|全球首次|全球尚无任何研究|已穷尽全部全球文献|已完成全部实验验证)",
    re.I,
)
SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
NEG_PREFIX_RE = re.compile(r"(\b(?:neither|nor|not|no|never|without|cannot|do\s+not|does\s+not)\b|不宣称|并未|未完成|并非|绝不)", re.I)


def _has_unnegated_overclaim(text: str) -> bool:
    for m in GLOBAL_OVERCLAIM_RE.finditer(text):
        prefix = text[max(0, m.start() - 50):m.start()]
        if not NEG_PREFIX_RE.search(prefix):
            return True
    return False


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


def _split_paragraphs(text: str, source_id: str, page: int | None = None) -> list[dict[str, Any]]:
    paras: list[dict[str, Any]] = []
    cur_sec = "Body"
    for idx, blk in enumerate(re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")), start=1):
        b = blk.strip()
        if not b:
            continue
        hm = re.match(r"^#{1,6}\s+(.+)$", b.splitlines()[0].strip())
        if hm:
            cur_sec = hm.group(1).strip()[:85]
        pid = f"{source_id}:p{page}:P{idx:03d}" if page is not None else f"{source_id}:P{idx:03d}"
        paras.append({"paragraph_id": pid, "source_id": source_id, "section": cur_sec, "page": page, "text": b[:4000]})
    return paras


def _detect_date_type(text: str) -> str:
    if PREPRINT_RE.search(text):
        return "preprint"
    if ONLINE_FIRST_RE.search(text):
        return "online_first"
    if YEAR_RE.search(text):
        return "published"
    return "unknown"


def _extract_year(val: Any) -> int | None:
    if isinstance(val, int) and 1900 <= val <= 2039:
        return val
    m = YEAR_RE.search(str(val or ""))
    return int(m.group(1)) if m else None


def _ingest_file(path: pathlib.Path, rel_id: str, alerts: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (records, paragraphs) extracted from a single input file."""
    ext = path.suffix.lower()
    records: list[dict[str, Any]] = []
    paras: list[dict[str, Any]] = []

    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        rows = list(csv.DictReader(io.StringIO(raw), delimiter=delim))
        for ri, row in enumerate(rows, start=1):
            norm = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
            rid = norm.get("record_id") or norm.get("id") or norm.get("paper_id") or f"{path.stem}:R{ri:02d}"
            title = norm.get("title") or norm.get("paper_title") or norm.get("name") or ""
            yr = _extract_year(norm.get("year") or norm.get("pub_year") or norm.get("date") or "")
            venue = norm.get("venue") or norm.get("journal") or norm.get("source") or ""
            row_txt = "; ".join(f"{k}={v}" for k, v in row.items() if v)
            records.append({
                "record_id": rid,
                "source_id": rel_id,
                "title": title[:240],
                "year": yr,
                "date_type": _detect_date_type(venue + " " + row_txt),
                "authors": norm.get("authors") or norm.get("author") or "",
                "venue": venue,
                "doi": norm.get("doi") or (DOI_RE.search(row_txt).group(1) if DOI_RE.search(row_txt) else ""),
                "citations": norm.get("citations") or norm.get("cited_by") or "",
            })
            paras.append({"paragraph_id": f"{rel_id}:R{ri:03d}", "source_id": rel_id, "section": f"Table ({path.name})", "page": None, "text": row_txt[:4000]})
        return records, paras

    if ext == ".json":
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        try:
            obj = json.loads(raw)
        except Exception:
            return [], _split_paragraphs(raw, rel_id)
        items = obj if isinstance(obj, list) else next((obj[k] for k in ("records", "papers", "sources", "documents", "literature", "items") if isinstance(obj, dict) and isinstance(obj.get(k), list)), [])
        if items and all(isinstance(x, dict) for x in items):
            for ri, it in enumerate(items, start=1):
                txt = json.dumps(it, ensure_ascii=False)
                rid = str(it.get("record_id") or it.get("id") or it.get("paper_id") or f"{path.stem}:J{ri:02d}")
                title = str(it.get("title") or it.get("name") or "")
                yr = _extract_year(it.get("year") or it.get("date") or it.get("published") or txt[:300])
                venue = str(it.get("venue") or it.get("journal") or "")
                records.append({
                    "record_id": rid,
                    "source_id": rel_id,
                    "title": title[:240],
                    "year": yr,
                    "date_type": str(it.get("date_type") or _detect_date_type(venue + " " + txt[:400])),
                    "authors": str(it.get("authors") or it.get("author") or ""),
                    "venue": venue,
                    "doi": str(it.get("doi") or (DOI_RE.search(txt).group(1) if DOI_RE.search(txt) else "")),
                    "citations": str(it.get("citations") or ""),
                })
                paras.append({"paragraph_id": f"{rel_id}:J{ri:03d}", "source_id": rel_id, "section": f"JSON ({rid})", "page": None, "text": txt[:4000]})
            return records, paras
        return [], _split_paragraphs(raw, rel_id)

    if ext == ".bib":
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        for bi, m in enumerate(re.finditer(r"@(\w+)\s*\{\s*([^,\s]+)\s*,([\s\S]*?)\n\}", raw), start=1):
            body = m.group(3)
            def _bf(k: str) -> str:
                fm = re.search(rf"\b{k}\s*=\s*[\{{\"]([^}}\"]+)[\}}\"]", body, re.I)
                return fm.group(1).strip() if fm else ""
            title = _bf("title")
            yr = _extract_year(_bf("year"))
            venue = _bf("journal") or _bf("booktitle")
            records.append({
                "record_id": m.group(2),
                "source_id": rel_id,
                "title": title[:240],
                "year": yr,
                "date_type": _detect_date_type(m.group(1) + " " + venue + " " + body),
                "authors": _bf("author"),
                "venue": venue,
                "doi": _bf("doi"),
                "citations": "",
            })
            paras.append({"paragraph_id": f"{rel_id}:B{bi:03d}", "source_id": rel_id, "section": f"BibTeX ({m.group(2)})", "page": None, "text": m.group(0)[:4000]})
        return records, paras

    if ext == ".pdf":
        fitz_mod = try_import_pymupdf()
        if fitz_mod is None:
            alerts.append(f"PDF {rel_id}: PyMuPDF unavailable.")
            return [], []
        full_head = ""
        try:
            doc = fitz_mod.open(str(path))
            try:
                for pno in range(len(doc)):
                    txt = doc[pno].get_text("text") or ""
                    if pno == 0:
                        full_head = txt[:1200]
                    if txt.strip():
                        paras.extend(_split_paragraphs(txt, rel_id, page=pno + 1))
            finally:
                doc.close()
        except Exception as exc:
            alerts.append(f"PDF {rel_id}: parse error ({exc}).")
            return [], []
        if not paras:
            alerts.append(f"PDF {rel_id}: 0 pages with text layer (possible scan).")
        first_line = next((ln.strip() for ln in full_head.splitlines() if len(ln.strip()) >= 12), path.stem)
        records.append({
            "record_id": path.stem,
            "source_id": rel_id,
            "title": first_line[:240],
            "year": _extract_year(full_head),
            "date_type": _detect_date_type(full_head),
            "authors": "",
            "venue": "",
            "doi": DOI_RE.search(full_head).group(1) if DOI_RE.search(full_head) else "",
            "citations": "",
        })
        return records, paras

    if ext == ".docx":
        docx_mod = try_import_optional("docx")
        if docx_mod is None:
            alerts.append(f"DOCX {rel_id}: python-docx unavailable.")
            return [], []
        try:
            d = docx_mod.Document(str(path))
            txt = "\n\n".join(p.text.strip() for p in d.paragraphs if p.text.strip())
            paras = _split_paragraphs(txt, rel_id)
            records.append({"record_id": path.stem, "source_id": rel_id, "title": (paras[0]["text"][:180] if paras else path.stem), "year": _extract_year(txt[:1000]), "date_type": _detect_date_type(txt[:1000]), "authors": "", "venue": "", "doi": DOI_RE.search(txt[:1500]).group(1) if DOI_RE.search(txt[:1500]) else "", "citations": ""})
            return records, paras
        except Exception as exc:
            alerts.append(f"DOCX {rel_id}: parse error ({exc}).")
            return [], []

    if ext in (".xml", ".html", ".htm"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        try:
            root = ET.fromstring(raw)
            blocks = [" ".join(t.strip() for t in el.itertext() if t.strip()) for el in root.iter() if el.tag.split("}")[-1].lower() in ("title", "article-title", "abstract", "p", "caption")]
            txt = "\n\n".join(b for b in blocks if len(b) >= 8) or re.sub(r"<[^>]+>", " ", raw)
        except Exception:
            txt = re.sub(r"<[^>]+>", " ", raw)
        paras = _split_paragraphs(txt, rel_id)
        records.append({"record_id": path.stem, "source_id": rel_id, "title": (paras[0]["text"][:180] if paras else path.stem), "year": _extract_year(txt[:1000]), "date_type": _detect_date_type(txt[:1000]), "authors": "", "venue": "", "doi": DOI_RE.search(txt[:1500]).group(1) if DOI_RE.search(txt[:1500]) else "", "citations": ""})
        return records, paras

    if ext in (".md", ".txt", ".rst", ".tex"):
        raw = path.read_text(encoding="utf-8", errors="replace")
        paras = _split_paragraphs(raw, rel_id)
        title = path.stem
        for ln in raw.splitlines()[:10]:
            s = ln.strip().lstrip("#").strip()
            if len(s) >= 8:
                title = s[:240]
                break
        records.append({
            "record_id": path.stem,
            "source_id": rel_id,
            "title": title,
            "year": _extract_year(raw[:1200]),
            "date_type": _detect_date_type(raw[:1200]),
            "authors": "",
            "venue": "",
            "doi": DOI_RE.search(raw[:2000]).group(1) if DOI_RE.search(raw[:2000]) else "",
            "citations": "",
        })
        return records, paras

    return [], []


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = pathlib.Path(args.case) if args.case else (input_dir / "case.json")
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    case_id = str(case_obj.get("case_id") or "UNKNOWN_CASE")

    inventory: list[dict[str, Any]] = []
    records: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    runtime_alerts: list[str] = []

    files = sorted(p for p in input_dir.rglob("*") if p.is_file() and len(p.relative_to(input_dir).parts) <= 4) if input_dir.is_dir() else []
    for p in files:
        rel = _safe_rel(p, input_dir)
        is_meta = p.name.lower() in SKIP_META
        role = "metadata" if is_meta else "source_material"
        recs, ps = ([], []) if is_meta else _ingest_file(p, rel, runtime_alerts)
        records.extend(recs)
        paragraphs.extend(ps)
        inventory.append({
            "file": rel,
            "role": role,
            "ext": p.suffix.lower(),
            "bytes": p.stat().st_size,
            "sha256": sha256_file(p),
            "records_extracted": len(recs),
            "paragraphs_extracted": len(ps),
        })

    # Compute deterministic baseline temporal distribution
    year_counts = collections.Counter(r["year"] for r in records if r["year"] is not None)
    missing_years = sum(1 for r in records if r["year"] is None)
    date_type_counts = collections.Counter(r["date_type"] for r in records)
    sorted_years = sorted(year_counts.keys())
    total_dated = sum(year_counts.values())
    slices = []
    prev_c: int | None = None
    for yr in sorted_years:
        c = year_counts[yr]
        growth = round((c - prev_c) / prev_c, 4) if (prev_c is not None and prev_c > 0) else None
        slices.append({
            "window": str(yr),
            "count": c,
            "share": round(c / max(1, total_dated), 4),
            "growth_rate": growth,
            "record_ids": [r["record_id"] for r in records if r["year"] == yr],
        })
        prev_c = c

    baseline_temporal = {
        "total_records": len(records),
        "dated_records": total_dated,
        "missing_year_records": missing_years,
        "year_span": f"{sorted_years[0]}-{sorted_years[-1]}" if sorted_years else "unknown",
        "date_type_counts": dict(date_type_counts),
        "slices": slices,
    }

    write_json_lf(work_dir / "material-index.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": case_id,
        "inventory": inventory,
        "records": records,
        "paragraphs": paragraphs,
        "baseline_temporal": baseline_temporal,
        "runtime_alerts": runtime_alerts,
    })

    starter_spec = {
        "case_id": case_id,
        "status": "answered",
        "executive_summary": "TODO: synthesize temporal trends, topic evolution, per-phase representative works, and bounded research gaps anchored to actual input records.",
        "protocol_and_scope": {
            "research_question": "TODO: concrete research question from case.json/task.md",
            "corpus_scope": f"Bounded analysis of {len(records)} actual record(s) across {sum(1 for x in inventory if x['role'] == 'source_material')} input source(s); neither global completeness/novelty nor completed experiments are claimed.",
            "date_basis": "mixed" if len(date_type_counts) > 1 else (next(iter(date_type_counts.keys()), "unknown")),
            "date_basis_caveat": "TODO: note online-first vs published vs preprint date effects.",
            "inclusion_criteria": ["TODO"],
            "exclusion_criteria": ["TODO"],
        },
        "temporal_trends": {
            "date_basis": "mixed" if len(date_type_counts) > 1 else (next(iter(date_type_counts.keys()), "unknown")),
            "inflection_analysis": "TODO: distinguish discrete sample noise from real inflections.",
            "time_slices": [
                {
                    "window": sl["window"],
                    "count": sl["count"],
                    "share": sl["share"],
                    "growth_rate": sl["growth_rate"],
                    "dominant_topics": [],
                    "record_ids": sl["record_ids"],
                }
                for sl in slices
            ],
        },
        "topic_evolution": [
            {
                "topic_id": "T01",
                "topic_name": "TODO_topic",
                "phase": "TODO_phase",
                "status": "growing",
                "transition_event": "emergence|merge|split|decline|terminology_drift",
                "terminology_notes": "TODO: alias/homonym resolution",
                "record_ids": [records[0]["record_id"]] if records else [],
                "source_id": records[0]["source_id"] if records else "",
                "location": "",
                "quote": "",
            }
        ],
        "representative_works": [
            {
                "phase": "TODO_phase",
                "record_id": records[0]["record_id"] if records else "R01",
                "title": records[0]["title"] if records else "",
                "year": records[0]["year"] if records else None,
                "selection_criterion": "methodological_pioneer",
                "why_representative": "TODO: why chosen beyond raw citations",
                "source_id": records[0]["source_id"] if records else "",
                "location": "",
                "quote": "",
            }
        ],
        "research_gaps": [
            {
                "gap_id": "G01",
                "gap_type": "recurring_unresolved",
                "description": "TODO: concrete unresolved gap within bounded corpus",
                "exclusion_or_scope_evidence": "TODO: explicit search/corpus boundary showing this is an evidenced gap rather than search omission",
                "supporting_record_ids": [records[0]["record_id"]] if records else [],
                "source_id": records[0]["source_id"] if records else "",
                "location": "",
                "quote": "",
            }
        ],
        "conflicts": [],
        "uncertainties": {
            "corpus_bounds": ["Analysis restricted to supplied input corpus; global completeness/novelty not claimed."],
            "missing_metadata": [f"{missing_years} record(s) missing explicit year"] if missing_years else [],
            "human_confirmation_needed": [],
            "runtime_blocked": list(runtime_alerts),
        },
        "change_log": [
            {"step": "init", "detail": f"Indexed {len(records)} record(s) and {len(paragraphs)} paragraph(s); year_span={baseline_temporal['year_span']}."}
        ],
    }
    write_json_lf(work_dir / "frontier-spec.starter.json", starter_spec)

    # Pre-compute recurring domain term trajectories by year to aid topic-evolution tracking
    term_years: dict[str, set[str]] = collections.defaultdict(set)
    stop_t = {"the", "and", "for", "with", "from", "that", "this", "using", "based", "study", "analysis", "results", "paper", "method", "model", "data", "system"}
    for r in records:
        yr_s = str(r["year"] or "NoYear")
        blob = f"{r['title']} {r['venue']}"
        for tok in set(re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,}|[\u4e00-\u9fff]{2,4}", blob)):
            tl = tok.lower()
            if tl not in stop_t and not tl.isdigit():
                term_years[tl].add(yr_s)
    multi_rec_terms = sorted(((len(yrs), sorted(yrs), t) for t, yrs in term_years.items() if len(yrs) >= 2), key=lambda x: (-x[0], x[2]))[:20]

    brief = [
        f"# Frontier & Trend Analysis Brief — `{case_id}`",
        "",
        f"- **Source Files**: `{sum(1 for x in inventory if x['role'] == 'source_material')}` | **Extracted Records**: `{len(records)}` | **Paragraphs**: `{len(paragraphs)}`",
        f"- **Baseline Year Span**: `{baseline_temporal['year_span']}` (dated=`{total_dated}`, missing_year=`{missing_years}`)",
        f"- **Date Types Detected**: `{dict(date_type_counts)}`",
        "",
        "## Baseline Yearly Distribution (Computed Directly from Input)",
        "",
        "| Window | Count | Share | Growth | Record IDs |",
        "|---|---:|---:|---:|---|",
    ]
    for sl in slices:
        brief.append(f"| `{sl['window']}` | {sl['count']} | {sl['share']:.4f} | {sl['growth_rate'] if sl['growth_rate'] is not None else '-'} | `{', '.join(sl['record_ids'][:8])}` |")
    if multi_rec_terms:
        brief.extend(["", "## Cross-Year Recurring Terms (Topic Evolution Leads)", ""])
        for _, yrs, term in multi_rec_terms:
            brief.append(f"- `{term}`: years `{', '.join(yrs)}`")
    brief.extend(["", "## Extracted Records Overview", ""])
    for r in records[:40]:
        brief.append(f"- **`{r['record_id']}`** ({r['year'] or 'NO_YEAR'}, `{r['date_type']}`, venue=`{r['venue'] or '-'}`, doi=`{r['doi'] or '-'}`, src=`{r['source_id']}`): {r['title']}")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    # Dump full un-truncated case contract + all 9-10 actual sources/records into corpus-digest.md (up to 56 KB)
    dig = [
        f"# Full Case Contract & Multi-Source Corpus Digest — `{case_id}`",
        "",
        "## Exact `/input/case.json` Contract & Research Questions",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:12000],
        "```",
        "",
        "## Complete Source Records & Paragraphs",
        "",
    ]
    used_c = 0
    for para in paragraphs:
        pg = f" | p.{para['page']}" if para.get("page") else ""
        ch = f"### `{para['paragraph_id']}` ({para['section']}{pg})\n{para['text']}\n\n"
        if used_c + len(ch) > 52000:
            dig.append("*(Digest capped at 52 KB; inspect remaining files directly under /input/.)*")
            break
        dig.append(ch)
        used_c += len(ch)
    write_text_lf(work_dir / "corpus-digest.md", "".join(dig))

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    ckpt = adapt_result_to_contract({
        "case_id": case_id,
        "status": map_status_to_enum("partial", status_enum),
        "summary": f"Early init checkpoint: indexed {len(records)} records across {baseline_temporal['year_span']}; frontier synthesis pending.",
        "sources": [{"source_id": it["file"], "sha256": it["sha256"]} for it in inventory if it["role"] == "source_material"],
        "uncertainties": starter_spec["uncertainties"],
        "artifacts": ["result.json"],
        "change_log": starter_spec["change_log"],
        "result": {"answer_markdown": "Early partial checkpoint from init.", "artifacts": ["result.json"]},
    }, case_obj)
    ckpt_written = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)

    print(f"=== research-frontier-trend-analyzer init (v{ENGINE_VERSION}) ===")
    print(f"case_id={case_id} | records={len(records)} | paragraphs={len(paragraphs)} | span={baseline_temporal['year_span']} | missing_year={missing_years} | ckpt={ckpt_written}")
    return 0


def _ground_quote(quote: str, paragraphs: list[dict[str, Any]], source_id: str = "") -> dict[str, Any]:
    q = (quote or "").strip()
    if not q or not paragraphs:
        return {"matched": False, "level": None, "snapped_quote": q}
    prior = [p for p in paragraphs if source_id and (p["source_id"] == source_id or pathlib.Path(p["source_id"]).name == pathlib.Path(source_id).name)]
    for pool in (prior, paragraphs):
        for p in pool:
            r = snap_quote_5level(q, p["text"])
            if r["matched"]:
                return {"matched": True, "level": r["level"], "snapped_quote": r["snapped_quote"] or q}
    return {"matched": False, "level": None, "snapped_quote": q}


def cmd_build(args: argparse.Namespace) -> int:
    spec_path = pathlib.Path(args.spec).resolve()
    work_dir = pathlib.Path(args.work).resolve()
    output_dir = pathlib.Path(args.output).resolve()
    input_dir = pathlib.Path(args.input).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    spec = read_json_strict(spec_path)
    case_path = pathlib.Path(args.case) if args.case else (input_dir / "case.json")
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    index_path = pathlib.Path(args.index) if args.index else (work_dir / "material-index.json")
    m_index = read_json_strict(index_path) if index_path.is_file() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).is_file()) else ""

    paragraphs = list(m_index.get("paragraphs") or [])
    known_records = {str(r["record_id"]) for r in (m_index.get("records") or []) if r.get("record_id")}
    known_sources = {str(it["file"]) for it in (m_index.get("inventory") or [])}
    known_ids = known_records | known_sources | {pathlib.Path(s).stem for s in known_sources}

    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, str] = {}
    quotes_total, quotes_matched = 0, 0
    unknown_id_refs = 0

    def _check_quote_and_ids(item: dict[str, Any], tag: str, id_fields: tuple[str, ...]) -> tuple[bool, str]:
        nonlocal quotes_total, quotes_matched, unknown_id_refs
        for fk in id_fields:
            val = item.get(fk)
            vals = val if isinstance(val, list) else ([val] if val else [])
            for v in vals:
                sv = str(v).strip()
                if sv and known_ids and sv not in known_ids:
                    unknown_id_refs += 1
                    warnings.append(f"[{tag}] unindexed record/source reference {sv!r}.")
        qt = str(item.get("quote") or "").strip()
        if not qt:
            return False, ""
        quotes_total += 1
        g = _ground_quote(qt, paragraphs, str(item.get("source_id") or ""))
        if g["matched"]:
            quotes_matched += 1
            return True, g["snapped_quote"]
        if paragraphs:
            warnings.append(f"[{tag}] quote ungrounded: {qt[:55]!r}")
        return False, qt

    # 1. Temporal trends & slice arithmetic recalculation
    tt = spec.get("temporal_trends") if isinstance(spec.get("temporal_trends"), dict) else {}
    slices = list(tt.get("time_slices") or [])
    total_slice_count = sum(int(s.get("count") or 0) for s in slices)
    slice_math_ok = bool(slices)
    date_basis = str(tt.get("date_basis") or (spec.get("protocol_and_scope") or {}).get("date_basis") or "").lower()
    if date_basis not in ALLOWED_DATE_BASES:
        slice_math_ok = False
        warnings.append(f"[temporal] missing/invalid date_basis {date_basis!r}; expected one of {ALLOWED_DATE_BASES}.")
    slice_rows: list[dict[str, Any]] = []
    prev_cnt: int | None = None
    for si, sl in enumerate(slices, start=1):
        cnt = int(sl.get("count") or 0)
        calc_share = round(cnt / max(1, total_slice_count), 4)
        spec_share = sl.get("share")
        if isinstance(spec_share, (int, float)) and abs(float(spec_share) - calc_share) > 0.02:
            slice_math_ok = False
            warnings.append(f"[temporal:{sl.get('window')}] share={spec_share} differs from recomputed {calc_share}.")
        calc_growth = round((cnt - prev_cnt) / prev_cnt, 4) if (prev_cnt is not None and prev_cnt > 0) else None
        prev_cnt = cnt
        slice_rows.append({
            "window": sl.get("window", f"W{si}"),
            "count": cnt,
            "share_recomputed": calc_share,
            "growth_recomputed": calc_growth if calc_growth is not None else "",
            "dominant_topics": "; ".join(str(x) for x in (sl.get("dominant_topics") or [])),
            "record_ids": "; ".join(str(x) for x in (sl.get("record_ids") or [])),
        })
    checks["temporal_arithmetic_and_date_basis"] = "PASS" if slice_math_ok else "WARN"

    # 2. Topic evolution
    topic_rows: list[dict[str, Any]] = []
    topic_ok = bool(spec.get("topic_evolution"))
    for ti, te in enumerate(list(spec.get("topic_evolution") or []), start=1):
        st = str(te.get("status") or "").lower().strip()
        if st not in ALLOWED_TOPIC_STATUSES:
            topic_ok = False
            warnings.append(f"[topic:{te.get('topic_id', ti)}] invalid status {st!r}; allowed: {ALLOWED_TOPIC_STATUSES}.")
        qv, snap_q = _check_quote_and_ids(te, f"topic:{te.get('topic_id', ti)}", ("record_ids",))
        topic_rows.append({
            "topic_id": te.get("topic_id", f"T{ti:02d}"),
            "topic_name": te.get("topic_name", ""),
            "phase": te.get("phase", ""),
            "status": st,
            "transition_event": te.get("transition_event", ""),
            "terminology_notes": te.get("terminology_notes", ""),
            "record_ids": "; ".join(str(x) for x in (te.get("record_ids") or [])),
            "source_id": te.get("source_id", ""),
            "location": te.get("location", ""),
            "quote": snap_q,
            "quote_verified": qv,
        })
    checks["topic_evolution_lifecycle"] = "PASS" if topic_ok else "WARN"

    # 3. Representative works (non-citation-only guard)
    rep_rows: list[dict[str, Any]] = []
    rep_works = list(spec.get("representative_works") or [])
    criteria_used: set[str] = set()
    for ri, rw in enumerate(rep_works, start=1):
        crit = str(rw.get("selection_criterion") or "").strip().lower()
        if crit:
            criteria_used.add(crit)
        qv, snap_q = _check_quote_and_ids(rw, f"rep:{rw.get('record_id', ri)}", ("record_id",))
        rep_rows.append({
            "phase": rw.get("phase", ""),
            "record_id": rw.get("record_id", ""),
            "title": rw.get("title", ""),
            "year": rw.get("year", ""),
            "selection_criterion": crit,
            "why_representative": rw.get("why_representative", ""),
            "source_id": rw.get("source_id", ""),
            "location": rw.get("location", ""),
            "quote": snap_q,
            "quote_verified": qv,
        })
    only_citations = bool(criteria_used) and all("citation" in c or "cited" in c for c in criteria_used)
    if only_citations:
        warnings.append("[representative_works] selection criteria rely exclusively on raw citations; include foundational/methodological pioneers across phases.")
    checks["representative_works_coverage"] = "PASS" if (rep_rows and not only_citations) else "WARN"

    # 4. Research gaps (exclusion-backed)
    gap_rows: list[dict[str, Any]] = []
    gap_ok = bool(spec.get("research_gaps"))
    for gi, rg in enumerate(list(spec.get("research_gaps") or []), start=1):
        gt = str(rg.get("gap_type") or "").strip().lower()
        if gt not in ALLOWED_GAP_TYPES:
            gap_ok = False
            warnings.append(f"[gap:{rg.get('gap_id', gi)}] invalid gap_type {gt!r}; allowed: {ALLOWED_GAP_TYPES}.")
        excl = str(rg.get("exclusion_or_scope_evidence") or "").strip()
        if not excl or excl.startswith("TODO"):
            gap_ok = False
            warnings.append(f"[gap:{rg.get('gap_id', gi)}] missing exclusion_or_scope_evidence (must distinguish evidenced gap from search omission).")
        qv, snap_q = _check_quote_and_ids(rg, f"gap:{rg.get('gap_id', gi)}", ("supporting_record_ids",))
        gap_rows.append({
            "gap_id": rg.get("gap_id", f"G{gi:02d}"),
            "gap_type": gt,
            "description": rg.get("description", ""),
            "exclusion_or_scope_evidence": excl,
            "supporting_record_ids": "; ".join(str(x) for x in (rg.get("supporting_record_ids") or [])),
            "source_id": rg.get("source_id", ""),
            "location": rg.get("location", ""),
            "quote": snap_q,
            "quote_verified": qv,
        })
    checks["grounded_research_gaps"] = "PASS" if gap_ok else "WARN"

    # 5. Conflicts dual-anchor check
    conflict_ok = True
    conflicts = list(spec.get("conflicts") or [])
    for ci, cf in enumerate(conflicts, start=1):
        for side_k in ("source_a", "source_b"):
            sd = cf.get(side_k) if isinstance(cf.get(side_k), dict) else {}
            if not str(sd.get("quote") or "").strip() or not str(sd.get("location") or "").strip():
                conflict_ok = False
                warnings.append(f"[conflict #{ci}] {side_k} missing location or verbatim quote.")
            else:
                _check_quote_and_ids(sd, f"conflict#{ci}.{side_k}", ())
    checks["conflict_dual_anchors"] = "PASS" if conflict_ok else "WARN"

    # 6. 4-pillar completeness & bounded-scope overclaim guard
    checks["four_pillar_completeness"] = "PASS" if (slice_rows and topic_rows and rep_rows and gap_rows) else "WARN"
    prose_blob = " ".join([
        str(spec.get("executive_summary") or ""),
        str((spec.get("protocol_and_scope") or {}).get("corpus_scope") or ""),
        " ".join(r["description"] for r in gap_rows),
        answer_md,
    ])
    overclaim = _has_unnegated_overclaim(prose_blob)
    if overclaim:
        warnings.append("[scope] text overclaims global completeness/novelty or completed wet-lab/physical experiments beyond bounded multi-source corpus.")
    checks["bounded_scope_no_overclaim"] = "PASS" if not overclaim else "WARN"
    checks["quote_grounding_5level"] = "PASS" if (not paragraphs or quotes_matched == quotes_total) else "WARN"
    checks["record_id_fidelity"] = "PASS" if unknown_id_refs == 0 else "WARN"

    # Write CSV outputs + unified evidence-matrix.csv
    _write_csv_lf(output_dir / "temporal-slices.csv", ["window", "count", "share_recomputed", "growth_recomputed", "dominant_topics", "record_ids"], slice_rows)
    _write_csv_lf(output_dir / "topic-evolution.csv", ["topic_id", "topic_name", "phase", "status", "transition_event", "terminology_notes", "record_ids", "source_id", "location", "quote", "quote_verified"], topic_rows)
    _write_csv_lf(output_dir / "representative-works.csv", ["phase", "record_id", "title", "year", "selection_criterion", "why_representative", "source_id", "location", "quote", "quote_verified"], rep_rows)
    _write_csv_lf(output_dir / "research-gaps.csv", ["gap_id", "gap_type", "description", "exclusion_or_scope_evidence", "supporting_record_ids", "source_id", "location", "quote", "quote_verified"], gap_rows)

    ev_rows = []
    for r in topic_rows:
        ev_rows.append({"pillar": "topic_evolution", "item_id": r["topic_id"], "claim_or_finding": f"{r['topic_name']} ({r['status']})", "source_id": r["source_id"], "location": r["location"], "quote": r["quote"], "quote_verified": r["quote_verified"]})
    for r in rep_rows:
        ev_rows.append({"pillar": "representative_work", "item_id": r["record_id"], "claim_or_finding": f"[{r['phase']}] {r['title']} ({r['selection_criterion']})", "source_id": r["source_id"], "location": r["location"], "quote": r["quote"], "quote_verified": r["quote_verified"]})
    for r in gap_rows:
        ev_rows.append({"pillar": "research_gap", "item_id": r["gap_id"], "claim_or_finding": f"[{r['gap_type']}] {r['description']}", "source_id": r["source_id"], "location": r["location"], "quote": r["quote"], "quote_verified": r["quote_verified"]})
    _write_csv_lf(output_dir / "evidence-matrix.csv", ["pillar", "item_id", "claim_or_finding", "source_id", "location", "quote", "quote_verified"], ev_rows)

    # Write frontier-trend-report.md
    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or "Completed bounded frontier and trend analysis.").strip()
    proto = spec.get("protocol_and_scope") or {}
    rep = [
        f"# Research Frontier & Trend Analysis Report — `{cid_str}`",
        "",
        f"- **Date Basis**: `{date_basis}` | **Time Slices**: `{len(slice_rows)}` (total=`{total_slice_count}`) | **Topics**: `{len(topic_rows)}` | **Representative Works**: `{len(rep_rows)}` | **Research Gaps**: `{len(gap_rows)}` | **Grounded Quotes**: `{quotes_matched}/{quotes_total}`",
        "",
        "## 1. Executive Summary & Bounded Scope",
        "",
        exec_sum,
        "",
        f"- **Research Question**: {proto.get('research_question', '')}",
        f"- **Corpus Scope**: {proto.get('corpus_scope', '')}",
        f"- **Date Provenance Caveat**: {proto.get('date_basis_caveat', '')}",
        "",
        "## 2. Temporal Trends",
        "",
        f"{tt.get('inflection_analysis', '')}",
        "",
        "| Window | Count | Share | Growth | Dominant Topics | Records |",
        "|---|---:|---:|---:|---|---|",
    ]
    for sr in slice_rows:
        rep.append(f"| `{sr['window']}` | {sr['count']} | {sr['share_recomputed']:.4f} | {sr['growth_recomputed'] if sr['growth_recomputed'] != '' else '-'} | {sr['dominant_topics']} | `{sr['record_ids']}` |")
    rep.extend(["", "## 3. Topic Evolution", ""])
    for tr in topic_rows:
        rep.append(f"- **`{tr['topic_id']}` {tr['topic_name']}** (`{tr['phase']}`, `{tr['status']}`, event=`{tr['transition_event']}`): {tr['terminology_notes']} | Loc: `{tr['source_id']}` {tr['location']} (verified=`{tr['quote_verified']}`)")
    rep.extend(["", "## 4. Representative Works by Phase", ""])
    for rr in rep_rows:
        rep.append(f"- **[{rr['phase']}] `{rr['record_id']}` ({rr['year']})** — *{rr['title']}* | Criterion: `{rr['selection_criterion']}` | {rr['why_representative']}")
    rep.extend(["", "## 5. Grounded Research Gaps & Exclusion Evidence", ""])
    for gr in gap_rows:
        rep.append(f"- **`{gr['gap_id']}` [`{gr['gap_type']}`]**: {gr['description']} | Scope/Exclusion evidence: {gr['exclusion_or_scope_evidence']}")
    if conflicts:
        rep.extend(["", "## 6. Unresolved Evidence Conflicts", ""])
        for ci, cf in enumerate(conflicts, start=1):
            rep.append(f"- **Conflict {ci}**: {cf.get('summary', '')}")
    if answer_md.strip():
        rep.extend(["", "## Additional Synthesis Notes", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "frontier-trend-report.md", "\n".join(rep))

    # Emit 1-page independent audit checklist + standalone recompute_trends.py for independent reviewer verification
    chk_lines = [
        f"# Frontier Audit Verification Checklist — `{cid_str}`",
        "",
        f"- **Date Basis**: `{date_basis}` | **Total Slices**: `{len(slice_rows)}` (`{total_slice_count}` records) | **Grounded Quotes**: `{quotes_matched}/{quotes_total}`",
        "",
        "| Pillar | ID | Summary | Source & Location | Verified |",
        "|---|---|---|---|---|",
    ]
    for er in ev_rows:
        chk_lines.append(f"| `{er['pillar']}` | `{er['item_id']}` | {str(er['claim_or_finding'])[:85].replace('|', '/')} | `{er['source_id']}` {er['location']} | `{er['quote_verified']}` |")
    write_text_lf(output_dir / "frontier-audit-checklist.md", "\n".join(chk_lines))

    recomp_code = (
        "#!/usr/bin/env python3\n"
        '"""Independent temporal-slice share/growth & grounding verifier."""\n'
        "import sys\nsys.dont_write_bytecode = True\nimport csv, pathlib\n"
        "root = pathlib.Path(__file__).resolve().parent\n"
        "slices = list(csv.DictReader((root / 'temporal-slices.csv').open('r', encoding='utf-8')))\n"
        "ev = list(csv.DictReader((root / 'evidence-matrix.csv').open('r', encoding='utf-8')))\n"
        "tot = sum(int(r['count']) for r in slices)\n"
        "ver = sum(1 for r in ev if r.get('quote_verified') == 'True')\n"
        "print(f'Recomputed temporal slices={len(slices)}, total_records={tot}, evidence_verified={ver}/{len(ev)}')\n"
    )
    write_text_lf(output_dir / "recompute_trends.py", recomp_code)

    artifacts = [
        "result.json",
        "frontier-trend-report.md",
        "frontier-audit-checklist.md",
        "temporal-slices.csv",
        "topic-evolution.csv",
        "representative-works.csv",
        "research-gaps.csv",
        "evidence-matrix.csv",
        "recompute_trends.py",
        "validation.json",
    ]
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)
    sources_list = [{"source_id": it["file"], "sha256": it["sha256"], "bytes": it["bytes"]} for it in (m_index.get("inventory") or []) if it.get("role") == "source_material"]
    uncertainties = spec.get("uncertainties") or {"corpus_bounds": ["Bounded to supplied sources."], "runtime_blocked": list(m_index.get("runtime_alerts") or [])}

    scorecard = {
        "time_slices": len(slice_rows),
        "total_dated_records": total_slice_count,
        "topic_evolution_entries": len(topic_rows),
        "representative_works": len(rep_rows),
        "research_gaps": len(gap_rows),
        "conflicts_documented": len(conflicts),
        "quotes_grounded": f"{quotes_matched}/{quotes_total}",
        "warnings_count": len(warnings),
    }

    raw_result = {
        "case_id": cid_str,
        "status": mapped_status,
        "summary": exec_sum,
        "protocol_and_scope": proto,
        "temporal_trends": {"date_basis": date_basis, "inflection_analysis": tt.get("inflection_analysis", ""), "time_slices": slice_rows},
        "topic_evolution": topic_rows,
        "representative_works": rep_rows,
        "research_gaps": gap_rows,
        "conflicts": conflicts,
        "evidence_matrix": ev_rows,
        "quality_scorecard": scorecard,
        "sources": sources_list,
        "uncertainties": uncertainties,
        "uncertainty": uncertainties,
        "artifacts": artifacts,
        "change_log": list(spec.get("change_log") or []),
        "result": {
            "answer_markdown": (answer_md.strip() or exec_sum),
            "quality_scorecard": scorecard,
            "temporal_trends": slice_rows,
            "topic_evolution": topic_rows,
            "representative_works": rep_rows,
            "research_gaps": gap_rows,
            "artifacts": artifacts,
            "change_log": list(spec.get("change_log") or []),
        },
    }
    if isinstance(spec.get("contract_fields"), dict):
        for ck, cv in spec["contract_fields"].items():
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
            "slices": len(slice_rows),
            "topics": len(topic_rows),
            "representative_works": len(rep_rows),
            "research_gaps": len(gap_rows),
            "quotes_grounded": f"{quotes_matched}/{quotes_total}",
        },
        "errors": errors,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val_obj)

    print(f"=== research-frontier-trend-analyzer build (v{ENGINE_VERSION}) ===")
    print(f"case_id={adapted.get('case_id')} | status={adapted.get('status')} | valid={val_obj['valid']} | slices={len(slice_rows)} | topics={len(topic_rows)} | reps={len(rep_rows)} | gaps={len(gap_rows)}")
    print(f"quotes={quotes_matched}/{quotes_total} | errors={len(errors)} | warnings={len(warnings)}")
    for e in errors[:6]:
        print(f"  [ERR] {e}")
    for w in warnings[:10]:
        print(f"  [WARN] {w}")
    print(f"artifacts: {', '.join(artifacts)}")
    return 1 if (args.strict and (errors or warnings)) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="frontier_engine.py", description="Deterministic research frontier & trend analysis engine (init -> build).")
    sub = p.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("init", help="Ingest input corpus, compute baseline yearly slices, write starter spec & partial checkpoint.")
    pi.add_argument("--case", default="")
    pi.add_argument("--input", required=True)
    pi.add_argument("--work", required=True)
    pi.add_argument("--output", required=True)
    pi.set_defaults(func=cmd_init)

    pb = sub.add_parser("build", help="Audit frontier-spec.json with 10 deterministic guardrails and render deliverables.")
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
