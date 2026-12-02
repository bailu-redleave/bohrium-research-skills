#!/usr/bin/env python3
"""Audit sentence-aligned scientific translations without judging semantic quality automatically."""

import sys
sys.dont_write_bytecode = True

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

VERSION = "2.0.0"
STATUSES = {"pending", "translated", "preserved", "uncertain", "untranslated", "excluded"}
NUM_CORE = r"[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?"
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_.])(?P<number>" + NUM_CORE + r")(?P<percent>\s*%)?")

UNITS = [
    "°C", "°F", "μm", "μL", "μg", "μM", "μmol", "μs", "μA", "μV", "μW",
    "nm", "pm", "mm", "cm", "km", "Å", "ns", "ps", "fs", "ms", "min", "h", "s",
    "nL", "mL", "L", "nM", "mM", "fM", "pM", "M", "nmol", "pmol", "mmol", "mol",
    "ng", "pg", "mg", "kg", "g", "Da", "kDa", "bp", "kb", "Mb", "dB",
    "keV", "MeV", "GeV", "TeV", "eV", "kHz", "MHz", "GHz", "Hz",
    "kPa", "MPa", "GPa", "Pa", "atm", "bar", "rpm",
    "kW", "mW", "W", "kJ", "J", "kcal", "cal", "Wh/kg", "mAh/g",
    "mV", "V", "mA", "A", "kΩ", "MΩ", "mΩ", "Ω", "S/m", "mS/cm",
    "mA/cm²", "μA/cm²", "g/mol", "mol/L", "mg/mL", "μg/mL", "ng/mL", "m/s", "km/h",
    "wt%", "vol%", "at.%", "ppm", "ppb", "K", "m",
]
UNIT_ALIASES = {
    "毫秒": "ms", "微秒": "μs", "纳秒": "ns", "分钟": "min", "小时": "h",
    "毫克": "mg", "微克": "μg", "千克": "kg", "毫升": "mL", "微升": "μL",
    "摄氏度": "°C", "华氏度": "°F",
}
_ALL_UNIT_TOKENS = sorted(set(UNITS) | set(UNIT_ALIASES), key=len, reverse=True)
UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9_.])(?P<number>" + NUM_CORE + r")\s*(?P<unit>"
    + "|".join(re.escape(unit) for unit in _ALL_UNIT_TOKENS)
    + r")(?![A-Za-z])"
)

CITATION_RE = re.compile(r"\[\s*\d+(?:\s*[-,;]\s*\d+)*\s*\]")
CITATION_PUNCT = str.maketrans({"［": "[", "］": "]", "，": ",", "；": ";", "–": "-", "—": "-", "−": "-"})
AUTHOR_YEAR_RE = re.compile(r"\(([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?|\s+(?:&|and)\s+[A-Z][A-Za-z\-]+)?,\s*(?:19|20)\d{2}[a-z]?(?:\s*;\s*[A-Z][A-Za-z\-]+[^)]*(?:19|20)\d{2}[a-z]?)*)\)")

EQUATION_NUMBER_RE = re.compile(r"\((?!\s*(?:19|20)\d{2}\s*\))\s*\d+(?:\.\d+)*[a-z]?\s*\)")
DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+", re.I)
URL_RE = re.compile(r"https?://[^\s<>]+", re.I)
MATH_RE = re.compile(r"\$\$.*?\$\$|(?<!\$)\$[^$\n]+?\$(?!\$)|\\\(.*?\\\)|\\\[.*?\\\]", re.S)

