#!/usr/bin/env python3
"""Shared deterministic invariants, epistemic-tier, terminology, and style engine.

Pure Python 3.9+ stdlib. Used by prepare_manuscript.py and fidelity_audit.py so
pre-edit diagnostics and post-edit verification share a single source of truth.
"""

from __future__ import annotations

import re
import sys
sys.dont_write_bytecode = True
import unicodedata
from collections import Counter
from typing import Any


# ---------------------------------------------------------------------------
# Basic text utilities & protected-block masking
# ---------------------------------------------------------------------------

def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def compact_token(token: str) -> str:
    token = unicodedata.normalize("NFC", normalize_newlines(token))
    token = token.replace("−", "-")
    return re.sub(r"\s+", " ", token.strip())


def compact_measurement(token: str) -> str:
    token = compact_token(token)
    token = token.replace("µ", "μ").replace("℃", "°C").replace("⋅", "·")
    return token.replace(" ", "")


SUBSCRIPT_TRANS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
SUPERSCRIPT_TRANS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")


def normalize_subscripts(token: str) -> str:
    return token.translate(SUBSCRIPT_TRANS)


# ---------------------------------------------------------------------------
# Code, URLs, HTML tags, Bohr markers, and smart math extraction
# ---------------------------------------------------------------------------

FENCED_CODE_RE = re.compile(r"(?:^|\n)(`{3,}|~{3,})[^\n]*\n.*?\n\1(?=\n|$)", re.DOTALL)
INLINE_CODE_RE = re.compile(r"(?<!`)(`+)([^`\n]+?)\1(?!`)")
HTML_TAG_RE = re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s+[^<>]*)?/?>")
URL_RE = re.compile(r"\bhttps?://[^\s<>)\]]+")
DOI_RE = re.compile(r"\b(?:doi:\s*)?10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", re.IGNORECASE)
BOHR_MEDIA_RE = re.compile(r"\[\[(?:img|fig|figure|table|media):[^\]]+\]\]")

DISPLAY_MATH_RES = [
    re.compile(r"\$\$.*?\$\$", re.DOTALL),
    re.compile(r"\\\[.*?\\\]", re.DOTALL),
    re.compile(
        r"\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|eqnarray\*?|split|cases)\}.*?"
        r"\\end\{\1\}",
        re.DOTALL,
    ),
]
PAREN_MATH_RE = re.compile(r"\\\(.*?\\\)", re.DOTALL)
INLINE_DOLLAR_CANDIDATE_RE = re.compile(
    r"(?<!\\)(?<!\$)\$(?!\$|\s)((?:\\.|[^$\n])+?)(?<!\s)(?<!\\)\$(?!\$)"
)
MATH_INDICATOR_RE = re.compile(r"[=<>^_\\{}()+\-*/±≤≥≠≈×÷α-ωΑ-Ω∫∑∏√∞∂∇]")
CURRENCY_PROSE_RE = re.compile(
    r"^\d[\d,]*(?:\.\d+)?(?:\s*(?:million|billion|thousand|trillion|USD|EUR|GBP|CNY|RMB|per\b|to\b|and\b|[a-zA-Z]{3,}))",
    re.IGNORECASE,
)


def _is_likely_inline_math(inner: str) -> bool:
    """Distinguish genuine inline LaTeX math ($x=y$, $p<0.05$, $k$) from currency ($50 ... $80)."""
    stripped = inner.strip()
    if not stripped:
        return False
    if CURRENCY_PROSE_RE.match(stripped):
        return False
    if MATH_INDICATOR_RE.search(stripped):
        return True
    # Single symbol / short variable like $p$, $n$, $x$, $N$, $R$
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9']{0,3}", stripped):
        return True
    return False


def find_code_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for match in FENCED_CODE_RE.finditer(text):
        spans.append((match.start(), match.end()))
    for match in INLINE_CODE_RE.finditer(text):
        if not any(s <= match.start() < e for s, e in spans):
            spans.append((match.start(), match.end()))
    spans.sort()
    return spans


def find_math_spans(text: str) -> list[tuple[int, int, str]]:
    code_spans = find_code_spans(text)

    def inside_code(pos: int) -> bool:
        return any(s <= pos < e for s, e in code_spans)

    candidates: list[tuple[int, int, str]] = []
    for pattern in DISPLAY_MATH_RES:
        for match in pattern.finditer(text):
            if not inside_code(match.start()):
                candidates.append((match.start(), match.end(), normalize_newlines(match.group(0))))
    for match in PAREN_MATH_RE.finditer(text):
        if not inside_code(match.start()):
            candidates.append((match.start(), match.end(), normalize_newlines(match.group(0))))
    for match in INLINE_DOLLAR_CANDIDATE_RE.finditer(text):
        if inside_code(match.start()):
            continue
        if _is_likely_inline_math(match.group(1)):
            candidates.append((match.start(), match.end(), normalize_newlines(match.group(0))))

    candidates.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    selected: list[tuple[int, int, str]] = []
    occupied_until = -1
    for start, end, val in candidates:
        if start >= occupied_until:
            selected.append((start, end, val))
            occupied_until = end
    return selected


def nonoverlapping_math(text: str) -> list[str]:
    return [val for _, _, val in find_math_spans(text)]


def mask_spans(text: str, spans: list[tuple[int, int]], fill: str = " ") -> str:
    if not spans:
        return text
    chars = list(text)
    for start, end in spans:
        for idx in range(max(0, start), min(len(chars), end)):
            if chars[idx] != "\n":
                chars[idx] = fill
    return "".join(chars)


def strip_markup_for_bounds(text: str) -> str:
    """Mask HTML tags, Markdown autolinks, code blocks, and blockquote markers before bound scanning."""
    spans: list[tuple[int, int]] = []
    spans.extend(find_code_spans(text))
    for match in HTML_TAG_RE.finditer(text):
        spans.append((match.start(), match.end()))
    for match in re.finditer(r"<https?://[^>\s]+>", text):
        spans.append((match.start(), match.end()))
    for match in re.finditer(r"(?:^|\n)[ \t]*(?:>[ \t]*)+", text):
        spans.append((match.start(), match.end()))
    return mask_spans(text, spans)


def extract_protected_blocks(text: str) -> dict[str, list[str]]:
    code_blocks = [normalize_newlines(m.group(0).strip()) for m in FENCED_CODE_RE.finditer(text)]
    masked = mask_spans(text, [(m.start(), m.end()) for m in FENCED_CODE_RE.finditer(text)])
    inline_code = [m.group(0) for m in INLINE_CODE_RE.finditer(masked)]
    urls = [m.group(0).rstrip(".,;:)") for m in URL_RE.finditer(masked)]
    dois = [m.group(0).rstrip(".,;:)") for m in DOI_RE.finditer(masked)]
    bohr_media = [m.group(0) for m in BOHR_MEDIA_RE.finditer(masked)]
    return {
        "code_blocks": code_blocks,
        "inline_code": inline_code,
        "urls": urls,
        "dois": dois,
        "bohr_media": bohr_media,
    }


