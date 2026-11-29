# Evidence, consistency, and contract rules

## 1. Evidence model

An evidence entry answers five separate questions:

1. **What is claimed?** Record a single atomic fact rather than a paragraph of mixed facts.
2. **Where does it apply?** Record model/instrument, dataset, stage, run, and comparison arm as applicable. A learning rate used by a baseline is not automatically the proposed model's learning rate.
3. **What exactly supports it?** Record an exact source and locator. A repository name or an entire PDF is not a sufficient locator.
4. **How certain is it?** Use `supported` for direct evidence, `inferred` for a transparent derivation, `conflict` for incompatible evidence, `missing` for an unresolved required fact, and `not_applicable` only with a study-specific reason.
5. **Where was it used?** After drafting, record the section/paragraph/table-row locator. Unused evidence may remain in the ledger with `draft_locator: null`, but load-bearing prose may not lack an entry.

Values may be numeric, textual, Boolean, lists, or structured objects. Preserve source precision and units. Do not round silently. Unit conversions and arithmetic are `inferred` entries: retain the source operands, formula, converted value, and rounding rule in `rationale`.

## 2. Source roles and precedence

Source precedence depends on the claim; there is no universal ranking.

- For **what was actually run**, prefer effective run configuration, resolved command-line arguments, logs, and run metadata over static source defaults or a planned command.
- For **algorithmic definition**, prefer the actual implementation and original paper/supplement, while distinguishing code-specific behavior from the authors' conceptual description.
- For **dataset identity and version**, prefer dataset metadata, accession/version records, download manifests, and preprocessing code over an unversioned narrative mention.
- For **reported numerical results**, use result tables, evaluation outputs, or logs for the matching run. Do not use these outcomes to infer unreported training settings.
- For **the authors' intended manuscript wording**, preserve an existing draft unless the task requests rewriting and evidence supports the change.

A static configuration establishes a planned or default value, not necessarily its effective value. Command-line overrides, environment-dependent branches, resume checkpoints, and wrapper scripts may change it. If the override chain cannot be resolved, describe the supported alternatives and mark the effective value as unresolved.

When sources conflict:

1. Preserve both values and locators.
2. Check scope, units, version, run identity, and preprocessing stage for a legitimate explanation.
3. If the conflict remains, do not choose silently. Use neutral wording or a localized author-confirmation marker in the chapter.
4. Record the consequence for reproducibility or interpretation in `author_queries.md` and `result.json`.

## 3. Locator and quote requirements

Use the most precise stable locator available:

- PDF: page number plus section, table, figure, equation, or quoted phrase. PDF page numbering may differ from printed numbering; state which is used when ambiguous.
- Text/code/configuration/log: line number, JSON Pointer, YAML path, function/class name, or log event. Line numbers refer to the supplied file version.
- Tabular file: sheet/table name plus row and column, or a stable record key.
- Binary artifact: metadata field, checksum, or internal record identifier; do not pretend to have read unsupported content.

A `quote` must be a short verbatim contiguous excerpt from the indicated source. The audit normalizes whitespace but not scientific notation, punctuation, or wording. For a PDF or unsupported binary, quote verification may be `not_checked`; a precise page locator is still required. An inferred entry quotes its operands, not a sentence that was never present in the source.

## 4. Coverage and cross-field checks

### Method steps

For each step identify input, operation, output, and any decision/termination condition. Preserve ordering, repetitions, branches, and exclusions. Do not turn a library call into a scientific explanation unless its version and relevant options are evidenced.

### Data and splits

Keep raw, filtered, processed, train, validation, and test counts distinct. Check that disjoint partition counts sum to the stated total and that stated percentages agree within declared rounding. If they do not, report the discrepancy; never adjust a count to make the arithmetic work. Record split unit (sample, patient, subject, sequence, structure, etc.) because row-level and group-level splitting are not interchangeable.

### Parameters and environments

Record parameter name, value, unit, role, scope, stage, and source. Distinguish model architecture, optimizer, scheduler, preprocessing, evaluation, and hardware parameters. Preserve `null`, disabled, automatic, and not-reported as different states. Record seed and repetition count only when evidenced; one seed does not prove repeated runs.

### Baselines and comparisons

Identify implementation/version, input data, preprocessing, tuning allowance, training budget, compute budget, and evaluation protocol when supported. Shared metric alone does not establish equal-budget comparison. When evidence is incomplete, narrow the statement to what was actually compared.

### Evaluation and statistics

Record the metric's direction, aggregation unit, averaging method, and evaluation subset where stated. Distinguish per-run observations, per-subject observations, and independent experimental repeats. Do not infer confidence intervals, significance tests, or error-bar meanings from plot appearance alone.

