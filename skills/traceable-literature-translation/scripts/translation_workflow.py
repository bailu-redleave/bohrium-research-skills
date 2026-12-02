#!/usr/bin/env python3
"""Deterministic workflow orchestration for traceable scientific literature translation."""

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import hashlib
import json
import os
import re
from collections import OrderedDict
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import audit_translation as audit_lib  # noqa: E402

VERSION = "2.0.0"
GLOSSARY_COLUMNS = ["term_id", "source", "target", "source_variants", "forbidden_targets", "basis"]
PATH_KEY_RE = re.compile(r"(?:path|file|artifact|bilingual|translation|glossary|audit|report)", re.I)


def write_json_atomic(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(str(tmp), str(target))


def write_jsonl_atomic(path, rows):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    clean_rows = [{k: v for k, v in row.items() if k != "__line__"} for row in rows]
    tmp.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in clean_rows), encoding="utf-8", newline="\n")
    os.replace(str(tmp), str(target))


def load_json_strict(path):
    def unique_pairs(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"Duplicate JSON key: {key}")
            obj[key] = value
        return obj

    def invalid_constant(value):
        raise ValueError(f"Non-finite JSON number: {value}")

    text = Path(path).read_text(encoding="utf-8-sig")
    return json.loads(text, object_pairs_hook=unique_pairs, parse_constant=invalid_constant)


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inventory_files(root):
    root_path = Path(root).resolve()
    items = []
    if not root_path.exists():
        return items
    candidates = [root_path] if root_path.is_file() else []
    if root_path.is_dir():
        for current, dirs, files in os.walk(str(root_path), followlinks=False):
            dirs[:] = sorted(d for d in dirs if not Path(current, d).is_symlink())
            for fname in sorted(files):
                candidates.append(Path(current, fname))
    for path in candidates:
        if path.is_symlink():
            continue
        stat = path.stat()
        items.append({
            "path": str(path),
            "relative_path": str(path.relative_to(root_path)) if root_path.is_dir() else path.name,
            "suffix": path.suffix.lower(),
            "size_bytes": stat.st_size,
            "sha256": file_sha256(path),
        })
    return items


def extract_contract_spec(case_obj):
    if not isinstance(case_obj, dict):
        return {"all_fields": [], "required_fields": [], "properties": {}}
    contract = case_obj.get("output_contract")
    if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
        contract = contract["schema"]
    if not isinstance(contract, dict):
        if isinstance(contract, list):
            names = [item if isinstance(item, str) else item.get("name", "") for item in contract if isinstance(item, (str, dict))]
            names = [n for n in names if n]
            return {"all_fields": names, "required_fields": names, "properties": {}}
        return {"all_fields": [], "required_fields": [], "properties": {}}

    props = contract.get("properties") if isinstance(contract.get("properties"), dict) else {}
    required = [x for x in (contract.get("required") or []) if isinstance(x, str)]
    if props:
        all_fields = list(dict.fromkeys(list(props.keys()) + required))
        return {"all_fields": all_fields, "required_fields": required, "properties": props}

    for key in ("fields", "artifacts", "outputs"):
        val = contract.get(key)
        if isinstance(val, dict):
            fields = list(val.keys())
            return {"all_fields": fields, "required_fields": fields, "properties": {k: (v if isinstance(v, dict) else {}) for k, v in val.items()}}
        if isinstance(val, list):
            fields = [x if isinstance(x, str) else str(x.get("name") or x.get("key") or "") for x in val if isinstance(x, (str, dict))]
            fields = [f for f in fields if f]
            return {"all_fields": fields, "required_fields": fields, "properties": {}}

    ignored = {"description", "title", "type", "format", "version", "notes", "instructions", "schema", "$schema"}
    fields = [k for k in contract if k not in ignored]
    return {"all_fields": fields, "required_fields": required or fields, "properties": {}}