# ---------------------------------------------------------------------------
# Numbers, ranges, compound measurements, numerical bounds, sci tokens
# ---------------------------------------------------------------------------

NUMBER_BODY = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?"
# Unary sign applies only when NOT immediately preceded by a digit (so 10-20 is a range, not 10 and -20).
SIGNED_NUMBER_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_.])(?P<sign>[-+±−])\s*(?=" + NUMBER_BODY + r")|"
    r"(?<![A-Za-z0-9_.]))(?P<body>" + NUMBER_BODY + r")"
)
RANGE_DASH_BETWEEN_DIGITS_RE = re.compile(r"(?<=\d)[ \t]*[-–—][ \t]*(?=\d)")

BOUND_OP_RE = re.compile(
    r"(?<![<>=!≤≥≠≈])(?P<op><=|>=|!=|≤|≥|≠|<|>|≈)[ \t]*(?P<val>(?:[-+±−][ \t]*)?" + NUMBER_BODY + r")"
)
BOUND_SYMBOL = {"<=": "≤", ">=": "≥", "!=": "≠"}

# Sorted longest-first for greedy matching.
BASE_UNITS = sorted(
    [
        "mol%", "wt%", "vol%", "at%", "ppm", "ppb", "ppt",
        "mmol", "μmol", "µmol", "umol", "nmol", "pmol", "fmol", "mol",
        "kHz", "MHz", "GHz", "THz", "Hz", "keV", "MeV", "GeV", "TeV", "eV",
        "kPa", "MPa", "GPa", "hPa", "mbar", "bar", "atm", "Torr", "mmHg", "Pa",
        "kcal", "kJ", "MJ", "cal", "mJ", "J", "kW", "MW", "GW", "mW", "μW", "W",
        "kV", "mV", "μV", "V", "mA", "μA", "µA", "nA", "pA", "A",
        "kΩ", "MΩ", "GΩ", "mΩ", "Ω",
        "mg", "μg", "µg", "ug", "ng", "pg", "fg", "kg", "g",
        "mL", "μL", "µL", "uL", "nL", "pL", "dL", "L",
        "mM", "μM", "µM", "uM", "nM", "pM", "fM", "M",
        "km", "cm", "mm", "μm", "µm", "um", "nm", "pm", "fm", "Å", "m",
        "min", "ms", "μs", "µs", "us", "ns", "ps", "fs", "hr", "hrs", "h", "s", "d", "K",
        "kDa", "MDa", "Da", "bp", "kb", "Mb", "Gb", "TB", "GB", "MB", "KB",
        "rpm", "fps", "dpi", "px", "dB", "rad", "deg", "ha",
        "IU", "CFU", "PFU", "Gy", "mGy", "Sv", "mSv", "Bq", "mT", "T", "cd", "lm", "lx",
        "℃", "°C", "°F", "°", "%", "‰",
        "小时", "分钟", "秒", "天", "日", "周", "月", "年", "倍", "个", "只", "例", "名", "组", "次", "岁",
    ],
    key=len,
    reverse=True,
)
BASE_UNIT_PATTERN = "(?:" + "|".join(re.escape(u) for u in BASE_UNITS) + ")"
UNIT_POWER_PATTERN = r"(?:(?:\^[-+]?\d+)|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+)?"
COMPOUND_UNIT_PATTERN = (
    BASE_UNIT_PATTERN + UNIT_POWER_PATTERN
    + r"(?:\s*(?:/|·|⋅|\*)\s*" + BASE_UNIT_PATTERN + UNIT_POWER_PATTERN + r")*"
)
MEASUREMENT_RE = re.compile(
    r"(?<![A-Za-z0-9_.])(?P<num>(?:[-+±−]\s*)?" + NUMBER_BODY + r")\s*(?P<unit>" + COMPOUND_UNIT_PATTERN + r")(?![A-Za-z])"
)

ZH_TO_EN_UNIT = {
    "小时": "h",
    "分钟": "min",
    "秒": "s",
    "天": "d",
    "日": "d",
    "倍": "fold",
}
EN_UNIT_SYNONYMS = {
    "hr": "h",
    "hrs": "h",
    "day": "d",
    "days": "d",
    "sec": "s",
    "secs": "s",
    "℃": "°C",
    "µ": "μ",
}

# Indexed chemical / biological / materials identifiers (e.g., CO2, PM2.5, IL-6, p53, SARS-CoV-2, TiO2)
SCI_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_./])(?:"
    r"[A-Za-z][A-Za-z0-9-]*[A-Za-z](?:[-.]?\d+(?:\.\d+)?|[₀₁₂₃₄₅₆₇₈₉]+)(?:[A-Za-z0-9₀₁₂₃₄₅₆₇₈₉-]*)"
    r"|[A-Z][a-z]?(?:[₀₁₂₃₄₅₆₇₈₉]+|\d+)(?:[A-Z][a-z]?(?:[₀₁₂₃₄₅₆₇₈₉]*|\d*))*"
    r"|[a-z]\d{2,3}"
    r"|\d+[A-Z][a-z]?[0-9₀₁₂₃₄₅₆₇₈₉]*"
    r")(?![A-Za-z0-9_])"
)


def extract_numbers(text: str, normalize_commas: bool = False) -> Counter[str]:
    """Extract numeric tokens while treating inter-digit hyphens (10-20) as ranges, not negative signs."""
    # Replace range dash between digits with space-en-dash-space so 10-20 -> 10, 20 just like 10–20.
    cleaned = RANGE_DASH_BETWEEN_DIGITS_RE.sub(" – ", text)
    tokens: list[str] = []
    for match in SIGNED_NUMBER_RE.finditer(cleaned):
        sign = match.group("sign") or ""
        body = match.group("body")
        tok = compact_token((sign + body).replace("−", "-")).replace(" ", "")
        if normalize_commas:
            tok = tok.replace(",", "")
        tokens.append(tok)
    return Counter(tokens)


def normalize_unit_str(unit: str, cross_lingual: bool = False) -> str:
    u = compact_measurement(unit).translate(SUPERSCRIPT_TRANS)
    u = u.replace("^", "")
    if cross_lingual:
        for zh, en in ZH_TO_EN_UNIT.items():
            u = u.replace(zh, en)
    for src, dst in EN_UNIT_SYNONYMS.items():
        if u == src:
            u = dst
    return u


