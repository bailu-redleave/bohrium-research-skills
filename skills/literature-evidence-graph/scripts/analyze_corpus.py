#!/usr/bin/env python3
"""Generate an evidence-anchored corpus reading digest and pre-extraction signals.

Pure stdlib offline NLP pre-processor that speeds up accurate scientific extraction
without ever writing unverified guesses into the graph. Surfaces:
1. Clean per-source reading dossier with exact paragraph_id tags (corpus-digest.md)
2. Auto-mined abbreviation definitions & cross-paper homonym/acronym collisions
3. Quantitative measurement & unit cues
4. Comparative, causal, contradiction, citation, and speculation/uncertainty cues
5. Cross-paper shared technical terms for alignment awareness
"""

import argparse
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.dont_write_bytecode = True

ABBR_RE = re.compile(
    r"([A-Za-z][A-Za-z0-9\-\s]{3,80}?)\s*[(（]\s*([A-Z][A-Za-z0-9\-]{1,10})\s*[)）]"
)
ZH_ABBR_RE = re.compile(
    r"([\u4e00-\u9fff][\u4e00-\u9fffA-Za-z0-9\-]{1,24}?)\s*[(（]\s*([A-Z][A-Za-z0-9\-]{1,12})\s*[)）]"
)
UNIT_RE = re.compile(
    r"(?:±|\b\d+(?:\.\d+)?\s*(?:%|wt%|at%|mol%|eV|meV|mV|V|mA\s*cm[-−]2|mA/cm2|mAh|Wh|K|°C|MPa|GPa|Pa|nm|μm|um|mm|cm|ms|ns|ps|s|min|h|Hz|kHz|MHz|GHz|mg|g|kg|mL|L|mol|mmol|μM|nM|ppm|ppb|kcal|kJ)\b|"
    r"\b(?:AUC|AUROC|AUPRC|F1|RMSE|MAE|MSE|R2|R²|BLEU|ROUGE|accuracy|precision|recall|overpotential|Tafel|efficiency|yield|selectivity|p\s*[<≤=]\s*0\.\d+)\b)",
    re.IGNORECASE,
)
COMPARATIVE_RE = re.compile(
    r"\b(outperform\w*|superior|better than|higher than|lower than|compared (?:with|to)|benchmark\w*|baseline\w*|"
    r"in contrast|however|whereas|conversely|contradict\w*|inconsistent|disagree\w*|consistent with|confirm\w*|"
    r"cause[sd]?|leads? to|results? in|increas(?:e[sd]?|ing)|decreas(?:e[sd]?|ing)|improv(?:e[sd]?|ing)|reduc(?:e[sd]?|ing))\b|"
    r"(?:优于|高于|低于|相比|对照|基线|相反|矛盾|不一致|一致|证实|导致|提高|降低|改善)",
    re.IGNORECASE,
)
CITATION_RE = re.compile(
    r"(?:\bet\s+al\.|\[\s*\d+(?:\s*[-–,]\s*\d+)*\s*\]|\(\s*[A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?,?\s*(?:19|20)\d{2}[a-z]?\s*\)|"
    r"\b(?:previously reported|prior work|prior studies|earlier studies|literature reports?|according to|Ref\.|Refs\.)\b|"
    r"(?:前人研究|已有报道|文献报道|此前研究))",
    re.IGNORECASE,
)
HEDGE_RE = re.compile(
    r"\b(?:may|might|could|hypothesiz\w*|speculat\w*|plausib\w*|likely|possibly|suggests? that|future work|"
    r"remains? unclear|not reported|was not measured|beyond the scope|cannot be determined)\b|"
    r"(?:可能|推测|假设|尚不清楚|未报告|未测量|有待进一步)",
    re.IGNORECASE,
)
STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "were", "was", "are", "have", "has",
    "been", "into", "using", "used", "study", "paper", "results", "method", "methods", "figure",
    "table", "section", "also", "such", "than", "more", "most", "both", "between", "through",
    "under", "where", "which", "while", "after", "before", "their", "these", "those", "other",
    "can", "will", "not", "only", "all", "each", "two", "one", "three", "show", "shown", "shows",
    "observed", "found", "based", "data", "analysis", "model", "models", "system", "value", "values",
}
TECH_TOKEN_RE = re.compile(r"\b(?:[A-Z]{2,}[A-Za-z0-9\-]*|[A-Z][a-z]?\d+[A-Za-z0-9\-]*|[A-Za-z]+-[A-Za-z0-9\-]+)\b")


