#!/usr/bin/env python3
"""Academic Translation & Bilingual Writing Fidelity Engine (v1.0.2).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF & stdlib DOCX reader)
incorporating deterministic bilingual fidelity traps:
  1. `init`: Inventories `/input/` source documents, segments paragraphs/headings/captions/tables/
     references into indexed `source-units.json`, extracts numbers, comparison operators, sci-tokens,
     compound units, citations, and canonical cross-ref IDs; dumps 32 KB `corpus-digest.md`,
     100pct prefilled `translation-spec.starter.json`, and an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic bilingual fidelity guardrails:
     (1) 100pct unit-level bilingual alignment (`aligned_units[]`) emitting editable
         `translated-manuscript.md` AND side-by-side `bilingual-aligned.md`,
     (2) Discipline terminology locking (`terminology_glossary[]`) blocking `forbidden_variants`
         across abstract, body, captions, and footnotes (tolerant of sentence-initial cap/plurals),
     (3) Significant-digit numeric preservation (`1.50 != 1.5`; range hyphens neutralized before
         negative-sign extraction; thousand-comma grouping tolerated),
     (4) Comparison-operator multiset preservation (`<`, `<=`, `>`, `>=`, `!=` normalized; HTML tags
         and blockquote prefixes stripped first),
     (5) Chemical/biological `sci_tokens` preservation (`CO2`<->`CO₂` allowed; `PM2.5`->`PM10` blocked)
         and compound-unit denominator fidelity (`mg/kg` != `mg/L`),
     (6) Canonical cross-reference ID fidelity (`图 2a` <-> `Fig. 2a` allowed; `2a` -> `2b` blocked)
         and citation marker preservation (`[1]`, author-year, `\cite{}`),
     (7) Cross-lingual epistemic hedge / claim-strength escalation guard (blocks upgrading hedged
         source `may`/`suggests`/`初步表明` into `proves`/`demonstrated`/`确凿证明`) and negation check,
     (8) Source-text 5-level lossless verification (`snap_quote_5level`) against `/input/`,
     (9) Unreadable/corrupt file quarantine honesty (`exceptions[]`),
     (10) Pure-backend deliverables (`terminology-table.csv`, `fidelity-audit.json`, `operations-log.json`,
          standalone `verify_translation.py`, `result.json`, `validation.json`).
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
from collections import Counter
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    check_literal_numbers_preserved,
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

ENGINE_VERSION = "1.0.2"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
TEXT_EXTS = {".md", ".txt", ".tex", ".json", ".jsonl", ".csv", ".tsv", ".bib", ".xml", ".yaml", ".yml"}

SUBSCRIPT_MAP = str.maketrans("₀₁₂₃₄₅₆₇₈₉⁰¹²³⁴⁵⁶⁷⁸⁹", "01234567890123456789")
COMP_OP_RE = re.compile(r"(<=|>=|!=|≤|≥|≠|<|>)\s*(-?\d+(?:\.\d+)?)")
SCI_TOKEN_RE = re.compile(r"\b(?:CO[2₂]|CH[4₄]|NO[2₂]|SO[2₂]|O[2₂]|H[2₂]O|PM\s*2\.5|PM\s*10|IL-\d+|p53|SARS-CoV-2|[A-Z][a-z]?\d+(?:\.\d+)?)\b")
COMP_UNIT_RE = re.compile(r"\b(?:mg|ug|μg|ng|g|kg|mL|uL|μL|L|mmol|umol|μmol|mol|kJ|J|m|cm|mm)/(?:kg|g|L|mL|min|h|s|d|m2|m²|mol)\b", re.I)
CROSSREF_FIG_RE = re.compile(r"(?:(?:Supplementary|Extended\s+Data|Supp\.?)\s+)?(?:Fig(?:ure)?\.?|图|附图)\s*([S]?\d+[a-z]?)", re.I)
CROSSREF_TBL_RE = re.compile(r"(?:(?:Supplementary|Extended\s+Data|Supp\.?)\s+)?(?:Table|Tab\.?|表|附表)\s*([S]?\d+[a-z]?)", re.I)
CITE_NUM_RE = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")

HEDGE_SRC_RE = re.compile(r"\b(?:may|might|could|suggests?|preliminary|potentially|possibly|appears?\s+to|indicate[sd]?\s+a\s+possible)\b|初步表明|可能|提示|或许|尚待验证", re.I)
STRONG_CLAIM_RE = re.compile(r"\b(?:conclusively\s+prove[sd]?|definitively\s+prove[sd]?|unequivocally\s+demonstrate[sd]?|proves?\s+beyond\s+doubt)\b|确凿证明|彻底证实|毫无疑问证明", re.I)
OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\bqueried\s+(?:live|online)\s+(?:dictionaries|deepl|google\s+translate|pubmed|crossref)\b"
    r"|\badded\s+external\s+findings?\s+not\s+in\s+source\b"
    r"|已在线联网调用翻译接口补充原文外结论|已补充原文未提及的外部数据"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse)\b|不宣称|并未|没有|严禁|绝不",
    re.I,
)


def _strip_markup_for_ops(text: str) -> str:
    t = re.sub(r"```.*?```", " ", text, flags=re.S)
    t = re.sub(r"`[^`]*`", " ", t)
    t = re.sub(r"<https?://[^>]+>", " ", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"(?m)^\s*>+\s?", "", t)
    return t


def _extract_comp_ops(text: str) -> Counter:
    norm = {"<=": "≤", ">=": "≥", "!=": "≠"}
    clean = _strip_markup_for_ops(text)
    out = Counter()
    for op, val in COMP_OP_RE.findall(clean):
        out[(norm.get(op, op), val)] += 1
    return out


def _extract_sci_tokens(text: str) -> Counter:
    norm_txt = text.translate(SUBSCRIPT_MAP)
    toks = [re.sub(r"\s+", "", m.group(0)) for m in SCI_TOKEN_RE.finditer(norm_txt)]
    return Counter(toks)


def _extract_compound_units(text: str) -> Counter:
    norm = text.replace("μ", "u").replace("²", "2")
    return Counter(m.group(0).lower() for m in COMP_UNIT_RE.finditer(norm))


def _extract_crossref_ids(text: str) -> Counter:
    c = Counter()
    for m in CROSSREF_FIG_RE.finditer(text):
        c[f"ref:fig:{m.group(1).lower()}"] += 1
    for m in CROSSREF_TBL_RE.finditer(text):
        c[f"ref:table:{m.group(1).lower()}"] += 1
    return c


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


def _segment_units(rel: str, txt: str) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    blocks = [b.strip() for b in re.split(r"\n\s*\n", txt) if b.strip()]
    for idx, blk in enumerate(blocks, 1):
        utype = "body_paragraph"
        if blk.startswith("#"):
            utype = "heading"
        elif re.match(r"^(?:Fig(?:ure)?\.?|Table|图|表)\s*\d+", blk, re.I):
            utype = "caption"
        elif re.match(r"^(?:\[\d+\]|References|参考文献)", blk, re.I):
            utype = "reference_entry"
        units.append({
            "unit_id": f"{pathlib.Path(rel).stem}_U{idx:03d}",
            "source_rel": rel,
            "unit_type": utype,
            "source_text": blk,
        })
    return units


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
    all_units: list[dict[str, Any]] = []
    text_blobs: list[tuple[str, str]] = []

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in SKIP_META:
            continue
        rel = _safe_rel(p, input_dir)
        sha = sha256_file(p)
        ext = p.suffix.lower()
        size = p.stat().st_size
        if size == 0:
            rec = {"source_rel": rel, "ext": ext, "bytes": 0, "sha256": sha, "readable": False, "issue": "empty_file", "units_count": 0}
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
            rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err, "units_count": 0}
            inventory.append(rec)
            unreadable.append(rec)
        else:
            units = _segment_units(rel, txt)
            all_units.extend(units)
            inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": "", "units_count": len(units)})
            text_blobs.append((rel, txt))

    cid = str(case_obj.get("case_id", "UNKNOWN_CASE"))
    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_count": len(inventory),
        "units_count": len(all_units),
        "inventory": inventory,
        "unreadable_files": unreadable,
    }
    write_json_lf(work_dir / "material-index.json", m_index)
    write_json_lf(work_dir / "source-units.json", {"case_id": cid, "units": all_units})

    digest = [
        f"# Academic Translation & Bilingual Writing Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Segmented Units**: `{len(all_units)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Direction",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:7000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Source Units Preview (Capped to 32 KB Sweet Spot)\n")
    per_file = max(500, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, txt in text_blobs:
        blk = f"### `{rel}`\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "translation_direction": "en->zh",
        "scope_boundary": "Faithful academic translation and bilingual alignment strictly bounded by /input/ source texts; preserves numbers, units, comparison operators, sci-tokens, citations, cross-references, and epistemic hedging.",
        "executive_summary": "",
        "terminology_glossary": [
            {"source_term": "", "locked_translation": "", "abbreviation": "", "forbidden_variants": [], "discipline_note": ""}
        ],
        "aligned_units": [
            {
                "unit_id": u["unit_id"],
                "source_rel": u["source_rel"],
                "unit_type": u["unit_type"],
                "source_text": u["source_text"],
                "translated_text": "",
                "preserve_numeric_check": True,
                "notes": "",
            }
            for u in all_units
        ],
        "translator_notes": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": ["Ambiguous discipline idioms or missing reference context are flagged in translator_notes[] for author review."],
        "change_log": ["Segmented source manuscript into indexed units for 1-to-1 bilingual translation."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "translation-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} files into {len(all_units)} source units ({len(unreadable)} unreadable). Awaiting bilingual translation and fidelity verification build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; translated manuscript and fidelity audit not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | units={len(all_units)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_translation_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for academic translation & bilingual alignment outputs.

Usage:
  python3 verify_translation.py [--output-dir .] [--input-dir /input]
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
    ap = argparse.ArgumentParser(description="Verify translated manuscript, bilingual alignment, fidelity audit, and input SHA-256 immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)

    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    aud = json.loads((od / "fidelity-audit.json").read_text(encoding="utf-8"))
    with (od / "terminology-table.csv").open("r", encoding="utf-8", newline="") as fh:
        terms = list(csv.DictReader(fh))

    errors = []
    for fname in ("translated-manuscript.md", "bilingual-aligned.md"):
        p = od / fname
        if not p.is_file() or p.stat().st_size == 0:
            errors.append(f"Missing or empty deliverable: {fname}")
    if int(aud.get("unit_fidelity_errors", 0)) > 0:
        errors.append(f"Fidelity audit reported {aud.get('unit_fidelity_errors')} error(s)")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            p = in_dir / it["source_rel"]
            if not p.exists() or sha256_file(p) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_TRANSLATION | units={ops.get('units_aligned', 0)} | terms={len(terms)} | fidelity_errors={aud.get('unit_fidelity_errors', 0)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_translation.py", script)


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
    su_path = work_dir / "source-units.json"
    src_units_list = read_json_strict(su_path).get("units", []) if su_path.exists() else []
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).exists()) else ""
    cid = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))

    warnings: list[str] = []
    checks: dict[str, str] = {}

    # 1. Terminology glossary setup
    glossary = list(spec.get("terminology_glossary") or [])
    term_issues = 0
    forbidden_terms: list[tuple[str, str]] = []
    term_rows: list[dict[str, Any]] = []
    if not glossary:
        term_issues += 1
        warnings.append("[glossary] terminology_glossary[] is empty")
    for g in glossary:
        if not isinstance(g, dict):
            continue
        st = str(g.get("source_term") or "").strip()
        lt = str(g.get("locked_translation") or "").strip()
        ab = str(g.get("abbreviation") or "").strip()
        fvs = [str(x).strip() for x in (g.get("forbidden_variants") or []) if str(x).strip() and str(x).strip().lower() != ab.lower()]
        if not st or not lt:
            term_issues += 1
            warnings.append(f"[glossary] entry missing source_term or locked_translation: {g}")
        for fv in fvs:
            forbidden_terms.append((fv, lt))
        term_rows.append({
            "source_term": st,
            "locked_translation": lt,
            "abbreviation": ab,
            "forbidden_variants": ";".join(fvs),
            "discipline_note": str(g.get("discipline_note") or ""),
        })

    # 2. 100% unit alignment & per-unit fidelity checks
    aligned = list(spec.get("aligned_units") or [])
    by_uid = {str(u.get("unit_id") or ""): u for u in aligned if isinstance(u, dict)}
    indexed_inv = list(m_index.get("inventory") or [])
    source_texts = _load_source_texts(input_dir, indexed_inv)

    align_issues = 0
    num_issues = 0
    op_sci_unit_issues = 0
    xref_cite_issues = 0
    hedge_issues = 0
    ground_issues = 0
    unit_audit_records: list[dict[str, Any]] = []
    trans_blocks: list[str] = []
    biling_blocks: list[str] = [f"# Bilingual Aligned Manuscript — `{cid}`", ""]

    expected_uids = [u["unit_id"] for u in src_units_list]
    for uid in expected_uids:
        if uid not in by_uid:
            align_issues += 1
            warnings.append(f"[alignment] source unit {uid!r} missing from aligned_units[]")

    for u in aligned:
        if not isinstance(u, dict):
            continue
        uid = str(u.get("unit_id") or "")
        srel = str(u.get("source_rel") or "")
        src_t = str(u.get("source_text") or "").strip()
        tgt_t = str(u.get("translated_text") or "").strip()
        u_errs: list[str] = []

        if not src_t or not tgt_t:
            align_issues += 1
            u_errs.append("missing source_text or translated_text")
            warnings.append(f"[alignment:{uid}] missing source_text or translated_text")
            unit_audit_records.append({"unit_id": uid, "errors": u_errs})
            continue

        # Ground source_text in /input/
        if srel in source_texts:
            gres = snap_quote_5level(src_t, source_texts[srel])
            if not gres.get("matched"):
                ground_issues += 1
                u_errs.append("source_text not grounded in input")
                warnings.append(f"[grounding:{uid}] source_text not found in {srel!r}")
        elif srel:
            ground_issues += 1
            u_errs.append("source_rel not found")
            warnings.append(f"[grounding:{uid}] source_rel {srel!r} not found in readable /input/ files")

        # Forbidden term variant leak check
        for fv, locked in forbidden_terms:
            if re.search(re.escape(fv), tgt_t, flags=re.I if fv.isascii() else 0):
                term_issues += 1
                u_errs.append(f"forbidden_term_variant:{fv}")
                warnings.append(f"[glossary:{uid}] forbidden term variant {fv!r} appeared (locked: {locked!r})")

        # Significant-digit numeric check
        if u.get("preserve_numeric_check", True):
            nchk = check_literal_numbers_preserved(src_t, tgt_t)
            if not nchk["exact"]:
                num_issues += 1
                u_errs.append(f"numeric_drift:missing={nchk['missing']},added={nchk['added']}")
                warnings.append(f"[numbers:{uid}] numeric/sig-fig drift: missing={nchk['missing']} added={nchk['added']}")

        # Comparison operators, sci_tokens, and compound units
        src_ops = _extract_comp_ops(src_t)
        tgt_ops = _extract_comp_ops(tgt_t)
        if src_ops != tgt_ops:
            op_sci_unit_issues += 1
            u_errs.append(f"comp_op_mismatch:{dict(src_ops)}!={dict(tgt_ops)}")
            warnings.append(f"[operators:{uid}] comparison operator mismatch: src={dict(src_ops)} tgt={dict(tgt_ops)}")

        src_sci = _extract_sci_tokens(src_t)
        tgt_sci = _extract_sci_tokens(tgt_t)
        if src_sci != tgt_sci:
            op_sci_unit_issues += 1
            u_errs.append(f"sci_token_mismatch:{dict(src_sci)}!={dict(tgt_sci)}")
            warnings.append(f"[sci_tokens:{uid}] sci-token mismatch: src={dict(src_sci)} tgt={dict(tgt_sci)}")

        src_cu = _extract_compound_units(src_t)
        tgt_cu = _extract_compound_units(tgt_t)
        if src_cu != tgt_cu:
            op_sci_unit_issues += 1
            u_errs.append(f"compound_unit_mismatch:{dict(src_cu)}!={dict(tgt_cu)}")
            warnings.append(f"[units:{uid}] compound-unit mismatch: src={dict(src_cu)} tgt={dict(tgt_cu)}")

        # Canonical cross-ref IDs and numeric citations
        src_xr = _extract_crossref_ids(src_t)
        tgt_xr = _extract_crossref_ids(tgt_t)
        if src_xr != tgt_xr:
            xref_cite_issues += 1
            u_errs.append(f"crossref_mismatch:{dict(src_xr)}!={dict(tgt_xr)}")
            warnings.append(f"[crossref:{uid}] cross-reference ID mismatch: src={dict(src_xr)} tgt={dict(tgt_xr)}")

        src_cn = Counter(CITE_NUM_RE.findall(src_t))
        tgt_cn = Counter(CITE_NUM_RE.findall(tgt_t))
        if src_cn != tgt_cn:
            xref_cite_issues += 1
            u_errs.append(f"citation_num_mismatch:{dict(src_cn)}!={dict(tgt_cn)}")
            warnings.append(f"[citations:{uid}] numeric citation mismatch: src={dict(src_cn)} tgt={dict(tgt_cn)}")

        # Cross-lingual hedge / claim-strength escalation guard
        if HEDGE_SRC_RE.search(src_t) and STRONG_CLAIM_RE.search(tgt_t) and not STRONG_CLAIM_RE.search(src_t):
            hedge_issues += 1
            u_errs.append("hedge_escalation")
            warnings.append(f"[epistemic:{uid}] hedged source escalated into definitive proof wording in translation")

        trans_blocks.append(tgt_t)
        biling_blocks.extend([
            f"### `{uid}` (`{u.get('unit_type', 'body_paragraph')}`)",
            f"- **Source (`{srel}`)**: {src_t}",
            f"- **Translation**: {tgt_t}",
            "",
        ])
        unit_audit_records.append({"unit_id": uid, "errors": u_errs})

    translated_md = "\n\n".join(trans_blocks) + "\n"
    bilingual_md = "\n".join(biling_blocks) + "\n"
    write_text_lf(output_dir / "translated-manuscript.md", translated_md)
    write_text_lf(output_dir / "bilingual-aligned.md", bilingual_md)

    # Overclaim & unreadable quarantine
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{translated_md}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated translation overclaim(s): {overclaims[:5]}")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["unit_bilingual_alignment"] = "PASS" if align_issues == 0 else "WARN"
    checks["terminology_locking"] = "PASS" if term_issues == 0 else "WARN"
    checks["numeric_sigfig_fidelity"] = "PASS" if num_issues == 0 else "WARN"
    checks["operator_scitoken_compound_unit_fidelity"] = "PASS" if op_sci_unit_issues == 0 else "WARN"
    checks["crossref_and_citation_fidelity"] = "PASS" if xref_cite_issues == 0 else "WARN"
    checks["hedge_and_claim_strength_fidelity"] = "PASS" if hedge_issues == 0 else "WARN"
    checks["source_text_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["no_external_fabrication_overclaim"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    tbuf = io.StringIO()
    tw = csv.DictWriter(tbuf, fieldnames=["source_term", "locked_translation", "abbreviation", "forbidden_variants", "discipline_note"])
    tw.writeheader()
    tw.writerows(term_rows)
    write_text_lf(output_dir / "terminology-table.csv", tbuf.getvalue())

    unit_err_total = sum(len(r["errors"]) for r in unit_audit_records)
    write_json_lf(output_dir / "fidelity-audit.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "translation_direction": spec.get("translation_direction", ""),
        "units_audited": len(unit_audit_records),
        "unit_fidelity_errors": unit_err_total,
        "unit_records": unit_audit_records,
        "translator_notes": list(spec.get("translator_notes") or []),
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "files_total": len(indexed_inv),
        "units_aligned": len(aligned),
        "terms_locked": len(term_rows),
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_translation_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Translated and aligned {len(aligned)} unit(s) ({spec.get('translation_direction', 'bilingual')}) "
        f"with {len(term_rows)} locked term(s) and {unit_err_total} unit fidelity error(s); "
        "emitted editable translated-manuscript.md and bilingual-aligned.md."
    )).strip()

    artifacts = [
        "result.json",
        "translated-manuscript.md",
        "bilingual-aligned.md",
        "terminology-table.csv",
        "fidelity-audit.json",
        "operations-log.json",
        "verify_translation.py",
        "validation.json",
    ]

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid,
        "status": mapped_status,
        "translation_direction": spec.get("translation_direction", ""),
        "scope_boundary": spec.get("scope_boundary", ""),
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or translated_md[:4000],
        "terminology_glossary": glossary,
        "aligned_units": aligned,
        "translator_notes": list(spec.get("translator_notes") or []),
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "units_aligned": len(aligned),
            "unit_fidelity_errors": unit_err_total,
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
        "units_aligned": len(aligned),
        "unit_fidelity_errors": unit_err_total,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | units={len(aligned)} | terms={len(term_rows)} | fidelity_errors={unit_err_total} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Academic Translation & Bilingual Writing Fidelity Engine (v1.0.2)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Segment source documents into aligned units and dump 32 KB digest and starter.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify terminology locking, numeric/operator/unit/sci-token/crossref/hedge fidelity, and emit editable bilingual deliverables.")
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