def extract_measurements(text: str, cross_lingual: bool = False) -> Counter[str]:
    """Extract number + compound-unit measurements, ignoring decade plurals like 1990s."""
    cleaned = RANGE_DASH_BETWEEN_DIGITS_RE.sub(" – ", text)
    tokens: list[str] = []
    for match in MEASUREMENT_RE.finditer(cleaned):
        raw_num = compact_token(match.group("num")).replace(" ", "")
        raw_unit = match.group("unit")
        # Exclude decade plurals (1980s, 1990s, 2000s, 2010s, 2020s) when no space before 's'
        if raw_unit == "s" and re.fullmatch(r"(?:19|20)\d0", raw_num) and match.group(0).endswith("0s"):
            continue
        # Exclude bare 'd' attached to digits like '3d' unless spaced or standard unit
        if raw_unit == "d" and re.search(r"\dd$", match.group(0)):
            continue
        norm_unit = normalize_unit_str(raw_unit, cross_lingual=cross_lingual)
        tokens.append(f"{raw_num}{norm_unit}")
    return Counter(tokens)


def extract_numeric_bounds(text: str) -> Counter[str]:
    """Extract explicit numerical bounds (<, <=/≤, >, >=/≥, !=/≠, ≈) as canonical 'op value' tokens."""
    cleaned = strip_markup_for_bounds(text)
    bounds: Counter[str] = Counter()
    for match in BOUND_OP_RE.finditer(cleaned):
        op = BOUND_SYMBOL.get(match.group("op"), match.group("op"))
        val = compact_measurement(match.group("val")).replace(",", "")
        bounds[f"{op}{val}"] += 1
    return bounds


# ---------------------------------------------------------------------------
# Citations (LaTeX, Bohr, Numeric, Author-Year) and Cross-References
# ---------------------------------------------------------------------------

LATEX_CITE_RE = re.compile(
    r"\\(?P<command>(?:cite\w*|parencite|textcite|autocite|footcite|nocite)\*?)"
    r"(?P<options>(?:\s*\[[^\]]*\]){0,2})\s*\{(?P<keys>[^{}]+)\}"
)
BOHR_CITE_RE = re.compile(r"\[\[cite:([^\]|]+)(?:\|[^\]]*)?\]\]")
NUMERIC_CITE_RE = re.compile(r"\[\s*\d+(?:\s*[-–—,，;；]\s*\d+)*\s*\]")

# Author-year citations: (Smith et al., 2020), (Smith & Jones, 2021; Lee, 2019a), Smith et al. (2020), (张三等，2022)
EN_AUTHOR_SINGLE = r"[A-Z][A-Za-z'’-]+(?:\s+(?:van|von|de|del|la|di)\s+[A-Z][A-Za-z'’-]+)?"
EN_AUTHOR_GROUP = (
    EN_AUTHOR_SINGLE
    + r"(?:\s+et\s+al\.?|\s*(?:&|and)\s*" + EN_AUTHOR_SINGLE + r")?"
)
YEAR_TOKEN = r"(?:19|20)\d{2}[a-z]?"
PAREN_AY_RE = re.compile(
    r"\((?P<body>(?:" + EN_AUTHOR_GROUP + r"\s*,\s*" + YEAR_TOKEN + r"(?:\s*,\s*" + YEAR_TOKEN + r")*"
    r"(?:\s*;\s*|\s*,\s*)?)+)\)"
)
NARRATIVE_AY_RE = re.compile(
    r"\b(?P<author>" + EN_AUTHOR_SINGLE + r"(?:\s+et\s+al\.?|\s*(?:&|and)\s*" + EN_AUTHOR_SINGLE + r"))\s*\(\s*(?P<year>" + YEAR_TOKEN + r")\s*\)"
)
ZH_AY_RE = re.compile(
    r"[（(](?P<author>[\u4e00-\u9fff]{2,4}(?:等|和[\u4e00-\u9fff]{2,4})?)\s*[,，]\s*(?P<year>" + YEAR_TOKEN + r")[）)]"
)
AY_ENTRY_RE = re.compile(
    r"(?P<author>" + EN_AUTHOR_GROUP + r")\s*,\s*(?P<years>" + YEAR_TOKEN + r"(?:\s*,\s*" + YEAR_TOKEN + r")*)"
)

LATEX_REF_RE = re.compile(r"\\(?:ref|eqref|autoref|cref|Cref|label)\s*\{([^{}]+)\}")
BOHR_REF_RE = re.compile(r"\[\[ref:([^\]|]+)(?:\|[^\]]*)?\]\]")

TEXT_REF_RE = re.compile(
    r"(?P<kind>"
    r"\b(?:Supplementary|Extended\s+Data|Supporting)\s+(?:Fig(?:ure)?s?|Tables?|Tabs?|Movies?|Videos?|Notes?|Data)\.?|"
    r"\b(?:Fig(?:ure)?s?|Tables?|Tabs?|Eq(?:uation)?s?|Schemes?|Algorithms?|Sections?|Secs?|Appendix|Appendices)\.?|"
    r"附图|附表|补充图|补充表|图|表|公式|式|第\s*(?=\d+(?:\.\d+)*\s*[章节])"
    r")"
    r"\s*(?P<label>"
    r"\(?[A-Za-z]?\d+(?:[.–—-]\d+)*(?:\s*\([A-Za-z]\)|[A-Za-z](?![A-Za-z0-9]))?\)?"
    r"|[A-Z](?![a-z])"
    r")(?:\s*[章节])?",
    re.IGNORECASE,
)


def _canonicalize_crossref_kind(kind: str) -> str:
    k = re.sub(r"\s+", " ", kind.strip().lower().rstrip("."))
    if k.startswith(("supplementary fig", "supporting fig", "extended data fig")) or k in {"附图", "补充图"}:
        return "supp_fig"
    if k.startswith(("supplementary tab", "supporting tab", "extended data tab")) or k in {"附表", "补充表"}:
        return "supp_table"
    if k.startswith("fig") or k == "图":
        return "fig"
    if k.startswith("tab") or k == "表":
        return "table"
    if k.startswith("eq") or k in {"式", "公式"}:
        return "eq"
    if k.startswith("scheme"):
        return "scheme"
    if k.startswith("algorithm"):
        return "alg"
    if k.startswith("sec") or k == "第":
        return "sec"
    if k.startswith("append"):
        return "app"
    return k


def _canonicalize_crossref_label(label: str) -> str:
    cleaned = re.sub(r"\s+", "", label).strip("()（）").lower()
    cleaned = cleaned.replace("–", "-").replace("—", "-")
    return cleaned


