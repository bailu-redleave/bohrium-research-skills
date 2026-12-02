# Evidence, consistency, and contract rules

## 1. Evidence model

An evidence entry answers five separate questions:

1. **What is claimed?** Record a single atomic fact rather than a paragraph of mixed facts.
2. **Where does it apply?** Record model/instrument, dataset, stage, run, and comparison arm as applicable. A learning rate used by a baseline is not automatically the proposed model's learning rate.
3. **What exactly supports it?** Record an exact source and locator. A repository name or an entire PDF is not a sufficient locator.
4. **How certain is it?** Use `supported` for direct evidence, `inferred` for a transparent derivation, `conflict` for incompatible evidence, `missing` for an unresolved required fact, and `not_applicable` only with a study-specific reason.
5. **Where was it used?** After drafting, record the section/paragraph/table-row or line-range locator (`line N` / `lines N-M` for text/Markdown, `paragraph N` for `.docx`). Unused evidence may remain in the ledger with `draft_locator: null`, but load-bearing prose may not lack an entry.

Values may be numeric, textual, Boolean, lists, or structured objects. Preserve source precision, units, and explicit comparison bounds (`<=`, `>=`, `<`, `>`). Do not round silently. Unit conversions and arithmetic are `inferred` entries: retain the source operands, formula, converted value, and rounding rule in `rationale`.

## 2. Source roles and precedence (override chains)

Source precedence depends on the claim; there is no universal ranking.

- For **what was actually run**, follow the override chain:
  `code_default < static_config < cli_override < runtime_log`
  Prefer resolved CLI arguments, effective run configs, and runtime logs over `argparse` defaults or unverified static configs.
- For **algorithmic definition**, prefer the actual implementation and original paper/supplement, while distinguishing code-specific behavior from the authors' conceptual description.
- For **dataset identity and version**, prefer dataset metadata, accession/version records, download manifests, and preprocessing code over an unversioned narrative mention.
- For **reported numerical results**, use result tables, evaluation outputs, or logs for the matching run. Do not use these outcomes to infer unreported training settings.
- For **the authors' intended manuscript wording**, preserve an existing draft unless the task requests rewriting and evidence supports the change.

If an override chain cannot be resolved (for example, two scripts specify different flags without a matching log), do not pick one silently. Mark the entry `conflict`, preserve all candidate sources, and record the impact in `author_queries.md` and `result.json`.

When sources conflict:

1. Preserve both values and locators.
2. Check scope, units, version, run identity, and preprocessing stage for a legitimate explanation.
3. If the conflict remains, do not choose silently. Use neutral wording plus explicit conflict framing or a localized `[作者确认：…]` / `[Author confirmation: …]` marker in the chapter.
4. Record the consequence for reproducibility or interpretation in `author_queries.md` and `result.json`.

## 3. Locator and quote requirements

Use the most precise stable locator available:

- **PDF:** page number plus section, table, figure, equation, or quoted phrase. PDF page numbering may differ from printed numbering; state which is used when ambiguous.
- **JSON config:** JSON Pointer (`#/optimizer/learning_rate`) optionally prefixed with `line N; ` when verified on that exact line (`check_source` verifies JSON Pointers automatically and raises `source_pointer_not_found` if absent).
- **Text / YAML / code / script / log:** canonical line locator `line N` or `lines N-M` (optionally followed by `; key_or_symbol`).
- **Tabular / DOCX input:** sheet/table name plus row/column or `paragraph N` for `.docx`.
- **Binary artifact:** metadata field, checksum, or internal record identifier; do not pretend to have read unsupported content.

A `quote` must be a short verbatim contiguous excerpt from the indicated source. The audit normalizes whitespace but not scientific notation, punctuation, or wording. When a locator uses `line N` / `lines N-M`, the verbatim quote MUST appear within that exact line range (`quote_locator_mismatch` otherwise). For a PDF or unsupported binary, quote verification produces `quote_not_checked`; a precise page locator is still required.

## 4. Coverage and cross-field checks

### Method steps
For each step identify input, operation, output, and any decision/termination condition. Preserve ordering, repetitions, branches, and exclusions. Do not turn a library call into a scientific explanation unless its version and relevant options are evidenced.

### Data and splits
Keep raw, filtered, processed, train, validation, and test counts distinct. Check that disjoint partition counts sum to the stated total (`dataset_checks` in `source_digest.json` assists) and that stated percentages agree within declared rounding. If they do not, report the discrepancy; never adjust a count to make the arithmetic work. Record split unit (sample, patient, subject, sequence, structure, etc.).

