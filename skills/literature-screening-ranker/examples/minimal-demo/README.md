# Minimal Demo — Literature Screening & Explainable Ranking

Synthetic 6-record candidate table (`candidates.csv`) paired with `sample-case.json` demonstrating:
- `REC-01`: Core peer-reviewed empirical paper (`include / direct / core_evidence`)
- `REC-02`: Superseded arXiv preprint sharing exact DOI with `REC-01` (`exclude / direct / duplicate_superseded`)
- `REC-03` & `REC-04`: Two included empirical papers with a deliberate tie-break (`year 2023 > 2022`) plus a conflicting-opinion fixture on `REC-04`
- `REC-05`: Missing abstract and missing year (`maybe / indirect / method_reference`, `confidence: low`)
- `REC-06`: Surface keyword noise (`exclude / irrelevant / excluded_noise`)

Note: All records in this folder are synthetic examples for demonstration and unit testing only; they do not represent formal benchmark cases or expected platform outputs.
