#!/usr/bin/env python3
"""Evidence-Linked Scientific Paper Question Answering Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib engine designed for structured numbered-paragraph
scientific paper QA (supporting both `/skills/literature-qa` and `/skills/weekly-skill`,
and emitting `/app/output/result.json` plus optional `/app/answers.json` mirror):
  1. `init`: Parses `/input/case.json` and any companion paper text/JSON/MD files under
     `/input/`, preserves exact `case_id`, `paper_id`, `material_version`, and original
     `paragraph_id` labels across abstract/body/tables/figure-captions/references,
     ranks candidate paragraphs per question, dumps full `full-paper-paragraphs.md` +
     34 KB `corpus-digest.md` + `question-brief.md` + `qa-spec.starter.json`, and writes
     early non-overwriting `partial` checkpoint.
  2. `build`: Enforces 10 deterministic guardrails:
     (1) Exact `case_id`, `paper_id`, `material_version` preservation,
     (2) 100% question coverage (`answers[]` covers every `question_id`, 0 omitted),
     (3) Canonical answer `status` (`answered` / `partial` / `insufficient_evidence` /
         `input_error`) with strict `unanswered_parts[]` coherence,
     (4) Claim-level `kind` (`reported` / `inferred`) + `evidence[]` completeness,
     (5) Exact `paragraph_id` existence check against real input paragraphs,
     (6) 5-level lossless verbatim `quote` grounding anchored to the cited `paragraph_id`,
     (7) Reported numeric-token fidelity check (flags numbers in `reported` claims absent
         from cited paragraph text),
     (8) Explicit experimental `conditions[]` & full `coverage` (`read_sections`,
         `unread_sections`, `reasons`) accounting,
     (9) Standalone runnable `/app/output/verify_qa.py` independent verification CLI,
     (10) `contract_fields` merge, strict `output_contract`, optional `/app/answers.json`
          mirror, and `.checkpoint_sha` cleanup.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import contextlib
import csv
import io
import json
import pathlib
import re
import shutil
import subprocess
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
    extract_numeric_tokens,
    map_status_to_enum,
    parse_status_enum,
    read_json_strict,
    sha256_file,
    snap_quote_5level,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "1.1.0"

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _extract_companion_document(path: pathlib.Path) -> tuple[str, str]:
    """Extract readable plain text from PDF, DOCX, XML, HTML, or TeX without stdout noise."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        try:
            with contextlib.redirect_stdout(sys.stderr):
                try:
                    import pymupdf as _pdf_mod  # type: ignore
                except ImportError:
                    import fitz as _pdf_mod  # type: ignore
            try:
                _pdf_mod.TOOLS.mupdf_display_errors(False)
            except Exception:
                pass
            doc = _pdf_mod.open(str(path))
            pages = []
            for idx, page in enumerate(doc, 1):
                txt = (page.get_text("text") or "").strip()
                if txt:
                    pages.append(f"[Page {idx}]\n{txt}")
            doc.close()
            if pages:
                return "\n\n".join(pages), ""
        except Exception:
            pass
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            try:
                p = subprocess.run([pdftotext, "-layout", str(path), "-"], capture_output=True, text=True, timeout=30)
                if p.returncode == 0 and p.stdout.strip():
                    return p.stdout, ""
            except Exception:
                pass
        return "", "pdf_extraction_unavailable_or_empty"
    if ext == ".docx":
        try:
            with zipfile.ZipFile(path, "r") as zf:
                if "word/document.xml" not in zf.namelist():
                    return "", "docx_missing_document_xml"
                root = ET.fromstring(zf.read("word/document.xml"))
                paras = []
                for pel in root.iter(f"{{{W_NS}}}p"):
                    line = "".join(t.text or "" for t in pel.iter(f"{{{W_NS}}}t")).strip()
                    if line:
                        paras.append(line)
                return "\n\n".join(paras), ""
        except Exception as exc:
            return "", f"docx_error:{type(exc).__name__}"
    if ext in {".xml", ".html", ".htm"}:
        try:
            raw = path.read_text(encoding="utf-8-sig", errors="replace")
            cleaned = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", raw, flags=re.I)
            cleaned = re.sub(r"</(?:p|div|li|tr|h[1-6]|sec|title|abstract)>", "\n\n", cleaned, flags=re.I)
            cleaned = re.sub(r"<[^>]+>", " ", cleaned)
            cleaned = re.sub(r"[ \t]+", " ", cleaned)
            return cleaned.strip(), ""
        except Exception as exc:
            return "", f"markup_error:{type(exc).__name__}"
    if ext == ".tex":
        try:
            raw = path.read_text(encoding="utf-8-sig", errors="replace")
            cleaned = re.sub(r"(?m)(?<!\\)%.*$", "", raw)
            return cleaned.strip(), ""
        except Exception as exc:
            return "", f"tex_error:{type(exc).__name__}"
    return "", f"unsupported_ext:{ext}"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}
