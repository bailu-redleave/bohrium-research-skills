#!/usr/bin/env python3
"""Evidence-Anchored Literature Study Quality Appraisal & Bias Grading Engine (v1.0.0).

Zero-dependency Python 3.9+ stdlib core (+ optional silent PyMuPDF fallback for PDFs) for:
  1. `init`: Inventories 100pct of `/input/` scientific papers, Crossref/EuropePMC/publisher
     metadata snapshots, retained reference graphs, and organizer-local incremental import states;
     dumps 32 KB `corpus-digest.md` + `inputs-inventory.csv` + `appraisal-spec.starter.json`,
     and writes an honest `partial` checkpoint.
  2. `build`: Enforces 10 deterministic study-quality appraisal guardrails:
     (1) 4-dimension coverage per appraised study (`study_design`, `evidence_sufficiency`,
         `bias_risk`, `reporting_completeness`) matched to explicit `study_type`,
     (2) Strict 4-level bias classification (`explicitly_present`, `possibly_present`,
         `no_indication`, `insufficient_evidence`),
     (3) Honest abstention on missing/abstract-only evidence (forbids fabricating a clean
         pass when `availability_status` is `abstract_or_metadata_only` or when quote is absent),
     (4) Sentence/table-level verbatim evidence grounding (`locator` + `snap_quote_5level`
         against `/input/` text or metadata snapshots),
     (5) Deterministic overall-grade derivation from explicit domain-level thresholds
         (blocks isolated/arbitrary overall grade labels mismatched with item ratings),
     (6) Corpus & retrieval-trace completeness (accounts for candidate records, local metadata
         snapshots, reference-graph links, and availability gaps without inventing papers),
     (7) Structured human-review adjudication hooks (`human_review_hooks[]`) capturing
         disagreement triggers, override slots, and rubric refinement feedback,
     (8) Clause-level negation-aware overclaim guard blocking false claims of live remote
         Crossref/EuropePMC coverage, global novelty/latest-publication completeness, or
         fabricated full-text/citation/peer-review status,
     (9) Unreadable/abstract-only file quarantine into `exceptions[]`,
     (10) Pure-backend deliverables: `quality-appraisal-table.csv`, `bias-grading-summary.json`,
          `operations-log.json`, `quality-appraisal-report.md`, standalone `verify_study_quality.py`,
          and `/input/case.json` `output_contract` enforcement.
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
TEXT_EXTS = {
    ".md", ".txt", ".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml",
    ".xml", ".bib", ".ris", ".html", ".htm", ".log",
}

REQUIRED_DIMENSIONS = {
    "study_design",
    "evidence_sufficiency",
    "bias_risk",
    "reporting_completeness",
}
VALID_STUDY_TYPES = {
    "rct",
    "observational_cohort",
    "case_control",
    "cross_sectional",
    "preclinical_bench",
    "computational_benchmark",
    "systematic_review",
    "methodological_or_other",
}
VALID_BIAS_LEVELS = {
    "explicitly_present",
    "possibly_present",
    "no_indication",
    "insufficient_evidence",
}
VALID_OVERALL_GRADES = {
    "high",
    "moderate",
    "low",
    "critical_or_ungradable",
    "abstained_insufficient_evidence",
}
VALID_AVAILABILITY = {
    "full_text_local",
    "abstract_or_metadata_only",
    "reference_graph_entry",
    "unreadable_or_missing",
}

OVERCLAIM_RE = re.compile(
    r"(?:"
    r"\blive\s+(?:remote\s+)?(?:crossref|europepmc|pubmed|web|api)\s+(?:coverage|query|verification|search)\b"
    r"|\bglobal\s+(?:novelty|latest[\s-]publication|exhaustive\s+literature)\s+(?:verified|confirmed|guaranteed)\b"
    r"|\bverified\s+full[\s-]text\s+(?:when\s+absent|from\s+abstract\s+only|via\s+live\s+publisher)\b"
    r"|\bconfirmed\s+live\s+citation\s+count\b"
    r"|\bsubstitutes?\s+for\s+(?:formal\s+peer\s+review|clinical\s+decision)\b"
    r"|已联网实时核验最新文献|已证实全球最新且唯一|已通过在线接口补全全文|可替代正式同行评审或临床决策"
    r")",
    re.I,
)
NEGATION_RE = re.compile(
    r"\b(?:neither|nor|not|no|never|without|cannot|can't|do\s+not|does\s+not|did\s+not|avoid|refuse|non-)\b|不宣称|并未|未联网|不替代|绝不|不做|仅基于本地",
    re.I,
)


def _has_unnegated_overclaim(text: str) -> list[str]:
    hits: list[str] = []
    for m in OVERCLAIM_RE.finditer(text or ""):
        ctx = text[max(0, m.start() - 80): m.start()]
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


def compute_expected_overall_grade(items: list[dict[str, Any]], availability: str) -> tuple[str, str]:
    """Deterministic, auditable grading rule from item-level bias/quality assessments.

    Rules (documented in references/domain-rules.md and bias-grading-summary.json):
      - If >= 50pct of items (or >= 2 of the 4 core dimensions) are `insufficient_evidence`,
        OR study availability is `unreadable_or_missing`: -> `abstained_insufficient_evidence`.
      - Else if >= 2 items are `explicitly_present` (major bias/design defect): -> `critical_or_ungradable`.
      - Else if == 1 item is `explicitly_present`, OR >= 2 items are `possibly_present`: -> `low`.
      - Else if == 1 item is `possibly_present` OR == 1 item is `insufficient_evidence`: -> `moderate`.
      - Else (all items `no_indication` with grounded full-text evidence): -> `high`.
    """
    if availability == "unreadable_or_missing" or not items:
        return "abstained_insufficient_evidence", "Unreadable/missing source or zero appraisal items."
    counts = {k: 0 for k in VALID_BIAS_LEVELS}
    for it in items:
        lv = str(it.get("bias_level") or "").strip().lower()
        if lv in counts:
            counts[lv] += 1
    n = len(items)
    insuf = counts["insufficient_evidence"]
    expl = counts["explicitly_present"]
    poss = counts["possibly_present"]

    if insuf * 2 >= n or insuf >= 2:
        return (
            "abstained_insufficient_evidence",
            f"{insuf}/{n} checkpoints are insufficient_evidence (>=50pct or >=2 core items); abstaining from ungrounded grade.",
        )
    if expl >= 2:
        return (
            "critical_or_ungradable",
            f"{expl} items have explicitly_present bias/design flaws (>=2 threshold).",
        )
    if expl == 1 or poss >= 2:
        return (
            "low",
            f"{expl} explicitly_present and {poss} possibly_present bias/quality concerns.",
        )
    if poss == 1 or insuf == 1:
        return (
            "moderate",
            f"0 explicitly_present, {poss} possibly_present, {insuf} insufficient_evidence.",
        )
    return (
        "high",
        f"All {n} checkpoints grounded with no_indication of major bias or reporting omissions.",
    )


def cmd_init(args: argparse.Namespace) -> int:
    case_path = pathlib.Path(args.case)
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = read_json_strict(case_path) if case_path.exists() else {}
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""

    inventory, unreadable, text_blobs = [], [], []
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
        txt, err = "", ""
        if ext == ".pdf":
            txt, err = _read_pdf_text(p)
        elif ext in TEXT_EXTS:
            raw = p.read_bytes()
            if b"\x00" in raw[:4096]:
                err = "binary_null_bytes"
            else:
                txt = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
        else:
            err = f"unsupported_ext:{ext}"
        if err:
            rec = {"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": False, "issue": err}
            inventory.append(rec)
            unreadable.append(rec)
        else:
            inventory.append({"source_rel": rel, "ext": ext, "bytes": size, "sha256": sha, "readable": True, "issue": ""})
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
    w = csv.DictWriter(buf, fieldnames=["source_rel", "ext", "bytes", "readable", "issue", "sha256"])
    w.writeheader()
    for it in inventory:
        w.writerow({k: it.get(k, "") for k in w.fieldnames})
    write_text_lf(work_dir / "inputs-inventory.csv", buf.getvalue())

    digest = [
        f"# Study Quality Appraisal & Source Corpus Digest — `{cid}`",
        "",
        f"- **Files**: `{len(inventory)}` | **Readable**: `{len(text_blobs)}` | **Unreadable**: `{len(unreadable)}`",
        "",
        "## Exact `/input/case.json` Contract & Scope",
        "```json",
        json.dumps(case_obj, ensure_ascii=False, indent=2)[:8000],
        "```",
        "",
    ]
    if task_md.strip():
        digest.extend(["## `/input/task.md` Excerpt", task_md.strip()[:1800], ""])

    budget = 32000
    cur_len = sum(len(x) + 1 for x in digest)
    digest.append("## Local Scientific Documents, Metadata Snapshots & Reference Graph (Capped to 32 KB)\n")
    per_file = max(550, (budget - cur_len - 800) // max(1, len(text_blobs)))
    for rel, txt in text_blobs:
        blk = f"### `{rel}`\n```\n{txt[:per_file]}\n```\n"
        if cur_len + len(blk) <= budget:
            digest.append(blk)
            cur_len += len(blk)
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter = {
        "case_id": cid,
        "status": "answered",
        "scope_boundary": "Source-bound study quality appraisal restricted strictly to supplied local documents, Crossref/EuropePMC/publisher metadata snapshots, retained reference graphs, and organizer-local incremental import states; makes no claim of live remote coverage, global novelty/latest-publication completeness, fabricated full text/citations, or formal peer review / clinical decision authority.",
        "executive_summary": "",
        "search_and_corpus_scope": {
            "research_question": "",
            "local_sources_covered": [r["source_rel"] for r in inventory if r["readable"]],
            "import_state_notes": "",
            "omissions_and_limits": [],
        },
        "studies": [],
        "human_review_hooks": [],
        "exceptions": [{"source_rel": u["source_rel"], "issue": u["issue"], "impact": "Quarantined; abstained without fabricating study quality judgments."} for u in unreadable],
        "uncertainties": ["Local snapshot appraisal only; full texts or external metadata not present in /input/ are marked insufficient_evidence."],
        "change_log": ["Inventoried local documents, metadata snapshots, and reference graphs."],
        "contract_fields": {},
    }
    write_json_lf(work_dir / "appraisal-spec.starter.json", starter)

    ckpt = adapt_result_to_contract({
        "case_id": cid,
        "status": "partial",
        "executive_summary": f"Indexed {len(inventory)} local files ({len(text_blobs)} readable). Awaiting 4-dimension evidence-anchored quality appraisal build.",
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in inventory],
        "uncertainties": ["Early init checkpoint only; study quality appraisal table not yet built."],
        "artifacts": ["result.json"],
    }, case_obj)
    write_early_checkpoint(output_dir / "result.json", work_dir, ckpt)
    print(f"INIT OK | case_id={cid} | files={len(inventory)} | readable={len(text_blobs)} | unreadable={len(unreadable)}")
    return 0


def _emit_verify_study_quality_py(output_dir: pathlib.Path) -> None:
    script = '''#!/usr/bin/env python3
"""Independent verification CLI for study-quality-assessor deliverables.

