# Domain Rules — Research-Question-Driven Retrieval & Screening

## 1. Six-Facet RQ Decomposition

Every complex research question should be decomposed into atomic sub-questions (`SQ1..SQk`) specifying:
- `object`: target material, system, organism, model, or phenomenon
- `mechanism`: physical/chemical/biological/algorithmic mechanism under study
- `method`: experimental, computational, or observational protocol
- `time_range`: publication window or historical constraint
- `comparator`: baseline, control, or alternative approach
- `evidence_req`: required study type, metric, or primary evidence threshold

## 2. Controlled Term Expansion & DAG Planning

- Provide `canonical_terms[]`, `synonyms_or_abbreviations[]`, `bilingual_or_variants[]`, and an explicit `divergence_guard` explaining how off-topic recall drift is prevented.
- Use `depends_on[]` only for true prerequisite sub-questions (e.g., establishing taxonomy/baseline before comparative synthesis); run independent sub-questions in parallel within the same Kahn stage.

## 3. All-Record Screening, Duplicate Clusters & Conflicts

- Allowed dispositions: `included`, `excluded`, `duplicate_merged`, `conflict_flagged`, `unreadable_quarantined`.
- Never mark two records from the same `duplicate_group` as both `included`; retain one canonical record as `included` and mark duplicates `duplicate_merged`.
- Preserve conflicting findings explicitly (`conflict_flagged` and `conflicts_and_duplicates[]`); never silently average or discard disagreements.
- Explicitly note synthetic input fixtures (e.g., `search09` duplicate exports or conflicting opinion fixtures) as input fixtures rather than ground-truth answers.

## 4. Explicit Stopping Rules & Finite-Snapshot Scope

- Choose one criterion: `evidence_sufficient`, `marginal_gain_low`, `escalate_human`, or `snapshot_exhausted`, paired with concrete justification and `remaining_gaps[]`.
- Never claim live remote database queries, global recall, or fabricated human expert review when operating on a finite local snapshot.
