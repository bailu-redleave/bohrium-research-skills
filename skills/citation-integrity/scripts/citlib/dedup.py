#!/usr/bin/env python3
"""Explainable multi-signal deduplication and canonical record merger ('收得净').

Handles:
- Exact DOI (with title compatibility & bilingual CJK-Latin recognition)
- Exact arXiv ID / PMID / ISBN
- Exact title + year + first-author (with full given-name homonym guard)
- Preprint vs Published version detection (arXiv / bioRxiv / medRxiv / SSRN / ChinaXiv <-> Journal/Conference)
- Conference vs Journal extended version flagging
- Bilingual CJK <-> English duplicate detection (same DOI OR same year + volume + start_page + surname pinyin)
- Clique verification (no transitive bridging across missing fields or conflicting pairs)
- Canonical record merging preserving all provenance IDs, alternate titles, and field conflicts
"""

from __future__ import annotations

import difflib
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .common import (
    CitationToolError,
    alnum_norm,
    authors_compatible,
    title_tokens,
)


def title_similarity(left: Dict[str, object], right: Dict[str, object]) -> float:
    a = str(left.get("title_normalized") or "")
    b = str(right.get("title_normalized") or "")
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def token_jaccard(left: Dict[str, object], right: Dict[str, object]) -> float:
    ta = title_tokens(str(left.get("title") or ""))
    tb = title_tokens(str(right.get("title") or ""))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def title_containment(left: Dict[str, object], right: Dict[str, object]) -> bool:
    """Detect subtitle additions/omissions where shorter normalized title is a clear prefix/substring."""
    a = str(left.get("title_normalized") or "")
    b = str(right.get("title_normalized") or "")
    if not a or not b:
        return False
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    return len(shorter) >= 18 and shorter in longer and (len(shorter) / len(longer)) >= 0.55


def author_list_overlap(left: Dict[str, object], right: Dict[str, object]) -> float:
    la = left.get("authors") or []
    ra = right.get("authors") or []
    if not la or not ra:
        return 0.0
    matched = 0
    for a in la:
        if any(authors_compatible(a, b)[0] for b in ra):
            matched += 1
    return matched / max(len(la), len(ra))


def record_conflicts(left: Dict[str, object], right: Dict[str, object], bilingual: bool = False) -> Dict[str, List[object]]:
    conflicts: Dict[str, List[object]] = {}
    for field in ("title", "doi", "year", "first_author", "container", "volume", "pages"):
        a = str(left.get(field) or "")
        b = str(right.get(field) or "")
        if not a or not b or a == b:
            continue
        if field == "title":
            if bilingual or title_similarity(left, right) >= 0.90:
                continue
        if field == "first_author":
            la = left.get("authors") or []
            ra = right.get("authors") or []
            if la and ra and authors_compatible(la[0], ra[0])[0]:
                continue
        if field == "container":
            if bilingual or alnum_norm(a) == alnum_norm(b):
                continue
        if field == "pages":
            # Same start page (e.g. "512" vs "512-520") is refinement, not conflict.
            ps_a, ps_b = str(left.get("page_start") or ""), str(right.get("page_start") or "")
            if ps_a and ps_b and ps_a == ps_b and (not left.get("page_end") or not right.get("page_end")):
                continue
        conflicts[field] = [a, b]
    return conflicts


def _year_delta(left: Dict[str, object], right: Dict[str, object]) -> Optional[int]:
    ya, yb = str(left.get("year") or ""), str(right.get("year") or "")
    if ya.isdigit() and yb.isdigit():
        return abs(int(ya) - int(yb))
    return None


