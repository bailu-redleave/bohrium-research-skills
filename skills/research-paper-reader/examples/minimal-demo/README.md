# Minimal Demo — Evidence-Linked Paper QA

Synthetic 4-paragraph English paper (`PAPER-CAT-2024`) + 3 Chinese questions (`sample-case.json`) demonstrating:
- `Q1` (`answered`): Cross-section synthesis (`Methods P01` + `Results P02`) preserving exact values (`94.6%` vs `51.2%`, `+43.4` percentage points `inferred`), units, comparator, and experimental conditions
- `Q2` (`answered`): Cross-section synthesis (`Results P03` + `Discussion P04`) preserving `88.3%` over 5 runs and author attribution
- `Q3` (`insufficient_evidence`): Honest abstention with explicit `unanswered_parts[]` grounded in `P04` (`Acidic leaching tests below pH 5 were not performed in this study.`)

Note: Synthetic example for unit testing only; not a formal platform case.
