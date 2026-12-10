# Domain Rules — Incremental Literature Tracking & Alert Governance

## 1. Eight-Class Incremental Event Taxonomy

| Class | Meaning | Default Alert Action |
|---|---|---|
| `new_discovery` | Published and first observed within active UTC window | `digest` |
| `delayed_index_catchup` | Published before `window_start_utc` but newly indexed in current import state | `digest` (tagged delayed catch-up) |
| `version_update` | Preprint promoted to journal version or revised (`v1 -> v2`) | `digest` (merged under version chain) |
| `erratum_or_retraction` | Erratum, corrigendum, expression of concern, or retraction | `immediate_escalate` (mandatory) |
| `already_seen_suppressed` | Already recorded at or before `prior_watermark_id` | `suppress` |
| `duplicate_suppressed` | Secondary source copy sharing canonical key / version chain | `suppress` |
| `out_of_scope_filtered` | Does not match subscription topic/criteria | `suppress` |
| `unreadable_quarantined` | Empty, corrupt, or unparseable input | `quarantine` (logged in `exceptions[]`) |

## 2. Deduplication, Version Chains & Idempotency

- Canonical key precedence: `doi:` (normalized lowercase, stripped `https://doi.org/`) > `arxiv:` (version suffix stripped) > `pmid:` > normalized title > `file:`.
- At most one alert may be dispatched per `version_chain_id` per window.
- Re-running the same subscription + UTC window + watermark state must produce the identical `idempotency_key` and zero duplicate notifications.

## 3. Finite-State Honesty

- Ground every incremental claim in the actual organizer-local import states and Crossref/EuropePMC/publisher responses under `/input/`; never claim live remote API coverage, global novelty/latest-publication completeness, or fabricated full-text/citation status.