def classify_pair(left: Dict[str, object], right: Dict[str, object]) -> Optional[Dict[str, object]]:
    """Evaluate a pair of records and return a structured duplicate/review classification or None."""
    a = str(left["record_id"])
    b = str(right["record_id"])
    same_doi = bool(left.get("doi") and left["doi"] == right.get("doi"))
    same_arxiv = bool(left.get("arxiv_id") and left["arxiv_id"] == right.get("arxiv_id"))
    same_pmid = bool(left.get("pmid") and left["pmid"] == right.get("pmid"))
    same_title = bool(left.get("title_normalized") and left["title_normalized"] == right.get("title_normalized"))
    same_year = bool(left.get("year") and left["year"] == right.get("year"))
    yr_delta = _year_delta(left, right)

    la = left.get("authors") or []
    ra = right.get("authors") or []
    first_ok, first_why = authors_compatible(la[0], ra[0]) if (la and ra) else (False, "missing_author")
    auth_overlap = author_list_overlap(left, right)

    lang_a, lang_b = str(left.get("language") or ""), str(right.get("language") or "")
    is_bilingual = bool({lang_a, lang_b} == {"zh", "en"})
    pre_a, pre_b = bool(left.get("is_preprint")), bool(right.get("is_preprint"))
    is_preprint_pair = pre_a != pre_b
    type_a, type_b = str(left.get("entry_type_canonical") or ""), str(right.get("entry_type_canonical") or "")
    is_conf_vs_journal = ({type_a, type_b} == {"inproceedings", "article"}) and not is_preprint_pair

    same_vol_page = bool(
        same_year
        and left.get("volume") and left["volume"] == right.get("volume")
        and left.get("page_start") and left["page_start"] == right.get("page_start")
    )

    # Fast skip if no signal at all
    if not (same_doi or same_arxiv or same_pmid or same_title or same_year or first_ok or same_vol_page or is_preprint_pair):
        return None

    sim = title_similarity(left, right)
    jacc = token_jaccard(left, right)
    contained = title_containment(left, right)
    high_title = same_title or sim >= 0.88 or jacc >= 0.78 or contained
    conflicts = record_conflicts(left, right, bilingual=is_bilingual)

    decision = ""
    rule = ""
    category = ""
    rationale = ""

    # 1. Exact DOI
    if same_doi:
        if is_bilingual:
            # Same DOI, one Chinese + one English title -> bilingual duplicate of the exact same paper!
            non_lang_conflicts = {k: v for k, v in conflicts.items() if k not in {"title", "container", "first_author"}}
            if not non_lang_conflicts and (first_ok or same_year or same_vol_page):
                decision = "needs_review"
                rule = "bilingual_same_doi"
                category = "bilingual_duplicate"
                rationale = (
                    f"Exact DOI match ({left['doi']}) across Chinese and English records; "
                    f"confirm preferred display language and retain alternate title."
                )
            else:
                decision = "needs_review"
                rule = "exact_doi_bilingual_with_conflict"
                category = "metadata_conflict"
                rationale = f"Exact DOI ({left['doi']}) across CJK/Latin records with additional field differences."
        elif left.get("title_normalized") and right.get("title_normalized") and sim < 0.75 and not contained:
            decision = "needs_review"
            rule = "exact_doi_but_title_conflict"
            category = "metadata_conflict"
            rationale = f"Identical DOI ({left['doi']}) attached to dissimilar titles (sim={sim:.2f}); possible misassigned DOI."
        elif conflicts:
            decision = "needs_review"
            rule = "exact_doi_but_metadata_conflict"
            category = "metadata_conflict"
            rationale = f"Identical DOI ({left['doi']}) with conflicting fields: {', '.join(sorted(conflicts))}."
        else:
            decision = "auto_merge"
            rule = "exact_doi_title_consistent"
            category = "exact_duplicate"
            rationale = f"Identical normalized DOI ({left['doi']}), compatible title (sim={sim:.2f}), and zero field conflicts."

    # 2. Exact arXiv ID or PMID
    elif same_arxiv:
        if is_preprint_pair:
            decision = "needs_review"
            rule = "preprint_vs_published_same_arxiv"
            category = "preprint_vs_published"
            rationale = f"Shared arXiv ID ({left['arxiv_id']}) linking preprint and published version; prefer published version while preserving arXiv ID."
        elif sim >= 0.80 or not left.get("title_normalized") or not right.get("title_normalized"):
            if conflicts and any(k not in {"year", "container"} for k in conflicts):
                decision = "needs_review"
                rule = "exact_arxiv_with_conflict"
                category = "metadata_conflict"
                rationale = f"Shared arXiv ID ({left['arxiv_id']}) with metadata conflicts: {', '.join(sorted(conflicts))}."
            else:
                decision = "auto_merge"
                rule = "exact_arxiv_consistent"
                category = "exact_duplicate"
                rationale = f"Identical arXiv ID ({left['arxiv_id']}) and compatible metadata."
        else:
            decision = "needs_review"
            rule = "exact_arxiv_title_conflict"
            category = "metadata_conflict"
            rationale = f"Identical arXiv ID ({left['arxiv_id']}) but dissimilar titles (sim={sim:.2f})."

    elif same_pmid:
        if sim >= 0.85 and not conflicts:
            decision = "auto_merge"
            rule = "exact_pmid_consistent"
            category = "exact_duplicate"
            rationale = f"Identical PMID ({left['pmid']}) with consistent title and metadata."
        else:
            decision = "needs_review"
            rule = "exact_pmid_needs_review"
            category = "metadata_conflict" if sim < 0.75 else "version_or_export_diff"
            rationale = f"Identical PMID ({left['pmid']}) with title_sim={sim:.2f} or field differences."

    # 3. Preprint vs Published (different DOIs/venues, high title & author overlap, year delta <= 2)
    elif is_preprint_pair and high_title and (first_ok or auth_overlap >= 0.50) and (yr_delta is None or yr_delta <= 2):
        decision = "needs_review"
        rule = "preprint_vs_published_title_author"
        category = "preprint_vs_published"
        rationale = (
            f"Preprint vs published candidate: title_sim={sim:.2f}, author_overlap={auth_overlap:.2f}, "
            f"year_delta={yr_delta}; verify equivalence, adopt published version, and retain preprint identifier."
        )

    # 4. Conference vs Journal extended version
    elif is_conf_vs_journal and high_title and (first_ok or auth_overlap >= 0.50) and (yr_delta is None or yr_delta <= 3):
        decision = "needs_review"
        rule = "conference_vs_journal_candidate"
        category = "conference_vs_journal"
        rationale = (
            f"Conference vs journal version candidate (title_sim={sim:.2f}, author_overlap={auth_overlap:.2f}); "
            f"default is keep distinct unless task confirms identical content."
        )

    # 5. Bilingual CJK <-> English without DOI (same year + volume + start_page + pinyin surname match)
    elif is_bilingual and same_vol_page and first_ok:
        decision = "needs_review"
        rule = "bilingual_vol_page_pinyin_match"
        category = "bilingual_duplicate"
        rationale = (
            f"Bilingual CJK/Latin candidate matching year ({left['year']}), volume ({left['volume']}), "
            f"start page ({left['page_start']}), and first-author surname ({first_why}); verify same paper."
        )

    # 6. Exact Title + Same Year + Compatible First Author (with homonym guard!)
    elif same_title and same_year and first_ok:
        if first_why == "surname_match_missing_given":
            decision = "needs_review"
            rule = "exact_title_year_partial_author"
            category = "identity_review"
            rationale = "Exact title & year, but given name is missing on one record; verify author identity."
        elif conflicts:
            decision = "needs_review"
            rule = "exact_title_identity_but_metadata_conflict"
            category = "metadata_conflict"
            rationale = f"Exact title, year, and first author, but conflicting fields: {', '.join(sorted(conflicts))}."
        else:
            decision = "auto_merge"
            rule = "exact_title_year_first_author"
            category = "exact_duplicate"
            rationale = f"Exact normalized title, identical year ({left['year']}), compatible first author ({first_why}), and no conflicts."

    # 7. Exact title alone (missing or different year/author)
    elif same_title:
        decision = "needs_review"
        rule = "exact_title_but_year_or_author_differs"
        category = "identity_review"
        rationale = f"Identical title, but year or first author differs/missing (first_author: {first_why}, year_delta={yr_delta})."

    # 8. High fuzzy title similarity + year or author signal
    elif (sim >= 0.90 or (jacc >= 0.80 and sim >= 0.82) or contained) and (first_ok or same_year or auth_overlap >= 0.50):
        decision = "needs_review"
        rule = "similar_title_requires_identity_review"
        category = "fuzzy_duplicate"
        rationale = f"High title similarity (sim={sim:.2f}, jaccard={jacc:.2f}, author={first_why}); verify before merging."

    if not decision:
        return None

    return {
        "record_ids": [a, b],
        "source_ids": [left["source_id"], right["source_id"]],
        "keys": [left["key"], right["key"]],
        "decision": decision,
        "category": category,
        "rule": rule,
        "rationale": rationale,
        "signals": {
            "same_doi": same_doi,
            "same_arxiv": same_arxiv,
            "same_pmid": same_pmid,
            "title_similarity": round(sim, 4),
            "title_jaccard": round(jacc, 4),
            "title_containment": contained,
            "first_author_check": first_why,
            "author_overlap": round(auth_overlap, 4),
            "year_delta": yr_delta,
            "same_vol_page": same_vol_page,
            "is_bilingual": is_bilingual,
            "is_preprint_pair": is_preprint_pair,
            "is_conf_vs_journal": is_conf_vs_journal,
        },
        "titles": [left["title"], right["title"]],
        "dois": [left["doi"], right["doi"]],
        "years": [left["year"], right["year"]],
        "containers": [left["container"], right["container"]],
        "conflicts": conflicts,
    }


