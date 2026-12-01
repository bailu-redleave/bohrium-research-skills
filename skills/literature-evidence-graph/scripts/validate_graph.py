#!/usr/bin/env python3
"""Validate graph structure, provenance, quotations, grounding, alignment, and query traces."""

import argparse
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True

REQUIRED_ROOT = (
    "schema_version",
    "case_id",
    "topic",
    "sources",
    "nodes",
    "edges",
    "alignments",
    "conflicts",
    "uncertainties",
    "change_log",
)
NODE_TYPES = {
    "Researcher",
    "Paper",
    "Material",
    "Method",
    "Task",
    "Metric",
    "Result",
    "Sample",
    "Dataset",
    "Condition",
    "Concept",
    "Other",
}
PREDICATES = {
    "uses",
    "investigates",
    "evaluates",
    "measures",
    "reports",
    "compares_with",
    "outperforms",
    "supports",
    "contradicts",
    "has_result",
    "has_value",
    "has_condition",
    "applied_to",
    "part_of",
    "authored_by",
    "causes",
    "increases",
    "decreases",
    "other",
}
VALID_CLAIM_TYPES = ("author_result", "author_interpretation", "author_hypothesis", "cited_report")
VALID_STRENGTHS = ("direct", "secondary", "tentative")

CITATION_CUE_RE = re.compile(
    r"(?:\bet\s+al\.|\[\s*\d+(?:\s*[-–,]\s*\d+)*\s*\]|\b(?:previously reported|prior work|earlier studies|literature reports?|according to|Ref\.)\b)",
    re.IGNORECASE,
)
SPECULATION_CUE_RE = re.compile(
    r"\b(?:hypothesiz\w*|speculat\w*|future work|remains?\s+unclear)\b",
    re.IGNORECASE,
)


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


def norm_alnum(value):
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    text = re.sub(r"[^\w\u4e00-\u9fff]+", " ", text)
    return " ".join(text.split())


def canonical_doi(value):
    if not value:
        return None
    doi = str(value).strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if doi.startswith(prefix):
            doi = doi[len(prefix):]
    return doi.rstrip("/") or None


def evidence_key(item):
    return (
        item.get("source_id"),
        item.get("paragraph_id"),
        norm(item.get("quote", "")),
        item.get("strength"),
    )


def _node_grounded_in_quotes(node, source_map=None):
    parts = [norm_alnum(ev.get("quote", "")) for ev in (node.get("evidence") or []) if isinstance(ev, dict)]
    if source_map and node.get("type") in ("Paper", "Researcher"):
        for sid in node.get("source_ids") or []:
            src = source_map.get(sid) or {}
            if src.get("title"):
                parts.append(norm_alnum(src["title"]))
            for author in src.get("authors") or []:
                parts.append(norm_alnum(author))
    quotes_norm = " ".join(p for p in parts if p)
    if not quotes_norm:
        return False
    quotes_compact = quotes_norm.replace(" ", "")
    labels = [node.get("canonical_name", "")] + list(node.get("aliases") or []) + list(node.get("surface_forms") or [])
    for label in labels:
        nl = norm_alnum(label)
        if not nl:
            continue
        if nl in quotes_norm or (len(nl.replace(" ", "")) >= 3 and nl.replace(" ", "") in quotes_compact):
            return True
        tokens = [t for t in nl.split() if len(t) >= 3]
        if tokens and sum(1 for t in tokens if t in quotes_norm) / len(tokens) >= 0.5:
            return True
    return False