def load_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def dump_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def norm_key(value):
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    text = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", text)
    return " ".join(text.split())


def extract_long_form_for_abbr(prefix, abbr):
    """Trim leading clauses before the words matching the abbreviation initials."""
    words = [w for w in re.split(r"[\s]+", prefix.strip()) if w]
    if not words:
        return None
    abbr_letters = [ch.casefold() for ch in abbr if ch.isalnum()]
    if len(abbr_letters) < 2:
        return None
    max_window = min(len(words), len(abbr_letters) + 4)
    best = None
    for start in range(len(words) - 1, max(-1, len(words) - max_window - 1), -1):
        cand_words = words[start:]
        first_word = cand_words[0]
        if first_word[0].casefold() == abbr_letters[0]:
            joined = " ".join(cand_words).strip(" ,;:-")
            # Ensure most abbreviation letters appear in candidate
            cand_low = joined.casefold()
            hits = sum(1 for ch in abbr_letters if ch in cand_low)
            if hits >= max(2, len(abbr_letters) - 1):
                best = joined
                break
    return best


def sentence_snippet(text, start, end, max_len=220):
    left = max(0, text.rfind(".", 0, start) + 1)
    right = text.find(".", end)
    right = len(text) if right == -1 else right + 1
    snippet = text[left:right].strip()
    if len(snippet) > max_len:
        lo = max(0, start - 60)
        hi = min(len(text), end + 100)
        snippet = text[lo:hi].strip()
    return snippet