def extract_citations(text: str) -> list[str]:
    events: list[tuple[int, str]] = []
    occupied: list[tuple[int, int]] = []

    def overlaps(s: int, e: int) -> bool:
        return any(s < oe and e > os for os, oe in occupied)

    for match in LATEX_CITE_RE.finditer(text):
        keys = ",".join(key.strip() for key in match["keys"].split(","))
        options = re.sub(r"\]\s+\[", "][", compact_token(match["options"]))
        events.append((match.start(), "latex:" + match["command"] + options + ":" + keys))
        occupied.append((match.start(), match.end()))

    for match in BOHR_CITE_RE.finditer(text):
        events.append((match.start(), "bohr:" + match.group(1).strip()))
        occupied.append((match.start(), match.end()))

    for match in NUMERIC_CITE_RE.finditer(text):
        if overlaps(match.start(), match.end()):
            continue
        value = re.sub(r"\s+", "", match.group(0)).replace("–", "-").replace("—", "-")
        value = value.replace("，", ",").replace("；", ";")
        events.append((match.start(), "numeric:" + value))
        occupied.append((match.start(), match.end()))

    for match in PAREN_AY_RE.finditer(text):
        if overlaps(match.start(), match.end()):
            continue
        body = match.group("body")
        sub_entries = []
        for entry in AY_ENTRY_RE.finditer(body):
            surname = entry.group("author").split()[0].rstrip(",").lower()
            years = [y.strip() for y in entry.group("years").split(",")]
            for yr in years:
                sub_entries.append(f"{surname}:{yr}")
        if sub_entries:
            events.append((match.start(), "ay:" + ";".join(sub_entries)))
            occupied.append((match.start(), match.end()))

    for match in NARRATIVE_AY_RE.finditer(text):
        if overlaps(match.start(), match.end()):
            continue
        surname = match.group("author").split()[0].rstrip(",").lower()
        events.append((match.start(), f"ay:{surname}:{match.group('year')}"))
        occupied.append((match.start(), match.end()))

    for match in ZH_AY_RE.finditer(text):
        if overlaps(match.start(), match.end()):
            continue
        author = re.sub(r"等$", "", match.group("author"))
        events.append((match.start(), f"ay:{author}:{match.group('year')}"))
        occupied.append((match.start(), match.end()))

    events.sort(key=lambda item: item[0])
    return [value for _, value in events]


def extract_crossrefs(text: str) -> tuple[list[str], list[str]]:
    """Return (canonical_crossrefs, surface_crossrefs) in document order."""
    events: list[tuple[int, str, str]] = []
    occupied: list[tuple[int, int]] = []

    def overlaps(s: int, e: int) -> bool:
        return any(s < oe and e > os for os, oe in occupied)

    for match in LATEX_REF_RE.finditer(text):
        tok = "latex:" + match.group(1).strip()
        events.append((match.start(), tok, tok))
        occupied.append((match.start(), match.end()))

    for match in BOHR_REF_RE.finditer(text):
        tok = "bohr:" + match.group(1).strip()
        events.append((match.start(), tok, tok))
        occupied.append((match.start(), match.end()))

    for match in TEXT_REF_RE.finditer(text):
        if overlaps(match.start(), match.end()):
            continue
        kind = _canonicalize_crossref_kind(match.group("kind"))
        label = _canonicalize_crossref_label(match.group("label"))
        if not label:
            continue
        # Guard against bare English single letter 'Appendix A' vs random words; only accept letter label for appendix
        if re.fullmatch(r"[a-z]", label) and kind != "app":
            continue
        canon = f"ref:{kind}:{label}"
        surf = "text:" + compact_token(match.group(0))
        events.append((match.start(), canon, surf))
        occupied.append((match.start(), match.end()))

    events.sort(key=lambda item: item[0])
    return [c for _, c, _ in events], [s for _, _, s in events]


def extract_sci_tokens(text: str) -> Counter[str]:
    """Extract indexed scientific/chemical/bio identifiers (CO2, PM2.5, IL-6, p53) outside math/code/URLs/crossrefs."""
    spans: list[tuple[int, int]] = []
    spans.extend(find_code_spans(text))
    spans.extend((s, e) for s, e, _ in find_math_spans(text))
    for pat in (URL_RE, DOI_RE, HTML_TAG_RE, LATEX_CITE_RE, BOHR_CITE_RE, LATEX_REF_RE, BOHR_REF_RE, TEXT_REF_RE):
        for m in pat.finditer(text):
            spans.append((m.start(), m.end()))
    masked = mask_spans(text, spans)
    # Also mask standard measurements like "5mg" so unit spacing fixes ("5mg" -> "5 mg") never false-trigger.
    meas_spans = [(m.start(), m.end()) for m in MEASUREMENT_RE.finditer(masked)]
    masked = mask_spans(masked, meas_spans)
    tokens: list[str] = []
    for match in SCI_TOKEN_RE.finditer(masked):
        raw = match.group(0)
        # Skip ordinal numbers (1st, 2nd, 3rd, 4th) and decade plurals (1990s)
        if re.fullmatch(r"\d+(?:st|nd|rd|th)", raw, re.IGNORECASE):
            continue
        if re.fullmatch(r"(?:19|20)\d0s", raw):
            continue
        # Skip pure unit-like IDs already covered elsewhere or single letter+single digit like S1 (unit IDs)
        if re.fullmatch(r"[SG]\d{1,4}", raw):
            continue
        tokens.append(normalize_subscripts(raw))
    return Counter(tokens)


# ---------------------------------------------------------------------------
# Unified Bilingual 4-Tier Epistemic Ladder & Relation/Polarity Engine
# ---------------------------------------------------------------------------

# Ordered longest-first within each bucket; overlapping spans are deduplicated.
EPISTEMIC_TIER_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    # Tier 4: Definitive / Strong
    ("tier4_strong", re.compile(r"\b(?:prov(?:e|es|ed|en|ing)|establish(?:es|ed|ing)?|confirm(?:s|ed|ing)?|demonstrat(?:e|es|ed|ing)|definitively|conclusively|undoubtedly|certainly)\b", re.I)),
    ("tier4_strong", re.compile(r"证明|证实|确证|验证|必然|毫无疑问")),
    # Tier 2: Tentative / Hedged (placed BEFORE tier3 so "初步表明" beats "表明")
    ("tier2_tentative", re.compile(r"初步表明|初步显示|提示|暗示|似乎|倾向于")),
    ("tier2_tentative", re.compile(r"\b(?:preliminar(?:y|ily)|suggest(?:s|ed|ing)?|impl(?:y|ies|ied|ying)|appear(?:s|ed|ing)?\s+to|seem(?:s|ed|ing)?\s+to|point(?:s|ed|ing)?\s+to|consistent\s+with)\b", re.I)),
    # Tier 3: Evidential / Moderate (exclude figure-pointer idiom "shown in Fig./Table")
    ("tier3_evidential", re.compile(r"\b(?:indicat(?:e|es|ed|ing)|show(?:s|ed|ing)?|shown(?!\s+in\b)|reveal(?:s|ed|ing)?|exhibit(?:s|ed|ing)?)\b", re.I)),
    ("tier3_evidential", re.compile(r"表明|显示|揭示|表现出")),
    # Tier 1: Speculative / Modal
    ("tier1_speculative", re.compile(r"\b(?:may|might|could|potential(?:ly)?|possibl(?:e|y)|likely|probably|hypothesiz(?:e|es|ed|ing)|speculat(?:e|es|ed|ing)|promising)\b", re.I)),
    ("tier1_speculative", re.compile(r"可能|或许|有望|推测|假设|潜在")),
]