def placeholder_for_schema(field_name, prop_schema, case_id):
    if field_name in {"case_id", "id"} and case_id is not None:
        return case_id
    if not isinstance(prop_schema, dict):
        prop_schema = {}
    enum = prop_schema.get("enum")
    if isinstance(enum, list) and enum:
        for preferred in ("partial", "in_progress", "pending", "incomplete"):
            if preferred in enum:
                return preferred
        return enum[0]
    ftype = prop_schema.get("type")
    if isinstance(ftype, list):
        non_null = [t for t in ftype if t != "null"]
        ftype = non_null[0] if non_null else "null"
    if ftype == "null":
        return None
    if ftype == "array":
        if "uncertain" in field_name.lower() or "limit" in field_name.lower():
            return ["translation_in_progress"]
        return []
    if ftype == "object":
        return {}
    if ftype == "boolean":
        return False
    if ftype in {"number", "integer"}:
        return 0
    lower = field_name.lower()
    if lower in {"status", "run_status", "state"}:
        return "partial"
    if "uncertain" in lower or "limitation" in lower:
        return "translation_in_progress"
    return ""


def _detect_user_glossary_rows(inventory):
    imported = []
    for item in inventory:
        path = Path(item["path"])
        if item["suffix"] not in {".csv", ".tsv"}:
            continue
        delimiter = "\t" if item["suffix"] == ".tsv" else ","
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle, delimiter=delimiter)
                if not reader.fieldnames:
                    continue
                lowered = {f.strip().lower(): f for f in reader.fieldnames if f}
                src_col = lowered.get("source") or lowered.get("term") or lowered.get("en")
                tgt_col = lowered.get("target") or lowered.get("translation") or lowered.get("zh")
                if not (src_col and tgt_col):
                    continue
                for idx, row in enumerate(reader, 1):
                    src = (row.get(src_col) or "").strip()
                    tgt = (row.get(tgt_col) or "").strip()
                    if not src or not tgt:
                        continue
                    tid = (row.get(lowered.get("term_id", "")) or "").strip() or f"T{len(imported) + 1:03d}"
                    variants = (row.get(lowered.get("source_variants", "")) or "").strip()
                    forbidden = (row.get(lowered.get("forbidden_targets", "")) or "").strip()
                    basis = (row.get(lowered.get("basis", "")) or "").strip() or f"user_supplied_glossary:{item['relative_path']}"
                    imported.append({
                        "term_id": tid, "source": src, "target": tgt,
                        "source_variants": variants, "forbidden_targets": forbidden, "basis": basis,
                    })
        except (OSError, UnicodeError, csv.Error):
            continue
    return imported


def cmd_init(args):
    work_dir = Path(args.work_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    input_root = Path(args.input_root).expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_obj = {}
    case_path = Path(args.case).expanduser().resolve() if args.case else None
    if case_path and case_path.is_file():
        case_obj = load_json_strict(case_path)
    case_id = case_obj.get("case_id") or case_obj.get("id") or "local-case"

    inventory = inventory_files(input_root)
    task_md_path = None
    for candidate in ([input_root / "task.md"] if input_root.is_dir() else []) + [Path(x["path"]) for x in inventory if Path(x["path"]).name.lower() == "task.md"]:
        if candidate.is_file():
            task_md_path = str(candidate)
            break

    spec = extract_contract_spec(case_obj)
    source_candidates = [x["relative_path"] for x in inventory if x["suffix"] in {".pdf", ".txt", ".md"}]
    user_glossary = _detect_user_glossary_rows(inventory)

    glossary_path = work_dir / "glossary.csv"
    if not glossary_path.exists():
        with glossary_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=GLOSSARY_COLUMNS, lineterminator="\n")
            writer.writeheader()
            for row in user_glossary:
                writer.writerow(row)

    changes_path = work_dir / "change_records.jsonl"
    if not changes_path.exists():
        changes_path.write_text("", encoding="utf-8", newline="\n")

    result_path = output_dir / "result.json"
    result_created = False
    if not result_path.exists() or args.force_init:
        initial_result = OrderedDict()
        if "case_id" not in spec["all_fields"]:
            initial_result["case_id"] = case_id
        for field in spec["all_fields"]:
            initial_result[field] = placeholder_for_schema(field, spec["properties"].get(field, {}), case_id)
        if not spec["all_fields"]:
            initial_result["status"] = "partial"
            initial_result["sources"] = []
            initial_result["uncertainty"] = ["translation_in_progress"]
        write_json_atomic(result_path, initial_result)
        result_created = True

    profile = {
        "tool": "translation_workflow.py",
        "version": VERSION,
        "case_id": case_id,
        "case_path": str(case_path) if case_path and case_path.is_file() else None,
        "task_md_path": task_md_path,
        "input_root": str(input_root),
        "input_file_count": len(inventory),
        "source_candidates": source_candidates,
        "imported_user_glossary_terms": len(user_glossary),
        "contract_spec": spec,
        "inventory": inventory,
    }
    write_json_atomic(work_dir / "case_profile.json", profile)
    print(json.dumps({
        "case_id": case_id,
        "work_dir": str(work_dir),
        "output_dir": str(output_dir),
        "result_created": result_created,
        "imported_glossary_terms": len(user_glossary),
        "source_candidates": source_candidates,
    }, ensure_ascii=False))
    return 0


