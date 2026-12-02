#!/usr/bin/env python3
"""Render audited JSONL translations as a traceable bilingual Markdown document."""

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import hashlib
import json
import re
from collections import OrderedDict
from pathlib import Path

VERSION = "2.0.0"


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--units", required=True, help="Expected source units JSONL")
    parser.add_argument("--translations", required=True, help="Translated units JSONL")
    parser.add_argument("--glossary", required=True, help="Glossary CSV")
    parser.add_argument("--audit", required=True, help="Audit report JSON")
    parser.add_argument("--case-id", required=True, help="Actual case identifier")
    parser.add_argument("--source-name", required=True, help="Actual source filename")
    parser.add_argument("--out", required=True, help="Output bilingual Markdown")
    parser.add_argument("--qa-json", help="Optional JSON file with evidence-grounded QA answers")
    parser.add_argument("--title", default="科研文献双语对照译文")
    return parser.parse_args()


def load_jsonl(path):
    rows = []
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number}: invalid JSON: {exc.msg}") from exc
            if not isinstance(row, dict):
                raise ValueError(f"{path}:{line_number}: expected a JSON object")
            rows.append(row)
    return rows


def load_glossary(path):
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def cell(value):
    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n").strip()
    return text.replace("|", "\\|").replace("\n", "<br>")