Usage:
  python3 verify_study_quality.py [--output-dir .] [--input-dir /input]
"""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, csv, hashlib, json, pathlib

REQUIRED_DIMS = {"study_design", "evidence_sufficiency", "bias_risk", "reporting_completeness"}
VALID_BIAS = {"explicitly_present", "possibly_present", "no_indication", "insufficient_evidence"}


def sha256_file(p: pathlib.Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify 4-dimension coverage, 4-level bias enum, threshold grade closure, and input immutability.")
    ap.add_argument("--output-dir", default=str(pathlib.Path(__file__).resolve().parent))
    ap.add_argument("--input-dir", default="")
    args = ap.parse_args()
    od = pathlib.Path(args.output_dir)
    summary = json.loads((od / "bias-grading-summary.json").read_text(encoding="utf-8"))
    ops = json.loads((od / "operations-log.json").read_text(encoding="utf-8"))
    errors = []

    with (od / "quality-appraisal-table.csv").open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        errors.append("quality-appraisal-table.csv is empty")

    by_study = {}
    for r in rows:
        sid = r.get("study_id", "")
        by_study.setdefault(sid, set()).add(r.get("dimension", ""))
        if r.get("bias_level") not in VALID_BIAS:
            errors.append(f"Invalid bias_level {r.get('bias_level')!r} in {sid}/{r.get('item_id')}")
        if r.get("bias_level") != "insufficient_evidence" and not (r.get("verbatim_quote") or "").strip():
            errors.append(f"Non-abstained item {sid}/{r.get('item_id')} missing verbatim_quote")

    for st in summary.get("study_grades") or []:
        sid = st.get("study_id", "")
        missing_dims = sorted(REQUIRED_DIMS - by_study.get(sid, set()))
        if missing_dims:
            errors.append(f"Study {sid} missing dimensions: {missing_dims}")
        if st.get("reported_overall_grade") != st.get("computed_overall_grade"):
            errors.append(f"Study {sid} grade mismatch: reported={st.get('reported_overall_grade')} != computed={st.get('computed_overall_grade')}")

    if args.input_dir:
        in_dir = pathlib.Path(args.input_dir)
        for it in ops.get("input_manifest") or []:
            fp = in_dir / it["source_rel"]
            if not fp.exists() or sha256_file(fp) != it["sha256"]:
                errors.append(f"Input mutated or missing: {it['source_rel']}")

    print(f"VERIFY_STUDY_QUALITY | studies={len(summary.get('study_grades') or [])} | items={len(rows)} | errors={len(errors)}")
    for e in errors:
        print(f"  ERROR: {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text_lf(output_dir / "verify_study_quality.py", script)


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

    indexed_inv = list(m_index.get("inventory") or [])
    source_texts = _load_source_texts(input_dir, indexed_inv)

    warnings: list[str] = []
    checks: dict[str, str] = {}

    studies = [x for x in (spec.get("studies") or []) if isinstance(x, dict)]
    dim_issues = 0
    bias_issues = 0
    abstention_issues = 0
    ground_issues = 0
    grade_issues = 0
    grounded_count = 0
    csv_rows: list[dict[str, Any]] = []
    study_grades: list[dict[str, Any]] = []
    bias_totals = {k: 0 for k in VALID_BIAS_LEVELS}

    if not studies:
        dim_issues += 1
        warnings.append("[studies] studies[] is empty")

    for sidx, st in enumerate(studies, 1):
        sid = str(st.get("study_id") or f"STUDY_{sidx:02d}")
        stype = str(st.get("study_type") or "").strip().lower()
        avail = str(st.get("availability_status") or "").strip().lower()
        srel_default = str(st.get("source_rel") or "").strip()

        if stype not in VALID_STUDY_TYPES:
            dim_issues += 1
            warnings.append(f"[study:{sid}] invalid study_type {stype!r}")
        if avail not in VALID_AVAILABILITY:
            abstention_issues += 1
            warnings.append(f"[study:{sid}] invalid availability_status {avail!r}")

        items = [x for x in (st.get("quality_assessments") or []) if isinstance(x, dict)]
        dims_seen: set[str] = set()

        for iidx, it in enumerate(items, 1):
            item_id = str(it.get("item_id") or f"{sid}_Q{iidx:02d}")
            dim = str(it.get("dimension") or "").strip().lower()
            blv = str(it.get("bias_level") or "").strip().lower()
            loc = str(it.get("locator") or "").strip()
            quote = str(it.get("verbatim_quote") or "").strip()
            srel = str(it.get("source_rel") or srel_default).strip()
            judgment = str(it.get("judgment") or "").strip()

            if dim in REQUIRED_DIMENSIONS:
                dims_seen.add(dim)
            else:
                dim_issues += 1
                warnings.append(f"[{sid}/{item_id}] invalid dimension {dim!r}")

            if blv not in VALID_BIAS_LEVELS:
                bias_issues += 1
                warnings.append(f"[{sid}/{item_id}] invalid bias_level {blv!r}")
            else:
                bias_totals[blv] += 1

            if not judgment:
                dim_issues += 1
                warnings.append(f"[{sid}/{item_id}] missing judgment text")

            # Honest abstention check:
            # 1) Abstract-only or unreadable sources cannot claim `no_indication` on full-text reporting/bias items
            if avail in {"abstract_or_metadata_only", "unreadable_or_missing"} and blv == "no_indication" and dim in {"bias_risk", "reporting_completeness"}:
                abstention_issues += 1
                warnings.append(
                    f"[{sid}/{item_id}] cannot assign 'no_indication' for {dim} when availability_status={avail!r}; must abstain with 'insufficient_evidence'"
                )

            # 2) Non-abstained items MUST carry sentence/table-level locator + verbatim quote grounded in /input
            if blv != "insufficient_evidence":
                if not loc or not quote:
                    ground_issues += 1
                    warnings.append(f"[{sid}/{item_id}] non-abstained item requires both locator and verbatim_quote")
                else:
                    stxt = source_texts.get(srel, "")
                    if not stxt:
                        ground_issues += 1
                        warnings.append(f"[{sid}/{item_id}] source_rel {srel!r} not found in readable /input files")
                    else:
                        res = snap_quote_5level(quote, stxt)
                        if res.get("matched"):
                            if res.get("snapped_quote"):
                                it["verbatim_quote"] = res["snapped_quote"]
                                quote = res["snapped_quote"]
                            grounded_count += 1
                        else:
                            ground_issues += 1
                            warnings.append(f"[{sid}/{item_id}] verbatim_quote not found in {srel!r}: {quote[:65]!r}")
            else:
                # Even when abstaining, if a quote is provided (e.g., showing abstract-only header), verify it if present
                if quote and srel in source_texts:
                    res = snap_quote_5level(quote, source_texts[srel])
                    if res.get("matched"):
                        if res.get("snapped_quote"):
                            it["verbatim_quote"] = res["snapped_quote"]
                            quote = res["snapped_quote"]
                        grounded_count += 1
                    else:
                        ground_issues += 1
                        warnings.append(f"[{sid}/{item_id}] abstention supporting quote not found in {srel!r}")

            csv_rows.append({
                "study_id": sid,
                "study_type": stype,
                "availability_status": avail,
                "item_id": item_id,
                "dimension": dim,
                "checkpoint": str(it.get("checkpoint") or ""),
                "judgment": judgment,
                "bias_level": blv,
                "source_rel": srel,
                "locator": loc,
                "verbatim_quote": quote,
                "abstention_flag": "true" if blv == "insufficient_evidence" else "false",
            })

        missing_dims = sorted(REQUIRED_DIMENSIONS - dims_seen)
        if missing_dims:
            dim_issues += 1
            warnings.append(f"[study:{sid}] missing mandatory quality dimension(s): {missing_dims}")

        comp_grade, comp_reason = compute_expected_overall_grade(items, avail)
        rep_grade = str(st.get("overall_grade") or "").strip().lower()
        grade_rationale = str(st.get("grade_rationale") or "").strip()
        if rep_grade not in VALID_OVERALL_GRADES:
            grade_issues += 1
            warnings.append(f"[study:{sid}] invalid overall_grade {rep_grade!r}")
        elif rep_grade != comp_grade:
            grade_issues += 1
            warnings.append(
                f"[study:{sid}] overall_grade={rep_grade!r} violates deterministic threshold rule (expected {comp_grade!r}: {comp_reason})"
            )
        if not grade_rationale:
            grade_issues += 1
            warnings.append(f"[study:{sid}] missing grade_rationale explaining threshold aggregation")

        study_grades.append({
            "study_id": sid,
            "source_rel": srel_default,
            "study_type": stype,
            "availability_status": avail,
            "reported_overall_grade": rep_grade,
            "computed_overall_grade": comp_grade,
            "threshold_rule_reason": comp_reason,
            "grade_rationale": grade_rationale,
            "items_count": len(items),
        })

    # Human-review adjudication hooks
    hooks = [x for x in (spec.get("human_review_hooks") or []) if isinstance(x, dict)]
    hook_issues = 0
    if not hooks:
        hook_issues += 1
        warnings.append("[human_review] human_review_hooks[] is empty; must define adjudication entrypoints")
    for hk in hooks:
        for k in ("study_id", "item_id", "trigger_reason", "adjudication_rule", "rubric_feedback_action"):
            if not str(hk.get(k) or "").strip():
                hook_issues += 1
                warnings.append(f"[human_review:{hk.get('item_id')}] missing {k!r}")

    # Scope & overclaim guard
    scope_blob = json.dumps(spec.get("search_and_corpus_scope") or {}, ensure_ascii=False)
    overclaims = _has_unnegated_overclaim(f"{spec.get('executive_summary', '')}\n{scope_blob}\n{answer_md}")
    if overclaims:
        warnings.append(f"[overclaim] unnegated remote/novelty/status overclaim(s): {overclaims[:5]}")

    # Unreadable quarantine check
    exc_list = list(spec.get("exceptions") or [])
    exc_rels = {str(e.get("source_rel") or "") for e in exc_list if isinstance(e, dict)}
    unreadable_set = {u["source_rel"] for u in (m_index.get("unreadable_files") or [])}
    missing_unr = sorted(unreadable_set - exc_rels)
    if missing_unr:
        warnings.append(f"[exceptions] unreadable file(s) omitted from exceptions[]: {missing_unr}")

    checks["four_dimension_and_study_type_coverage"] = "PASS" if dim_issues == 0 else "WARN"
    checks["four_level_bias_classification"] = "PASS" if bias_issues == 0 else "WARN"
    checks["honest_abstention_on_missing_evidence"] = "PASS" if abstention_issues == 0 else "WARN"
    checks["sentence_table_quote_grounding"] = "PASS" if ground_issues == 0 else "WARN"
    checks["deterministic_grade_threshold_closure"] = "PASS" if grade_issues == 0 else "WARN"
    checks["human_review_adjudication_hooks"] = "PASS" if hook_issues == 0 else "WARN"
    checks["no_remote_or_novelty_overclaim_guard"] = "PASS" if not overclaims else "WARN"
    checks["unreadable_quarantine_honesty"] = "PASS" if not missing_unr else "WARN"

    # Emit pure-backend CSV & JSON deliverables
    cbuf = io.StringIO()
    cw = csv.DictWriter(
        cbuf,
        fieldnames=[
            "study_id", "study_type", "availability_status", "item_id", "dimension",
            "checkpoint", "judgment", "bias_level", "source_rel", "locator",
            "verbatim_quote", "abstention_flag",
        ],
    )
    cw.writeheader()
    cw.writerows(csv_rows)
    write_text_lf(output_dir / "quality-appraisal-table.csv", cbuf.getvalue())

    write_json_lf(output_dir / "bias-grading-summary.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "studies_count": len(study_grades),
        "items_count": len(csv_rows),
        "bias_level_distribution": bias_totals,
        "study_grades": study_grades,
        "human_review_hooks": hooks,
        "search_and_corpus_scope": spec.get("search_and_corpus_scope") or {},
    })
    write_json_lf(output_dir / "operations-log.json", {
        "engine_version": ENGINE_VERSION,
        "case_id": cid,
        "input_manifest": [{"source_rel": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "studies_appraised": len(study_grades),
        "quotes_grounded": grounded_count,
        "change_log": list(spec.get("change_log") or []),
        "exceptions": exc_list,
    })
    _emit_verify_study_quality_py(output_dir)

    exec_sum = str(spec.get("executive_summary") or answer_md.strip()[:1200] or (
        f"Completed evidence-anchored study quality appraisal across {len(study_grades)} studies ({len(csv_rows)} checkpoints, "
        f"{grounded_count} verbatim quotes verified against /input/, {bias_totals['insufficient_evidence']} honest abstentions)."
    )).strip()

    rep = [
        f"# Literature Study Quality Appraisal Report — `{cid}`",
        "",
        f"- **Studies Appraised**: `{len(study_grades)}` | **Checkpoints**: `{len(csv_rows)}` | **Quotes Grounded**: `{grounded_count}` | **Abstentions**: `{bias_totals['insufficient_evidence']}`",
        f"- **Scope Boundary**: {spec.get('scope_boundary', '')}",
        "",
        "## 1. Executive Summary",
        "",
        exec_sum,
        "",
        "## 2. Deterministic Study-Level Quality Grades",
        "",
        "| Study ID | Study Type | Availability | Overall Grade | Threshold Basis |",
        "|---|---|---|---|---|",
    ]
    for sg in study_grades:
        rep.append(f"| `{sg['study_id']}` | `{sg['study_type']}` | `{sg['availability_status']}` | `{sg['computed_overall_grade']}` | {sg['threshold_rule_reason']} |")
    rep.append("")
    if answer_md.strip():
        rep.extend(["## 3. Detailed Dimension-by-Dimension Appraisal & Adjudication Notes", "", answer_md.strip(), ""])
    write_text_lf(output_dir / "quality-appraisal-report.md", "\n".join(rep))

    artifacts = [
        "result.json",
        "quality-appraisal-report.md",
        "quality-appraisal-table.csv",
        "bias-grading-summary.json",
        "operations-log.json",
        "verify_study_quality.py",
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
        "search_and_corpus_scope": spec.get("search_and_corpus_scope") or {},
        "studies": studies,
        "study_grades": study_grades,
        "bias_level_distribution": bias_totals,
        "human_review_hooks": hooks,
        "sources": [{"source_id": r["source_rel"], "sha256": r["sha256"]} for r in indexed_inv],
        "uncertainties": list(spec.get("uncertainties") or []),
        "exceptions": exc_list,
        "change_log": list(spec.get("change_log") or []),
        "artifacts": artifacts,
        "quality_scorecard": {
            "checks_passed": sum(1 for v in checks.values() if v == "PASS"),
            "checks_total": len(checks),
            "studies_count": len(study_grades),
            "items_count": len(csv_rows),
            "quotes_grounded": grounded_count,
            "abstentions_count": bias_totals["insufficient_evidence"],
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
        "studies_count": len(study_grades),
        "items_count": len(csv_rows),
        "quotes_grounded": grounded_count,
        "warnings": warnings,
        "artifacts": artifacts,
    }
    write_json_lf(output_dir / "validation.json", val)
    print(f"BUILD {'PASS' if not warnings else 'WARN'} | case_id={cid} | studies={len(study_grades)} | items={len(csv_rows)} | quotes={grounded_count} | warnings={len(warnings)}")
    if args.strict and warnings:
        for w in warnings:
            print(f"  STRICT FAIL: {w}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Evidence-Anchored Literature Study Quality Appraisal Engine (v1.0.0)")
    sub = p.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="Inventory local scientific docs, metadata snapshots & reference graphs; dump 32 KB digest.")
    p_init.add_argument("--case", required=True)
    p_init.add_argument("--input", required=True)
    p_init.add_argument("--work", required=True)
    p_init.add_argument("--output", required=True)
    p_init.set_defaults(func=cmd_init)

    p_bld = sub.add_parser("build", help="Verify 4-dimension appraisal, 4-level bias grading, verbatim quotes, abstention & human-review hooks.")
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