def analyze_index(index):
    paragraphs = index.get("paragraphs", [])
    sources = index.get("sources", [])
    abbreviations = defaultdict(list)  # abbr -> list of defs
    quantitative_cues = []
    comparative_cues = []
    attribution_cues = []
    term_by_source = defaultdict(lambda: defaultdict(list))  # norm_term -> source_id -> [(surface, pid)]

    for para in paragraphs:
        sid = para["source_id"]
        pid = para["paragraph_id"]
        sec = para.get("section")
        text = para.get("text", "")

        # 1. Abbreviations (English & Chinese long forms, ASCII & full-width parentheses)
        seen_abbr_in_para = set()
        for match in ABBR_RE.finditer(text):
            raw_prefix, abbr = match.group(1), match.group(2)
            if abbr.isdigit() or len(abbr) < 2:
                continue
            long_form = extract_long_form_for_abbr(raw_prefix, abbr)
            if not long_form or len(long_form) <= len(abbr):
                continue
            key_ab = (abbr, norm_key(long_form))
            if key_ab in seen_abbr_in_para:
                continue
            seen_abbr_in_para.add(key_ab)
            quote = sentence_snippet(text, match.start(), match.end())
            abbreviations[abbr].append(
                {
                    "abbreviation": abbr,
                    "long_form": long_form,
                    "normalized_long_form": norm_key(long_form),
                    "source_id": sid,
                    "paragraph_id": pid,
                    "section": sec,
                    "quote": quote,
                }
            )
        for match in ZH_ABBR_RE.finditer(text):
            zh_long, abbr = match.group(1).strip(), match.group(2)
            if abbr.isdigit() or len(abbr) < 2 or len(zh_long) < 2:
                continue
            key_ab = (abbr, norm_key(zh_long))
            if key_ab in seen_abbr_in_para:
                continue
            seen_abbr_in_para.add(key_ab)
            quote = sentence_snippet(text, match.start(), match.end())
            abbreviations[abbr].append(
                {
                    "abbreviation": abbr,
                    "long_form": zh_long,
                    "normalized_long_form": norm_key(zh_long),
                    "source_id": sid,
                    "paragraph_id": pid,
                    "section": sec,
                    "quote": quote,
                }
            )

        # 2. Quantitative cues
        unit_matches = [m.group(0).strip() for m in UNIT_RE.finditer(text)]
        if unit_matches:
            quantitative_cues.append(
                {
                    "source_id": sid,
                    "paragraph_id": pid,
                    "section": sec,
                    "signals": sorted(set(unit_matches))[:12],
                    "preview": text[:240],
                }
            )

        # 3. Comparative / causal / contradiction cues
        comp_matches = [m.group(0).strip().lower() for m in COMPARATIVE_RE.finditer(text)]
        if comp_matches:
            comparative_cues.append(
                {
                    "source_id": sid,
                    "paragraph_id": pid,
                    "section": sec,
                    "signals": sorted(set(comp_matches))[:10],
                    "preview": text[:240],
                }
            )

        # 4. Citation & hedging attribution cues
        cite_matches = [m.group(0).strip() for m in CITATION_RE.finditer(text)]
        hedge_matches = [m.group(0).strip().lower() for m in HEDGE_RE.finditer(text)]
        if cite_matches or hedge_matches:
            attribution_cues.append(
                {
                    "source_id": sid,
                    "paragraph_id": pid,
                    "section": sec,
                    "citation_markers": sorted(set(cite_matches))[:8],
                    "hedge_markers": sorted(set(hedge_matches))[:8],
                    "guidance": (
                        "Verify whether claims in this paragraph are cited_report (secondary) or author_hypothesis (tentative) "
                        "rather than author_result (direct)."
                    ),
                }
            )

        # 5. Cross-paper technical terms
        seen_in_para = set()
        for tok_match in TECH_TOKEN_RE.finditer(text):
            tok = tok_match.group(0)
            nk = norm_key(tok)
            if not nk or len(nk) < 2 or nk in STOPWORDS or nk.isdigit() or nk in seen_in_para:
                continue
            seen_in_para.add(nk)
            term_by_source[nk][sid].append({"surface": tok, "paragraph_id": pid})

    # Detect abbreviation matches vs homonym collisions across sources
    abbr_records = []
    homonym_alerts = []
    cross_paper_abbr_matches = []
    for abbr, defs in sorted(abbreviations.items()):
        abbr_records.extend(defs)
        by_src = defaultdict(set)
        for item in defs:
            by_src[item["source_id"]].add(item["normalized_long_form"])
        if len(by_src) >= 2:
            all_norms = set().union(*by_src.values())
            if len(all_norms) == 1:
                cross_paper_abbr_matches.append(
                    {
                        "abbreviation": abbr,
                        "shared_expansion": defs[0]["long_form"],
                        "sources": sorted(by_src.keys()),
                        "definitions": defs,
                    }
                )
            else:
                # Check if expansions share low token overlap -> likely homonym!
                token_sets = [set(n.split()) for n in all_norms]
                overlap = set.intersection(*token_sets) if token_sets else set()
                union = set.union(*token_sets) if token_sets else set()
                jaccard = len(overlap) / max(len(union), 1)
                if jaccard < 0.5:
                    homonym_alerts.append(
                        {
                            "abbreviation": abbr,
                            "risk": "high_homonym_collision",
                            "expansions_by_source": {s: sorted(v) for s, v in sorted(by_src.items())},
                            "definitions": defs,
                            "recommendation": "Verify definitions carefully; likely distinct entities requiring kept_distinct and identity conflict.",
                        }
                    )
                else:
                    cross_paper_abbr_matches.append(
                        {
                            "abbreviation": abbr,
                            "shared_expansion": "variant_expansions",
                            "expansions_by_source": {s: sorted(v) for s, v in sorted(by_src.items())},
                            "sources": sorted(by_src.keys()),
                            "definitions": defs,
                        }
                    )

    # Cross-paper shared technical terms
    shared_terms = []
    for nk, src_map in sorted(term_by_source.items()):
        if len(src_map) >= 2:
            surfaces = sorted({entry["surface"] for entries in src_map.values() for entry in entries})
            shared_terms.append(
                {
                    "normalized_term": nk,
                    "surface_forms": surfaces[:6],
                    "source_count": len(src_map),
                    "occurrences": {
                        sid: [e["paragraph_id"] for e in entries[:5]]
                        for sid, entries in sorted(src_map.items())
                    },
                }
            )
    shared_terms.sort(key=lambda item: (-item["source_count"], -len(item["normalized_term"]), item["normalized_term"]))

    hints = {
        "source_count": len(sources),
        "paragraph_count": len(paragraphs),
        "abbreviations": abbr_records,
        "cross_paper_abbreviation_matches": cross_paper_abbr_matches,
        "homonym_alerts": homonym_alerts,
        "quantitative_cues": quantitative_cues,
        "comparative_cues": comparative_cues,
        "attribution_cues": attribution_cues,
        "cross_paper_shared_terms": shared_terms[:60],
        "missing_materials": index.get("missing_materials", []),
        "parse_failures": index.get("parse_failures", []),
        "duplicate_conflicts": index.get("duplicate_conflicts", []),
    }
    return hints


