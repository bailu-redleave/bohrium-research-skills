# Minimal Synthetic Invocation Example (v2.0)

> **Notice:** All names, files, and values below are synthetic and illustrative only. They do not represent an official challenge case or an executed scientific experiment.

## 1. Synthetic Input

`/input/case.json`:
```json
{
  "case_id": "synthetic-demo-v2",
  "output_contract": {
    "fields": ["manuscript", "status", "sources", "uncertainty", "change_records"]
  }
}
```

`/input/task.md`:
```text
Write a concise English Experiments subsection from the supplied config, launch script, and log.
Resolve any parameter overrides and do not invent missing settings.
```

`/input/materials/train.yaml`:
```yaml
optimizer:
  name: AdamW
  learning_rate: 0.001
training:
  epochs: 20
```

`/input/materials/run.sh`:
```bash
python3 train.py --config materials/train.yaml --learning_rate 3e-4
```

`/input/materials/run.log`:
```text
cmd: python3 train.py --config materials/train.yaml --learning_rate 3e-4
val_loss=0.412 epochs_completed=20
```

## 2. Invocation Workflow

1. **Initialize & pre-scan:**
   ```bash
   python3 "$SKILL_DIR/scripts/evidence_audit.py" init \
     --case /input/case.json \
     --input-root /input \
     --work-dir /app/work \
     --output-dir /app/output
   ```
   `extraction_brief.md` immediately surfaces an `override_chain` on `learning_rate`: `0.001` in `train.yaml` (static config) overridden by `3e-4` in `run.sh` (`cli_override`) and confirmed in `run.log` (`runtime_log`), plus `gap_candidates` for `seed`, `hardware_or_device`, `software_versions`, and `dataset_split_or_version`.

2. **Build `evidence_ledger.json` & `coverage_matrix.md`:**
   Record `E001` (`optimizer.name=AdamW`, `stage=configuration`), `E002` (`optimizer.learning_rate=0.0003`, `stage=training`, citing both `run.sh` line 1 and `run.log` line 1), `E003` (`training.epochs=20`, `stage=training`, citing `train.yaml` line 5 and `run.log` line 2), `E004` (validation loss `0.412`), plus `missing` entries `E005` (random seed) and `E006` (hardware/software environment & dataset version).

3. **Draft `/app/output/experiments.md` (with 1-based `draft_locator: "line 3"` etc.):**
   ```markdown
   ## Experiments

   Training was executed with `--learning_rate 3e-4` ($3 \times 10^{-4}$), overriding the static configuration default of 0.001 in `train.yaml`, using the configured AdamW optimizer for 20 completed epochs. On the validation split, the logged run reached a validation loss of 0.412. [Author confirmation: random seed, hardware/software versions, dataset version/splits, and test-set evaluation are not reported in the supplied materials; exact replication and generalization cannot be established.]
   ```

4. **Update `result.json` & run `audit --sync --harness-contract`:**
   ```bash
   python3 "$SKILL_DIR/scripts/evidence_audit.py" audit --sync --harness-contract \
     --case /input/case.json \
     --input-root /input \
     --output-dir /app/output \
     --chapter /app/output/experiments.md \
     --report /app/output/audit_report.json
   ```
   `--sync` auto-generates `parameter_table.csv`, `evidence_map.md`, and `author_queries.md` from `evidence_ledger.json`, while the auditor verifies that `$3 \times 10^{-4}$` matches ledger value `0.0003` (`3E-4`), all quotes match exact lines, `result.json` retains all contract fields and `case_id`, and `error_count` is `0`.