### Reproducibility and limitations

A command is reproducible only with its working directory or entry-point context, selected configuration, dependency/environment information, and required data inputs, insofar as supplied. Never claim to have run it unless a real execution succeeded in the current task or a supplied log documents that prior run.

A limitation must name the affected mechanism, condition, or dataset regime and the consequence. Examples of acceptable forms are “the supplied evaluation covers only X, so performance under Y remains unevaluated” and “the effective seed is absent, preventing exact run replication”. Do not add a generic limitation unsupported by the task materials.

## 5. Result and artifact integrity

`result.json` must be valid UTF-8 JSON and preserve all original `output_contract` fields with the requested value types. Also include `case_id` and honest provenance for status, sources, uncertainty, and changes, using contract-equivalent fields where available. A field containing an empty placeholder is not a completed field.

Use absolute runtime paths when the contract expects paths; otherwise follow its convention. Every declared artifact must exist after writing. The main chapter must be editable. Do not list an uncreated preview or a planned result as an output.

Recommended sidecars, unless the contract specifies equivalents:

- `evidence_ledger.json`: atomic facts and sources;
- `coverage_matrix.md`: explicit covered/partial/missing/not-applicable status for all six required element groups;
- `parameter_table.csv`: parameter values, scopes, evidence IDs, and exact source locators aligned with the ledger;
- `evidence_map.md`: manuscript sections/table rows to evidence IDs;
- `author_queries.md`: unresolved questions and their consequences;
- `change_records.json`: substantive generated/revised changes;
- `audit_report.json`: final mechanical audit;
- `/app/work/source_inventory.json`: observed inputs, sizes, and hashes where computed.

These sidecars support the main chapter; they do not replace it.

## 6. Audit interpretation

The supplied audit script checks structural and textual consistency, not scientific truth. It cannot prove that a quoted source supports the surrounding interpretation, that a PDF quote is accurate without a readable text layer, or that an experiment actually occurred. Those judgments require reading the evidence and logs.

Treat `errors` as release blockers. Treat `warnings` as a review queue. `not_assessed` is never a final coverage status. A covered/partial coverage row requires evidence IDs and a draft locator; partial/missing/not-applicable rows require a concrete rationale or query. For supported/inferred parameter rows, value, status, source path, and source locator must match the linked ledger entry. Complex parameter values in CSV use JSON text.

In particular, unmatched manuscript numbers may include legitimate section numbers or citations; inspect their context rather than deleting numbers merely to satisfy the audit. If a warning is accepted, record the reason in `author_queries.md` or the change record when consequential.

A supported final state may still contain disclosed scientific gaps. It may not contain hidden gaps, fabricated certainty, missing required artifacts, or an invalid structured result.

## 7. Mechanical checks and manual decisions

The standard-library validator supports `type`, `required`, `properties`, `additionalProperties`, `items`, `enum`, `const`, `pattern`, `minLength`, `minItems`, `allOf`, and `if`/`then`. It reports other schema keywords as not checked; use an available full validator or inspect those constraints manually. It accepts UTF-8 with or without BOM. Required nullable fields may be null when the contract explicitly allows null; absence and null are distinct.

Canonical text locators `line 5`, `lines 5-8`, or `L5-8` (optionally followed by a semicolon and explanatory path) are checked against the exact selected lines. JSON Pointers, PDF pages, named functions, and other locators still require manual verification. Binary source quotes produce a visible not-checked warning.

The evidence map check detects unknown IDs and used ledger IDs omitted from the map; it cannot prove paragraph completeness or semantic entailment. The numeric screen compares manuscript numbers against non-conflicting ledger values globally. It cannot distinguish equal numbers in different experimental arms, verify arithmetic, or validate units. Review the full number/claim/ID/scope relation, not only unmatched-number warnings. Conflict values do not count as approved numbers.

For parameter rows, `name` and `unit` must agree when supplied in the ledger. `object`, `stage`, and CSV `scope` agree with ledger `scope.object`, `scope.stage`, and `scope.context` respectively. Do not substitute training scope for validation or a baseline scope for the proposed method. An absent scope field is not proof of agreement.

Closed contracts may require `run_metadata.json` for supplemental case identity, sources, status, uncertainty, and changes; it is not an extra result property. Update that sidecar when the corresponding fields are forbidden in `result.json`.


## Manuscript line checks

In a plain-text deliverable, set `draft_locator` to `line 14` or `lines 14-16` for evidence attached to a numbered line range. Use the final saved file's one-based lines and list all evidence for that passage. The report flags quantities found elsewhere in the ledger but missing from the evidence linked to that line. Review headings, reference numbers, units and experimental scope against the manuscript. Unscoped lines still use the whole-ledger screen.