def _format_source_passages(src, paras, quant_set, comp_set, cite_set, hedge_set):
    sid = src["source_id"]
    lines = [
        f"# Source `{sid}` — {src.get('title')}",
        "",
        f"- **DOI**: {src.get('doi') or 'not supplied'}",
        f"- **Authors**: {'; '.join(src.get('authors') or []) or 'not supplied'}",
        f"- **Format**: {src.get('format', 'json')} | **Paragraphs**: {src.get('paragraph_count', len(paras))}",
        "",
        "Signal tags: `[NUM]` quantitative metric/unit, `[CMP]` comparison/causality/contrast, `[CITE]` third-party citation marker, `[HEDGE]` hypothesis/uncertainty cue.",
        "",
    ]
    current_sec = None
    for para in paras:
        sec = para.get("section") or "Unspecified Section"
        if sec != current_sec:
            lines.append(f"## {sec}")
            lines.append("")
            current_sec = sec
        pid = para["paragraph_id"]
        tags = []
        if para.get("locator_type") in ("table", "figure", "abstract", "pdf_page"):
            tags.append(f"[{para['locator_type'].upper()}]")
        if (sid, pid) in quant_set:
            tags.append("[NUM]")
        if (sid, pid) in comp_set:
            tags.append("[CMP]")
        if (sid, pid) in cite_set:
            tags.append("[CITE]")
        if (sid, pid) in hedge_set:
            tags.append("[HEDGE]")
        tag_str = (" " + "".join(tags)) if tags else ""
        lines.append(f"- **`[{pid}]`**{tag_str}: {para['text']}")
    lines.append("")
    return "\n".join(lines)