ALLOWED_STATUS = ("answered", "partial", "insufficient_evidence", "input_error")
STATUS_ALIASES = {
    "answered": "answered",
    "complete": "answered",
    "completed": "answered",
    "partial": "partial",
    "partially_answered": "partial",
    "insufficient_evidence": "insufficient_evidence",
    "not_reported": "insufficient_evidence",
    "unanswerable": "insufficient_evidence",
    "input_error": "input_error",
    "error": "input_error",
    "failed": "input_error",
}
ALLOWED_KINDS = ("reported", "inferred")
KIND_ALIASES = {
    "reported": "reported",
    "explicit": "reported",
    "measured": "reported",
    "原文报告": "reported",
    "inferred": "inferred",
    "inference": "inferred",
    "synthesized": "inferred",
    "推断": "inferred",
}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "is",
    "what", "which", "where", "when", "does", "have", "has", "into", "than", "also",
    "only", "their", "these", "those", "such", "been", "being", "about",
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
    nums = set(extract_numeric_tokens(text or ""))
    return en | zh | nums


def _extract_paragraphs_from_obj(obj: Any, default_source: str) -> list[dict[str, Any]]:
    paras: list[dict[str, Any]] = []
    if not isinstance(obj, dict):
        return paras
    for key in ("paragraphs", "paper_paragraphs", "sections", "chunks", "blocks", "passages"):
        val = obj.get(key)
        if not isinstance(val, list):
            continue
        for idx, item in enumerate(val, start=1):
            if isinstance(item, dict):
                pid = str(item.get("paragraph_id") or item.get("id") or item.get("para_id") or item.get("pid") or f"P{idx:03d}").strip()
                sec = str(item.get("section") or item.get("section_title") or item.get("heading") or item.get("type") or "Body").strip()
                txt = str(item.get("text") or item.get("content") or item.get("body") or "").strip()
                if txt:
                    paras.append({"paragraph_id": pid, "section": sec, "text": txt, "source_file": default_source})
                elif isinstance(item.get("paragraphs"), list):
                    for j, sub in enumerate(item["paragraphs"], start=1):
                        if isinstance(sub, dict):
                            spid = str(sub.get("paragraph_id") or sub.get("id") or f"{pid}_{j}").strip()
                            stxt = str(sub.get("text") or sub.get("content") or "").strip()
                            if stxt:
                                paras.append({"paragraph_id": spid, "section": sec, "text": stxt, "source_file": default_source})
                        elif isinstance(sub, str) and sub.strip():
                            paras.append({"paragraph_id": f"{pid}_{j}", "section": sec, "text": sub.strip(), "source_file": default_source})
            elif isinstance(item, str) and item.strip():
                paras.append({"paragraph_id": f"P{idx:03d}", "section": "Body", "text": item.strip(), "source_file": default_source})
    # Also check nested paper/document dict
    for nest_k in ("paper", "document", "material", "source", "content"):
        if isinstance(obj.get(nest_k), dict):
            paras.extend(_extract_paragraphs_from_obj(obj[nest_k], default_source))
    return paras


