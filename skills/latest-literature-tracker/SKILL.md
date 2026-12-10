---
name: latest-literature-tracker
description: Watermark-based incremental literature tracking, canonical multi-source deduplication (DOI/arXiv/PMID/title), preprint-to-published-to-erratum/retraction version-chain linking, fixed UTC window catch-up, and idempotent alert digest generation over finite local snapshots and Crossref/EuropePMC/publisher exports. Use when tracking new publications across incremental snapshots, separating delayed-indexed records from new discoveries, suppressing duplicate alerts, and escalating retractions or errata.
---

# Latest Literature Tracker (`v1.0.0`)

Execute replayable, watermark-driven incremental literature tracking — separating true new discoveries, delayed-indexing catch-up, version updates (preprint -> published), and retractions/errata from already-seen and multi-source duplicate noise.

## Fast 2-Step Workflow

### Step 1: Inventory Snapshots & Link Version Chains (`init`)

```bash
python3 /skills/weekly-skill/scripts/tracker_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/snapshot-inventory.csv`. Inspect the subscription topic, prior vs current incremental import states, Crossref/EuropePMC/publisher metadata, auto-linked `version_chains[]` (`VC_01`, ...), and any `retraction_or_erratum_hint=True` records.

### Step 2: Classify Incremental Diff, Configure Alerts & Build Verified Bundle (`build`)

Update `/app/work/tracker-spec.starter.json` -> `/app/work/tracker-spec.json`:
- **`subscription_config`**: Pin exact `subscription_id`, `topic_query`, `timezone: "UTC"`, `window_start_utc <= window_end_utc`, and distinct `prior_watermark_id` -> `current_watermark_id`.
- **`incremental_records[]`**: Classify EVERY record in `snapshot-inventory.csv` with a factual `rationale` and one `event_class`:
  - `new_discovery` (published & newly observed within current window)
  - `delayed_index_catchup` (published prior to window start but newly indexed in current import state)
  - `version_update` (preprint -> journal publication or new revision linked in a version chain)
  - `erratum_or_retraction` (erratum, corrigendum, expression of concern, or retraction — must be alerted!)
  - `already_seen_suppressed`, `duplicate_suppressed`, `out_of_scope_filtered`, or `unreadable_quarantined`
- **`alerts_dispatched[]`**: Include only genuinely actionable items (`new_discovery`, `delayed_index_catchup`, `version_update`, `erratum_or_retraction`). Emit at most ONE alert per `version_chain_id`, NEVER leak suppressed records, and ALWAYS escalate every `erratum_or_retraction`.
- **`evidence_quotes[]`** & **`contract_fields`**: Anchor key status/metadata quotes verbatim from `/input/` and fill any custom keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/tracker_engine.py build \
  --spec /app/work/tracker-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Resolve any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Tracking & Scope Rules

1. **Watermark Diff, Not Static Search**: Always differentiate prior-watermark records (`already_seen_suppressed`) from truly new or updated items in the active UTC window.
2. **Version-Chain & Delayed-Index Accuracy**: Distinguish `delayed_index_catchup` (old `pub_date`, new `indexed_date`) from `new_discovery`, and collapse preprint/published duplicates into one version chain.
3. **Zero Duplicate Leakage & Mandatory Retraction Escalation**: Never emit an alert for suppressed records or two alerts for the same version chain; never suppress an `erratum_or_retraction`.
4. **Finite Local-State Honesty**: Honor organizer-local incremental import states and actual Crossref/EuropePMC/publisher responses without claiming live remote coverage, global novelty/latest-publication completeness, or fabricated full-text/citation status.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted final JSON with UTC window, idempotency key, classifications, version chains, alerts, sources, and scorecard)
- `tracking-report.md`, `incremental-diff.csv`, `version-chains.json`, `alert-digest.json`, `operations-log.json`, `validation.json`
- Standalone `verify_increment.py` (re-checks UTC window, SHA-256 idempotency key, zero alert leakage, and input immutability)

In your final reply, concisely summarize the UTC window and watermark transition, exact classification counts, version-chain merges, dispatched alerts vs suppressed noise, idempotency key, scope caveats, and `/app/output/` deliverables.
