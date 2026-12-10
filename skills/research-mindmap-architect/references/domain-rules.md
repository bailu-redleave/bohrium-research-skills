# Research Mind Map Domain Rules

1. Exactly 1 root node (`parent_id == ""`), unique `node_id`s, zero orphan `parent_id`s, and zero hierarchy cycles.
2. Tag every node with an explicit `epistemic_type` (`fact`, `summary`, `inference`, `question_or_gap`).
3. Every `fact` node MUST provide `source_rel` and `verbatim_quote` grounded in `/input/` via `snap_quote_5level`.
4. All cross-branch `edges[]` must connect existing `node_id`s with valid semantic relations (`contains`, `causes`, `depends_on`, `supports`, `contrasts`, `temporal`, `cites`, `conflicts_with`).
