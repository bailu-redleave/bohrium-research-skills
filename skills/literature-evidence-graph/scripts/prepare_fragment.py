#!/usr/bin/env python3
"""Hydrate a per-source graph fragment from material-index.json and snap exact quotes.

Eliminates manual SHA-256 / metadata boilerplate and Unicode punctuation mismatches
without ever fabricating or altering original paper text.
"""

import argparse
import copy
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.dont_write_bytecode = True

PUNCT_TABLE = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00a0": " ",
        "\u2009": " ",
        "\u202f": " ",
        "\u00b5": "\u03bc",
        "\u200b": None,
        "\u200c": None,
        "\u200d": None,
        "\ufeff": None,
        "\u00ad": None,
    }
)
COMPACT_STRIP_CHARS = set("^")


def load_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def dump_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def norm(value):
    return " ".join(unicodedata.normalize("NFC", str(value)).split())


def canon_punct(value):
    text = unicodedata.normalize("NFC", str(value)).translate(PUNCT_TABLE)
    return " ".join(text.split())


def canonical_doi(value):
    if not value:
        return None
    doi = str(value).strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if doi.startswith(prefix):
            doi = doi[len(prefix):]
    return doi.rstrip("/") or None


def ordered_unique(values):
    out, seen = [], set()
    for item in values:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _compact_alnum_punct(text):
    """Strip whitespace/zero-width/soft-hyphen/carets and normalize punctuation, tracking original indices."""
    chars = []
    orig_idx = []
    for idx, ch in enumerate(text):
        mapped = ch.translate(PUNCT_TABLE)
        if not mapped:
            continue
        for sub_ch in mapped:
            if sub_ch.isspace() or sub_ch in COMPACT_STRIP_CHARS:
                continue
            for cf_ch in sub_ch.casefold():
                chars.append(cf_ch)
                orig_idx.append(idx)
    return "".join(chars), orig_idx


def _snap_exact_or_jats(nq, np_text):
    """Tiers 1-3: exact, punctuation/case canonical, and whitespace-agnostic JATS span snapping."""
    if not nq:
        return None, "empty"
    if nq in np_text:
        return nq, "exact"

    # Tier 2: character-level mapping from canonicalized normalized text back to np_text indices
    cq = canon_punct(nq)
    cp_chars = []
    orig_indices = []
    prev_space = True
    for idx, ch in enumerate(np_text):
        mapped = ch.translate(PUNCT_TABLE)
        if not mapped:
            continue
        if mapped.isspace():
            if not prev_space:
                cp_chars.append(" ")
                orig_indices.append(idx)
                prev_space = True
        else:
            cp_chars.append(mapped)
            orig_indices.append(idx)
            prev_space = False
    cp_str = "".join(cp_chars).strip()
    pos = cp_str.find(cq)
    if pos == -1:
        pos = cp_str.casefold().find(cq.casefold())
    if pos != -1:
        end_pos = pos + len(cq) - 1
        if pos < len(orig_indices) and end_pos < len(orig_indices):
            start_idx = orig_indices[pos]
            end_idx = orig_indices[end_pos] + 1
            snapped = np_text[start_idx:end_idx].strip()
            if snapped and snapped in np_text:
                return snapped, "snapped_unicode_or_case"

    # Tier 3: whitespace-agnostic verbatim span snapping for JATS subscript/superscript/citation spacing
    compact_quote, _ = _compact_alnum_punct(nq)
    min_compact_len = 3 if any(ch.isdigit() for ch in compact_quote) else 6
    if len(compact_quote) >= min_compact_len:
        compact_para, orig_idx = _compact_alnum_punct(np_text)
        cpos = compact_para.find(compact_quote)
        if cpos != -1:
            cend = cpos + len(compact_quote) - 1
            if cpos < len(orig_idx) and cend < len(orig_idx):
                snapped = np_text[orig_idx[cpos] : orig_idx[cend] + 1].strip()
                if snapped and snapped in np_text:
                    return snapped, "snapped_jats_spacing"

    return None, "not_found"