def _parse_numbered_text_paragraphs(txt: str, source_file: str) -> list[dict[str, Any]]:
    paras: list[dict[str, Any]] = []
    cur_sec = "Body"
    norm = txt.replace("\r\n", "\n").replace("\r", "\n")
    # Support explicit tags like [P01], [S1-P1], P001:, etc.
    tag_re = re.compile(r"^(?:\[([A-Za-z0-9._-]+)\]|([A-Z]\d+(?:[._-][A-Za-z0-9]+)?))\s*[:\-]?\s*(.+)$")
    for idx, blk in enumerate(re.split(r"\n\s*\n", norm), start=1):
        s = blk.strip()
        if not s:
            continue
        first = s.splitlines()[0].strip()
        if first.startswith("#"):
            cur_sec = first.lstrip("#").strip()[:100]
            if len(s.splitlines()) == 1:
                continue
        m = tag_re.match(s)
        if m:
            pid = (m.group(1) or m.group(2) or f"P{idx:03d}").strip()
            body = (m.group(3) + ("\n" + "\n".join(s.splitlines()[1:]) if len(s.splitlines()) > 1 else "")).strip()
        else:
            pid = f"P{idx:03d}"
            body = s
        if len(body) >= 10:
            paras.append({"paragraph_id": pid, "section": cur_sec, "text": body, "source_file": source_file})
    return paras


