#!/usr/bin/env python3
"""Suggest multi-signal cross-paper alignment candidates and homonym risk alerts.

Never auto-merges nodes. Produces:
1. alignment-candidates.json with dual-source verbatim evidence and match/risk signals
2. Optional alignment-review.md side-by-side adjudication sheet
3. Optional alignment-decisions.template.json pre-populated with exact verbatim quotes
   (decision="REVIEW_REQUIRED", rejected by merge_graphs.py until reviewed)
"""

import argparse
import copy
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.dont_write_bytecode = True

ACRONYM_STOPWORDS = {"of", "for", "in", "the", "and", "on", "to", "by", "with", "at", "from", "a", "an", "as"}
GREEK_MAP = {
    "α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "epsilon",
    "ζ": "zeta", "η": "eta", "θ": "theta", "κ": "kappa", "λ": "lambda",
    "μ": "mu", "ν": "nu", "π": "pi", "ρ": "rho", "σ": "sigma",
    "τ": "tau", "φ": "phi", "χ": "chi", "ψ": "psi", "ω": "omega",
    "Δ": "delta", "Ω": "omega", "Σ": "sigma", "Φ": "phi", "Ψ": "psi",
}
PAREN_RE = re.compile(r"^(.*?)\s*[(（]\s*([^()（）]{1,40})\s*[)）]\s*$")
FORMULA_HINT_RE = re.compile(r"[0-9_{}\^\u2070-\u209f\u0370-\u03ff\-]")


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


def normalize_formula(value):
    """Normalize LaTeX/chemical subscripts, Greek letters, underscores, and hyphens."""
    text = unicodedata.normalize("NFKC", str(value))
    for g, name in GREEK_MAP.items():
        text = text.replace(g, f" {name} ")
    text = re.sub(r"[_{}\^]", "", text)
    text = re.sub(r"[\-\u2010-\u2015\u2212]", "", text)
    text = re.sub(r"[^\w]+", "", text, flags=re.UNICODE).casefold()
    return text


def singularize_token(token):
    if len(token) < 4:
        return token
    if token.endswith("ies") and len(token) > 4:
        return token[:-3] + "y"
    if token.endswith(("ses", "xes", "zes", "ches", "shes")) and len(token) > 4:
        return token[:-2]
    if token.endswith("s") and not token.endswith(("ss", "us", "is", "as")):
        return token[:-1]
    return token


def singularize_phrase(value):
    tokens = normalize_label(value).split()
    return " ".join(singularize_token(tok) for tok in tokens)


def split_parentheticals(raw_labels):
    """Extract outer phrase and inner abbreviation from 'Long Form (ABBR)' without splitting numeric qualifiers."""
    expanded = []
    for label in raw_labels:
        if not label:
            continue
        expanded.append(label)
        match = PAREN_RE.match(str(label).strip())
        if match:
            outer, inner = match.group(1).strip(), match.group(2).strip()
            if inner and not inner[0].isdigit() and any(ch.isalpha() for ch in inner):
                if outer:
                    expanded.append(outer)
                expanded.append(inner)
    return expanded


def acronyms_for(value):
    words = re.findall(r"[A-Za-z0-9]+", unicodedata.normalize("NFKC", str(value)))
    results = set()
    if len(words) >= 2:
        full = "".join(w[0] for w in words).casefold()
        if len(full) >= 2:
            results.add(full)
        content = [w for w in words if w.casefold() not in ACRONYM_STOPWORDS]
        if len(content) >= 2:
            short = "".join(w[0] for w in content).casefold()
            if len(short) >= 2:
                results.add(short)
    return results


def parse_researcher_name(name):
    """Return (surname, first_initial, full_given) for researcher name matching."""
    text = unicodedata.normalize("NFKC", str(name)).strip()
    if not text:
        return None
    if "," in text:
        parts = [p.strip() for p in text.split(",", 1)]
        surname = re.sub(r"[^\w]", "", parts[0]).casefold()
        given_tokens = re.findall(r"[A-Za-z\u4e00-\u9fff]+", parts[1])
        first_initial = given_tokens[0][0].casefold() if given_tokens else ""
        full_given = " ".join(t.casefold() for t in given_tokens)
        return (surname, first_initial, full_given) if surname else None
    tokens = re.findall(r"[A-Za-z\u4e00-\u9fff]+", text)
    if len(tokens) < 2:
        return None
    surname = tokens[-1].casefold()
    given_tokens = tokens[:-1]
    first_initial = given_tokens[0][0].casefold()
    full_given = " ".join(t.casefold() for t in given_tokens)
    return (surname, first_initial, full_given)


NON_CONCEPT_EXACT_ONLY_TYPES = {"Paper", "Result", "Condition"}


