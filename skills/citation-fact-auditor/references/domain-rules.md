# Domain Rules — Citation Support & Factual Claim Verification

## 1. Six Mandatory Review Facets

1. `factual_verification`: Consistency of numeric claims, sample sizes, units, and reported outcomes across abstract, body, tables, and captions.
2. `citation_support`: Semantic alignment between manuscript claim and actual cited source text (`fully_supported`, `partially_supported`, `unsupported`, `indeterminate`).
3. `method_design`: Experimental/computational controls, protocol completeness, and confounders.
4. `statistical_reporting`: Exact `n`, dispersion/CI, test assumptions, multiple-testing corrections, and p-value consistency.
5. `argument_chain`: Logical leap detection, scope overgeneralization, and causal vs correlational language.
6. `academic_integrity`: Authorship, data/code availability, ethics/COI disclosures, and retraction/preprint status notes.

## 2. Anti-False-Positive & Epistemic Rules

- Never force or plant defects on clean facets; use `pass_no_defect_found` honestly.
- Distinguish `manuscript_author` assertions from `cited_prior_work` summaries.
- Mark unprovided external references `indeterminate` / `needs_human_verification` rather than guessing online status.