def duplicate_analysis(records: Sequence[Dict[str, object]]) -> Dict[str, object]:
    """Run pairwise explainable duplicate detection with strict clique verification for auto-clusters."""
    parent = {str(r["record_id"]): str(r["record_id"]) for r in records}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x: str, y: str) -> None:
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[max(rx, ry)] = min(rx, ry)

    auto_pairs: List[Dict[str, object]] = []
    auto_edge_set: Set[Tuple[str, str]] = set()
    review_pairs: List[Dict[str, object]] = []

    for i, left in enumerate(records):
        for right in records[i + 1 :]:
            res = classify_pair(left, right)
            if not res:
                continue
            a, b = res["record_ids"]
            pair_key = (min(a, b), max(a, b))
            if res["decision"] == "auto_merge":
                auto_pairs.append(res)
                auto_edge_set.add(pair_key)
                union(a, b)
            else:
                review_pairs.append(res)

    # Also build connected components over auto edges, then verify CLIQUE property!
    # Every pair inside an automatic_cluster MUST be an auto_merge edge (no transitive bridging!).
    groups: Dict[str, List[str]] = {}
    for rec in records:
        rid = str(rec["record_id"])
        groups.setdefault(find(rid), []).append(rid)

    rec_by_id = {str(r["record_id"]): r for r in records}
    automatic_clusters: List[Dict[str, object]] = []
    review_clusters: List[Dict[str, object]] = []

    for members in groups.values():
        if len(members) <= 1:
            continue
        members = sorted(members)
        member_set = set(members)
        internal_review = [p for p in review_pairs if set(p["record_ids"]).issubset(member_set)]
        # Verify complete clique of auto edges
        all_pairs_auto = all(
            (members[i], members[j]) in auto_edge_set
            for i in range(len(members))
            for j in range(i + 1, len(members))
        )
        work_id = f"work-{members[0]}"
        if internal_review or not all_pairs_auto:
            review_clusters.append({
                "work_id": work_id,
                "member_record_ids": members,
                "member_source_ids": [rec_by_id[m]["source_id"] for m in members],
                "decision": "needs_review",
                "reason": (
                    "cluster_contains_internal_conflict"
                    if internal_review
                    else "cluster_not_pairwise_clique_no_transitive_bridging"
                ),
                "internal_review_pairs": internal_review,
            })
        else:
            preferred = choose_canonical_record([rec_by_id[m] for m in members])
            automatic_clusters.append({
                "work_id": work_id,
                "member_record_ids": members,
                "member_source_ids": [rec_by_id[m]["source_id"] for m in members],
                "recommended_primary_record_id": preferred["record_id"],
                "recommended_primary_key": preferred["key"],
                "decision": "merge_candidates_verified_by_rule",
            })

    automatic_clusters.sort(key=lambda c: str(c["work_id"]))
    review_clusters.sort(key=lambda c: str(c["work_id"]))
    review_pairs.sort(key=lambda p: tuple(p["record_ids"]))

    return {
        "summary": {
            "total_records": len(records),
            "automatic_cluster_count": len(automatic_clusters),
            "review_cluster_count": len(review_clusters),
            "review_candidate_pairs": len(review_pairs),
            "bilingual_candidates": sum(1 for p in review_pairs if p["category"] == "bilingual_duplicate"),
            "preprint_vs_published_candidates": sum(1 for p in review_pairs if p["category"] == "preprint_vs_published"),
            "conference_vs_journal_candidates": sum(1 for p in review_pairs if p["category"] == "conference_vs_journal"),
            "metadata_conflict_pairs": sum(1 for p in review_pairs if p["category"] == "metadata_conflict"),
        },
        "automatic_pairs": auto_pairs,
        "automatic_clusters": automatic_clusters,
        "review_clusters": review_clusters,
        "review_candidates": review_pairs,
        "note": (
            "Automatic clusters require every pair in the cluster to independently satisfy a conflict-free rule. "
            "Bilingual, preprint-vs-published, conference-vs-journal, and conflict pairs are surfaced with explicit signals for review."
        ),
    }