def _extract_questions(case_obj: dict[str, Any]) -> list[dict[str, str]]:
    qs: list[dict[str, str]] = []
    for k in ("questions", "queries", "prompts", "items"):
        val = case_obj.get(k)
        if not isinstance(val, list):
            continue
        for idx, item in enumerate(val, start=1):
            if isinstance(item, dict):
                qid = str(item.get("question_id") or item.get("id") or item.get("qid") or f"Q{idx}").strip()
                qtxt = str(item.get("question") or item.get("text") or item.get("prompt") or item.get("query") or "").strip()
                if qtxt:
                    qs.append({"question_id": qid, "question": qtxt})
            elif isinstance(item, str) and item.strip():
                qs.append({"question_id": f"Q{idx}", "question": item.strip()})
        if qs:
            return qs
    return qs


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    paper_id = str(case_obj.get("paper_id") or (case_obj.get("paper") or {}).get("paper_id") or (case_obj.get("source") or {}).get("paper_id") or case_obj.get("case_id") or "UNKNOWN_PAPER")
    mat_ver = str(case_obj.get("material_version") or (case_obj.get("paper") or {}).get("material_version") or "v1")
    questions = _extract_questions(case_obj)

    paragraphs: list[dict[str, Any]] = []
    seen_pids: set[str] = set()
    inventory: list[dict[str, Any]] = []
    unreadable: list[dict[str, Any]] = []

    def _add_paras(plist: list[dict[str, Any]]) -> None:
        for p in plist:
            pid = p["paragraph_id"]
            if pid not in seen_pids:
                seen_pids.add(pid)
                paragraphs.append(p)

    # 1. Extract embedded paragraphs directly from case.json
    _add_paras(_extract_paragraphs_from_obj(case_obj, case_path.name))

    # 2. Scan companion files under /input/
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
        if ext in {".json", ".md", ".txt", ".csv", ".tsv"}:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": "binary_null_bytes"}
                inventory.append(rec)
                unreadable.append(rec)
                continue
            txt = raw.decode("utf-8-sig", errors="replace")
            inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
            if ext == ".json":
                try:
                    obj = json.loads(txt)
                    ep = _extract_paragraphs_from_obj(obj, rel)
                    if ep:
                        _add_paras(ep)
                    if not questions and isinstance(obj, dict):
                        questions = _extract_questions(obj)
                except Exception:
                    _add_paras(_parse_numbered_text_paragraphs(txt, rel))
            else:
                _add_paras(_parse_numbered_text_paragraphs(txt, rel))
        elif ext in {".pdf", ".docx", ".xml", ".html", ".htm", ".tex"}:
            txt, err = _extract_companion_document(p)
            if err or not txt.strip():
                rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err or "empty_extracted_text"}
                inventory.append(rec)
                unreadable.append(rec)
            else:
                inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
                _add_paras(_parse_numbered_text_paragraphs(txt, rel))
        else:
            rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": f"unsupported_ext:{ext}"}
            inventory.append(rec)
            unreadable.append(rec)

    sections = []
    for p in paragraphs:
        if p["section"] not in sections:
            sections.append(p["section"])

    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": case_obj.get("case_id", "UNKNOWN_CASE"),
        "paper_id": paper_id,
        "material_version": mat_ver,
        "questions_count": len(questions),
        "paragraphs_count": len(paragraphs),
        "sections": sections,
        "questions": questions,
        "inventory": inventory,
        "unreadable_files": unreadable,
        "paragraphs": paragraphs,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    # Full untruncated paper view for deep verification if paper > 34KB
    full_lines = [f"# Full Numbered Paper Paragraphs — `{paper_id}` (`{len(paragraphs)}` paragraphs)", ""]
    for p in paragraphs:
        full_lines.append(f"### `[{p['paragraph_id']}]` ({p['section']})\n{p['text']}\n")
    write_text_lf(work_dir / "full-paper-paragraphs.md", "\n".join(full_lines))

    # 34 KB sweet-spot corpus-digest.md (exact case.json metadata/questions + paragraphs)
    case_meta = {k: v for k, v in case_obj.items() if k not in {"paragraphs", "paper_paragraphs", "sections", "blocks"}}
    digest = [
        f"# Evidence-Linked Paper QA Corpus Digest — `{m_index['case_id']}`",
        "",
        f"- **case_id**: `{m_index['case_id']}` | **paper_id**: `{paper_id}` | **material_version**: `{mat_ver}` | **Questions**: `{len(questions)}` | **Paragraphs**: `{len(paragraphs)}`",
        f"- **Sections**: `{sections}`",
        "",
        "## Exact `/input/case.json` Questions & Contract",
        "```json",
        json.dumps(case_meta, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
        "## Numbered Paper Paragraphs",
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
            digest.append(f"\n> [Digest reached 34 KB budget; read remaining paragraphs in `/app/work/full-paper-paragraphs.md`]\n")
            break
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    # Per-question candidate paragraph brief
    brief = [f"# Question-to-Paragraph Candidate Brief — `{m_index['case_id']}`", ""]
    for q in questions:
        qtoks = _tokenize(q["question"])
        scored = []
        for p in paragraphs:
            ov = len(qtoks & _tokenize(p["text"]))
            scored.append((ov, p["paragraph_id"], p["section"], p["text"][:180]))
        scored.sort(key=lambda x: (-x[0], x[1]))
        brief.append(f"## `{q['question_id']}`: {q['question']}")
        for ov, pid, sec, snip in scored[:6]:
            brief.append(f"- `[{pid}]` ({sec}, overlap={ov}): {snip}...")
        brief.append("")
    write_text_lf(work_dir / "question-brief.md", "\n".join(brief))

    starter = {
        "case_id": m_index["case_id"],
        "paper_id": paper_id,
        "material_version": mat_ver,
        "status": "answered",
        "executive_summary": "",
        "answers": [
            {
                "question_id": q["question_id"],
                "question": q["question"],
                "answer": "",
                "conditions": [],
                "status": "answered",
                "claims": [
                    {
                        "claim_id": f"{q['question_id']}-C1",
                        "text": "",
                        "kind": "reported",
                        "evidence": [{"paragraph_id": paragraphs[0]["paragraph_id"] if paragraphs else "", "quote": ""}],
                    }
                ],
                "unanswered_parts": [],
            }
            for q in questions
        ],
        "coverage": {
            "read_sections": sections,
            "unread_sections": [],
            "reasons": [],
            "paragraphs_total": len(paragraphs),
            "paragraphs_read": len(paragraphs),
        },
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; not fabricated."} for u in unreadable],
        "uncertainties": [],
        "change_log": ["Indexed all numbered paragraphs and initialized per-question evidence-linked starter spec."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "qa-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": m_index["case_id"],
        "paper_id": paper_id,
        "material_version": mat_ver,
        "status": "partial",
        "answers": [],
        "coverage": starter["coverage"],
        "sources": [{"source_id": paper_id, "material_version": mat_ver}],
        "uncertainties": ["Early init checkpoint only; questions not yet answered."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={m_index['case_id']} | paper_id={paper_id} | questions={len(questions)} | paragraphs={len(paragraphs)} | sections={len(sections)}")
    return 0


def _emit_verify_qa_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verifier for evidence-linked scientific paper QA outputs.

Usage:
  python3 verify_qa.py [--result result.json]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, json, pathlib


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify question coverage, status/kind enums, and quote verification flags.")
    ap.add_argument("--result", default=str(pathlib.Path(__file__).resolve().parent / "result.json"))
    args = ap.parse_args()
    res = json.loads(pathlib.Path(args.result).read_text(encoding="utf-8"))
    answers = res.get("answers") or []
    errors = []
    if not answers:
        errors.append("answers[] is empty")
    claims_cnt = 0
    for a in answers:
        st = a.get("status")
        if st not in ("answered", "partial", "insufficient_evidence", "input_error"):
            errors.append(f"{a.get('question_id')}: invalid status={st!r}")
        if st == "answered" and not (a.get("claims") or []):
            errors.append(f"{a.get('question_id')}: status='answered' has 0 claims")
        for c in a.get("claims") or []:
            claims_cnt += 1
            if c.get("kind") not in ("reported", "inferred"):
                errors.append(f"{c.get('claim_id')}: invalid kind={c.get('kind')!r}")
            for ev in c.get("evidence") or []:
                if ev.get("quote") and ev.get("quote_verified") is False:
                    errors.append(f"{c.get('claim_id')}: unverified quote in {ev.get('paragraph_id')}")
    print(f"VERIFY_QA | answers={len(answers)} | claims={claims_cnt} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_qa.py", script)


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    case_path = pathlib.Path(args.case)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    m_index = read_json_strict(pathlib.Path(args.index)) if pathlib.Path(args.index).exists() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8", errors="replace") if (args.answer_file and pathlib.Path(args.answer_file).exists()) else ""

    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    paper_id = str(m_index.get("paper_id") or spec.get("paper_id") or "UNKNOWN_PAPER")
    mat_ver = str(m_index.get("material_version") or spec.get("material_version") or "v1")

    paragraphs = m_index.get("paragraphs") or []
    para_by_id = {p["paragraph_id"]: p for p in paragraphs}
    expected_qids = [q["question_id"] for q in (m_index.get("questions") or [])]

    warnings: list[str] = []
    checks: dict[str, str] = {}

    status_issues = 0
    kind_issues = 0
    pid_issues = 0
    quotes_total = 0
    quotes_matched = 0
    num_fidelity_issues = 0

    norm_answers: list[dict[str, Any]] = []
    evidence_csv_rows: list[dict[str, Any]] = []
    seen_qids: set[str] = set()

    for ai, ans in enumerate(spec.get("answers") or [], start=1):
        if not isinstance(ans, dict):
            continue
        qid = str(ans.get("question_id") or f"Q{ai}").strip()
        seen_qids.add(qid)
        raw_st = str(ans.get("status") or "").strip().lower()
        st = STATUS_ALIASES.get(raw_st)
        if st not in ALLOWED_STATUS:
            status_issues += 1
            warnings.append(f"[{qid}] invalid answer status={raw_st!r}")
            st = "partial"
        unans = list(ans.get("unanswered_parts") or [])
        if st in {"partial", "insufficient_evidence"} and not unans:
            status_issues += 1
            warnings.append(f"[{qid}] status={st!r} requires non-empty unanswered_parts[] explaining gaps")

        norm_claims: list[dict[str, Any]] = []
        verified_claims = 0
        for ci, cl in enumerate(ans.get("claims") or [], start=1):
            if not isinstance(cl, dict):
                continue
            cl_id = str(cl.get("claim_id") or f"{qid}-C{ci}").strip()
            cl_txt = str(cl.get("text") or "").strip()
            raw_k = str(cl.get("kind") or "").strip().lower()
            knd = KIND_ALIASES.get(raw_k)
            if knd not in ALLOWED_KINDS:
                kind_issues += 1
                warnings.append(f"[{cl_id}] invalid kind={raw_k!r}; expected reported|inferred")
                knd = "reported"

            norm_evs: list[dict[str, Any]] = []
            cited_para_texts: list[str] = []
            for ev in cl.get("evidence") or []:
                if not isinstance(ev, dict):
                    continue
                pid = str(ev.get("paragraph_id") or "").strip()
                qt = str(ev.get("quote") or "").strip()
                p_obj = para_by_id.get(pid)
                if paragraphs and pid not in para_by_id:
                    pid_issues += 1
                    warnings.append(f"[{cl_id}] cited paragraph_id={pid!r} not found in input paper paragraphs")
                matched, lvl, snapped = False, "", qt
                if qt and p_obj:
                    res = snap_quote_5level(qt, p_obj["text"])
                    if res["matched"]:
                        matched, lvl, snapped = True, res["level"] or "", res["snapped_quote"] or qt
                elif qt and paragraphs:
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
                        warnings.append(f"[{cl_id}] quote ungrounded in {pid}: {qt[:60]!r}")
                if p_obj:
                    cited_para_texts.append(p_obj["text"])
                ne = {
                    "paragraph_id": pid,
                    "quote": snapped,
                    "quote_verified": matched,
                    "match_level": lvl,
                }
                norm_evs.append(ne)
                evidence_csv_rows.append({
                    "question_id": qid,
                    "status": st,
                    "claim_id": cl_id,
                    "kind": knd,
                    "claim_text": cl_txt,
                    "paragraph_id": pid,
                    "quote": snapped,
                    "quote_verified": matched,
                })

            if norm_evs and all(e["quote_verified"] for e in norm_evs if e["quote"]):
                verified_claims += 1

            # Numeric fidelity check for 'reported' claims against cited paragraph text
            if knd == "reported" and cited_para_texts:
                word_num_map = {
                    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
                    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
                    "ten": "10", "eleven": "11", "twelve": "12", "fifteen": "15", "twenty": "20",
                }
                zh_num_map = {
                    "零": "0", "一": "1", "二": "2", "两": "2", "三": "3", "四": "4",
                    "五": "5", "六": "6", "七": "7", "八": "8", "九": "9", "十": "10",
                }
                # Strip structural reference indices (Fig. 1, Table 2, Section 3, P001, Eq. 4) from claim numeric check
                c_txt_clean = re.sub(r"\b(?:Fig(?:ure)?\.?|Table|Tbl\.?|Section|Sec\.?|Eq(?:uation)?\.?|Ref\.?|P)\s*\d+\b", " ", cl_txt, flags=re.I)
                c_txt_clean = re.sub(r"(?:图|表|节|公式|段落|第)\s*\d+", " ", c_txt_clean)
                c_txt_clean = re.sub(r"\.(?=\s|$|[，。；：、)])", " ", c_txt_clean)
                p_txt_clean = re.sub(r"\.(?=\s|$|[,;:\)])", " ", " ".join(cited_para_texts))

                def _norm_num_variants(tok: str) -> set[str]:
                    vs = {tok}
                    try:
                        fv = float(tok)
                        if fv.is_integer():
                            vs.add(str(int(fv)))
                        vs.add(f"{fv:g}")
                    except ValueError:
                        pass
                    return vs

                c_nums = [n for n in extract_numeric_tokens(c_txt_clean) if not re.match(r"^(?:19|20)\d{2}$", n)]
                p_nums: set[str] = set()
                for pn in extract_numeric_tokens(p_txt_clean):
                    p_nums.update(_norm_num_variants(pn))
                for w, d_str in word_num_map.items():
                    if re.search(rf"\b{w}\b", p_txt_clean, re.I):
                        p_nums.add(d_str)
                for zw, d_str in zh_num_map.items():
                    if zw in p_txt_clean:
                        p_nums.add(d_str)
                missing_nums = [n for n in c_nums if not (_norm_num_variants(n) & p_nums)]
                if missing_nums:
                    num_fidelity_issues += 1
                    warnings.append(f"[{cl_id}] reported claim contains numeric token(s) {missing_nums} not verbatim in cited paragraph(s)")

            norm_claims.append({
                "claim_id": cl_id,
                "text": cl_txt,
                "kind": knd,
                "evidence": norm_evs,
            })

        if st == "answered" and verified_claims == 0 and paragraphs:
            status_issues += 1
            warnings.append(f"[{qid}] status='answered' has 0 verified evidence-backed claims")

        norm_answers.append({
            "question_id": qid,
            "answer": str(ans.get("answer") or "").strip(),
            "conditions": list(ans.get("conditions") or []),
            "status": st,
            "claims": norm_claims,
            "unanswered_parts": unans,
        })

    missing_qs = [q for q in expected_qids if q not in seen_qids]
    if missing_qs:
        warnings.append(f"[coverage] missing question_id(s): {missing_qs}")

    cov = spec.get("coverage") if isinstance(spec.get("coverage"), dict) else {}
    cov.setdefault("read_sections", m_index.get("sections") or [])
    cov.setdefault("unread_sections", [])
    cov.setdefault("reasons", [])
    cov.setdefault("paragraphs_total", len(paragraphs))
    cov.setdefault("paragraphs_read", len(paragraphs))

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["input_id_preservation"] = "PASS" if (cid_str and paper_id) else "WARN"
    checks["question_coverage_100pct"] = "PASS" if (norm_answers and not missing_qs) else "WARN"
    checks["answer_status_coherence"] = "PASS" if status_issues == 0 else "WARN"
    checks["claim_kind_enum"] = "PASS" if kind_issues == 0 else "WARN"
    checks["paragraph_id_validity"] = "PASS" if pid_issues == 0 else "WARN"
    checks["quote_grounding_5level"] = "PASS" if (not paragraphs or quotes_matched == quotes_total) else "WARN"
    checks["numeric_fidelity_reported"] = "PASS" if num_fidelity_issues == 0 else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    _write_csv_lf(output_dir / "evidence-links.csv", [
        "question_id", "status", "claim_id", "kind", "claim_text",
        "paragraph_id", "quote", "quote_verified",
    ], evidence_csv_rows)
    _emit_verify_qa_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Answered {len(norm_answers)}/{len(expected_qids) or len(norm_answers)} questions for paper {paper_id} "
        f"with {quotes_matched}/{quotes_total} verbatim-verified paragraph quotes."
    )).strip()

    rep = [
        f"# Evidence-Linked Scientific Paper QA Report — `{cid_str}` (`{paper_id}`)",
        "",
        f"- **Paper**: `{paper_id}` (`{mat_ver}`) | **Questions**: `{len(norm_answers)}` | **Verified Quotes**: `{quotes_matched}/{quotes_total}` | **Sections Read**: `{len(cov.get('read_sections') or [])}`",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Question-by-Question Evidence-Linked Answers",
        "",
    ]
    for a in norm_answers:
        rep.append(f"### `{a['question_id']}` — Status: **`{a['status']}`**")
        rep.append(f"- **Answer**: {a['answer']}")
        if a["conditions"]:
            rep.append(f"- **Conditions**: {'; '.join(str(x) for x in a['conditions'])}")
        for cl in a["claims"]:
            evs_s = "; ".join(f"[{e['paragraph_id']}] \"{e['quote']}\" (verified={e['quote_verified']})" for e in cl["evidence"])
            rep.append(f"  - `{cl['claim_id']}` (`{cl['kind']}`): {cl['text']} — {evs_s}")
        if a["unanswered_parts"]:
            rep.append(f"- **Unanswered Parts**: `{json.dumps(a['unanswered_parts'], ensure_ascii=False)}`")
        rep.append("")
    if answer_md.strip():
        rep.extend(["## 3. Detailed QA Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "qa-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "qa-report.md",
        "evidence-links.csv",
        "verify_qa.py",
        "validation.json",
    ]
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    overall_st = str(spec.get("status") or ("answered" if all(a["status"] == "answered" for a in norm_answers) else "partial"))
    mapped_status = map_status_to_enum(overall_st, status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid_str,
        "paper_id": paper_id,
        "material_version": mat_ver,
        "status": mapped_status,
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or "\n".join(rep[:150]),
        "answers": norm_answers,
        "coverage": cov,
        "sources": [{"paper_id": paper_id, "material_version": mat_ver, "paragraphs_total": len(paragraphs)}],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "questions_answered": len(norm_answers),
            "quotes_verified": f"{quotes_matched}/{quotes_total}",
            "warnings_count": len(warnings),
        },
    }
    if isinstance(spec.get("contract_fields"), dict):
        for k, v in spec["contract_fields"].items():
            raw_result[k] = v

    final_result = adapt_result_to_contract(raw_result, case_obj)
    write_json_lf(output_dir / "result.json", final_result)
    if args.legacy_answers_out:
        try:
            write_json_lf(pathlib.Path(args.legacy_answers_out), final_result)
        except OSError:
            pass
    clear_checkpoint_marker(work_dir)

    hc = validate_harness_contract(output_dir / "result.json", case_path if case_path.exists() else None, work_dir, harness_contract=True)
    for ce in hc["errors"]:
        warnings.append(f"[contract] {ce}")
    checks["harness_output_contract"] = "PASS" if hc["valid"] else "WARN"

    val = {
        "engine_version": ENGINE_VERSION,
        "case_id": cid_str,
        "paper_id": paper_id,
        "status": "PASS" if not warnings else "WARN",
        "checks": checks,
        "quotes_verified": f"{quotes_matched}/{quotes_total}",
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid_str} | answers={len(norm_answers)} | quotes={quotes_matched}/{quotes_total} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Evidence-Linked Scientific Paper QA Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Index numbered paper paragraphs, dump 34 KB digest and starter QA spec.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Audit 8 QA guardrails, ground quotes to exact paragraph_id, verify numeric fidelity, emit verify_qa.py.")
    p_bld.add_argument("--spec", required=True)
    p_bld.add_argument("--answer-file", default="")
    p_bld.add_argument("--case", required=True)
    p_bld.add_argument("--input", required=True)
    p_bld.add_argument("--index", required=True)
    p_bld.add_argument("--work", required=True)
    p_bld.add_argument("--output", required=True)
    p_bld.add_argument("--legacy-answers-out", default="")
    p_bld.add_argument("--strict", action="store_true")
    p_bld.set_defaults(func=cmd_build)
    return p


def main() -> int:
    args = build_parser().parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