COMPARATOR_RE = re.compile(
    r"(?<![\-=<>!])(?P<op><=|>=|≤|≥|≦|≧|<|>|±|∓|"
    r"\b(?:less\s+than\s+or\s+equal\s+to|greater\s+than\s+or\s+equal\s+to|"
    r"no\s+more\s+than|no\s+less\s+than|at\s+most|at\s+least|"
    r"less\s+than|fewer\s+than|greater\s+than|more\s+than)\b|"
    r"不超过|不高于|至多|最多|小于等于|不低于|不少于|至少|最少|大于等于|"
    r"小于|低于|不足|少于|大于|高于|超过|多于|正负)\s*(?P<number>" + NUM_CORE + r")",
    re.I,
)
COMPARATOR_CANON = {
    "<=": "<=", "≤": "<=", "≦": "<=", "less than or equal to": "<=", "no more than": "<=",
    "at most": "<=", "不超过": "<=", "不高于": "<=", "至多": "<=", "最多": "<=", "小于等于": "<=",
    ">=": ">=", "≥": ">=", "≧": ">=", "greater than or equal to": ">=", "no less than": ">=",
    "at least": ">=", "不低于": ">=", "不少于": ">=", "至少": ">=", "最少": ">=", "大于等于": ">=",
    "<": "<", "less than": "<", "fewer than": "<", "小于": "<", "低于": "<", "不足": "<", "少于": "<",
    ">": ">", "greater than": ">", "more than": ">", "大于": ">", "高于": ">", "超过": ">", "多于": ">",
    "±": "±", "正负": "±", "∓": "∓",
}

LABEL_RANGE_RE = re.compile(
    r"(?:(?<![A-Za-z])(?P<english>Fig(?:ure)?s?|Tables?|Eq(?:uation)?s?|Schemes?|Algorithms?)|"
    r"(?P<chinese>图|表|式|方程|公式|方案|路线|算法))"
    r"\s*\.?\s*(?P<start>\d+)\s*(?:[-–—~]|至|到)\s*(?P<end>\d+)(?![.\dA-Za-z])",
    re.I,
)
LABEL_PANEL_LIST_RE = re.compile(
    r"(?:(?<![A-Za-z])(?P<english>Fig(?:ure)?s?|Tables?|Eq(?:uation)?s?|Schemes?|Algorithms?)|"
    r"(?P<chinese>图|表|式|方程|公式|方案|路线|算法))"
    r"\s*\.?\s*(?P<number>[Ss]?\d+)\s*(?:\(\s*(?P<paren_panels>[A-Za-z](?:\s*[,、]\s*[A-Za-z])+)\s*\)|(?P<bare_panels>[A-Za-z](?:\s*[,、]\s*[A-Za-z])+))",
    re.I,
)
LABEL_SINGLE_RE = re.compile(
    r"(?:(?<![A-Za-z])(?P<english>Fig(?:ure)?s?|Tables?|Eq(?:uation)?s?|Schemes?|Algorithms?)|"
    r"(?P<chinese>图|表|式|方程|公式|方案|路线|算法))"
    r"\s*\.?\s*\(?(?P<number>[Ss]?\d+(?:[.\u2013-]\d+)*)"
    r"(?P<panel>[A-Za-z](?![A-Za-z0-9])|\([A-Za-z]\))?\)?",
    re.I,
)

RELATION_RE = re.compile(
    r"\b(?:no|not|never|neither|nor|without|unless|although|though|however|but|if|only\s+if|"
    r"only\s+when|provided\s+that|providing\s+that|because|therefore|thus|hence|due\s+to|may|might|could|"
    r"approximately|about|at\s+least|at\s+most|up\s+to|rather\s+than|except|cannot|fail\s+to|independent\s+of)\b",
    re.I,
)
STRONG_NEGATION_RE = re.compile(r"\b(?:not|never|neither|nor|without|cannot|lack\s+of|fail(?:s|ed)?\s+to|independent\s+of)\b", re.I)
ZH_NEGATION_RE = re.compile(r"(?:不|未|无|非|没|莫|勿|并非|缺乏|未能|无关|独立|免|难以|零|否)")
EXCLUSIVE_COND_RE = re.compile(r"\b(?:only\s+if|only\s+when|unless|solely|exclusively|provided\s+that)\b", re.I)
ZH_COND_RE = re.compile(r"(?:仅|只有|唯|除非|前提|当且仅当|专门|单独|排他|若非)")
COREF_PRONOUN_RE = re.compile(r"\b(?:this|these|those|such|it|its|they|their|which|the\s+former|the\s+latter)\b", re.I)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--units", required=True, help="Expected source units JSONL")
    parser.add_argument("--translations", required=True, help="Translated units JSONL")
    parser.add_argument("--glossary", required=True, help="Locked glossary CSV")
    parser.add_argument("--out", required=True, help="Audit report JSON")
    parser.add_argument("--require-complete", action="store_true", help="Exit 2 when nonfinal or uncertain units remain")
    return parser.parse_args()