def _unit_guardrails(source, glossary_entries):
    matched_terms = [e["term_id"] for e in glossary_entries if audit_lib.term_hits(source, e)]
    return {
        "numbers": audit_lib.counter_dict(audit_lib.number_counter(source)),
        "units": audit_lib.counter_dict(audit_lib.unit_counter(source)),
        "comparators": audit_lib.counter_dict(audit_lib.comparator_counter(source)),
        "citations": audit_lib.counter_dict(audit_lib.citation_counter(source)),
        "labels": audit_lib.counter_dict(audit_lib.label_counter(source)),
        "math_spans": audit_lib.counter_dict(audit_lib.math_counter(source)),
        "matched_term_ids": matched_terms,
        "relation_triggers": sorted({m.group(0).lower() for m in audit_lib.RELATION_RE.finditer(source)}),
        "pronoun_triggers": sorted({m.group(0).lower() for m in audit_lib.COREF_PRONOUN_RE.finditer(source)}),
    }


def cmd_make_batches(args):
    units = audit_lib.load_jsonl(args.units)
    glossary = audit_lib.load_glossary(args.glossary)
    existing_map = {}
    if args.translations and Path(args.translations).is_file():
        for row in audit_lib.load_jsonl(args.translations):
            uid = str(row.get("unit_id") or "")
            if uid:
                existing_map[uid] = row

    para_groups = OrderedDict()
    for u in units:
        pid = str(u.get("paragraph_id") or u.get("unit_id"))
        para_groups.setdefault(pid, []).append(u)

    pending_groups = []
    for pid, group in para_groups.items():
        remaining = []
        for u in group:
            uid = str(u.get("unit_id") or "")
            ex = existing_map.get(uid)
            if ex and ex.get("status") in {"translated", "preserved", "excluded"}:
                continue
            remaining.append(u)
        if remaining:
            pending_groups.append((pid, remaining))

    batches = []
    cur_groups = []
    cur_words = 0
    for pid, group in pending_groups:
        words = sum(len(str(u.get("source") or "").split()) for u in group)
        if cur_groups and (len(cur_groups) >= args.max_paragraphs or cur_words + words > args.max_words):
            batches.append(cur_groups)
            cur_groups = []
            cur_words = 0
        cur_groups.append((pid, group))
        cur_words += words
    if cur_groups:
        batches.append(cur_groups)

    out_dir = Path(args.out_dir).expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    unit_index = {str(u.get("unit_id")): idx for idx, u in enumerate(units)}
    batch_index = []

    for bnum, b_groups in enumerate(batches, 1):
        b_units = [u for _, grp in b_groups for u in grp]
        first_uid = str(b_units[0].get("unit_id"))
        start_pos = unit_index.get(first_uid, 0)
        prev_context = []
        for prev_u in units[max(0, start_pos - 2):start_pos]:
            puid = str(prev_u.get("unit_id"))
            prev_row = existing_map.get(puid) or prev_u
            prev_context.append({
                "unit_id": puid,
                "section": prev_u.get("section"),
                "source": prev_u.get("source"),
                "target": prev_row.get("target", ""),
            })

        matched_ids = set()
        enriched_units = []
        for u in b_units:
            g = _unit_guardrails(str(u.get("source") or ""), glossary)
            matched_ids.update(g["matched_term_ids"])
            enriched_units.append({
                "unit_id": u.get("unit_id"),
                "paragraph_id": u.get("paragraph_id"),
                "pages": u.get("pages"),
                "section": u.get("section"),
                "kind": u.get("kind"),
                "source": u.get("source"),
                "normalization": u.get("normalization", []),
                "guardrails": g,
            })

        active_glossary = [
            {k: e[k] for k in GLOSSARY_COLUMNS}
            for e in glossary if e["term_id"] in matched_ids
        ]
        batch_id = f"batch_{bnum:03d}"
        batch_obj = {
            "batch_id": batch_id,
            "paragraph_count": len(b_groups),
            "unit_count": len(enriched_units),
            "word_count": sum(len(str(u.get("source") or "").split()) for u in enriched_units),
            "pages": sorted({p for u in enriched_units for p in (u.get("pages") or [])}),
            "sections": list(dict.fromkeys(str(u.get("section") or "Unknown") for u in enriched_units)),
            "previous_context": prev_context,
            "active_glossary": active_glossary,
            "units": enriched_units,
        }
        batch_file = out_dir / f"{batch_id}.json"
        write_json_atomic(batch_file, batch_obj)
        batch_index.append({
            "batch_id": batch_id,
            "file": batch_file.name,
            "unit_count": batch_obj["unit_count"],
            "word_count": batch_obj["word_count"],
            "pages": batch_obj["pages"],
        })

    write_json_atomic(out_dir / "batches_index.json", {"total_batches": len(batch_index), "batches": batch_index})
    print(json.dumps({"out_dir": str(out_dir), "total_batches": len(batch_index), "pending_units": sum(b["unit_count"] for b in batch_index)}, ensure_ascii=False))
    return 0