def render_digest_markdown(index, hints, source_files=None):
    source_files = source_files or {}
    lines = ["# Corpus Reading Digest & Extraction Signals", ""]
    lines.append("## 1. Source Registry")
    lines.append("")
    lines.append("| source_id | Format | DOI | Title | Authors | Paragraphs |")
    lines.append("|---|---|---|---|---|---:|")
    for src in index.get("sources", []):
        authors = "; ".join(src.get("authors") or []) or "not supplied"
        lines.append(
            f"| `{src['source_id']}` | {src.get('format', 'json')} | {src.get('doi') or 'not supplied'} | "
            f"{str(src.get('title') or '').replace('|', '/')} | {authors.replace('|', '/')} | {src.get('paragraph_count', 0)} |"
        )
    lines.append("")
    if source_files:
        lines.extend(["Per-source clean reading sheets (recommended for reading one paper at a time):", ""])
        for sid, fpath in sorted(source_files.items()):
            lines.append(f"- `{sid}`: `{fpath}`")
        lines.append("")

    # Alerts block
    alerts = []
    for item in index.get("missing_materials") or []:
        alerts.append(f"- **MISSING MATERIAL**: `{item.get('source_id')}` — {item.get('reason')}")
    for item in index.get("parse_failures") or []:
        alerts.append(f"- **PARSE FAILURE**: `{item.get('path')}` — {item.get('reason')}")
    for item in index.get("duplicate_conflicts") or []:
        alerts.append(
            f"- **SOURCE TEXT CONFLICT**: `{item['source_id']}/{item['paragraph_id']}` has {len(item.get('variants', []))} differing variants (must record `source_conflict`)."
        )
    for item in hints.get("homonym_alerts") or []:
        alerts.append(
            f"- **HOMONYM COLLISION ALERT**: Acronym `{item['abbreviation']}` expands differently across papers: `{json.dumps(item['expansions_by_source'], ensure_ascii=False)}`"
        )
    if alerts:
        lines.extend(["## 2. Critical Alerts (Review Before Extraction)", "", *alerts, ""])

    if hints.get("abbreviations"):
        lines.extend(["## 3. Mined Abbreviation Glossary", "", "| Abbr | Long Form | Source / Paragraph |", "|---|---|---|"])
        for item in hints["abbreviations"][:50]:
            lines.append(
                f"| `{item['abbreviation']}` | {item['long_form'].replace('|', '/')} | `{item['source_id']}/{item['paragraph_id']}` |"
            )
        lines.append("")

    if hints.get("cross_paper_shared_terms"):
        lines.extend(["## 4. Cross-Paper Shared Technical Terms (Top 30)", ""])
        for item in hints["cross_paper_shared_terms"][:30]:
            occ = ", ".join(f"{sid}:[{','.join(pids)}]" for sid, pids in item["occurrences"].items())
            lines.append(f"- **{', '.join(item['surface_forms'])}** — {occ}")
        lines.append("")

    # Signal maps for inline tags
    quant_set = {(c["source_id"], c["paragraph_id"]) for c in hints.get("quantitative_cues", [])}
    comp_set = {(c["source_id"], c["paragraph_id"]) for c in hints.get("comparative_cues", [])}
    cite_set = {
        (c["source_id"], c["paragraph_id"])
        for c in hints.get("attribution_cues", [])
        if c.get("citation_markers")
    }
    hedge_set = {
        (c["source_id"], c["paragraph_id"])
        for c in hints.get("attribution_cues", [])
        if c.get("hedge_markers")
    }

    total_chars = sum(len(p.get("text", "")) for p in index.get("paragraphs", []))
    by_source = defaultdict(list)
    for para in index.get("paragraphs", []):
        by_source[para["source_id"]].append(para)

    if total_chars > 36000 and source_files:
        lines.extend(
            [
                "## 5. High-Signal Passage Index (Full Texts Split Per Source)",
                "",
                f"Total indexed text is {total_chars:,} chars. Read each full paper cleanly in its dedicated per-source sheet above. "
                "Below are paragraphs flagged with `[NUM]`, `[CMP]`, `[CITE]`, `[HEDGE]`, `[TABLE]`, or `[FIGURE]`:",
                "",
            ]
        )
        for src in index.get("sources", []):
            sid = src["source_id"]
            lines.append(f"### Source `{sid}` (`{source_files.get(sid, '')}`)")
            lines.append("")
            for para in by_source.get(sid, []):
                pid = para["paragraph_id"]
                tags = []
                if para.get("locator_type") in ("table", "figure", "abstract", "pdf_page"):
                    tags.append(f"[{para['locator_type'].upper()}]")
                if (sid, pid) in quant_set:
                    tags.append("[NUM]")
                if (sid, pid) in comp_set:
                    tags.append("[CMP]")
                if (sid, pid) in cite_set:
                    tags.append("[CITE]")
                if (sid, pid) in hedge_set:
                    tags.append("[HEDGE]")
                if tags:
                    preview = para["text"][:220] + ("..." if len(para["text"]) > 220 else "")
                    lines.append(f"- **`[{pid}]`** ({para.get('section') or 'Body'}) {''.join(tags)}: {preview}")
            lines.append("")
    else:
        lines.extend(["## 5. Full Indexed Passages (Annotated with Signals)", ""])
        lines.append("Signal tags: `[NUM]` quantitative metric/unit, `[CMP]` comparison/causality/contrast, `[CITE]` third-party citation marker, `[HEDGE]` hypothesis/uncertainty cue.")
        lines.append("")
        for src in index.get("sources", []):
            sid = src["source_id"]
            lines.append(f"### Source `{sid}` — {src.get('title')}")
            lines.append("")
            current_sec = None
            for para in by_source.get(sid, []):
                sec = para.get("section") or "Unspecified Section"
                if sec != current_sec:
                    lines.append(f"#### {sec}")
                    lines.append("")
                    current_sec = sec
                pid = para["paragraph_id"]
                tags = []
                if para.get("locator_type") in ("table", "figure", "abstract", "pdf_page"):
                    tags.append(f"[{para['locator_type'].upper()}]")
                if (sid, pid) in quant_set:
                    tags.append("[NUM]")
                if (sid, pid) in comp_set:
                    tags.append("[CMP]")
                if (sid, pid) in cite_set:
                    tags.append("[CITE]")
                if (sid, pid) in hedge_set:
                    tags.append("[HEDGE]")
                tag_str = (" " + "".join(tags)) if tags else ""
                lines.append(f"- **`[{pid}]`**{tag_str}: {para['text']}")
            lines.append("")

    return "\n".join(lines)