NEGATION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("non_significant", re.compile(r"\b(?:not\s+statistically\s+significant|no\s+(?:statistically\s+)?significant\s+difference)\b", re.I)),
    ("non_significant", re.compile(r"无显著差异|差异不显著|未达统计学显著|无统计学意义")),
    ("not_observed", re.compile(r"\bnot\s+(?:observed|detected|found)\b", re.I)),
    ("not_observed", re.compile(r"未观察到|未发现|未检测到")),
    ("fail_unable", re.compile(r"\bfail(?:s|ed)?\s+to\b", re.I)),
    ("fail_unable", re.compile(r"未能|不能|无法")),
    # Exclude "not only" / "不仅" idiom from polarity negation to eliminate false positives
    ("negation", re.compile(r"\b(?:not(?!\s+only\b)|no(?!\s+longer\b|\s+less\b|\s+more\b)|none|never|neither|nor|without|lack(?:s|ed|ing)?|absent)\b", re.I)),
    ("negation", re.compile(r"没有|并无|并非|不再|不支持|不显著|无显著|无明显|(?<!不)未(?!来)")),
]

RELATION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("rel_association", re.compile(r"\b(?:associat(?:e|es|ed|ion)|correlat(?:e|es|ed|ion)|co-occur(?:s|red|ring)?|predict(?:s|ed|ing|ive)?)\b", re.I)),
    ("rel_association", re.compile(r"相关|关联|伴随")),
    ("rel_causation", re.compile(r"\b(?:caus(?:e|es|ed|ing)|driv(?:e|es|en|ing)|drove|induc(?:e|es|ed|ing)|trigger(?:s|ed|ing)?|mediat(?:e|es|ed|ing)|led\s+to|lead(?:s|ing)?\s+to|result(?:s|ed|ing)?\s+in)\b", re.I)),
    ("rel_causation", re.compile(r"导致|引起|造成|驱动|诱导|介导")),
    ("dir_increase", re.compile(r"\b(?:increas(?:e|es|ed|ing)|ris(?:e|es|ing)|rose|elevat(?:e|es|ed|ing|ion)|enhanc(?:e|es|ed|ing|ement)|higher|greater|upregulat(?:e|es|ed|ing|ion))\b", re.I)),
    ("dir_increase", re.compile(r"升高|增加|提高|高于|大于|上升|增强|上调")),
    ("dir_decrease", re.compile(r"\b(?:decreas(?:e|es|ed|ing)|reduc(?:e|es|ed|ing|tion)|declin(?:e|es|ed|ing)|drop(?:s|ped|ping)?|diminish(?:es|ed|ing)?|lower(?:s|ed|ing)?|less|downregulat(?:e|es|ed|ing|ion))\b", re.I)),
    ("dir_decrease", re.compile(r"降低|减少|低于|小于|下降|减弱|下调")),
]

SCOPE_BOUND_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("scope_limiter", re.compile(r"\b(?:only|solely|merely|exclusively|mainly|primarily|partially|in\s+vitro|in\s+vivo|in\s+silico|under\s+(?:the\s+)?tested\s+conditions|under\s+these\s+conditions|in\s+this\s+(?:model|cohort|study))\b", re.I)),
    # Guard against 不仅/不只/组成部分
    ("scope_limiter", re.compile(r"(?<!不)仅仅|(?<!不)仅|(?<!不)只(?![有要])|主要|(?<!组成)部分|在体外|在体内|在本研究条件下")),
    ("bound_lower", re.compile(r"\b(?:at\s+least|no\s+less\s+than|more\s+than|exceed(?:s|ed|ing)?)\b", re.I)),
    ("bound_lower", re.compile(r"至少|不少于|超过|大于")),
    ("bound_upper", re.compile(r"\b(?:at\s+most|no\s+more\s+than|fewer\s+than|less\s+than)\b", re.I)),
    ("bound_upper", re.compile(r"至多|不超过|少于|低于")),
    ("bound_approx", re.compile(r"\b(?:approximately|about|around|nearly|roughly)\b", re.I)),
    # Only match 近 before a number/quantifier so 近年来 / 近期 / 附近 never false-trigger!
    ("bound_approx", re.compile(r"大约|约为|约(?=\s*\d)|近(?=\s*\d|[百千万半])")),
]


def nonoverlapping_bucket_counts(text: str, patterns: list[tuple[str, re.Pattern[str]]]) -> Counter[str]:
    matches: list[tuple[int, int, int, str]] = []
    for priority, (bucket, pattern) in enumerate(patterns):
        for match in pattern.finditer(text):
            matches.append((match.start(), match.end(), priority, bucket))
    matches.sort(key=lambda item: (item[0], -(item[1] - item[0]), item[2]))
    selected: list[str] = []
    occupied_until = -1
    for start, end, _, bucket in matches:
        if start >= occupied_until:
            selected.append(bucket)
            occupied_until = end
    return Counter(selected)


def extract_epistemic_profile(text: str) -> dict[str, Counter[str]]:
    # Mask code blocks and URLs so variable names like `is_not_found` don't distort prose counts.
    spans = find_code_spans(text) + [(m.start(), m.end()) for m in URL_RE.finditer(text)]
    prose = mask_spans(text, spans)
    return {
        "epistemic_tiers": nonoverlapping_bucket_counts(prose, EPISTEMIC_TIER_PATTERNS),
        "negations": nonoverlapping_bucket_counts(prose, NEGATION_PATTERNS),
        "claim_relations": nonoverlapping_bucket_counts(prose, RELATION_PATTERNS),
        "scope_bounds": nonoverlapping_bucket_counts(prose, SCOPE_BOUND_PATTERNS),
    }


TIER_RANK = {
    "tier1_speculative": 1,
    "tier2_tentative": 2,
    "tier3_evidential": 3,
    "tier4_strong": 4,
}


def classify_epistemic_shifts(before: dict[str, Counter[str]], after: dict[str, Counter[str]]) -> list[str]:
    """Produce concise diagnostic labels describing epistemic / causal / negation shifts."""
    labels: list[str] = []
    b_tiers = before["epistemic_tiers"]
    a_tiers = after["epistemic_tiers"]
    if b_tiers != a_tiers:
        b_max = max((TIER_RANK[k] for k, v in b_tiers.items() if v > 0), default=0)
        a_max = max((TIER_RANK[k] for k, v in a_tiers.items() if v > 0), default=0)
        if b_tiers.get("tier1_speculative", 0) > a_tiers.get("tier1_speculative", 0):
            labels.append("hedge_loss")
        if a_max > b_max and b_max > 0:
            labels.append("epistemic_upgrade")
        elif a_max < b_max and a_max > 0:
            labels.append("epistemic_downgrade")
        elif a_max > 0 and b_max == 0:
            labels.append("epistemic_marker_added")
        elif b_max > 0 and a_max == 0:
            labels.append("epistemic_marker_removed")
        else:
            labels.append("epistemic_tier_change")

    if before["negations"] != after["negations"]:
        labels.append("negation_shift")

    b_rel = before["claim_relations"]
    a_rel = after["claim_relations"]
    if b_rel != a_rel:
        if a_rel.get("rel_causation", 0) > b_rel.get("rel_causation", 0) and b_rel.get("rel_association", 0) >= a_rel.get("rel_association", 0):
            labels.append("causal_upgrade")
        elif b_rel.get("rel_causation", 0) > a_rel.get("rel_causation", 0):
            labels.append("causal_downgrade")
        if (b_rel.get("dir_increase", 0) != a_rel.get("dir_increase", 0)
                or b_rel.get("dir_decrease", 0) != a_rel.get("dir_decrease", 0)):
            labels.append("direction_change")
        if not any(lbl in labels for lbl in ("causal_upgrade", "causal_downgrade", "direction_change")):
            labels.append("relation_change")

    if before["scope_bounds"] != after["scope_bounds"]:
        labels.append("scope_or_bound_wording_change")

    return labels


