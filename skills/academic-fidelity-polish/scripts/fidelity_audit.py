#!/usr/bin/env python3
"""Stage 3: Deterministic fidelity, epistemic-tier, terminology, style & contract auditor.

Pure Python 3.9+ stdlib. A passing audit is a reproducible complement to—never a
substitute for—sentence-by-sentence semantic readback.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import sys
sys.dont_write_bytecode = True
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from invariants_core import (
    classify_epistemic_shifts,
    compute_invariants,
    normalize_newlines,
    scan_manuscript_consistency,
    scan_unit_diagnostics,
    term_present,
)


ALLOWED_CATEGORIES = {
    "grammar", "syntax", "spelling", "collocation", "punctuation",
    "terminology", "style", "concision", "cohesion", "formatting",
    "translation", "none",
}
REQUIRED_EDIT_FIELDS = {
    "id", "source_ref", "source", "polished", "action", "categories",
    "reason", "uncertainty",
}
TOOL_VERSION = "2.0.0"


def serializable(value: Any) -> Any:
    if isinstance(value, Counter):
        return dict(sorted(value.items()))
    if isinstance(value, dict):
        return {key: serializable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [serializable(item) for item in value]
    return value


def counter_diff(before: Counter[str], after: Counter[str], presence_only: bool = False) -> list[dict[str, Any]]:
    if presence_only:
        b = Counter({k: 1 for k, v in before.items() if v > 0})
        a = Counter({k: 1 for k, v in after.items() if v > 0})
        before, after = b, a
    return [
        {"token": token, "source": before.get(token, 0), "target": after.get(token, 0)}
        for token in sorted(set(before) | set(after))
        if before.get(token, 0) != after.get(token, 0)
    ]


def read_utf8(path: Path) -> str:
    data = path.read_bytes()
    text = data.decode("utf-8-sig", errors="strict")
    if "\x00" in text:
        raise ValueError(f"NUL byte found in {path}")
    return normalize_newlines(text)


def strict_json(text: str) -> Any:
    def unique_pairs(items):
        value = {}
        for key, child in items:
            if key in value:
                raise ValueError(f"duplicate JSON key: {key}")
            value[key] = child
        return value

    def reject_constant(value):
        raise ValueError(f"non-finite JSON constant: {value}")

    return json.loads(text, object_pairs_hook=unique_pairs, parse_constant=reject_constant)


def load_json(path: Path) -> Any:
    return strict_json(read_utf8(path))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    records = []
    for line_number, line in enumerate(read_utf8(path).split("\n"), start=1):
        if not line.strip():
            continue
        try:
            record = strict_json(line)
        except ValueError as exc:
            raise ValueError(f"{path}:{line_number}: invalid JSON: {exc}") from exc
        if not isinstance(record, dict):
            raise ValueError(f"{path}:{line_number}: each record must be a JSON object")
        record["__line__"] = line_number
        records.append(record)
    return records


def all_occurrences(haystack: str, needle: str) -> list[int]:
    starts = []
    cursor = 0
    while True:
        index = haystack.find(needle, cursor)
        if index < 0:
            return starts
        starts.append(index)
        cursor = index + max(1, len(needle))


def locate_spans(
    records: list[dict[str, Any]],
    field: str,
    full_text: str,
    occurrence_field: str,
    errors: list[dict[str, Any]],
) -> tuple[list[tuple[int, int]], list[bool]]:
    spans: list[tuple[int, int]] = []
    ordered = True
    previous_start = -1
    next_start = 0
    used: list[tuple[int, int]] = []

    def overlaps_used(start: int, end: int) -> bool:
        return any(start < old_end and end > old_start for old_start, old_end in used)

    for record in records:
        value = record[field]
        record_id = record["id"]
        requested = record.get(occurrence_field)
        if requested is not None:
            starts = all_occurrences(full_text, value)
            if type(requested) is not int or requested < 1 or requested > len(starts):
                errors.append({
                    "check": "edit_provenance",
                    "id": record_id,
                    "message": f"invalid {occurrence_field}; available occurrences: {len(starts)}",
                })
                spans.append((-1, -1))
                continue
            candidates = [starts[requested - 1]]
        else:
            forward = full_text.find(value, next_start)
            candidates = [forward] if forward >= 0 else all_occurrences(full_text, value)
        chosen = None
        for start in candidates:
            end = start + len(value)
            if start >= next_start or not overlaps_used(start, end):
                chosen = start
                break
        if chosen is None:
            errors.append({
                "check": "edit_provenance",
                "id": record_id,
                "message": f"{field} text was not found as a unique unused occurrence in the corresponding full text",
            })
            spans.append((-1, -1))
            continue
        end = chosen + len(value)
        spans.append((chosen, end))
        used.append((chosen, end))
        if chosen < previous_start:
            ordered = False
        previous_start = max(previous_start, chosen)
        next_start = max(next_start, end)
    return spans, [ordered]


def nonwhitespace_coverage(text: str, spans: Iterable[tuple[int, int]]) -> dict[str, Any]:
    valid = sorted((start, end) for start, end in spans if start >= 0 and end > start)
    merged: list[list[int]] = []
    for start, end in valid:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    prefix = [0] * (len(text) + 1)
    for index, char in enumerate(text):
        prefix[index + 1] = prefix[index] + (0 if char.isspace() else 1)
    covered = sum(prefix[end] - prefix[start] for start, end in merged)
    total = prefix[-1]
    ratio = 1.0 if total == 0 else covered / total
    return {
        "covered_nonwhitespace": covered,
        "total_nonwhitespace": total,
        "percent": round(ratio * 100, 6),
        "complete": covered == total,
    }


def _compare_numbers(before: dict[str, Any], after: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (hard_diffs, formatting_only_comma_diffs). Any digit/sig-fig/sign change is a hard diff."""
    hard = counter_diff(before["numbers_norm"], after["numbers_norm"])
    exact = counter_diff(before["numbers"], after["numbers"])
    fmt_only = exact if (not hard and exact) else []
    return hard, fmt_only