# ---------- Canonical Record Merger ----------

def _completeness_score(rec: Dict[str, object], prefer_lang: Optional[str] = None) -> Tuple[int, int, int, int]:
    """Score record richness & authority: published > conference > preprint, then field completeness."""
    non_preprint = 0 if rec.get("is_preprint") else 2
    etype = str(rec.get("entry_type_canonical") or "")
    venue_rank = 2 if etype == "article" and not rec.get("is_preprint") else (1 if etype == "inproceedings" else 0)
    lang_bonus = 1 if (prefer_lang and rec.get("language") == prefer_lang) else 0
    richness = sum(
        1 for f in ("doi", "title", "first_author", "year", "container", "volume", "number", "pages", "publisher", "abstract", "url")
        if rec.get(f)
    ) + len(rec.get("authors") or [])
    return (non_preprint, venue_rank, lang_bonus, richness)


def choose_canonical_record(members: Sequence[Dict[str, object]], prefer_lang: Optional[str] = None) -> Dict[str, object]:
    return max(members, key=lambda r: _completeness_score(r, prefer_lang=prefer_lang))


def merge_record_cluster(
    members: Sequence[Dict[str, object]],
    work_id: str,
    rule: str,
    prefer_lang: Optional[str] = None,
    primary_key: Optional[str] = None,
) -> Tuple[Dict[str, object], Dict[str, object]]:
    """Merge a verified cluster into one canonical record while preserving all identifiers and logging conflicts."""
    if primary_key:
        primary = next((m for m in members if m["key"] == primary_key or m["record_id"] == primary_key), None)
        if primary is None:
            primary = choose_canonical_record(members, prefer_lang=prefer_lang)
    else:
        primary = choose_canonical_record(members, prefer_lang=prefer_lang)

    ordered = [primary] + [m for m in members if m["record_id"] != primary["record_id"]]
    merged = dict(primary)
    merged_fields = dict(primary.get("fields") or {})
    conflicts: Dict[str, List[Dict[str, str]]] = {}
    adopted_from: Dict[str, str] = {}

    core_keys = ("title", "author", "year", "journal", "booktitle", "volume", "number", "pages", "doi", "publisher", "address", "url", "issn", "isbn", "abstract", "pmid")
    for k in core_keys:
        if merged_fields.get(k):
            adopted_from[k] = str(primary["source_id"])

    alt_titles: List[str] = []
    preprint_dois: List[str] = []
    arxiv_ids: List[str] = []
    pmids: List[str] = []

    for m in ordered:
        if m.get("title") and m["title"] != primary.get("title") and m["title"] not in alt_titles:
            alt_titles.append(str(m["title"]))
        if m.get("arxiv_id") and m["arxiv_id"] not in arxiv_ids:
            arxiv_ids.append(str(m["arxiv_id"]))
        if m.get("pmid") and m["pmid"] not in pmids:
            pmids.append(str(m["pmid"]))
        if m.get("is_preprint") and m.get("doi") and m["doi"] != primary.get("doi"):
            if m["doi"] not in preprint_dois:
                preprint_dois.append(str(m["doi"]))

        m_fields = m.get("fields") or {}
        if m["record_id"] == primary["record_id"]:
            continue
        for k in core_keys:
            val = str(m_fields.get(k) or "").strip()
            if not val:
                continue
            existing = str(merged_fields.get(k) or "").strip()
            if not existing:
                merged_fields[k] = val
                adopted_from[k] = str(m["source_id"])
            elif alnum_norm(existing) != alnum_norm(val):
                conflicts.setdefault(k, [{"value": existing, "source_id": adopted_from.get(k, str(primary["source_id"]))}])
                if not any(alnum_norm(item["value"]) == alnum_norm(val) for item in conflicts[k]):
                    conflicts[k].append({"value": val, "source_id": str(m["source_id"])})

    # Preserve alternate identifiers so preprint DOI / arXiv / PMID / bilingual title are never lost!
    if arxiv_ids and not merged_fields.get("eprint"):
        merged_fields["eprint"] = arxiv_ids[0]
        merged_fields.setdefault("archiveprefix", "arXiv")
    if pmids and not merged_fields.get("pmid"):
        merged_fields["pmid"] = pmids[0]

    merged["fields"] = merged_fields
    merged["work_id"] = work_id
    merged["merged_from_record_ids"] = [m["record_id"] for m in ordered]
    merged["merged_from_source_ids"] = [m["source_id"] for m in ordered]
    merged["merged_from_keys"] = [m["key"] for m in ordered]
    merged["alternate_titles"] = alt_titles
    merged["preprint_dois"] = preprint_dois
    merged["all_arxiv_ids"] = arxiv_ids
    merged["all_pmids"] = pmids

    # Re-sync top-level convenience fields from merged_fields
    from .parsers import finalize_record
    original_sid = merged["source_id"]
    finalize_record(merged)
    merged["primary_source_id"] = original_sid

    report_entry = {
        "work_id": work_id,
        "decision": "merged",
        "rule": rule,
        "primary_record_id": primary["record_id"],
        "primary_source_id": original_sid,
        "primary_key": primary["key"],
        "member_record_ids": [m["record_id"] for m in ordered],
        "member_source_ids": [m["source_id"] for m in ordered],
        "member_keys": [m["key"] for m in ordered],
        "preserved_identifiers": {
            "doi": merged.get("doi", ""),
            "preprint_dois": preprint_dois,
            "arxiv_ids": arxiv_ids,
            "pmids": pmids,
        },
        "alternate_titles": alt_titles,
        "field_provenance": adopted_from,
        "conflicts": conflicts,
    }
    return merged, report_entry