# ---------------------------------------------------------------------------
# Full invariant bundle
# ---------------------------------------------------------------------------

def compute_invariants(text: str, cross_lingual: bool = False) -> dict[str, Any]:
    canon_refs, surf_refs = extract_crossrefs(text)
    epistemic = extract_epistemic_profile(text)
    protected = extract_protected_blocks(text)
    return {
        "numbers": extract_numbers(text, normalize_commas=False),
        "numbers_norm": extract_numbers(text, normalize_commas=True),
        "numeric_bounds": extract_numeric_bounds(text),
        "measurements": extract_measurements(text, cross_lingual=cross_lingual),
        "sci_tokens": extract_sci_tokens(text),
        "math": nonoverlapping_math(text),
        "citations": extract_citations(text),
        "crossrefs": canon_refs,
        "crossrefs_surface": surf_refs,
        "protected_blocks": protected,
        "qualifiers": epistemic["epistemic_tiers"] + epistemic["scope_bounds"],
        "epistemic_tiers": epistemic["epistemic_tiers"],
        "negations": epistemic["negations"],
        "claim_relations": epistemic["claim_relations"],
        "scope_bounds": epistemic["scope_bounds"],
    }


def detect_language(text: str) -> str:
    """Classify text language including explicit Japanese kana detection for CJK/EN/JA edge cases."""
    zh = len(re.findall(r"[\u4e00-\u9fff]", text))
    ja_kana = len(re.findall(r"[\u3040-\u309f\u30a0-\u30ff]", text))
    en = len(re.findall(r"[A-Za-z]", text))
    if zh == 0 and ja_kana == 0 and en == 0:
        return "symbol_only"
    if ja_kana >= 2:
        if en >= 10 and zh >= 4:
            return "mixed_cjk_en_ja"
        if en >= 10:
            return "mixed_en_ja"
        return "ja"
    if zh >= 3 and en >= 12:
        return "mixed_zh_en"
    if zh >= en:
        return "zh"
    return "en"


# ---------------------------------------------------------------------------
# Pre-edit & style diagnostic patterns (shared by prepare & audit)
# ---------------------------------------------------------------------------

UK_US_PAIRS: list[tuple[str, str]] = [
    ("analyse", "analyze"), ("analysed", "analyzed"), ("analysing", "analyzing"),
    ("modelling", "modeling"), ("modelled", "modeled"),
    ("optimise", "optimize"), ("optimised", "optimized"), ("optimising", "optimizing"), ("optimisation", "optimization"),
    ("behaviour", "behavior"), ("behaviours", "behaviors"), ("behavioural", "behavioral"),
    ("colour", "color"), ("colours", "colors"),
    ("centre", "center"), ("centres", "centers"),
    ("fibre", "fiber"), ("fibres", "fibers"),
    ("catalogue", "catalog"), ("grey", "gray"),
    ("characterise", "characterize"), ("characterised", "characterized"), ("characterisation", "characterization"),
    ("normalise", "normalize"), ("normalised", "normalized"), ("normalisation", "normalization"),
    ("utilised", "utilized"), ("utilise", "utilize"), ("utilisation", "utilization"),
    ("minimise", "minimize"), ("maximise", "maximize"),
    ("labelled", "labeled"), ("labelling", "labeling"),
    ("tumour", "tumor"), ("tumours", "tumors"),
    ("haemoglobin", "hemoglobin"), ("oestrogen", "estrogen"),
    ("favour", "favor"), ("favoured", "favored"), ("favourable", "favorable"),
    ("neighbour", "neighbor"), ("neighbouring", "neighboring"),
]

DIAGNOSTIC_RULES: list[tuple[str, str, re.Pattern[str], str]] = [
    # Contractions & colloquialisms
    ("register_contraction", "style", re.compile(r"\b(?:don't|doesn't|didn't|can't|won't|wouldn't|shouldn't|isn't|aren't|wasn't|weren't|it's|that's|there's|we're|they're|we've|haven't|hasn't)\b", re.I), "Contraction in formal academic prose"),
    ("register_colloquial", "style", re.compile(r"\b(?:a\s+lot\s+of|lots\s+of|very\s+big|pretty\s+much|kind\s+of|sort\s+of|get\s+better|a\s+bunch\s+of|really\s+good|super\s+\w+|tons\s+of|huge\s+amount)\b", re.I), "Colloquial wording in academic text"),
    ("register_colloquial_zh", "style", re.compile(r"非常大|非常好|特别好|很不错|搞清楚|弄明白|大大地|差不多"), "口语化表达，建议替换为规范学术用语"),
    # Promotional / hype / absolute words
    ("register_hype_en", "style", re.compile(r"\b(?:revolutionary|groundbreaking|unprecedented|world-first|perfect(?:ly)?|amazing(?:ly)?|tremendous(?:ly)?|marvelous|incredible|undeniably|flawless)\b", re.I), "Promotional/absolute wording; verify if supported or tone down"),
    ("register_hype_zh", "style", re.compile(r"突破性|颠覆性|前所未有|完美|首创|世界领先|极大程度|绝对|必将彻底解决"), "宣传化或绝对化表述，核对是否需降调"),
    # Chinglish & wordy academic clichés
    ("chinglish_en", "concision", re.compile(r"\b(?:with\s+the\s+(?:rapid\s+)?development\s+of|more\s+and\s+more|as\s+we\s+all\s+know|it\s+is\s+well\s+known\s+that|play(?:s|ed)?\s+an?\s+(?:important|key|vital)\s+role\s+in|according\s+to\s+the\s+above|make\s+a\s+great\s+contribution|has\s+a\s+great\s+influence\s+on|it\s+can\s+be\s+seen\s+from|make\s+an\s+analysis\s+of|conduct\s+an\s+investigation\s+into)\b", re.I), "Chinglish or wordy boilerplate pattern"),
    ("boilerplate_zh", "concision", re.compile(r"进行了.{1,10}的研究|实现了对?.{1,10}的提升|取得了良好的?效果|众所周知|显而易见|随着.{1,12}的快速发展"), "冗余或套话结构，可在保义前提下精简"),
    # High-confidence English grammar traps
    ("grammar_sva", "grammar", re.compile(r"\b(?:results|findings|data|analyses|studies|experiments)\s+(?:suggests|indicates|shows|demonstrates|confirms|reveals|was)\b", re.I), "Likely plural subject with singular verb"),
    ("grammar_det_num", "grammar", re.compile(r"\b(?:this\s+(?:results|findings|studies|methods|experiments)|these\s+(?:result|study|method|analysis|experiment)|each\s+(?:samples|patients|models))\b", re.I), "Likely determiner-noun number mismatch"),
    ("grammar_modal_inf", "grammar", re.compile(r"\b(?:may|might|could|should|would|can|will|must)\s+(?:indicates|suggests|shows|reduces|increases|causes|improves|demonstrates|confirms)\b", re.I), "Modal verb followed by inflected -s verb"),
    ("grammar_collocation", "collocation", re.compile(r"\b(?:discuss\s+about|emphasize\s+on|comprise\s+of|despite\s+of|more\s+(?:better|higher|lower|greater|less)|the\s+reason\s+is\s+because|return\s+back)\b", re.I), "Common English collocation/redundancy error"),
    ("grammar_duplicate_word", "spelling", re.compile(r"\b(the|a|an|in|of|to|for|and|or|is|are|was|were|that|with)\s+\1\b", re.I), "Duplicate consecutive word"),
    # Source gap / placeholder radar
    ("source_placeholder", "uncertainty", re.compile(r"(?:\b(?:TBD|TODO|FIXME|XXX)\b|\[\?\]|待补充|待确认|待核实|【\s*】)"), "Unfilled placeholder in source draft; mark as material_missing/needs_human_review"),
]


