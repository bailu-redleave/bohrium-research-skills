# Domain Rules — Systematic Literature Screening & PRISMA Governance

## 1. Coded Exclusion Reason Dictionary

Every `excluded` record MUST cite an explicit protocol code and verifiable title/abstract evidence rather than vague `"irrelevant"`:
- `EX_POP`: Out-of-scope population, organism, or material class
- `EX_INT`: Wrong intervention, catalyst, or method
- `EX_OUT`: Does not report target primary outcome
- `EX_DESIGN`: Commentary, editorial, or non-primary review outside protocol
- `EX_LANG`: Language outside protocol bounds
- `EX_DUP`: Duplicate export or superseded preprint copy
- `EX_NO_DATA`: Missing abstract or unreadable record

## 2. Dual-Reviewer Independence, Arbitration & Human Confirmation

- Record `reviewer_a` and `reviewer_b` independently; whenever they disagree, record the dispute and resolution in `arbitration_log[]` (or escalate to `pending_human_confirmation`).
- Treat explicitly labelled synthetic fixtures (`search09` duplicate exports / conflicting opinions) transparently as input fixtures, never as expected answers or fabricated human reviews.
