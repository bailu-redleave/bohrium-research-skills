---
name: scientific-software-ops-agent
description: "Real LibreOffice scientific software operations engine for attributed UCI datasets — automating deterministic import, parameter/unit configuration, OpenFormula ODS/XLSX generation, real soffice recalculation and PDF export, re-opened formula-value verification, and terminal/failure/recovery/idempotence assertions without simulated software."
---

# Scientific Software Operations Agent (`v1.0.0`)

Execute real, verifiable import -> configure -> recalculate -> export -> inspect pipelines in LibreOffice over attributed UCI scientific datasets, verifying actual recalculated output values and terminal/failure/recovery/idempotence assertions without ever simulating software or faking written-state success.

## Fast 2-Step (+ Real LibreOffice Recalc) Workflow

### Step 1: Inventory UCI Datasets & Probe LibreOffice Runtime (`init`)

```bash
python3 /skills/weekly-skill/scripts/software_ops_engine.py init \
  --case /input/case.json --input /input --work /app/work --output /app/output
```

Read `/app/work/software-digest.md` and `environment/resources.yaml`. Record exact dataset SHA-256 and UCI attribution.

### Step 1b: Build Formula ODS & Run Real LibreOffice Recalculation + PDF Export (`build-ods`)

```bash
python3 /skills/weekly-skill/scripts/software_ops_engine.py build-ods \
  --csv /input/<DATASET>.csv \
  --out-ods /app/output/recalculated-analysis.ods \
  --param unit=native --report-out /app/work/recalc-report.json
```

Verify actual recalculated formula values by re-opening the LibreOffice-exported workbook (and render PNG previews of the exported PDF via `pdftoppm` when available). Run a 2nd-pass idempotence check and an explicit bad-input failure/recovery check.

### Step 2: Enforce 9 Software-Ops Guardrails & Emit Deliverables (`build --strict`)

Edit `/app/work/ops-spec.starter.json` -> `/app/work/ops-spec.json` and run:

```bash
python3 /skills/weekly-skill/scripts/software_ops_engine.py build \
  --spec /app/work/ops-spec.json --case /input/case.json \
  --index /app/work/material-index.json --work /app/work --output /app/output --strict
```

## Five Hard Software-Ops Red Lines

1. **Zero Simulated Software**: Always execute real `soffice` recalculation and PDF export; never mark written-state as recalculated without re-opening output.
2. **Attributed UCI Datasets**: Verify SHA-256 and exact source attribution for 100% of input datasets.
3. **Explicit Parameter & Unit Mapping**: Map every task requirement to concrete software settings, units, and defaults in `param-config.csv`.
4. **Meaningful Terminal, Failure, Recovery & Idempotence Assertions**: Verify clean terminal artifacts, detect/handle invalid config or permissions, recover cleanly, and prove idempotence on re-run.
5. **Reproducible Before/After Trace**: Record every step's before/after software state in `operation-trace.json`.

## `/app/output/` Deliverables

- `result.json`, `software-ops-report.md`, `param-config.csv`, `operation-trace.json`, `validation.json`, `verify_software_ops.py` (+ real `.ods`/`.xlsx`/`.pdf` exports)