def scan_unit_diagnostics(text: str) -> list[dict[str, Any]]:
    """Run deterministic pre-edit diagnostic radar on a single text unit."""
    spans = find_code_spans(text) + [(s, e) for s, e, _ in find_math_spans(text)]
    prose = mask_spans(text, spans)
    findings: list[dict[str, Any]] = []
    for code, category, pattern, message in DIAGNOSTIC_RULES:
        for match in pattern.finditer(prose):
            findings.append({
                "code": code,
                "category": category,
                "match": match.group(0),
                "message": message,
            })
    # Check mixed halfwidth punctuation inside predominantly Chinese sentences
    if detect_language(prose) == "zh":
        for match in re.finditer(r"[\u4e00-\u9fff][,;!?][\u4e00-\u9fff]", prose):
            findings.append({
                "code": "punctuation_zh_halfwidth",
                "category": "punctuation",
                "match": match.group(0),
                "message": "Halfwidth ASCII punctuation between Chinese characters",
            })
    return findings


def scan_abbreviation_lifecycle(units: list[dict[str, Any]]) -> dict[str, Any]:
    """Track all uppercase acronyms across units to detect undefined/redefined/late-defined abbreviations."""
    ignored = {
        "USA", "DNA", "RNA", "PCR", "MRI", "ATP", "ADP", "GDP", "USD", "EUR", "CNY", "RMB",
        "PDF", "XML", "CSV", "UTF", "URL", "DOI", "API", "CLI", "CPU", "GPU", "RAM", "LED",
        "PH", "SD", "SE", "CI", "OR", "HR", "RR", "IQ", "ID", "VS", "ET", "AL", "EQ", "NO",
        "FIG", "TAB", "SEC", "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII",
        "AM", "PM", "AD", "BC", "UK", "US", "EU", "UN", "WHO", "FDA", "NIH", "NSF", "NSFC",
        "TBD", "TODO", "FIXME", "XXX", "MAX", "MIN", "AVG", "STD", "LOG", "EXP", "SIN", "COS",
        "CO2", "H2O", "NO2", "SO2", "NH3", "CH4", "PM10",
    }
    abbr_re = re.compile(r"(?<![A-Za-z0-9_])([A-Z][A-Z0-9-]{1,7})(?![A-Za-z0-9_]|\.\d)")
    # Matches "Full Form (ABBR)" or "中文（Full Form, ABBR）" or "中文（ABBR）"
    def_re = re.compile(
        r"(?P<before>[^\n()（）.;。；!?！？]{2,90}?)\s*(?:\(\s*(?P<inner1>[^()]{2,80})\s*\)|（\s*(?P<inner2>[^（）]{2,80})\s*）)"
    )

    occurrences: dict[str, list[str]] = {}
    definitions: dict[str, list[dict[str, str]]] = {}

    for unit in units:
        if unit.get("protected"):
            continue
        uid = unit["id"]
        txt = unit["source"]
        spans = find_code_spans(txt) + [(s, e) for s, e, _ in find_math_spans(txt)]
        prose = mask_spans(txt, spans)

        for m in abbr_re.finditer(prose):
            abbr = m.group(1)
            if abbr in ignored or abbr.isdigit() or not re.search(r"[A-Z]{2}", abbr):
                continue
            occurrences.setdefault(abbr, []).append(uid)

        for m in def_re.finditer(prose):
            inner = (m.group("inner1") or m.group("inner2") or "").strip()
            # Case A: (ABBR)
            if re.fullmatch(r"[A-Z][A-Z0-9-]{1,7}", inner) and inner not in ignored:
                expansion = m.group("before").strip().split(",")[-1].strip()
                definitions.setdefault(inner, []).append({"unit_id": uid, "expansion": expansion})
            else:
                # Case B: (English Full Form, ABBR) or （英文全称，ABBR）
                parts = re.split(r"[,，]\s*", inner)
                if len(parts) == 2 and re.fullmatch(r"[A-Z][A-Z0-9-]{1,7}", parts[1].strip()):
                    abbr = parts[1].strip()
                    if abbr not in ignored:
                        definitions.setdefault(abbr, []).append({
                            "unit_id": uid,
                            "expansion": f"{m.group('before').strip()} / {parts[0].strip()}",
                        })

    unit_order = {u["id"]: idx for idx, u in enumerate(units)}
    report: dict[str, Any] = {}
    issues: list[dict[str, Any]] = []
    for abbr, uids in sorted(occurrences.items()):
        defs = definitions.get(abbr, [])
        first_use = uids[0]
        count = len(uids)
        status = "ok"
        if not defs:
            status = "undefined"
            if count >= 1:
                issues.append({"abbreviation": abbr, "issue": "undefined", "first_unit": first_use, "count": count})
        else:
            first_def = defs[0]["unit_id"]
            if unit_order.get(first_use, 0) < unit_order.get(first_def, 0):
                status = "used_before_defined"
                issues.append({"abbreviation": abbr, "issue": "used_before_defined", "first_use": first_use, "first_defined": first_def})
            if len(defs) > 1:
                unique_exp = {d["expansion"].lower() for d in defs}
                if len(unique_exp) > 1:
                    status = "conflicting_expansions"
                    issues.append({"abbreviation": abbr, "issue": "conflicting_expansions", "definitions": defs})
                else:
                    status = "redefined"
                    issues.append({"abbreviation": abbr, "issue": "redefined", "units": [d["unit_id"] for d in defs]})
            elif count == 1:
                status = "defined_never_reused"
                issues.append({"abbreviation": abbr, "issue": "defined_never_reused", "unit": first_def})
        report[abbr] = {
            "count": count,
            "first_unit": first_use,
            "definitions": defs,
            "status": status,
        }
    return {"abbreviations": report, "issues": issues}


