#!/usr/bin/env python3
"""Suggest conservative cross-paper alignment candidates; never merge nodes."""

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path


def load_json(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def dump_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def normalize_label(value):
    value = unicodedata.normalize("NFKC", str(value)).casefold()
    value = re.sub(r"[^\w]+", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


def acronym(value):
    words = re.findall(r"[\w]+", unicodedata.normalize("NFKC", value), flags=re.UNICODE)
    if len(words) < 2:
        return None
    candidate = "".join(word[0] for word in words).casefold()
    return candidate if len(candidate) >= 2 else None


def labels(node):
    return [node.get("canonical_name", "")] + list(node.get("aliases", []))


def suggest(primary, secondary):
    first_nodes = primary.get("nodes", [])
    second_nodes = secondary.get("nodes", [])
    candidates = []
    for first in first_nodes:
        first_labels = labels(first)
        first_norm = {normalize_label(label) for label in first_labels if normalize_label(label)}
        first_acronyms = {acronym(label) for label in first_labels if acronym(label)}
        for second in second_nodes:
            second_labels = labels(second)
            second_norm = {normalize_label(label) for label in second_labels if normalize_label(label)}
            second_acronyms = {acronym(label) for label in second_labels if acronym(label)}
            exact = sorted(first_norm & second_norm)
            abbreviation = sorted(
                label for label in second_norm
                if label in first_acronyms or any(
                    acronym(first_label) == label for first_label in first_labels if acronym(first_label)
                )
            )
            abbreviation += sorted(
                label for label in first_norm
                if label in second_acronyms or any(
                    acronym(second_label) == label for second_label in second_labels if acronym(second_label)
                )
            )
            if not exact and not abbreviation:
                continue
            same_type = first.get("type") == second.get("type")
            instance_involved = "study_instance" in (first.get("scope"), second.get("scope"))
            reasons = []
            if exact:
                reasons.append("normalized_label_match: " + ", ".join(exact))
            if abbreviation:
                reasons.append("acronym_match: " + ", ".join(sorted(set(abbreviation))))
            if not same_type:
                reasons.append("type_mismatch_requires_kept_distinct_or_manual_review")
            if instance_involved:
                reasons.append("study_instance_cross_source_merge_protected")
            candidates.append(
                {
                    "primary_node_id": first["node_id"],
                    "secondary_node_id": second["node_id"],
                    "primary_name": first.get("canonical_name"),
                    "secondary_name": second.get("canonical_name"),
                    "primary_type": first.get("type"),
                    "secondary_type": second.get("type"),
                    "primary_scope": first.get("scope"),
                    "secondary_scope": second.get("scope"),
                    "match_reasons": reasons,
                    "decision_required": True,
                    "automatic_merge": False,
                    "required_evidence": "One exact quotation from each source, plus identity/scope reasoning",
                }
            )
    return {
        "status": "candidates_only",
        "candidate_count": len(candidates),
        "candidates": candidates,
        "warning": "Label or acronym similarity is not identity evidence. Create explicit merged, kept_distinct, or candidate_unresolved decisions after reading both passages.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--primary", required=True)
    parser.add_argument("--secondary", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    result = suggest(load_json(args.primary), load_json(args.secondary))
    dump_json(args.output, result)
    print(json.dumps({"candidates": result["candidate_count"], "automatic_merge": False}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
