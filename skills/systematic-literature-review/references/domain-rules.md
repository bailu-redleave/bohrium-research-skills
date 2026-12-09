# Domain Rules & Rubric Selection — Systematic Literature Review

## 1. Question Decomposition Frameworks
- **PICO** (intervention / comparative empirical): Population, Intervention, Comparator, Outcome (+ optional `S` Study design / Setting).
- **SPIDER** (qualitative / mixed-methods): Sample, Phenomenon of Interest, Design, Evaluation, Research type.
- **PCC** (scoping / evidence mapping): Population, Concept, Context.
- **PEO / CIMO** (exposure / engineering-management): Context, Intervention/Mechanism, Outcome.

## 2. Boolean Query Syntax (Supported by Local Dry-Run Parser)
- Operators: `AND`, `OR`, `NOT` (precedence: `NOT` > `AND` > `OR`), parentheses `(...)`.
- Phrases: `"exact phrase"` (supports wildcard inside phrase).
- Truncation: `stem*` (word-boundary prefix match).
- Field qualifiers: `ti:` / `title:`, `ab:` / `abstract:`, `tiab:`, `kw:`, `au:`, `la:`, `yr:2018-2025` / `yr:>=2020`, plus trailing PubMed bracket tags `[tiab]`, `[ti]`, `[ab]`, `[MeSH]`.
- **Honesty rule**: `local_hit_count` applies strictly to local indexed records. Never fabricate online PubMed/Scopus/Web of Science total hit counts when no live query log is provided.

## 3. Recommended Quality / Risk-of-Bias Tools
- Randomized controlled trials: **RoB 2** (randomization, deviations, missing outcome data, measurement, selective reporting).
- Non-randomized interventions: **ROBINS-I** (confounding, selection, classification, deviations, missing data, measurement, reporting).
- Cohort / case-control observational: **Newcastle-Ottawa Scale (NOS)**.
- Cross-sectional / case series / qualitative: **JBI Critical Appraisal Checklists**.
- Computational / materials / benchmark / interdisciplinary empirical studies: **Domain-Adapted Empirical Quality Rubric** (`study_design`, `sampling_or_data`, `measurement_validity`, `analysis_reporting`, `bias_or_confounding` — checking baselines, leakage prevention, uncertainty intervals, and reproducibility).

## 4. Standard Exclusion Reason Codes
- `DUP`: Duplicate record (link `duplicate_of` canonical ID)
- `OUT_POP`: Wrong population / material / system
- `OUT_INT`: Wrong intervention / method / exposure
- `OUT_OUT`: No relevant outcome / endpoint reported
- `OUT_DES`: Ineligible publication/study type (e.g., editorial, abstract-only, commentary)
- `OUT_TIME`: Outside predefined publication window
- `OUT_LANG`: Ineligible language
- `NO_FT`: Full text unavailable / not supplied in case materials
- `LOW_DATA`: Insufficient extractable data after full-text inspection

## 5. Bounded-Scope Disclaimers
- Always record exact `protocol_version`, `source_id`, and `paragraph_id`.
- Distinguish **material fact** (grounded quote), **reasonable inference**, and **undeterminable / gap**.
- Do not claim global completeness, absolute novelty, live online search execution, or completed wet-lab/clinical experiments unless directly evidenced in `/input/`.