def labels(node):
    raw = [node.get("canonical_name", "")] + list(node.get("aliases", [])) + list(node.get("surface_forms", []))
    cleaned = [item for item in raw if item]
    if node.get("type") in NON_CONCEPT_EXACT_ONLY_TYPES:
        return cleaned
    return split_parentheticals(cleaned)


def _number_tokens(labels_list):
    nums = set()
    for lbl in labels_list or []:
        nfkc = unicodedata.normalize("NFKC", str(lbl))
        for m in re.findall(r"\d+(?:\.\d+)?", nfkc):
            nums.add(m)
    return nums


def _corpus_abbr_lookup(hints):
    """Map normalized abbr -> set of normalized long forms, and detect homonym abbrs."""
    abbr_to_longs = {}
    homonym_abbrs = {}
    if not isinstance(hints, dict):
        return abbr_to_longs, homonym_abbrs
    for item in hints.get("abbreviations") or []:
        ab = normalize_label(item.get("abbreviation", ""))
        lf = normalize_label(item.get("long_form", ""))
        if ab and lf:
            abbr_to_longs.setdefault(ab, set()).add(lf)
    for alert in hints.get("homonym_alerts") or []:
        ab = normalize_label(alert.get("abbreviation", ""))
        if ab:
            homonym_abbrs[ab] = alert.get("expansions_by_source", {})
    return abbr_to_longs, homonym_abbrs


