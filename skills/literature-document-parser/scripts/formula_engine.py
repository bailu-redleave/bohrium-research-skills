#!/usr/bin/env python3
"""Span-geometry sub/superscript reconstruction, symbol/math audit, and display formula extraction."""

from __future__ import annotations

import re
import statistics
from typing import Any, Sequence

from pdf_utils import (
    bbox_round,
    bbox_union,
    box_center,
    box_containment,
    join_positioned_words,
    nonempty_count,
)

# Standard mathematical & Greek Unicode symbols
MATH_OPERATORS = set("=±×÷∑∏∫∬∮∂∇√∞≈≠≤≥≡≅∝→←↔⇒⇔∈∉⊂⊃⊆⊇∪∩∧∨∀∃¬⊕⊗⊥∥∠°′″·∗∘−")
GREEK_LOWER = set("αβγδεζηθικλμνξοπρςστυφχψωϵϑϕϖϱ")
GREEK_UPPER = set("ΓΔΘΛΞΠΣΥΦΨΩ")
MATH_CHARS = MATH_OPERATORS | GREEK_LOWER | GREEK_UPPER

# Adobe Symbol font single-byte ASCII -> Unicode mapping (standard PostScript Symbol encoding)
ADOBE_SYMBOL_MAP = {
    "A": "Α", "B": "Β", "C": "Χ", "D": "Δ", "E": "Ε", "F": "Φ", "G": "Γ", "H": "Η",
    "I": "Ι", "J": "ϑ", "K": "Κ", "L": "Λ", "M": "Μ", "N": "Ν", "O": "Ο", "P": "Π",
    "Q": "Θ", "R": "Ρ", "S": "Σ", "T": "Τ", "U": "Υ", "V": "ς", "W": "Ω", "X": "Ξ",
    "Y": "Ψ", "Z": "Ζ",
    "a": "α", "b": "β", "c": "χ", "d": "δ", "e": "ε", "f": "φ", "g": "γ", "h": "η",
    "i": "ι", "j": "ϕ", "k": "κ", "l": "λ", "m": "μ", "n": "ν", "o": "ο", "p": "π",
    "q": "θ", "r": "ρ", "s": "σ", "t": "τ", "u": "υ", "v": "ϖ", "w": "ω", "x": "ξ",
    "y": "ψ", "z": "ζ",
    "\xb1": "±", "\xb4": "×", "\xb8": "÷", "\xa3": "≤", "\xb3": "≥", "\xb9": "≠",
    "\xbb": "≈", "\xba": "≡", "\xb5": "∝", "\xa5": "∞", "\xb6": "∂", "\xd1": "∇",
    "\xe5": "∑", "\xd5": "∏", "\xf2": "∫", "\xd6": "√", "\xae": "→", "\xac": "←",
    "\xab": "↔", "\xde": "⇒", "\xdb": "⇔", "\xce": "∈", "\xcf": "∉", "\xcc": "⊂",
    "\xc9": "⊃", "\xcd": "⊆", "\xca": "⊇", "\xc8": "∪", "\xc7": "∩", "\xb0": "°",
    "\xa2": "′", "\xb2": "″", "\xd7": "·", "-": "−", "*": "∗", "~": "∼",
}

UNICODE_TO_LATEX = {
    "α": r"\alpha", "β": r"\beta", "γ": r"\gamma", "δ": r"\delta", "ε": r"\varepsilon",
    "ϵ": r"\epsilon", "ζ": r"\zeta", "η": r"\eta", "θ": r"\theta", "ϑ": r"\vartheta",
    "ι": r"\iota", "κ": r"\kappa", "λ": r"\lambda", "μ": r"\mu", "ν": r"\nu",
    "ξ": r"\xi", "π": r"\pi", "ϖ": r"\varpi", "ρ": r"\rho", "ϱ": r"\varrho",
    "σ": r"\sigma", "ς": r"\varsigma", "τ": r"\tau", "υ": r"\upsilon", "φ": r"\varphi",
    "ϕ": r"\phi", "χ": r"\chi", "ψ": r"\psi", "ω": r"\omega",
    "Γ": r"\Gamma", "Δ": r"\Delta", "Θ": r"\Theta", "Λ": r"\Lambda", "Ξ": r"\Xi",
    "Π": r"\Pi", "Σ": r"\Sigma", "Υ": r"\Upsilon", "Φ": r"\Phi", "Ψ": r"\Psi", "Ω": r"\Omega",
    "±": r"\pm", "×": r"\times", "÷": r"\div", "∑": r"\sum", "∏": r"\prod",
    "∫": r"\int", "∬": r"\iint", "∮": r"\oint", "∂": r"\partial", "∇": r"\nabla",
    "√": r"\sqrt", "∞": r"\infty", "≈": r"\approx", "≠": r"\neq", "≤": r"\leq",
    "≥": r"\geq", "≡": r"\equiv", "≅": r"\cong", "∝": r"\propto", "→": r"\to",
    "←": r"\leftarrow", "↔": r"\leftrightarrow", "⇒": r"\Rightarrow", "⇔": r"\Leftrightarrow",
    "∈": r"\in", "∉": r"\notin", "⊂": r"\subset", "⊃": r"\supset", "⊆": r"\subseteq",
    "⊇": r"\supseteq", "∪": r"\cup", "∩": r"\cap", "∧": r"\wedge", "∨": r"\vee",
    "∀": r"\forall", "∃": r"\exists", "¬": r"\neg", "⊕": r"\oplus", "⊗": r"\otimes",
    "⊥": r"\perp", "∥": r"\parallel", "·": r"\cdot", "∗": r"*", "∘": r"\circ",
    "−": "-", "°": r"^\circ", "′": "'", "″": "''",
}