def validate(graph, index, query_results, query_plan, expected_case, allow_incomplete, candidates=None):
    errors = []
    warnings = []
    checks = []

    def error(code, message):
        errors.append({"code": code, "message": message})

    def warning(code, message):
        warnings.append({"code": code, "message": message})

    for key in REQUIRED_ROOT:
        if key not in graph:
            error("missing_root_field", f"Missing root field: {key}")
    if errors:
        return errors, warnings, checks
    if graph.get("schema_version") != "1.0":
        error("schema_version", "schema_version must be '1.0'")
    if not norm(graph.get("case_id", "")) or not norm(graph.get("topic", "")):
        error("root_metadata", "case_id and topic must be nonempty strings")
    if expected_case and graph.get("case_id") != expected_case:
        error("case_id", f"Graph case_id {graph.get('case_id')!r} != {expected_case!r}")

    sources = graph.get("sources") or []
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    alignments = graph.get("alignments") or []
    conflicts = graph.get("conflicts") or []
    uncertainties = graph.get("uncertainties") or []
    change_log = graph.get("change_log") or []
    for label, value in (
        ("sources", sources),
        ("nodes", nodes),
        ("edges", edges),
        ("alignments", alignments),
        ("conflicts", conflicts),
        ("uncertainties", uncertainties),
        ("change_log", change_log),
    ):
        if not isinstance(value, list):
            error("type", f"{label} must be an array")
    if errors:
        return errors, warnings, checks

    source_map = {}
    for position, source in enumerate(sources):
        if not isinstance(source, dict):
            error("source_type", f"sources[{position}] must be an object")
            continue
        source_id = source.get("source_id")
        if not source_id:
            error("source_id", f"sources[{position}] lacks source_id")
        elif source_id in source_map:
            error("duplicate_source", f"Duplicate source_id: {source_id}")
        else:
            source_map[source_id] = source
        if not source.get("title") or not source.get("material_path"):
            error("source_metadata", f"Source {source_id} requires title and material_path")
    doi_groups = Counter(
        canonical_doi(source.get("doi"))
        for source in sources
        if isinstance(source, dict) and canonical_doi(source.get("doi"))
    )
    for doi, count in doi_groups.items():
        if count > 1:
            error("duplicate_doi", f"DOI {doi} occurs under multiple source records")

    paragraph_map = {}
    paragraphs_by_source = {}
    index_sources = {}
    for source in index.get("sources", []):
        index_sources[source.get("source_id")] = source
    for paragraph in index.get("paragraphs", []):
        pair = (paragraph.get("source_id"), paragraph.get("paragraph_id"))
        paragraph_map.setdefault(pair, []).append(paragraph)
        paragraphs_by_source.setdefault(paragraph.get("source_id"), []).append(paragraph)

    for source_id in sorted(set(index_sources) - set(source_map)):
        message = f"Indexed source {source_id} is absent from graph.sources"
        if allow_incomplete:
            warning("source_coverage", message + " (explicit partial mode)")
        else:
            error("source_coverage", message)
    for source_id in sorted(set(source_map) - set(index_sources)):
        error("unknown_source", f"Graph source {source_id} has no indexed paragraphs")
    for source_id, source in source_map.items():
        expected = index_sources.get(source_id)
        if not expected:
            continue
        if canonical_doi(expected.get("doi")) and canonical_doi(source.get("doi")) != canonical_doi(expected.get("doi")):
            error("source_doi_mismatch", f"Source {source_id} DOI differs from the indexed paper metadata")
        expected_title = expected.get("title") or ""
        if expected_title and expected_title != "Title not supplied in parsed metadata":
            if norm(source.get("title", "")) != norm(expected_title):
                error("source_title_mismatch", f"Source {source_id} title differs from the indexed paper metadata")
        expected_authors = [norm(item) for item in (expected.get("authors") or [])]
        actual_authors = [norm(item) for item in (source.get("authors") or [])]
        if expected_authors and actual_authors != expected_authors:
            error("source_authors_mismatch", f"Source {source_id} authors differ from the indexed paper metadata")
        if expected.get("sha256") and norm(source.get("sha256", "")).lower() != norm(expected["sha256"]).lower():
            error("source_hash_mismatch", f"Source {source_id} material SHA-256 differs from the indexed paper")
    if len(source_map) < 2:
        warning("corpus_size", "Graph contains fewer than two paper sources")
    checks.append({"check": "source_coverage", "graph_sources": len(source_map), "indexed_sources": len(index_sources)})

    node_map = {}
    for position, node in enumerate(nodes):
        label = f"nodes[{position}]"
        if not isinstance(node, dict):
            error("node_type", f"{label} must be an object")
            continue
        node_id = node.get("node_id")
        label = str(node_id or label)
        if not node_id:
            error("node_id", f"{label} lacks node_id")
        elif node_id in node_map:
            error("duplicate_node", f"Duplicate node_id: {node_id}")
        else:
            node_map[node_id] = node
        if node.get("type") not in NODE_TYPES:
            error("node_type", f"{label} has invalid type {node.get('type')!r}")
        if not norm(node.get("canonical_name", "")):
            error("node_name", f"{label} lacks canonical_name")
        if node.get("scope") not in ("concept", "study_instance"):
            error("node_scope", f"{label} scope must be concept or study_instance")
        elif node.get("type") in ("Sample", "Result") and node.get("scope") == "concept":
            warning("instance_type_as_concept", f"{label} ({node.get('type')}) uses scope=concept; verify whether study_instance is required")
        for field in ("aliases", "source_ids", "attributes", "evidence"):
            if not isinstance(node.get(field), list):
                error("node_field", f"{label}.{field} must be an array")
        if not node.get("evidence"):
            error("node_evidence", f"{label} has no evidence")
        if not node.get("source_ids"):
            error("node_sources", f"{label} has no source_ids")

    edge_map = {}
    for position, edge in enumerate(edges):
        label = f"edges[{position}]"
        if not isinstance(edge, dict):
            error("edge_type", f"{label} must be an object")
            continue
        edge_id = edge.get("edge_id")
        label = str(edge_id or label)
        if not edge_id:
            error("edge_id", f"{label} lacks edge_id")
        elif edge_id in edge_map:
            error("duplicate_edge", f"Duplicate edge_id: {edge_id}")
        else:
            edge_map[edge_id] = edge
        if edge.get("subject") not in node_map:
            error("edge_subject", f"{label} has missing subject {edge.get('subject')!r}")
        if edge.get("object") not in node_map:
            error("edge_object", f"{label} has missing object {edge.get('object')!r}")
        if edge.get("predicate") not in PREDICATES:
            error("predicate", f"{label} has invalid predicate {edge.get('predicate')!r}")
        if edge.get("predicate") == "other" and not edge.get("predicate_label"):
            error("predicate_label", f"{label} uses 'other' without predicate_label")
        if not norm(edge.get("conditions", "")):
            error("conditions", f"{label} must state conditions or explicitly say not reported")
        claim_type = edge.get("claim_type")
        strength = edge.get("evidence_strength")
        if claim_type not in VALID_CLAIM_TYPES:
            error("claim_type", f"{label} has invalid claim_type")
        if strength not in VALID_STRENGTHS:
            error("evidence_strength", f"{label} has invalid evidence_strength")
        if claim_type == "cited_report" and strength != "secondary":
            error("cited_report", f"{label} is a cited report and must use secondary evidence")
        if claim_type == "author_hypothesis" and strength != "tentative":
            error("hypothesis_strength", f"{label} is an author_hypothesis and must use tentative evidence")
        if claim_type not in ("cited_report", "author_hypothesis") and strength == "secondary":
            warning("secondary_claim", f"{label} uses secondary evidence; verify claim_type")
        if not edge.get("evidence"):
            error("edge_evidence", f"{label} has no evidence")
        if not edge.get("source_ids"):
            error("edge_sources", f"{label} has no source_ids")

    def check_evidence(owner, items, declared_sources, minimum=1):
        if not isinstance(items, list) or len(items) < minimum:
            error("evidence_count", f"{owner} requires at least {minimum} evidence record(s)")
            return set()
        seen = set()
        evidence_sources = set()
        for position, item in enumerate(items):
            location = f"{owner}.evidence[{position}]"
            if not isinstance(item, dict):
                error("evidence_type", f"{location} must be an object")
                continue
            source_id = item.get("source_id")
            paragraph_id = item.get("paragraph_id")
            quote = item.get("quote")
            strength = item.get("strength")
            if not source_id or not paragraph_id or not isinstance(quote, str) or not norm(quote):
                error("evidence_fields", f"{location} requires source_id, paragraph_id and quote")
                continue
            if strength not in VALID_STRENGTHS:
                error("evidence_strength", f"{location} has invalid strength")
            if source_id not in source_map:
                error("evidence_source", f"{location} uses unknown source {source_id}")
            if declared_sources is not None and source_id not in set(declared_sources or []):
                error("evidence_source_binding", f"{location} source is absent from owner source_ids")
            evidence_sources.add(source_id)
            key = evidence_key(item)
            if key in seen:
                warning("duplicate_evidence", f"{location} duplicates an earlier evidence record")
            seen.add(key)
            cand_paras = paragraph_map.get((source_id, paragraph_id), [])
            if not cand_paras:
                alt = [
                    p["paragraph_id"]
                    for p in paragraphs_by_source.get(source_id, [])
                    if norm(quote) in norm(p.get("text", ""))
                ]
                hint = f" (exact quote found in {alt[:2]})" if alt else ""
                error("evidence_paragraph", f"{location} cannot resolve {source_id}/{paragraph_id}{hint}")
            elif not any(norm(quote) in norm(candidate.get("text", "")) for candidate in cand_paras):
                alt = [
                    p["paragraph_id"]
                    for p in paragraphs_by_source.get(source_id, [])
                    if norm(quote) in norm(p.get("text", ""))
                ]
                hint = f"; exact match exists in paragraph {alt[:2]}" if alt else ""
                error("evidence_quote", f"{location} quote is not a contiguous substring of {source_id}/{paragraph_id}{hint}")
            if "..." in quote or "…" in quote:
                warning("ellipsis_quote", f"{location} contains ellipsis; quote one exact contiguous passage")
        return evidence_sources

    for node in nodes:
        if isinstance(node, dict):
            declared = node.get("source_ids") or []
            if len(declared) != len(set(declared)):
                error("node_sources", f"node:{node.get('node_id')} source_ids must be unique")
            sources_found = check_evidence(f"node:{node.get('node_id')}", node.get("evidence"), declared) or set()
            missing_sources = set(declared) - sources_found
            if missing_sources:
                error("node_source_coverage", f"node:{node.get('node_id')} lacks paragraph evidence for {sorted(missing_sources)}")
            if node.get("evidence") and not _node_grounded_in_quotes(node, source_map):
                warning(
                    "entity_not_grounded_in_quote",
                    f"node:{node.get('node_id')} ({node.get('canonical_name')}) does not appear lexically in its own quotes; verify it is not extrapolated from external knowledge",
                )
            for attribute in node.get("attributes") or []:
                if not isinstance(attribute, dict):
                    error("attribute_type", f"node:{node.get('node_id')} attribute must be an object")
                    continue
                if not all(key in attribute for key in ("name", "value", "source_id", "conditions")):
                    error("attribute_fields", f"node:{node.get('node_id')} has incomplete attribute")
                if attribute.get("source_id") not in node.get("source_ids", []):
                    error("attribute_source", f"node:{node.get('node_id')} attribute source is not declared")
                attribute_label = f"node:{node.get('node_id')}.attribute:{attribute.get('name')}"
                if attribute.get("evidence"):
                    check_evidence(attribute_label, attribute["evidence"], [attribute.get("source_id")])
                else:
                    warning("attribute_evidence_missing", f"{attribute_label} has no quote supporting the attribute")

    for edge in edges:
        if isinstance(edge, dict):
            declared = edge.get("source_ids") or []
            for side in ("subject", "object"):
                endpoint = node_map.get(edge.get(side))
                if endpoint is not None:
                    missing = set(declared) - set(endpoint.get("source_ids") or [])
                    if missing:
                        error("edge_endpoint_scope", f"edge:{edge.get('edge_id')} {side} is absent from edge sources {sorted(missing)}")
            if len(declared) != len(set(declared)):
                error("edge_sources", f"edge:{edge.get('edge_id')} source_ids must be unique")
            sources_found = check_evidence(f"edge:{edge.get('edge_id')}", edge.get("evidence"), declared) or set()
            missing_sources = set(declared) - sources_found
            if missing_sources:
                error("edge_source_coverage", f"edge:{edge.get('edge_id')} lacks paragraph evidence for {sorted(missing_sources)}")
            strengths = {item.get("strength") for item in edge.get("evidence") or [] if isinstance(item, dict)}
            if edge.get("evidence_strength") == "direct" and strengths and strengths != {"direct"}:
                error("strength_mismatch", f"edge:{edge.get('edge_id')} direct claim has non-direct evidence")
            if edge.get("evidence_strength") == "secondary" and "secondary" not in strengths:
                error("strength_mismatch", f"edge:{edge.get('edge_id')} lacks secondary evidence")
            if edge.get("evidence_strength") == "tentative" and "tentative" not in strengths:
                error("strength_mismatch", f"edge:{edge.get('edge_id')} lacks tentative evidence")
            if len(sources_found) > 1:
                warning("multi_source_edge", f"edge:{edge.get('edge_id')} combines sources; verify that conditions and scope are identical")
            if edge.get("claim_type") == "author_result" and edge.get("evidence_strength") == "direct":
                joined_quotes = " ".join(
                    item.get("quote", "") for item in (edge.get("evidence") or []) if isinstance(item, dict)
                )
                if CITATION_CUE_RE.search(joined_quotes):
                    warning(
                        "possible_cited_report_as_direct",
                        f"edge:{edge.get('edge_id')} quote contains third-party citation cues; verify claim_type is not cited_report",
                    )
                if SPECULATION_CUE_RE.search(joined_quotes):
                    warning(
                        "possible_speculation_as_direct",
                        f"edge:{edge.get('edge_id')} quote contains speculative cues; verify claim_type is not author_hypothesis",
                    )

    retired_node_ids = {
        target
        for change in change_log
        if isinstance(change, dict) and change.get("operation") == "merged"
        for target in (change.get("target_ids") or [])
    }
    alignment_ids = set()
    for position, alignment in enumerate(alignments):
        label = f"alignments[{position}]"
        if not isinstance(alignment, dict):
            error("alignment_type", f"{label} must be an object")
            continue
        alignment_id = alignment.get("alignment_id")
        if not alignment_id or alignment_id in alignment_ids:
            error("alignment_id", f"Duplicate or missing alignment_id: {alignment_id}")
        alignment_ids.add(alignment_id)
        decision = alignment.get("decision")
        if decision not in ("merged", "kept_distinct", "candidate_unresolved"):
            error("alignment_decision", f"{label} has invalid decision")
        members = alignment.get("member_node_ids") or []
        if len(members) < 2 or len(set(members)) != len(members):
            error("alignment_members", f"{label} requires at least two distinct member nodes")
        for member in members:
            if member not in node_map and not (decision == "merged" and member in retired_node_ids):
                error("alignment_node", f"{label} references missing node {member}")
        canonical = alignment.get("canonical_node_id")
        if decision == "merged":
            if canonical not in node_map:
                error("alignment_canonical", f"{label} merged decision requires an existing canonical_node_id")
            elif canonical not in members:
                error("alignment_canonical", f"{label} canonical node must be a member")
        elif canonical is not None:
            warning("alignment_canonical", f"{label} non-merged decision normally has null canonical_node_id")
        evidence_sources = check_evidence(label, alignment.get("evidence"), None, minimum=2) or set()
        if len(evidence_sources) < 2:
            error("cross_paper_alignment", f"{label} requires evidence from at least two sources")
        if not norm(alignment.get("rationale", "")):
            error("alignment_rationale", f"{label} lacks rationale")

    if candidates is not None:
        candidate_docs = candidates if isinstance(candidates, list) else [candidates]
        expected_pairs = {
            (item.get("primary_node_id"), item.get("secondary_node_id"))
            for doc in candidate_docs
            if isinstance(doc, dict)
            for item in (doc.get("candidates") or [])
            if isinstance(item, dict)
        }
        recorded_pairs = set()
        for alignment in alignments:
            if not isinstance(alignment, dict):
                continue
            pair_values = alignment.get("candidate_node_ids") or alignment.get("member_node_ids") or []
            if len(pair_values) == 2:
                recorded_pairs.add((pair_values[0], pair_values[1]))
        for pair in sorted(expected_pairs - recorded_pairs):
            error("alignment_candidate_coverage", f"Candidate {pair[0]} / {pair[1]} has no recorded decision")

    conflict_ids = set()
    for position, conflict in enumerate(conflicts):
        label = f"conflicts[{position}]"
        if not isinstance(conflict, dict):
            error("conflict_type", f"{label} must be an object")
            continue
        conflict_id = conflict.get("conflict_id")
        if not conflict_id or conflict_id in conflict_ids:
            error("conflict_id", f"Duplicate or missing conflict_id: {conflict_id}")
        conflict_ids.add(conflict_id)
        if conflict.get("kind") not in ("identity", "numeric", "qualitative", "condition", "metadata"):
            error("conflict_kind", f"{label} has invalid kind")
        if conflict.get("resolution") not in ("kept_distinct", "both_retained", "unresolved"):
            error("conflict_resolution", f"{label} has invalid resolution")
        explicit_conflict_sources = set(conflict.get("source_ids") or [])
        inferred_sources = set()
        for node_id in conflict.get("related_node_ids") or []:
            if node_id not in node_map:
                error("conflict_node", f"{label} references missing node {node_id}")
            else:
                inferred_sources.update(node_map[node_id].get("source_ids") or [])
        for edge_id in conflict.get("related_edge_ids") or []:
            if edge_id not in edge_map:
                error("conflict_edge", f"{label} references missing edge {edge_id}")
            else:
                inferred_sources.update(edge_map[edge_id].get("source_ids") or [])
        evidence_sources = check_evidence(label, conflict.get("evidence"), None, minimum=1) or set()
        if explicit_conflict_sources:
            if not explicit_conflict_sources.issubset(evidence_sources):
                error(
                    "conflict_source_coverage",
                    f"{label} lacks evidence for all declared conflict sources: {sorted(explicit_conflict_sources)}",
                )
        elif len(inferred_sources) == 2 and not inferred_sources.issubset(evidence_sources):
            error(
                "conflict_source_coverage",
                f"{label} lacks evidence for all involved sources: {sorted(inferred_sources)}",
            )
        elif len(inferred_sources) > 2 and len(evidence_sources & inferred_sources) < 2:
            error(
                "conflict_source_coverage",
                f"{label} involves a multi-source entity ({sorted(inferred_sources)}) and requires evidence from at least two conflicting sources",
            )

    uncertainty_ids = set()
    for position, item in enumerate(uncertainties):
        label = f"uncertainties[{position}]"
        if not isinstance(item, dict):
            error("uncertainty_type", f"{label} must be an object")
            continue
        uid = item.get("uncertainty_id")
        if not uid or uid in uncertainty_ids:
            error("uncertainty_id", f"Duplicate or missing uncertainty_id: {uid}")
        uncertainty_ids.add(uid)
        if item.get("kind") not in (
            "not_reported",
            "unresolved_identity",
            "unresolved_relation",
            "parse_failure",
            "source_conflict",
            "missing_material",
        ):
            error("uncertainty_kind", f"{label} has invalid kind")
        if not norm(item.get("description", "")):
            error("uncertainty_description", f"{label} lacks description")
        for field in ("source_ids", "paragraph_ids", "related_node_ids", "related_edge_ids", "evidence"):
            if not isinstance(item.get(field), list):
                error("uncertainty_field", f"{label}.{field} must be an array")
        for node_id in item.get("related_node_ids") or []:
            if node_id not in node_map:
                error("uncertainty_node", f"{label} references missing node {node_id}")
        for edge_id in item.get("related_edge_ids") or []:
            if edge_id not in edge_map:
                error("uncertainty_edge", f"{label} references missing edge {edge_id}")
        if item.get("evidence"):
            check_evidence(label, item.get("evidence"), item.get("source_ids") or None, minimum=1)

    change_ids = []
    valid_operations = {"added", "merged", "kept_distinct", "unresolved", "conflict_retained", "updated"}
    for position, change in enumerate(change_log):
        label = f"change_log[{position}]"
        if not isinstance(change, dict):
            error("change_type", f"{label} must be an object")
            continue
        change_id = change.get("change_id")
        change_ids.append(change_id)
        if not change_id:
            error("change_id", f"{label} lacks change_id")
        if change.get("operation") not in valid_operations:
            error("change_operation", f"{label} has invalid operation")
        if not isinstance(change.get("target_ids"), list):
            error("change_targets", f"{label}.target_ids must be an array")
        if not norm(change.get("details", "")):
            error("change_details", f"{label} lacks details")
    if len(change_ids) != len(set(change_ids)):
        error("change_id", "change_log contains duplicate change_id values")

    for duplicate in index.get("duplicate_conflicts") or []:
        source_id = duplicate.get("source_id")
        paragraph_id = duplicate.get("paragraph_id")
        recorded_in_uncertainty = any(
            isinstance(item, dict)
            and item.get("kind") == "source_conflict"
            and source_id in (item.get("source_ids") or [])
            and paragraph_id in (item.get("paragraph_ids") or [])
            for item in uncertainties
        )
        recorded_in_conflict = any(
            isinstance(conflict, dict)
            and any(
                isinstance(item, dict)
                and item.get("source_id") == source_id
                and item.get("paragraph_id") == paragraph_id
                for item in (conflict.get("evidence") or [])
            )
            for conflict in conflicts
        )
        if not (recorded_in_uncertainty or recorded_in_conflict):
            error(
                "unrecorded_source_conflict",
                f"Conflicting text for {source_id}/{paragraph_id} requires a source_conflict uncertainty or conflict record",
            )
    if len(source_map) > 1 and not change_log:
        warning("change_log", "Multi-source graph has no incremental change records")
    if len(source_map) > 1 and not alignments:
        warning("alignment_coverage", "No cross-paper candidates were recorded; document why if none exist")
    for source_id in source_map:
        if not any(source_id in (node.get("source_ids") or []) for node in nodes if isinstance(node, dict)):
            error("source_nodes", f"Source {source_id} contributes no nodes")
        if not any(source_id in (edge.get("source_ids") or []) for edge in edges if isinstance(edge, dict)):
            warning("source_edges", f"Source {source_id} contributes no edges")

    if query_results is not None:
        from query_graph import execute_query

        results = query_results.get("queries") or []
        if query_results.get("case_id") not in (None, graph.get("case_id")):
            error("query_case_id", "Query result case_id differs from graph case_id")
        if "query_count" in query_results and query_results.get("query_count") != len(results):
            error("query_count_field", "query_count does not match the actual results array")
        if len(results) < 3:
            error("query_count", "At least three actually executed query results are required")
        ids = [item.get("query_id") for item in results if isinstance(item, dict)]
        if len(ids) != len(set(ids)):
            error("query_id", "Query results contain duplicate or missing query_id values")
        for position, result in enumerate(results):
            label = f"queries[{position}]"
            if not result.get("executed"):
                error("query_execution", f"{label} is not marked as executed")
            status = result.get("status")
            if status not in ("answered", "not_reported_in_supplied_corpus", "ambiguous", "invalid_query"):
                error("query_status", f"{label} has invalid status {status!r}")
            if status == "answered" and not result.get("matches"):
                error("query_matches", f"{label} is answered without matches")
            if status == "not_reported_in_supplied_corpus" and result.get("matches"):
                error("query_matches", f"{label} reports no evidence but contains matches")
            if status == "ambiguous" and len(result.get("candidates") or []) < 2:
                error("query_candidates", f"{label} is ambiguous without candidates")
            if status == "invalid_query":
                error("query_invalid", f"{label}: {result.get('error')}")
        cross_source = any(
            result.get("type") == "compare"
            and result.get("status") == "answered"
            and (result.get("comparison") or {}).get("comparison_status") == "cross_source"
            for result in results
            if isinstance(result, dict)
        )
        if not cross_source:
            message = "No executed cross-source compare query spans both sources"
            if len(source_map) > 1 and not allow_incomplete:
                error("query_cross_source", message)
            else:
                warning("query_cross_source", message)
        if query_plan is not None:
            planned_specs = query_plan.get("queries") or []
        else:
            warning("query_plan_missing", "Replayed result parameters. Verify that they match the task's original questions.")
            planned_specs = [
                {**item.get("parameters", {}), **{key: item.get(key) for key in ("query_id", "question", "type")}}
                for item in results
            ]
        if [item.get("query_id") for item in planned_specs] != ids:
            error("query_trace", "Executed query IDs or order differ from query plan")
        else:
            for spec, actual in zip(planned_specs, results):
                expected_with_ctx = execute_query(spec, node_map, edge_map, alignments, conflicts, uncertainties)
                if actual != expected_with_ctx:
                    # Also accept callers that executed query_graph without optional conflicts/uncertainties
                    expected_base = execute_query(spec, node_map, edge_map, alignments)
                    if actual != expected_base:
                        error("query_replay", f"Query {spec.get('query_id')} differs from deterministic re-execution")
        graph_hash = hashlib.sha256(
            json.dumps(graph, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if query_results.get("graph_sha256") != graph_hash:
            error("query_graph_hash", "Query results were not produced from the submitted graph bytes/content")

    checks.append(
        {
            "check": "graph_counts",
            "nodes": len(nodes),
            "edges": len(edges),
            "alignments": len(alignments),
            "conflicts": len(conflicts),
            "uncertainties": len(uncertainties),
            "queries": len((query_results or {}).get("queries") or []),
        }
    )
    return errors, warnings, checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", required=True)
    parser.add_argument("--index", required=True)
    parser.add_argument("--query-results")
    parser.add_argument("--query-plan")
    parser.add_argument("--candidates", action="append", help="Alignment candidate JSON for coverage verification; repeatable for N-paper merges")
    parser.add_argument("--case-id")
    parser.add_argument("--allow-incomplete-corpus", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    inputs = [args.graph, args.index, args.query_results, args.query_plan, *(args.candidates or [])]
    if Path(args.output).resolve() in {Path(path).resolve() for path in inputs if path}:
        parser.error("--output must be distinct from graph, index and query inputs")
    graph = None
    query_results = None
    try:
        graph = load_json(args.graph)
        index = load_json(args.index)
        query_results = load_json(args.query_results) if args.query_results else None
        query_plan = load_json(args.query_plan) if args.query_plan else None
        candidates = [load_json(path) for path in args.candidates] if args.candidates else None
        errors, warnings, checks = validate(
            graph, index, query_results, query_plan, args.case_id, args.allow_incomplete_corpus, candidates
        )
    except Exception as exc:
        errors = [{"code": "validator_exception", "message": str(exc)}]
        warnings = []
        checks = []
    report = {
        "valid": not errors,
        "mode": "partial" if args.allow_incomplete_corpus else "complete",
        "graph_sha256": hashlib.sha256(
            json.dumps(graph, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if isinstance(graph, dict)
        else None,
        "query_results_sha256": hashlib.sha256(
            json.dumps(query_results, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if isinstance(query_results, dict)
        else None,
        "errors": errors,
        "warnings": warnings,
        "checks": checks,
    }
    dump_json(args.output, report)
    print(json.dumps({"valid": report["valid"], "errors": len(errors), "warnings": len(warnings)}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