def write_per_source_sheets(index, hints, sources_dir):
    sources_dir = Path(sources_dir)
    sources_dir.mkdir(parents=True, exist_ok=True)
    quant_set = {(c["source_id"], c["paragraph_id"]) for c in hints.get("quantitative_cues", [])}
    comp_set = {(c["source_id"], c["paragraph_id"]) for c in hints.get("comparative_cues", [])}
    cite_set = {(c["source_id"], c["paragraph_id"]) for c in hints.get("attribution_cues", []) if c.get("citation_markers")}
    hedge_set = {(c["source_id"], c["paragraph_id"]) for c in hints.get("attribution_cues", []) if c.get("hedge_markers")}
    by_source = defaultdict(list)
    for para in index.get("paragraphs", []):
        by_source[para["source_id"]].append(para)
    written = {}
    for src in index.get("sources", []):
        sid = src["source_id"]
        safe_sid = re.sub(r"[^A-Za-z0-9._-]+", "_", sid)
        out_path = sources_dir / f"source-{safe_sid}.md"
        out_path.write_text(
            _format_source_passages(src, by_source.get(sid, []), quant_set, comp_set, cite_set, hedge_set),
            encoding="utf-8",
            newline="\n",
        )
        written[sid] = str(out_path.resolve())
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", required=True, help="Path to material-index.json")
    parser.add_argument("--hints-output", required=True, help="Output path for extraction-hints.json")
    parser.add_argument("--digest-output", required=True, help="Output path for corpus-digest.md")
    parser.add_argument("--sources-dir", help="Optional directory to emit clean per-source Markdown reading sheets")
    args = parser.parse_args()

    index = load_json(args.index)
    hints = analyze_index(index)
    dump_json(args.hints_output, hints)
    source_files = write_per_source_sheets(index, hints, args.sources_dir) if args.sources_dir else {}
    digest_path = Path(args.digest_output)
    digest_path.parent.mkdir(parents=True, exist_ok=True)
    digest_path.write_text(render_digest_markdown(index, hints, source_files=source_files), encoding="utf-8", newline="\n")

    print(
        json.dumps(
            {
                "status": "success",
                "hints_output": str(Path(args.hints_output).resolve()),
                "digest_output": str(digest_path.resolve()),
                "source_sheets": source_files,
                "abbreviations": len(hints["abbreviations"]),
                "homonym_alerts": len(hints["homonym_alerts"]),
                "quantitative_cues": len(hints["quantitative_cues"]),
                "comparative_cues": len(hints["comparative_cues"]),
                "attribution_cues": len(hints["attribution_cues"]),
                "cross_paper_shared_terms": len(hints["cross_paper_shared_terms"]),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
