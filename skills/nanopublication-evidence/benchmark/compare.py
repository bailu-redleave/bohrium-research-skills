#!/usr/bin/env python3
"""Self-test comparison (NOT an official score): measure baseline vs skill outputs on the same PDF with the
same deterministic checks. Usage:
  python3 benchmark/compare.py --work <npe work dir of the paper> --baseline baseline_output.json --skill result.full.json
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import npe  # noqa: E402

FIELDS = ["statement", "subject", "predicate", "object", "evidence_quote", "page", "paragraph", "line", "evidence_type",
          "confidence_basis", "claim_provenance", "stable_id"]


def norm_baseline(b):
    out = []
    for c in b.get("claims", []):
        ev = c.get("evidence")
        evs = ev if isinstance(ev, list) else ([{"quote": ev, "page": c.get("page")}] if ev else [])
        out.append({"statement": c.get("claim") or c.get("statement"), "evidence": [e if isinstance(e, dict) else {"quote": e} for e in evs],
                    "fields": {"statement": bool(c.get("claim") or c.get("statement")), "subject": "subject" in c, "predicate": "predicate" in c or "relation" in c,
                               "object": "object" in c, "evidence_quote": bool(evs), "page": c.get("page") is not None,
                               "paragraph": False, "line": False, "evidence_type": "evidence_type" in c,
                               "confidence_basis": "confidence_basis" in c, "claim_provenance": "source" in c or "provenance" in c,
                               "stable_id": False}})
    return out


def norm_skill(r):
    out = []
    for c in r.get("claims", []):
        e0 = (c.get("evidence") or [{}])[0]
        out.append({"statement": c.get("statement"), "evidence": c.get("evidence") or [],
                    "fields": {"statement": bool(c.get("statement")), "subject": bool(c["subject"].get("label")), "predicate": bool(c.get("predicate")),
                               "object": bool(c["object"].get("label") or c["object"].get("value") is not None),
                               "evidence_quote": bool(c.get("evidence")), "page": e0.get("page") is not None,
                               "paragraph": bool(e0.get("paragraph")), "line": e0.get("line_start") is not None,
                               "evidence_type": bool(c.get("evidence_type")), "confidence_basis": bool(c.get("confidence_basis")),
                               "claim_provenance": bool((c.get("provenance") or {}).get("title")), "stable_id": bool(c.get("np_uri"))}})
    return out


def measure(claims, corpus):
    n = len(claims)
    quotes = verified = page_ok = 0
    compound = overlong = num_unsupported = 0
    fields = {f: 0 for f in FIELDS}
    words = 0
    for c in claims:
        st = c["statement"] or ""
        words += len(st.split())
        verbs = set(v.lower() for v in npe.RESULT_VERBS.findall(st))
        if ";" in st or len(verbs) >= 3 or (len(verbs) >= 2 and " and " in st) or st.count(",") >= 3:
            compound += 1
        if len(st.split()) > 30:
            overlong += 1
        qtext = ""
        for e in c["evidence"]:
            q = e.get("quote") or ""
            quotes += 1
            qtext += " " + q
            if "..." in q or "\u2026" in q:
                continue
            ms, _ = corpus.locate(q, e.get("source_id"))
            if ms:
                verified += 1
                if e.get("page") in [m["page"] for m in ms]:
                    page_ok += 1
        allowed = npe.numbers_in(qtext)
        nums = [m.group(0) for m in npe.NUM_RE.finditer(st)]
        if any(t not in allowed and t.replace(",", "") not in allowed for t in nums):
            num_unsupported += 1
        for f in FIELDS:
            fields[f] += 1 if c["fields"][f] else 0
    pct = lambda a, b: round(100.0 * a / b, 1) if b else None  # noqa: E731
    return {"claims": n, "mean_words_per_claim": round(words / n, 1) if n else None,
            "compound_claims_pct": pct(compound, n), "claims_over_30_words_pct": pct(overlong, n),
            "evidence_quotes": quotes, "quotes_verbatim_in_source_pct": pct(verified, quotes),
            "quotes_on_stated_page_pct": pct(page_ok, quotes),
            "claims_with_numbers_absent_from_own_evidence_pct": pct(num_unsupported, n),
            "field_coverage_pct": {f: pct(v, n) for f, v in fields.items()}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    ap.add_argument("--baseline", required=True)
    ap.add_argument("--skill", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    corpus = npe.Corpus(a.work)
    b = json.load(open(a.baseline, encoding="utf-8"))
    s = json.load(open(a.skill, encoding="utf-8"))
    rep = {"note": "Self-test with developer-simulated baseline; deterministic checks only; not an official platform score.",
           "baseline": measure(norm_baseline(b), corpus), "skill": measure(norm_skill(s), corpus),
           "run_level": {"baseline": {"run_status": "status" in b, "not_reported_list": "not_reported" in b, "conflicts_list": "conflicts" in b,
                                      "metadata_with_source_basis": False, "rdf_export": False},
                         "skill": {"run_status": bool(s.get("run_status")), "not_reported_list": len(s.get("not_reported") or []),
                                   "conflicts_list": len(s.get("conflicts") or []),
                                   "metadata_with_source_basis": bool((s.get("sources") or [{}])[0].get("metadata_basis")),
                                   "rdf_export": bool(s.get("exports"))}}}
    txt = json.dumps(rep, ensure_ascii=False, indent=1)
    if a.out:
        Path(a.out).write_text(txt + "\n", encoding="utf-8")
    print(txt)


if __name__ == "__main__":
    main()