def load_jsonl(path):
    def unique_pairs(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError(f"Duplicate JSON key: {key}")
            obj[key] = value
        return obj

    def invalid_constant(value):
        raise ValueError(f"Non-finite JSON number: {value}")

    rows = []
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                value = json.loads(line, object_pairs_hook=unique_pairs, parse_constant=invalid_constant)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_number}: invalid JSON: {exc.msg}") from exc
            if not isinstance(value, dict):
                raise ValueError(f"{path}:{line_number}: each JSONL row must be an object")
            value["__line__"] = line_number
            rows.append(value)
    return rows


def load_glossary(path):
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"term_id", "source", "target", "source_variants", "forbidden_targets", "basis"}
        if reader.fieldnames is None or not required.issubset(set(reader.fieldnames)):
            raise ValueError(f"{path}: glossary must contain columns {sorted(required)}")
        entries = []
        for line_number, row in enumerate(reader, 2):
            entry = {key: (row.get(key) or "").strip() for key in required}
            entry["__line__"] = line_number
            entries.append(entry)
        return entries


def normalized_for_checks(text):
    return str(text).replace("−", "-").replace("µ", "μ").replace("℃", "°C").replace("℉", "°F")


def _mask_math_and_urls(text):
    chars = list(text)
    for pattern in (MATH_RE, URL_RE):
        for m in pattern.finditer(text):
            for i in range(m.start(), m.end()):
                chars[i] = " "
    return "".join(chars)


def _expand_integer_ranges_for_numbers(text):
    def _expand_cit(match):
        raw = match.group(0)
        inner = re.sub(r"\s+", "", raw)[1:-1]
        out_parts = []
        for part in re.split(r"[,;]", inner):
            if not part:
                continue
            if "-" in part:
                pieces = part.split("-")
                if len(pieces) == 2 and pieces[0].isdigit() and pieces[1].isdigit():
                    a, b = int(pieces[0]), int(pieces[1])
                    if 0 <= b - a <= 50:
                        out_parts.extend(str(n) for n in range(a, b + 1))
                        continue
            out_parts.append(part)
        return "[" + ", ".join(out_parts) + "]"

    def _expand_lbl(match):
        a, b = int(match.group("start")), int(match.group("end"))
        if 1 <= b - a <= 20:
            prefix = match["english"] or match["chinese"]
            return prefix + " " + " ".join(str(n) for n in range(a, b + 1))
        return match.group(0)

    expanded = CITATION_RE.sub(_expand_cit, text.translate(CITATION_PUNCT))
    expanded = LABEL_RANGE_RE.sub(_expand_lbl, expanded)
    return expanded


def number_counter(text):
    values = []
    for match in NUMBER_RE.finditer(_expand_integer_ranges_for_numbers(normalized_for_checks(text))):
        number = match.group("number").replace(",", "")
        if number.startswith("+"):
            number = number[1:]
        if match.group("percent"):
            number += "%"
        values.append(number)
    return Counter(values)


def unit_counter(text):
    values = []
    for match in UNIT_RE.finditer(normalized_for_checks(text)):
        number = match.group("number").replace(",", "").lstrip("+")
        raw_unit = match.group("unit").replace("µ", "μ")
        canon_unit = UNIT_ALIASES.get(raw_unit, raw_unit)
        values.append(number + " " + canon_unit)
    return Counter(values)


