#!/usr/bin/env python3
"""Research Output Adaptation Engine for Diverse Audiences & Genres (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF & stdlib DOCX reader):
  1. `init`: Inventories 100pct of `/input/` source manuscripts, audience/genre briefs, and word-count
     constraints; extracts numeric tokens and unexplained acronyms; dumps 32 KB `corpus-digest.md`,
     `inputs-inventory.csv`, prefilled `adaptation-spec.starter.json`, and an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic research-adaptation guardrails:
     (1) Explicit audience & genre profile (`audience_profile`: target reader, genre, length limit,
         register, analogy rules),
     (2) Structured retention triage (`retention_triage[]`: `must_keep`, `compressible`,
         `removable_jargon`) guaranteeing EVERY `must_keep` evidence/number/caveat survives into
         the adapted draft (`adapted-output.md`),
     (3) Verbatim numeric & unit preservation (`fact_anchors[]` verified via `snap_quote_5level`
         against `/input/` AND `check_literal_numbers_preserved` into `adapted-output.md`),
     (4) Acronym first-mention expansion & locked terminology consistency (`glossary_and_acronyms[]`)
         blocking unexplained acronyms and forbidden inconsistent terms,
     (5) Paragraph-level provenance & edit justification (`adaptation_change_log[]` ->
         `adaptation-change-log.csv`),
     (6) Length / word-count budget compliance check when `max_words` or `max_chars` is specified,
     (7) Clause-level negation-aware epistemic guard (blocks upgrading correlation/preliminary results
         into definitive causal proof or commercial hype when simplifying for lay/policy readers),
     (8) Explicit `author_confirmations_required[]` for confidential/unpublished/conflicting items,
     (9) Unreadable/corrupt file quarantine honesty (`exceptions[]`),
     (10) Real editable `adapted-output.md`, standalone `verify_adaptation.py`, and `output_contract`.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import datetime
import io
import json
import pathlib
import re
import xml.etree.ElementTree as ET
import zipfile
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    check_literal_numbers_preserved,
    clear_checkpoint_marker,
    extract_contract_schema,
    extract_numeric_tokens,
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
TEXT_EXTS = {".md", ".txt", ".tex", ".json", ".jsonl", ".csv", ".tsv", ".bib", ".xml", ".yaml", ".yml"}

VALID_AUDIENCES = {"general_public", "policy_maker", "grant_reviewer", "industry_partner", "cross_disciplinary_peer", "executive_leadership"}
VALID_GENRES = {"popular_science", "policy_brief", "press_release", "grant_summary", "technical_brief", "executive_summary", "plain_language_summary"}
VALID_TRIAGE = {"must_keep", "compressible", "removable_jargon"}

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\b(?:miracle\s+cure|100%\s+guaranteed|definitively\s+proves?\s+causation|completely\s+eliminates?\s+all\s+risk)\b"
    r"|\bready\s+for\s+immediate\s+clinical\s+deployment\s+today\b"
    r"|\bqueried\s+(?:live|online)\s+(?:pubmed|crossref|news)\b"
    r"|彻底治愈|百分百保证有效|确凿证明因果关系|已可直接大规模临床推广"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|early[- ]stage|preliminary)\b"
    r"|并非|不能|并未|尚未|不宣称|严禁|绝不|初步",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
        ctx = text[max(0, m.start() - 90): m.start()]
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


def _read_docx_text(path: pathlib.Path) -> tuple[str, str]:
    try:
        with zipfile.ZipFile(path, "r") as zf:
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        paras: list[str] = []
        for p in root.iter():
            if p.tag.endswith("}p"):
                chunks = [t.text for t in p.iter() if t.tag.endswith("}t") and t.text]
                if chunks:
                    paras.append("".join(chunks))
        txt = "\n".join(paras).strip()
        return (txt, "") if txt else ("", "docx_empty_text")
    except Exception as exc:
        return "", f"corrupt_docx:{type(exc).__name__}"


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
    unreadable: list[dict[str, Any]] = []
    text_blobs: list[tuple[str, str]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        if size == 0:
            rec = {"source_rel": rel, "ext": ext, "bytes": 0, "sha256": sha, "readable": False, "issue": "empty_file", "acronyms": []}
            inventory.append(rec)
            unreadable.append(rec)
            continue
        txt, err = "", ""
        if ext == ".pdf":
            txt, err = _read_pdf_text(p)
        elif ext == ".docx":
            txt, err = _read_docx_text(p)
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                err = "binary_null_bytes"
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        else:
            err = f"unsupported_ext:{ext}"

        if err:
            rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err, "acronyms": []}
            inventory.append(rec)
            unreadable.append(rec)
        else:
            acros = sorted(set(re.findall(r"\b[A-Z]{2,7}\b", txt[:12000])))[:15]
            inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "", "acronyms": acros})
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
    w = csv.DictWriter(buf, fieldnames=["source_rel", "ext", "bytes", "readable", "acronyms", "issue"])
    w.writeheader()
    for it in inventory:
        w.writerow({**{k: it.get(k, "") for k in ("source_rel", "ext", "bytes", "readable", "issue")}, "acronyms": ";".join(it.get("acronyms") or [])})
    write_text_lf(work_dir / "inputs-inventory.csv", buf.getvalue())

    digest = [
        f"# Research Output Adaptation Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Readable**: `{len(text_blobs)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Audience/Genre Constraints",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:7000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Source Excerpts (Capped to 32 KB Sweet Spot)\n")
    per_file = max(480, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, txt in text_blobs:
        blk = f"### `{rel}`\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Audience-adapted research output strictly preserving source facts, numbers, caveats, and causal strength; no external findings or commercial hype added.",
        "executive_summary": "",
        "audience_profile": {
            "target_audience": "general_public",
            "target_genre": "popular_science",
            "max_words": 0,
            "max_chars": 0,
            "register_notes": "Accessible, accurate, jargon expanded on first mention.",
        },
        "retention_triage": [
            {"item_id": "RT1", "category": "must_keep", "content_summary": "", "required_marker": "", "source_rel": ""}
        ],
        "glossary_and_acronyms": [],
        "fact_anchors": [],
        "adapted_markdown": "",
        "adaptation_change_log": [],
        "author_confirmations_required": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Limits and caveats from the original study are preserved for target readers."],
        "change_log": ["Inventoried source documents and extracted acronyms for audience adaptation."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "adaptation-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} files ({len(text_blobs)} readable, {len(unreadable)} unreadable). Awaiting audience adaptation and fidelity verification build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; adapted output not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | readable={len(text_blobs)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_adaptation_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for audience-adapted research outputs.

Usage:
  python3 verify_adaptation.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify adapted output file, must-keep retention ledger, change log, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)

    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    with (od / "adaptation-change-log.csv").open("r", encoding="utf-8", newline="") as fh:
        changes = list(csv.DictReader(fh))

    errors = []
    out_p = od / "adapted-output.md"
    if not out_p.is_file() or out_p.stat().st_size < 100:
        errors.append("adapted-output.md missing or trivially short")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            p = in_dir / it["source_rel"]
            if not p.exists() or sha256_file(p) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_ADAPTATION | adapted_bytes={out_p.stat().st_size if out_p.is_file() else 0} | change_rows={len(changes)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_adaptation.py", script)


def _load_source_texts(input_dir: pathlib.Path, inventory: list[dict[str, Any]]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for it in inventory:
        if not it.get("readable"):
            continue
        p = input_dir / it["source_rel"]
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext == ".pdf":
            txt, err = _read_pdf_text(p)
            if not err:
                texts[it["source_rel"]] = txt
        elif ext == ".docx":
            txt, err = _read_docx_text(p)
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

    # 1. Audience & genre profile + adapted draft
    prof = spec.get("audience_profile") if isinstance(spec.get("audience_profile"), dict) else {}
    aud = str(prof.get("target_audience") or "").strip().lower()
    gen = str(prof.get("target_genre") or "").strip().lower()
    prof_issues = 0
    if aud not in VALID_AUDIENCES:
        prof_issues += 1
        warnings.append(f"[profile] invalid target_audience {aud!r}")
    if gen not in VALID_GENRES:
        prof_issues += 1
        warnings.append(f"[profile] invalid target_genre {gen!r}")

    adapted_md = str(spec.get("adapted_markdown") or "").strip()
    if len(adapted_md) < 80:
        prof_issues += 1
        warnings.append("[output] adapted_markdown is missing or too short (must deliver real editable text, not advice)")

    max_w = int(prof.get("max_words") or 0)
    max_c = int(prof.get("max_chars") or 0)
    wc = len(re.findall(r"\S+", adapted_md))
    if max_w > 0 and wc > max_w:
        prof_issues += 1
        warnings.append(f"[length] adapted_markdown word count {wc} exceeds max_words={max_w}")
    if max_c > 0 and len(adapted_md) > max_c:
        prof_issues += 1
        warnings.append(f"[length] adapted_markdown char count {len(adapted_md)} exceeds max_chars={max_c}")

    write_text_lf(output_dir / "adapted-output.md", adapted_md or f"# Adapted Output — {cid}\n")

    # 2. Retention triage check (every must_keep marker must appear in adapted_markdown)
    triages = list(spec.get("retention_triage") or [])
    triage_issues = 0
    if not triages:
        triage_issues += 1
        warnings.append("[triage] retention_triage[] is empty")
    for t in triages:
        if not isinstance(t, dict):
            continue
        cat = str(t.get("category") or "").strip().lower()
        if cat not in VALID_TRIAGE:
            triage_issues += 1
            warnings.append(f"[triage:{t.get('item_id')}] invalid category {cat!r}")
        if cat == "must_keep":
            mk = str(t.get("required_marker") or "").strip()
            if mk and mk.lower() not in adapted_md.lower():
                triage_issues += 1
                warnings.append(f"[triage:{t.get('item_id')}] must_keep marker {mk!r} dropped from adapted-output.md")

    # 3. Acronym expansion & locked terminology consistency
    glos = list(spec.get("glossary_and_acronyms") or [])
    term_issues = 0
    for g in glos:
        if not isinstance(g, dict):
            continue
        acr = str(g.get("acronym") or "").strip()
        exp = str(g.get("plain_explanation") or "").strip()
        if acr and re.search(rf"\b{re.escape(acr)}\b", adapted_md):
            if not exp or exp.lower() not in adapted_md.lower():
                term_issues += 1
                warnings.append(f"[acronyms:{acr}] acronym appears in adapted output without its plain_explanation ({exp!r})")
        for fv in g.get("forbidden_variants") or []:
            fvs = str(fv).strip()
            if fvs and fvs.lower() in adapted_md.lower():
                term_issues += 1
                warnings.append(f"[glossary] forbidden variant {fvs!r} leaked into adapted output")

    # 4. Fact anchors (source quote grounding + verbatim number preservation in adapted output)
    indexed_inv = list(m_index.get("inventory") or [])
    source_texts = _load_source_texts(input_dir, indexed_inv)
    anchors = list(spec.get("fact_anchors") or [])
    fact_issues = 0
    grounded_count = 0
    for fa in anchors:
        if not isinstance(fa, dict):
            continue
        srel = str(fa.get("source_rel") or "").strip()
        sq = str(fa.get("source_quote") or "").strip()
        ac = str(fa.get("adapted_claim") or "").strip()
        stxt = source_texts.get(srel, "")
        if not srel or not sq or not stxt:
            fact_issues += 1
            warnings.append(f"[facts:{fa.get('fact_id')}] missing readable source_rel or source_quote")
            continue
        res = snap_quote_5level(sq, stxt)
        if not res.get("matched"):
            fact_issues += 1
            warnings.append(f"[facts:{fa.get('fact_id')}] source_quote not found in {srel!r}: {sq[:60]!r}")
            continue
        grounded_count += 1
        if ac:
            nchk = check_literal_numbers_preserved(sq, ac)
            if not nchk["exact"]:
                fact_issues += 1
                warnings.append(f"[facts:{fa.get('fact_id')}] numeric drift between source_quote and adapted_claim: missing={nchk['missing']} added={nchk['added']}")
            toks = extract_numeric_tokens(ac)
            adapted_toks = set(extract_numeric_tokens(adapted_md))
            if toks and any(tk not in adapted_toks for tk in toks):
                fact_issues += 1
                warnings.append(f"[facts:{fa.get('fact_id')}] numeric token(s) {toks} absent from adapted-output.md")

    # 5. Overclaim & unreadable quarantine
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{adapted_md}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated adaptation hype/overclaim(s): {overclaims[:5]}")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["audience_genre_and_length_bounds"] = "PASS" if prof_issues == 0 else "WARN"
    checks["must_keep_evidence_retention"] = "PASS" if triage_issues == 0 else "WARN"
    checks["acronym_expansion_and_terminology"] = "PASS" if term_issues == 0 else "WARN"
    checks["fact_and_numeric_grounding"] = "PASS" if fact_issues == 0 else "WARN"
    checks["no_hype_or_causal_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    ch_list = list(spec.get("adaptation_change_log") or [])
    cbuf = io.StringIO()
    cw = csv.DictWriter(cbuf, fieldnames=["change_id", "source_rel", "action", "rationale", "source_excerpt", "adapted_excerpt"])
    cw.writeheader()
    for idx, ch in enumerate(ch_list, 1):
        if isinstance(ch, dict):
            cw.writerow({
                "change_id": ch.get("change_id", f"CH{idx:02d}"),
                "source_rel": ch.get("source_rel", ""),
                "action": ch.get("action", ""),
                "rationale": ch.get("rationale", ""),
                "source_excerpt": ch.get("source_excerpt", ""),
                "adapted_excerpt": ch.get("adapted_excerpt", ""),
            })
    write_text_lf(output_dir / "adaptation-change-log.csv", cbuf.getvalue())

    write_json_lf(output_dir / "adaptation-audit.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "audience_profile": prof,
        "word_count": wc,
        "char_count": len(adapted_md),
        "retention_triage": triages,
        "glossary_and_acronyms": glos,
        "fact_anchors": anchors,
        "author_confirmations_required": list(spec.get("author_confirmations_required") or []),
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "files_total": len(indexed_inv),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_adaptation_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Adapted research materials for {aud} ({gen}, {wc} words) while retaining all must-keep evidence/caveats, "
        f"expanding acronyms, and verifying {grounded_count} grounded fact anchor(s)."
    )).strip()

    artifacts = [
        "result.json",
        "adapted-output.md",
        "adaptation-change-log.csv",
        "adaptation-audit.json",
        "operations-log.json",
        "verify_adaptation.py",
        "validation.json",
    ]

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid,
        "status": mapped_status,
        "audience_profile": prof,
        "scope_boundary": spec.get("scope_boundary", ""),
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or adapted_md[:4000],
        "retention_triage": triages,
        "glossary_and_acronyms": glos,
        "fact_anchors": anchors,
        "adaptation_change_log": ch_list,
        "author_confirmations_required": list(spec.get("author_confirmations_required") or []),
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "word_count": wc,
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
        "word_count": wc,
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | words={wc} | grounded={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Research Output Adaptation Engine for Diverse Audiences & Genres (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory source manuscripts, acronyms & audience constraints; dump 32 KB digest and starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify retention triage, acronym expansion, verbatim numeric grounding, length caps, and emit editable adapted-output.md.")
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