def apply_dedup_merges(
    records: Sequence[Dict[str, object]],
    explicit_merges: Sequence[Tuple[str, str]] = (),
    auto_merge_safe: bool = True,
    prefer_lang: Optional[str] = None,
) -> Dict[str, object]:
    """Execute deduplication merges (safe automatic clusters + explicit duplicate=keeper pairs)."""
    analysis = duplicate_analysis(records)
    rec_by_id = {str(r["record_id"]): r for r in records}
    rec_by_key = {str(r["key"]): r for r in records}
    rec_by_sid = {str(r["source_id"]): r for r in records}

    def _resolve(token: str) -> str:
        if token in rec_by_id:
            return token
        if token in rec_by_key:
            return str(rec_by_key[token]["record_id"])
        if token in rec_by_sid:
            return str(rec_by_sid[token]["record_id"])
        raise CitationToolError(f"Unknown record_id/key/source_id in merge instruction: {token}")

    parent = {str(r["record_id"]): str(r["record_id"]) for r in records}
    explicit_keeper: Dict[str, str] = {}
    rule_by_root: Dict[str, str] = {}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(dup: str, keep: str, rule: str) -> None:
        rd, rk = find(dup), find(keep)
        if rd != rk:
            parent[rd] = rk
            rule_by_root[rk] = rule

    if auto_merge_safe:
        for cluster in analysis["automatic_clusters"]:
            members = list(cluster["member_record_ids"])
            keep = str(cluster["recommended_primary_record_id"])
            for m in members:
                if m != keep:
                    union(m, keep, "automatic_verified_cluster")

    for dup_tok, keep_tok in explicit_merges:
        dup_id = _resolve(dup_tok)
        keep_id = _resolve(keep_tok)
        if dup_id == keep_id:
            raise CitationToolError(f"Self-merge is invalid: {dup_tok}={keep_tok}")
        union(dup_id, keep_id, "explicit_approved_merge")
        explicit_keeper[find(keep_id)] = keep_id

    clusters: Dict[str, List[str]] = {}
    for rec in records:
        rid = str(rec["record_id"])
        clusters.setdefault(find(rid), []).append(rid)

    canonical_records: List[Dict[str, object]] = []
    dedup_decisions: List[Dict[str, object]] = []
    key_map: List[Dict[str, object]] = []

    for root, members in sorted(clusters.items(), key=lambda kv: min(kv[1])):
        work_id = f"work-{min(members)}"
        if len(members) == 1:
            rec = dict(rec_by_id[members[0]])
            rec["work_id"] = work_id
            canonical_records.append(rec)
            key_map.append({
                "old_record_id": rec["record_id"],
                "old_source_id": rec["source_id"],
                "old_key": rec["key"],
                "canonical_key": rec["key"],
                "work_id": work_id,
                "status": "kept_distinct",
            })
        else:
            member_recs = [rec_by_id[m] for m in members]
            pk = explicit_keeper.get(root)
            merged, decision_rec = merge_record_cluster(
                member_recs,
                work_id=work_id,
                rule=rule_by_root.get(root, "merged"),
                prefer_lang=prefer_lang,
                primary_key=pk,
            )
            canonical_records.append(merged)
            dedup_decisions.append(decision_rec)
            for m in member_recs:
                key_map.append({
                    "old_record_id": m["record_id"],
                    "old_source_id": m["source_id"],
                    "old_key": m["key"],
                    "canonical_key": merged["key"],
                    "work_id": work_id,
                    "status": "primary" if m["record_id"] == decision_rec["primary_record_id"] else "merged_into_primary",
                })

    # Remaining unresolved review pairs whose members were NOT merged
    unresolved_review = [
        p for p in analysis["review_candidates"]
        if find(p["record_ids"][0]) != find(p["record_ids"][1])
    ]

    return {
        "summary": {
            "input_records": len(records),
            "canonical_records": len(canonical_records),
            "merged_clusters": len(dedup_decisions),
            "records_eliminated": len(records) - len(canonical_records),
            "remaining_review_pairs": len(unresolved_review),
        },
        "merged_clusters": dedup_decisions,
        "unresolved_review_candidates": unresolved_review,
        "key_map": key_map,
        "canonical_records": canonical_records,
    }