def comparator_counter(text):
    cleaned = _mask_math_and_urls(normalized_for_checks(text))
    values = []
    for match in COMPARATOR_RE.finditer(cleaned):
        raw_op = re.sub(r"\s+", " ", match.group("op").strip().lower())
        canon_op = COMPARATOR_CANON.get(raw_op)
        if not canon_op:
            continue
        number = match.group("number").replace(",", "").lstrip("+")
        values.append(f"{canon_op} {number}")
    return Counter(values)


def citation_counter(text):
    translated = text.translate(CITATION_PUNCT)
    results = []
    for raw in CITATION_RE.findall(translated):
        inner = re.sub(r"\s+", "", raw)[1:-1]
        expanded = []
        for part in inner.split(","):
            for subpart in part.split(";"):
                if not subpart:
                    continue
                if "-" in subpart:
                    pieces = subpart.split("-")
                    if len(pieces) == 2 and pieces[0].isdigit() and pieces[1].isdigit():
                        a, b = int(pieces[0]), int(pieces[1])
                        if 0 <= b - a <= 50:
                            expanded.extend(str(n) for n in range(a, b + 1))
                            continue
                expanded.append(subpart)
        results.append("[" + ",".join(expanded) + "]")
    return Counter(results)


def equation_number_counter(text):
    normalized = str(text).replace("（", "(").replace("）", ")")
    return Counter(re.sub(r"\s+", "", value) for value in EQUATION_NUMBER_RE.findall(normalized))


def doi_counter(text):
    return Counter(value.rstrip(".,;，。；").lower() for value in DOI_RE.findall(text))


def url_counter(text):
    return Counter(value.rstrip(".,;，。；") for value in URL_RE.findall(text))


def math_counter(text):
    return Counter(value.strip() for value in MATH_RE.findall(text))


def _canonical_label_kind(raw_label):
    label = raw_label.lower()
    if label == "图" or label.startswith("fig"):
        return "figure"
    if label == "表" or label.startswith("table"):
        return "table"
    if label in {"方案", "路线"} or label.startswith("scheme"):
        return "scheme"
    if label == "算法" or label.startswith("alg"):
        return "algorithm"
    return "equation"


def label_counter(text):
    normalized = str(text).replace("（", "(").replace("）", ")")
    labels = Counter()
    covered = []

    def overlaps(span):
        return any(not (span[1] <= s or span[0] >= e) for s, e in covered)

    for match in LABEL_RANGE_RE.finditer(normalized):
        start_num, end_num = int(match.group("start")), int(match.group("end"))
        if 1 <= end_num - start_num <= 20:
            kind = _canonical_label_kind(match["english"] or match["chinese"])
            for num in range(start_num, end_num + 1):
                labels[f"{kind}:{num}"] += 1
            covered.append(match.span())

    for match in LABEL_PANEL_LIST_RE.finditer(normalized):
        if overlaps(match.span()):
            continue
        kind = _canonical_label_kind(match["english"] or match["chinese"])
        number = match.group("number").lower()
        panel_str = match.group("paren_panels") or match.group("bare_panels") or ""
        panels = [p.strip().lower() for p in re.split(r"[,、]", panel_str) if p.strip()]
        for panel in panels:
            labels[f"{kind}:{number}{panel}"] += 1
        covered.append(match.span())

    for match in LABEL_SINGLE_RE.finditer(normalized):
        if overlaps(match.span()):
            continue
        kind = _canonical_label_kind(match["english"] or match["chinese"])
        number = match["number"].lower().replace("–", "-")
        panel = (match["panel"] or "").strip("()").lower()
        labels[f"{kind}:{number}{panel}"] += 1
    return labels


def phrase_pattern(phrase):
    escaped = re.escape(phrase.strip())
    if not escaped:
        return None
    start = r"(?<![A-Za-z0-9_])" if phrase[0].isalnum() else ""
    end = r"(?![A-Za-z0-9_])" if phrase[-1].isalnum() else ""
    return re.compile(start + escaped + end, re.I)


