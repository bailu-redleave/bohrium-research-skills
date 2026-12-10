# Domain Rules — Multi-Document Comparison & Synthesis

## 1. Six Mandatory Comparability Axes

Before pooling any numbers across papers, evaluate all 6 axes:
1. `task`: Same experimental/benchmark task objective?
2. `metric`: Same primary evaluation metric and formula?
3. `units`: Same or deterministically convertible units?
4. `material`: Comparable catalyst, substrate, or material family?
5. `pollutant`: Same target analyte/pollutant/dye (never pool unlike dyes or substrates)?
6. `budget`: Comparable dosage, runtime, energy, or compute budget?

## 2. Anti-Pooling & Honest Retention Rules

- A single-paper summary never satisfies multi-document comparison.
- Never pool documents marked `noncomparable_do_not_pool`; report comparable subsets separately and retain noncomparable and unreported (`not_reported`) entries transparently.
- Attribute every `conflicting` cross-document finding to concrete differences in sample, method, condition, metric, material/pollutant, or budget.