def _compare_protected_blocks(before_pb: dict[str, list[str]], after_pb: dict[str, list[str]]) -> dict[str, Any]:
    diffs: dict[str, Any] = {}
    for key in ("code_blocks", "inline_code", "urls", "dois", "bohr_media"):
        if before_pb[key] != after_pb[key]:
            diffs[key] = {"source": before_pb[key], "target": after_pb[key]}
    return diffs


def validate_edit_records(
    records: list[dict[str, Any]],
    source: str,
    target: str,
    require_full_coverage: bool,
    cross_lingual: bool,
    strict_crossref_surface: bool,
    errors: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    seen_ids = set()
    clean_records = []
    for record in records:
        record_id = str(record.get("id", f"line {record['__line__']}"))
        missing = sorted(REQUIRED_EDIT_FIELDS - set(record))
        if missing:
            errors.append({"check": "edit_schema", "id": record_id, "message": f"missing fields: {missing}"})
            continue
        if not isinstance(record["id"], str) or not record["id"].strip():
            errors.append({"check": "edit_schema", "id": record_id, "message": "id must be a nonempty string"})
            continue
        if record["id"] in seen_ids:
            errors.append({"check": "edit_schema", "id": record_id, "message": "duplicate id"})
            continue
        seen_ids.add(record["id"])
        string_fields = ["source_ref", "source", "polished", "action", "reason", "uncertainty"]
        if any(not isinstance(record[field], str) for field in string_fields):
            errors.append({"check": "edit_schema", "id": record_id, "message": "text fields must be strings"})
            continue
        if not record["source_ref"].strip() or not record["source"] or not record["polished"]:
            errors.append({"check": "edit_schema", "id": record_id, "message": "source_ref, source and polished must be nonempty"})
            continue
        if record["action"] not in {"edit", "keep"}:
            errors.append({"check": "edit_schema", "id": record_id, "message": "action must be edit or keep"})
            continue
        categories = record["categories"]
        if (
            not isinstance(categories, list)
            or not categories
            or any(not isinstance(category, str) for category in categories)
            or any(category not in ALLOWED_CATEGORIES for category in categories)
        ):
            errors.append({"check": "edit_schema", "id": record_id, "message": "invalid categories"})
            continue
        if record["action"] == "keep":
            if record["source"] != record["polished"] or categories != ["none"]:
                errors.append({"check": "edit_schema", "id": record_id, "message": "keep requires identical source/polished and categories [none]"})
                continue
        else:
            if record["source"] == record["polished"] or "none" in categories or not record["reason"].strip():
                errors.append({"check": "edit_schema", "id": record_id, "message": "edit requires changed text, a concrete reason and non-none categories"})
                continue
        clean_records.append(record)

    source_spans, source_order = locate_spans(clean_records, "source", source, "source_occurrence", errors)
    target_spans, target_order = locate_spans(clean_records, "polished", target, "target_occurrence", errors)
    if not source_order[0] or not target_order[0]:
        warnings.append({"check": "edit_order", "message": "edit records do not follow document order"})

    source_coverage = nonwhitespace_coverage(source, source_spans)
    target_coverage = nonwhitespace_coverage(target, target_spans)
    if require_full_coverage:
        if not source_coverage["complete"]:
            errors.append({"check": "source_coverage", "message": "edit records omit source content", "details": source_coverage})
        if not target_coverage["complete"]:
            errors.append({"check": "target_coverage", "message": "edit records omit target content or target contains unrecorded content", "details": target_coverage})

    local_issues = []
    local_warnings = []
    for record in clean_records:
        if record["source"] == record["polished"]:
            continue
        before = compute_invariants(record["source"], cross_lingual=cross_lingual)
        after = compute_invariants(record["polished"], cross_lingual=cross_lingual)
        issue: dict[str, Any] = {"id": record["id"], "differences": {}}

        num_hard, _ = _compare_numbers(before, after)
        if num_hard:
            issue["differences"]["numbers"] = num_hard
        for key in ("measurements", "numeric_bounds", "sci_tokens"):
            diff = counter_diff(before[key], after[key])
            if diff:
                issue["differences"][key] = diff
        for key in ("math", "citations", "crossrefs"):
            if before[key] != after[key]:
                issue["differences"][key] = {"source": before[key], "target": after[key]}
        if strict_crossref_surface and before["crossrefs_surface"] != after["crossrefs_surface"]:
            issue["differences"]["crossrefs_surface"] = {
                "source": before["crossrefs_surface"],
                "target": after["crossrefs_surface"],
            }
        pb_diffs = _compare_protected_blocks(before["protected_blocks"], after["protected_blocks"])
        if pb_diffs:
            issue["differences"]["protected_blocks"] = pb_diffs

        if issue["differences"]:
            local_issues.append(issue)

        differences: dict[str, Any] = {}
        for key in ("epistemic_tiers", "negations", "claim_relations", "scope_bounds"):
            diff = counter_diff(before[key], after[key], presence_only=cross_lingual)
            if diff:
                differences[key] = diff
        if differences:
            shifts = classify_epistemic_shifts(before, after)
            local_warnings.append({
                "id": record["id"],
                "source_ref": record["source_ref"],
                "shift_labels": shifts,
                "differences": differences,
            })

    if local_issues:
        errors.append({
            "check": "edit_invariants",
            "message": "one or more edit records change protected tokens locally",
            "details": local_issues[:100],
            "truncated": len(local_issues) > 100,
        })
    if local_warnings:
        warnings.append({
            "check": "edit_claim_scope",
            "message": "Review changes in epistemic strength, negation, causality or scope per edit.",
            "details": local_warnings[:100],
            "truncated": len(local_warnings) > 100,
        })

    summary = {
        "record_count": len(records),
        "valid_record_count": len(clean_records),
        "edited_record_count": sum(1 for r in clean_records if r["action"] == "edit"),
        "kept_record_count": sum(1 for r in clean_records if r["action"] == "keep"),
        "uncertainty_record_count": sum(1 for r in clean_records if r["uncertainty"].strip()),
        "source_coverage": source_coverage,
        "target_coverage": target_coverage,
        "local_issue_count": len(local_issues),
        "local_claim_warning_count": len(local_warnings),
    }
    return summary, clean_records


def assemble_target(source: str, records: list[dict[str, Any]]) -> str:
    """Build editable text in original order, preserving inter-unit whitespace."""
    if not source.strip() or not records:
        raise ValueError("assembly requires nonempty source and at least one edit record")
    cursor = 0
    pieces = []
    for record in records:
        original, polished = record.get("source"), record.get("polished")
        if not isinstance(original, str) or not original.strip() or not isinstance(polished, str) or not polished.strip():
            raise ValueError(f"edit line {record['__line__']} requires nonempty source and polished text")
        start = source.find(original, cursor)
        if start < 0 or source[cursor:start].strip():
            line = source.count("\n", 0, cursor) + 1
            raise ValueError(f"edit line {record['__line__']} omits or reorders source starting near line {line}")
        if "source_occurrence" in record:
            occurrences = all_occurrences(source, original)
            occurrence = record["source_occurrence"]
            if type(occurrence) is not int or not 1 <= occurrence <= len(occurrences) or occurrences[occurrence - 1] != start:
                raise ValueError(f"edit line {record['__line__']} identifies the wrong source_occurrence")
        pieces.extend((source[cursor:start], polished))
        cursor = start + len(original)
    if source[cursor:].strip():
        raise ValueError("edit records omit the end of the source")
    pieces.append(source[cursor:])
    return "".join(pieces)


def _abbreviation_defined_at_first_use(text: str, full_form: str, abbreviation: str, canonical_zh: str = "") -> tuple[str, list[int]]:
    """Verify first standalone use of abbreviation is properly defined (English or Chinese-English)."""
    abbr_re = re.compile(r"(?<![A-Za-z0-9])" + re.escape(abbreviation) + r"(?:s)?(?![A-Za-z0-9])")
    first = abbr_re.search(text)
    if not first:
        return "abbreviation_absent", []

    # Build flexible academic definition patterns:
    # 1. Full Form (ABBR) / full form (ABBR) / Full Forms (ABBRs) (case-insensitive on first letter)
    ff_esc = re.escape(full_form)
    patterns = [
        # English: Full Form (ABBR) or Full Forms (ABBRs) or Full Form（ABBR）
        re.compile(
            ff_esc + r"(?:s)?\s*(?:\(\s*(" + re.escape(abbreviation) + r"s?)\s*\)|（\s*(" + re.escape(abbreviation) + r"s?)\s*）)",
            re.IGNORECASE,
        ),
        # Chinese-English: 中文全称（English Full Form, ABBR） or (English Full Form, ABBR)
        re.compile(
            r"(?:\(|（)\s*" + ff_esc + r"(?:s)?\s*[,，;；]\s*(" + re.escape(abbreviation) + r"s?)\s*(?:\)|）)",
            re.IGNORECASE,
        ),
    ]
    if canonical_zh:
        zh_esc = re.escape(canonical_zh)
        patterns.append(
            re.compile(
                zh_esc + r"\s*(?:\(|（)\s*(?:" + ff_esc + r"\s*[,，]\s*)?(" + re.escape(abbreviation) + r"s?)\s*(?:\)|）)",
                re.IGNORECASE,
            )
        )

    for pat in patterns:
        for match in pat.finditer(text):
            for grp_idx in range(1, pat.groups + 1):
                if match.group(grp_idx) is not None and first.start() == match.start(grp_idx):
                    return "pass", [first.start()]
    return "fail", [first.start()]


def _split_abstract_and_body(text: str) -> list[tuple[str, str]]:
    """Split text into Abstract vs Main Body segments if an Abstract heading is present."""
    abs_m = re.search(r"(?:^|\n)(?:#{1,3}\s*|\\section\*?\{)(?:Abstract|摘要)(?:\})?[ \t]*\n", text, re.IGNORECASE)
    if not abs_m:
        return [("full_document", text)]
    rest = text[abs_m.end():]
    next_sec = re.search(r"\n(?:#{1,3}\s+|\\section\*?\{)", rest)
    if not next_sec:
        return [("abstract", rest)]
    abstract_text = rest[:next_sec.start()]
    body_text = rest[next_sec.start():]
    return [("abstract", abstract_text), ("body", body_text)]


def audit_termbase(
    path: Path,
    target: str,
    errors: list[dict[str, Any]],
    source: str = "",
    records: list[dict[str, Any]] | None = None,
    cross_lingual: bool = False,
    section_abbr_check: bool = False,
) -> dict[str, Any]:
    data = load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("terms"), list):
        raise ValueError("termbase must be an object containing a terms array")
    terms = data["terms"]
    for index, term in enumerate(terms):
        if not isinstance(term, dict) or not isinstance(term.get("canonical"), str) or not term["canonical"]:
            raise ValueError(f"termbase term {index} requires a nonempty canonical string")
        aliases = term.get("aliases", [])
        if not isinstance(aliases, list) or any(not isinstance(alias, str) for alias in aliases):
            raise ValueError(f"termbase term {index} aliases must be strings")
        aliases_zh = term.get("aliases_zh", [])
        if not isinstance(aliases_zh, list) or any(not isinstance(alias, str) for alias in aliases_zh):
            raise ValueError(f"termbase term {index} aliases_zh must be strings")
        full_form = term.get("full_form")
        abbreviation = term.get("abbreviation")
        if full_form or abbreviation:
            if not isinstance(full_form, str) or not full_form or not isinstance(abbreviation, str) or not abbreviation:
                raise ValueError(f"termbase term {index} requires both full_form and abbreviation")

    alias_owners: dict[str, set[str]] = {}
    definition_owners: dict[str, set[tuple[Any, Any]]] = {}
    abbreviation_full_forms: dict[str, set[str]] = {}
    for term in terms:
        canonical = term["canonical"]
        declared_abbr = term.get("abbreviation")
        for alias in set(term.get("aliases", [])):
            # Do not treat a term's own declared abbreviation as a conflicting alias.
            if alias and alias != canonical and alias != declared_abbr:
                alias_owners.setdefault(alias, set()).add(canonical)
        definition_owners.setdefault(canonical, set()).add((term.get("full_form"), declared_abbr))
        if declared_abbr:
            abbreviation_full_forms.setdefault(declared_abbr, set()).add(term["full_form"])

    conflicts: list[dict[str, Any]] = []
    for alias, owners in sorted(alias_owners.items()):
        if len(owners) > 1:
            conflicts.append({"kind": "alias_has_multiple_canonicals", "alias": alias, "canonicals": sorted(owners)})
    for canonical, definitions in sorted(definition_owners.items()):
        other_owners = sorted(alias_owners.get(canonical, set()) - {canonical})
        if other_owners:
            conflicts.append({"kind": "canonical_is_another_terms_alias", "canonical": canonical, "other_canonicals": other_owners})
        if len(definitions) > 1:
            conflicts.append({
                "kind": "canonical_has_multiple_definitions",
                "canonical": canonical,
                "definitions": sorted(
                    [list(item) for item in definitions],
                    key=lambda item: json.dumps(item, ensure_ascii=False),
                ),
            })
    for abbreviation, full_forms in sorted(abbreviation_full_forms.items()):
        if len(full_forms) > 1:
            conflicts.append({"kind": "abbreviation_has_multiple_full_forms", "abbreviation": abbreviation, "full_forms": sorted(full_forms)})
    if conflicts:
        errors.append({
            "check": "termbase_conflict",
            "message": "termbase contains conflicting canonical, alias or abbreviation mappings",
            "details": conflicts,
        })

    segments = _split_abstract_and_body(target) if section_abbr_check else [("full_document", target)]
    results = []
    for term in terms:
        canonical = term["canonical"]
        canonical_zh = term.get("canonical_zh", "") or ""
        aliases = term.get("aliases", [])
        aliases_zh = term.get("aliases_zh", [])
        declared_abbr = term.get("abbreviation")
        cs = term.get("case_sensitive")

        remaining = sorted({
            alias for alias in aliases
            if alias and alias != canonical and alias != declared_abbr and term_present(target, alias, case_sensitive=cs)
        })
        remaining_zh = sorted({
            alias for alias in aliases_zh
            if alias and alias != canonical_zh and term_present(target, alias, case_sensitive=True)
        })
        all_remaining = remaining + remaining_zh
        if all_remaining:
            errors.append({
                "check": "terminology",
                "message": f"noncanonical aliases remain for {canonical}",
                "details": all_remaining,
            })

        # Locked-term scope check per edited unit (supports bilingual ZH<->EN alignment too!)
        source_forms = [v for v in [canonical, *aliases, declared_abbr, canonical_zh, *aliases_zh] if v]
        accepted_forms = [v for v in [canonical, declared_abbr] if v]
        if canonical_zh and not cross_lingual:
            accepted_forms.append(canonical_zh)
        elif canonical_zh and cross_lingual:
            # In bilingual mode, accept either canonical EN, canonical ZH, or abbreviation depending on target language
            accepted_forms.append(canonical_zh)

        replaced_or_lost = []
        for record in records or []:
            before, after = record.get("source"), record.get("polished")
            if isinstance(before, str) and isinstance(after, str) and before != after:
                in_before = any(term_present(before, form, case_sensitive=cs if form != declared_abbr else True) for form in source_forms)
                in_after = any(term_present(after, form, case_sensitive=cs if form != declared_abbr else True) for form in accepted_forms)
                if in_before and not in_after:
                    replaced_or_lost.append(record.get("id"))
        if replaced_or_lost:
            errors.append({
                "check": "terminology_scope",
                "message": f"{canonical} disappeared from original units",
                "details": replaced_or_lost,
            })
        elif not records and any(term_present(source, form, case_sensitive=cs) for form in source_forms) and not any(term_present(target, form, case_sensitive=cs) for form in accepted_forms):
            errors.append({"check": "terminology_scope", "message": f"{canonical} disappeared from the draft"})

        abbreviation_check = "not_requested"
        full_form = term.get("full_form")
        if full_form and declared_abbr:
            if len(abbreviation_full_forms.get(declared_abbr, set())) > 1:
                abbreviation_check = "conflict"
            else:
                seg_results = {}
                any_fail = False
                any_pass = False
                for seg_name, seg_text in segments:
                    st, _ = _abbreviation_defined_at_first_use(seg_text, full_form, declared_abbr, canonical_zh)
                    seg_results[seg_name] = st
                    if st == "fail":
                        any_fail = True
                        errors.append({
                            "check": "abbreviation_first_use",
                            "message": f"first standalone {declared_abbr} in {seg_name} is not defined as {full_form} ({declared_abbr})",
                        })
                    elif st == "pass":
                        any_pass = True
                if any_fail:
                    abbreviation_check = "fail"
                elif any_pass:
                    abbreviation_check = "pass"
                else:
                    abbreviation_check = "abbreviation_absent"

        results.append({
            "canonical": canonical,
            "canonical_zh": canonical_zh or None,
            "remaining_aliases": all_remaining,
            "abbreviation_first_use": abbreviation_check,
            "unmatched_edit_ids": replaced_or_lost,
        })

    return {
        "path": str(path),
        "term_count": len(results),
        "conflict_count": len(conflicts),
        "conflicts": conflicts,
        "terms": results,
    }