def _load_patch_rows(path):
    p = Path(path)
    raw = p.read_text(encoding="utf-8-sig").strip()
    if not raw:
        return []
    if raw.startswith("["):
        data = json.loads(raw)
        if not isinstance(data, list):
            raise ValueError("JSON patch array must be a list of objects")
        return data
    if raw.startswith("{"):
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict) and isinstance(obj.get("units"), list):
                return obj["units"]
        except json.JSONDecodeError:
            pass
    return audit_lib.load_jsonl(path)


def _next_change_sequence(changes_path):
    if not changes_path or not Path(changes_path).is_file():
        return 1
    rows = audit_lib.load_jsonl(changes_path)
    if not rows:
        return 1
    return max(int(r.get("sequence") or 0) for r in rows) + 1


def _append_changes(changes_path, records):
    if not changes_path or not records:
        return
    existing = audit_lib.load_jsonl(changes_path) if Path(changes_path).is_file() else []
    write_jsonl_atomic(changes_path, existing + records)


def cmd_apply_batch(args):
    rows = audit_lib.load_jsonl(args.translations)
    glossary = audit_lib.load_glossary(args.glossary)
    patches = _load_patch_rows(args.patch)

    row_by_id = {str(r.get("unit_id") or ""): r for r in rows if r.get("unit_id")}
    updated_count = 0
    glossary_warnings = []
    change_records = []
    seq = _next_change_sequence(args.changes)

    for patch in patches:
        uid = str(patch.get("unit_id") or "")
        if not uid or uid not in row_by_id:
            raise ValueError(f"Unknown unit_id in patch: {uid!r}")
        row = row_by_id[uid]
        old_status = row.get("status")
        old_target = row.get("target")

        for field in ("status", "target", "translation_note", "relation_checked", "uncertainty", "exclusion_reason"):
            if field in patch:
                row[field] = patch[field]

        manual_ids = patch.get("term_ids") if isinstance(patch.get("term_ids"), list) else row.get("term_ids", [])
        term_ids = set(str(x) for x in manual_ids)
        source = str(row.get("source") or "")
        target = str(row.get("target") or "")
        status = str(row.get("status") or "pending")

        if status in {"translated", "uncertain"} and target:
            for entry in glossary:
                if not entry["term_id"] or not entry["source"] or not entry["target"]:
                    continue
                if audit_lib.term_hits(source, entry):
                    tid = entry["term_id"]
                    pat = audit_lib.phrase_pattern(entry["target"])
                    if pat and pat.search(target):
                        term_ids.add(tid)
                    else:
                        glossary_warnings.append({"unit_id": uid, "term_id": tid, "expected_target": entry["target"]})
        row["term_ids"] = sorted(term_ids)
        updated_count += 1

        if args.changes and old_status != "pending" and old_target != row.get("target"):
            change_records.append({
                "sequence": seq,
                "unit_id": uid,
                "field": "target",
                "before": old_target,
                "after": row.get("target"),
                "reason": patch.get("change_reason") or "batch_revision",
            })
            seq += 1

    write_jsonl_atomic(args.translations, rows)
    if change_records:
        _append_changes(args.changes, change_records)
    print(json.dumps({
        "translations": str(Path(args.translations).resolve()),
        "updated_units": updated_count,
        "glossary_warnings": glossary_warnings,
    }, ensure_ascii=False))
    return 0


