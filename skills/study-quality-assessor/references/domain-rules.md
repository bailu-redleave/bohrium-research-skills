# Study Quality Appraisal Rules, Bias Taxonomy & Grading Thresholds

## 1. Four Mandatory Quality Dimensions

Every appraised study MUST contain checkpoints covering all four dimensions matched to its `study_type`:

| Dimension | Core Checkpoints Verified | When to Abstain (`insufficient_evidence`) |
|---|---|---|
| `study_design` | Research question alignment, comparator/control design, randomization/allocation or benchmark split protocol, sample size justification | Protocol/design section absent (e.g., abstract-only or metadata stub) |
| `evidence_sufficiency` | Primary outcome precision, uncertainty intervals/replicates, statistical test appropriateness, internal consistency of tables/figures | Sample sizes, dispersion metrics, or test definitions omitted |
| `bias_risk` | Selection/allocation bias, blinding/measurement bias, attrition/missing-data handling, data leakage, selective reporting, funding/COI | Full methods, dropout/exclusion flow, or COI disclosures unavailable |
| `reporting_completeness` | Adherence to study-type reporting checkpoints (e.g., CONSORT/STROBE/PRISMA/ML reproducibility), code/data/protocol availability | Full text unavailable or methods/supplementary checklists missing |

## 2. Strict Four-Level Bias Classification

- `explicitly_present` (*明确存在*): Source text explicitly documents a methodological flaw, unadjusted confounder, high attrition without sensitivity analysis, data leakage, or severe selective omission.
- `possibly_present` (*可能存在*): Source text provides partial or ambiguous methods raising plausible bias concern (e.g., unclear allocation concealment or unverified variance assumptions).
- `no_indication` (*未见迹象*): Full-text evidence directly documents adequate safeguards at a verifiable sentence/table location. **Forbidden** on `bias_risk` or `reporting_completeness` when `availability_status` is `abstract_or_metadata_only` or `unreadable_or_missing`.
- `insufficient_evidence` (*证据不足*): Required methodological or statistical details are absent from supplied local files; explicit abstention without guessing.

## 3. Deterministic Overall Grade Threshold Rules

Computed automatically by `compute_expected_overall_grade()` in `scripts/quality_eval_engine.py`:

1. `abstained_insufficient_evidence`: `availability_status == unreadable_or_missing`, OR `>= 50pct` of items (or `>= 2` items) are `insufficient_evidence`.
2. `critical_or_ungradable`: `>= 2` items are `explicitly_present`.
3. `low`: exactly `1` item is `explicitly_present`, OR `>= 2` items are `possibly_present`.
4. `moderate`: `0` `explicitly_present`, and (`1` `possibly_present` OR `1` `insufficient_evidence`).
5. `high`: all checkpoints grounded in local full text with `no_indication`.

## 4. Source-Bound Search & Metadata Honesty

- Treat supplied Crossref/EuropePMC/publisher JSON/XML responses, retained reference graphs, and organizer-local incremental import states strictly as **local snapshots**.
- Never claim live remote search coverage, global novelty/latest-publication completeness, fabricated full text/citations, or formal peer-review / clinical decision replacement.
