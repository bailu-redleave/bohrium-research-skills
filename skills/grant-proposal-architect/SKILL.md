---
name: grant-proposal-architect
description: Evidence-anchored 7-element research grant proposal drafting and consistency alignment (rationale, scientific questions, research objectives, research content, prior-work-anchored innovation points, technical route with risk fallbacks, and research foundation/feasibility) with strict 1-to-1 Objective-Content-Route-KPI closure, completed-vs-proposed separation, honest external-author vs missing-applicant attribution, anti-hype enforcement, and 3-level paragraph-to-source quote grounding. Use when drafting or auditing editable grant proposal sections from scientific source papers and organizer workorders.
---

# Grant Proposal Architect (`v1.0.0`)

Produce directly insertable, editable 7-element research grant proposal chapters plus verifiable cross-element alignment and source traceability — replacing policy slogan stacking, unverifiable "first-ever/world-leading" hype, and mismatched objectives/routes with concrete prior-work deltas, 1-to-1 Objective-Content-Route-KPI alignment, and strict completed-vs-proposed & external-author vs applicant attribution boundaries.

## Fast 2-Step Workflow

### Step 1: Inventory Case Contract, Workorder & Source Materials (`init`)

```bash
python3 /skills/weekly-skill/scripts/grant_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/inputs-inventory.csv`. Inspect `/input/case.json`, `/input/organizer-workorder.json` (if present), and every supplied source paper to capture exact writing constraints, 7-element consistency rules, external-author attributions, and missing real-applicant evidence boundaries.

### Step 2: Populate 7-Element Grant Spec & Build Verified Bundle (`build`)

Update `/app/work/grant-spec.starter.json` -> `/app/work/grant-spec.json`:
- **`seven_elements`**: Populate ready-to-use proposal prose/records for all 7 elements (`rationale`, `scientific_questions[]`, `research_objectives[]`, `research_content[]`, `innovation_points[]` with concrete `prior_work_baseline` + `concrete_delta`, `technical_route[]` with inputs/methods/outputs/fallback, and `research_foundation_and_feasibility`).
- **`alignment_matrix[]`**: Map EVERY `objective_id` 1-to-1 to valid `content_ids[]`, `route_step_ids[]`, `kpi_or_deliverable`, and `risk_fallback`.
- **`foundation_and_claims[]`**: Tag every factual claim with `completion_status` (`completed`, `proposed`, or `missing_evidence`) and `attribution_owner` (`external_author_source`, `applicant_provided`, or `missing_applicant_evidence`). Never mark missing applicant evidence as `completed`, and never attribute external authors' papers to the applicant.
- **`paragraph_traceability[]`**: Ground key proposal paragraphs (`paragraph_id`, `element`, `source_rel`, `locator`, `verbatim_quote`) against `/input/` files.
- **`applicant_confirmations_required[]`** & **`contract_fields`**: Explicitly list every missing real-applicant proof (`[APPLICANT_CONFIRM_REQUIRED]`) and populate all custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/grant_engine.py build \
  --spec /app/work/grant-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Grant-Drafting Discipline

1. **Insertable Draft, Not Advice**: Deliver full editable grant sections (`grant-draft-sections.md`), never vague outlines or writing tips.
2. **1-to-1 Element Closure**: Every research objective must have matching research content, technical route steps, and concrete KPIs.
3. **Zero Unverifiable Hype**: Replace buzzwords ("首次/国际领先/填补空白/first ever/world-leading") with measurable deltas against named prior work.
4. **Honest Attribution & Policy Scope**: Treat `/input/organizer-workorder.json` as task constraints (not a real funding agency official policy); attribute supplied papers strictly to their external authors and explicitly mark missing real-applicant evidence.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with 7 elements, alignment matrix, attribution ledger, 3-level traceability, and scorecard)
- `grant-draft-sections.md`, `element-alignment-matrix.csv`, `evidence-traceability.json`, `operations-log.json`, `validation.json`
- Standalone `verify_grant_proposal.py` (re-checks 7-element completeness, alignment closure, draft existence, and SHA-256 input immutability)

In your final reply, concisely present the directly insertable 7-element grant sections, Objective-Content-Route-KPI alignment table, completed-vs-proposed & external-vs-applicant attribution boundaries, required applicant confirmations, and `/app/output/` deliverables.