def cmd_sync_glossary(args):
    rows = audit_lib.load_jsonl(args.translations)
    glossary = audit_lib.load_glossary(args.glossary)
    changes_path = args.changes
    seq = _next_change_sequence(changes_path)
    change_records = []
    synced_units = 0
    backfilled_units = 0

    for row in rows:
        uid = str(row.get("unit_id") or "")
        status = str(row.get("status") or "pending")
        if status not in {"translated", "uncertain"}:
            continue
        source = str(row.get("source") or "")
        target = str(row.get("target") or "")
        orig_target = target
        term_ids = set(str(x) for x in (row.get("term_ids") or []))
        orig_ids = set(term_ids)

        for entry in glossary:
            tid = entry["term_id"]
            if not tid or not entry["source"] or not entry["target"]:
                continue
            if not audit_lib.term_hits(source, entry):
                continue
            if args.backfill:
                forbidden = sorted(
                    [v.strip() for v in entry["forbidden_targets"].split("|") if v.strip()],
                    key=len, reverse=True,
                )
                for bad in forbidden:
                    if bad in target:
                        target = target.replace(bad, entry["target"])
            pat = audit_lib.phrase_pattern(entry["target"])
            if pat and pat.search(target):
                term_ids.add(tid)

        if target != orig_target:
            row["target"] = target
            backfilled_units += 1
            if changes_path:
                change_records.append({
                    "sequence": seq,
                    "unit_id": uid,
                    "field": "target",
                    "before": orig_target,
                    "after": target,
                    "reason": "glossary_backfill",
                })
                seq += 1
        if term_ids != orig_ids:
            row["term_ids"] = sorted(term_ids)
            synced_units += 1

    write_jsonl_atomic(args.translations, rows)
    if change_records:
        _append_changes(changes_path, change_records)
    print(json.dumps({
        "translations": str(Path(args.translations).resolve()),
        "synced_term_ids": synced_units,
        "backfilled_targets": backfilled_units,
    }, ensure_ascii=False))
    return 0


def _type_matches(value, expected_type):
    if isinstance(expected_type, list):
        return any(_type_matches(value, t) for t in expected_type)
    if expected_type == "null":
        return value is None
    if expected_type == "string":
        return isinstance(value, str)
    if expected_type == "boolean":
        return isinstance(value, bool)
    if expected_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected_type == "array":
        return isinstance(value, list)
    if expected_type == "object":
        return isinstance(value, dict)
    return True


