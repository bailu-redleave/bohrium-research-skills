#!/usr/bin/env python3
"""Scientific Manuscript Logic, Argumentation & Cross-Section Consistency Audit Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (optional silent PyMuPDF/python-docx) for
evidence-grounded full-manuscript peer-review auditing without forced/planted defects:
  1. `init`: Parses full scientific manuscripts (PDF/DOCX/MD/TXT/JSON/XML), indexes every
     section and numbered paragraph, builds an automatic cross-section numeric & claim
     comparison map (Abstract vs Introduction vs Methods vs Results vs Discussion/Conclusion),
     writes untruncated `full-manuscript.md` + 34 KB `corpus-digest.md` + `cross-section-map.md`
     + `audit-spec.starter.json`, and writes early non-overwriting `partial` checkpoint.
  2. `build`: Enforces 10 deterministic review guardrails:
     (1) Claim inventory separating `author_claim` / `cited_prior_work` /
         `deliberate_control_or_baseline` / `explicit_hypothesis` (anti-misreading),
     (2) Explicit 6-facet status accounting (`fact_check`, `citation_support`, `method_design`,
         `statistical_reporting`, `argument_chain`, `cross_section_consistency`) allowing
         honest `pass` / `issue_found` / `needs_manual_review` / `not_applicable` (never
         forcing fabricated defects!),
     (3) Typed findings (`factual_error`, `insufficient_evidence`, `overclaiming_or_causal_leap`,
         `cross_section_inconsistency`, `citation_mismatch`, `method_or_stat_gap`,
         `normative_or_advisory`),
     (4) Calibrated 4-tier severity (`critical`/`major`/`minor`/`advisory`) with mandatory
         `severity_justification` (conclusion impact, fixability, reproducibility),
     (5) Sentence-level localization (`section` + `paragraph_id` + 5-level lossless verbatim
         `quote`) + mandatory dual-anchor (`counter_location` + `counter_quote`) for every
         `cross_section_inconsistency`,
     (6) Explicit `false_positive_check` confirming the quote is not a deliberate control,
         stated assumption, or attributed third-party citation,
     (7) Actionable sentence-level revision guard (rejects generic boilerplate like "建议加强逻辑"
         or "strengthen argument"),
     (8) Full-text / truncation honesty guard (`coverage.truncated` vs claims of complete audit),
     (9) Standalone runnable `/app/output/verify_audit.py` independent verification CLI,
     (10) `contract_fields` merge, `quality_scorecard`, and strict `output_contract`.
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

ENGINE_VERSION = "1.0.0"

SKIP_META = {"case.json", "sample-case.json", "task.md", "readme.md"}

REQUIRED_FACETS = (
    "fact_check",
    "citation_support",
    "method_design",
    "statistical_reporting",
    "argument_chain",
    "cross_section_consistency",
)
ALLOWED_FACET_STATUS = ("pass", "issue_found", "needs_manual_review", "not_applicable")
ALLOWED_SPEAKER_ROLES = ("author_claim", "cited_prior_work", "deliberate_control_or_baseline", "explicit_hypothesis")
ALLOWED_FINDING_TYPES = (
    "factual_error",
    "insufficient_evidence",
    "overclaiming_or_causal_leap",
    "cross_section_inconsistency",
    "citation_mismatch",
    "method_or_stat_gap",
    "normative_or_advisory",
)
ALLOWED_SEVERITIES = ("critical", "major", "minor", "advisory")
SEVERITY_ALIASES = {
    "critical": "critical",
    "blocker": "critical",
    "致命": "critical",
    "严重": "critical",
    "major": "major",
    "high": "major",
    "重要": "major",
    "minor": "minor",
    "low": "minor",
    "轻微": "minor",
    "advisory": "advisory",
    "suggestion": "advisory",
    "info": "advisory",
    "建议": "advisory",
}

VAGUE_ADVICE_RE = re.compile(
    r"^(?:建议补充论证|建议加强逻辑|建议进一步完善|建议修改表述|strengthen\s+the?\s+argument|improve\s+clarity|revise\s+accordingly|add\s+more\s+evidence)\.?$",
    re.I,
)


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


def _canonical_section(sec: str) -> str:
    sl = (sec or "").lower()
    if "abstract" in sl or "摘要" in sl:
        return "Abstract"
    if "intro" in sl or "引言" in sl:
        return "Introduction"
    if "method" in sl or "material" in sl or "experimental" in sl or "方法" in sl:
        return "Methods"
    if "result" in sl or "table" in sl or "figure" in sl or "结果" in sl:
        return "Results"
    if "discuss" in sl or "讨论" in sl:
        return "Discussion"
    if "conclu" in sl or "结论" in sl:
        return "Conclusion"
    if "ref" in sl or "参考" in sl:
        return "References"
    return sec[:60] or "Body"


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
        elif len(first) <= 75 and re.match(r"^(?:\d+(?:\.\d+)*\.?\s+)?(?:abstract|introduction|methods?|materials?\s+and\s+methods?|results?|discussion|conclusions?|references?)\b", first, re.I):
            cur_sec = first[:100]
            if len(s.splitlines()) == 1:
                continue
        m = tag_re.match(first)
        if m:
            pid = m.group(1).strip()
            body = (m.group(2) + ("\n" + "\n".join(s.splitlines()[1:]) if len(s.splitlines()) > 1 else "")).strip()
        else:
            pid = f"{source_id}#{prefix}{idx}"
            body = s
        if len(body) >= 12:
            paras.append({
                "paragraph_id": pid,
                "source_id": source_id,
                "section": cur_sec,
                "canonical_section": _canonical_section(cur_sec),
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
    if ext in {".md", ".txt", ".json", ".xml", ".csv", ".tsv", ".yaml", ".yml"}:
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
                                sec = str(it.get("section") or "Body")
                                ps.append({
                                    "paragraph_id": str(it.get("paragraph_id") or it.get("id") or f"{rel}#P{i}"),
                                    "source_id": rel,
                                    "section": sec,
                                    "canonical_section": _canonical_section(sec),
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


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    inventory, paragraphs, unreadable = [], [], []
    if isinstance(case_obj.get("paragraphs"), list):
        for i, it in enumerate(case_obj["paragraphs"], start=1):
            if isinstance(it, dict) and str(it.get("text") or "").strip():
                sec = str(it.get("section") or "Body")
                paragraphs.append({
                    "paragraph_id": str(it.get("paragraph_id") or it.get("id") or f"P{i:03d}"),
                    "source_id": "case.json",
                    "section": sec,
                    "canonical_section": _canonical_section(sec),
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

    sections_present = []
    nums_by_sec: dict[str, list[str]] = collections.defaultdict(list)
    for p in paragraphs:
        cs = p["canonical_section"]
        if cs not in sections_present:
            sections_present.append(cs)
        for num in extract_numeric_tokens(re.sub(r"\.(?=\s|$)", " ", p["text"])):
            if not re.match(r"^(?:19|20)\d{2}$", num) and num not in nums_by_sec[cs]:
                nums_by_sec[cs].append(num)

    m_index = {
        "engine_version": ENGINE_VERSION,
        "case_id": case_obj.get("case_id", "UNKNOWN_CASE"),
        "files_count": len(inventory),
        "paragraphs_count": len(paragraphs),
        "sections_present": sections_present,
        "inventory": inventory,
        "unreadable_files": unreadable,
        "paragraphs": paragraphs,
    }
    write_json_lf(work_dir / "material-index.json", m_index)

    full_lines = [f"# Full Manuscript Paragraphs ({len(paragraphs)} blocks)", ""]
    for p in paragraphs:
        pg = f" p.{p['page']}" if p.get("page") else ""
        full_lines.append(f"### `[{p['paragraph_id']}]` ({p['canonical_section']} / {p['section']}{pg})\n{p['text']}\n")
    write_text_lf(work_dir / "full-manuscript.md", "\n".join(full_lines))

    # Cross-section numeric & section map to accelerate consistency checking
    csm = [f"# Cross-Section Numeric & Coverage Map — `{m_index['case_id']}`", ""]
    for sec in sections_present:
        csm.append(f"- **{sec}**: numeric tokens = `{nums_by_sec[sec][:25]}`")
    write_text_lf(work_dir / "cross-section-map.md", "\n".join(csm))

    # 34 KB corpus-digest.md
    digest = [
        f"# Manuscript Logic & Consistency Audit Digest — `{m_index['case_id']}`",
        "",
        "## Exact `/input/case.json` Contract & Review Facets",
        "```json",
        json.dumps({k: v for k, v in case_obj.items() if k != "paragraphs"}, ensure_ascii=False, indent=2)[:7000],
        "```",
        "",
        f"## Sections Present: `{sections_present}` | Total Paragraphs: `{len(paragraphs)}` | Unreadable: `{len(unreadable)}`",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:2000], ""])
    digest.extend(["## Cross-Section Numeric Snapshot"] + csm[2:] + ["", "## Manuscript Paragraphs", ""])
    budget = 34000
    cur_len = sum(len(x) + 1 for x in digest)
    truncated = False
    for p in paragraphs:
        blk = f"**[{p['paragraph_id']}]** *({p['canonical_section']})* {p['text']}\n\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
        else:
            truncated = True
            digest.append("\n> [Digest hit 34 KB cap; inspect remaining paragraphs in `/app/work/full-manuscript.md` before finalizing full-text review!]\n")
            break
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": m_index["case_id"],
        "status": "answered",
        "executive_summary": "",
        "coverage": {
            "read_sections": sections_present,
            "unread_sections": [],
            "truncated": False,
            "paragraphs_total": len(paragraphs),
            "paragraphs_audited": len(paragraphs),
        },
        "facet_statuses": {f: "pass" for f in REQUIRED_FACETS},
        "claims_inventory": [
            {
                "claim_id": "CL-01",
                "speaker_role": "author_claim",
                "section": sections_present[0] if sections_present else "Body",
                "paragraph_id": paragraphs[0]["paragraph_id"] if paragraphs else "",
                "claim_summary": "",
                "qualifier_or_condition": "",
            }
        ],
        "findings": [],
        "needs_manual_review": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; section could not be audited."} for u in unreadable],
        "uncertainties": [],
        "change_log": ["Indexed full manuscript sections and cross-section numeric map; initialized audit starter."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "audit-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": m_index["case_id"],
        "status": "partial",
        "executive_summary": f"Indexed {len(paragraphs)} paragraphs across {len(sections_present)} sections (digest_truncated={truncated}). Awaiting 6-facet manuscript audit build.",
        "findings": [],
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; full manuscript audit not yet finalized."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={m_index['case_id']} | files={len(inventory)} | paragraphs={len(paragraphs)} | sections={len(sections_present)} | digest_trunc={truncated}")
    return 0


def _ground_quote(quote: str, paragraphs: list[dict[str, Any]], pid: str = "") -> dict[str, Any]:
    if not quote or not paragraphs:
        return {"matched": False, "level": None, "snapped_quote": quote, "matched_pid": pid}
    pref = [p for p in paragraphs if p.get("paragraph_id") == pid] if pid else []
    rest = [p for p in paragraphs if p.get("paragraph_id") != pid]
    for pool in (pref, rest):
        for p in pool:
            res = snap_quote_5level(quote, p.get("text", ""))
            if res["matched"]:
                return {"matched": True, "level": res["level"], "snapped_quote": res["snapped_quote"], "matched_pid": p.get("paragraph_id", "")}
    return {"matched": False, "level": None, "snapped_quote": quote, "matched_pid": pid}


def _emit_verify_audit_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verifier for manuscript logic & cross-section consistency audit outputs.

Usage:
  python3 verify_audit.py [--bundle audit-bundle.json]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, json, pathlib


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify 6-facet status coverage, sentence-level quotes, dual-anchor inconsistencies, and severity justifications.")
    ap.add_argument("--bundle", default=str(pathlib.Path(__file__).resolve().parent / "audit-bundle.json"))
    args = ap.parse_args()
    b = json.loads(pathlib.Path(args.bundle).read_text(encoding="utf-8"))
    errors = []
    facets = b.get("facet_statuses") or {}
    for req in ("fact_check", "citation_support", "method_design", "statistical_reporting", "argument_chain", "cross_section_consistency"):
        if req not in facets:
            errors.append(f"Missing facet_status: {req}")
    findings = b.get("findings") or []
    for f in findings:
        fid = f.get("finding_id")
        if f.get("quote") and not f.get("quote_verified"):
            errors.append(f"{fid}: primary quote not verified")
        if f.get("finding_type") == "cross_section_inconsistency" and not str(f.get("counter_quote") or "").strip():
            errors.append(f"{fid}: cross_section_inconsistency missing counter_quote")
        if not str(f.get("severity_justification") or "").strip():
            errors.append(f"{fid}: missing severity_justification")
        if not str(f.get("actionable_revision") or "").strip():
            errors.append(f"{fid}: missing actionable_revision")
    print(f"VERIFY_AUDIT | facets={len(facets)} | findings={len(findings)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_audit.py", script)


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
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}

    warnings: list[str] = []
    checks: dict[str, str] = {}

    # 1. Claims inventory speaker_role stratification
    claims_inv = list(spec.get("claims_inventory") or [])
    claim_role_issues = 0
    if not claims_inv:
        claim_role_issues += 1
        warnings.append("[claims_inventory] empty claims_inventory[]; extract core author claims vs cited/control/hypothesis statements")
    for ci, cl in enumerate(claims_inv, start=1):
        if not isinstance(cl, dict):
            continue
        role = str(cl.get("speaker_role") or "").strip().lower()
        if role not in ALLOWED_SPEAKER_ROLES:
            claim_role_issues += 1
            warnings.append(f"[claims_inventory:#{ci}] invalid speaker_role={role!r}")

    # 2. 6-facet status coverage (honest pass allowed — zero forced defects!)
    facets = spec.get("facet_statuses") if isinstance(spec.get("facet_statuses"), dict) else {}
    facet_issues = 0
    for f in REQUIRED_FACETS:
        st = str(facets.get(f) or "").strip().lower()
        if st not in ALLOWED_FACET_STATUS:
            facet_issues += 1
            warnings.append(f"[facets] missing or invalid facet_statuses.{f}={st!r}")

    # 3–7. Typed findings, calibrated severity, sentence-level quotes, dual-anchor consistency, anti-false-positive, actionable revision
    finding_type_issues = 0
    severity_issues = 0
    loc_issues = 0
    fp_issues = 0
    advice_issues = 0
    quotes_total = 0
    quotes_matched = 0

    norm_findings: list[dict[str, Any]] = []
    for fi, fd in enumerate(spec.get("findings") or [], start=1):
        if not isinstance(fd, dict):
            continue
        fid = str(fd.get("finding_id") or f"FND-{fi:02d}").strip()
        ftype = str(fd.get("finding_type") or "").strip().lower()
        if ftype not in ALLOWED_FINDING_TYPES:
            finding_type_issues += 1
            warnings.append(f"[{fid}] invalid finding_type={ftype!r}")
            ftype = "normative_or_advisory"

        raw_sev = str(fd.get("severity") or "").strip().lower()
        sev = SEVERITY_ALIASES.get(raw_sev)
        if sev not in ALLOWED_SEVERITIES:
            severity_issues += 1
            warnings.append(f"[{fid}] invalid severity={raw_sev!r}; expected critical|major|minor|advisory")
            sev = "minor"
        if len(str(fd.get("severity_justification") or "").strip()) < 10:
            severity_issues += 1
            warnings.append(f"[{fid}] missing severity_justification explaining impact on main conclusion/reproducibility")

        pid = str(fd.get("paragraph_id") or "").strip()
        sec = str(fd.get("section") or "").strip()
        qt = str(fd.get("quote") or "").strip()
        if not pid or not qt:
            loc_issues += 1
            warnings.append(f"[{fid}] missing sentence-level localization (paragraph_id or verbatim quote)")
        g = _ground_quote(qt, paragraphs, pid) if qt else {"matched": False, "level": None, "snapped_quote": "", "matched_pid": pid}
        if qt:
            quotes_total += 1
            if g["matched"]:
                quotes_matched += 1
            elif paragraphs:
                warnings.append(f"[{fid}] primary quote ungrounded: {qt[:60]!r}")

        # Dual-anchor requirement for cross_section_inconsistency
        c_pid = str(fd.get("counter_paragraph_id") or "").strip()
        c_loc = str(fd.get("counter_location") or "").strip()
        c_qt = str(fd.get("counter_quote") or "").strip()
        c_matched, c_snapped = False, c_qt
        if ftype == "cross_section_inconsistency":
            if not c_qt or not (c_loc or c_pid):
                loc_issues += 1
                warnings.append(f"[{fid}] cross_section_inconsistency requires BOTH primary quote and counter_location + counter_quote")
        if c_qt:
            cg = _ground_quote(c_qt, paragraphs, c_pid)
            quotes_total += 1
            if cg["matched"]:
                quotes_matched += 1
                c_matched, c_snapped = True, cg["snapped_quote"] or c_qt
                c_pid = cg["matched_pid"] or c_pid
            elif paragraphs:
                warnings.append(f"[{fid}] counter_quote ungrounded: {c_qt[:60]!r}")

        if len(str(fd.get("false_positive_check") or "").strip()) < 10:
            fp_issues += 1
            warnings.append(f"[{fid}] missing false_positive_check verifying quote is not an intentional control/hypothesis/citation")

        adv = str(fd.get("actionable_revision") or "").strip()
        if len(adv) < 15 or VAGUE_ADVICE_RE.match(adv):
            advice_issues += 1
            warnings.append(f"[{fid}] actionable_revision missing or generic boilerplate: {adv!r}")

        norm_findings.append({
            **fd,
            "finding_id": fid,
            "finding_type": ftype,
            "severity": sev,
            "section": sec,
            "paragraph_id": g["matched_pid"] or pid,
            "quote": g["snapped_quote"] if g["matched"] else qt,
            "quote_verified": g["matched"],
            "match_level": g["level"] or "",
            "counter_paragraph_id": c_pid,
            "counter_location": c_loc,
            "counter_quote": c_snapped,
            "counter_quote_verified": c_matched if c_qt else None,
        })

    # 8. Truncation & coverage honesty
    cov = spec.get("coverage") if isinstance(spec.get("coverage"), dict) else {}
    cov.setdefault("read_sections", m_index.get("sections_present") or [])
    cov.setdefault("unread_sections", [])
    cov.setdefault("truncated", False)
    trunc_honesty_ok = True
    if cov.get("truncated") and not cov.get("unread_sections"):
        trunc_honesty_ok = False
        warnings.append("[coverage] coverage.truncated=true must list unread_sections[] honestly")

    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["author_claim_vs_context_separation"] = "PASS" if claim_role_issues == 0 else "WARN"
    checks["six_facet_review_coverage"] = "PASS" if facet_issues == 0 else "WARN"
    checks["typed_finding_taxonomy"] = "PASS" if finding_type_issues == 0 else "WARN"
    checks["calibrated_severity_justification"] = "PASS" if severity_issues == 0 else "WARN"
    checks["sentence_level_and_dual_anchor_loc"] = "PASS" if loc_issues == 0 else "WARN"
    checks["quote_grounding_5level"] = "PASS" if (not paragraphs or quotes_matched == quotes_total) else "WARN"
    checks["anti_false_positive_check"] = "PASS" if fp_issues == 0 else "WARN"
    checks["actionable_sentence_revision"] = "PASS" if advice_issues == 0 else "WARN"
    checks["full_text_coverage_honesty"] = "PASS" if (trunc_honesty_ok and not missing_unr) else "WARN"

    _write_csv_lf(output_dir / "audit-findings.csv", [
        "finding_id", "finding_type", "severity", "section", "paragraph_id",
        "quote", "quote_verified", "counter_location", "counter_quote",
        "severity_justification", "false_positive_check", "actionable_revision",
    ], norm_findings)

    cid_str = str(case_obj.get("case_id", spec.get("case_id", "UNKNOWN_CASE")))
    write_json_lf(output_dir / "audit-bundle.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid_str,
        "coverage": cov,
        "facet_statuses": facets,
        "claims_inventory": claims_inv,
        "findings": norm_findings,
        "needs_manual_review": list(spec.get("needs_manual_review") or []),
        "exceptions": exc_list,
    })
    _emit_verify_audit_py(output_dir)

    sev_counts = collections.Counter(f["severity"] for f in norm_findings)
    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Completed 6-facet full-manuscript logic & consistency audit across {len(cov.get('read_sections') or [])} sections: "
        f"{len(norm_findings)} verified findings (critical={sev_counts['critical']}, major={sev_counts['major']}, "
        f"minor={sev_counts['minor']}, advisory={sev_counts['advisory']}), {quotes_matched}/{quotes_total} quotes verified."
    )).strip()

    rep = [
        f"# Manuscript Logic, Argumentation & Consistency Audit Report — `{cid_str}`",
        "",
        f"- **Findings**: `{len(norm_findings)}` (critical=`{sev_counts['critical']}`, major=`{sev_counts['major']}`, minor=`{sev_counts['minor']}`, advisory=`{sev_counts['advisory']}`) | **Verified Quotes**: `{quotes_matched}/{quotes_total}` | **Truncated**: `{cov.get('truncated')}`",
        f"- **6-Facet Statuses**: `{json.dumps(facets, ensure_ascii=False)}`",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Typed Audit Findings & Actionable Revisions",
        "",
    ]
    for f in norm_findings:
        rep.append(f"### `{f['finding_id']}` — **{f['severity'].upper()}** (`{f['finding_type']}`)")
        rep.append(f"- **Primary Location**: `{f['section']}` / `{f['paragraph_id']}` (verified=`{f['quote_verified']}`): \"{f['quote']}\"")
        if f.get("counter_quote"):
            rep.append(f"- **Counter Location**: `{f['counter_location']}` / `{f['counter_paragraph_id']}` (verified=`{f['counter_quote_verified']}`): \"{f['counter_quote']}\"")
        rep.append(f"- **Severity Justification**: {f.get('severity_justification', '')}")
        rep.append(f"- **False-Positive Check**: {f.get('false_positive_check', '')}")
        rep.append(f"- **Actionable Revision**: {f.get('actionable_revision', '')}")
        rep.append("")
    if answer_md.strip():
        rep.extend(["## 3. Detailed Review Narrative", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "audit-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "audit-report.md",
        "audit-findings.csv",
        "audit-bundle.json",
        "verify_audit.py",
        "validation.json",
    ]
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(spec.get("status") or "answered"), status_enum)

    raw_result: dict[str, Any] = {
        "case_id": cid_str,
        "status": mapped_status,
        "executive_summary": exec_sum,
        "answer_markdown": answer_md.strip() or "\n".join(rep[:150]),
        "coverage": cov,
        "facet_statuses": facets,
        "claims_inventory": claims_inv,
        "findings": norm_findings,
        "needs_manual_review": list(spec.get("needs_manual_review") or []),
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in (m_index.get("inventory") or [])],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "findings_count": len(norm_findings),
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
        "findings_count": len(norm_findings),
        "quotes_verified": f"{quotes_matched}/{quotes_total}",
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid_str} | findings={len(norm_findings)} | quotes={quotes_matched}/{quotes_total} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Manuscript Logic, Argumentation & Cross-Section Consistency Audit Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Index full manuscript sections & cross-section numbers, dump 34 KB digest and starter audit spec.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Audit 6 review facets, sentence-level quotes, dual-anchor inconsistencies & revisions, emit verify_audit.py.")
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