def term_hits(source, entry):
    variants = [entry["source"]] + [value.strip() for value in entry["source_variants"].split("|") if value.strip()]
    hits = []
    for variant in variants:
        pattern = phrase_pattern(variant)
        if pattern and pattern.search(source):
            hits.append(variant)
    return hits


def counter_dict(counter):
    return {key: counter[key] for key in sorted(counter)}


def ratio(passed, total):
    return round(passed / total, 6) if total else None


def structural_zone(source_row):
    kind = str(source_row.get("kind") or "body")
    section = str(source_row.get("section") or "").lower()
    if kind in {"title", "caption", "table"}:
        return kind
    if "abstract" in section:
        return "abstract"
    if "conclusion" in section or "summary" in section:
        return "conclusion"
    return "body"


def main():
    args = parse_args()
    out = Path(args.out).expanduser().resolve()
    if out in {Path(path).expanduser().resolve() for path in (args.units, args.translations, args.glossary)}:
        print("ERROR: audit output must not overwrite its input", file=sys.stderr)
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    errors, warnings = [], []
    unit_issues = defaultdict(list)

    def issue(unit_id, code, message, severity="error"):
        target = errors if severity == "error" else warnings
        target.append({"unit_id": unit_id, "code": code, "message": message})
        unit_issues[unit_id].append({"severity": severity, "code": code, "message": message})

    try:
        expected_rows = load_jsonl(args.units)
        translation_rows = load_jsonl(args.translations)
        glossary = load_glossary(args.glossary)
    except (OSError, UnicodeError, ValueError, csv.Error) as exc:
        report = {
            "tool": "audit_translation.py", "version": VERSION, "passed": False, "complete": False,
            "summary": {"fatal_input_error": True}, "errors": [{"unit_id": "", "code": "input_error", "message": str(exc)}],
            "warnings": [], "unit_issues": {},
        }
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    expected, expected_order = {}, []
    for row in expected_rows:
        unit_id = str(row.get("unit_id") or "")
        line = row["__line__"]
        if not unit_id:
            issue(f"units.jsonl:{line}", "missing_unit_id", "Expected unit has no unit_id")
            continue
        if unit_id in expected:
            issue(unit_id, "duplicate_expected_id", f"Duplicate expected unit at line {line}")
            continue
        if not isinstance(row.get("source"), str) or not row.get("source"):
            issue(unit_id, "missing_source", "Expected unit source must be a nonempty string")
        expected[unit_id] = row
        expected_order.append(unit_id)

    translations = {}
    for row in translation_rows:
        unit_id = str(row.get("unit_id") or "")
        line = row["__line__"]
        if not unit_id:
            issue(f"translation.jsonl:{line}", "missing_unit_id", "Translation row has no unit_id")
            continue
        if unit_id in translations:
            issue(unit_id, "duplicate_translation_id", f"Duplicate translation at line {line}")
            continue
        translations[unit_id] = row
        if unit_id not in expected:
            issue(unit_id, "unknown_translation_id", "Translation ID does not occur in expected units")

    terms = {}
    for entry in glossary:
        term_id = entry["term_id"]
        if not term_id or not entry["source"] or not entry["target"]:
            issue(f"glossary.csv:{entry['__line__']}", "invalid_glossary_row", "term_id, source and target are required")
            continue
        if term_id in terms:
            issue(term_id, "duplicate_term_id", f"Duplicate glossary term_id at line {entry['__line__']}")
        terms[term_id] = entry

    if not expected_order:
        issue("", "empty_expected_units", "No expected source units were provided")

    status_counts = Counter()
    metric_counts = Counter()
    zone_term_totals = Counter()
    zone_term_passed = Counter()
    human_review_checklist = []

    checks = [
        ("number_mismatch", number_counter, "Numbers/percentages"),
        ("unit_mismatch", unit_counter, "Quantity units"),
        ("comparator_mismatch", comparator_counter, "Numeric comparators"),
        ("citation_mismatch", citation_counter, "Bracketed numeric citations"),
        ("equation_number_mismatch", equation_number_counter, "Parenthesized equation numbers"),
        ("doi_mismatch", doi_counter, "DOIs"),
        ("url_mismatch", url_counter, "URLs"),
        ("math_mismatch", math_counter, "LaTeX math spans"),
        ("label_mismatch", label_counter, "Figure, table and equation labels"),
    ]

    for unit_id in expected_order:
        source_row = expected[unit_id]
        row = translations.get(unit_id)
        source = str(source_row.get("source") or "")
        zone = structural_zone(source_row)
        source_values_by_check = {code: function(source) for code, function, _ in checks}
        relations = sorted({match.group(0).lower() for match in RELATION_RE.finditer(source)})
        term_matches = {term_id: hits for term_id, entry in terms.items()
                        if (hits := term_hits(source, entry))}
        current_status = row.get("status") if row else None
        if current_status != "excluded":
            for code, values in source_values_by_check.items():
                metric_counts[code + "_total"] += bool(values)
            if current_status != "preserved":
                metric_counts["relation_total"] += bool(relations)
                metric_counts["term_total"] += len(term_matches)
                zone_term_totals[zone] += len(term_matches)
        if row is None:
            status_counts["missing"] += 1
            issue(unit_id, "missing_translation", "Required unit has no translation row")
            human_review_checklist.append({"unit_id": unit_id, "reason": "missing_translation", "pages": source_row.get("pages", [])})
            continue
        for field in ("paragraph_id", "pages", "source_type", "source"):
            if field not in row:
                issue(unit_id, "source_field_missing", f"Required traceability field {field} is absent")
            elif row[field] != source_row.get(field):
                issue(unit_id, "source_field_changed", f"{field} differs from the expected source unit")
        status = str(row.get("status") or "pending")
        status_counts[status] += 1
        if status not in STATUSES:
            issue(unit_id, "invalid_status", f"Unsupported status: {status}")
            continue
        target = row.get("target") or ""
        if not isinstance(target, str):
            issue(unit_id, "invalid_target", "target must be a string")
            continue
        note = str(row.get("translation_note") or "").strip()
        uncertainty = str(row.get("uncertainty") or "").strip()
        exclusion_reason = str(row.get("exclusion_reason") or "").strip()

        if status in {"translated", "preserved", "uncertain"} and not target.strip():
            issue(unit_id, "empty_target", f"Status {status} requires a nonempty target")
        if status in {"translated", "preserved", "uncertain"} and not note:
            issue(unit_id, "missing_translation_note", "A concise translation basis is required")
        if status == "preserved" and target != source:
            issue(unit_id, "preserved_text_changed", "Preserved target must exactly equal source")
        if status == "excluded" and not exclusion_reason:
            issue(unit_id, "missing_exclusion_reason", "Excluded content requires a reason")
        if status == "untranslated" and "⟦UNTRANSLATED:" not in target:
            issue(unit_id, "missing_untranslated_marker", "Untranslated target must contain ⟦UNTRANSLATED: reason⟧")
        if status == "untranslated" and not uncertainty and not exclusion_reason:
            issue(unit_id, "missing_untranslated_reason", "Untranslated content requires uncertainty or exclusion_reason")
        if status == "uncertain":
            if not uncertainty:
                issue(unit_id, "missing_uncertainty", "Uncertain translation requires a specific uncertainty")
            if "⟦UNCERTAIN:" not in target:
                issue(unit_id, "missing_uncertain_marker", "Uncertain target must contain ⟦UNCERTAIN: reason⟧")
        if status in {"translated", "preserved", "excluded"} and ("⟦UNCERTAIN:" in target or "⟦UNTRANSLATED:" in target):
            issue(unit_id, "marker_status_mismatch", "Final status conflicts with an unresolved translation marker")
        if status == "translated" and target.strip() == source.strip():
            issue(unit_id, "target_equals_source", "Possible untranslated text; verify intentional identity", "warning")

        if status in {"pending", "uncertain", "untranslated"}:
            human_review_checklist.append({
                "unit_id": unit_id,
                "reason": f"status:{status}",
                "pages": source_row.get("pages", []),
                "detail": uncertainty or exclusion_reason or "Pending translation",
            })

        norm_flags = source_row.get("normalization") or []
        if any("ocr_extracted" in str(f) or "cross_page" in str(f) for f in norm_flags):
            human_review_checklist.append({
                "unit_id": unit_id,
                "reason": "extraction_boundary",
                "pages": source_row.get("pages", []),
                "detail": ", ".join(str(f) for f in norm_flags),
            })

        term_ids = row.get("term_ids") or []
        if not isinstance(term_ids, list) or any(not isinstance(value, str) for value in term_ids):
            issue(unit_id, "invalid_term_ids", "term_ids must be an array of strings")
            term_ids = []
        unknown_terms = sorted(set(term_ids) - set(terms))
        if unknown_terms:
            issue(unit_id, "unknown_term_id", f"Unknown glossary IDs: {unknown_terms}")

        checkable = status in {"translated", "preserved", "uncertain"} and bool(target)
        if checkable:
            for code, function, label in checks:
                source_values, target_values = source_values_by_check[code], function(target)
                if source_values != target_values:
                    issue(unit_id, code, f"{label} differ; source={counter_dict(source_values)}, target={counter_dict(target_values)}")
                if source_values and source_values == target_values:
                    metric_counts[code + "_passed"] += 1

            for term_id, hits in (term_matches.items() if status != "preserved" else ()):
                entry = terms[term_id]
                term_ok = True
                if term_id not in term_ids:
                    term_ok = False
                    issue(unit_id, "term_id_missing", f"Source term {hits[0]!r} requires term_ids entry {term_id}")
                if not phrase_pattern(entry["target"]).search(target):
                    term_ok = False
                    issue(unit_id, "locked_term_missing", f"Source term {hits[0]!r} requires target {entry['target']!r}")
                forbidden = [value.strip() for value in entry["forbidden_targets"].split("|") if value.strip()]
                present_forbidden = [value for value in forbidden if value in target]
                if present_forbidden:
                    term_ok = False
                    issue(unit_id, "forbidden_term_used", f"Forbidden target(s) for {term_id}: {present_forbidden}")
                if term_ok:
                    metric_counts["term_passed"] += 1
                    zone_term_passed[zone] += 1

            if relations and status != "preserved":
                if row.get("relation_checked") is True:
                    metric_counts["relation_passed"] += 1
                else:
                    issue(unit_id, "relation_not_checked", f"Confirm relation_checked after reviewing: {relations}")

            if status == "translated":
                # Author-year citations check
                ay_matches = AUTHOR_YEAR_RE.findall(source)
                if ay_matches:
                    ay_years = Counter(re.findall(r"(?:19|20)\d{2}", " ".join(ay_matches)))
                    missing_years = [yr for yr, cnt in ay_years.items() if target.count(yr) < cnt]
                    if missing_years:
                        issue(unit_id, "author_year_citation_mismatch", f"Author-year citation year(s) missing in target: {missing_years}", "warning")
                        human_review_checklist.append({"unit_id": unit_id, "reason": "author_year_citation_mismatch", "pages": source_row.get("pages", [])})

                # Negation and exclusive condition cue checks
                if STRONG_NEGATION_RE.search(source) and not ZH_NEGATION_RE.search(target):
                    issue(unit_id, "negation_cue_missing", "Source contains strong negation cue; verify polarity in target", "warning")
                    human_review_checklist.append({"unit_id": unit_id, "reason": "negation_cue_missing", "pages": source_row.get("pages", [])})
                if EXCLUSIVE_COND_RE.search(source) and not ZH_COND_RE.search(target):
                    issue(unit_id, "condition_cue_missing", "Source contains exclusive condition cue; verify qualifier in target", "warning")
                    human_review_checklist.append({"unit_id": unit_id, "reason": "condition_cue_missing", "pages": source_row.get("pages", [])})

                if len(COREF_PRONOUN_RE.findall(source)) >= 3:
                    human_review_checklist.append({"unit_id": unit_id, "reason": "dense_coreference", "pages": source_row.get("pages", [])})

    if len(expected_order) != len(set(expected_order)):
        issue("", "expected_id_coverage", "Expected unit IDs are not unique")
    complete = not errors and all(status_counts.get(status, 0) == 0 for status in {"pending", "untranslated", "uncertain", "missing"})
    applicable_units = len(expected_order) - status_counts.get("excluded", 0)
    final_units = status_counts.get("translated", 0) + status_counts.get("preserved", 0)
    metric_counts["completion_total"] = applicable_units
    metric_counts["completion_passed"] = final_units

    metrics = {
        "structural_completion_rate": ratio(metric_counts["completion_passed"], metric_counts["completion_total"]),
        "locked_term_compliance_rate": ratio(metric_counts["term_passed"], metric_counts["term_total"]),
        "number_preservation_rate": ratio(metric_counts["number_mismatch_passed"], metric_counts["number_mismatch_total"]),
        "quantity_unit_preservation_rate": ratio(metric_counts["unit_mismatch_passed"], metric_counts["unit_mismatch_total"]),
        "comparator_preservation_rate": ratio(metric_counts["comparator_mismatch_passed"], metric_counts["comparator_mismatch_total"]),
        "citation_preservation_rate": ratio(metric_counts["citation_mismatch_passed"], metric_counts["citation_mismatch_total"]),
        "equation_number_preservation_rate": ratio(metric_counts["equation_number_mismatch_passed"], metric_counts["equation_number_mismatch_total"]),
        "math_span_preservation_rate": ratio(metric_counts["math_mismatch_passed"], metric_counts["math_mismatch_total"]),
        "label_preservation_rate": ratio(metric_counts["label_mismatch_passed"], metric_counts["label_mismatch_total"]),
        "doi_preservation_rate": ratio(metric_counts["doi_mismatch_passed"], metric_counts["doi_mismatch_total"]),
        "url_preservation_rate": ratio(metric_counts["url_mismatch_passed"], metric_counts["url_mismatch_total"]),
        "relation_review_confirmation_rate": ratio(metric_counts["relation_passed"], metric_counts["relation_total"]),
    }

    section_term_consistency = {}
    for zone in ("title", "abstract", "body", "caption", "table", "conclusion"):
        total_z = zone_term_totals.get(zone, 0)
        passed_z = zone_term_passed.get(zone, 0)
        if total_z:
            section_term_consistency[zone] = {
                "passed": passed_z,
                "total": total_z,
                "rate": ratio(passed_z, total_z),
            }

    # Deduplicate human_review_checklist by (unit_id, reason)
    seen_checklist = set()
    dedup_checklist = []
    for item in human_review_checklist:
        key = (item["unit_id"], item["reason"])
        if key not in seen_checklist:
            seen_checklist.add(key)
            dedup_checklist.append(item)

    report = {
        "tool": "audit_translation.py",
        "version": VERSION,
        "passed": not errors,
        "complete": complete,
        "summary": {
            "expected_units": len(expected_order),
            "translation_rows": len(translation_rows),
            "glossary_terms": len(terms),
            "status_counts": dict(sorted(status_counts.items())),
            "error_count": len(errors),
            "warning_count": len(warnings),
            "metrics": metrics,
            "metric_counts": dict(sorted(metric_counts.items())),
            "section_term_consistency": section_term_consistency,
            "semantic_quality_certified": False,
        },
        "errors": errors,
        "warnings": warnings,
        "unit_issues": dict(unit_issues),
        "human_review_checklist": dedup_checklist[:100],
        "input_sha256": {
            key: hashlib.sha256(Path(path).read_bytes()).hexdigest()
            for key, path in (("units", args.units), ("translations", args.translations), ("glossary", args.glossary))
        },
    }
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"out": str(out), "passed": not errors, "complete": complete, "errors": len(errors), "warnings": len(warnings)}, ensure_ascii=False))
    if errors:
        return 1
    if args.require_complete and not complete:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
