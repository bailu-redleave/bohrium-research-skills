#!/usr/bin/env python3
"""Cross-Lingual Literature Retrieval, Terminology Alignment & Work-View Deduplication Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback for PDFs and stdlib zip/XML
for DOCX) implementing a deterministic 2-step workflow:
  1. `init`: Inventories 100pct of `/input/` multilingual corpus views, computes SHA-256 hashes,
     automatically flags byte-identical exact duplicates, extracts DOIs, language cues (Portuguese,
     English, Chinese, Japanese, German, Spanish, French), and version-role cues (`original_body`,
     `publisher_full_translation`, `english_abstract_only`, `exact_duplicate`), writes 32 KB
     `corpus-digest.md`, `corpus-inventory.csv`, prefilled `cross-lingual-spec.starter.json`,
     and an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic cross-lingual retrieval guardrails:
     (1) Controlled terminology glossary & back-translation provenance (`terminology_glossary[]`),
     (2) Bidirectional per-language query provenance (`multilingual_queries[]`),
     (3) 100pct corpus view accounting preserving `source_rel`, `doi`, `version_role`,
         `body_language`, `original_language`, and `attribution` (`corpus_views[]`),
     (4) Canonical work-level deduplication: collapses byte-identical SHA-256 duplicates and
         multi-language/abstract views of the same DOI/work into unique `canonical_works[]`,
     (5) Abstract-only and translation-version epistemic boundaries,
     (6) Mistranslation / false-positive audit (`mistranslation_audit[]`),
     (7) 5-level lossless quote grounding against `/input/` files (`snap_quote_5level`),
     (8) Clause-level negation-aware overclaim guard (forbids unnegated live-coverage,
         unseen-language, new-study, or abstract-as-full-body claims),
     (9) Unreadable/corrupt file quarantine honesty (`exceptions[]`),
     (10) Pure-backend CSV/JSON/MD deliverables, standalone `verify_cross_lingual.py`, and
          `output_contract` adaptation.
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
TEXT_EXTS = {".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".bib", ".xml", ".yaml", ".yml", ".html", ".htm"}

VALID_VERSION_ROLES = {
    "original_body",
    "publisher_full_translation",
    "english_abstract_only",
    "exact_duplicate",
    "bilingual_edition",
    "metadata_only",
    "query_fixture",
    "unreadable_quarantined",
}
VALID_TRANS_METHODS = {
    "controlled_glossary",
    "source_attested",
    "back_translation_verified",
    "domain_ontology",
    "bilingual_edition_pair",
}
VALID_AUDIT_DECISIONS = {
    "confirmed_match",
    "false_positive_rejected",
    "abstract_only_bounded",
    "exact_duplicate_collapsed",
    "requires_human_review",
}

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
PT_CUES = re.compile(
    r"\b(?:estudo|métodos|metodos|resultados|conclusão|conclusao|resumo|objetivo|pacientes|análise|analise|"
    r"entre|para|como|pelo|pela|foram|dados|tratamento|população|populacao|português|portugues)\b|[ãõçáéíóúâêô]",
    re.I,
)
EN_CUES = re.compile(
    r"\b(?:the|and|with|from|study|methods|results|conclusion|abstract|background|patients|analysis|were|that|this)\b",
    re.I,
)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
KANA_RE = re.compile(r"[\u3040-\u30ff]")
DE_CUES = re.compile(r"\b(?:und|der|die|das|mit|für|studie|ergebnisse|methode|zusammenfassung)\b|[äöüß]", re.I)

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\blive\s+(?:database\s+)?(?:coverage|search|retrieval|querying|index)\s+(?:confirmed|verified|complete|performed)\b"
    r"|\bqueried\s+live\s+(?:crossref|pubmed|openalex|scopus|wos|databases?)\b"
    r"|\bunseen\s+language(?:s)?\s+(?:covered|retrieved|verified|confirmed)\b"
    r"|\ball\s+world\s+languages\s+(?:covered|searched)\b"
    r"|\bnew\s+(?:external\s+)?stud(?:y|ies)\s+(?:discovered|found|added|retrieved)\s+(?:outside|beyond)\b"
    r"|\bfull[- ]text\s+(?:methods|results|body)\s+(?:verified|confirmed)\s+from\s+(?:the\s+)?abstract[- ]only\b"
    r"|已实现在线实时全库覆盖|已检索语料库外未见语种|发现语料库外的新增研究|仅凭英文摘要即已确认全文方法细节"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|none|zero|offline|bounded)\b"
    r"|不宣称|并未|没有|无|非|绝不|严禁|仅限本地|离线",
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


def _normalize_doi(raw: str) -> str:
    s = (raw or "").strip()
    s = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", s, flags=re.I)
    s = s.rstrip(".,;)]}>\"'")
    return s.lower()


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


def _detect_language(txt: str, rel: str) -> str:
    sample = txt[:8000]
    low_rel = rel.lower()
    kana_n = len(KANA_RE.findall(sample))
    cjk_n = len(CJK_RE.findall(sample))
    pt_n = len(PT_CUES.findall(sample))
    en_n = len(EN_CUES.findall(sample))
    de_n = len(DE_CUES.findall(sample))

    if kana_n >= 8:
        return "ja"
    if cjk_n >= 20 and en_n < 30:
        return "zh"
    if cjk_n >= 20 and en_n >= 30:
        return "bilingual"
    if pt_n >= 12 and pt_n >= en_n * 0.45:
        if en_n >= 40 and pt_n >= 40:
            return "bilingual"
        return "pt"
    if de_n >= 12 and de_n > en_n * 0.6:
        return "de"
    if en_n >= 8:
        return "en"
    if any(k in low_rel for k in ("_pt", "-pt", "portuguese", "ptbr", "pt_br")):
        return "pt"
    if any(k in low_rel for k in ("_en", "-en", "english")):
        return "en"
    return "unknown"


def _guess_version_role(rel: str, txt: str, dup_of: str) -> str:
    if dup_of:
        return "exact_duplicate"
    low = rel.lower()
    head = txt[:1500].lower()
    if any(k in low for k in ("duplicate", "dup_", "_dup", "copy")):
        return "exact_duplicate"
    if "abstract_only" in low or "abstract-only" in low or "abstract only" in head or "english abstract only" in head:
        return "english_abstract_only"
    if any(k in low for k in ("translation", "translated", "full_trans", "publisher_en")) or any(
        k in head for k in ("publisher full translation", "english translation of", "translated from portuguese", "translated from")
    ):
        return "publisher_full_translation"
    if any(k in low for k in ("query", "queries", "question")):
        return "query_fixture"
    if "bilingual" in low:
        return "bilingual_edition"
    return "original_body"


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
    text_blobs: list[tuple[str, str, str, str]] = []
    seen_sha: dict[str, str] = {}
    exact_dup_pairs: list[dict[str, str]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        dup_of = seen_sha.get(sha, "")
        if not dup_of:
            seen_sha[sha] = rel
        else:
            exact_dup_pairs.append({"duplicate_rel": rel, "primary_rel": dup_of, "sha256": sha})

        if size == 0:
            rec = {
                "source_rel": rel, "ext": ext, "bytes": 0, "sha256": sha, "readable": False,
                "issue": "empty_file", "lang_hint": "unknown", "version_role_hint": "unreadable_quarantined",
                "dois": [], "sha256_duplicate_of": dup_of,
            }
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
            rec = {
                "source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False,
                "issue": err, "lang_hint": "unknown", "version_role_hint": "unreadable_quarantined",
                "dois": [], "sha256_duplicate_of": dup_of,
            }
            inventory.append(rec)
            unreadable.append(rec)
        else:
            dois = sorted({_normalize_doi(m.group(1)) for m in DOI_RE.finditer(txt[:20000])})[:6]
            lang = _detect_language(txt, rel)
            vrole = _guess_version_role(rel, txt, dup_of)
            inventory.append({
                "source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True,
                "issue": "", "lang_hint": lang, "version_role_hint": vrole,
                "dois": dois, "sha256_duplicate_of": dup_of,
            })
            text_blobs.append((rel, lang, vrole, txt))

    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_count": len(inventory),
        "exact_duplicate_pairs": exact_dup_pairs,
        "inventory": inventory,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    buf = io.StringIO()
    w = csv.DictWriter(
        buf,
        fieldnames=["source_rel", "version_role_hint", "lang_hint", "dois", "sha256_duplicate_of", "ext", "bytes", "readable", "issue"],
    )
    w.writeheader()
    for it in inventory:
        w.writerow({
            **{k: it.get(k, "") for k in ("source_rel", "version_role_hint", "lang_hint", "sha256_duplicate_of", "ext", "bytes", "readable", "issue")},
            "dois": ";".join(it.get("dois") or []),
        })
    write_text_lf(work_dir / "corpus-inventory.csv", buf.getvalue())

    digest = [
        f"# Cross-Lingual Literature Retrieval Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Readable**: `{len(text_blobs)}` | **SHA-256 Exact Duplicates**: `{len(exact_dup_pairs)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Cross-Lingual Questions",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Corpus View Inventory, Language/Version Hints & Exact Duplicates\n")
    for it in inventory:
        dup_tag = f" | EXACT_DUP_OF={it['sha256_duplicate_of']}" if it["sha256_duplicate_of"] else ""
        ln = f"- `{it['source_rel']}` (`{it['version_role_hint']}` | lang=`{it['lang_hint']}` | dois=`{it['dois']}`{dup_tag})"
        if cur_len + len(ln) + 1 <= budget - 8000:
            digest.append(ln)
            cur_len += len(ln) + 1

    digest.append("\n## Source Excerpts (Capped to 32 KB Sweet Spot)\n")
    per_file = max(480, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, lang, vrole, txt in text_blobs:
        blk = f"### `{rel}` (`{vrole}`, lang=`{lang}`)\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    # Build helpful DOI-to-work_id starter grouping
    doi_to_wid: dict[str, str] = {}
    rel_to_wid: dict[str, str] = {}
    w_counter = 1
    starter_views: list[dict[str, Any]] = []
    for it in inventory:
        rel = it["source_rel"]
        dup_of = it["sha256_duplicate_of"]
        primary_doi = it["dois"][0] if it["dois"] else ""
        if dup_of and dup_of in rel_to_wid:
            wid = rel_to_wid[dup_of]
        elif primary_doi and primary_doi in doi_to_wid:
            wid = doi_to_wid[primary_doi]
        elif it["version_role_hint"] in ("query_fixture", "unreadable_quarantined"):
            wid = ""
        else:
            wid = f"W{w_counter:02d}"
            w_counter += 1
            if primary_doi:
                doi_to_wid[primary_doi] = wid
        rel_to_wid[rel] = wid
        starter_views.append({
            "source_rel": rel,
            "work_id": wid,
            "doi": primary_doi,
            "version_role": it["version_role_hint"],
            "body_language": it["lang_hint"],
            "original_language": it["lang_hint"] if it["version_role_hint"] == "original_body" else "",
            "attribution": "",
            "is_duplicate_of": dup_of,
            "full_body_available": it["version_role_hint"] in ("original_body", "publisher_full_translation", "bilingual_edition"),
            "relevance_note": "",
        })

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Offline local multilingual corpus only; no live database coverage, no unseen-language retrieval, and no new external study is claimed beyond the provided works and views.",
        "executive_summary": "",
        "terminology_glossary": [
            {
                "term_id": "T1",
                "source_term": "",
                "source_language": "en",
                "target_equivalents": [{"language": "pt", "term": ""}],
                "translation_method": "controlled_glossary",
                "semantic_drift_risk": "low",
                "back_translation_check": "",
            }
        ],
        "multilingual_queries": [
            {
                "query_id": "Q1",
                "question_ref": "RQ1",
                "source_language": "en",
                "target_language": "pt",
                "query_expression": "",
                "glossary_terms_used": ["T1"],
                "matched_work_ids": [],
            }
        ],
        "corpus_views": starter_views,
        "canonical_works": [],
        "mistranslation_audit": [],
        "evidence_quotes": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Offline finite corpus only; no live coverage, unseen-language retrieval, or external new studies are claimed."],
        "change_log": ["Inventoried all multilingual corpus views, hashes, DOIs, and exact duplicate pairs."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "cross-lingual-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} files ({len(text_blobs)} readable, {len(exact_dup_pairs)} SHA-256 exact duplicates, {len(unreadable)} unreadable). Awaiting canonical work deduplication and cross-lingual alignment build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; cross-lingual retrieval bundle not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | readable={len(text_blobs)} | sha_dups={len(exact_dup_pairs)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_cross_lingual_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for cross-lingual literature retrieval outputs.

Usage:
  python3 verify_cross_lingual.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify cross-lingual view accounting, work deduplication, DOI/language/version/attribution preservation, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)

    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    with (od / "views-ledger.csv").open("r", encoding="utf-8", newline="") as fh:
        views = list(csv.DictReader(fh))
    with (od / "works-dedup.csv").open("r", encoding="utf-8", newline="") as fh:
        works = list(csv.DictReader(fh))

    errors = []
    if len(views) < int(ops.get("files_total", 0)):
        errors.append(f"Views ledger incomplete: {len(views)} < {ops.get('files_total')}")

    view_by_rel = {v["source_rel"]: v for v in views}
    for pair in ops.get("exact_duplicate_pairs") or []:
        dup_v = view_by_rel.get(pair["duplicate_rel"])
        pri_v = view_by_rel.get(pair["primary_rel"])
        if not dup_v or dup_v.get("version_role") != "exact_duplicate":
            errors.append(f"SHA-256 exact duplicate not flagged as exact_duplicate: {pair['duplicate_rel']}")
        elif pri_v and dup_v.get("work_id") != pri_v.get("work_id"):
            errors.append(f"Exact duplicate {pair['duplicate_rel']} not collapsed into primary work_id {pri_v.get('work_id')}")

    seen_wids = set()
    seen_dois = set()
    for w in works:
        wid = (w.get("work_id") or "").strip()
        if wid in seen_wids:
            errors.append(f"Duplicate canonical work_id in works-dedup.csv: {wid}")
        seen_wids.add(wid)
        doi = (w.get("doi") or "").strip().lower()
        if doi and doi.startswith("10."):
            if doi in seen_dois:
                errors.append(f"Same DOI double-counted across multiple canonical works: {doi}")
            seen_dois.add(doi)

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            p = in_dir / it["source_rel"]
            if not p.exists() or sha256_file(p) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_CROSS_LINGUAL | views={len(views)} | unique_works={len(works)} | exact_dups={len(ops.get('exact_duplicate_pairs') or [])} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_cross_lingual.py", script)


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

    # 1. Terminology glossary & controlled translation provenance
    glossary = list(spec.get("terminology_glossary") or [])
    gloss_issues = 0
    if not glossary:
        gloss_issues += 1
        warnings.append("[glossary] terminology_glossary[] is empty")
    for g in glossary:
        if not isinstance(g, dict):
            continue
        tid = g.get("term_id") or g.get("source_term") or "?"
        if not str(g.get("source_term") or "").strip():
            gloss_issues += 1
            warnings.append(f"[glossary:{tid}] missing source_term")
        eqs = g.get("target_equivalents") or []
        if not isinstance(eqs, list) or not eqs:
            gloss_issues += 1
            warnings.append(f"[glossary:{tid}] missing target_equivalents[]")
        tm = str(g.get("translation_method") or "").strip().lower()
        if tm not in VALID_TRANS_METHODS:
            gloss_issues += 1
            warnings.append(f"[glossary:{tid}] invalid translation_method {tm!r}")
        if not str(g.get("back_translation_check") or "").strip():
            gloss_issues += 1
            warnings.append(f"[glossary:{tid}] missing back_translation_check verification note")

    # 2. Bidirectional per-language queries
    queries = list(spec.get("multilingual_queries") or [])
    query_issues = 0
    if not queries:
        query_issues += 1
        warnings.append("[queries] multilingual_queries[] is empty")
    for q in queries:
        if not isinstance(q, dict):
            continue
        qid = q.get("query_id") or "?"
        if not str(q.get("source_language") or "").strip() or not str(q.get("target_language") or "").strip():
            query_issues += 1
            warnings.append(f"[queries:{qid}] missing source_language or target_language")
        if not str(q.get("query_expression") or "").strip():
            query_issues += 1
            warnings.append(f"[queries:{qid}] empty query_expression")

    # 3. 100% corpus view accounting + source/DOI/version/body_language/attribution preservation
    views = list(spec.get("corpus_views") or [])
    by_rel = {str(v.get("source_rel") or ""): v for v in views if isinstance(v, dict)}
    indexed_inv = list(m_index.get("inventory") or [])
    view_issues = 0
    boundary_issues = 0
    ledger_rows: list[dict[str, Any]] = []
    views_by_wid: dict[str, list[dict[str, Any]]] = {}

    for it in indexed_inv:
        rel = it["source_rel"]
        v = by_rel.get(rel)
        if v is None:
            view_issues += 1
            warnings.append(f"[views] file {rel!r} missing from corpus_views[]")
            ledger_rows.append({
                "source_rel": rel, "work_id": "", "doi": "", "version_role": "UNACCOUNTED",
                "body_language": "", "original_language": "", "attribution": "",
                "is_duplicate_of": it.get("sha256_duplicate_of", ""), "sha256": it["sha256"],
            })
            continue
        vrole = str(v.get("version_role") or "").strip().lower()
        blang = str(v.get("body_language") or "").strip().lower()
        olang = str(v.get("original_language") or "").strip().lower()
        doi = _normalize_doi(str(v.get("doi") or ""))
        attr = str(v.get("attribution") or "").strip()
        wid = str(v.get("work_id") or "").strip()
        dup_of = str(v.get("is_duplicate_of") or "").strip()

        if vrole not in VALID_VERSION_ROLES:
            view_issues += 1
            warnings.append(f"[views:{rel}] invalid version_role {vrole!r}")
        if not blang:
            view_issues += 1
            warnings.append(f"[views:{rel}] missing body_language")

        is_lit = vrole not in ("query_fixture", "unreadable_quarantined")
        if is_lit:
            if not wid:
                view_issues += 1
                warnings.append(f"[views:{rel}] literature view missing work_id")
            if not attr:
                view_issues += 1
                warnings.append(f"[views:{rel}] missing attribution provenance")
            if not olang:
                view_issues += 1
                warnings.append(f"[views:{rel}] missing original_language")
            if it.get("dois") and not doi:
                view_issues += 1
                warnings.append(f"[views:{rel}] DOI {it['dois'][0]!r} detected in source but omitted from view")

        # Abstract-only and translation-version boundaries
        if vrole == "english_abstract_only" and v.get("full_body_available") is True:
            boundary_issues += 1
            warnings.append(f"[boundary:{rel}] english_abstract_only view cannot set full_body_available=True")
        if it.get("version_role_hint") == "english_abstract_only" and vrole == "original_body":
            boundary_issues += 1
            warnings.append(f"[boundary:{rel}] abstract-only view mislabeled as original_body")
        if vrole == "exact_duplicate" and not dup_of:
            boundary_issues += 1
            warnings.append(f"[boundary:{rel}] exact_duplicate view missing is_duplicate_of pointer")

        if wid:
            views_by_wid.setdefault(wid, []).append({**v, "_norm_doi": doi, "_vrole": vrole})

        ledger_rows.append({
            "source_rel": rel,
            "work_id": wid,
            "doi": doi,
            "version_role": vrole,
            "body_language": blang,
            "original_language": olang,
            "attribution": attr,
            "is_duplicate_of": dup_of,
            "sha256": it["sha256"],
        })

    # 4. Canonical work-level deduplication & SHA-256 exact duplicate enforcement
    dedup_issues = 0
    for pair in m_index.get("exact_duplicate_pairs") or []:
        dup_rel = pair["duplicate_rel"]
        pri_rel = pair["primary_rel"]
        dv = by_rel.get(dup_rel)
        pv = by_rel.get(pri_rel)
        if not dv or str(dv.get("version_role") or "").strip().lower() != "exact_duplicate":
            dedup_issues += 1
            warnings.append(f"[dedup] byte-identical SHA-256 file {dup_rel!r} must have version_role='exact_duplicate'")
        elif pv and str(dv.get("work_id") or "").strip() != str(pv.get("work_id") or "").strip():
            dedup_issues += 1
            warnings.append(f"[dedup] exact duplicate {dup_rel!r} has different work_id from {pri_rel!r} (double-counted!)")

    works = list(spec.get("canonical_works") or [])
    works_rows: list[dict[str, Any]] = []
    seen_wids: set[str] = set()
    seen_work_dois: dict[str, str] = {}
    if not works and any(r["version_role"] not in ("query_fixture", "unreadable_quarantined") for r in ledger_rows):
        dedup_issues += 1
        warnings.append("[dedup] canonical_works[] is empty despite readable literature views")

    for w in works:
        if not isinstance(w, dict):
            continue
        wid = str(w.get("work_id") or "").strip()
        wdoi = _normalize_doi(str(w.get("doi") or ""))
        if not wid:
            dedup_issues += 1
            warnings.append("[dedup] canonical_work missing work_id")
            continue
        if wid in seen_wids:
            dedup_issues += 1
            warnings.append(f"[dedup] duplicate work_id {wid!r} in canonical_works[]")
        seen_wids.add(wid)
        if wdoi and wdoi.startswith("10."):
            if wdoi in seen_work_dois:
                dedup_issues += 1
                warnings.append(f"[dedup] DOI {wdoi!r} double-counted in {seen_work_dois[wdoi]!r} and {wid!r}")
            else:
                seen_work_dois[wdoi] = wid

        w_views = views_by_wid.get(wid, [])
        non_dup_views = [x for x in w_views if x["_vrole"] != "exact_duplicate"]
        dup_views = [x for x in w_views if x["_vrole"] == "exact_duplicate"]
        if not non_dup_views:
            dedup_issues += 1
            warnings.append(f"[dedup:{wid}] canonical work has no non-duplicate view (exact duplicate promoted to standalone work!)")
        if non_dup_views and all(x["_vrole"] == "english_abstract_only" for x in non_dup_views) and w.get("full_text_verified") is True:
            boundary_issues += 1
            warnings.append(f"[boundary:{wid}] work only has english_abstract_only view(s) but sets full_text_verified=True")
        if not str(w.get("attribution") or "").strip():
            dedup_issues += 1
            warnings.append(f"[dedup:{wid}] canonical work missing attribution")

        works_rows.append({
            "work_id": wid,
            "canonical_title": str(w.get("canonical_title") or ""),
            "doi": wdoi,
            "original_language": str(w.get("original_language") or ""),
            "total_views": len(w_views),
            "non_duplicate_views": len(non_dup_views),
            "exact_duplicates_collapsed": len(dup_views),
            "available_version_roles": ";".join(sorted({x["_vrole"] for x in w_views})),
            "attribution": str(w.get("attribution") or ""),
        })

    # Verify every literature work_id in corpus_views is accounted for in canonical_works
    for wid, vlist in views_by_wid.items():
        if wid not in seen_wids and any(x["_vrole"] not in ("query_fixture", "unreadable_quarantined") for x in vlist):
            dedup_issues += 1
            warnings.append(f"[dedup] work_id {wid!r} present in corpus_views[] but missing from canonical_works[]")

    # 6. Mistranslation & false-positive audit
    audits = list(spec.get("mistranslation_audit") or [])
    audit_issues = 0
    for a in audits:
        if not isinstance(a, dict):
            continue
        dec = str(a.get("decision") or "").strip().lower()
        if dec not in VALID_AUDIT_DECISIONS:
            audit_issues += 1
            warnings.append(f"[audit:{a.get('audit_id')}] invalid decision {dec!r}")
        if not str(a.get("rationale") or "").strip():
            audit_issues += 1
            warnings.append(f"[audit:{a.get('audit_id')}] missing rationale")

    # 7. 5-level lossless quote grounding
    source_texts = _load_source_texts(input_dir, indexed_inv)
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

    # 8. Clause-level negation-aware overclaim guard
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated cross-lingual overclaim(s): {overclaims[:5]}")

    # 9. Unreadable quarantine honesty
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["controlled_glossary_and_back_translation"] = "PASS" if gloss_issues == 0 else "WARN"
    checks["bidirectional_multilingual_queries"] = "PASS" if query_issues == 0 else "WARN"
    checks["view_accounting_doi_lang_attribution"] = "PASS" if view_issues == 0 else "WARN"
    checks["work_level_dedup_and_exact_duplicates"] = "PASS" if dedup_issues == 0 else "WARN"
    checks["abstract_only_and_translation_boundaries"] = "PASS" if boundary_issues == 0 else "WARN"
    checks["mistranslation_and_fp_audit"] = "PASS" if audit_issues == 0 else "WARN"
    checks["evidence_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_live_unseen_newstudy_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit pure-backend deliverables
    vbuf = io.StringIO()
    vw = csv.DictWriter(
        vbuf,
        fieldnames=["source_rel", "work_id", "doi", "version_role", "body_language", "original_language", "attribution", "is_duplicate_of", "sha256"],
    )
    vw.writeheader()
    vw.writerows(ledger_rows)
    write_text_lf(output_dir / "views-ledger.csv", vbuf.getvalue())

    wbuf = io.StringIO()
    ww = csv.DictWriter(
        wbuf,
        fieldnames=["work_id", "canonical_title", "doi", "original_language", "total_views", "non_duplicate_views", "exact_duplicates_collapsed", "available_version_roles", "attribution"],
    )
    ww.writeheader()
    ww.writerows(works_rows)
    write_text_lf(output_dir / "works-dedup.csv", wbuf.getvalue())

    write_json_lf(output_dir / "glossary-and-queries.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "terminology_glossary": glossary,
        "multilingual_queries": queries,
        "mistranslation_audit": audits,
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "files_total": len(indexed_inv),
        "unique_works_count": len(works_rows),
        "exact_duplicate_pairs": list(m_index.get("exact_duplicate_pairs") or []),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_cross_lingual_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Aligned {len(indexed_inv)} multilingual corpus views into {len(works_rows)} deduplicated canonical work(s) "
        f"across {len(glossary)} controlled glossary term(s) and {len(queries)} bidirectional query/queries; "
        "no live coverage, unseen-language retrieval, or new external study is claimed."
    )).strip()

    rep = [
        f"# Cross-Lingual Literature Retrieval Report — `{cid}`",
        "",
        f"- **Corpus Views**: `{len(indexed_inv)}` | **Deduplicated Canonical Works**: `{len(works_rows)}` | **Glossary Terms**: `{len(glossary)}` | **Queries**: `{len(queries)}` | **Grounded Quotes**: `{grounded_count}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Deduplicated Canonical Works Summary",
        "",
        "| Work ID | DOI | Orig Lang | Views | Exact Dups Collapsed | Available Version Roles | Attribution |",
        "|---|---|---|---:|---:|---|---|",
    ]
    for wr in works_rows:
        rep.append(
            f"| `{wr['work_id']}` | `{wr['doi'] or 'n/a'}` | `{wr['original_language']}` | {wr['total_views']} | {wr['exact_duplicates_collapsed']} | `{wr['available_version_roles']}` | {wr['attribution']} |"
        )
    rep.append("")
    if answer_md.strip():
        rep.extend(["## 3. Detailed Cross-Lingual Alignment & Evidence Notes", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "cross-lingual-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "cross-lingual-report.md",
        "views-ledger.csv",
        "works-dedup.csv",
        "glossary-and-queries.json",
        "operations-log.json",
        "verify_cross_lingual.py",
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
        "terminology_glossary": glossary,
        "multilingual_queries": queries,
        "corpus_views": views,
        "canonical_works": works,
        "mistranslation_audit": audits,
        "evidence_quotes": ev_quotes,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "views_audited": len(indexed_inv),
            "unique_works_deduplicated": len(works_rows),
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
        "views_audited": len(indexed_inv),
        "unique_works_deduplicated": len(works_rows),
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | views={len(indexed_inv)} | unique_works={len(works_rows)} | grounded={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Cross-Lingual Literature Retrieval, Terminology Alignment & Work-View Deduplication Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory multilingual corpus views, detect exact duplicates/DOIs/languages, dump 32 KB digest and starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Enforce work-level dedup, DOI/version/language/attribution preservation, glossary/back-translation checks, and quote grounding.")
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