LEGACY_SYMBOL_FONT_RE = re.compile(r"(?:^|[+_-])symbol(?:mt|regular|std)?$", re.I)
LEGACY_MATH_FONT_RE = re.compile(r"(?:cmmi|cmsy|cmex|msam|msbm|mt-?extra|mathpi|euclid\s*math|wasy|stmary)", re.I)
STANDALONE_EQ_NUM_RE = re.compile(r"^\s*\(\s*((?:[A-Z]\.?)?\d+(?:[.-]\d+)*[a-z]?)\s*\)\s*$")
TRAILING_EQ_NUM_RE = re.compile(r"\(\s*((?:[A-Z]\.?)?\d+(?:[.-]\d+)*[a-z]?)\s*\)\s*$")
CID_RE = re.compile(r"\(cid:\d+\)")
PROSE_WORD_RE = re.compile(r"[A-Za-z]{3,}")

UNICODE_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ", "0123456789+-=()ni")
UNICODE_SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₕₖₗₘₙₚₛₜ", "0123456789+-=()aeoxhklmnpst")


def _is_year_token(num_str: str) -> bool:
    if num_str.isdigit() and len(num_str) == 4:
        val = int(num_str)
        return 1850 <= val <= 2099
    return False


def _has_pua_chars(text: str) -> bool:
    return any("\ue000" <= ch <= "\uf8ff" for ch in text)


def _decode_symbol_font(text: str) -> str:
    return "".join(ADOBE_SYMBOL_MAP.get(ch, ch) for ch in text)


def _normalize_math_alphanumeric(text: str) -> str:
    """Fold Unicode Mathematical Alphanumeric Symbols (U+1D400..1D7FF) to ASCII/Greek for LaTeX candidates."""
    out: list[str] = []
    for ch in text:
        cp = ord(ch)
        if 0x1D400 <= cp <= 0x1D7FF:
            import unicodedata
            out.append(unicodedata.normalize("NFKC", ch))
        else:
            out.append(ch)
    return "".join(out)


