#!/usr/bin/env python3
"""Stage 1: Lossless manuscript segmentation, fact-ledger extraction, and pre-edit diagnostic radar.

Pure Python 3.9+ stdlib. Produces:
  - source.txt                Exact normalized UTF-8 snapshot
  - units.jsonl               100%-lossless span units with per-unit fact ledgers & flags
  - diagnostics.json          Whole-manuscript consistency, abbreviation, encoding & gap radar
  - termbase-candidates.json  Auto-mined abbreviation & variant term candidates for human/agent review
  - edit-draft.jsonl          Baseline all-keep change-log ready for patching via apply_edits.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
sys.dont_write_bytecode = True
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from text_extract import load_manuscript
from invariants_core import (
    DOI_RE,
    URL_RE,
    compute_invariants,
    detect_language,
    find_code_spans,
    find_math_spans,
    scan_manuscript_consistency,
    scan_unit_diagnostics,
    term_present,
)


ABBREV_ENDINGS = {
    "fig", "figs", "tab", "tabs", "eq", "eqs", "sec", "secs", "ref", "refs",
    "vol", "vols", "no", "nos", "pp", "p", "vs", "cf", "eg", "ie", "e.g", "i.e",
    "al", "dr", "prof", "mr", "mrs", "ms", "st", "inc", "ltd", "approx", "ca",
    "resp", "min", "max", "avg", "std", "suppl", "ext", "ch", "art", "ed", "eds",
    "chem", "phys", "biol", "med", "sci", "proc", "natl", "acad", "rev", "lett",
    "commun", "rep", "trans", "int", "j", "jan", "feb", "mar", "apr", "jun",
    "jul", "aug", "sep", "sept", "oct", "nov", "dec", "u.s", "u.k",
}

TRAILING_CLOSE_RE = re.compile(
    r"""^(?:["'”’\)\]）】]*)(?:\s*(?:\[\s*\d+(?:\s*[-–—,，;；]\s*\d+)*\s*\]|\[\[cite:[^\]]+\]\]|\\cite\w*\*?(?:\[[^\]]*\]){0,2}\{[^{}]+\}))*"""
)

NEXT_SENTENCE_START_RE = re.compile(
    r"""^[ \t]+(?:[A-Z\u4e00-\u9fff\u3040-\u30ff\d"'“‘(\[（【$\\])"""
)

LATEX_HEADING_RE = re.compile(
    r"^\\(?:part|chapter|section|subsection|subsubsection|paragraph)\*?(?:\[[^\]]*\])?\{(?P<title>[^{}]+)\}"
)


def _serializable_invariants(inv: dict[str, Any]) -> dict[str, Any]:
    return {
        "numbers": dict(sorted(inv["numbers"].items())),
        "numeric_bounds": dict(sorted(inv["numeric_bounds"].items())),
        "measurements": dict(sorted(inv["measurements"].items())),
        "sci_tokens": dict(sorted(inv["sci_tokens"].items())),
        "math": inv["math"],
        "citations": inv["citations"],
        "crossrefs": inv["crossrefs"],
        "epistemic_tiers": dict(sorted(inv["epistemic_tiers"].items())),
        "negations": dict(sorted(inv["negations"].items())),
        "claim_relations": dict(sorted(inv["claim_relations"].items())),
        "scope_bounds": dict(sorted(inv["scope_bounds"].items())),
    }


def _protected_inner_spans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    spans.extend(find_code_spans(text))
    spans.extend((s, e) for s, e, _ in find_math_spans(text))
    for pat in (URL_RE, DOI_RE):
        for m in pat.finditer(text):
            spans.append((m.start(), m.end()))
    spans.sort()
    return spans


def split_paragraph_sentences(text: str, base_offset: int) -> list[tuple[int, int]]:
    """Split a paragraph into exact lossless (start, end) character spans without breaking academic abbreviations."""
    protected = _protected_inner_spans(text)

    def inside_protected(pos: int) -> bool:
        return any(s <= pos < e for s, e in protected)

    splits: list[int] = []
    paren_depth = 0
    bracket_depth = 0
    n = len(text)
    i = 0

    while i < n:
        ch = text[i]
        if inside_protected(i):
            i += 1
            continue
        if ch in "（(":
            paren_depth += 1
            i += 1
            continue
        if ch in "）)":
            paren_depth = max(0, paren_depth - 1)
            i += 1
            continue
        if ch in "[【":
            bracket_depth += 1
            i += 1
            continue
        if ch in "]】":
            bracket_depth = max(0, bracket_depth - 1)
            i += 1
            continue

        if paren_depth == 0 and bracket_depth == 0:
            if ch in "。！？":
                tail_m = TRAILING_CLOSE_RE.match(text[i + 1:])
                end_pos = i + 1 + (tail_m.end() if tail_m else 0)
                if end_pos < n and text[end_pos:].strip():
                    splits.append(end_pos)
                i = end_pos
                continue
            if ch in ".!?":
                # Skip ellipsis (...)
                if ch == "." and ((i + 1 < n and text[i + 1] == ".") or (i > 0 and text[i - 1] == ".")):
                    i += 1
                    continue
                # Skip decimal numbers (e.g., 3.14)
                if ch == "." and i > 0 and i + 1 < n and text[i - 1].isdigit() and text[i + 1].isdigit():
                    i += 1
                    continue
                # Skip academic abbreviations & initials
                if ch == ".":
                    before = text[:i]
                    word_m = re.search(r"([A-Za-z](?:\.[A-Za-z])*|[A-Za-z]+)$", before)
                    if word_m:
                        token = word_m.group(1)
                        low = token.lower()
                        if low in ABBREV_ENDINGS:
                            i += 1
                            continue
                        # Single-letter middle initial like "J. K. Smith"
                        if len(token) == 1 and token.isupper():
                            # Check if followed by space + another capital initial or surname
                            if re.match(r"^[ \t]+[A-Z][a-zA-Z.]", text[i + 1:]):
                                i += 1
                                continue
                tail_m = TRAILING_CLOSE_RE.match(text[i + 1:])
                end_pos = i + 1 + (tail_m.end() if tail_m else 0)
                rest = text[end_pos:]
                if rest and (NEXT_SENTENCE_START_RE.match(rest) or rest.startswith("\n")):
                    if rest.strip():
                        splits.append(end_pos)
                    i = end_pos
                    continue
        i += 1

    spans: list[tuple[int, int]] = []
    prev = 0
    for cut in splits + [n]:
        seg = text[prev:cut]
        lstripped = len(seg) - len(seg.lstrip())
        rstripped = len(seg) - len(seg.rstrip())
        s = prev + lstripped
        e = cut - rstripped
        if e > s:
            spans.append((base_offset + s, base_offset + e))
        prev = cut
    return spans


def segment_document(text: str, file_spans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Segment text into lossless structural + sentence units with exact offsets and source_ref."""
    lines_with_offsets: list[tuple[int, int, str]] = []
    pos = 0
    for line in text.splitlines(keepends=True):
        lines_with_offsets.append((pos, pos + len(line), line))
        pos += len(line)

    raw_units: list[dict[str, Any]] = []
    current_section = "Document"
    para_counter: dict[str, int] = {}

    def file_for(offset: int) -> str:
        for fs in file_spans:
            if fs["start"] <= offset < fs["end"]:
                return fs["file"]
        return file_spans[0]["file"] if file_spans else "source.txt"

    def emit(start: int, end: int, unit_type: str, protected: bool, ref: str, section: str) -> None:
        # Trim outer whitespace cleanly so inter-unit whitespace stays untouched in gaps.
        sub = text[start:end]
        lpad = len(sub) - len(sub.lstrip())
        rpad = len(sub) - len(sub.rstrip())
        s = start + lpad
        e = end - rpad
        if e <= s:
            return
        raw_units.append({
            "start": s,
            "end": e,
            "unit_type": unit_type,
            "protected": protected,
            "source_ref": ref,
            "section": section,
            "source": text[s:e],
        })

    idx = 0
    total_lines = len(lines_with_offsets)

    # 1. YAML frontmatter at very start
    if total_lines >= 2 and lines_with_offsets[0][2].strip() == "---":
        end_fm = None
        for j in range(1, total_lines):
            if lines_with_offsets[j][2].strip() in {"---", "..."}:
                end_fm = j
                break
        if end_fm is not None:
            s = lines_with_offsets[0][0]
            e = lines_with_offsets[end_fm][1]
            emit(s, e, "metadata", True, f"{file_for(s)} / Frontmatter", "Frontmatter")
            idx = end_fm + 1

    while idx < total_lines:
        l_start, l_end, line = lines_with_offsets[idx]
        stripped = line.strip()

        if not stripped:
            idx += 1
            continue

        # 2. Fenced code block
        fence_m = re.match(r"^(`{3,}|~{3,})", stripped)
        if fence_m:
            fence = fence_m.group(1)
            j = idx + 1
            while j < total_lines and not lines_with_offsets[j][2].strip().startswith(fence):
                j += 1
            block_end = lines_with_offsets[min(j, total_lines - 1)][1]
            emit(l_start, block_end, "code_block", True, f"{file_for(l_start)} / {current_section} / Code", current_section)
            idx = min(j + 1, total_lines)
            continue

        # 3. Display math block ($$ or \[)
        if stripped.startswith("$$"):
            if stripped.endswith("$$") and len(stripped) > 2:
                emit(l_start, l_end, "math_block", True, f"{file_for(l_start)} / {current_section} / Math", current_section)
                idx += 1
                continue
            j = idx + 1
            while j < total_lines and "$$" not in lines_with_offsets[j][2]:
                j += 1
            block_end = lines_with_offsets[min(j, total_lines - 1)][1]
            emit(l_start, block_end, "math_block", True, f"{file_for(l_start)} / {current_section} / Math", current_section)
            idx = min(j + 1, total_lines)
            continue

        if stripped.startswith(r"\["):
            if r"\]" in stripped:
                emit(l_start, l_end, "math_block", True, f"{file_for(l_start)} / {current_section} / Math", current_section)
                idx += 1
                continue
            j = idx + 1
            while j < total_lines and r"\]" not in lines_with_offsets[j][2]:
                j += 1
            block_end = lines_with_offsets[min(j, total_lines - 1)][1]
            emit(l_start, block_end, "math_block", True, f"{file_for(l_start)} / {current_section} / Math", current_section)
            idx = min(j + 1, total_lines)
            continue

        # 4. LaTeX protected environments (equation/align/verbatim/lstlisting/tabular/tikzpicture)
        env_m = re.match(
            r"^\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|eqnarray\*?|verbatim|lstlisting|minted|tikzpicture|tabular)\}",
            stripped,
        )
        if env_m:
            env = env_m.group(1)
            end_tag = f"\\end{{{env}}}"
            if end_tag in stripped:
                utype = "math_block" if env.rstrip("*") in {"equation", "align", "gather", "multline", "eqnarray"} else "protected_block"
                emit(l_start, l_end, utype, True, f"{file_for(l_start)} / {current_section} / {env}", current_section)
                idx += 1
                continue
            j = idx + 1
            while j < total_lines and end_tag not in lines_with_offsets[j][2]:
                j += 1
            block_end = lines_with_offsets[min(j, total_lines - 1)][1]
            utype = "math_block" if env.rstrip("*") in {"equation", "align", "gather", "multline", "eqnarray"} else "protected_block"
            emit(l_start, block_end, utype, True, f"{file_for(l_start)} / {current_section} / {env}", current_section)
            idx = min(j + 1, total_lines)
            continue

        # 5. Markdown heading
        md_head = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if md_head:
            current_section = md_head.group(2).strip()
            emit(l_start, l_end, "heading", False, f"{file_for(l_start)} / {current_section} / Heading", current_section)
            idx += 1
            continue

        # 6. LaTeX section heading
        tex_head = LATEX_HEADING_RE.match(stripped)
        if tex_head:
            current_section = tex_head.group("title").strip()
            emit(l_start, l_end, "heading", False, f"{file_for(l_start)} / {current_section} / Heading", current_section)
            idx += 1
            continue

        # 7. LaTeX comment line or preamble command
        if stripped.startswith("%") or re.match(r"^\\(?:documentclass|usepackage|newcommand|renewcommand|bibliography|bibliographystyle|label|begin\{document\}|end\{document\}|maketitle)\b", stripped):
            emit(l_start, l_end, "protected_block", True, f"{file_for(l_start)} / {current_section} / LaTeX", current_section)
            idx += 1
            continue

        # 8. Markdown table rows
        if stripped.startswith("|") and "|" in stripped[1:]:
            is_sep = bool(re.fullmatch(r"\|[\s:|\-]+\|", stripped))
            emit(
                l_start,
                l_end,
                "table_separator" if is_sep else "table_row",
                is_sep,
                f"{file_for(l_start)} / {current_section} / Table",
                current_section,
            )
            idx += 1
            continue

        # 9. Horizontal rule
        if re.fullmatch(r"(?:[-*_]\s*){3,}", stripped):
            emit(l_start, l_end, "protected_block", True, f"{file_for(l_start)} / {current_section} / Rule", current_section)
            idx += 1
            continue

        # 10. Reference list item like "[1] Author..." or "1. ..." in References section
        if re.search(r"references|参考文献|bibliography", current_section, re.I) and re.match(r"^(?:\[\d+\]|\d+\.)\s+", stripped):
            emit(l_start, l_end, "reference_entry", True, f"{file_for(l_start)} / {current_section} / Ref", current_section)
            idx += 1
            continue

        # 11. List item or blockquote line (collect continuation lines that belong to the same item)
        if re.match(r"^(?:[-*+]\s+|\d+\.\s+|>\s*)", stripped):
            item_start = l_start
            item_end = l_end
            j = idx + 1
            while j < total_lines:
                nxt = lines_with_offsets[j][2]
                nxt_s = nxt.strip()
                if not nxt_s:
                    break
                if re.match(r"^(?:[-*+]\s+|\d+\.\s+|>\s*|#{1,6}\s+|```|~~~|\$\$|\|)", nxt_s):
                    break
                item_end = lines_with_offsets[j][1]
                j += 1
            para_counter[current_section] = para_counter.get(current_section, 0) + 1
            pno = para_counter[current_section]
            item_text = text[item_start:item_end]
            sent_spans = split_paragraph_sentences(item_text, item_start)
            for s_idx, (ss, se) in enumerate(sent_spans, start=1):
                emit(ss, se, "list_item", False, f"{file_for(ss)} / {current_section} / P{pno:02d} / S{s_idx:02d}", current_section)
            idx = j
            continue

        # 12. Standard prose paragraph (collect until blank line or structural delimiter)
        p_start = l_start
        p_end = l_end
        j = idx + 1
        while j < total_lines:
            nxt_s = lines_with_offsets[j][2].strip()
            if not nxt_s:
                break
            if (
                nxt_s.startswith(("#", "```", "~~~", "$$", r"\[", "|", "%"))
                or re.match(r"^(?:[-*+]\s+|\d+\.\s+|>\s*)", nxt_s)
                or LATEX_HEADING_RE.match(nxt_s)
                or re.match(r"^\\begin\{", nxt_s)
            ):
                break
            p_end = lines_with_offsets[j][1]
            j += 1

        para_counter[current_section] = para_counter.get(current_section, 0) + 1
        pno = para_counter[current_section]
        para_text = text[p_start:p_end]
        # Detect figure/table caption paragraphs
        is_caption = bool(re.match(r"^(?:\*\*)?(?:Fig(?:ure)?|Table|图|表)\s*[A-Za-z]?\d+", para_text.strip(), re.I))
        utype = "caption" if is_caption else "sentence"
        sent_spans = split_paragraph_sentences(para_text, p_start)
        for s_idx, (ss, se) in enumerate(sent_spans, start=1):
            emit(ss, se, utype, False, f"{file_for(ss)} / {current_section} / P{pno:02d} / S{s_idx:02d}", current_section)
        idx = j

    # Assign stable sequential IDs and verify 100% lossless round-trip coverage!
    cursor = 0
    for idx_u, unit in enumerate(raw_units, start=1):
        unit["id"] = f"S{idx_u:03d}"
        gap = text[cursor:unit["start"]]
        if gap.strip():
            raise RuntimeError(f"internal segmentation gap with non-whitespace near offset {cursor}: {gap!r}")
        cursor = unit["end"]
    if text[cursor:].strip():
        raise RuntimeError(f"internal segmentation omitted trailing non-whitespace near offset {cursor}")

    return raw_units


def load_style_profile(style_arg: str | None) -> dict[str, Any] | None:
    if not style_arg or style_arg == "auto":
        return None
    candidate_path = Path(style_arg)
    if candidate_path.is_file():
        return json.loads(candidate_path.read_text(encoding="utf-8-sig"))
    profiles_path = SKILL_ROOT / "assets" / "style-profiles.json"
    if not profiles_path.is_file():
        return None
    data = json.loads(profiles_path.read_text(encoding="utf-8-sig"))
    profiles = data.get("profiles", {})
    if style_arg in profiles:
        return {"name": style_arg, **profiles[style_arg]}
    raise ValueError(f"unknown style profile '{style_arg}'; available: {sorted(profiles)}")


def load_termbase_for_scan(path: Path | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not path:
        return [], []
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("terms"), list):
        raise ValueError("termbase must be a JSON object containing a 'terms' array")
    terms = data["terms"]
    alias_owners: dict[str, set[str]] = {}
    abbr_map: dict[str, set[str]] = {}
    for t in terms:
        canon = t.get("canonical", "")
        abbr = t.get("abbreviation")
        for al in t.get("aliases", []):
            if al and al != canon and al != abbr:
                alias_owners.setdefault(al, set()).add(canon)
        if abbr and t.get("full_form"):
            abbr_map.setdefault(abbr, set()).add(t["full_form"])
    conflicts = []
    for al, owners in sorted(alias_owners.items()):
        if len(owners) > 1:
            conflicts.append({"kind": "alias_has_multiple_canonicals", "alias": al, "canonicals": sorted(owners)})
    for ab, forms in sorted(abbr_map.items()):
        if len(forms) > 1:
            conflicts.append({"kind": "abbreviation_has_multiple_full_forms", "abbreviation": ab, "full_forms": sorted(forms)})
    return terms, conflicts


def prepare(
    input_paths: list[Path],
    out_dir: Path,
    termbase_path: Path | None = None,
    style_name: str | None = None,
    sections_filter: list[str] | None = None,
) -> dict[str, Any]:
    text, load_meta = load_manuscript(input_paths)
    units = segment_document(text, load_meta["file_spans"])
    terms, tb_conflicts = load_termbase_for_scan(termbase_path)
    style_profile = load_style_profile(style_name)

    section_needles = [s.strip().lower() for s in (sections_filter or []) if s.strip()]
    lang_counts: dict[str, int] = {}
    flagged_units: list[str] = []
    placeholder_units: list[dict[str, Any]] = []
    termbase_hits: list[dict[str, Any]] = []

    for unit in units:
        src = unit["source"]
        lang = detect_language(src)
        unit["language"] = lang
        lang_counts[lang] = lang_counts.get(lang, 0) + 1
        unit["in_scope"] = (
            True
            if not section_needles
            else any(needle in unit["section"].lower() for needle in section_needles)
        )
        inv = compute_invariants(src)
        unit["facts"] = _serializable_invariants(inv)

        flags: list[dict[str, Any]] = []
        if not unit["protected"] and unit["in_scope"]:
            flags.extend(scan_unit_diagnostics(src))
            for t in terms:
                canon = t.get("canonical", "")
                abbr = t.get("abbreviation")
                cs = t.get("case_sensitive")
                for al in t.get("aliases", []):
                    if al and al != canon and al != abbr and term_present(src, al, case_sensitive=cs):
                        flags.append({
                            "code": "termbase_alias",
                            "category": "terminology",
                            "match": al,
                            "canonical": canon,
                            "message": f"Replace noncanonical alias '{al}' with '{canon}'",
                        })
                        termbase_hits.append({"unit_id": unit["id"], "alias": al, "canonical": canon})
                for al_zh in t.get("aliases_zh", []):
                    canon_zh = t.get("canonical_zh", "")
                    if al_zh and canon_zh and al_zh != canon_zh and al_zh in src:
                        flags.append({
                            "code": "termbase_alias_zh",
                            "category": "terminology",
                            "match": al_zh,
                            "canonical": canon_zh,
                            "message": f"Replace Chinese alias '{al_zh}' with '{canon_zh}'",
                        })
                        termbase_hits.append({"unit_id": unit["id"], "alias": al_zh, "canonical": canon_zh})
        unit["flags"] = flags
        if flags:
            flagged_units.append(unit["id"])
            for f in flags:
                if f["code"] == "source_placeholder":
                    placeholder_units.append({"unit_id": unit["id"], "source_ref": unit["source_ref"], "match": f["match"]})

    consistency = scan_manuscript_consistency(units)

    # Build auto-mined candidate termbase for quick governance when no termbase was supplied
    candidate_terms: list[dict[str, Any]] = []
    for abbr, info in sorted(consistency["abbreviations"]["abbreviations"].items()):
        exp = info["definitions"][0]["expansion"] if info["definitions"] else ""
        candidate_terms.append({
            "abbreviation": abbr,
            "observed_expansion": exp,
            "count": info["count"],
            "status": info["status"],
            "note": "Review and confirm before locking into termbase.json; never guess unknown expansions.",
        })
    for drift in consistency["hyphenation_drift"]:
        candidate_terms.append({
            "variant_a": drift["hyphenated"],
            "variant_b": drift["spaced"],
            "kind": "hyphenation_drift",
            "note": "Choose one canonical form per target journal or manuscript convention.",
        })

    out_dir.mkdir(parents=True, exist_ok=True)
    source_out = out_dir / "source.txt"
    units_out = out_dir / "units.jsonl"
    diag_out = out_dir / "diagnostics.json"
    cand_out = out_dir / "termbase-candidates.json"
    draft_out = out_dir / "edit-draft.jsonl"

    source_out.write_text(text, encoding="utf-8", newline="\n")
    units_out.write_text(
        "".join(json.dumps(u, ensure_ascii=False) + "\n" for u in units),
        encoding="utf-8",
        newline="\n",
    )

    draft_records = [
        {
            "id": u["id"],
            "source_ref": u["source_ref"],
            "source": u["source"],
            "polished": u["source"],
            "action": "keep",
            "categories": ["none"],
            "reason": "",
            "uncertainty": "",
        }
        for u in units
    ]
    draft_out.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in draft_records),
        encoding="utf-8",
        newline="\n",
    )

    cand_out.write_text(
        json.dumps({"auto_mined_candidates": candidate_terms, "warning": "Verify against source materials before locking; never fabricate full forms."}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    diagnostics = {
        "tool": {"name": "prepare_manuscript.py", "version": "2.0.0"},
        "inputs": load_meta,
        "style_profile": style_profile["name"] if style_profile else "unspecified_minimal_edit",
        "style_guidance": style_profile.get("guidance", []) if style_profile else [
            "Target genre/style unspecified: fix hard errors only; preserve existing voice, tense, and register; record any necessary choice in uncertainty."
        ],
        "unit_summary": {
            "total_units": len(units),
            "editable_in_scope_units": sum(1 for u in units if not u["protected"] and u["in_scope"]),
            "protected_units": sum(1 for u in units if u["protected"]),
            "out_of_scope_units": sum(1 for u in units if not u["in_scope"]),
            "flagged_units_count": len(flagged_units),
            "flagged_unit_ids": flagged_units,
            "language_distribution": lang_counts,
            "mixed_cjk_ja_detected": any(k in lang_counts for k in ("ja", "mixed_en_ja", "mixed_cjk_en_ja")),
        },
        "consistency_radar": consistency,
        "termbase_prescan": {
            "provided": termbase_path is not None,
            "conflict_count": len(tb_conflicts),
            "conflicts": tb_conflicts,
            "alias_hit_count": len(termbase_hits),
            "alias_hits": termbase_hits[:100],
        },
        "source_gap_radar": {
            "placeholders": placeholder_units,
            "dangling_numeric_citations": consistency["dangling_numeric_citations"],
            "multiple_sample_sizes_notice": (
                f"Observed multiple n= values ({', '.join(consistency['sample_sizes_observed'])}); verify whether distinct cohorts/subgroups or internal inconsistency."
                if len(consistency["sample_sizes_observed"]) > 1 else ""
            ),
        },
        "outputs": {
            "source_snapshot": str(source_out),
            "units_jsonl": str(units_out),
            "edit_draft_jsonl": str(draft_out),
            "termbase_candidates": str(cand_out),
        },
    }
    diag_out.write_text(json.dumps(diagnostics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return diagnostics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, nargs="+", type=Path, help="Input manuscript file(s): .md, .txt, .tex, .docx")
    parser.add_argument("--out-dir", required=True, type=Path, help="Working directory to write source.txt, units.jsonl, diagnostics.json")
    parser.add_argument("--termbase", type=Path, help="Optional UTF-8 termbase JSON for pre-edit alias and conflict scanning")
    parser.add_argument("--style", default="auto", help="Optional style profile name (from assets/style-profiles.json) or JSON path")
    parser.add_argument("--sections", help="Optional comma-separated section names to mark in_scope")
    args = parser.parse_args()

    sections = [s.strip() for s in args.sections.split(",")] if args.sections else None
    try:
        diag = prepare(args.input, args.out_dir, args.termbase, args.style, sections)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2

    print(json.dumps({
        "status": "ok",
        "out_dir": str(args.out_dir),
        "total_units": diag["unit_summary"]["total_units"],
        "editable_in_scope": diag["unit_summary"]["editable_in_scope_units"],
        "flagged_units": diag["unit_summary"]["flagged_units_count"],
        "healthy_encoding": diag["inputs"]["healthy"],
        "termbase_conflicts": diag["termbase_prescan"]["conflict_count"],
        "abbreviation_issues": len(diag["consistency_radar"]["abbreviations"]["issues"]),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