def compact(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def page_label(pages, source_type):
    if not isinstance(pages, list) or not pages:
        return "页码未确定"
    values = [str(value) for value in pages]
    if source_type == "text":
        return "文本逻辑页 " + ", ".join(values)
    if source_type == "pdf":
        return ("PDF p. " + values[0]) if len(values) == 1 else ("PDF pp. " + ", ".join(values))
    return "来源页 " + ", ".join(values)


def _validate_and_load_qa(qa_path, units_by_id):
    raw = json.loads(Path(qa_path).read_text(encoding="utf-8-sig"))
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        items = raw.get("questions") or raw.get("qa_items") or raw.get("items") or []
    else:
        raise ValueError("QA JSON must be a list or an object containing questions/qa_items")

    if not isinstance(items, list):
        raise ValueError("QA items must be a list")

    for idx, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError(f"QA item #{idx} must be a JSON object")
        evidences = item.get("evidence")
        if evidences is None and item.get("unit_id"):
            evidences = [{"unit_id": item["unit_id"], "quote": item.get("quote", "")}]
        if evidences is None and isinstance(item.get("unit_ids"), list):
            evidences = [{"unit_id": uid, "quote": ""} for uid in item["unit_ids"]]
        if not isinstance(evidences, list):
            evidences = []
        for ev in evidences:
            if not isinstance(ev, dict):
                raise ValueError(f"QA item #{idx} evidence entry must be an object")
            uid = str(ev.get("unit_id") or "")
            if not uid or uid not in units_by_id:
                raise ValueError(f"QA item #{idx} cites unknown unit_id: {uid!r}")
            quote = compact(ev.get("quote") or "")
            if quote:
                src = compact(units_by_id[uid].get("source") or "")
                if quote not in src:
                    raise ValueError(f"QA item #{idx} quote does not match source of {uid}")
    return items


def main():
    args = parse_args()
    out = Path(args.out).expanduser().resolve()
    inputs = [args.units, args.translations, args.glossary, args.audit]
    if args.qa_json:
        inputs.append(args.qa_json)
    if out in {Path(path).expanduser().resolve() for path in inputs}:
        print("ERROR: rendered output must not overwrite its inputs", file=sys.stderr)
        return 1
    try:
        units = load_jsonl(args.units)
        translations = load_jsonl(args.translations)
        glossary = load_glossary(args.glossary)
        audit = json.loads(Path(args.audit).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError, csv.Error) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if not isinstance(audit, dict):
        print("ERROR: audit report must be a JSON object", file=sys.stderr)
        return 1
    fingerprints = audit.get("input_sha256")
    current = {
        key: hashlib.sha256(Path(path).read_bytes()).hexdigest()
        for key, path in (("units", args.units), ("translations", args.translations), ("glossary", args.glossary))
    }
    if fingerprints != current:
        print("ERROR: audit is stale or lacks input hashes; rerun audit_translation.py on these exact inputs", file=sys.stderr)
        return 1

    units_by_id = {str(u.get("unit_id") or ""): u for u in units if u.get("unit_id")}
    qa_items = []
    if args.qa_json:
        try:
            qa_items = _validate_and_load_qa(args.qa_json, units_by_id)
        except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
            print(f"ERROR: invalid QA JSON: {exc}", file=sys.stderr)
            return 1

    translated = {}
    for row in translations:
        unit_id = str(row.get("unit_id") or "")
        if unit_id and unit_id not in translated:
            translated[unit_id] = row

    groups = OrderedDict()
    for index, unit in enumerate(units):
        unit_id = str(unit.get("unit_id") or f"UNKNOWN-{index + 1}")
        paragraph_id = str(unit.get("paragraph_id") or unit_id)
        groups.setdefault(paragraph_id, []).append((unit, translated.get(unit_id)))

    summary = audit.get("summary") or {}
    passed = bool(audit.get("passed"))
    complete = bool(audit.get("complete"))
    lines = [
        f"# {args.title}",
        "",
        f"- **case_id**：{args.case_id}",
        f"- **来源文件**：{args.source_name}",
        f"- **结构审计**：{'通过' if passed else '未通过'}；{'范围完整' if complete else '尚未完整'}",
        f"- **单位数**：{summary.get('expected_units', len(units))}；**错误数**：{summary.get('error_count', len(audit.get('errors') or []))}；**警告数**：{summary.get('warning_count', len(audit.get('warnings') or []))}",
        "- **定位约定**：PDF 输入使用物理页码；纯文本输入使用换页符划分的逻辑页码。`P…-S…` 分别为段落和句级 ID。",
        "- **核验边界**：自动审计不等于人工语义认证；未决内容保留显式标记。",
        "",
    ]

    metrics = summary.get("metrics") or {}
    metric_counts = summary.get("metric_counts") or {}
    metric_specs = [
        ("structural_completion_rate", "结构完成率", "completion_total"),
        ("locked_term_compliance_rate", "术语锁定符合率", "term_total"),
        ("number_preservation_rate", "数字保留率", "number_mismatch_total"),
        ("quantity_unit_preservation_rate", "数值与单位配对保留率", "unit_mismatch_total"),
        ("comparator_preservation_rate", "显式比较符与不等关系保留率", "comparator_mismatch_total"),
        ("citation_preservation_rate", "方括号引用保留率", "citation_mismatch_total"),
        ("label_preservation_rate", "图表公式编号保留率", "label_mismatch_total"),
        ("math_span_preservation_rate", "LaTeX 公式片段保留率", "math_mismatch_total"),
        ("relation_review_confirmation_rate", "逻辑关系核对确认率", "relation_total"),
    ]
    available_metrics = [spec for spec in metric_specs if metrics.get(spec[0]) is not None]
    if available_metrics:
        lines.extend(["## 可复核指标", ""])
        for key, label, count_key in available_metrics:
            lines.append(f"- **{label}**：{metrics[key] * 100:.1f}%（n={metric_counts.get(count_key, 0)}）")
        zone_consistency = summary.get("section_term_consistency") or {}
        if zone_consistency:
            zone_parts = [f"{z}: {info['rate'] * 100:.1f}% ({info['passed']}/{info['total']})" for z, info in zone_consistency.items() if info.get("rate") is not None]
            if zone_parts:
                lines.append(f"- **跨区域术语一致率**：{'；'.join(zone_parts)}")
        lines.extend(["", "这些比率只描述自动检查口径，不是基础 Agent 对照得分或语义准确率。", ""])

    lines.extend(["## 术语表", ""])
    if glossary:
        lines.extend([
            "| 术语 ID | 原文 | 锁定译文 | 原文变体 | 禁用译法 | 依据 |",
            "|---|---|---|---|---|---|",
        ])
        for entry in glossary:
            lines.append("| {term_id} | {source} | {target} | {variants} | {forbidden} | {basis} |".format(
                term_id=cell(entry.get("term_id")),
                source=cell(entry.get("source")),
                target=cell(entry.get("target")),
                variants=cell(entry.get("source_variants")),
                forbidden=cell(entry.get("forbidden_targets")),
                basis=cell(entry.get("basis")),
            ))
    else:
        lines.append("本次未建立术语条目；这不表示论文没有专业术语，需结合任务范围核查。")

    if qa_items:
        lines.extend(["", "## 问题回答与原文证据", ""])
        for idx, item in enumerate(qa_items, 1):
            question = item.get("question") or f"问题 {idx}"
            answer = item.get("answer") or ""
            status = item.get("status") or "answered"
            uncertainty = item.get("uncertainty") or ""
            lines.append(f"### Q{idx}：{question}")
            lines.append("")
            lines.append(f"- **结论（{status}）**：{answer}")
            if uncertainty:
                lines.append(f"- **未报告/不确定边界**：{uncertainty}")
            evidences = item.get("evidence") or ([{"unit_id": item["unit_id"], "quote": item.get("quote", "")}] if item.get("unit_id") else [])
            for ev in evidences:
                uid = str(ev.get("unit_id") or "")
                u = units_by_id.get(uid, {})
                t = translated.get(uid, {})
                loc = f"{args.source_name}｜{page_label(u.get('pages'), u.get('source_type'))}｜{u.get('paragraph_id', '')}｜{uid}"
                quote = ev.get("quote") or u.get("source") or ""
                lines.append(f"- **原文依据（{loc}）**：`{quote}`")
                if t.get("target"):
                    lines.append(f"  - **对应译文**：{t.get('target')}")
            lines.append("")

    lines.extend(["", "## 双语对照", ""])

    for paragraph_id, rows in groups.items():
        first_unit = rows[0][0]
        section = first_unit.get("section") or "Unknown"
        kind = first_unit.get("kind") or "other"
        all_pages = sorted({p for u, _ in rows for p in (u.get("pages") or [])})
        lines.extend([
            f"### {paragraph_id}｜{page_label(all_pages or first_unit.get('pages'), first_unit.get('source_type'))}｜{section}｜{kind}",
            "",
        ])
        if kind in {"body", "caption"} and len(rows) >= 2:
            src_para = " ".join(compact(u.get("source")) for u, _ in rows if u.get("source"))
            tgt_pieces = [compact((r or {}).get("target") or "") for _, r in rows]
            if all(tgt_pieces):
                lines.extend([
                    f"> **原文段落**：{src_para}",
                    ">",
                    f"> **译文段落**：{' '.join(tgt_pieces)}",
                    "",
                ])

        lines.extend([
            "| 句级 ID | 原文 | 译文 | 状态、术语与译法依据 |",
            "|---|---|---|---|",
        ])
        for unit, row in rows:
            unit_id = str(unit.get("unit_id") or "")
            if row is None:
                row = {"status": "missing", "target": "⟦UNTRANSLATED: 缺少译文记录⟧", "uncertainty": "缺少译文记录"}
            status = row.get("status") or "pending"
            term_ids = row.get("term_ids") or []
            note_parts = [f"状态：{status}"]
            if term_ids:
                note_parts.append("术语：" + ", ".join(str(value) for value in term_ids))
            if row.get("translation_note"):
                note_parts.append("译法：" + str(row["translation_note"]))
            if row.get("relation_checked") is True:
                note_parts.append("逻辑关系已核")
            if row.get("uncertainty"):
                note_parts.append("不确定性：" + str(row["uncertainty"]))
            if row.get("exclusion_reason"):
                note_parts.append("排除理由：" + str(row["exclusion_reason"]))
            lines.append(f"| {cell(unit_id)} | {cell(unit.get('source'))} | {cell(row.get('target'))} | {cell('；'.join(note_parts))} |")
        lines.append("")

    unresolved = []
    for unit in units:
        unit_id = str(unit.get("unit_id") or "")
        row = translated.get(unit_id)
        if row is None or row.get("status") in {"pending", "untranslated", "uncertain", "missing"} or row.get("uncertainty"):
            unresolved.append((unit_id, row))

    checklist = audit.get("human_review_checklist") or []
    lines.extend(["## 不确定性与人工接管", ""])
    if unresolved:
        for unit_id, row in unresolved:
            if row is None:
                lines.append(f"- **{unit_id}**：缺少译文记录；需从该单位人工续译。")
            else:
                reason = row.get("uncertainty") or row.get("exclusion_reason") or "状态尚未完成"
                lines.append(f"- **{unit_id}**（{row.get('status', 'pending')}）：{reason}")
    if checklist:
        lines.append("")
        lines.append("### 需人工复核的高风险句清单")
        lines.append("")
        for item in checklist:
            uid = item.get("unit_id", "")
            reason = item.get("reason", "")
            pages = item.get("pages") or []
            detail = item.get("detail") or ""
            suffix = f"（{detail}）" if detail else ""
            lines.append(f"- **{uid}** [p.{','.join(str(p) for p in pages) if pages else '?'}]：`{reason}`{suffix}")
    if not unresolved and not checklist:
        lines.append("结构化记录中无未决单位或高风险复核提示；仍应结合原论文进行必要的专业语义审校。")

    lines.extend([
        "",
        "---",
        "",
        f"由 `render_bilingual.py` v{VERSION} 根据实际 JSONL、CSV 和审计文件生成。",
        "",
    ])
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    except OSError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"out": str(out), "paragraphs": len(groups), "units": len(units), "audit_passed": passed, "complete": complete}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