def merge_colinear_script_lines(raw_lines: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge micro-lines split by PyMuPDF due to superscript/subscript baseline shifts.

    Two lines in the same block are merged only when they share a horizontal band
    AND are horizontally non-overlapping (so stacked fractions are never flattened).
    """
    if len(raw_lines) <= 1:
        return list(raw_lines)

    # Sort primarily by y-center then x0 to cluster reliably
    indexed = list(raw_lines)
    merged: list[dict[str, Any]] = []

    def can_merge(a: dict[str, Any], b: dict[str, Any]) -> bool:
        # Must both be roughly horizontal
        for item in (a, b):
            d = item.get("dir")
            if d and abs(float(d[0])) < 0.8:
                return False
        ax0, ay0, ax1, ay1 = [float(v) for v in a["bbox"]]
        bx0, by0, bx1, by1 = [float(v) for v in b["bbox"]]
        ah = max(1.0, ay1 - ay0)
        bh = max(1.0, by1 - by0)
        aw = max(1.0, ax1 - ax0)
        bw = max(1.0, bx1 - bx0)

        # Horizontal overlap guard: stacked lines (like fraction num/den or multi-line prose)
        # overlap heavily in x and must NOT be merged.
        x_ov = min(ax1, bx1) - max(ax0, bx0)
        if x_ov > min(aw, bw) * 0.30 and x_ov > 3.0:
            return False

        # Horizontal proximity guard: never merge separate columns across a wide gutter!
        x_gap = max(0.0, max(bx0 - ax1, ax0 - bx1))
        if x_gap > max(16.0, 1.9 * max(ah, bh)):
            return False

        y_ov = min(ay1, by1) - max(ay0, by0)
        acy = (ay0 + ay1) / 2.0
        bcy = (by0 + by1) / 2.0
        dy = abs(acy - bcy)
        h_min = min(ah, bh)
        h_max = max(ah, bh)

        # Require at least one line to be a smaller script or short micro-segment
        a_short = len(str(a.get("text", "")).strip()) <= 16
        b_short = len(str(b.get("text", "")).strip()) <= 16
        if not (h_min <= 0.88 * h_max or a_short or b_short):
            return False

        # Direct strong vertical overlap
        if y_ov >= 0.35 * h_min:
            return True
        # Superscript/subscript line shifted vertically relative to taller main line
        if h_min <= 0.85 * h_max and dy <= 0.62 * h_max and y_ov >= -0.20 * h_min:
            return True
        return False

    def _join_native_spans(spans_seq: Sequence[dict[str, Any]]) -> str:
        """Join PyMuPDF spans verbatim without splitting words at style/kerning transitions."""
        out = ""
        prev_sp: dict[str, Any] | None = None
        for sp in spans_seq:
            t = str(sp.get("text", ""))
            if not t:
                continue
            if prev_sp is not None and not out.endswith((" ", "\t")) and not t.startswith((" ", "\t")):
                gap = float(sp["bbox"][0]) - float(prev_sp["bbox"][2])
                h = max(4.0, min(float(prev_sp["bbox"][3]) - float(prev_sp["bbox"][1]), float(sp["bbox"][3]) - float(sp["bbox"][1])))
                # Only insert space when clearly separated (e.g. merged micro-lines), never at 0.6pt kerning gaps!
                if gap > 0.28 * h and not t.startswith((",", ".", ";", ":", "!", "?", ")", "]", "}", "%")) and not out.endswith(("(", "[", "{", "/")):
                    out += " "
            out += t
            prev_sp = sp
        return out

    for line in indexed:
        placed = False
        for target in merged:
            if can_merge(target, line):
                combined_spans = sorted(
                    list(target.get("spans", [])) + list(line.get("spans", [])),
                    key=lambda s: (float(s["bbox"][0]), float(s["bbox"][1])),
                )
                target["spans"] = combined_spans
                target["bbox"] = bbox_union([target["bbox"], line["bbox"]])
                target["text"] = _join_native_spans(combined_spans)
                placed = True
                break
        if not placed:
            merged.append(dict(line))

    merged.sort(key=lambda ln: (float(ln["bbox"][1]), float(ln["bbox"][0])))
    return merged


def format_line_rich_text(line: dict[str, Any]) -> dict[str, Any]:
    """Compute baseline-aware rich_text (preserving ^{sup} / _{sub}) and glyph risk audit.

    Never modifies line["text"] (verbatim raw string).
    """
    spans = line.get("spans") or []
    raw_text = str(line.get("text", ""))
    if not spans:
        risk = "replacement_glyph" if ("\ufffd" in raw_text or "\x00" in raw_text or CID_RE.search(raw_text) or _has_pua_chars(raw_text)) else "clean"
        return {
            "rich_text": raw_text,
            "has_scripts": False,
            "glyph_risk": risk,
            "risk_reasons": [risk] if risk != "clean" else [],
            "math_font_spans": 0,
        }

    # Check if font metrics exist (PyMuPDF has sizes/origins; Poppler does not)
    sized_spans = [
        (float(s["size"]), s)
        for s in spans
        if s.get("size") is not None and nonempty_count(str(s.get("text", ""))) > 0
    ]

    risk_reasons: list[str] = []
    math_font_spans = 0
    symbol_decoded = False

    if not sized_spans:
        # Poppler or OCR backend: no per-span font sizes, check glyph risks only
        if "\ufffd" in raw_text or "\x00" in raw_text or CID_RE.search(raw_text) or _has_pua_chars(raw_text):
            risk_reasons.append("replacement_or_pua_glyph")
        return {
            "rich_text": raw_text,
            "has_scripts": False,
            "glyph_risk": "replacement_glyph" if risk_reasons else "clean",
            "risk_reasons": risk_reasons,
            "math_font_spans": 0,
        }

    # Determine dominant body font size in the line (use 75th percentile of char-weighted sizes
    # so short base + long subscript like E_{total} still picks E's size as base_size).
    weighted_sizes: list[float] = []
    for sz, s in sized_spans:
        count = min(nonempty_count(str(s.get("text", ""))), 30)
        # Discount spans explicitly flagged as superscript
        weight = max(1, count // 3) if s.get("superscript_flag") else count
        weighted_sizes.extend([sz] * weight)
    weighted_sizes.sort()
    base_size = weighted_sizes[int(len(weighted_sizes) * 0.72)] if weighted_sizes else sized_spans[0][0]

    # Determine baseline y, center y, and bottom y from spans near base_size
    base_ys: list[float] = []
    base_cys: list[float] = []
    base_bots: list[float] = []
    for sz, s in sized_spans:
        if sz >= base_size * 0.90 and not s.get("superscript_flag"):
            origin = s.get("origin")
            y_val = float(origin[1]) if origin and len(origin) == 2 else float(s["bbox"][3])
            cy_val = (float(s["bbox"][1]) + float(s["bbox"][3])) / 2.0
            bot_val = float(s["bbox"][3])
            count = min(nonempty_count(str(s.get("text", ""))), 30)
            base_ys.extend([y_val] * count)
            base_cys.extend([cy_val] * count)
            base_bots.extend([bot_val] * count)
    if not base_ys:
        for _, s in sized_spans:
            origin = s.get("origin")
            base_ys.append(float(origin[1]) if origin and len(origin) == 2 else float(s["bbox"][3]))
            base_cys.append((float(s["bbox"][1]) + float(s["bbox"][3])) / 2.0)
            base_bots.append(float(s["bbox"][3]))
    base_y = statistics.median(base_ys)
    base_cy = statistics.median(base_cys)
    base_bot = statistics.median(base_bots)

    # Classify each span and render rich_text
    tokens: list[tuple[str, str, list[float], float]] = []  # (role, text, bbox, size)
    for s in spans:
        txt = str(s.get("text", ""))
        if not txt:
            continue
        font = str(s.get("font") or "")
        # Audit glyph risk
        if "\ufffd" in txt or "\x00" in txt or CID_RE.search(txt) or _has_pua_chars(txt):
            if "replacement_or_pua_glyph" not in risk_reasons:
                risk_reasons.append("replacement_or_pua_glyph")
        if LEGACY_SYMBOL_FONT_RE.search(font):
            txt = _decode_symbol_font(txt)
            symbol_decoded = True
            math_font_spans += 1
        elif LEGACY_MATH_FONT_RE.search(font):
            math_font_spans += 1
            if "legacy_math_font" not in risk_reasons:
                risk_reasons.append("legacy_math_font")

        if not txt.strip():
            tokens.append(("space", txt, s["bbox"], float(s.get("size") or base_size)))
            continue

        sz = float(s["size"]) if s.get("size") is not None else base_size
        size_ratio = sz / base_size if base_size > 0 else 1.0
        origin = s.get("origin")
        y_val = float(origin[1]) if origin and len(origin) == 2 else float(s["bbox"][3])
        dy = y_val - base_y  # top-left coords: negative = UP (superscript), positive = DOWN (subscript)
        span_cy = (float(s["bbox"][1]) + float(s["bbox"][3])) / 2.0
        span_bot = float(s["bbox"][3])
        d_cy = span_cy - base_cy
        d_bot = span_bot - base_bot
        # PyMuPDF sometimes attaches a synthetic leading space whose origin equals the previous span's baseline
        origin_unreliable = (origin is None) or txt[:1].isspace()

        role = "normal"
        stripped_len = len(txt.strip())
        if s.get("superscript_flag") and ((not origin_unreliable and dy <= -0.04 * base_size) or (origin_unreliable and d_cy <= -0.08 * base_size)) and stripped_len <= 24:
            role = "sup"
        elif size_ratio <= 0.85 and stripped_len <= 24:
            if not origin_unreliable:
                # Trust exact baseline origin so same-baseline small caps (dy == 0) NEVER become subscripts!
                if dy <= -0.14 * base_size:
                    role = "sup"
                elif dy >= 0.11 * base_size:
                    role = "sub"
            else:
                if d_cy <= -0.14 * base_size:
                    role = "sup"
                elif d_cy >= 0.12 * base_size or d_bot >= 0.14 * base_size:
                    role = "sub"
        elif not origin_unreliable and dy <= -0.32 * base_size and stripped_len <= 12:
            role = "sup"
        elif not origin_unreliable and dy >= 0.28 * base_size and stripped_len <= 12:
            role = "sub"

        tokens.append((role, txt, s["bbox"], sz))

    # Build rich_text grouping consecutive sup/sub runs cleanly
    parts: list[str] = []
    has_scripts = False
    i = 0
    prev_nonspace_box: list[float] | None = None
    prev_box: list[float] | None = None
    prev_role = "none"
    while i < len(tokens):
        role, txt, box, sz = tokens[i]
        if role == "space":
            if parts and not parts[-1].endswith(" "):
                parts.append(" ")
            prev_box = box
            prev_role = "space"
            i += 1
            continue

        if role in ("sup", "sub"):
            has_scripts = True
            run_texts = [txt.strip()]
            run_box = list(box)
            j = i + 1
            while j < len(tokens) and tokens[j][0] == role:
                gap = float(tokens[j][2][0]) - float(run_box[2])
                if gap > 0.12 * max(1.0, sz):
                    run_texts.append(" " + tokens[j][1].strip())
                else:
                    run_texts.append(tokens[j][1].strip())
                run_box = bbox_union([run_box, tokens[j][2]])
                j += 1
            script_body = "".join(run_texts).strip()
            marker = "^" if role == "sup" else "_"
            # Attach directly to base token (pop PyMuPDF synthetic space) unless truly separated horizontally
            gap_from_base = (float(box[0]) - float(prev_nonspace_box[2])) if prev_nonspace_box is not None else 0.0
            if gap_from_base <= 0.65 * base_size:
                while parts and parts[-1] == " ":
                    parts.pop()
                if parts and parts[-1].endswith(" ") and not parts[-1].strip() == "":
                    parts[-1] = parts[-1].rstrip(" ")
            elif parts and not parts[-1].endswith(" "):
                parts.append(" ")
            parts.append(f"{marker}{{{script_body}}}")
            prev_box = run_box
            prev_nonspace_box = run_box
            prev_role = role
            i = j
            continue

        # Normal token: preserve native span adjacency (never split bold/italic/ligature words at 0.8pt kerning gaps!)
        clean_txt = txt.lstrip(" ") if (prev_role in ("sup", "sub") and txt.startswith(" ") and txt.lstrip(" ").startswith((",", ".", ";", ":", ")", "]", "}"))) else txt
        if prev_box is not None and prev_role != "space":
            gap = float(box[0]) - float(prev_box[2])
            leading_punct = clean_txt.startswith((",", ".", ";", ":", "!", "?", ")", "]", "}", "%"))
            space_threshold = 0.14 * base_size if prev_role in ("sup", "sub") else 0.30 * base_size
            if (
                gap > space_threshold
                and not leading_punct
                and parts
                and not parts[-1].endswith((" ", "(", "[", "{", "/"))
                and not clean_txt.startswith(" ")
            ):
                parts.append(" ")
        if prev_role == "space" and clean_txt.startswith((",", ".", ";", ":", ")", "]", "}")):
            while parts and parts[-1] == " ":
                parts.pop()
        parts.append(clean_txt)
        prev_box = box
        prev_nonspace_box = box
        prev_role = "normal"
        i += 1

    # If no scripts were detected and no legacy Symbol font was decoded, keep exact verbatim raw_text
    # so normal prose lines are NEVER altered by spacing heuristics.
    rich_text = "".join(parts).strip() if (has_scripts or symbol_decoded) else raw_text
    if "replacement_or_pua_glyph" in risk_reasons:
        glyph_risk = "replacement_glyph"
    elif "legacy_math_font" in risk_reasons:
        glyph_risk = "math_font_check"
    elif symbol_decoded:
        glyph_risk = "symbol_font_decoded"
    else:
        glyph_risk = "clean"

    return {
        "rich_text": rich_text,
        "has_scripts": has_scripts,
        "glyph_risk": glyph_risk,
        "risk_reasons": risk_reasons,
        "math_font_spans": math_font_spans,
    }


def enrich_lines_with_rich_text(pages: Sequence[dict[str, Any]]) -> None:
    """Attach rich_text, has_scripts, and glyph_risk to every line in every text block."""
    for page in pages:
        for block in page.get("blocks", []):
            if block.get("type") != "text":
                continue
            rich_lines: list[str] = []
            block_has_scripts = False
            block_risk = "clean"
            for line in block.get("lines", []):
                info = format_line_rich_text(line)
                line["rich_text"] = info["rich_text"]
                line["has_scripts"] = info["has_scripts"]
                line["glyph_risk"] = info["glyph_risk"]
                line["math_font_spans"] = info["math_font_spans"]
                if info["risk_reasons"]:
                    line["glyph_risk_reasons"] = info["risk_reasons"]
                rich_lines.append(info["rich_text"])
                if info["has_scripts"]:
                    block_has_scripts = True
                if info["glyph_risk"] == "replacement_glyph":
                    block_risk = "replacement_glyph"
                elif info["glyph_risk"] == "math_font_check" and block_risk != "replacement_glyph":
                    block_risk = "math_font_check"
                elif info["glyph_risk"] == "symbol_font_decoded" and block_risk == "clean":
                    block_risk = "symbol_font_decoded"
            block["rich_text"] = "\n".join(rich_lines)
            block["has_scripts"] = block_has_scripts
            block["glyph_risk"] = block_risk


def to_latex_candidate(rich_text: str) -> str:
    """Convert rich_text (already containing ^{...} / _{...}) into a clean LaTeX candidate."""
    text = _normalize_math_alphanumeric(rich_text.strip())
    out: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch in UNICODE_TO_LATEX:
            cmd = UNICODE_TO_LATEX[ch]
            out.append(cmd)
            if cmd.startswith("\\") and i + 1 < len(text) and text[i + 1].isalpha():
                out.append(" ")
        elif ch in "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ":
            j = i
            while j < len(text) and text[j] in "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ":
                j += 1
            out.append("^{" + text[i:j].translate(UNICODE_SUPERSCRIPTS) + "}")
            i = j
            continue
        elif ch in "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₕₖₗₘₙₚₛₜ":
            j = i
            while j < len(text) and text[j] in "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₕₖₗₘₙₚₛₜ":
                j += 1
            out.append("_{" + text[i:j].translate(UNICODE_SUBSCRIPTS) + "}")
            i = j
            continue
        else:
            out.append(ch)
        i += 1
    return re.sub(r"\s{2,}", " ", "".join(out)).strip()


def _split_trailing_eq_number(line: dict[str, Any]) -> tuple[str, str, str | None]:
    """Separate a right-margin equation number like '(1)' from a formula line if genuinely separated."""
    rich = str(line.get("rich_text", line.get("text", ""))).strip()
    raw = str(line.get("text", "")).strip()
    m = TRAILING_EQ_NUM_RE.search(rich)
    if not m:
        return raw, rich, None
    eq_num = m.group(1)
    if _is_year_token(eq_num):
        return raw, rich, None

    body_rich = rich[:m.start()].strip()
    if not body_rich:
        return raw, rich, None

    # Reject normal prose sentences ending with parenthetical number/citation
    prose_words = PROSE_WORD_RE.findall(body_rich)
    math_ops = sum(ch in MATH_CHARS for ch in body_rich)
    has_wide_gap = False
    spans = line.get("spans") or []
    if len(spans) >= 2:
        # Check horizontal gap before the trailing eq number span(s)
        tail_idx = len(spans) - 1
        acc = ""
        while tail_idx >= 0 and len(acc) < len(m.group(0)):
            acc = str(spans[tail_idx].get("text", "")) + acc
            tail_idx -= 1
        if tail_idx >= 0:
            prev_box = spans[tail_idx]["bbox"]
            num_box = spans[tail_idx + 1]["bbox"]
            sz = float(spans[tail_idx].get("size") or 10.0)
            if float(num_box[0]) - float(prev_box[2]) >= max(14.0, sz * 1.6):
                has_wide_gap = True

    if len(prose_words) >= 5 and math_ops == 0 and not has_wide_gap:
        return raw, rich, None
    if len(prose_words) >= 6 and math_ops < 2 and not has_wide_gap:
        return raw, rich, None

    m_raw = TRAILING_EQ_NUM_RE.search(raw)
    body_raw = raw[:m_raw.start()].strip() if m_raw else raw
    return body_raw, body_rich, eq_num


def _is_math_expression(text: str, has_scripts: bool = False, math_font_spans: int = 0) -> tuple[bool, list[str]]:
    """Determine if a standalone line/expression is genuinely mathematical (not ordinary prose)."""
    stripped = text.strip()
    if not stripped or len(stripped) > 260:
        return False, []
    reasons: list[str] = []
    op_count = sum(ch in MATH_OPERATORS for ch in stripped)
    greek_count = sum(ch in (GREEK_LOWER | GREEK_UPPER) for ch in stripped)
    prose_words = [w for w in PROSE_WORD_RE.findall(stripped) if w.lower() not in {
        "sin", "cos", "tan", "log", "exp", "min", "max", "arg", "lim", "sup", "inf", "det", "var", "cov", "dim", "mod", "total", "loss", "err"
    }]
    # Prose guard: a real English/Chinese sentence with >= 7 prose words and only 1 symbol is inline prose, not display equation
    if len(prose_words) >= 8 and op_count < 2:
        return False, []
    if "=" in stripped and len(prose_words) <= 6:
        reasons.append("equality_expression")
    if op_count >= 2 and len(prose_words) <= 7:
        reasons.append("multiple_math_operators")
    if (op_count + greek_count) >= 3 and len(prose_words) <= 7:
        reasons.append("math_and_greek_density")
    if math_font_spans >= 2 and len(prose_words) <= 6:
        reasons.append("math_font_spans")
    if has_scripts and op_count >= 1 and len(prose_words) <= 5:
        reasons.append("scripted_math_expression")
    return bool(reasons), reasons


def _detect_fraction_clusters(
    page: dict[str, Any],
    h_rules: Sequence[dict[str, Any]],
    table_bboxes: Sequence[Sequence[float]],
) -> tuple[list[dict[str, Any]], set[str]]:
    """Detect stacked fractions formed by short horizontal rules between numerator and denominator lines."""
    clusters: list[dict[str, Any]] = []
    consumed_line_ids: set[str] = set()
    page_width = float(page.get("width") or 600.0)

    # Gather eligible short lines (not inside tables, not headers/footers/captions)
    all_lines: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for block in page.get("blocks", []):
        if block.get("type") != "text" or block.get("exclude_from_body"):
            continue
        if block.get("role") in ("header", "footer", "title", "heading", "caption", "reference", "margin_watermark"):
            continue
        if any(box_containment(block["bbox"], tb) >= 0.65 for tb in table_bboxes):
            continue
        for line in block.get("lines", []):
            all_lines.append((block, line))

    for rule in h_rules:
        rx0, ry0, rx1, ry1 = [float(v) for v in rule["bbox"]]
        rw = rx1 - rx0
        rh = ry1 - ry0
        if rw < 6.0 or rw > page_width * 0.45 or rh > 2.5:
            continue
        if any(box_containment(rule["bbox"], tb) >= 0.5 for tb in table_bboxes):
            continue
        ry = (ry0 + ry1) / 2.0

        num_candidates: list[tuple[dict[str, Any], dict[str, Any]]] = []
        den_candidates: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for block, line in all_lines:
            if line["id"] in consumed_line_ids:
                continue
            lx0, ly0, lx1, ly1 = [float(v) for v in line["bbox"]]
            lw = max(1.0, lx1 - lx0)
            x_ov = min(rx1, lx1) - max(rx0, lx0)
            if x_ov < min(rw, lw) * 0.45:
                continue
            if len(PROSE_WORD_RE.findall(line.get("text", ""))) > 5:
                continue
            if 0.0 <= ry - ly1 <= 12.0 and (ry - ly0) <= 28.0:
                num_candidates.append((block, line))
            elif 0.0 <= ly0 - ry <= 12.0 and (ly1 - ry) <= 28.0:
                den_candidates.append((block, line))

        if num_candidates and den_candidates:
            num_block, num_line = min(num_candidates, key=lambda item: ry - float(item[1]["bbox"][3]))
            den_block, den_line = min(den_candidates, key=lambda item: float(item[1]["bbox"][1]) - ry)
            consumed_line_ids.add(num_line["id"])
            consumed_line_ids.add(den_line["id"])
            num_rich = str(num_line.get("rich_text", num_line["text"])).strip()
            den_rich = str(den_line.get("rich_text", den_line["text"])).strip()
            clusters.append({
                "page": page["page"],
                "bbox": bbox_union([num_line["bbox"], rule["bbox"], den_line["bbox"]]),
                "raw_text": f"{num_line['text'].strip()} / {den_line['text'].strip()}",
                "rich_text": f"({num_rich}) / ({den_rich})",
                "latex_candidate": f"\\frac{{{to_latex_candidate(num_rich)}}}{{{to_latex_candidate(den_rich)}}}",
                "source_block_ids": list(dict.fromkeys([num_block["id"], den_block["id"]])),
                "source_line_ids": [num_line["id"], den_line["id"]],
                "spans": list(num_line.get("spans", [])) + list(den_line.get("spans", [])),
                "glyph_risk": "replacement_glyph" if "replacement_glyph" in (num_line.get("glyph_risk"), den_line.get("glyph_risk")) else (
                    "math_font_check" if "math_font_check" in (num_line.get("glyph_risk"), den_line.get("glyph_risk")) else "clean"
                ),
                "detection": ["stacked_fraction_rule"],
            })
    return clusters, consumed_line_ids


def extract_formulas(
    pages: Sequence[dict[str, Any]],
    page_rules: dict[int, list[dict[str, Any]]] | None = None,
    tables: Sequence[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Extract display equations (with paired equation numbers & fractions) and audited formula records."""
    formulas: list[dict[str, Any]] = []
    tables_by_page: dict[int, list[list[float]]] = {}
    for tbl in tables or []:
        tables_by_page.setdefault(int(tbl["page"]), []).append(tbl["bbox"])

    for page in pages:
        pno = int(page["page"])
        t_boxes = tables_by_page.get(pno, [])
        h_rules = [r for r in (page_rules or {}).get(pno, []) if r.get("orientation") == "horizontal"]

        # Step 1: Identify standalone equation-number blocks/lines (e.g., "(1)" aligned in right margin)
        eq_num_lines: list[tuple[dict[str, Any], dict[str, Any], str]] = []
        used_eq_num_line_ids: set[str] = set()
        for block in page.get("blocks", []):
            if block.get("type") != "text" or block.get("exclude_from_body"):
                continue
            if block.get("role") in ("header", "footer", "margin_watermark", "reference", "title", "heading"):
                continue
            if any(box_containment(block["bbox"], tb) >= 0.65 for tb in t_boxes):
                continue
            for line in block.get("lines", []):
                m = STANDALONE_EQ_NUM_RE.match(str(line.get("text", "")))
                if m and not _is_year_token(m.group(1)):
                    eq_num_lines.append((block, line, m.group(1)))

        # Step 2: Detect stacked fractions
        frac_clusters, consumed_line_ids = _detect_fraction_clusters(page, h_rules, t_boxes)

        def pair_margin_eq_num(target_box: Sequence[float]) -> tuple[str | None, str | None, str | None]:
            t_cy = box_center(target_box)[1]
            t_h = max(12.0, float(target_box[3]) - float(target_box[1]))
            best = None
            for nb, nl, num_str in eq_num_lines:
                if nl["id"] in used_eq_num_line_ids:
                    continue
                n_cy = box_center(nl["bbox"])[1]
                if abs(n_cy - t_cy) <= max(14.0, t_h * 0.75) and float(nl["bbox"][0]) >= float(target_box[2]) - 8.0:
                    dist = abs(n_cy - t_cy)
                    if best is None or dist < best[0]:
                        best = (dist, nb["id"], nl["id"], num_str)
            if best is not None:
                used_eq_num_line_ids.add(best[2])
                return best[3], best[1], best[2]
            return None, None, None

        for idx, fc in enumerate(frac_clusters, 1):
            eq_num, nb_id, nl_id = pair_margin_eq_num(fc["bbox"])
            block_ids = list(fc["source_block_ids"])
            line_ids = list(fc["source_line_ids"])
            if nb_id and nb_id not in block_ids:
                block_ids.append(nb_id)
            if nl_id and nl_id not in line_ids:
                line_ids.append(nl_id)
            formulas.append({
                "id": f"p{pno:04d}_eq_frac{idx:02d}",
                "page": pno,
                "formula_type": "display",
                "equation_number": eq_num,
                "bbox": fc["bbox"],
                "source_block_id": block_ids[0],
                "source_block_ids": block_ids,
                "source_line_id": line_ids[0],
                "source_line_ids": line_ids,
                "text": fc["raw_text"],
                "rich_text": fc["rich_text"],
                "latex_candidate": fc["latex_candidate"],
                "glyph_risk": fc["glyph_risk"],
                "detection": fc["detection"] + (["paired_margin_equation_number"] if eq_num else []),
                "spans": fc["spans"],
                "verification": "structured_candidate_verify_if_high_risk" if fc["glyph_risk"] == "clean" else "requires_visual_check",
            })

        # Step 3: Scan remaining text lines for display equations and high-signal inline math
        for block in page.get("blocks", []):
            if block.get("type") != "text" or block.get("exclude_from_body"):
                continue
            if block.get("role") in ("header", "footer", "margin_watermark", "title", "heading", "caption", "reference", "footnote"):
                continue
            if any(box_containment(block["bbox"], tb) >= 0.65 for tb in t_boxes):
                continue
            for line in block.get("lines", []):
                if line["id"] in consumed_line_ids or line["id"] in used_eq_num_line_ids:
                    continue
                if STANDALONE_EQ_NUM_RE.match(str(line.get("text", ""))):
                    continue

                body_raw, body_rich, trailing_num = _split_trailing_eq_number(line)
                margin_num, nb_id, nl_id = (None, None, None)
                if trailing_num is None:
                    margin_num, nb_id, nl_id = pair_margin_eq_num(line["bbox"])
                eq_num = trailing_num or margin_num

                is_math, reasons = _is_math_expression(
                    body_rich,
                    has_scripts=bool(line.get("has_scripts")),
                    math_font_spans=int(line.get("math_font_spans", 0)),
                )
                if eq_num and not reasons:
                    # Has a paired equation number; ensure it's not pure prose
                    if len(PROSE_WORD_RE.findall(body_rich)) <= 5:
                        is_math = True
                        reasons = ["paired_equation_number"]
                if not is_math:
                    continue

                if eq_num:
                    reasons = list(dict.fromkeys(reasons + ["equation_number_present"]))
                # Distinguish display vs inline
                prose_words = PROSE_WORD_RE.findall(body_rich)
                is_display = bool(
                    eq_num
                    or (len(block.get("lines", [])) <= 3 and len(prose_words) <= 3)
                    or ("=" in body_rich and len(prose_words) <= 2)
                )
                block_ids = [block["id"]] + ([nb_id] if nb_id and nb_id != block["id"] else [])
                line_ids = [line["id"]] + ([nl_id] if nl_id and nl_id != line["id"] else [])
                glyph_risk = line.get("glyph_risk", "clean")
                if is_display and len(block.get("lines", [])) <= 2:
                    block["role"] = "formula"
                    block["role_basis"] = "display_formula_candidate"

                formulas.append({
                    "id": f"{line['id']}_formula",
                    "page": pno,
                    "formula_type": "display" if is_display else "inline_math",
                    "equation_number": eq_num,
                    "bbox": bbox_round(line["bbox"]),
                    "source_block_id": block["id"],
                    "source_block_ids": block_ids,
                    "source_line_id": line["id"],
                    "source_line_ids": line_ids,
                    "text": body_raw,
                    "rich_text": body_rich,
                    "latex_candidate": to_latex_candidate(body_rich),
                    "glyph_risk": glyph_risk,
                    "detection": reasons,
                    "spans": line.get("spans", []),
                    "verification": "structured_candidate_verify_if_high_risk" if glyph_risk == "clean" else "requires_visual_check",
                })

    return formulas


def formulas_markdown(formulas: Sequence[dict[str, Any]]) -> str:
    """Render a compact, auditable formula comparison table (Raw vs Reconstructed/LaTeX)."""
    lines = [
        "# Extracted Formulas & Special-Symbol Candidates",
        "",
        "Each entry preserves verbatim raw text alongside baseline-reconstructed text (`^{sup}`/`_{sub}`) and a best-effort LaTeX candidate. Entries marked `requires_visual_check` or non-`clean` `glyph_risk` should be cropped via `render_inspect.py` before relying on exact symbol identity.",
        "",
    ]
    if not formulas:
        lines.extend(["No display or high-signal math formulas were detected.", ""])
        return "\n".join(lines)

    lines.append("| Eq # | Type | Page | Anchor | Raw Text | Reconstructed / LaTeX Candidate | Glyph Risk |")
    lines.append("|---|---|---:|---|---|---|---|")
    for item in formulas:
        eq = f"({item['equation_number']})" if item.get("equation_number") else "—"
        raw = str(item.get("text", "")).replace("|", "\\|").replace("\n", " ")
        latex = str(item.get("latex_candidate", "")).replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {eq} | {item.get('formula_type', 'display')} | {item['page']} | `{item['source_line_id']}` | `{raw}` | `{latex}` | {item.get('glyph_risk', 'clean')} |"
        )
    lines.append("")
    return "\n".join(lines)