def scan_manuscript_consistency(units: list[dict[str, Any]]) -> dict[str, Any]:
    """Detect cross-chapter UK/US spelling mix, hyphenation drift, crossref style mix, and unit spacing mix."""
    full_prose = "\n".join(u["source"] for u in units if not u.get("protected"))
    spans = find_code_spans(full_prose) + [(s, e) for s, e, _ in find_math_spans(full_prose)]
    prose = mask_spans(full_prose, spans)

    # 1. UK vs US spelling mix
    uk_hits: list[str] = []
    us_hits: list[str] = []
    for uk, us in UK_US_PAIRS:
        if re.search(r"\b" + re.escape(uk) + r"\b", prose, re.I):
            uk_hits.append(uk)
        if re.search(r"\b" + re.escape(us) + r"\b", prose, re.I):
            us_hits.append(us)
    spelling_mix = bool(uk_hits and us_hits)

    # 2. Hyphenation drift: find hyphenated compounds like "machine-learning" whose unhyphenated form also occurs
    hyphen_drift: list[dict[str, Any]] = []
    hyphen_words = sorted(set(re.findall(r"\b[a-z]{3,}-[a-z]{3,}\b", prose.lower())))
    for hw in hyphen_words:
        spaced = hw.replace("-", " ")
        if re.search(r"\b" + re.escape(spaced) + r"\b", prose, re.I):
            hyphen_drift.append({"hyphenated": hw, "spaced": spaced})

    # 3. Cross-reference style mix (e.g., "Fig. 1" vs "Figure 2")
    _, surf_refs = extract_crossrefs(prose)
    fig_short = [s for s in surf_refs if re.match(r"^text:Fig\.?\s", s, re.I)]
    fig_long = [s for s in surf_refs if re.match(r"^text:Figures?\s", s, re.I)]
    eq_short = [s for s in surf_refs if re.match(r"^text:Eq\.?\s", s, re.I)]
    eq_long = [s for s in surf_refs if re.match(r"^text:Equations?\s", s, re.I)]
    crossref_style_mix = []
    if fig_short and fig_long:
        crossref_style_mix.append({"kind": "figure", "short_examples": fig_short[:3], "long_examples": fig_long[:3]})
    if eq_short and eq_long:
        crossref_style_mix.append({"kind": "equation", "short_examples": eq_short[:3], "long_examples": eq_long[:3]})

    # 4. Number-unit spacing mix (e.g., "5mg" vs "5 mg", excluding % and °)
    spaced_u = re.findall(r"\b\d+(?:\.\d+)?\s+(?:mg|kg|g|mL|L|mm|cm|nm|μm|ms|min|Hz|kHz|MHz|kPa|MPa|mV|mA|K)\b", prose)
    tight_u = re.findall(r"\b\d+(?:\.\d+)?(?:mg|kg|g|mL|L|mm|cm|nm|μm|ms|min|Hz|kHz|MHz|kPa|MPa|mV|mA|K)\b", prose)
    unit_spacing_mix = bool(spaced_u and tight_u)

    # 5. Sample-size consistency radar (informational: multiple distinct n= values across document)
    sample_sizes = sorted(set(re.findall(r"\bn\s*=\s*(\d+)\b", prose, re.I)))

    # 6. Numeric citation vs numbered reference list range check
    non_ref_prose = "\n".join(u["source"] for u in units if u.get("unit_type") != "reference_entry" and not u.get("protected"))
    cites = extract_citations(non_ref_prose)
    cited_nums: set[int] = set()
    for c in cites:
        if c.startswith("numeric:"):
            for n in re.findall(r"\d+", c):
                cited_nums.add(int(n))
    all_text = "\n".join(u["source"] for u in units)
    ref_list_nums = [int(m.group(1)) for m in re.finditer(r"(?:^|\n)\s*\[(\d+)\]\s+\S", all_text)]
    dangling_citations = []
    if ref_list_nums and cited_nums:
        max_ref = max(ref_list_nums)
        dangling_citations = sorted(n for n in cited_nums if n > max_ref)

    return {
        "uk_us_spelling_mix": {"detected": spelling_mix, "uk_terms": uk_hits, "us_terms": us_hits},
        "hyphenation_drift": hyphen_drift,
        "crossref_style_mix": crossref_style_mix,
        "unit_spacing_mix": {
            "detected": unit_spacing_mix,
            "spaced_samples": spaced_u[:5],
            "tight_samples": tight_u[:5],
        },
        "sample_sizes_observed": sample_sizes,
        "dangling_numeric_citations": dangling_citations,
        "abbreviations": scan_abbreviation_lifecycle(units),
    }


def term_present(text: str, term: str, case_sensitive: bool | None = None, allow_plural: bool = True) -> bool:
    """Case- and plural-aware term matching: lowercase ASCII terms accept sentence-initial caps & regular English plurals."""
    if not term:
        return False
    is_ascii_edged = bool(re.match(r"^[A-Za-z0-9]", term) or re.search(r"[A-Za-z0-9]$", term))
    if not is_ascii_edged:
        return term in text

    if case_sensitive is None:
        # Terms containing any uppercase character (acronyms, proper nouns, chemical symbols) stay case-sensitive.
        case_sensitive = any(ch.isupper() for ch in term)

    variants = [term]
    if not case_sensitive:
        first_upper = term[0].upper() + term[1:]
        if first_upper != term:
            variants.append(first_upper)

    # Regular English plural inflection for lowercase-ending multi-letter terms (e.g. model -> models, study -> studies)
    plural_suffix = ""
    if allow_plural and len(term) >= 3 and term[-1].islower():
        if term.endswith("y") and len(term) >= 4 and term[-2] not in "aeiou":
            expanded = []
            for v in variants:
                expanded.append(re.escape(v))
                expanded.append(re.escape(v[:-1] + "ies"))
            body = "(?:" + "|".join(expanded) + ")"
        else:
            body = "(?:" + "|".join(re.escape(v) for v in variants) + ")"
            plural_suffix = "(?:es|s)?"
    else:
        body = "(?:" + "|".join(re.escape(v) for v in variants) + ")"

    pattern = re.compile(r"(?<![A-Za-z0-9])" + body + plural_suffix + r"(?![A-Za-z0-9])")
    return bool(pattern.search(text))
