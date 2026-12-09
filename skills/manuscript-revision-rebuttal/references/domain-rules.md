# Domain Rules — Manuscript Revision & Rebuttal

## 1. Decision Taxonomy (`comments[].decision`)
- `accept`: Full agreement; **must** bind `>= 1` verified applied `edit_id` in `revised-manuscript.md`.
- `partial`: Actionable textual/scope revision executed now (`>= 1` `edit_id`), while lab/external-data subpart is deferred (`evidence_id` / `unresolved_note`).
- `decline_clarify`: Polite, evidence-based clarification or respectful disagreement when comment rests on misunderstanding, conflicts with another reviewer, or lies outside study scope.
- `defer_evidence`: Cannot execute textual fix without external data/experiment; **must** link `evidence_id` or `unresolved_note` and explain why (still add limitation/caution in baseline if appropriate -> then use `partial`).

## 2. Tone Calibration Matrix (`comments[].tone`)
| Tone | When to use | Avoid |
|---|---|---|
| `accept` | Unambiguous fix, clarification, or strengthening | Empty thanks without showing exact change |
| `clarify` | Reviewer asked for detail already in text or nuance | Condescending ("as we already wrote...") |
| `polite_rebuttal` | Respectful disagreement supported by evidence | "obviously wrong", "misunderstood", "absurd" |
| `appeal` | Conflicting reviewer mandates requiring editor ruling | Aggressive demands or guaranteed-acceptance claims |

## 3. Exact-Anchor Patch Operations (`edits[].op`)
- `replace_exact`: replace `old_text` with `new_text` (optional 1-based `occurrence` if repeated).
- `insert_after`: append `new_text` directly after `old_text`.
- `insert_before`: prepend `new_text` directly before `old_text`.
- `delete_exact`: remove `old_text` cleanly.
- Set `fact_change_justification` whenever a numeric token, unit, or statistic is intentionally altered.

## 4. Controlled-Exercise Integrity Boundaries
- Distinguish **supplied baseline summary** from full published paper, and **comment summary** from verbatim full peer-review report.
- Treat public paper/review URLs strictly as provenance IDs unless explicitly provided offline.
- Never fabricate experimental outcomes, p-values, sample sizes, DOIs, author approvals, or editorial acceptance.
- Always execute concrete textual revisions permitted by the baseline; never skip actionable edits merely by noting summary limits.