def suggest(primary, secondary, hints=None):
    first_nodes = primary.get("nodes", [])
    second_nodes = secondary.get("nodes", [])
    abbr_to_longs, homonym_abbrs = _corpus_abbr_lookup(hints)
    candidates = []
    advisory_candidates = []

    for first in first_nodes:
        first_labels = labels(first)
        first_norm = {normalize_label(label) for label in first_labels if normalize_label(label)}
        first_nums = _number_tokens([first.get("canonical_name", "")])
        first_formula = {
            normalize_formula(label)
            for label in first_labels
            if len(normalize_formula(label)) >= 3
            or (len(normalize_formula(label)) >= 2 and FORMULA_HINT_RE.search(str(label)))
        }
        first_sing = {singularize_phrase(label) for label in first_labels if singularize_phrase(label)}
        first_acronyms = set().union(*(acronyms_for(label) for label in first_labels)) if first_labels else set()
        first_tokens = {
            tok
            for label in first_norm
            for tok in label.split()
            if tok not in ACRONYM_STOPWORDS and len(tok) >= 2
        }
        first_person = (
            parse_researcher_name(first.get("canonical_name", ""))
            if first.get("type") == "Researcher"
            else None
        )

        for second in second_nodes:
            second_labels = labels(second)
            second_norm = {normalize_label(label) for label in second_labels if normalize_label(label)}
            second_nums = _number_tokens([second.get("canonical_name", "")])
            numbers_conflict = bool(first_nums and second_nums and first_nums != second_nums)
            second_formula = {
                normalize_formula(label)
                for label in second_labels
                if len(normalize_formula(label)) >= 3
                or (len(normalize_formula(label)) >= 2 and FORMULA_HINT_RE.search(str(label)))
            }
            second_sing = {singularize_phrase(label) for label in second_labels if singularize_phrase(label)}
            second_acronyms = set().union(*(acronyms_for(label) for label in second_labels)) if second_labels else set()
            second_tokens = {
                tok
                for label in second_norm
                for tok in label.split()
                if tok not in ACRONYM_STOPWORDS and len(tok) >= 2
            }
            second_person = (
                parse_researcher_name(second.get("canonical_name", ""))
                if second.get("type") == "Researcher"
                else None
            )

            exact = sorted(first_norm & second_norm)
            formula_match = sorted(first_formula & second_formula) if (not exact and not numbers_conflict) else []
            singular_match = sorted(first_sing & second_sing) if (not exact and not numbers_conflict) else []
            abbreviation = sorted(
                (second_norm & first_acronyms) | (first_norm & second_acronyms)
            )

            # Corpus-mined abbreviation match
            corpus_abbr_hits = []
            for ab in first_norm:
                if ab in abbr_to_longs and (abbr_to_longs[ab] & second_norm):
                    corpus_abbr_hits.append(f"{ab}->{sorted(abbr_to_longs[ab] & second_norm)[0]}")
            for ab in second_norm:
                if ab in abbr_to_longs and (abbr_to_longs[ab] & first_norm):
                    corpus_abbr_hits.append(f"{ab}->{sorted(abbr_to_longs[ab] & first_norm)[0]}")

            # Researcher name match
            researcher_signal = None
            if first_person and second_person and first_person[0] == second_person[0]:
                if first_person[1] and first_person[1] == second_person[1]:
                    if first_person[2] == second_person[2]:
                        researcher_signal = "researcher_full_name_match"
                    elif len(first_person[2]) == 1 or len(second_person[2]) == 1:
                        researcher_signal = "researcher_initial_match_requires_disambiguation"

            # High token Jaccard overlap for multi-word scientific phrases (advisory unless backed by strong signal)
            jaccard_score = 0.0
            if not exact and not numbers_conflict and len(first_tokens) >= 2 and len(second_tokens) >= 2:
                inter = first_tokens & second_tokens
                union = first_tokens | second_tokens
                if len(inter) >= 2 and union:
                    jaccard_score = len(inter) / len(union)

            has_strong_signal = bool(
                exact or formula_match or singular_match or abbreviation or corpus_abbr_hits or researcher_signal
            )
            has_jaccard = jaccard_score >= 0.60

            if not (has_strong_signal or has_jaccard):
                continue

            # Paper / Result / Condition nodes only trigger mandatory candidates on exact normalized label match
            if (
                first.get("type") in NON_CONCEPT_EXACT_ONLY_TYPES
                and second.get("type") in NON_CONCEPT_EXACT_ONLY_TYPES
                and not exact
            ):
                continue

            same_type = first.get("type") == second.get("type")
            instance_involved = "study_instance" in (first.get("scope"), second.get("scope"))
            reasons = []
            homonym_risk = False
            homonym_details = None

            if exact:
                reasons.append("normalized_label_match: " + ", ".join(exact))
            if formula_match:
                reasons.append("formula_or_hyphen_variant_match: " + ", ".join(formula_match))
            if singular_match:
                reasons.append("singular_plural_match: " + ", ".join(singular_match))
            if abbreviation:
                reasons.append("acronym_match: " + ", ".join(sorted(set(abbreviation))))
            if corpus_abbr_hits:
                reasons.append("corpus_abbreviation_match: " + ", ".join(sorted(set(corpus_abbr_hits))))
            if researcher_signal:
                reasons.append(researcher_signal)
                if "disambiguation" in researcher_signal:
                    homonym_risk = True
            if has_jaccard:
                reasons.append(f"token_jaccard_match: {jaccard_score:.2f}")

            # Check corpus-level homonym collision on matched abbreviation
            shared_abbrs = (first_norm | second_norm) & set(homonym_abbrs.keys())
            if shared_abbrs:
                homonym_risk = True
                homonym_details = {ab: homonym_abbrs[ab] for ab in sorted(shared_abbrs)}
                reasons.append("corpus_homonym_collision_detected: " + ", ".join(sorted(shared_abbrs)))

            if not same_type:
                homonym_risk = True
                reasons.append("type_mismatch_requires_kept_distinct_or_manual_review")
            if instance_involved:
                homonym_risk = True
                reasons.append("study_instance_cross_source_merge_protected")

            primary_ev = copy.deepcopy((first.get("evidence") or [])[:2])
            secondary_ev = copy.deepcopy((second.get("evidence") or [])[:2])
            entry = {
                "primary_node_id": first["node_id"],
                "secondary_node_id": second["node_id"],
                "primary_name": first.get("canonical_name"),
                "secondary_name": second.get("canonical_name"),
                "primary_aliases": list(first.get("aliases", [])),
                "secondary_aliases": list(second.get("aliases", [])),
                "primary_type": first.get("type"),
                "secondary_type": second.get("type"),
                "primary_scope": first.get("scope"),
                "secondary_scope": second.get("scope"),
                "match_reasons": reasons,
                "homonym_risk": homonym_risk,
                "homonym_details": homonym_details,
                "primary_evidence": primary_ev,
                "secondary_evidence": secondary_ev,
                "decision_required": has_strong_signal,
                "automatic_merge": False,
                "required_evidence": "One exact quotation from each source, plus identity/scope reasoning",
            }
            if has_strong_signal:
                candidates.append(entry)
            else:
                advisory_candidates.append(entry)

    return {
        "status": "candidates_only",
        "candidate_count": len(candidates),
        "advisory_count": len(advisory_candidates),
        "homonym_risk_count": sum(1 for c in candidates if c["homonym_risk"]),
        "candidates": candidates,
        "advisory_candidates": advisory_candidates,
        "warning": (
            "Label, formula, or acronym similarity is not identity evidence. Create explicit merged, "
            "kept_distinct, or candidate_unresolved decisions after reading both passages."
        ),
    }


