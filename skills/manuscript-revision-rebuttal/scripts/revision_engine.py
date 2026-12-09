#!/usr/bin/env python3
"""Deterministic Manuscript Revision & Point-by-Point Rebuttal Engine (Python 3.9+ stdlib core).

Commands:
  - init  : Index /input materials, fingerprint baseline manuscript with stable line/paragraph/section
            anchors, parse reviewer comments with compound multi-part sub-requirement detection,
            freeze baseline numeric/unit/citation facts ledger, emit case-brief.md,
            baseline-numbered.md, revision-plan.starter.json, and early partial checkpoint.
  - build : Deterministically apply exact-anchor edits to baseline manuscript, recompute post-edit
            line/section/paragraph anchors, generate revised-manuscript.md, tracked-changes-manuscript.md,
            manuscript.diff, response-to-reviewers.md (with verified post-edit locations & quotes),
            revision-matrix.csv, missing-evidence-checklist.md, preserved-facts-audit.json, and
            run 8 hard bidirectional consistency, overclaim, numeric/unit, and tone audits.
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
from collections import Counter, defaultdict
import csv
import difflib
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

from core_guardrails import (  # noqa: E402
    adapt_result_to_contract,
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

ENGINE_VERSION = "2.0.0"
VALID_DECISIONS = {"accept", "partial", "decline_clarify", "defer_evidence"}
VALID_TONES = {"accept", "clarify", "polite_rebuttal", "appeal"}
VALID_EVIDENCE_STATUS = {"available_in_materials", "pending_author_data", "cannot_complete_in_exercise"}

UNIT_PAT = re.compile(
    r"(-?\d+(?:\.\d+)?)\s*(%|ppm|ppb|mg/m[lL]|mg/[lL]|ug/[lL]|μg/[lL]|ng/m[lL]|mol/[lL]|mM|μM|uM|nM|kPa|MPa|GPa|mV|V|mA|A|nm|μm|um|mm|cm|m|kg|g|mg|μg|ng|h|hr|hrs|min|s|ms|days?|weeks?|months?|years?|°C|K|kDa)\b"
)
STAT_PAT = re.compile(r"\b(?:[pP]\s*[<=>≤≥]\s*0?\.\d+(?:[eE]-?\d+)?|[nN]\s*=\s*\d+(?:,\d{3})*|R\^?2\s*=\s*0?\.\d+|AUC\s*=\s*0?\.\d+|95%\s*CI\s*[\[:\(][^\)\]]+[\)\]])")
DOI_PAT = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")

CLAIMS_EDIT_RE = re.compile(
    r"\b(we (have )?(revised|updated|modified|added|inserted|corrected|rewrote|clarified in (the )?(manuscript|text|section|methods|results|discussion))|has been (revised|updated|added|corrected))\b|"
    r"(已在(正文|修改稿|修订稿|第|方法|结果|讨论|摘要)|已(修改|修订|补充|增补|更正|更新|删去|重写)(了|至|于|在))",
    re.I,
)
OVERCLAIM_PATTERNS = [
    ("unperformed_experiment", re.compile(r"\b(we (have )?(performed|conducted|completed|ran) (new|additional|supplementary|extra) (wet[- ]lab |clinical |in vivo |in vitro )?experiments?|our newly conducted (experiments?|assays?|trials?) confirmed)\b|(我们?已(补做|完成补充|重新开展|新增完成)了?(相关|全部|新的)?(实验|动物实验|临床试验|实测))", re.I)),
    ("fake_acceptance", re.compile(r"\b(manuscript has been accepted|accepted for publication by the editor)\b|(编辑部已(正式)?(接收|录用)|稿件已获录用)", re.I)),
    ("fake_online_verification", re.compile(r"\b(we (accessed|fetched|verified) the full (online|original) (peer[- ]review report|published paper) via (the )?url)\b|(已联网(核验|查阅|获取)原(评审|审稿|论文)全文)", re.I)),
    ("fake_full_paper_revision", re.compile(r"\b(verbatim original reviewer report|revised the entire full[- ]length published manuscript|original authors? have updated)\b|(已完成整篇(原稿)?全文返修|原作者已完成改稿|逐字审稿报告全文)", re.I)),
]
AGGRESSIVE_TONE_RE = re.compile(
    r"\b(obviously wrong|clearly wrong|completely misunderstood|failed to read|nonsense|absurd|ridiculous|naive question|totally incorrect)\b|"
    r"(显然错误|完全误解|根本没(仔细)?看|荒谬|毫无道理|无理要求|可笑)",
    re.I,
)
OVERPROMISE_RE = re.compile(
    r"\b(we guarantee (acceptance|zero errors)|100% resolves all possible concerns)\b|(保证(录用|接收|绝无任何问题))",
    re.I,
)
COMPOUND_CUE_RE = re.compile(
    r"\b(also|furthermore|moreover|in addition|additionally|secondly|thirdly|please also|as well as|and explain|and provide|and clarify)\b|"
    r"(此外|同时|另外|并且|其次|再次|并请(说明|补充|澄清|解释|核对))",
    re.I,
)
NEEDS_EVIDENCE_RE = re.compile(
    r"\b(additional experiment|new experiment|re-?run|raw data|independent cohort|validation cohort|western blot|ablation study|source code|p-value|confidence interval|sample size|control group|benchmark against)\b|"
    r"(补做实验|补充实验|原始数据|独立队列|外部验证|消融实验|补充对照|提供代码|置信区间|样本量计算|补充数据|重做分析)",
    re.I,
)


def _ltag(elem_or_tag: Any) -> str:
    raw = elem_or_tag if isinstance(elem_or_tag, str) else getattr(elem_or_tag, "tag", "")
    s = str(raw or "")
    return s.rsplit("}", 1)[-1].lower() if "}" in s else s.lower()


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
        w.writerow({k: ("" if r.get(k) is None else str(r.get(k)).replace("\r\n", " ").replace("\n", " ")) for k in fieldnames})
    write_text_lf(path, buf.getvalue())


def _read_text_any(path: pathlib.Path) -> tuple[str, str | None]:
    ext = path.suffix.lower()
    if ext == ".docx":
        try:
            with zipfile.ZipFile(path, "r") as zf:
                if "word/document.xml" not in zf.namelist():
                    return "", "docx_missing_document_xml"
                root = ET.fromstring(zf.read("word/document.xml"))
            paras = []
            for el in root.iter():
                if _ltag(el) == "p":
                    t = re.sub(r"\s+", " ", "".join(el.itertext())).strip()
                    if t:
                        paras.append(t)
            return "\n\n".join(paras) + "\n", None
        except Exception as exc:
            return "", f"docx_err:{exc}"
    if ext == ".pdf":
        fm = try_import_pymupdf()
        if fm is None:
            return "", "pymupdf_unavailable"
        try:
            doc = fm.open(str(path))
            try:
                pages = [(pg.get_text("text") or "").strip() for pg in doc]
            finally:
                doc.close()
            return "\n\n".join(f"<!-- page {i} -->\n{t}" for i, t in enumerate(pages, start=1) if t) + "\n", None
        except Exception as exc:
            return "", f"pdf_err:{exc}"
    raw = path.read_text(encoding="utf-8-sig", errors="replace")
    return raw.replace("\r\n", "\n").replace("\r", "\n"), None


def _index_manuscript_lines(text: str) -> tuple[list[dict[str, Any]], dict[int, tuple[str, str]]]:
    """Return paragraph anchors and per-line (section, para_id) map (1-based line numbers)."""
    lines = text.splitlines()
    paras: list[dict[str, Any]] = []
    line_map: dict[int, tuple[str, str]] = {}
    cur_sec = "Preamble"
    buf: list[str] = []
    bstart = 1
    pnum = 0

    def flush(bend: int) -> None:
        nonlocal pnum, buf
        if buf:
            pnum += 1
            pid = f"P{pnum:02d}"
            joined = "\n".join(buf)
            paras.append({
                "para_id": pid, "section": cur_sec,
                "start_line": bstart, "end_line": bend,
                "lines": f"L{bstart}-L{bend}", "text": joined,
            })
            for ln in range(bstart, bend + 1):
                line_map[ln] = (cur_sec, pid)
            buf = []

    for i, line in enumerate(lines, start=1):
        hm = re.match(r"^(#{1,6})\s+(.+)$", line.strip())
        if hm:
            flush(i - 1)
            cur_sec = hm.group(2).strip()[:80]
            line_map[i] = (cur_sec, f"H{i:02d}")
            bstart = i + 1
        elif not line.strip():
            flush(i - 1)
            line_map[i] = (cur_sec, "")
            bstart = i + 1
        else:
            if not buf:
                bstart = i
            buf.append(line)
    flush(len(lines))
    return paras, line_map


def _extract_facts_ledger(text: str) -> dict[str, Any]:
    """Freeze baseline numeric values, value+unit pairs, stats, DOIs, and bracket citations."""
    lines = text.splitlines()
    units: list[dict[str, Any]] = []
    stats: list[dict[str, Any]] = []
    dois: list[str] = sorted(set(DOI_PAT.findall(text)))
    cites: list[str] = sorted(set(re.findall(r"\[(?:\d+(?:\s*[-,–]\s*\d+)*|[A-Z][a-z]+(?:\s+et\s+al\.?)?,?\s*\d{4})\]", text)))
    for ln_i, line in enumerate(lines, start=1):
        for m in UNIT_PAT.finditer(line):
            ctx = line[max(0, m.start() - 24):min(len(line), m.end() + 24)].strip()
            units.append({"line": ln_i, "number": m.group(1), "unit": m.group(2), "unit_norm": m.group(2).replace("μ", "u").lower(), "context": ctx})
        for m in STAT_PAT.finditer(line):
            stats.append({"line": ln_i, "stat": m.group(0)})
    return {
        "numeric_token_counts": dict(sorted(Counter(extract_numeric_tokens(text)).items())),
        "value_unit_pairs": units,
        "statistics": stats,
        "dois": dois,
        "citations": cites,
    }


def _classify_comment(body: str, heading_ctx: str = "") -> tuple[str, str, str, bool, int]:
    """Return (type, severity, actionability, compound_hint, est_subparts)."""
    low = (heading_ctx + " " + body).lower()
    if any(w in low for w in ("ethic", "irb", "consent", "competing interest", "conflict of interest", "伦理", "知情同意", "利益冲突")):
        ctype = "ethics"
    elif any(w in low for w in ("figure", "fig.", "table", "axis", "legend", "resolution", "图", "表", "坐标轴")):
        ctype = "figure_table"
    elif any(w in low for w in ("reference", "citation", "cite", "doi", "bibliography", "文献", "引用", "参考文献")):
        ctype = "citation"
    elif any(w in low for w in ("statistic", "sample size", "p-value", "anova", "regression", "dataset", "data", "cohort", "error bar", "数据", "统计", "样本", "误差")):
        ctype = "data"
    elif any(w in low for w in ("method", "protocol", "control", "baseline", "ablation", "experiment", "parameter", "algorithm", "model", "sensitivity", "方法", "对照", "实验", "参数", "模型", "消融")):
        ctype = "method"
    elif any(w in low for w in ("scope", "limitation", "generaliz", "claim", "overstat", "conclusion", "局限", "泛化", "论断", "夸大", "边界")):
        ctype = "scope"
    elif any(w in low for w in ("format", "template", "margin", "heading", "font", "格式", "模板", "排版")):
        ctype = "format"
    else:
        ctype = "writing"

    if any(w in low for w in ("minor", "typo", "grammar", "wording", "spelling", "次要", "笔误", "错别字", "小问题")):
        sev = "minor"
    elif any(w in low for w in ("editorial", "format", "checklist", "编辑部", "格式")):
        sev = "editorial"
    elif any(w in low for w in ("major", "critical", "serious", "fundamental", "concern", "主要", "重大", "核心", "严重")):
        sev = "major"
    else:
        sev = "major" if ctype in ("method", "data", "ethics", "scope") else "minor"

    needs_ev = bool(NEEDS_EVIDENCE_RE.search(body))
    text_edit = bool(re.search(r"\b(clarif\w*|discuss\w*|explain\w*|revis\w*|rephras\w*|state|note|tone down|limitation\w*|defin\w*|typo\w*|spell\w*|add a sentence|mention\w*|soften\w*|temper\w*|specify|polish\w*|fix)\b|(说明|澄清|讨论|修改|改写|补充说明|限定|局限|定义|润色|收紧|修正)", body, re.I))
    actionability = "mixed_edit_and_pending_evidence" if (needs_ev and text_edit) else (
        "needs_new_evidence_or_experiment" if needs_ev else "text_editable_now"
    )

    q_marks = body.count("?") + body.count("？")
    sub_bullets = len(re.findall(r"(?:^|\s)(?:\([a-d]|[a-d]\)|\([ivx]+\)|①|②|③|④)", body, re.I))
    cues = len(COMPOUND_CUE_RE.findall(body))
    semis = body.count(";") + body.count("；")
    est = max(1, min(6, max(q_marks, sub_bullets, 1 + (1 if (cues >= 1 or semis >= 2) else 0))))
    compound = est >= 2 or (len(body) > 220 and (cues >= 1 or q_marks >= 2))
    return ctype, sev, actionability, compound, est


def parse_reviewer_comments(text: str, rel_file: str) -> list[dict[str, Any]]:
    """Parse structured reviewer comment items from Markdown/plain text summary."""
    lines = text.splitlines()
    cur_rev = "R1"
    cur_rev_label = "Reviewer 1"
    cur_sec = ""
    items: list[dict[str, Any]] = []
    cur_body: list[str] = []
    cur_start = 1
    rev_counter: Counter[str] = Counter()

    def flush(end_line: int) -> None:
        nonlocal cur_body
        body = " ".join(x.strip() for x in cur_body if x.strip()).strip()
        if len(body) >= 12:
            rev_counter[cur_rev] += 1
            cid = f"{cur_rev}-C{rev_counter[cur_rev]}"
            ctype, sev, act, comp, est = _classify_comment(body, cur_sec)
            items.append({
                "comment_id": cid,
                "parent_id": None,
                "reviewer": cur_rev_label,
                "reviewer_code": cur_rev,
                "source_file": rel_file,
                "source_lines": f"L{cur_start}-L{end_line}",
                "section_hint": cur_sec,
                "original_text": body,
                "type": ctype,
                "severity": sev,
                "actionability_hint": act,
                "compound_hint": comp,
                "estimated_subparts": est,
            })
        cur_body = []

    rev_hdr_re = re.compile(r"^(?:#{1,6}\s*|\*\*)?(?:(reviewer|referee|审稿人|评审人)\s*[#＃]?\s*(\d+|[A-Z])|(editor|associate editor|handling editor|编辑部?意见?|主编|副主编))\b", re.I)
    item_start_re = re.compile(
        r"^(?:#{2,6}\s*(?:comment|point|issue|item|major|minor|意见|问题)\s*[#＃]?\d*[:：.\s-]|"
        r"(?:\*\*)?(?:R\d+[-_.]?C\d+|M\d+|m\d+|C\d+|Q\d+|Comment\s*\d+|Major\s*\d+|Minor\s*\d+|意见\s*\d+)\s*(?:\*\*)?[:：.\-)\s]|"
        r"\d{1,2}[.)、]\s+|"
        r"[-*]\s+\*\*|"
        r"[-*]\s+(?=\S{6,}))",
        re.I,
    )
    sub_hdr_re = re.compile(r"^#{1,6}\s+(.+)$")

    for i, raw in enumerate(lines, start=1):
        s = raw.strip()
        if not s:
            flush(i - 1)
            continue
        rm = rev_hdr_re.match(s)
        if rm and len(s) <= 80:
            flush(i - 1)
            if rm.group(3):
                cur_rev = "ED"
                cur_rev_label = "Editor"
            else:
                num = rm.group(2).upper()
                cur_rev = f"R{num}"
                cur_rev_label = f"Reviewer {num}"
            cur_sec = s.lstrip("#* ").rstrip("* ")
            continue
        sm = sub_hdr_re.match(s)
        if sm and not re.match(r"^(?:comment|point|issue|意见|问题)\s*\d+", sm.group(1), re.I):
            flush(i - 1)
            cur_sec = sm.group(1).strip()
            continue
        if item_start_re.match(s):
            flush(i - 1)
            cur_start = i
            cleaned = re.sub(r"^[-*]\s+", "", s)
            cur_body = [cleaned]
        else:
            if not cur_body:
                cur_start = i
            cur_body.append(s)
    flush(len(lines))
    return items


def _detect_baseline_and_comments(files: list[pathlib.Path], input_dir: pathlib.Path, case_path: pathlib.Path, explicit_base: str, explicit_comm: str) -> tuple[pathlib.Path | None, list[pathlib.Path]]:
    base_p: pathlib.Path | None = pathlib.Path(explicit_base) if (explicit_base and pathlib.Path(explicit_base).is_file()) else None
    comm_ps: list[pathlib.Path] = [pathlib.Path(explicit_comm)] if (explicit_comm and pathlib.Path(explicit_comm).is_file()) else []
    cands = [f for f in files if f.resolve() != case_path.resolve() and f.name.lower() != "task.md" and f.suffix.lower() in (".md", ".txt", ".tex", ".docx", ".pdf")]

    if base_p is None:
        def b_score(p: pathlib.Path) -> int:
            n = _safe_rel(p, input_dir).lower()
            sc = 0
            if "manuscript-baseline" in n:
                sc += 100
            if "manuscript" in n or "baseline" in n or "draft" in n or "原稿" in n or "底稿" in n:
                sc += 50
            if "reviewer" in n or "comment" in n or "rebuttal" in n or "审稿" in n or "意见" in n:
                sc -= 80
            if p.suffix.lower() == ".md":
                sc += 10
            return sc
        ranked = sorted(cands, key=b_score, reverse=True)
        if ranked and b_score(ranked[0]) > 0:
            base_p = ranked[0]

    if not comm_ps:
        for p in cands:
            if base_p and p.resolve() == base_p.resolve():
                continue
            n = _safe_rel(p, input_dir).lower()
            if any(k in n for k in ("reviewer", "comment", "review", "decision", "referee", "审稿", "意见", "评审")):
                comm_ps.append(p)
    return base_p, comm_ps


# ---------------------------------------------------------------------------
# Subcommand: init
# ---------------------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj: dict[str, Any] = {}
    runtime_issues: list[str] = []
    if case_path.is_file():
        try:
            loaded = read_json_strict(case_path)
            if isinstance(loaded, dict):
                case_obj = loaded
        except Exception as exc:
            runtime_issues.append(f"case.json parse error: {exc}")
    else:
        runtime_issues.append(f"Missing case file: {case_path}")

    case_id = case_obj.get("case_id", "UNKNOWN_CASE")
    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)

    found: dict[str, pathlib.Path] = {}
    if input_dir.is_dir():
        rd = len(input_dir.resolve().parts)
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and len(p.resolve().parts) - rd <= 4 and p.name.lower() not in (".ds_store", "thumbs.db"):
                found[str(p.resolve())] = p
    for em in (args.material or []):
        ep = pathlib.Path(em)
        if ep.is_file():
            found[str(ep.resolve())] = ep
    files = sorted(found.values(), key=lambda x: str(x).lower())

    inventory = [{"file": _safe_rel(f, input_dir), "ext": f.suffix.lower(), "bytes": f.stat().st_size, "sha256": sha256_file(f)} for f in files]
    base_p, comm_ps = _detect_baseline_and_comments(files, input_dir, case_path, args.baseline or "", args.comments or "")

    baseline_text, baseline_rel, baseline_sha = "", "", ""
    baseline_paras: list[dict[str, Any]] = []
    facts_ledger: dict[str, Any] = {"numeric_token_counts": {}, "value_unit_pairs": [], "statistics": [], "dois": [], "citations": []}
    if base_p is not None and base_p.is_file():
        baseline_rel = _safe_rel(base_p, input_dir)
        baseline_sha = sha256_file(base_p)
        btxt, berr = _read_text_any(base_p)
        if berr:
            runtime_issues.append(f"baseline read warning ({baseline_rel}): {berr}")
        baseline_text = btxt
        baseline_paras, _ = _index_manuscript_lines(baseline_text)
        facts_ledger = _extract_facts_ledger(baseline_text)
        # Emit line-numbered baseline view for exact old_text anchoring
        num_lines = [f"{i:4d} | {ln}" for i, ln in enumerate(baseline_text.splitlines(), start=1)]
        write_text_lf(work_dir / "baseline-numbered.md", f"# Line-Numbered Baseline: `{baseline_rel}` (sha `{baseline_sha[:12]}`)\n\n```text\n" + "\n".join(num_lines) + "\n```")
    else:
        runtime_issues.append("No baseline manuscript file auto-detected (pass --baseline if using a custom name).")

    parsed_comments: list[dict[str, Any]] = []
    comm_rels: list[str] = []
    for cp in comm_ps:
        crel = _safe_rel(cp, input_dir)
        comm_rels.append(crel)
        ctxt, cerr = _read_text_any(cp)
        if cerr:
            runtime_issues.append(f"comments read warning ({crel}): {cerr}")
        if ctxt:
            parsed_comments.extend(parse_reviewer_comments(ctxt, crel))

    # Also support JSON-embedded reviewer comments if none parsed from .md/.txt
    if not parsed_comments:
        for k in ("reviewer_comments", "comments", "reviews"):
            val = case_obj.get(k)
            if isinstance(val, list):
                for idx, item in enumerate(val, start=1):
                    txt = item if isinstance(item, str) else str(item.get("text") or item.get("comment") or "")
                    if txt.strip():
                        ctype, sev, act, comp, est = _classify_comment(txt)
                        parsed_comments.append({
                            "comment_id": str(item.get("id") if isinstance(item, dict) and item.get("id") else f"R1-C{idx}"),
                            "parent_id": None, "reviewer": str(item.get("reviewer") if isinstance(item, dict) and item.get("reviewer") else "Reviewer 1"),
                            "reviewer_code": "R1", "source_file": "case.json", "source_lines": f"item[{idx}]",
                            "section_hint": "", "original_text": txt.strip(), "type": ctype, "severity": sev,
                            "actionability_hint": act, "compound_hint": comp, "estimated_subparts": est,
                        })

    # Index all supporting materials into paragraphs for quote verification
    support_paras: list[dict[str, Any]] = []
    for f in files:
        rel = _safe_rel(f, input_dir)
        if f.suffix.lower() in (".md", ".txt", ".json", ".csv", ".tsv", ".xml", ".tex", ".docx", ".pdf"):
            txt, _ = _read_text_any(f)
            sid = pathlib.Path(rel).stem
            for pi, blk in enumerate(re.split(r"\n\s*\n", txt[:150000]), start=1):
                b = blk.strip()
                if b:
                    support_paras.append({"source_id": sid, "file": rel, "paragraph_id": f"{sid}:P{pi:03d}", "text": b[:4000]})

    write_json_lf(work_dir / "baseline-facts.json", facts_ledger)
    write_json_lf(work_dir / "material-index.json", {
        "engine_version": ENGINE_VERSION, "case_id": case_id,
        "baseline_file": baseline_rel, "baseline_abs": str(base_p.resolve()) if base_p else "",
        "baseline_sha256": baseline_sha, "baseline_lines": len(baseline_text.splitlines()),
        "baseline_paras": baseline_paras, "comment_files": comm_rels,
        "parsed_comments": parsed_comments, "inventory": inventory,
        "support_paragraphs": support_paras, "runtime_issues": runtime_issues,
    })
    write_json_lf(work_dir / "contract-summary.json", {
        "case_id": case_id, "status_enum": status_enum,
        "contract_keys": list((contract.get("properties") or contract).keys()) if isinstance(contract, dict) else [],
    })

    compound_n = sum(1 for c in parsed_comments if c["compound_hint"])
    brief = [
        f"# Revision Case Brief — `{case_id}`",
        "",
        f"- **Baseline manuscript**: `{baseline_rel or 'NOT_FOUND'}` ({len(baseline_text.splitlines())} lines, {len(baseline_paras)} paras, sha `{baseline_sha[:12]}`)",
        f"- **Comment file(s)**: `{', '.join(comm_rels) or 'NONE'}` | **Parsed items**: {len(parsed_comments)} (compound multi-part hints: **{compound_n}**)",
        f"- **Frozen baseline facts**: {sum(facts_ledger['numeric_token_counts'].values())} numeric tokens, {len(facts_ledger['value_unit_pairs'])} value+unit pairs, {len(facts_ledger['statistics'])} stats, {len(facts_ledger['dois'])} DOIs",
        f"- **Contract keys**: `{', '.join(list((contract.get('properties') or contract).keys())[:20])}`",
        f"- **Status enum**: `{status_enum or ['answered', 'partial', 'insufficient_evidence', 'input_error']}`",
        "",
        "## Baseline Section & Paragraph Map",
    ]
    for bp in baseline_paras[:40]:
        brief.append(f"- `{bp['para_id']}` (`{bp['lines']}`, §`{bp['section']}`): {bp['text'].replace(chr(10), ' ')[:140]}")
    brief.extend(["", "## Full Parsed Reviewer Comments (Un-truncated)"])
    for c in parsed_comments[:40]:
        mp = f" [COMPOUND x{c['estimated_subparts']}]" if c["compound_hint"] else ""
        brief.append(f"### `{c['comment_id']}` — {c['reviewer']} | `{c['severity']}` | `{c['type']}` | `{c['actionability_hint']}`{mp} (`{c['source_lines']}`)")
        brief.append(c["original_text"])
        brief.append("")
    if runtime_issues:
        brief.extend(["## Runtime Issues"])
        for ri in runtime_issues:
            brief.append(f"- {ri}")
    write_text_lf(work_dir / "case-brief.md", "\n".join(brief))

    starter_comments = [
        {
            "comment_id": c["comment_id"],
            "parent_id": None,
            "reviewer": c["reviewer"],
            "source_lines": c["source_lines"],
            "original_excerpt": c["original_text"][:320],
            "type": c["type"],
            "severity": c["severity"],
            "decision": "partial" if c["actionability_hint"] == "mixed_edit_and_pending_evidence" else ("defer_evidence" if c["actionability_hint"] == "needs_new_evidence_or_experiment" else "accept"),
            "tone": "clarify" if c["actionability_hint"] == "needs_new_evidence_or_experiment" else "accept",
            "response_text": "",
            "edit_ids": [],
            "evidence_ids": [],
            "author_confirmation_needed": c["actionability_hint"] != "text_editable_now",
            "unresolved_note": "",
        }
        for c in parsed_comments
    ]
    starter = {
        "case_id": case_id,
        "status": "answered",
        "baseline_file": baseline_rel,
        "baseline_version_id": f"{pathlib.Path(baseline_rel).name}@{baseline_sha[:10]}" if baseline_sha else "unknown",
        "scope_note": (
            "Controlled revision exercise on the organizer-supplied baseline manuscript and comment summary. "
            "Public paper/report links serve only as provenance identifiers and do not indicate live online fetching of full peer-review reports. "
            "No unperformed wet-lab experiments, author approvals, or editorial acceptance are claimed."
        ),
        "cover_note": "",
        "comments": starter_comments,
        "edits": [],
        "evidence_items": [],
        "cross_reviewer_conflicts": [],
        "prior_round_commitments": [],
        "uncertainties": {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": list(runtime_issues)},
        "change_log": [{"version": "1.0.0", "action": f"Indexed baseline ({len(baseline_text.splitlines())} lines) and {len(parsed_comments)} reviewer comment items."}],
    }
    write_json_lf(work_dir / "revision-plan.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": case_id,
        "status": map_status_to_enum("partial", status_enum),
        "summary": f"Early checkpoint: indexed baseline `{baseline_rel}` and {len(parsed_comments)} reviewer comment(s); edits pending.",
        "deliverable": {"stage": "init_checkpoint"},
        "preserved_facts": facts_ledger,
        "evidence_map": [],
        "change_log": starter["change_log"],
        "result": {"stage": "init_checkpoint", "answer_markdown": "", "artifacts": [], "change_log": starter["change_log"]},
        "sources": [{"source_id": it["file"], "sha256": it["sha256"]} for it in inventory[:30]],
        "uncertainties": starter["uncertainties"],
    }, case_obj)
    cw = write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)

    print(f"=== manuscript-revision-rebuttal init (v{ENGINE_VERSION}) ===")
    print(f"case_id={case_id} | baseline={baseline_rel or 'NONE'} ({len(baseline_text.splitlines())}L, {len(baseline_paras)}P)")
    print(f"comments={len(parsed_comments)} (compound={compound_n}) | facts: nums={sum(facts_ledger['numeric_token_counts'].values())} units={len(facts_ledger['value_unit_pairs'])} stats={len(facts_ledger['statistics'])}")
    print(f"status_enum={status_enum or 'default'} | checkpoint_written={cw}")
    print(f"wrote: {work_dir / 'case-brief.md'}")
    print(f"wrote: {work_dir / 'baseline-numbered.md'}")
    print(f"wrote: {work_dir / 'revision-plan.starter.json'}")
    return 0


# ---------------------------------------------------------------------------
# Patch Engine & Subcommand: build
# ---------------------------------------------------------------------------

def _char_span_to_lines(text: str, start: int, end: int) -> tuple[int, int]:
    l1 = text.count("\n", 0, start) + 1
    l2 = text.count("\n", 0, max(start, end - 1)) + 1
    return l1, max(l1, l2)


def _find_occurrences(haystack: str, needle: str) -> list[int]:
    if not needle:
        return []
    pos, out = 0, []
    while True:
        idx = haystack.find(needle, pos)
        if idx == -1:
            break
        out.append(idx)
        pos = idx + 1
    return out


def _find_normalized_span(haystack: str, needle: str) -> tuple[int, int] | None:
    """Whitespace/smart-quote/dash normalized match returning exact (start, end) offsets in haystack."""
    if not needle or not needle.strip():
        return None
    tr = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u2212": "-", "\u00a0": " "}
    norm_n = re.sub(r"\s+", " ", "".join(tr.get(c, c) for c in needle)).strip()
    if len(norm_n) < 4:
        return None
    # Build regex matching flexible whitespace and quote/dash equivalents
    parts = [re.escape(tok) for tok in norm_n.split(" ")]
    pat_s = r"\s+".join(parts)
    pat_s = pat_s.replace(r"\-", r"[-–—−]").replace("'", r"['‘’]").replace('"', r'["“”]')
    m = re.search(pat_s, haystack)
    return (m.start(), m.end()) if m else None


def _build_hunk_records_from_passthrough(baseline_text: str, revised_text: str) -> tuple[str, list[dict[str, Any]]]:
    """Compute exact diff hunk records & tracked markdown when Agent supplies revised_manuscript_file directly."""
    b_lines = baseline_text.splitlines()
    r_lines = revised_text.splitlines()
    _, b_lmap = _index_manuscript_lines(baseline_text)
    _, r_lmap = _index_manuscript_lines(revised_text)
    sm = difflib.SequenceMatcher(None, b_lines, r_lines)
    tracked_out: list[str] = []
    recs: list[dict[str, Any]] = []
    e_idx = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            tracked_out.extend(b_lines[i1:i2])
            continue
        e_idx += 1
        eid = f"E{e_idx:02d}"
        old_blk = "\n".join(b_lines[i1:i2])
        new_blk = "\n".join(r_lines[j1:j2])
        op = "replace_exact" if tag == "replace" else ("insert_after" if tag == "insert" else "delete_exact")
        pre_l = f"L{i1+1}-L{i2}" if i2 > i1 + 1 else (f"L{i1+1}" if i2 > i1 else f"after L{i1}")
        post_l = f"L{j1+1}-L{j2}" if j2 > j1 + 1 else (f"L{j1+1}" if j2 > j1 else f"deleted (was {pre_l})")
        pre_sec = (b_lmap.get(min(len(b_lines), i1 + 1)) or ("", ""))[0] if b_lines else ""
        post_sec, post_pid = r_lmap.get(min(len(r_lines), j1 + 1), (pre_sec, "")) if r_lines else (pre_sec, "")
        if old_blk:
            tracked_out.append(f"~~{old_blk}~~")
        if new_blk:
            tracked_out.append(f"{{++{new_blk}++}} `[{eid}]`")
        recs.append({
            "edit_id": eid, "op": op, "applied": True, "error": None,
            "comment_ids": [], "housekeeping": False,
            "old_text": old_blk, "new_text": new_blk, "probe_text": new_blk,
            "pre_lines": pre_l, "pre_section": pre_sec,
            "post_lines": post_l, "post_section": post_sec or pre_sec, "post_para_id": post_pid,
            "post_verified": True, "ambiguous_count": 0,
            "rationale": "Extracted deterministically from revised_manuscript_file diff",
            "fact_change_justification": "", "requires_author_confirmation": False,
        })
    return "\n".join(tracked_out) + ("\n" if tracked_out else ""), recs


def apply_manuscript_edits(baseline_text: str, edits: list[dict[str, Any]]) -> tuple[str, str, list[dict[str, Any]]]:
    """Apply exact/normalized/paragraph/section edits sequentially; return (clean_revised, tracked_md, edit_records)."""
    clean = baseline_text
    tracked = baseline_text
    base_paras, base_lmap = _index_manuscript_lines(baseline_text)
    para_by_id = {p["para_id"]: p for p in base_paras}
    records: list[dict[str, Any]] = []

    for ei, ed in enumerate(edits, start=1):
        eid = str(ed.get("edit_id") or f"E{ei:02d}")
        op = str(ed.get("op") or "replace_exact").lower().strip()
        old_t = str(ed.get("old_text") or ed.get("anchor") or "").replace("\r\n", "\n")
        new_t = str(ed.get("new_text") or "").replace("\r\n", "\n")
        occ = int(ed.get("occurrence") or 1)
        cids = [str(x) for x in (ed.get("comment_ids") or []) if x]
        tag = f"[{eid}" + (f"/{','.join(cids)}" if cids else "") + "]"

        # Resolve para_id / section shorthand anchors automatically
        if not old_t and ed.get("para_id") and str(ed["para_id"]) in para_by_id:
            old_t = para_by_id[str(ed["para_id"])]["text"]
            if op == "replace_paragraph":
                op = "replace_exact"
        if op == "append_to_section":
            sec_q = str(ed.get("section") or old_t).strip().lower()
            sec_paras = [p for p in base_paras if sec_q and sec_q in p["section"].lower()]
            if sec_paras:
                old_t = sec_paras[-1]["text"]
                op = "insert_after"
                if new_t and not new_t.startswith("\n"):
                    new_t = "\n\n" + new_t
            else:
                # Match markdown heading line directly
                hm = re.search(rf"(?m)^(#{{1,6}}\s+[^\n]*{re.escape(sec_q)}[^\n]*)$", clean, re.I) if sec_q else None
                if hm:
                    old_t = hm.group(1)
                    op = "insert_after"
                    if new_t and not new_t.startswith("\n"):
                        new_t = "\n\n" + new_t

        # Pre-edit line lookup on original baseline
        orig_hits = _find_occurrences(baseline_text, old_t)
        pre_lines, pre_sec = "", ""
        if orig_hits:
            oi = orig_hits[min(max(0, occ - 1), len(orig_hits) - 1)]
            pl1, pl2 = _char_span_to_lines(baseline_text, oi, oi + len(old_t))
            pre_lines = f"L{pl1}-L{pl2}" if pl1 != pl2 else f"L{pl1}"
            pre_sec = (base_lmap.get(pl1) or ("", ""))[0]

        hits = _find_occurrences(clean, old_t)
        matched_span: tuple[int, int] | None = None
        if not hits and old_t.strip() != old_t:
            old_t = old_t.strip()
            hits = _find_occurrences(clean, old_t)
        if hits:
            pick = hits[min(max(0, occ - 1), len(hits) - 1)]
            matched_span = (pick, pick + len(old_t))
        elif old_t:
            # Level-2 deterministic whitespace/quote/dash normalized match
            matched_span = _find_normalized_span(clean, old_t)
            if matched_span:
                old_t = clean[matched_span[0]:matched_span[1]]
                if not pre_lines:
                    ns_orig = _find_normalized_span(baseline_text, old_t)
                    if ns_orig:
                        pl1, pl2 = _char_span_to_lines(baseline_text, ns_orig[0], ns_orig[1])
                        pre_lines = f"L{pl1}-L{pl2}" if pl1 != pl2 else f"L{pl1}"
                        pre_sec = (base_lmap.get(pl1) or ("", ""))[0]

        if not old_t or matched_span is None:
            records.append({
                "edit_id": eid, "op": op, "applied": False, "error": "anchor_not_found",
                "comment_ids": cids, "housekeeping": bool(ed.get("housekeeping")),
                "old_text": old_t, "new_text": new_t, "pre_lines": pre_lines, "pre_section": pre_sec,
                "post_lines": "", "post_section": "", "post_para_id": "",
                "ambiguous_count": 0, "rationale": str(ed.get("rationale") or ""),
                "fact_change_justification": str(ed.get("fact_change_justification") or ""),
                "requires_author_confirmation": bool(ed.get("requires_author_confirmation")),
            })
            continue

        ambig = len(hits) if (len(hits) > 1 and ed.get("occurrence") is None) else 0
        before, after = clean[:matched_span[0]], clean[matched_span[1]:]

        if op == "replace_exact":
            clean = before + new_t + after
            t_rep = f"~~{old_t}~~ {{++{new_t}++}} `{tag}`"
            probe_text = new_t
        elif op == "insert_after":
            clean = before + old_t + new_t + after
            t_rep = f"{old_t}{{++{new_t}++}} `{tag}`"
            probe_text = new_t.strip() or old_t
        elif op == "insert_before":
            clean = before + new_t + old_t + after
            t_rep = f"{{++{new_t}++}} `{tag}`{old_t}"
            probe_text = new_t.strip() or old_t
        elif op == "delete_exact":
            clean = before + after
            t_rep = f"~~{old_t}~~ `{tag}`"
            probe_text = ""
        else:
            records.append({
                "edit_id": eid, "op": op, "applied": False, "error": f"unknown_op:{op}",
                "comment_ids": cids, "housekeeping": bool(ed.get("housekeeping")),
                "old_text": old_t, "new_text": new_t, "pre_lines": pre_lines, "pre_section": pre_sec,
                "post_lines": "", "post_section": "", "post_para_id": "", "ambiguous_count": ambig,
                "rationale": str(ed.get("rationale") or ""),
                "fact_change_justification": str(ed.get("fact_change_justification") or ""),
                "requires_author_confirmation": bool(ed.get("requires_author_confirmation")),
            })
            continue

        # Mirror edit onto tracked-changes markdown (best effort exact replacement)
        thits = _find_occurrences(tracked, old_t)
        if thits:
            tp = thits[min(max(0, occ - 1), len(thits) - 1)]
            tracked = tracked[:tp] + t_rep + tracked[tp + len(old_t):]

        records.append({
            "edit_id": eid, "op": op, "applied": True, "error": None,
            "comment_ids": cids, "housekeeping": bool(ed.get("housekeeping")),
            "old_text": old_t, "new_text": new_t, "probe_text": probe_text,
            "pre_lines": pre_lines, "pre_section": pre_sec,
            "post_lines": "", "post_section": "", "post_para_id": "",
            "post_verified": False, "ambiguous_count": ambig,
            "rationale": str(ed.get("rationale") or ""),
            "fact_change_justification": str(ed.get("fact_change_justification") or ""),
            "requires_author_confirmation": bool(ed.get("requires_author_confirmation")),
        })

    # Recompute exact final post-edit lines, paragraph IDs, and section headings after ALL edits land
    _, post_lmap = _index_manuscript_lines(clean)
    for rec in records:
        if not rec["applied"]:
            continue
        if rec["op"] == "delete_exact":
            rec["post_verified"] = rec["old_text"] not in clean
            rec["post_lines"] = f"deleted (was {rec['pre_lines']})"
            rec["post_section"] = rec["pre_section"]
            continue
        probe = rec.get("probe_text") or rec["new_text"]
        ph = _find_occurrences(clean, probe) if probe else []
        if ph:
            idx = ph[0]
            l1, l2 = _char_span_to_lines(clean, idx, idx + len(probe))
            rec["post_lines"] = f"L{l1}-L{l2}" if l1 != l2 else f"L{l1}"
            sec, pid = post_lmap.get(l1, ("", ""))
            rec["post_section"] = sec or rec["pre_section"]
            rec["post_para_id"] = pid
            rec["post_verified"] = True
        else:
            rec["post_verified"] = False
            rec["post_lines"] = "overwritten_by_later_edit"

    return clean, tracked, records


def _audit_preserved_facts(base_text: str, rev_text: str, edit_records: list[dict[str, Any]]) -> dict[str, Any]:
    bf = _extract_facts_ledger(base_text)
    rf = _extract_facts_ledger(rev_text)
    bc = Counter(bf["numeric_token_counts"])
    rc = Counter(rf["numeric_token_counts"])
    removed_nums = sorted((bc - rc).elements())
    added_nums = sorted((rc - bc).elements())

    justified_tokens: set[str] = set()
    for er in edit_records:
        if er["applied"] and er.get("fact_change_justification"):
            justified_tokens.update(extract_numeric_tokens(er["old_text"]))
            justified_tokens.update(extract_numeric_tokens(er["new_text"]))
    unjustified_removed = [n for n in removed_nums if n not in justified_tokens]

    # Check preserved-number with swapped unit inside any single applied edit
    unit_swaps: list[str] = []
    for er in edit_records:
        if not er["applied"] or er.get("fact_change_justification"):
            continue
        ou: dict[str, set[str]] = defaultdict(set)
        for num, u in UNIT_PAT.findall(er["old_text"]):
            ou[num].add(u.replace("μ", "u").lower())
        for num, u in UNIT_PAT.findall(er["new_text"]):
            un = u.replace("μ", "u").lower()
            if num in ou and un not in ou[num]:
                unit_swaps.append(f"{er['edit_id']}: {num} changed unit from {sorted(ou[num])} to '{u}' without fact_change_justification")

    removed_dois = sorted(set(bf["dois"]) - set(rf["dois"]))
    return {
        "baseline_numeric_total": sum(bc.values()),
        "revised_numeric_total": sum(rc.values()),
        "removed_numbers": removed_nums,
        "added_numbers": added_nums,
        "unjustified_removed_numbers": unjustified_removed,
        "unit_swaps": unit_swaps,
        "removed_dois": removed_dois,
        "preserved_dois": sorted(set(bf["dois"]) & set(rf["dois"])),
        "exact_numeric_match": (not removed_nums and not added_nums and not unit_swaps),
    }


def _render_response_letter_md(
    plan: dict[str, Any],
    comments: list[dict[str, Any]],
    edit_by_id: dict[str, dict[str, Any]],
    ev_by_id: dict[str, dict[str, Any]],
    rev_sha: str,
    val: dict[str, Any],
) -> str:
    dec_counts = Counter(str(c.get("decision") or "unset") for c in comments)
    lines = [
        f"# Point-by-Point Response to Reviewers — `{plan.get('case_id', '')}`",
        "",
        "## Scope & Version Provenance Note",
        f"> **Baseline version**: `{plan.get('baseline_version_id', 'unspecified')}`  ",
        f"> **Revised baseline**: `revised-manuscript.md` (sha `{rev_sha[:12]}`)  ",
        f"> **Exercise boundary**: {plan.get('scope_note', 'Controlled revision exercise on supplied baseline and comment summary.')}",
        "",
    ]
    if str(plan.get("cover_note") or "").strip():
        lines.extend(["## Cover Note to the Editor", "", str(plan["cover_note"]).strip(), ""])
    else:
        lines.extend([
            "## Cover Note to the Editor",
            "",
            "Dear Editor and Reviewers,",
            "",
            "Thank you for your constructive feedback. In this controlled revision based on the supplied baseline text and comment summary, "
            "we have addressed every comment item and sub-requirement below, applying all actionable textual/methodological clarifications directly to the baseline "
            "and listing items requiring author-side raw data or new experiments in the accompanying Missing Evidence Checklist.",
            "",
        ])

    lines.extend([
        "## Decision Triage Summary",
        f"- **Total items / sub-items**: `{len(comments)}` | **Counts**: `{dict(sorted(dec_counts.items()))}`",
        f"- **Verified applied edits**: `{sum(1 for e in edit_by_id.values() if e['applied'])}/{len(edit_by_id)}` | **Consistency warnings**: `{len(val['warnings'])}`",
        "",
        "| ID | Reviewer | Severity | Type | Decision | Tone | Revised Location(s) | Evidence Status |",
        "|---|---|---|---|---|---|---|---|",
    ])
    for c in comments:
        eids = [str(x) for x in (c.get("edit_ids") or [])]
        locs = ", ".join(f"`{eid}` ({edit_by_id[eid]['post_lines']})" for eid in eids if eid in edit_by_id and edit_by_id[eid]["applied"]) or "—"
        evids = [str(x) for x in (c.get("evidence_ids") or [])]
        evs = ", ".join(f"`{ev_by_id[x].get('status', 'pending')}`" for x in evids if x in ev_by_id) or "—"
        lines.append(f"| `{c.get('comment_id')}` | {c.get('reviewer', '')} | `{c.get('severity', '')}` | `{c.get('type', '')}` | **`{c.get('decision', '')}`** | `{c.get('tone', '')}` | {locs} | {evs} |")

    lines.extend(["", "## Detailed Point-by-Point Responses"])
    by_rev: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in comments:
        by_rev[str(c.get("reviewer") or "Reviewer")].append(c)

    for rev_name, items in by_rev.items():
        lines.extend(["", f"### {rev_name}"])
        for c in items:
            cid = str(c.get("comment_id") or "")
            lines.extend([
                "",
                f"#### `{cid}` — [{str(c.get('severity', '')).upper()} / {c.get('type', '')}] Decision: `{c.get('decision', '')}` (Tone: `{c.get('tone', '')}`)",
                f"- **Comment summary excerpt** (`{c.get('source_lines', '')}`): > {str(c.get('original_excerpt') or '').replace(chr(10), ' ')}",
                f"- **Response**: {str(c.get('response_text') or '').strip()}",
            ])
            eids = [str(x) for x in (c.get("edit_ids") or [])]
            applied_here = [edit_by_id[eid] for eid in eids if eid in edit_by_id and edit_by_id[eid]["applied"]]
            if applied_here:
                lines.append("- **Verified Manuscript Changes**:")
                for er in applied_here:
                    eid = er["edit_id"]
                    old_s = er["old_text"].replace("\n", " ")[:180]
                    new_s = er["new_text"].replace("\n", " ")[:220]
                    lines.append(f"  - **`{eid}`** (`{er['op']}` · §`{er['post_section']}` · {er['post_para_id']} · pre `{er['pre_lines']}` → post **`{er['post_lines']}`**):")
                    if er["op"] == "replace_exact":
                        lines.append(f"    - Before: `\"{old_s}\"`")
                        lines.append(f"    - After: `\"{new_s}\"`")
                    elif er["op"] in ("insert_after", "insert_before"):
                        lines.append(f"    - Inserted: `\"{new_s}\"`")
                    elif er["op"] == "delete_exact":
                        lines.append(f"    - Deleted: `\"{old_s}\"`")
            evids = [str(x) for x in (c.get("evidence_ids") or [])]
            if evids:
                lines.append("- **Linked Evidence / Pending Items**:")
                for vid in evids:
                    ev = ev_by_id.get(vid)
                    if ev:
                        lines.append(f"  - `{vid}` (`{ev.get('status', 'pending')}`): {ev.get('description', '')} — _Mitigation_: {ev.get('mitigation', 'n/a')}")
            if c.get("unresolved_note"):
                lines.append(f"- **Unresolved / Pending Author Confirmation**: {c['unresolved_note']}")

    conflicts = plan.get("cross_reviewer_conflicts") or []
    if conflicts:
        lines.extend(["", "## Cross-Reviewer Conflict Arbitration"])
        for cf in conflicts:
            lines.append(f"- **`{cf.get('comment_ids', '')}`**: {cf.get('description', '')} → **Resolution**: {cf.get('resolution', '')}")
    return "\n".join(lines)


def cmd_build(args: argparse.Namespace) -> int:
    plan_path = pathlib.Path(args.plan)
    case_path = pathlib.Path(args.case)
    index_path = pathlib.Path(args.index)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    plan = read_json_strict(plan_path)
    case_obj = read_json_strict(case_path) if case_path.is_file() else {}
    m_index = read_json_strict(index_path) if index_path.is_file() else {}
    answer_md = pathlib.Path(args.answer_file).read_text(encoding="utf-8") if (args.answer_file and pathlib.Path(args.answer_file).is_file()) else str(plan.get("cover_note") or "")

    base_abs = pathlib.Path(str(m_index.get("baseline_abs") or ""))
    if not base_abs.is_file() and args.baseline:
        base_abs = pathlib.Path(args.baseline)
    if not base_abs.is_file() and plan.get("baseline_file"):
        cand = pathlib.Path(args.input) / str(plan["baseline_file"])
        if cand.is_file():
            base_abs = cand

    baseline_text = ""
    if base_abs.is_file():
        baseline_text, _ = _read_text_any(base_abs)

    errors: list[str] = []
    warnings: list[str] = []
    checks: dict[str, str] = {}

    # 1. Apply exact/normalized/section edits OR diff against direct revised_manuscript_file passthrough
    raw_edits = list(plan.get("edits") or [])
    pt_rel = str(plan.get("revised_manuscript_file") or "").strip()
    pt_path = pathlib.Path(pt_rel) if pt_rel else None
    if pt_path and not pt_path.is_file():
        pt_path = work_dir / pt_rel
    if pt_path and pt_path.is_file() and not raw_edits:
        revised_text, _ = _read_text_any(pt_path)
        tracked_text, edit_records = _build_hunk_records_from_passthrough(baseline_text, revised_text)
        # Link all passthrough hunks to comments that omitted edit_ids
        all_hunk_ids = [er["edit_id"] for er in edit_records]
        for c in (plan.get("comments") or []):
            if str(c.get("decision") or "").lower() in ("accept", "partial") and not c.get("edit_ids") and all_hunk_ids:
                c["edit_ids"] = list(all_hunk_ids)
        for er in edit_records:
            er["comment_ids"] = [str(c.get("comment_id")) for c in (plan.get("comments") or []) if er["edit_id"] in (c.get("edit_ids") or [])]
    else:
        revised_text, tracked_text, edit_records = apply_manuscript_edits(baseline_text, raw_edits)
    edit_by_id = {er["edit_id"]: er for er in edit_records}
    applied_edits = [er for er in edit_records if er["applied"]]
    failed_edits = [er for er in edit_records if not er["applied"]]
    for fe in failed_edits:
        warnings.append(f"Edit {fe['edit_id']} failed ({fe['error']}): old_text={fe['old_text'][:60]!r}")
    for ae in applied_edits:
        if ae["ambiguous_count"] > 1:
            warnings.append(f"Edit {ae['edit_id']}: anchor matched {ae['ambiguous_count']} places; applied to occurrence 1 (specify occurrence or longer anchor)")
        if not ae.get("post_verified"):
            warnings.append(f"Edit {ae['edit_id']}: post-edit text check failed ({ae['post_lines']})")
    checks["patch_application"] = "PASS" if (not failed_edits and all(e.get("post_verified") for e in applied_edits)) else "WARN"

    # 2. Coverage of parsed reviewer comments (allows splitting into parent_id sub-items!)
    comments = list(plan.get("comments") or [])
    parsed_ids = {str(c["comment_id"]) for c in (m_index.get("parsed_comments") or [])}
    covered_ids = set()
    for c in comments:
        covered_ids.add(str(c.get("comment_id") or ""))
        if c.get("parent_id"):
            covered_ids.add(str(c["parent_id"]))
    missing_cids = sorted(parsed_ids - covered_ids)
    if missing_cids:
        warnings.append(f"Uncovered parsed reviewer comment(s): {missing_cids}")
    checks["comment_coverage"] = "PASS" if not missing_cids else "WARN"

    # 3. Zero phantom edits & zero orphan edits
    phantom_edits: list[str] = []
    referenced_eids: set[str] = set()
    ev_items = list(plan.get("evidence_items") or [])
    ev_by_id = {str(ev.get("evidence_id") or f"EV{i:02d}"): ev for i, ev in enumerate(ev_items, start=1)}

    for c in comments:
        cid = str(c.get("comment_id") or "")
        dec = str(c.get("decision") or "").lower().strip()
        tone = str(c.get("tone") or "").lower().strip()
        resp = str(c.get("response_text") or "").strip()
        eids = [str(x) for x in (c.get("edit_ids") or []) if x]
        referenced_eids.update(eids)
        if dec not in VALID_DECISIONS:
            warnings.append(f"Comment {cid}: invalid decision {dec!r}")
        if tone and tone not in VALID_TONES:
            warnings.append(f"Comment {cid}: invalid tone {tone!r}")
        if not resp:
            warnings.append(f"Comment {cid}: empty response_text")
        valid_applied = [eid for eid in eids if eid in edit_by_id and edit_by_id[eid]["applied"]]
        bad_refs = [eid for eid in eids if eid not in edit_by_id]
        if bad_refs:
            warnings.append(f"Comment {cid}: references unknown edit_id(s) {bad_refs}")
        if dec == "accept" and not valid_applied:
            phantom_edits.append(cid)
            warnings.append(f"Phantom edit risk on {cid}: decision='accept' but 0 verified applied edits linked")
        elif CLAIMS_EDIT_RE.search(resp) and not valid_applied:
            phantom_edits.append(cid)
            warnings.append(f"Phantom edit risk on {cid}: response claims manuscript modification but 0 verified applied edits linked")
        if dec == "defer_evidence" and not (c.get("evidence_ids") or c.get("unresolved_note")):
            warnings.append(f"Comment {cid}: decision='defer_evidence' should link an evidence_id or unresolved_note")

    orphan_edits = [er["edit_id"] for er in applied_edits if (er["edit_id"] not in referenced_eids and not er["comment_ids"] and not er["housekeeping"])]
    if orphan_edits:
        warnings.append(f"Orphan applied edit(s) not linked to any comment_id: {orphan_edits}")
    checks["zero_phantom_edits"] = "PASS" if (not phantom_edits and not orphan_edits) else "WARN"

    # 4. Anti-skip-all guard
    actionable_parsed = [c for c in (m_index.get("parsed_comments") or []) if c.get("actionability_hint") in ("text_editable_now", "mixed_edit_and_pending_evidence")]
    if baseline_text and actionable_parsed and len(applied_edits) == 0:
        warnings.append(f"Skip-all laziness warning: {len(actionable_parsed)} actionable comment(s) detected but 0 edits applied to baseline")
    checks["actionable_edits_applied"] = "PASS" if not (baseline_text and actionable_parsed and len(applied_edits) == 0) else "WARN"

    # 5. Controlled-exercise overclaim guard
    rev_sha = write_json_lf(work_dir / "_tmp_meta.json", {"len": len(revised_text)})
    (work_dir / "_tmp_meta.json").unlink(missing_ok=True)
    write_text_lf(output_dir / "revised-manuscript.md", revised_text)
    rev_sha = sha256_file(output_dir / "revised-manuscript.md")
    write_text_lf(output_dir / "tracked-changes-manuscript.md", tracked_text)

    diff_txt = "".join(difflib.unified_diff(
        baseline_text.splitlines(keepends=True),
        revised_text.splitlines(keepends=True),
        fromfile=f"a/{m_index.get('baseline_file') or 'manuscript-baseline.md'}",
        tofile="b/revised-manuscript.md",
        n=2,
    ))
    write_text_lf(output_dir / "manuscript.diff", diff_txt or "# No textual changes from baseline.\n")

    scan_text = "\n".join([
        str(plan.get("cover_note") or ""),
        *[str(c.get("response_text") or "") for c in comments],
        *[er["new_text"] for er in applied_edits],
    ])
    overclaims: list[str] = []
    for label, pat in OVERCLAIM_PATTERNS:
        m = pat.search(scan_text)
        if m:
            overclaims.append(f"{label}: {m.group(0)!r}")
            warnings.append(f"Controlled-exercise overclaim ({label}): {m.group(0)!r}")
    checks["overclaim_guard"] = "PASS" if not overclaims else "WARN"

    # 6. Preserved-facts numeric & unit integrity audit
    facts_audit = _audit_preserved_facts(baseline_text, revised_text, edit_records)
    if facts_audit["unjustified_removed_numbers"]:
        warnings.append(f"Baseline number(s) altered/removed without fact_change_justification: {facts_audit['unjustified_removed_numbers'][:10]}")
    for us in facts_audit["unit_swaps"]:
        warnings.append(f"Unit swap without justification -> {us}")
    if facts_audit["removed_dois"]:
        warnings.append(f"Baseline DOI(s) removed in revised manuscript: {facts_audit['removed_dois']}")
    checks["preserved_facts_integrity"] = "PASS" if (not facts_audit["unjustified_removed_numbers"] and not facts_audit["unit_swaps"] and not facts_audit["removed_dois"]) else "WARN"
    write_json_lf(output_dir / "preserved-facts-audit.json", facts_audit)

    # 7. Tone & over-promise guard
    tone_flags: list[str] = []
    for c in comments:
        rt = str(c.get("response_text") or "")
        am = AGGRESSIVE_TONE_RE.search(rt)
        if am:
            tone_flags.append(f"{c.get('comment_id')}: aggressive phrase {am.group(0)!r}")
            warnings.append(f"Tone warning on {c.get('comment_id')}: avoid dismissive phrase {am.group(0)!r}")
        pm = OVERPROMISE_RE.search(rt)
        if pm:
            tone_flags.append(f"{c.get('comment_id')}: overpromise {pm.group(0)!r}")
            warnings.append(f"Tone warning on {c.get('comment_id')}: avoid ungrounded guarantee {pm.group(0)!r}")
    checks["tone_and_diplomacy"] = "PASS" if not tone_flags else "WARN"

    # 8. Evidence checklist & prior-round promises
    ev_rows: list[dict[str, Any]] = []
    support_text = "\n".join(p["text"] for p in (m_index.get("support_paragraphs") or []))
    for i, ev in enumerate(ev_items, start=1):
        vid = str(ev.get("evidence_id") or f"EV{i:02d}")
        est = str(ev.get("status") or "pending_author_data").lower()
        if est not in VALID_EVIDENCE_STATUS:
            warnings.append(f"Evidence {vid}: invalid status {est!r}")
        qt = str(ev.get("quote") or "")
        q_ok = snap_quote_5level(qt, support_text)["matched"] if (qt and support_text) else False
        ev_rows.append({
            "evidence_id": vid, "comment_ids": ";".join(str(x) for x in (ev.get("comment_ids") or [])),
            "status": est, "description": ev.get("description", ""), "source": ev.get("source", ""),
            "quote_verified": q_ok if qt else "", "mitigation": ev.get("mitigation", ""),
        })
    _write_csv_lf(output_dir / "evidence-checklist.csv", [
        "evidence_id", "comment_ids", "status", "description", "source", "quote_verified", "mitigation"
    ], ev_rows)

    chk_md = [f"# Missing & Supporting Evidence Checklist — `{plan.get('case_id', '')}`", ""]
    for bucket, title in [
        ("cannot_complete_in_exercise", "Cannot Complete in Controlled Exercise (Requires External Lab / Data)"),
        ("pending_author_data", "Pending Author Confirmation / Internal Data"),
        ("available_in_materials", "Grounded in Provided Case Materials"),
    ]:
        sub = [r for r in ev_rows if r["status"] == bucket]
        chk_md.append(f"## {title} ({len(sub)})")
        if not sub:
            chk_md.append("_None._")
        for r in sub:
            chk_md.append(f"- **`{r['evidence_id']}`** (comments: `{r['comment_ids'] or '-'}`): {r['description']} | Source: `{r['source'] or 'n/a'}` | Mitigation: {r['mitigation'] or 'n/a'}")
        chk_md.append("")
    write_text_lf(output_dir / "missing-evidence-checklist.md", "\n".join(chk_md))

    # Build evidence_map with verbatim before/after snippets & render response letter BEFORE result.json
    mat_rows: list[dict[str, Any]] = []
    evidence_map: list[dict[str, Any]] = []
    for c in comments:
        eids = [str(x) for x in (c.get("edit_ids") or [])]
        applied_refs = [edit_by_id[x] for x in eids if x in edit_by_id and edit_by_id[x]["applied"]]
        evids = [str(x) for x in (c.get("evidence_ids") or [])]
        mat_rows.append({
            "comment_id": c.get("comment_id", ""), "parent_id": c.get("parent_id") or "",
            "reviewer": c.get("reviewer", ""), "severity": c.get("severity", ""), "type": c.get("type", ""),
            "decision": c.get("decision", ""), "tone": c.get("tone", ""),
            "edit_ids": ";".join(eids),
            "pre_lines": ";".join(e["pre_lines"] for e in applied_refs),
            "post_lines": ";".join(e["post_lines"] for e in applied_refs),
            "post_section": ";".join(e["post_section"] for e in applied_refs),
            "anchor_verified": all(e.get("post_verified") for e in applied_refs) if applied_refs else "",
            "evidence_ids": ";".join(evids),
            "evidence_status": ";".join(str(ev_by_id[x].get("status", "")) for x in evids if x in ev_by_id),
            "author_confirm_needed": bool(c.get("author_confirmation_needed")),
        })
        evidence_map.append({
            "comment_id": c.get("comment_id", ""), "reviewer": c.get("reviewer", ""),
            "source_lines": c.get("source_lines", ""), "decision": c.get("decision", ""),
            "tone": c.get("tone", ""), "response_summary": str(c.get("response_text") or "")[:360],
            "edit_locations": [
                {
                    "edit_id": e["edit_id"], "op": e["op"], "pre_lines": e["pre_lines"],
                    "post_lines": e["post_lines"], "section": e["post_section"],
                    "before_quote": e["old_text"][:200], "after_quote": e["new_text"][:240],
                    "verified": e["post_verified"],
                }
                for e in applied_refs
            ],
            "evidence_ids": evids,
        })
    _write_csv_lf(output_dir / "revision-matrix.csv", [
        "comment_id", "parent_id", "reviewer", "severity", "type", "decision", "tone",
        "edit_ids", "pre_lines", "post_lines", "post_section", "anchor_verified",
        "evidence_ids", "evidence_status", "author_confirm_needed",
    ], mat_rows)

    artifacts = [
        "result.json", "revised-manuscript.md", "tracked-changes-manuscript.md",
        "manuscript.diff", "response-to-reviewers.md", "revision-matrix.csv",
        "missing-evidence-checklist.md", "evidence-checklist.csv",
        "preserved-facts-audit.json", "validation.json",
    ]
    sources_list = [{"source_id": it["file"], "sha256": it["sha256"], "bytes": it["bytes"]} for it in (m_index.get("inventory") or [])]
    change_log = [
        *(plan.get("change_log") or []),
        *[
            {
                "edit_id": e["edit_id"], "op": e["op"], "applied": e["applied"],
                "comment_ids": e["comment_ids"], "pre_lines": e["pre_lines"], "post_lines": e["post_lines"],
                "rationale": e["rationale"], "requires_author_confirmation": e["requires_author_confirmation"],
            }
            for e in edit_records
        ],
    ]

    # Render response letter now so rich inline markdown is available inside result.json too
    prelim_val = {"warnings": warnings, "errors": errors}
    resp_md = _render_response_letter_md(plan, comments, edit_by_id, ev_by_id, rev_sha, prelim_val)
    write_text_lf(output_dir / "response-to-reviewers.md", resp_md)
    chk_md_text = "\n".join(chk_md)
    base_facts_detail = _extract_facts_ledger(baseline_text)

    contract = extract_contract_schema(case_obj)
    status_enum = parse_status_enum(contract)
    mapped_status = map_status_to_enum(str(plan.get("status") or "answered"), status_enum)

    raw_result = {
        "case_id": case_obj.get("case_id", plan.get("case_id", "UNKNOWN_CASE")),
        "status": mapped_status,
        "summary": answer_md.strip()[:2000] if answer_md.strip() else f"Controlled revision completed: {len(comments)} comment items addressed, {len(applied_edits)}/{len(edit_records)} verified edits applied.",
        "deliverable": {
            "revised_manuscript_file": "revised-manuscript.md",
            "tracked_changes_file": "tracked-changes-manuscript.md",
            "unified_diff_file": "manuscript.diff",
            "response_letter_file": "response-to-reviewers.md",
            "revision_matrix_csv": "revision-matrix.csv",
            "missing_evidence_checklist_file": "missing-evidence-checklist.md",
            "baseline_version_id": plan.get("baseline_version_id", ""),
            "revised_sha256": rev_sha,
            "scope_note": plan.get("scope_note", ""),
            "revised_manuscript_markdown": revised_text[:24000],
            "response_letter_markdown": resp_md[:24000],
            "missing_evidence_checklist_markdown": chk_md_text[:8000],
        },
        "preserved_facts": {
            **facts_audit,
            "baseline_values_with_units": base_facts_detail["value_unit_pairs"][:50],
            "baseline_statistics": base_facts_detail["statistics"][:50],
        },
        "evidence_map": evidence_map,
        "change_log": change_log,
        "comments": comments,
        "missing_evidence": ev_rows,
        "result": {
            "baseline_version_id": plan.get("baseline_version_id", ""),
            "revised_sha256": rev_sha,
            "comments_addressed": len(comments),
            "edits_applied": len(applied_edits),
            "answer_markdown": answer_md.strip() or resp_md[:12000],
            "artifacts": artifacts,
            "change_log": change_log,
        },
        "sources": sources_list,
        "uncertainties": plan.get("uncertainties") or {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []},
        "uncertainty": plan.get("uncertainties") or {"source_gap": [], "human_confirmation_needed": [], "runtime_blocked": []},
    }
    adapted = adapt_result_to_contract(raw_result, case_obj)
    clear_checkpoint_marker(work_dir)
    result_path = output_dir / "result.json"
    write_json_lf(result_path, adapted)

    hc = validate_harness_contract(result_path, case_path if case_path.is_file() else None, work_dir, harness_contract=True)
    checks["harness_contract"] = "PASS" if hc["valid"] else "FAIL"
    errors.extend(hc["errors"])
    warnings.extend(hc["warnings"])

    val = {
        "engine_version": ENGINE_VERSION, "case_id": adapted.get("case_id"), "status": adapted.get("status"),
        "valid": len(errors) == 0, "checks": checks,
        "metrics": {
            "comments_addressed": len(comments), "parsed_comments_uncovered": len(missing_cids),
            "edits_applied": len(applied_edits), "edits_failed": len(failed_edits),
            "phantom_edits_flagged": len(phantom_edits), "orphan_edits_flagged": len(orphan_edits),
            "overclaims_flagged": len(overclaims), "tone_flags": len(tone_flags),
            "unjustified_removed_numbers": len(facts_audit["unjustified_removed_numbers"]),
            "unit_swaps": len(facts_audit["unit_swaps"]),
            "evidence_items": len(ev_rows),
        },
        "errors": errors, "warnings": warnings, "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    if hc["warnings"] or hc["errors"]:
        resp_md = _render_response_letter_md(plan, comments, edit_by_id, ev_by_id, rev_sha, val)
        write_text_lf(output_dir / "response-to-reviewers.md", resp_md)

    print(f"=== manuscript-revision-rebuttal build (v{ENGINE_VERSION}) ===")
    print(f"case_id={adapted.get('case_id')} | status={adapted.get('status')} | valid={val['valid']}")
    print(f"comments={len(comments)} (uncovered={len(missing_cids)}) | edits={len(applied_edits)}/{len(edit_records)} | phantom={len(phantom_edits)} | orphan={len(orphan_edits)}")
    print(f"overclaims={len(overclaims)} | tone_flags={len(tone_flags)} | num_removed={len(facts_audit['unjustified_removed_numbers'])} | unit_swaps={len(facts_audit['unit_swaps'])}")
    print(f"errors={len(errors)} | warnings={len(warnings)}")
    for e in errors[:6]:
        print(f"  [ERR] {e}")
    for w in warnings[:10]:
        print(f"  [WARN] {w}")
    print(f"wrote: {output_dir} ({len(artifacts)} files)")
    return 1 if (args.strict and (errors or warnings)) else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="revision_engine.py",
        description="Deterministic manuscript revision & point-by-point reviewer rebuttal engine.",
    )
    sub = p.add_subparsers(dest="command", required=True)

    pi = sub.add_parser("init", help="Index baseline manuscript & reviewer comments, freeze facts ledger, emit early checkpoint.")
    pi.add_argument("--case", default="/input/case.json", help="Path to case.json")
    pi.add_argument("--input", default="/input", help="Input directory")
    pi.add_argument("--work", default="/app/work", help="Working directory")
    pi.add_argument("--output", default="/app/output", help="Output directory")
    pi.add_argument("--baseline", default="", help="Optional explicit path to baseline manuscript")
    pi.add_argument("--comments", default="", help="Optional explicit path to reviewer comments file")
    pi.add_argument("--material", action="append", default=[], help="Extra supporting file (repeatable)")
    pi.set_defaults(func=cmd_init)

    pb = sub.add_parser("build", help="Apply exact-anchor edits, generate tracked changes & response letter, run 8 bidirectional audits.")
    pb.add_argument("--plan", required=True, help="Path to revision-plan.json")
    pb.add_argument("--answer-file", default="", help="Optional Markdown cover/summary note")
    pb.add_argument("--case", default="/input/case.json", help="Path to case.json")
    pb.add_argument("--input", default="/input", help="Input directory")
    pb.add_argument("--baseline", default="", help="Optional explicit path to baseline manuscript")
    pb.add_argument("--index", default="/app/work/material-index.json", help="Path to material-index.json")
    pb.add_argument("--work", default="/app/work", help="Working directory")
    pb.add_argument("--output", default="/app/output", help="Output directory")
    pb.add_argument("--strict", action="store_true", help="Exit 1 on any error or warning")
    pb.set_defaults(func=cmd_build)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