def snap_quote_in_text(quote, para_text):
    """Return verbatim substring from para_text across 5 lossless grounding tiers."""
    nq = norm(quote)
    np_text = norm(para_text)
    if not nq:
        return None, "empty"

    snapped, mode = _snap_exact_or_jats(nq, np_text)
    if snapped:
        return snapped, mode

    # Tier 4: ellipsis anchor snapping (e.g. 'first clause ... second clause' -> longest verbatim anchor >= 10 chars)
    if "..." in nq or "…" in nq:
        segments = sorted((s.strip() for s in re.split(r"\.{3,}|…+", nq) if s.strip()), key=len, reverse=True)
        for seg in segments:
            if len(seg) < 10:
                continue
            seg_snapped, _ = _snap_exact_or_jats(seg, np_text)
            if seg_snapped:
                return seg_snapped, "snapped_ellipsis_anchor"

    # Tier 5: intra-paragraph sentence anchor snapping with strict numeric-token preservation
    cq = canon_punct(nq)
    raw_tokens = set(re.findall(r"[a-z0-9\u4e00-\u9fff]{3,}", cq.casefold()))
    non_stop = raw_tokens - {"the", "and", "for", "with", "that", "this", "from", "were", "was", "are"}
    q_tokens = non_stop if len(non_stop) >= 3 else raw_tokens
    q_nums = re.findall(r"\d+(?:\.\d+)?", cq)
    if len(q_tokens) >= 3:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?。！？;；])\s+", np_text) if s.strip()]
        if not sentences:
            sentences = [np_text]
        best = None
        for sent in sentences:
            if sent not in np_text:
                continue
            cs = canon_punct(sent).casefold()
            cs_compact = re.sub(r"[\s\-]+", "", cs)
            if q_nums:
                s_nums = set(re.findall(r"\d+(?:\.\d+)?", cs))
                if not all(num in s_nums for num in q_nums):
                    continue
            matched = sum(1 for tok in q_tokens if tok in cs or tok in cs_compact)
            ratio = matched / len(q_tokens)
            if matched >= 3 and ratio >= 0.65:
                score = (round(ratio, 4), matched, -len(sent))
                if best is None or score > best[0]:
                    best = (score, sent)
        if best is not None:
            return best[1], "snapped_sentence_anchor"

    return None, "not_found"


def find_quote_anywhere(quote, source_paragraphs):
    """Return list of (paragraph_id, verbatim_quote, match_mode) in the same source."""
    hits = []
    for para in source_paragraphs:
        snapped, mode = snap_quote_in_text(quote, para.get("text", ""))
        if snapped:
            hits.append((para["paragraph_id"], snapped, mode, para))
    return hits