def render_review_markdown(result):
    lines = [
        "# Cross-Paper Alignment Candidate Review Sheet",
        "",
        f"- Mandatory candidates: **{result['candidate_count']}**",
        f"- Advisory (fuzzy Jaccard) candidates: **{result.get('advisory_count', 0)}**",
        f"- High-risk / protected candidates (homonym, type mismatch, or study_instance): **{result['homonym_risk_count']}**",
        "",
        "Review every mandatory candidate below against both source quotations before filling `alignment-decisions.json`.",
        "",
    ]
    if not result["candidates"] and not result.get("advisory_candidates"):
        lines.append("No automatic lexical candidates found. Manually inspect both graphs for semantic or translated aliases.")
        return "\n".join(lines) + "\n"

    for idx, cand in enumerate(result["candidates"], 1):
        flag = " [HIGH RISK / PROTECTED]" if cand["homonym_risk"] else ""
        lines.append(f"## Candidate {idx}: `{cand['primary_node_id']}` vs `{cand['secondary_node_id']}`{flag}")
        lines.append("")
        lines.append(
            f"- **Primary**: `{cand['primary_node_id']}` — **{cand['primary_name']}** "
            f"(`{cand['primary_type']}`, `{cand['primary_scope']}`, aliases: {cand['primary_aliases']})"
        )
        lines.append(
            f"- **Secondary**: `{cand['secondary_node_id']}` — **{cand['secondary_name']}** "
            f"(`{cand['secondary_type']}`, `{cand['secondary_scope']}`, aliases: {cand['secondary_aliases']})"
        )
        lines.append(f"- **Signals**: `{'; '.join(cand['match_reasons'])}`")
        if cand.get("homonym_details"):
            lines.append(f"- **Homonym expansions**: `{json.dumps(cand['homonym_details'], ensure_ascii=False)}`")
        lines.append("- **Primary evidence**:")
        for ev in cand.get("primary_evidence") or []:
            lines.append(f"  - `{ev['source_id']}/{ev['paragraph_id']}`: “{ev['quote']}”")
        lines.append("- **Secondary evidence**:")
        for ev in cand.get("secondary_evidence") or []:
            lines.append(f"  - `{ev['source_id']}/{ev['paragraph_id']}`: “{ev['quote']}”")
        lines.append("")

    if result.get("advisory_candidates"):
        lines.extend(["## Optional Advisory Candidates (Fuzzy Token Overlap — Not Blocking)", ""])
        for idx, cand in enumerate(result["advisory_candidates"], 1):
            lines.append(
                f"- **Advisory {idx}**: `{cand['primary_node_id']}` (**{cand['primary_name']}**, {cand['primary_type']}) "
                f"vs `{cand['secondary_node_id']}` (**{cand['secondary_name']}**, {cand['secondary_type']}) — `{'; '.join(cand['match_reasons'])}`"
            )
        lines.append("")
    return "\n".join(lines)


def build_decisions_template(result):
    decisions = []
    for cand in result["candidates"]:
        evidence = []
        if cand.get("primary_evidence"):
            evidence.append(cand["primary_evidence"][0])
        if cand.get("secondary_evidence"):
            evidence.append(cand["secondary_evidence"][0])
        decisions.append(
            {
                "primary_node_id": cand["primary_node_id"],
                "secondary_node_id": cand["secondary_node_id"],
                "decision": "REVIEW_REQUIRED",
                "match_signals": cand["match_reasons"],
                "homonym_risk": cand["homonym_risk"],
                "rationale": "",
                "evidence": evidence,
            }
        )
    return {
        "instructions": (
            "Replace every REVIEW_REQUIRED with 'merged', 'kept_distinct', or 'candidate_unresolved' "
            "and write a specific evidence-grounded rationale. Add any manual candidates missed by lexical matching, "
            "and record identity/numeric/qualitative conflicts in the 'conflicts' array."
        ),
        "decisions": decisions,
        "conflicts": [],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--primary", required=True)
    parser.add_argument("--secondary", required=True)
    parser.add_argument("--hints", help="Optional extraction-hints.json for corpus abbreviation & homonym awareness")
    parser.add_argument("--output", required=True)
    parser.add_argument("--review-md", help="Optional side-by-side Markdown review sheet")
    parser.add_argument("--template-out", help="Optional alignment-decisions.template.json pre-populated with quotes")
    args = parser.parse_args()

    hints = load_json(args.hints) if args.hints and Path(args.hints).is_file() else None
    result = suggest(load_json(args.primary), load_json(args.secondary), hints=hints)
    dump_json(args.output, result)
    if args.review_md:
        review_path = Path(args.review_md)
        review_path.parent.mkdir(parents=True, exist_ok=True)
        review_path.write_text(render_review_markdown(result), encoding="utf-8", newline="\n")
    if args.template_out:
        dump_json(args.template_out, build_decisions_template(result))

    print(
        json.dumps(
            {
                "candidates": result["candidate_count"],
                "homonym_risks": result["homonym_risk_count"],
                "automatic_merge": False,
                "review_md": str(Path(args.review_md).resolve()) if args.review_md else None,
                "template_out": str(Path(args.template_out).resolve()) if args.template_out else None,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
