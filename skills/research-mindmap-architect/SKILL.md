---
name: research-mindmap-architect
description: Evidence-anchored research mind map structuring and editable visual export engine producing single-root cycle-free concept hierarchies, typed cross-branch relationships (causes, depends_on, supports, contrasts, temporal, cites, conflicts_with), epistemic stratification (fact vs summary vs inference vs question_or_gap), 5-level lossless quote grounding, and multi-format editable deliverables (layered SVG + optional PNG/PDF preview, Mermaid mindmap, structured Markdown outline, CSV ledgers). Use when organizing literature reviews, study plans, project roadmaps, or meeting records into verifiable research mind maps.
---

# Research Mind Map Architect (`v1.0.0`)

Transform complex research materials into structured, source-anchored, directly editable mind maps (`mindmap.svg`, `mindmap.mmd`, `mindmap-outline.md`, `mindmap-graph.json`) — enforcing a clean single-root hierarchy, typed grounded relationships, explicit separation of facts vs summaries vs inferences vs gaps, and verifiable verbatim provenance.

## Fast 2-Step Workflow

### Step 1: Inventory Research Materials (`init`)

```bash
python3 /skills/weekly-skill/scripts/mindmap_engine.py init \
  --case /input/case.json \
  --input /input \
  --work /app/work \
  --output /app/output
```

Read `/app/work/corpus-digest.md` (32 KB) and `/app/work/inputs-inventory.csv`. Identify the central research theme, main branches (questions, methods, findings, limitations, risks/tasks), cross-branch dependencies/conflicts, and `/input/case.json` `output_contract`.

### Step 2: Populate Mind Map Spec & Build Editable Deliverables (`build`)

Update `/app/work/mindmap-spec.starter.json` -> `/app/work/mindmap-spec.json`:
- **`nodes[]`**: Define exactly 1 root node (`parent_id: ""`) and balanced hierarchical child nodes with unique `node_id`, valid `parent_id`, concise `label`, and explicit `epistemic_type` (`fact`, `summary`, `inference`, or `question_or_gap`). Every `fact` node MUST anchor `source_rel`, `locator`, and `verbatim_quote` from `/input/`.
- **`edges[]`**: Add typed relationships (`contains`, `causes`, `depends_on`, `supports`, `contrasts`, `temporal`, `cites`, `conflicts_with`) strictly between valid `node_id`s with `rationale` and `source_rel`/`verbatim_quote` whenever grounded in `/input/`.
- **`contract_fields`**: Populate any extra keys required by `/input/case.json`.

Optionally write `/app/work/answer.md`, then run:

```bash
python3 /skills/weekly-skill/scripts/mindmap_engine.py build \
  --spec /app/work/mindmap-spec.json \
  --answer-file /app/work/answer.md \
  --case /input/case.json \
  --input /input \
  --index /app/work/material-index.json \
  --work /app/work \
  --output /app/output \
  --strict
```

Fix any `--strict` warning and rebuild until `validation.json` reports `PASS`.

## Non-Negotiable Mind Map Discipline

1. **Single Root, Zero Cycles or Orphans**: Maintain clean sibling granularity and a strict tree backbone before adding typed cross-branch edges.
2. **Epistemic Transparency**: Explicitly tag every node as `fact`, `summary`, `inference`, or `question_or_gap`; never disguise inferences or gaps as verified facts.
3. **Zero Phantom Links**: Every factual node and grounded edge must trace back to `/input/` via `snap_quote_5level`.
4. **Editable Multi-Format Output**: Always deliver layered vector `mindmap.svg`, Mermaid `mindmap.mmd`, outline `mindmap-outline.md`, and CSV ledgers ready for further editing.

## Deliverables Under `/app/output/`

- `result.json` (contract-adapted JSON with nodes, typed edges, provenance, and scorecard)
- `mindmap.svg` (+ `mindmap.png`/`mindmap.pdf` preview when renderer available), `mindmap.mmd`, `mindmap-outline.md`, `mindmap-graph.json`, `nodes-ledger.csv`, `edges-ledger.csv`, `operations-log.json`, `validation.json`
- Standalone `verify_mindmap.py` (verifies SVG XML validity, single root, edge endpoints, and input SHA-256 immutability)

In your final reply, concisely summarize the root structure, key branches and cross-branch relations, epistemic separation of facts vs inferences/gaps, and `/app/output/` deliverables.
