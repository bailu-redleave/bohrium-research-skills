#!/usr/bin/env python3
"""Deterministic provenance and invariant audit for academic language polishing.

Uses only the Python standard library. A passing audit is not a proof of semantic
identity; it is a reproducible complement to sentence-by-sentence human review.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


NUMBER_BODY = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?"
NUMBER_PREFIX = r"(?<![A-Za-z0-9_.])(?:[-+±−]\s*)?"
NUMBER_RE = re.compile(NUMBER_PREFIX + NUMBER_BODY)
BOUND_RE = re.compile(r"(<=|>=|!=|≤|≥|≠|<|>)\s*([-+−]?\s*" + NUMBER_BODY + r")")
BOUND_SYMBOL = {"<=": "≤", ">=": "≥", "!=": "≠"}

UNITS = [
    "mol%", "wt%", "vol%", "at%", "ppm", "ppb", "ppt",
    "mmol", "μmol", "µmol", "umol", "nmol", "pmol", "mol",
    "kHz", "MHz", "GHz", "Hz", "keV", "MeV", "GeV", "eV",
    "kPa", "MPa", "GPa", "mbar", "bar", "atm", "Pa",
    "kcal", "kJ", "cal", "J", "kW", "W", "mV", "V", "mA", "A",
    "mg", "μg", "µg", "ug", "ng", "pg", "kg", "g",
    "mL", "μL", "µL", "uL", "nL", "L",
    "mM", "μM", "µM", "uM", "nM", "pM", "M",
    "km", "cm", "mm", "μm", "µm", "um", "nm", "pm", "m",
    "min", "ms", "μs", "µs", "us", "ns", "ps", "h", "s", "K",
    "rpm", "℃", "°C", "°F", "%", "‰",
    "小时", "分钟", "秒", "天", "周", "月", "年", "倍", "个", "只", "例", "名",
]
UNIT_PATTERN = "(?:" + "|".join(re.escape(unit) for unit in UNITS) + ")"
MEASUREMENT_RE = re.compile(
    NUMBER_PREFIX + NUMBER_BODY + r"\s*" + UNIT_PATTERN + r"(?![A-Za-z])"
)

MATH_RES = [
    re.compile(r"\$\$.*?\$\$", re.DOTALL),
    re.compile(r"(?<!\$)\$(?!\$)(?:\\.|[^$])*?(?<!\$)\$(?!\$)", re.DOTALL),
    re.compile(r"\\\(.*?\\\)", re.DOTALL),
    re.compile(r"\\\[.*?\\\]", re.DOTALL),
    re.compile(
        r"\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|eqnarray\*?)\}.*?"
        r"\\end\{\1\}",
        re.DOTALL,
    ),
]

LATEX_CITE_RE = re.compile(
    r"\\(?P<command>(?:cite\w*|parencite|textcite|autocite|footcite|nocite)\*?)"
    r"(?P<options>(?:\s*\[[^\]]*\]){0,2})\s*\{(?P<keys>[^{}]+)\}"
)
BOHR_CITE_RE = re.compile(r"\[\[cite:([^\]|]+)(?:\|[^\]]*)?\]\]")
NUMERIC_CITE_RE = re.compile(
    r"\[\s*\d+(?:\s*[-–—,，;；]\s*\d+)*\s*\]"
)

LATEX_REF_RE = re.compile(
    r"\\(?:ref|eqref|autoref|cref|Cref|label)\s*\{([^{}]+)\}"
)
BOHR_REF_RE = re.compile(r"\[\[ref:([^\]|]+)(?:\|[^\]]*)?\]\]")
TEXT_REF_RE = re.compile(
    r"(?:\b(?:Fig(?:ure)?s?|Tables?|Tabs?|Eq(?:uation)?s?)\.?|图|表|式)"
    r"\s*\(?[A-Za-z]?\d+(?:[.–—-]\d+)*(?:\([A-Za-z]\)|[A-Za-z](?![A-Za-z0-9]))?\)?",
    re.IGNORECASE,
)

# Longer expressions are listed first and overlaps are removed during scanning.
QUALIFIER_RES = [
    ("hedge_preliminary_ch", re.compile(r"初步表明")),
    ("show_ch", re.compile(r"表明|显示")),
    ("confirm_ch", re.compile(r"证实|验证")),
    ("prove_ch", re.compile(r"证明")),
    ("suggest_ch", re.compile(r"提示")),
    ("possibility_ch", re.compile(r"可能")),
    ("prospect_ch", re.compile(r"有望")),
    ("conjecture_ch", re.compile(r"推测|假设")),
    ("approximation_ch", re.compile(r"大约|约|近")),
    ("lower_bound_ch", re.compile(r"至少|不少于")),
    ("upper_bound_ch", re.compile(r"至多|不超过")),
    ("exceed_ch", re.compile(r"超过|大于")),
    ("restriction_ch", re.compile(r"仅|只|主要|部分")),
    ("suggest_en", re.compile(r"\bsuggest(?:s|ed|ing)?\b", re.IGNORECASE)),
    ("indicate_en", re.compile(r"\bindicat(?:e|es|ed|ing)\b", re.IGNORECASE)),
    ("demonstrate_en", re.compile(r"\bdemonstrat(?:e|es|ed|ing)\b", re.IGNORECASE)),
    ("confirm_en", re.compile(r"\bconfirm(?:s|ed|ing)?\b", re.IGNORECASE)),
    ("prove_en", re.compile(r"\bprov(?:e|es|ed|en|ing)\b", re.IGNORECASE)),
    ("establish_en", re.compile(r"\bestablish(?:es|ed|ing)?\b", re.IGNORECASE)),
    ("may_en", re.compile(r"\bmay\b", re.IGNORECASE)),
    ("might_en", re.compile(r"\bmight\b", re.IGNORECASE)),
    ("could_en", re.compile(r"\bcould\b", re.IGNORECASE)),
    ("potential_en", re.compile(r"\bpotential(?:ly)?\b", re.IGNORECASE)),
    ("likely_en", re.compile(r"\b(?:likely|probably)\b", re.IGNORECASE)),
    ("preliminary_en", re.compile(r"\bpreliminary\b", re.IGNORECASE)),
    ("approximation_en", re.compile(r"\b(?:approximately|about|around|nearly)\b", re.IGNORECASE)),
    ("lower_bound_en", re.compile(r"\b(?:at least|no less than)\b", re.IGNORECASE)),
    ("upper_bound_en", re.compile(r"\b(?:at most|no more than)\b", re.IGNORECASE)),
    ("restriction_en", re.compile(r"\b(?:only|solely|mainly|primarily|partially)\b", re.IGNORECASE)),
]

NEGATION_RES = [
    ("not_observed_ch", re.compile(r"未观察到|未发现|未检测到")),
    ("not_able_ch", re.compile(r"未能|不能|无法")),
    ("negation_ch", re.compile(r"没有|并无|并非|不再|不支持|不显著|无显著|无明显")),
    ("no_en", re.compile(r"\b(?:no|not|none|neither|nor|without)\b", re.IGNORECASE)),
    ("fail_en", re.compile(r"\bfail(?:s|ed)?\s+to\b", re.IGNORECASE)),
    ("not_detected_en", re.compile(r"\bnot\s+(?:observed|detected|found)\b", re.IGNORECASE)),
]

CLAIM_RELATION_RES = [
    ("association_en", re.compile(r"\b(?:associat(?:e|es|ed|ion)|correlat(?:e|es|ed|ion))\b", re.I)),
    ("causal_en", re.compile(r"\b(?:caus(?:e|es|ed|ing)|led to|lead(?:s|ing)? to|result(?:s|ed|ing)? in)\b", re.I)),
    ("increase_en", re.compile(r"\b(?:increas(?:e|es|ed|ing)|ris(?:e|es|ing)|rose|higher|greater)\b", re.I)),
    ("decrease_en", re.compile(r"\b(?:decreas(?:e|es|ed|ing)|reduc(?:e|es|ed|ing|tion)|lower|less)\b", re.I)),
    ("non_significant_en", re.compile(r"\b(?:not\s+statistically\s+significant|no\s+(?:statistically\s+)?significant\s+difference)\b", re.I)),
    ("association_ch", re.compile(r"相关|关联")),
    ("causal_ch", re.compile(r"导致|引起|造成")),
    ("increase_ch", re.compile(r"升高|增加|高于|大于|上升")),
    ("decrease_ch", re.compile(r"降低|减少|低于|小于|下降")),
    ("non_significant_ch", re.compile(r"无显著差异|差异不显著|未达统计学显著")),
]

ALLOWED_CATEGORIES = {
    "grammar", "syntax", "spelling", "collocation", "punctuation",
    "terminology", "style", "concision", "cohesion", "formatting",
    "translation", "none",
}
REQUIRED_EDIT_FIELDS = {
    "id", "source_ref", "source", "polished", "action", "categories",
    "reason", "uncertainty",
}
TOOL_VERSION = "1.2.0"


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def compact_token(token: str) -> str:
    token = unicodedata.normalize("NFC", normalize_newlines(token))
    token = token.replace("−", "-")
    return re.sub(r"\s+", " ", token.strip())


def compact_measurement(token: str) -> str:
    return compact_token(token).replace(" ", "")


def counter_for(pattern: re.Pattern[str], text: str, normalizer=compact_token) -> Counter[str]:
    return Counter(normalizer(match.group(0)) for match in pattern.finditer(text))


def nonoverlapping_math(text: str) -> list[str]:
    matches = []
    for pattern in MATH_RES:
        matches.extend((match.start(), match.end(), match.group(0)) for match in pattern.finditer(text))
    matches.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    selected = []
    occupied_until = -1
    for start, end, value in matches:
        if start >= occupied_until:
            selected.append(normalize_newlines(value))
            occupied_until = end
    return selected


def labeled_events(text: str, kind: str) -> list[str]:
    events: list[tuple[int, str]] = []
    if kind == "citations":
        for match in LATEX_CITE_RE.finditer(text):
            keys = ",".join(key.strip() for key in match["keys"].split(","))
            options = re.sub(r"\]\s+\[", "][", compact_token(match["options"]))
            events.append((match.start(), "latex:" + match["command"] + options + ":" + keys))
        for match in BOHR_CITE_RE.finditer(text):
            events.append((match.start(), "bohr:" + match.group(1).strip()))
        for match in NUMERIC_CITE_RE.finditer(text):
            value = re.sub(r"\s+", "", match.group(0)).replace("–", "-").replace("—", "-")
            value = value.replace("，", ",").replace("；", ";")
            events.append((match.start(), "numeric:" + value))
    elif kind == "crossrefs":
        for match in LATEX_REF_RE.finditer(text):
            events.append((match.start(), "latex:" + match.group(1).strip()))
        for match in BOHR_REF_RE.finditer(text):
            events.append((match.start(), "bohr:" + match.group(1).strip()))
        for match in TEXT_REF_RE.finditer(text):
            events.append((match.start(), "text:" + compact_token(match.group(0))))
    else:
        raise ValueError(kind)
    events.sort(key=lambda item: item[0])
    return [value for _, value in events]


def qualifier_counts(text: str, patterns: list[tuple[str, re.Pattern[str]]]) -> Counter[str]:
    matches = []
    for priority, (name, pattern) in enumerate(patterns):
        matches.extend((match.start(), match.end(), priority, name) for match in pattern.finditer(text))
    # Prefer longer expressions, then the declared order, and discard overlaps.
    matches.sort(key=lambda item: (item[0], -(item[1] - item[0]), item[2]))
    selected: list[str] = []
    occupied_until = -1
    for start, end, _, name in matches:
        if start >= occupied_until:
            selected.append(name)
            occupied_until = end
    return Counter(selected)


def invariants(text: str) -> dict[str, Any]:
    return {
        "numbers": counter_for(NUMBER_RE, text),
        "numeric_bounds": Counter(BOUND_SYMBOL.get(op, op) + compact_measurement(value)
                                  for op, value in BOUND_RE.findall(text)),
        "measurements": counter_for(MEASUREMENT_RE, text, compact_measurement),
        "math": nonoverlapping_math(text),
        "citations": labeled_events(text, "citations"),
        "crossrefs": labeled_events(text, "crossrefs"),
        "qualifiers": qualifier_counts(text, QUALIFIER_RES),
        "negations": qualifier_counts(text, NEGATION_RES),
        "claim_relations": qualifier_counts(text, CLAIM_RELATION_RES),
    }


def serializable(value: Any) -> Any:
    if isinstance(value, Counter):
        return dict(sorted(value.items()))
    if isinstance(value, dict):
        return {key: serializable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [serializable(item) for item in value]
    return value


def counter_diff(before: Counter[str], after: Counter[str]) -> list[dict[str, Any]]:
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


def load_json(path: Path) -> Any:
    return strict_json(read_utf8(path))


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


def validate_edit_records(
    records: list[dict[str, Any]],
    source: str,
    target: str,
    require_full_coverage: bool,
    errors: list[dict[str, Any]],
    warnings: list[dict[str, Any]],
) -> dict[str, Any]:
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
        before = invariants(record["source"])
        after = invariants(record["polished"])
        issue: dict[str, Any] = {"id": record["id"], "differences": {}}
        for key in ("numbers", "measurements", "numeric_bounds"):
            difference = counter_diff(before[key], after[key])
            if difference:
                issue["differences"][key] = difference
        for key in ("math", "citations", "crossrefs"):
            if before[key] != after[key]:
                issue["differences"][key] = {"source": before[key], "target": after[key]}
        if issue["differences"]:
            local_issues.append(issue)
        differences = {}
        for key in ("qualifiers", "negations", "claim_relations"):
            difference = counter_diff(before[key], after[key])
            if difference:
                differences[key] = difference
        if differences:
            local_warnings.append({"id": record["id"], "source_ref": record["source_ref"], "differences": differences})
    if local_issues:
        errors.append({
            "check": "edit_invariants",
            "message": "one or more edit records change protected tokens locally",
            "details": local_issues[:100],
            "truncated": len(local_issues) > 100,
        })
    if local_warnings:
        warnings.append({"check": "edit_claim_scope", "message": "Review changes in qualifiers, negation or claim relations per edit.",
                         "details": local_warnings[:100], "truncated": len(local_warnings) > 100})

    return {
        "record_count": len(records),
        "valid_record_count": len(clean_records),
        "source_coverage": source_coverage,
        "target_coverage": target_coverage,
        "local_issue_count": len(local_issues),
        "local_claim_warning_count": len(local_warnings),
    }


def assemble_target(source: str, records: list[dict[str, Any]]) -> str:
    """Build the editable text in original order, preserving inter-unit whitespace."""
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


def term_present(text: str, term: str) -> bool:
    """Match ASCII terms at token boundaries and other scripts literally."""
    if re.match(r"^[A-Za-z0-9]", term) or re.search(r"[A-Za-z0-9]$", term):
        pattern = re.compile(
            r"(?<![A-Za-z0-9])" + re.escape(term) + r"(?![A-Za-z0-9])"
        )
        return bool(pattern.search(text))
    return term in text


def audit_termbase(path: Path, target: str, errors: list[dict[str, Any]],
                   source: str = "", records: list[dict[str, Any]] | None = None) -> dict[str, Any]:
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
        for alias in set(term.get("aliases", [])):
            if alias and alias != canonical:
                alias_owners.setdefault(alias, set()).add(canonical)
        definition_owners.setdefault(canonical, set()).add(
            (term.get("full_form"), term.get("abbreviation"))
        )
        if term.get("abbreviation"):
            abbreviation_full_forms.setdefault(term["abbreviation"], set()).add(term["full_form"])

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

    results = []
    for term in terms:
        canonical = term["canonical"]
        aliases = term.get("aliases", [])
        remaining = sorted({
            alias for alias in aliases
            if alias and alias not in (canonical, term.get("abbreviation")) and term_present(target, alias)
        })
        if remaining:
            errors.append({
                "check": "terminology",
                "message": f"noncanonical aliases remain for {canonical}",
                "details": remaining,
            })
        # A valid abbreviation may preserve the term after its full definition.
        forms = [value for value in [canonical, *aliases, term.get("abbreviation")] if value]
        accepted = [value for value in [canonical, term.get("abbreviation")] if value]
        replaced_or_lost = []
        for record in records or []:
            before, after = record.get("source"), record.get("polished")
            if isinstance(before, str) and isinstance(after, str) and before != after:
                if any(term_present(before, form) for form in forms) and not any(term_present(after, form) for form in accepted):
                    replaced_or_lost.append(record.get("id"))
        if replaced_or_lost:
            errors.append({"check": "terminology_scope",
                           "message": f"{canonical} disappeared from original units",
                           "details": replaced_or_lost})
        elif not records and any(term_present(source, form) for form in forms) and not any(term_present(target, form) for form in accepted):
            errors.append({"check": "terminology_scope", "message": f"{canonical} disappeared from the draft"})
        abbreviation_check = "not_requested"
        full_form = term.get("full_form")
        abbreviation = term.get("abbreviation")
        if full_form and abbreviation:
            if len(abbreviation_full_forms.get(abbreviation, set())) > 1:
                abbreviation_check = "conflict"
            else:
                abbreviation_re = re.compile(r"(?<![A-Za-z0-9])" + re.escape(abbreviation) + r"(?![A-Za-z0-9])")
                first = abbreviation_re.search(target)
                if first:
                    definition_re = re.compile(
                        re.escape(full_form) + r"\s*(?:\(\s*(" + re.escape(abbreviation) + r")\s*\)|（\s*("
                        + re.escape(abbreviation) + r")\s*）)"
                    )
                    defined = any(first.start() in (match.start(1), match.start(2))
                                  for match in definition_re.finditer(target))
                    abbreviation_check = "pass" if defined else "fail"
                    if not defined:
                        errors.append({
                            "check": "abbreviation_first_use",
                            "message": f"first standalone {abbreviation} is not defined as {full_form} ({abbreviation})",
                        })
                else:
                    abbreviation_check = "abbreviation_absent"
        results.append({
            "canonical": canonical,
            "remaining_aliases": remaining,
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


def audit_result_fields(case_path: Path, result_path: Path, errors: list[dict[str, Any]]) -> dict[str, Any]:
    """Check the runtime identifier and declared top-level fields."""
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
    return {"declared_fields": sorted(set(fields)), "missing_fields": missing,
            "scope": "case identifier and top-level field presence; review types and nested constraints against original contract"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="UTF-8 original text")
    parser.add_argument("--target", required=True, type=Path, help="UTF-8 polished full text")
    parser.add_argument("--report", required=True, type=Path, help="JSON report to write")
    parser.add_argument("--edits", type=Path, help="UTF-8 JSONL sentence-level change log")
    parser.add_argument("--assemble", action="store_true",
                        help="Build and audit --target from a complete edit log; write only on pass")
    parser.add_argument("--termbase", type=Path, help="optional UTF-8 terminology JSON")
    parser.add_argument("--case", type=Path, help="optional original Harness case.json, paired with --result")
    parser.add_argument("--result", type=Path, help="optional finished result.json, paired with --case")
    parser.add_argument("--require-full-coverage", action="store_true", help="require edit records to cover all nonwhitespace source and target characters")
    parser.add_argument("--strict-warnings", action="store_true", help="return exit code 1 when warnings remain")
    return parser


def write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    source = read_utf8(args.source)
    if not source.strip():
        raise ValueError("source contains no editable text")
    records = load_jsonl(args.edits) if args.edits else None
    if args.assemble:
        if records is None:
            raise ValueError("--assemble requires --edits")
        if args.target.exists():
            raise ValueError("--assemble requires a new target path")
        target = assemble_target(source, records)
    else:
        target = read_utf8(args.target)
    before = invariants(source)
    after = invariants(target)
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    checks: dict[str, Any] = {}
    for key in ("numbers", "measurements", "numeric_bounds"):
        difference = counter_diff(before[key], after[key])
        checks[key] = {
            "pass": not difference,
            "source": serializable(before[key]),
            "target": serializable(after[key]),
            "differences": difference,
        }
        if difference:
            errors.append({"check": key, "message": f"{key} differ between source and target", "details": difference})

    for key in ("math", "citations", "crossrefs"):
        passed = before[key] == after[key]
        checks[key] = {
            "pass": passed,
            "source": before[key],
            "target": after[key],
        }
        if not passed:
            errors.append({"check": key, "message": f"ordered {key} differ between source and target"})

    for key in ("qualifiers", "negations", "claim_relations"):
        difference = counter_diff(before[key], after[key])
        checks[key] = {
            "pass": not difference,
            "source": serializable(before[key]),
            "target": serializable(after[key]),
            "differences": difference,
        }
        if difference:
            warnings.append({
                "check": key,
                "message": f"review possible {key} changes; automated lexical counts are not a semantic proof",
                "details": difference,
            })

    edit_summary = None
    if records is not None:
        edit_summary = validate_edit_records(
            records, source, target, args.require_full_coverage or args.assemble, errors, warnings
        )
    elif args.require_full_coverage:
        errors.append({"check": "edit_schema", "message": "--require-full-coverage requires --edits"})
    else:
        warnings.append({"check": "edit_schema", "message": "no sentence-level edit log was supplied"})

    termbase_summary = audit_termbase(args.termbase, target, errors, source, records) if args.termbase else None
    result_summary = audit_result_fields(args.case, args.result, errors) if args.case else None
    status = "fail" if errors or (args.strict_warnings and warnings) else "pass"
    if args.assemble and status == "pass":
        args.target.parent.mkdir(parents=True, exist_ok=True)
        with args.target.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(target)
    report = {
        "status": status,
        "tool": {"name": "fidelity_audit.py", "version": TOOL_VERSION},
        "summary": {
            "errors": len(errors),
            "warnings": len(warnings),
            "strict_warnings": args.strict_warnings,
            "automatic_checks_only": True,
            "semantic_reread_still_required": True,
        },
        "inputs": {
            "source": {"path": str(args.source), "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
                       "original_bytes_sha256": hashlib.sha256(args.source.read_bytes()).hexdigest()},
            "target": {"path": str(args.target), "sha256": hashlib.sha256(target.encode("utf-8")).hexdigest()},
            "edits": str(args.edits) if args.edits else None,
            "edits_sha256": hashlib.sha256(args.edits.read_bytes()).hexdigest() if args.edits else None,
        },
        "assembly": {"requested": args.assemble, "target_written": args.assemble and status == "pass"},
        "checks": checks,
        "edit_log": edit_summary,
        "termbase": termbase_summary,
        "result_contract": result_summary,
        "errors": errors,
        "warnings": warnings,
    }
    exit_code = 1 if status == "fail" else 0
    return report, exit_code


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
    try:
        report, exit_code = run(args)
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        report = {
            "status": "error",
            "tool": {"name": "fidelity_audit.py", "version": TOOL_VERSION},
            "summary": {"errors": 1, "warnings": 0, "semantic_reread_still_required": True},
            "errors": [{"check": "execution", "message": str(exc)}],
            "warnings": [],
        }
        exit_code = 2
    try:
        write_report(args.report, report)
    except OSError as exc:
        print(f"failed to write report: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"status": report["status"], "report": str(args.report), "summary": report["summary"]}, ensure_ascii=False))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