def cmd_check_contract(args):
    errors = []
    warnings = []
    output_dir = Path(args.output_dir).expanduser().resolve()
    result_path = Path(args.result).expanduser().resolve()

    try:
        result = load_json_strict(result_path)
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"passed": False, "errors": [f"Cannot load result JSON: {exc}"]}, ensure_ascii=False))
        return 1

    if not isinstance(result, dict):
        print(json.dumps({"passed": False, "errors": ["result.json top-level must be a JSON object"]}, ensure_ascii=False))
        return 1

    if args.case:
        case_obj = load_json_strict(args.case)
        expected_id = case_obj.get("case_id") or case_obj.get("id")
        if expected_id is not None and result.get("case_id") != expected_id and result.get("id") != expected_id:
            errors.append(f"case_id mismatch: expected {expected_id!r}, got {result.get('case_id')!r}")
        spec = extract_contract_spec(case_obj)
        fields_to_check = spec["all_fields"] if args.harness_contract else spec["required_fields"]
        for field in fields_to_check:
            if field not in result:
                errors.append(f"Missing contract field: {field}")
                continue
            prop = spec["properties"].get(field, {})
            if isinstance(prop, dict):
                if "type" in prop and not _type_matches(result[field], prop["type"]):
                    errors.append(f"Field {field} type mismatch: expected {prop['type']}, got {type(result[field]).__name__}")
                if "enum" in prop and isinstance(prop["enum"], list) and result[field] not in prop["enum"]:
                    errors.append(f"Field {field} value {result[field]!r} not in enum {prop['enum']}")

    # Check referenced artifact paths
    def _scan_paths(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str) and v.strip() and PATH_KEY_RE.search(str(k)):
                    cand = Path(v)
                    if not cand.is_absolute():
                        cand = output_dir / v
                    if not cand.exists() and Path(v).name:
                        cand_alt = output_dir / Path(v).name
                        if cand_alt.exists():
                            cand = cand_alt
                    if not cand.is_file() or cand.stat().st_size == 0:
                        errors.append(f"Referenced artifact missing or empty for {k}: {v}")
                elif isinstance(v, (dict, list)):
                    _scan_paths(v)
        elif isinstance(obj, list):
            for item in obj:
                _scan_paths(item)

    _scan_paths(result)

    if args.audit:
        audit_obj = load_json_strict(args.audit)
        status_val = str(result.get("status") or result.get("run_status") or "").lower()
        if status_val in {"success", "completed", "complete", "done"}:
            if not audit_obj.get("passed") or not audit_obj.get("complete"):
                errors.append(f"Result status {status_val!r} claims completion while audit passed={audit_obj.get('passed')} complete={audit_obj.get('complete')}")

    passed = not errors
    print(json.dumps({"passed": passed, "errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 0 if passed else 1


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Inspect inputs and initialize partial result.json and glossary")
    p_init.add_argument("--case", help="Path to case.json")
    p_init.add_argument("--input-root", required=True, help="Directory with input materials")
    p_init.add_argument("--work-dir", required=True, help="Working directory")
    p_init.add_argument("--output-dir", required=True, help="Output directory")
    p_init.add_argument("--force-init", action="store_true", help="Overwrite existing result.json")
    p_init.set_defaults(func=cmd_init)

    p_batch = sub.add_parser("make-batches", help="Split pending units into paragraph-aware context batches")
    p_batch.add_argument("--units", required=True, help="scope_units.jsonl")
    p_batch.add_argument("--glossary", required=True, help="glossary.csv")
    p_batch.add_argument("--translations", help="Existing translation.jsonl to skip finalized units")
    p_batch.add_argument("--out-dir", required=True, help="Output directory for batch JSON files")
    p_batch.add_argument("--max-words", type=int, default=1200)
    p_batch.add_argument("--max-paragraphs", type=int, default=8)
    p_batch.set_defaults(func=cmd_make_batches)

    p_apply = sub.add_parser("apply-batch", help="Apply translated batch patch and auto-verify term_ids")
    p_apply.add_argument("--translations", required=True, help="translation.jsonl to update in place")
    p_apply.add_argument("--glossary", required=True, help="glossary.csv")
    p_apply.add_argument("--patch", required=True, help="JSON or JSONL file of translated units")
    p_apply.add_argument("--changes", help="Optional change_records.jsonl")
    p_apply.set_defaults(func=cmd_apply_batch)

    p_sync = sub.add_parser("sync-glossary", help="Sync term_ids and optionally backfill forbidden targets")
    p_sync.add_argument("--translations", required=True, help="translation.jsonl")
    p_sync.add_argument("--glossary", required=True, help="glossary.csv")
    p_sync.add_argument("--changes", help="Optional change_records.jsonl")
    p_sync.add_argument("--backfill", action="store_true", help="Replace forbidden_targets with locked target")
    p_sync.set_defaults(func=cmd_sync_glossary)

    p_check = sub.add_parser("check-contract", help="Validate result.json against case contract and audit")
    p_check.add_argument("--case", help="Path to case.json")
    p_check.add_argument("--result", required=True, help="Path to result.json")
    p_check.add_argument("--output-dir", required=True, help="Output directory")
    p_check.add_argument("--audit", help="Optional audit.json for status honesty check")
    p_check.add_argument("--harness-contract", action="store_true", help="Require all declared contract fields")
    p_check.set_defaults(func=cmd_check_contract)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError, csv.Error) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
