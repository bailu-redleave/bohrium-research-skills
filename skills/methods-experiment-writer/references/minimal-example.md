# Minimal synthetic invocation example

This example illustrates the interface only. All names and values are synthetic; it is not a formal challenge case, a completed experiment, or evidence for a scientific claim.

## Input

`/input/case.json`:

```json
{
  "case_id": "synthetic-demo-001",
  "output_contract": {
    "fields": ["manuscript", "status", "sources", "uncertainty", "change_records"]
  }
}
```

`/input/task.md`:

```text
Write a concise English Experiments subsection from the supplied configuration and log.
Do not infer missing settings.
```

`/input/materials/run.yaml`:

```yaml
model:
  hidden_dim: 128
optimizer:
  name: AdamW
  learning_rate: 0.0003
training:
  epochs: 20
```

`/input/materials/run.log`:

```text
config=materials/run.yaml split=validation epochs_completed=20
```

No seed, hardware description, dataset version, or test-set result is supplied.

## Invocation

Load `methods-experiment-writer`, then request:

```text
Read /input/case.json and /input/task.md and produce the requested Experiments subsection under /app/output.
```

The agent runs `scripts/evidence_audit.py init`, reads the actual files, creates the evidence ledger, drafts the subsection, fills `result.json`, and runs `scripts/evidence_audit.py audit`.

## Illustrative output

`/app/output/experiments.md`:

```markdown
## Experiments

The supplied configuration specifies a hidden dimension of 128, AdamW, a learning rate of 0.0003, and a target of 20 epochs. The supplied log records completion of 20 epochs and identifies the validation split and configuration path. It does not record resolved optimizer or architecture settings; their effective run values remain unverified. [Author confirmation: the random seed, hardware environment, and dataset version are not reported in the supplied materials; exact replication and test-set evaluation therefore cannot be established; please confirm the effective configuration and any command-line overrides.]
```

The corresponding ledger contains separate entries for `hidden_dim`, `optimizer.name`, `optimizer.learning_rate`, `training.epochs`, and the logged completion event. Each points to the exact line in `run.yaml` or `run.log`. Configuration entries are scoped to `configuration`, not promoted to actual training settings. Missing seed, hardware, and dataset version are separate `missing` entries with author queries; they are not assigned common defaults.

Illustrative `parameter_table.csv` (one row shown for brevity; a complete run would include all four parameters):

```csv
name,value,unit,object,stage,scope,evidence_id,status,draft_locator,source_path,source_locator,notes
optimizer.learning_rate,0.0003,,optimizer,configuration,supplied run.yaml,E003,supported,Experiments paragraph 1,materials/run.yaml,line 5; optimizer.learning_rate,
```

The matching parameter ledger entry uses an explicit configuration scope:

```json
{
  "id": "E003", "kind": "parameter",
  "claim": "The supplied configuration specifies the optimizer learning rate.",
  "name": "optimizer.learning_rate", "value": 0.0003, "unit": "",
  "scope": {"object": "optimizer", "stage": "configuration", "context": "supplied run.yaml"},
  "status": "supported",
  "sources": [{"path": "materials/run.yaml", "locator": "line 5; optimizer.learning_rate", "quote": "learning_rate: 0.0003"}],
  "draft_locator": "Experiments paragraph 1"
}
```

The initialized `coverage_matrix.md` is also completed. In this example, parameters are `covered`; experimental settings, data and splits, and reproducibility and limitations are `partial` with the relevant evidence IDs and queries; method steps are `missing`; controls and comparisons are `not_applicable` because this synthetic task contains no comparison. No row remains `not_assessed`.

Illustrative `result.json`:

```json
{
  "case_id": "synthetic-demo-001",
  "manuscript": "/app/output/experiments.md",
  "status": "partial",
  "sources": ["/app/output/evidence_ledger.json"],
  "uncertainty": [
    "Random seed, hardware environment, and dataset version are not reported; effective optimizer and architecture settings are unverified; exact replication and test-set evaluation are not established."
  ],
  "change_records": [
    {
      "type": "generated",
      "target": "experiments.md",
      "evidence_ids": ["E001", "E002", "E003", "E004", "E005", "E006", "E007", "E008", "E009"]
    }
  ]
}
```

The audit should find the required fields and artifacts. The explicit author-confirmation marker remains visible and is also disclosed in `uncertainty`; the missing values are not silently repaired.

For a fully executable synthetic audit fixture (including ledger, coverage, evidence map, and CSV), run `python tests/test_evidence_audit.py`. Its temporary fixture is an auditor regression case, not a substitute manuscript or a benchmark score.