def load_style_profile(style_arg: str | None) -> dict[str, Any] | None:
    if not style_arg or style_arg == "auto":
        return None
    p = Path(style_arg)
    if p.is_file():
        return load_json(p)
    profiles_file = SKILL_ROOT / "assets" / "style-profiles.json"
    if not profiles_file.is_file():
        raise ValueError(f"style profiles file not found: {profiles_file}")
    data = load_json(profiles_file)
    profiles = data.get("profiles", {})
    if style_arg not in profiles:
        raise ValueError(f"unknown style profile '{style_arg}'; available: {sorted(profiles)}")
    return {"name": style_arg, **profiles[style_arg]}


def audit_style_profile(
    profile: dict[str, Any],
    target: str,
    records: list[dict[str, Any]] | None,
    warnings: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run style-profile checks (contractions, hype, colloquialisms, UK/US mix, crossref consistency)."""
    pseudo_units = (
        [{"id": r["id"], "source": r["polished"], "protected": False} for r in records]
        if records
        else [{"id": "DOC", "source": target, "protected": False}]
    )
    consistency = scan_manuscript_consistency(pseudo_units)
    rule_hits: list[dict[str, Any]] = []
    banned_codes = set(profile.get("flag_codes", []))
    for u in pseudo_units:
        for finding in scan_unit_diagnostics(u["source"]):
            if not banned_codes or finding["code"] in banned_codes:
                rule_hits.append({"id": u["id"], **finding})

    style_issues: list[dict[str, Any]] = []
    if profile.get("enforce_spelling_consistency", True) and consistency["uk_us_spelling_mix"]["detected"]:
        style_issues.append({"kind": "uk_us_spelling_mix", "details": consistency["uk_us_spelling_mix"]})
    if profile.get("enforce_crossref_consistency", True) and consistency["crossref_style_mix"]:
        style_issues.append({"kind": "crossref_style_mix", "details": consistency["crossref_style_mix"]})
    if profile.get("enforce_unit_spacing_consistency", True) and consistency["unit_spacing_mix"]["detected"]:
        style_issues.append({"kind": "unit_spacing_mix", "details": consistency["unit_spacing_mix"]})
    if rule_hits:
        style_issues.append({"kind": "register_or_language_flags", "count": len(rule_hits), "samples": rule_hits[:30]})

    if style_issues:
        warnings.append({
            "check": "style_profile",
            "message": f"Style profile '{profile['name']}' reported {len(style_issues)} consistency/register item(s) to review.",
            "details": style_issues,
        })
    return {
        "profile": profile["name"],
        "pass": not style_issues,
        "issue_count": len(style_issues),
        "issues": style_issues,
    }


def _json_type_matches(value: Any, expected: Any) -> bool:
    if isinstance(expected, list):
        return any(_json_type_matches(value, t) for t in expected)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return type(value) is int
    if expected == "number":
        return type(value) in (int, float)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "null":
        return value is None
    return True


def audit_result_fields(case_path: Path, result_path: Path, errors: list[dict[str, Any]], warnings: list[dict[str, Any]]) -> dict[str, Any]:
    """Check case_id, declared top-level fields, types, enums, nested required fields, and output file existence."""
    case = load_json(case_path)
    result = load_json(result_path)
    if not isinstance(case, dict) or not isinstance(result, dict) or "case_id" not in case:
        raise ValueError("case and result must be objects and the case must supply case_id")
    contract = case.get("output_contract")
    if isinstance(contract, dict) and isinstance(contract.get("schema"), dict):
        contract = contract["schema"]
    if not isinstance(contract, (dict, list)):
        raise ValueError("output_contract requires manual interpretation")
    shape = contract.get("properties", contract.get("fields", contract)) if isinstance(contract, dict) else contract
    metadata = {"title", "description", "type", "required", "additionalProperties", "$schema"}
    if isinstance(shape, list):
        fields = []
        for item in shape:
            name = item if isinstance(item, str) else item.get("name", item.get("key")) if isinstance(item, dict) else None
            if not isinstance(name, str) or not name.strip():
                raise ValueError("output_contract field entries require a name")
            fields.append(name)
    elif isinstance(shape, dict):
        fields = [key for key in shape if shape is not contract or key not in metadata]
    else:
        raise ValueError("unsupported output_contract fields")
    if isinstance(contract, dict) and isinstance(contract.get("required"), list):
        fields.extend(item for item in contract["required"] if isinstance(item, str))
    if not fields:
        raise ValueError("no result fields recognized in output_contract")

    if ("case_id" not in result or type(result["case_id"]) is not type(case["case_id"])
            or result["case_id"] != case["case_id"]):
        errors.append({"check": "result_contract", "message": "case_id must match the case value and JSON type"})
    missing = sorted(set(fields) - set(result))
    if missing:
        errors.append({"check": "result_contract", "message": "result lacks declared contract fields", "details": missing})
    if isinstance(contract, dict) and contract.get("additionalProperties") is False:
        allowed = set(fields) | {"case_id"}
        extras = sorted(set(result) - allowed)
        if extras:
            errors.append({"check": "result_contract", "message": "result contains extra fields forbidden by the contract", "details": extras})

    # Validate top-level types, enums, and nested required keys when JSON-schema-like definitions are present
    schema_violations: list[dict[str, Any]] = []
    if isinstance(shape, dict):
        for fname, fspec in shape.items():
            if not isinstance(fspec, dict) or fname not in result:
                continue
            val = result[fname]
            if "type" in fspec and not _json_type_matches(val, fspec["type"]):
                schema_violations.append({"field": fname, "issue": f"expected type {fspec['type']}, got {type(val).__name__}"})
            if "enum" in fspec and isinstance(fspec["enum"], list) and val not in fspec["enum"]:
                schema_violations.append({"field": fname, "issue": f"value {val!r} not in allowed enum {fspec['enum']}"})
            if isinstance(val, dict) and isinstance(fspec.get("required"), list):
                nested_missing = sorted(set(fspec["required"]) - set(val))
                if nested_missing:
                    schema_violations.append({"field": fname, "issue": f"missing nested required keys {nested_missing}"})
    if schema_violations:
        errors.append({"check": "result_contract_schema", "message": "result violates declared schema type/enum/nested constraints", "details": schema_violations})

    # Verify that any declared local output path in result.json actually exists on disk
    missing_paths: list[dict[str, str]] = []
    for k, v in result.items():
        if isinstance(v, str) and (k.endswith(("_path", "_file")) or v.startswith("/app/output/")):
            candidate = Path(v)
            if not candidate.exists():
                missing_paths.append({"field": k, "path": v})
    if missing_paths:
        warnings.append({"check": "result_artifact_paths", "message": "referenced output path(s) in result.json do not exist on disk", "details": missing_paths})

    return {
        "declared_fields": sorted(set(fields)),
        "missing_fields": missing,
        "schema_violations": schema_violations,
        "missing_artifact_paths": missing_paths,
        "scope": "case_id, declared fields, schema types/enums/nested required keys, and output artifact path existence",
    }


def _inline_token_diff(src: str, dst: str) -> str:
    """Produce concise inline diff for localized edits, or clean stacked 原/改 view for restructured clauses."""
    tok_re = re.compile(r"\s+|[\u4e00-\u9fff]|[^\s\u4e00-\u9fff]+")
    a = tok_re.findall(src)
    b = tok_re.findall(dst)
    sm = difflib.SequenceMatcher(None, a, b)
    if sm.ratio() < 0.65:
        return f"**原：** {src}\n**改：** {dst}"
    out: list[str] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            out.append("".join(a[i1:i2]))
        elif tag == "delete":
            out.append(f"~~{''.join(a[i1:i2])}~~")
        elif tag == "insert":
            out.append(f"**{''.join(b[j1:j2])}**")
        elif tag == "replace":
            out.append(f"~~{''.join(a[i1:i2])}~~ → **{''.join(b[j1:j2])}**")
    return "".join(out)


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", "<br>")


def render_change_report(report: dict[str, Any], records: list[dict[str, Any]] | None) -> str:
    """Deterministically render a reviewer-ready Markdown audit & sentence-level diff report."""
    lines: list[str] = [
        "# 学术语言保真润色 · 逐句修改与核验报告",
        "",
        "## 1. 执行摘要与保真看板",
        "",
        f"- **审计状态**：`{report['status']}`（Errors: `{report['summary']['errors']}`, Warnings: `{report['summary']['warnings']}`, Mode: `{report['summary']['mode']}`）",
        f"- **原文快照 SHA-256**：`{report['inputs']['source']['original_bytes_sha256']}`",
        f"- **改稿 SHA-256**：`{report['inputs']['target']['sha256']}`",
    ]
    if report.get("edit_log"):
        el = report["edit_log"]
        total = max(1, el["valid_record_count"])
        ratio = round(el["edited_record_count"] / total * 100, 1)
        lines.append(
            f"- **逐句覆盖**：共 `{el['valid_record_count']}` 个单元（修改 `{el['edited_record_count']}` / 保留 `{el['kept_record_count']}`，修改比例 `{ratio}%`，"
            f"原文覆盖率 `{el['source_coverage']['percent']}%`，改文覆盖率 `{el['target_coverage']['percent']}%`）"
        )
    lines.extend([
        "",
        "| 核验项 | 状态 | 差异数 | 说明 |",
        "| --- | :---: | ---: | --- |",
    ])
    check_labels = [
        ("numbers", "数值与有效数字"),
        ("measurements", "数值与复合单位"),
        ("numeric_bounds", "显式比较符与阈值端点"),
        ("sci_tokens", "化学/生物索引标识（如 CO2、PM2.5、IL-6）"),
        ("math", "行内与独立公式"),
        ("protected_blocks", "代码块、URL、DOI 与 Bohr 媒体标记"),
        ("citations", "文献引用（编号 / LaTeX / Bohr / 作者-年份）"),
        ("crossrefs", "图表公式章节交叉指向（规范 ID）"),
        ("epistemic_tiers", "四级论断强度（审阅警示）"),
        ("negations", "否定与无显著差异（审阅警示）"),
        ("claim_relations", "因果 / 关联 / 增减方向（审阅警示）"),
        ("scope_bounds", "适用范围与文字界限（审阅警示）"),
    ]
    checks = report.get("checks", {})
    for key, label in check_labels:
        if key not in checks:
            continue
        item = checks[key]
        passed = item.get("pass", True)
        status_icon = "PASS" if passed else ("WARN" if key in {"epistemic_tiers", "negations", "claim_relations", "scope_bounds"} else "FAIL")
        diffs = item.get("differences")
        diff_cnt = len(diffs) if isinstance(diffs, (list, dict)) else (0 if passed else 1)
        note = "一致" if passed else "需回读或修正，详见 fidelity-audit.json"
        lines.append(f"| {label} | `{status_icon}` | {diff_cnt} | {note} |")

    # Termbase summary
    if report.get("termbase"):
        tb = report["termbase"]
        lines.extend([
            "",
            "## 2. 术语表与缩写治理摘要",
            "",
            f"- 术语条目数：`{tb['term_count']}`；术语表内部冲突数：`{tb['conflict_count']}`",
            "",
            "| 规范术语 | 中文对应 | 残留别名 | 缩写首现核验 | 局部缺失单元 |",
            "| --- | --- | --- | :---: | --- |",
        ])
        for t in tb["terms"]:
            rem = ", ".join(t["remaining_aliases"]) if t["remaining_aliases"] else "—"
            lost = ", ".join(t["unmatched_edit_ids"]) if t["unmatched_edit_ids"] else "—"
            zh = t.get("canonical_zh") or "—"
            lines.append(f"| `{_md_escape(t['canonical'])}` | {_md_escape(zh)} | {_md_escape(rem)} | `{t['abbreviation_first_use']}` | {lost} |")

    # Sentence-by-sentence edit table
    lines.extend(["", "## 3. 逐句修改对照表", ""])
    if not records:
        lines.append("_未提供逐句修改日志。_")
    else:
        edited = [r for r in records if r["action"] == "edit"]
        if not edited:
            lines.append("_所有单元均判定为 `keep`（未修改），完整保留记录见 `change-log.jsonl`。_")
        else:
            lines.extend([
                f"共修改 `{len(edited)}` 个单元；其余 `{len(records) - len(edited)}` 个未修改单元均以 `action: \"keep\"` 完整记录于 `change-log.jsonl`。",
                "",
                "| ID | 来源定位 | 类别 | 原文 → 改文（行内差异） | 修改理由 | 待确认 |",
                "| --- | --- | --- | --- | --- | --- |",
            ])
            for rec in edited:
                cats = ", ".join(f"`{c}`" for c in rec["categories"])
                diff_str = _inline_token_diff(rec["source"], rec["polished"])
                unc = _md_escape(rec["uncertainty"]) if rec["uncertainty"].strip() else "—"
                lines.append(
                    f"| `{rec['id']}` | {_md_escape(rec['source_ref'])} | {cats} | {_md_escape(diff_str)} | {_md_escape(rec['reason'])} | {unc} |"
                )

    # Uncertainty & boundary register
    lines.extend(["", "## 4. 材料缺失、冲突与人工确认清单", ""])
    unc_records = [r for r in (records or []) if r.get("uncertainty", "").strip()]
    if not unc_records and not report["errors"] and not report["warnings"]:
        lines.append("- 未记录待人工确认项；确定性检查无错误与警示（仍建议结合上下文做最终专业核读）。")
    else:
        for rec in unc_records:
            utype = rec.get("uncertainty_type") or "needs_human_review"
            lines.append(f"- **[{utype}] `{rec['id']}` ({rec['source_ref']})**: {rec['uncertainty']}")
        for err in report["errors"]:
            lines.append(f"- **[audit_error / {err['check']}]**: {err['message']}")
        for warn in report["warnings"]:
            lines.append(f"- **[audit_warning / {warn['check']}]**: {warn['message']}")

    lines.append("")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="UTF-8 original text")
    parser.add_argument("--target", required=True, type=Path, help="UTF-8 polished full text")
    parser.add_argument("--report", required=True, type=Path, help="JSON report to write")
    parser.add_argument("--edits", type=Path, help="UTF-8 JSONL sentence-level change log")
    parser.add_argument("--assemble", action="store_true", help="Build and audit --target from a complete edit log; write only on pass")
    parser.add_argument("--overwrite", action="store_true", help="Allow --assemble to overwrite an existing --target path")
    parser.add_argument("--termbase", type=Path, help="Optional UTF-8 terminology JSON (supports monolingual & bilingual entries)")
    parser.add_argument("--mode", choices=("polish", "translate", "bilingual"), default="polish", help="Audit mode (default: polish)")
    parser.add_argument("--style", help="Optional style profile name (from assets/style-profiles.json) or JSON path")
    parser.add_argument("--section-abbreviation-check", action="store_true", help="Verify abbreviation first-use separately in Abstract and Main Body")
    parser.add_argument("--strict-crossref-surface", action="store_true", help="Fail if cross-reference surface form changes (e.g. Figure 2 -> Fig. 2)")
    parser.add_argument("--render-report", type=Path, help="Optional Markdown path to render human-readable verifiable change report")
    parser.add_argument("--case", type=Path, help="Optional original Harness case.json, paired with --result")
    parser.add_argument("--result", type=Path, help="Optional finished result.json, paired with --case")
    parser.add_argument("--require-full-coverage", action="store_true", help="Require edit records to cover all nonwhitespace source and target characters")
    parser.add_argument("--strict-warnings", action="store_true", help="Return exit code 1 when warnings remain")
    return parser


def write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def run(args: argparse.Namespace) -> tuple[dict[str, Any], int, list[dict[str, Any]] | None]:
    source = read_utf8(args.source)
    if not source.strip():
        raise ValueError("source contains no editable text")
    records = load_jsonl(args.edits) if args.edits else None
    if args.assemble:
        if records is None:
            raise ValueError("--assemble requires --edits")
        if args.target.exists() and not args.overwrite:
            raise ValueError("--assemble requires a new target path (or pass --overwrite)")
        target = assemble_target(source, records)
    else:
        target = read_utf8(args.target)

    cross_lingual = args.mode in {"translate", "bilingual"}
    before = compute_invariants(source, cross_lingual=cross_lingual)
    after = compute_invariants(target, cross_lingual=cross_lingual)
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    checks: dict[str, Any] = {}

    # 1. Numbers (exact digits/sign/sig-figs; comma-only formatting noted cleanly)
    num_hard, num_fmt = _compare_numbers(before, after)
    checks["numbers"] = {
        "pass": not num_hard,
        "source": serializable(before["numbers"]),
        "target": serializable(after["numbers"]),
        "differences": num_hard,
        "formatting_only_comma_changes": num_fmt,
    }
    if num_hard:
        errors.append({"check": "numbers", "message": "numbers differ between source and target", "details": num_hard})

    # 2. Compound measurements, explicit numeric bounds, indexed sci tokens
    for key, label in (
        ("measurements", "measurements differ between source and target"),
        ("numeric_bounds", "Explicit numerical comparison operators differ"),
        ("sci_tokens", "indexed scientific/chemical/bio tokens differ between source and target"),
    ):
        diff = counter_diff(before[key], after[key])
        checks[key] = {
            "pass": not diff,
            "source": serializable(before[key]),
            "target": serializable(after[key]),
            "differences": diff,
        }
        if diff:
            errors.append({"check": key, "message": label, "details": diff})

    # 3. Ordered math, citations, canonical crossrefs
    for key in ("math", "citations", "crossrefs"):
        passed = before[key] == after[key]
        checks[key] = {"pass": passed, "source": before[key], "target": after[key]}
        if not passed:
            errors.append({"check": key, "message": f"ordered {key} differ between source and target"})

    if before["crossrefs_surface"] != after["crossrefs_surface"]:
        checks["crossrefs_surface_changes"] = {
            "source": before["crossrefs_surface"],
            "target": after["crossrefs_surface"],
        }
        if args.strict_crossref_surface:
            errors.append({"check": "crossrefs_surface", "message": "cross-reference surface forms differ"})

    # 4. Protected blocks (code, URLs, DOIs, Bohr media)
    pb_diffs = _compare_protected_blocks(before["protected_blocks"], after["protected_blocks"])
    checks["protected_blocks"] = {"pass": not pb_diffs, "differences": pb_diffs}
    if pb_diffs:
        errors.append({"check": "protected_blocks", "message": "protected code, URL, DOI or Bohr media tokens differ", "details": pb_diffs})

    # 5. Unified epistemic-tier, negation, claim-relation & scope-bound checks
    for key in ("qualifiers", "epistemic_tiers", "negations", "claim_relations", "scope_bounds"):
        diff = counter_diff(before[key], after[key], presence_only=cross_lingual)
        checks[key] = {
            "pass": not diff,
            "source": serializable(before[key]),
            "target": serializable(after[key]),
            "differences": diff,
        }
        if key != "qualifiers" and diff:
            warnings.append({
                "check": key,
                "message": f"review possible {key} changes; automated lexical counts are not a semantic proof",
                "details": diff,
            })

    # 6. Edit log provenance, full coverage, and per-unit invariants
    edit_summary = None
    clean_records = None
    if records is not None:
        edit_summary, clean_records = validate_edit_records(
            records,
            source,
            target,
            args.require_full_coverage or args.assemble,
            cross_lingual,
            args.strict_crossref_surface,
            errors,
            warnings,
        )
    elif args.require_full_coverage:
        errors.append({"check": "edit_schema", "message": "--require-full-coverage requires --edits"})
    else:
        warnings.append({"check": "edit_schema", "message": "no sentence-level edit log was supplied"})

    # 7. Termbase & abbreviation governance
    termbase_summary = (
        audit_termbase(
            args.termbase,
            target,
            errors,
            source,
            clean_records if clean_records is not None else records,
            cross_lingual=cross_lingual,
            section_abbr_check=args.section_abbreviation_check,
        )
        if args.termbase
        else None
    )

    # 8. Optional style profile audit
    style_summary = None
    if args.style and args.style != "auto":
        profile = load_style_profile(args.style)
        if profile:
            style_summary = audit_style_profile(profile, target, clean_records, warnings)

    # 9. Optional Harness contract audit
    result_summary = audit_result_fields(args.case, args.result, errors, warnings) if args.case else None

    status = "fail" if errors or (args.strict_warnings and warnings) else "pass"
    if args.assemble and status == "pass":
        args.target.parent.mkdir(parents=True, exist_ok=True)
        mode = "w" if args.overwrite else "x"
        with args.target.open(mode, encoding="utf-8", newline="\n") as handle:
            handle.write(target)

    report = {
        "status": status,
        "tool": {"name": "fidelity_audit.py", "version": TOOL_VERSION},
        "summary": {
            "mode": args.mode,
            "errors": len(errors),
            "warnings": len(warnings),
            "strict_warnings": args.strict_warnings,
            "automatic_checks_only": True,
            "semantic_reread_still_required": True,
        },
        "inputs": {
            "source": {
                "path": str(args.source),
                "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
                "original_bytes_sha256": hashlib.sha256(args.source.read_bytes()).hexdigest(),
            },
            "target": {
                "path": str(args.target),
                "sha256": hashlib.sha256(target.encode("utf-8")).hexdigest(),
            },
            "edits": str(args.edits) if args.edits else None,
            "edits_sha256": hashlib.sha256(args.edits.read_bytes()).hexdigest() if args.edits else None,
        },
        "assembly": {"requested": args.assemble, "target_written": args.assemble and status == "pass"},
        "checks": checks,
        "edit_log": edit_summary,
        "termbase": termbase_summary,
        "style_audit": style_summary,
        "result_contract": result_summary,
        "errors": errors,
        "warnings": warnings,
    }
    exit_code = 1 if status == "fail" else 0
    return report, exit_code, clean_records


def main() -> int:
    args = build_parser().parse_args()
    if bool(args.case) != bool(args.result):
        print("fidelity_audit: --case and --result must be supplied together", file=sys.stderr)
        return 2
    protected = [args.source, args.target, args.edits, args.termbase, args.case, args.result]
    if any(path is not None and args.report.resolve() == path.resolve() for path in protected):
        print("fidelity_audit: --report must not overwrite source, target, edits or termbase", file=sys.stderr)
        return 2
    if args.assemble and any(path is not None and args.target.resolve() == path.resolve()
                             for path in (args.source, args.edits, args.termbase, args.case, args.result)):
        print("fidelity_audit: --target assembly path must be distinct from inputs", file=sys.stderr)
        return 2
    if args.render_report and any(path is not None and args.render_report.resolve() == path.resolve() for path in protected):
        print("fidelity_audit: --render-report must not overwrite inputs or target", file=sys.stderr)
        return 2

    clean_records = None
    try:
        report, exit_code, clean_records = run(args)
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        report = {
            "status": "error",
            "tool": {"name": "fidelity_audit.py", "version": TOOL_VERSION},
            "summary": {"mode": args.mode, "errors": 1, "warnings": 0, "semantic_reread_still_required": True},
            "errors": [{"check": "execution", "message": str(exc)}],
            "warnings": [],
        }
        exit_code = 2
    try:
        write_report(args.report, report)
        if args.render_report and report["status"] != "error":
            args.render_report.parent.mkdir(parents=True, exist_ok=True)
            args.render_report.write_text(render_change_report(report, clean_records), encoding="utf-8", newline="\n")
    except OSError as exc:
        print(f"failed to write report: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"status": report["status"], "report": str(args.report), "summary": report["summary"]}, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