### Parameters and environments
Record parameter name, value, unit, role, scope, stage, and source. Distinguish model architecture, optimizer, scheduler, preprocessing, evaluation, and hardware parameters. Preserve `null`, disabled, automatic, and not-reported as different states. Record seed and repetition count only when evidenced; one seed does not prove repeated runs.

### Baselines and comparisons
Identify implementation/version, input data, preprocessing, tuning allowance, training budget, compute budget, and evaluation protocol when supported. Shared metric alone does not establish equal-budget comparison. Narrow the statement to what was actually compared.

### Evaluation and statistics
Record the metric's direction, aggregation unit, averaging method, and evaluation subset where stated. Distinguish per-run observations, per-subject observations, and independent experimental repeats. Do not infer confidence intervals or significance tests from plot appearance alone.

### Reproducibility and limitations
A command is reproducible only with its working directory or entry-point context, selected configuration, dependency/environment information, and required data inputs. Never claim to have run a command unless a real execution succeeded in the current task or a supplied log documents that prior run.

A limitation must name the affected mechanism, condition, or dataset regime and the consequence (e.g., "the supplied evaluation covers only X, so performance under Y remains unevaluated" or "the effective seed is absent, preventing exact run replication"). Do not add generic boilerplate unsupported by the materials.

## 5. Result, sidecar sync, and contract integrity

`result.json` must be valid UTF-8 JSON and preserve all original `output_contract` fields with the requested value types, plus `case_id` and honest provenance (`status`, `sources`, `uncertainty`, `change_records`). Empty placeholders are errors.

Running `evidence_audit.py sync` (or `audit --sync`) deterministically derives from `evidence_ledger.json`:
- `parameter_table.csv`: parameter values, units, `object`/`stage`/`scope`, status, `draft_locator`, `source_path`, and `source_locator`.
- `evidence_map.md`: manuscript-locator to `E###` ID mapping for every used entry.
- `author_queries.md`: structured query table for all `missing` and `conflict` entries (or clean confirmation when none exist).

For closed contracts (`additionalProperties: false`), `result.json` keeps only schema-permitted properties while `run_metadata.json` holds `case_id`, `status`, `sources`, `uncertainty`, and `change_records`.

## 6. Mechanical audit checks and manual decisions

`evidence_audit.py audit` performs deterministic structural and quantitative checks:
- **JSON Schema & contract:** Validates `type`, `required`, `properties`, `additionalProperties`, `items`, `enum`, `const`, `pattern`, `minLength`, `minItems`, `allOf`, `if`/`then`; flags unsupported keywords with `schema_constraint_not_checked`.
- **Numeric normalization:** Normalizes integers, decimals, thousand-separated numbers (`10,000`, `1,200.75`), standard scientific notation (`3e-4`), and prose/LaTeX scientific notation (`3 × 10^-4`, `$3 \times 10^{-4}$`, `3 × 10⁻⁴`, `10^{-5}`) to canonical `Decimal` values.
- **Structural reference filtering:** Masks Markdown heading numbers (`## 3.1`), ordered list prefixes (`1.`), `§3.2`, explicit cross-references (`Table 1`, `Figure 2`, `Eq. (3)`, `表 1`, `图 2`), and bracketed citations (`[1, 3–5]`) before `unmatched_numbers` screening while preserving real quantities on the same line.
- **Units & bounds:** Checks simple, compact (`8ms`, `16GB`), and compound slash units (`mg/mL`, `μg/mL`, `tokens/s`) with spelling normalization (`µ`->`μ`, `℃`->`°C`, `ug/mL`->`μg/mL`, `hr`->`h`, `sec`->`s`), emitting `quantity_unit_mismatch` when a matched number carries an inconsistent unit. Also checks explicit comparator bounds (`<=`, `>=`, `<`, `>`), emitting `quantity_bound_mismatch` on direction/endpoint flips.
- **Line/paragraph scoping & conflict disclosure:** When `draft_locator` uses `line N` / `lines N-M` (or `paragraph N` for `.docx`), emits `number_scope_mismatch` for numbers absent from the linked line's entries and `conflict_undisclosed_in_prose` if a `conflict` entry's linked lines omit both confirmation markers and conflict-disclosure phrasing.

Treat `errors` as release blockers and `warnings` as a mandatory review queue. `passed` means implemented mechanical checks passed, not that scientific interpretation or physical execution was verified.
