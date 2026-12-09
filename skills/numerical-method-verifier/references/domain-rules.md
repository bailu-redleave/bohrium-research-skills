# Domain Rules: Numerical Method Verification & Discrepancy Attribution

## 1. Graded Reproducibility Verdict Matrix

| Verdict | Criteria | Guardrail Enforcement |
|---|---|---|
| `reproducible` | Original code/data scope is satisfied, all executed primary metrics fall within pre-specified `abs_tol`/`rel_tol`, and no missing original artifact blocks scope. | Engine warns if `reproducible` is claimed when any metric fails tolerance, `is_synthetic_or_partial_trial=true`, or `missing_original_artifacts` is non-empty. |
| `partially_reproducible` | Subset of candidate methods/metrics passes pre-specified tolerance OR verification succeeds on organizer synthetic trial while original author repo/dataset/full benchmark (e.g., full PMLB / physical experiment) is missing. | Must explicitly state bounded scope and preserve all missing original artifacts. |
| `not_reproducible` | Executed numerical methods fail pre-specified tolerances under aligned parameters due to methodological/formula/implementation discrepancy or reproducible runtime failure. | Every out-of-tolerance metric requires a concrete discrepancy attribution with run/code/paper evidence. |
| `insufficient_evidence` | Essential method code, dataset, or target metric definitions are missing/unrunnable so tolerance comparison cannot be evaluated. | Document exact missing items and manual takeover steps. |

## 2. Parameter Provenance Categories (`source_type`)

- `paper_specified`: Value explicitly reported in paper main text, table, or appendix (include verbatim `quote` and `location`).
- `code_inferred`: Value taken from candidate script default, constant, or configuration file when paper omits or differs from it.
- `user_chosen`: Value selected during verification (e.g., fallback seed, timeout, synthetic grid size) — must explain why and test sensitivity if impactful.

## 3. Discrepancy Attribution Taxonomy (`category`)

1. `environment`: Python/NumPy/SciPy/BLAS/OS version or floating-point backend difference.
2. `data_or_synthetic_scope`: Organizer synthetic trial or subset differs from original dataset / physical experiment / full PMLB benchmark.
3. `parameter_mismatch`: Paper-reported hyperparameter, step size, regularization, or convergence criterion differs from code default.
4. `implementation_or_formula`: Numerical solver, boundary condition, sign/scaling constant, normalization, or metric formula differs from paper equation.
5. `stochastic_seed`: Non-zero repeat variance across seeds (`max_repeat_delta > 0`) or unspecified RNG seed.
6. `paper_underspecification`: Paper omits initialization, preprocessing, stopping criterion, or train/test split needed for deterministic reproduction.
7. `missing_original_artifact`: Original author repository, pretrained weights, raw measurements, or external benchmark files are absent from `/input/`.