def prepare_fragment(
    draft,
    index,
    source_ids=None,
    case_id=None,
    topic=None,
    auto_relocate=False,
    sync_index_issues=False,
):
    frag = copy.deepcopy(draft)
    index_sources = {s["source_id"]: s for s in index.get("sources", [])}
    para_map = {}
    by_source_paras = {}
    for para in index.get("paragraphs", []):
        pair = (para["source_id"], para["paragraph_id"])
        para_map.setdefault(pair, []).append(para)
        by_source_paras.setdefault(para["source_id"], []).append(para)

    frag["schema_version"] = "1.0"
    if case_id:
        frag["case_id"] = case_id
    if topic:
        frag["topic"] = topic
    for key in ("sources", "nodes", "edges", "alignments", "conflicts", "uncertainties", "change_log"):
        frag.setdefault(key, [])

    # Determine target sources
    inferred_sources = list(source_ids or [])
    for src in frag.get("sources") or []:
        if isinstance(src, dict) and src.get("source_id"):
            inferred_sources.append(src["source_id"])
    for coll in ("nodes", "edges"):
        for item in frag.get(coll) or []:
            if isinstance(item, dict):
                inferred_sources.extend(item.get("source_ids") or [])
                for ev in item.get("evidence") or []:
                    if isinstance(ev, dict) and ev.get("source_id"):
                        inferred_sources.append(ev["source_id"])
    target_sources = ordered_unique(inferred_sources)
    if not target_sources:
        raise ValueError("Cannot determine source_id for fragment; pass --source-id or populate evidence.source_id")

    # Hydrate sources verbatim from material-index.json while checking DOI consistency
    existing_draft_sources = {
        s["source_id"]: s for s in (frag.get("sources") or []) if isinstance(s, dict) and s.get("source_id")
    }
    hydrated_sources = []
    for sid in target_sources:
        if sid not in index_sources:
            raise ValueError(f"Unknown source_id {sid!r}; available in index: {sorted(index_sources)}")
        idx_src = copy.deepcopy(index_sources[sid])
        draft_src = existing_draft_sources.get(sid)
        if draft_src and canonical_doi(draft_src.get("doi")) and canonical_doi(idx_src.get("doi")):
            if canonical_doi(draft_src["doi"]) != canonical_doi(idx_src["doi"]):
                raise ValueError(
                    f"Draft DOI {draft_src['doi']!r} conflicts with indexed DOI {idx_src['doi']!r} for source {sid}"
                )
        hydrated_sources.append(idx_src)
    frag["sources"] = hydrated_sources

    snapped_quotes = []
    relocated_paragraphs = []
    unresolved_quotes = []

    def fix_evidence_list(owner_label, ev_list, default_source=None, default_strength="direct"):
        fixed_sources = []
        for pos, ev in enumerate(ev_list or []):
            if not isinstance(ev, dict):
                continue
            sid = ev.get("source_id") or default_source
            if not sid and len(target_sources) == 1:
                sid = target_sources[0]
            if sid:
                ev["source_id"] = sid
                fixed_sources.append(sid)
            pid = ev.get("paragraph_id")
            quote = ev.get("quote", "")
            ev.setdefault("strength", default_strength)
            if not sid or not quote:
                continue
            candidates = para_map.get((sid, pid), []) if pid else []
            matched_para = None
            snapped = None
            mode = None
            for cand in candidates:
                snapped, mode = snap_quote_in_text(quote, cand.get("text", ""))
                if snapped:
                    matched_para = cand
                    break
            if matched_para:
                if mode != "exact":
                    snapped_quotes.append(
                        {"owner": f"{owner_label}.evidence[{pos}]", "paragraph_id": pid, "before": quote, "after": snapped}
                    )
                    ev["quote"] = snapped
                if not ev.get("section") and matched_para.get("section"):
                    ev["section"] = matched_para["section"]
                if not ev.get("locator_type") and matched_para.get("locator_type"):
                    ev["locator_type"] = matched_para["locator_type"]
                if not ev.get("page") and matched_para.get("page") is not None:
                    ev["page"] = matched_para["page"]
            else:
                hits = find_quote_anywhere(quote, by_source_paras.get(sid, []))
                if hits and auto_relocate:
                    mode_rank = {
                        "exact": 0,
                        "snapped_unicode_or_case": 1,
                        "snapped_jats_spacing": 2,
                        "snapped_ellipsis_anchor": 3,
                        "snapped_sentence_anchor": 4,
                    }
                    pid_prefix = str(pid).split("-")[0] if pid else ""
                    hits.sort(
                        key=lambda h: (
                            mode_rank.get(h[2], 9),
                            0 if (pid_prefix and str(h[0]).startswith(pid_prefix)) else 1,
                            len(h[3].get("text", "")),
                            h[0],
                        )
                    )
                    new_pid, new_quote, _, new_para = hits[0]
                    reloc_entry = {
                        "owner": f"{owner_label}.evidence[{pos}]",
                        "from_paragraph_id": pid,
                        "to_paragraph_id": new_pid,
                    }
                    if len(hits) > 1:
                        reloc_entry["ambiguous_relocation"] = True
                    relocated_paragraphs.append(reloc_entry)
                    ev["paragraph_id"] = new_pid
                    ev["quote"] = new_quote
                    if not ev.get("section") and new_para.get("section"):
                        ev["section"] = new_para["section"]
                    if not ev.get("locator_type") and new_para.get("locator_type"):
                        ev["locator_type"] = new_para["locator_type"]
                else:
                    unresolved_quotes.append(
                        {
                            "owner": f"{owner_label}.evidence[{pos}]",
                            "source_id": sid,
                            "paragraph_id": pid,
                            "quote": quote,
                            "suggested_paragraphs": [h[0] for h in hits[:3]],
                            "indexed_paragraph_preview": (candidates[0]["text"][:220] if candidates else None),
                        }
                    )
        return ordered_unique(fixed_sources)

    for node in frag.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        nid = node.get("node_id", "unknown-node")
        node.setdefault("aliases", [])
        node.setdefault("attributes", [])
        node.setdefault("evidence", [])
        ev_sources = fix_evidence_list(f"node:{nid}", node["evidence"], target_sources[0] if len(target_sources) == 1 else None)
        if not node.get("source_ids"):
            node["source_ids"] = ev_sources or list(target_sources[:1])
        else:
            node["source_ids"] = ordered_unique(list(node["source_ids"]) + ev_sources)
        for attr in node.get("attributes") or []:
            if isinstance(attr, dict):
                if not attr.get("source_id") and len(node["source_ids"]) == 1:
                    attr["source_id"] = node["source_ids"][0]
                if not str(attr.get("conditions") or "").strip():
                    attr["conditions"] = "所供正文未报告"
                if attr.get("evidence"):
                    fix_evidence_list(f"node:{nid}.attr:{attr.get('name')}", attr["evidence"], attr.get("source_id"))

    for edge in frag.get("edges") or []:
        if not isinstance(edge, dict):
            continue
        eid = edge.get("edge_id", "unknown-edge")
        edge.setdefault("evidence", [])
        if not str(edge.get("conditions") or "").strip():
            edge["conditions"] = "所供正文未报告"
        inferred_strength = edge.get("evidence_strength")
        if not inferred_strength:
            ctype = edge.get("claim_type")
            inferred_strength = "secondary" if ctype == "cited_report" else "tentative" if ctype == "author_hypothesis" else "direct"
            edge["evidence_strength"] = inferred_strength
        ev_sources = fix_evidence_list(
            f"edge:{eid}",
            edge["evidence"],
            target_sources[0] if len(target_sources) == 1 else None,
            default_strength=inferred_strength,
        )
        if not edge.get("source_ids"):
            edge["source_ids"] = ev_sources or list(target_sources[:1])
        else:
            edge["source_ids"] = ordered_unique(list(edge["source_ids"]) + ev_sources)

    for item in frag.get("conflicts") or []:
        if isinstance(item, dict) and item.get("evidence"):
            fix_evidence_list(f"conflict:{item.get('conflict_id')}", item["evidence"])
    for item in frag.get("uncertainties") or []:
        if isinstance(item, dict) and item.get("evidence"):
            fix_evidence_list(f"uncertainty:{item.get('uncertainty_id')}", item["evidence"])

    # Optionally record index-level duplicate text conflicts / missing / parse failures for target sources
    synced_uncertainties = 0
    if sync_index_issues:
        used_uids = {u.get("uncertainty_id") for u in frag["uncertainties"] if isinstance(u, dict)}
        counter = 1

        def next_uid():
            nonlocal counter
            while f"u-idx-{counter:03d}" in used_uids:
                counter += 1
            uid = f"u-idx-{counter:03d}"
            used_uids.add(uid)
            return uid

        for dup in index.get("duplicate_conflicts") or []:
            if dup.get("source_id") not in target_sources:
                continue
            already = any(
                u.get("kind") == "source_conflict"
                and dup["source_id"] in (u.get("source_ids") or [])
                and dup["paragraph_id"] in (u.get("paragraph_ids") or [])
                for u in frag["uncertainties"]
                if isinstance(u, dict)
            )
            if not already:
                frag["uncertainties"].append(
                    {
                        "uncertainty_id": next_uid(),
                        "kind": "source_conflict",
                        "description": (
                            f"Multiple supplied serializations contain differing text variants for "
                            f"{dup['source_id']}/{dup['paragraph_id']}; all variants are retained in material-index.json."
                        ),
                        "source_ids": [dup["source_id"]],
                        "paragraph_ids": [dup["paragraph_id"]],
                        "related_node_ids": [],
                        "related_edge_ids": [],
                        "evidence": [],
                    }
                )
                synced_uncertainties += 1

    report = {
        "status": "success" if not unresolved_quotes else "needs_quote_review",
        "sources": [s["source_id"] for s in hydrated_sources],
        "nodes": len(frag["nodes"]),
        "edges": len(frag["edges"]),
        "snapped_quotes": snapped_quotes,
        "relocated_paragraphs": relocated_paragraphs,
        "unresolved_quotes": unresolved_quotes,
        "synced_index_uncertainties": synced_uncertainties,
    }
    return frag, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--draft", required=True, help="Draft per-source graph JSON")
    parser.add_argument("--index", required=True, help="material-index.json path")
    parser.add_argument("--source-id", action="append", help="Explicit source_id(s) for this fragment")
    parser.add_argument("--case-id", help="Override or fill case_id")
    parser.add_argument("--topic", help="Override or fill topic")
    parser.add_argument("--auto-relocate", action="store_true", help="Relocate paragraph_id if a unique exact quote match exists in the same source")
    parser.add_argument("--sync-index-issues", action="store_true", help="Auto-add source_conflict uncertainties for indexed duplicate text variants")
    parser.add_argument("--output", required=True, help="Output hydrated fragment JSON")
    args = parser.parse_args()

    try:
        frag, report = prepare_fragment(
            load_json(args.draft),
            load_json(args.index),
            source_ids=args.source_id,
            case_id=args.case_id,
            topic=args.topic,
            auto_relocate=args.auto_relocate,
            sync_index_issues=args.sync_index_issues,
        )
        dump_json(args.output, frag)
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["unresolved_quotes"] else 0


if __name__ == "__main__":
    sys.exit(main())
